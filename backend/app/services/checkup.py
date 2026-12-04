"""Проверка резюме без вакансии и гостевой режим сайта (без входа).

Гость получает пользу до регистрации: диагноз по вакансии или разбор резюме. Ничего не сохраняем,
кроме метрик расхода (llm_usage) — по ним же считаем лимит на IP и общий суточный потолок.
"""

import hashlib
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import LlmUsage, User
from app.logging import log
from app.services import billing, guard, vacancy
from app.services import resume as resume_service
from app.services.errors import RateLimited, ServiceError
from app.services.llm import LLMResult, get_llm
from app.services.tailoring import _audited, get_resume, resume_source, system_prompt, user_prompt

NO_VACANCY = "(вакансия не указана — разбор резюме в целом)"


def client_key(ip: str) -> str:
    """IP не храним — только солёный хэш, чтобы считать лимит гостя."""
    return hashlib.sha256((get_settings().jwt_secret + "|" + ip).encode()).hexdigest()[:32]


async def _record(db: AsyncSession, kind: str, res: LLMResult, *, user_id: int | None = None,
                  client: str | None = None) -> None:
    db.add(LlmUsage(user_id=user_id, kind=kind, client_key=client, tokens_in=res.tokens_in,
                    tokens_out=res.tokens_out, cost_rub=res.cost_rub, created_at=datetime.now(UTC)))
    await db.commit()
    log.info("llm_usage", kind=kind, user_id=user_id, tokens_in=res.tokens_in, tokens_out=res.tokens_out)


async def review(text: str) -> LLMResult:
    """Разбор резюме без вакансии; примеры «было → стало» проходят проверку фактов."""
    draft = await get_llm().complete(system_prompt("check"), "<резюме>\n" + text + "\n</резюме>", 0.3)
    res = await _audited(text, NO_VACANCY, draft)
    cleaned, _ = guard.strip_unsupported_skills(res.text, text, "")  # теги для hh — только из резюме
    return LLMResult(cleaned, res.tokens_in, res.tokens_out)


async def check_resume(db: AsyncSession, user: User) -> str:
    """Разбор сохранённого резюме: первая проверка бесплатно, дальше cost_check кредитов."""
    resume = await get_resume(db, user)
    if not resume:
        raise ServiceError("Сначала загрузите резюме.")
    spent = await billing.spend(db, user, get_settings().cost_check, free_check=True)
    try:
        res = await review(resume_source(resume))
    except Exception:
        await billing.refund(db, user, spent)
        raise
    await _record(db, "check", res, user_id=user.id)
    return res.text


async def _guest_quota(db: AsyncSession, client: str) -> None:
    s = get_settings()
    since = datetime.now(UTC) - timedelta(days=1)
    guest = LlmUsage.kind.like("guest_%")
    mine = await db.scalar(select(func.count(LlmUsage.id)).where(
        guest, LlmUsage.client_key == client, LlmUsage.created_at >= since)) or 0
    if mine >= s.guest_daily_per_client:
        raise RateLimited(
            f"Без входа — {s.guest_daily_per_client} проверки в сутки. Войдите через Telegram: "
            f"на старте дарим {s.free_credits} кредитов."
        )
    total = await db.scalar(select(func.count(LlmUsage.id)).where(guest, LlmUsage.created_at >= since)) or 0
    if total >= s.guest_daily_total:
        log.warning("guest_daily_cap_reached", total=total)
        raise RateLimited("Сейчас очень много проверок. Попробуйте позже или войдите через Telegram.")


async def guest(db: AsyncSession, client: str, resume_text: str, vacancy_input: str | None) -> dict:
    """Гость: с вакансией — диагноз, без вакансии — разбор резюме. Тексты не сохраняются."""
    await _guest_quota(db, client)
    text = resume_service.validate_text(resume_text)
    await resume_service.ensure_is_resume(text)
    if vacancy_input and vacancy_input.strip():
        vac, extract = await vacancy.resolve(vacancy_input)
        res = await get_llm().complete(system_prompt("diagnosis"), user_prompt(text, vac.text))
        if extract:
            res = LLMResult(res.text, res.tokens_in + extract.tokens_in, res.tokens_out + extract.tokens_out)
        await _record(db, "guest_diagnosis", res, client=client)
        return {"kind": "diagnosis", "title": vac.title, "employer": vac.employer,
                "text": guard.verify_diagnosis(res.text, text)}
    res = await review(text)
    await _record(db, "guest_check", res, client=client)
    return {"kind": "check", "title": None, "employer": None, "text": res.text}
