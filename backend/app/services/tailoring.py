"""Пайплайн адаптации: диагноз (бесплатно), резюме + сопроводительное (1 адаптация)."""

import asyncio
import re
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Generation, GenType, Job, Resume, User
from app.logging import log
from app.services import billing, feed, guard, vacancy
from app.services import resume as resume_service
from app.services.errors import NotFound, RateLimited, ServiceError
from app.services.hh import Vacancy
from app.services.llm import LLMResult, get_llm

PROMPTS = Path(__file__).resolve().parent.parent / "prompts"


@lru_cache
def system_prompt(task: str) -> str:
    return (PROMPTS / "_rules.md").read_text("utf-8") + "\n\n" + (PROMPTS / f"{task}.md").read_text("utf-8")


def user_prompt(resume_text: str, vacancy_text: str) -> str:
    return (
        "<вакансия>\n" + vacancy_text + "\n</вакансия>\n\n"
        "<резюме>\n" + resume_text + "\n</резюме>"
    )


async def get_resume(db: AsyncSession, user: User) -> Resume | None:
    return await db.scalar(
        select(Resume).where(Resume.user_id == user.id).order_by(Resume.updated_at.desc()).limit(1)
    )


MAX_FACTS_CHARS = 6000
FACTS_HEADER = "Дополнительно со слов кандидата (ответы на уточняющие вопросы):"


def resume_source(resume: Resume) -> str:
    """Всё, что кандидат сообщил о себе: резюме + ответы на уточняющие вопросы."""
    if not resume.extra_facts:
        return resume.raw_text
    return resume.raw_text + "\n\n" + FACTS_HEADER + "\n" + resume.extra_facts


def extract_questions(diagnosis_md: str, limit: int = 5) -> list[str]:
    """Вопросы из раздела «Вопросы, которые усилят резюме» диагноза."""
    m = re.search(r"^#{1,3}\s*Вопросы[^\n]*\n(.*?)(?=^#{1,3}\s|\Z)", diagnosis_md, re.M | re.S | re.I)
    if not m:
        return []
    out = []
    for line in m.group(1).splitlines():
        q = re.sub(r"^\s*(?:\d+[.)]|[-*•])\s*", "", line).replace("**", "").strip()
        if len(q) > 5 and not re.match(r"(?i)вопросов нет", q):
            out.append(q[:300])
    return out[:limit]


async def add_answers(
    db: AsyncSession, user: User, job_id: int, answers: list[tuple[str, str]]
) -> tuple[Job, Generation]:
    """Сохраняет ответы как факты о кандидате и пересчитывает диагноз по этой вакансии."""
    job = await db.get(Job, job_id)
    if not job or job.user_id != user.id:
        raise NotFound("Вакансия не найдена.")
    resume = await _require_resume(db, user)
    lines = [f"— {q.strip()[:300]}\n  Ответ: {a.strip()[:1000]}" for q, a in answers if a.strip()]
    if not lines:
        raise ServiceError("Ответьте хотя бы на один вопрос.")
    await check_rate_limit(db, user)
    facts = "\n".join(filter(None, [resume.extra_facts, *lines]))
    if len(facts) > MAX_FACTS_CHARS:  # самые старые уточнения отбрасываем
        facts = facts[-MAX_FACTS_CHARS:].split("\n— ", 1)[-1]
        facts = "— " + facts if not facts.startswith("— ") else facts
    resume.extra_facts = facts
    resume.updated_at = datetime.now(UTC)
    gen = await _generate(db, user, job, GenType.diagnosis, resume_source(resume))
    await db.commit()
    log.info("answers_added", user_id=user.id, job_id=job.id, count=len(lines))
    return job, gen


async def clear_facts(db: AsyncSession, user: User) -> None:
    resume = await get_resume(db, user)
    if resume and resume.extra_facts:
        resume.extra_facts = None
        resume.updated_at = datetime.now(UTC)
        await db.commit()


async def save_resume(db: AsyncSession, user: User, text: str) -> Resume:
    if user.pd_consent_at is None:
        raise ServiceError("Сначала дайте согласие на обработку персональных данных.")
    await resume_service.ensure_is_resume(text)
    resume = await get_resume(db, user)
    if resume:
        resume.raw_text = text
        resume.updated_at = datetime.now(UTC)
    else:
        resume = Resume(user_id=user.id, raw_text=text)
        db.add(resume)
    await db.commit()
    return resume


async def check_rate_limit(db: AsyncSession, user: User) -> None:
    since = datetime.now(UTC) - timedelta(minutes=1)
    n = await db.scalar(
        select(func.count(Generation.id)).where(
            Generation.user_id == user.id, Generation.created_at >= since,
            Generation.type != GenType.cover,  # адаптация = resume + cover, считаем как одну операцию
        )
    )
    if (n or 0) >= get_settings().rate_limit_per_minute:
        raise RateLimited("Слишком много запросов. Подождите минуту.")


async def _generate(
    db: AsyncSession, user: User, job: Job, gtype: GenType, resume_text: str, extra: LLMResult | None = None
) -> Generation:
    """extra — вспомогательный вызов LLM (очистка вакансии), его токены учитываем в этой генерации."""
    result: LLMResult = await get_llm().complete(
        system_prompt(gtype.value), user_prompt(resume_text, job.raw_json["_text"])
    )
    if extra:
        result = LLMResult(result.text, result.tokens_in + extra.tokens_in, result.tokens_out + extra.tokens_out)
    if gtype == GenType.diagnosis:  # подтверждения без опоры на резюме → ❌, процент считаем сами
        result = LLMResult(guard.verify_diagnosis(result.text, resume_text), result.tokens_in, result.tokens_out)
    gen = Generation(
        user_id=user.id,
        job_id=job.id,
        type=gtype,
        output_text=result.text,
        tokens_in=result.tokens_in,
        tokens_out=result.tokens_out,
        cost_rub=result.cost_rub,
        created_at=datetime.now(UTC),  # те же часы, что у resume.updated_at — сравниваем их в tailor()
    )
    db.add(gen)
    # не логируем тексты резюме: только метрики
    log.info("generation", user_id=user.id, type=gtype.value, tokens_in=result.tokens_in,
             tokens_out=result.tokens_out, cost_rub=result.cost_rub)
    return gen


async def _require_resume(db: AsyncSession, user: User) -> Resume:
    resume = await get_resume(db, user)
    if not resume:
        raise ServiceError("Сначала загрузите резюме.")
    return resume


async def diagnose(db: AsyncSession, user: User, vacancy_input: str | Vacancy) -> tuple[Job, Generation]:
    """Диагноз (cost_diagnosis кредитов). vacancy_input — скопированный текст вакансии (или ссылка hh)
    либо уже разобранная вакансия из ленты (тогда очистка через LLM не нужна).

    Создаёт запись вакансии (job) для последующей адаптации. При любой ошибке кредиты возвращаются.
    """
    resume = await _require_resume(db, user)
    await check_rate_limit(db, user)
    spent = await billing.spend(db, user, get_settings().cost_diagnosis)  # бросает PaymentRequired
    try:
        if isinstance(vacancy_input, Vacancy):
            vac, extract_cost = vacancy_input, None
        else:
            vac, extract_cost = await vacancy.resolve(vacancy_input)
        job = Job(
            user_id=user.id,
            hh_vacancy_id=vac.hh_id,
            title=vac.title[:512],
            employer=vac.employer,
            raw_json={**vac.raw, "_text": vac.text},
        )
        db.add(job)
        await db.flush()
        gen = await _generate(db, user, job, GenType.diagnosis, resume_source(resume), extract_cost)
        await db.commit()
    except Exception:
        await billing.refund(db, user, spent)
        raise
    return job, gen


def audit_prompt(resume_text: str, vacancy_text: str, draft: str) -> str:
    return (
        "<исходное резюме>\n" + resume_text + "\n</исходное резюме>\n\n"
        "<вакансия>\n" + vacancy_text + "\n</вакансия>\n\n"
        "<текст для проверки>\n" + draft + "\n</текст для проверки>"
    )


async def _audited(resume_text: str, vacancy_text: str, draft: LLMResult) -> LLMResult:
    """Второй проход: вычищает утверждения, которых нет в исходном резюме."""
    try:
        fixed = await get_llm().complete(
            PROMPTS.joinpath("audit.md").read_text("utf-8"), audit_prompt(resume_text, vacancy_text, draft.text), 0.0
        )
    except ServiceError:
        log.warning("audit_failed")  # лучше отдать черновик, чем ничего; guard ниже всё равно сработает
        return draft
    text = fixed.text.strip()
    if len(text) < len(draft.text) * 0.5:  # модель вернула огрызок или комментарий вместо текста
        log.warning("audit_suspicious", draft_len=len(draft.text), fixed_len=len(text))
        text = draft.text
    return LLMResult(text, draft.tokens_in + fixed.tokens_in, draft.tokens_out + fixed.tokens_out)


async def generate_tailored(resume_text: str, vacancy_text: str) -> tuple[LLMResult, LLMResult, list[str]]:
    """Резюме + письмо: черновики → проверка фактов → страховка по навыкам. Без БД — общий для eval."""
    up = user_prompt(resume_text, vacancy_text)
    r, c = await asyncio.gather(
        get_llm().complete(system_prompt("resume"), up),
        get_llm().complete(system_prompt("cover"), up, 0.5),
    )
    r, c = await asyncio.gather(_audited(resume_text, vacancy_text, r), _audited(resume_text, vacancy_text, c))
    cleaned, removed = guard.strip_unsupported_skills(r.text, resume_text, vacancy_text)
    cleaned = guard.clean_resume_output(guard.fix_contacts(cleaned, resume_text))
    return LLMResult(cleaned, r.tokens_in, r.tokens_out), c, removed


def _resume_changed_since(resume: Resume, gen: Generation) -> bool:
    """Резюме или уточнения обновились после генерации — повторная адаптация имеет смысл (и стоит адаптацию)."""
    changed, made = billing._aware(resume.updated_at), billing._aware(gen.created_at)
    return bool(changed and made and changed > made)


async def tailor(db: AsyncSession, user: User, job_id: int) -> tuple[Generation, Generation]:
    """Адаптированное резюме + сопроводительное. Списывает cost_adaptation кредитов; при сбое — возврат."""
    job = await db.get(Job, job_id)
    if not job or job.user_id != user.id:
        raise NotFound("Вакансия не найдена. Начните с диагноза.")
    resume = await _require_resume(db, user)
    existing = await job_generations(db, user, job_id)
    if "resume" in existing and "cover" in existing and not _resume_changed_since(resume, existing["resume"]):
        return existing["resume"], existing["cover"]  # повторный клик — без второго списания
    await check_rate_limit(db, user)

    spent = await billing.spend(db, user, get_settings().cost_adaptation)  # бросает PaymentRequired
    try:
        r, c, removed = await generate_tailored(resume_source(resume), job.raw_json["_text"])
    except Exception:
        await billing.refund(db, user, spent)
        raise
    if removed:  # только счётчик: сами навыки могут нести персональные данные
        log.warning("guard_removed_skills", user_id=user.id, job_id=job.id, count=len(removed))
    gens = []
    for gtype, res in ((GenType.resume, r), (GenType.cover, c)):
        gen = Generation(user_id=user.id, job_id=job.id, type=gtype, output_text=res.text,
                         tokens_in=res.tokens_in, tokens_out=res.tokens_out, cost_rub=res.cost_rub,
                         created_at=datetime.now(UTC))
        db.add(gen)
        gens.append(gen)
        log.info("generation", user_id=user.id, type=gtype.value, tokens_in=res.tokens_in,
                 tokens_out=res.tokens_out, cost_rub=res.cost_rub, credits=spent.sub + spent.credits)
    await db.commit()
    return gens[0], gens[1]


async def list_history(db: AsyncSession, user: User, limit: int = 20) -> list[Job]:
    return list(
        (await db.scalars(
            select(Job).where(Job.user_id == user.id).order_by(Job.created_at.desc()).limit(limit)
        )).all()
    )


async def job_generations(db: AsyncSession, user: User, job_id: int) -> dict[str, Generation]:
    rows = (await db.scalars(
        select(Generation).where(Generation.job_id == job_id, Generation.user_id == user.id)
        .order_by(Generation.created_at, Generation.id)
    )).all()
    return {g.type.value: g for g in rows}  # последняя генерация каждого типа


async def delete_job(db: AsyncSession, user: User, job_id: int) -> None:
    job = await db.get(Job, job_id)
    if not job or job.user_id != user.id:
        raise NotFound("Вакансия не найдена.")
    await db.execute(delete(Generation).where(Generation.job_id == job.id))
    await db.delete(job)
    await db.commit()


async def delete_resume(db: AsyncSession, user: User) -> None:
    await db.execute(delete(Resume).where(Resume.user_id == user.id))
    await db.commit()


def revise_prompt(resume_text: str, vacancy_text: str, current: str, wish: str) -> str:
    return (
        "<исходное резюме>\n" + resume_text + "\n</исходное резюме>\n\n"
        "<вакансия>\n" + vacancy_text + "\n</вакансия>\n\n"
        "<текущий текст>\n" + current + "\n</текущий текст>\n\n"
        "<пожелание кандидата>\n" + wish + "\n</пожелание кандидата>"
    )


async def revise(db: AsyncSession, user: User, gen_id: int, wish: str) -> Generation:
    """Новая версия резюме или письма по пожеланию. Бесплатно, но не больше revisions_per_job на вакансию."""
    wish = wish.strip()
    if len(wish) < 3:
        raise ServiceError("Напишите, что поправить: например, «короче» или «акцент на руководстве командой».")
    gen = await db.get(Generation, gen_id)
    if not gen or gen.user_id != user.id or gen.type == GenType.diagnosis:
        raise NotFound("Не нашёл, что править.")
    job = await db.get(Job, gen.job_id)
    used = int(job.raw_json.get("_revisions", 0))
    if used >= get_settings().revisions_per_job:
        raise ServiceError("Правки для этой вакансии закончились. Отредактируйте текст вручную на сайте "
                           "или пришлите вакансию заново.")
    resume = await _require_resume(db, user)
    await check_rate_limit(db, user)
    source, vac_text = resume_source(resume), job.raw_json["_text"]
    draft = await get_llm().complete(
        system_prompt("revise"),
        revise_prompt(source, vac_text, gen.output_text, wish[:500]), 0.4,
    )
    res = await _audited(source, vac_text, draft)
    text = res.text
    if gen.type == GenType.cover:  # письмо уходит работодателю — служебные пометки модели вырезаем
        text = guard.strip_service_notes(text)
    if gen.type == GenType.resume:
        text, removed = guard.strip_unsupported_skills(text, source, vac_text)
        text = guard.clean_resume_output(guard.fix_contacts(text, source))
        if removed:
            log.warning("guard_removed_skills", user_id=user.id, job_id=job.id, count=len(removed))
    new = Generation(user_id=user.id, job_id=job.id, type=gen.type, output_text=text,
                     tokens_in=res.tokens_in, tokens_out=res.tokens_out, cost_rub=res.cost_rub,
                     created_at=datetime.now(UTC))
    db.add(new)
    job.raw_json = {**job.raw_json, "_revisions": used + 1}  # новый dict — иначе SQLAlchemy не заметит
    await db.commit()
    log.info("revision", user_id=user.id, job_id=job.id, type=gen.type.value, n=used + 1,
             tokens_in=res.tokens_in, tokens_out=res.tokens_out)
    return new


def revisions_left(job: Job) -> int:
    return max(0, get_settings().revisions_per_job - int(job.raw_json.get("_revisions", 0)))


async def interview(db: AsyncSession, user: User, job_id: int) -> Generation:
    """Вопросы к собеседованию по вакансии и честные ответы на фактах резюме (cost_interview кредитов).

    Повторный запрос без изменений резюме — бесплатно возвращает готовое.
    """
    job = await db.get(Job, job_id)
    if not job or job.user_id != user.id:
        raise NotFound("Вакансия не найдена. Начните с диагноза.")
    resume = await _require_resume(db, user)
    existing = (await job_generations(db, user, job_id)).get("interview")
    if existing and not _resume_changed_since(resume, existing):
        return existing
    await check_rate_limit(db, user)
    spent = await billing.spend(db, user, get_settings().cost_interview)
    try:
        source, vac_text = resume_source(resume), job.raw_json["_text"]
        draft = await get_llm().complete(system_prompt("interview"), user_prompt(source, vac_text), 0.4)
        res = await _audited(source, vac_text, draft)  # подсказанные ответы — тоже только на фактах
        res = LLMResult(guard.clean_interview(res.text), res.tokens_in, res.tokens_out)
    except Exception:
        await billing.refund(db, user, spent)
        raise
    gen = Generation(user_id=user.id, job_id=job.id, type=GenType.interview, output_text=res.text,
                     tokens_in=res.tokens_in, tokens_out=res.tokens_out, cost_rub=res.cost_rub,
                     created_at=datetime.now(UTC))
    db.add(gen)
    await db.commit()
    log.info("generation", user_id=user.id, type="interview", tokens_in=res.tokens_in, tokens_out=res.tokens_out,
             cost_rub=res.cost_rub)
    return gen


async def diagnose_from_feed(
    db: AsyncSession, user: User, company_code: str, vacancy_id: str
) -> tuple[Job, Generation]:
    """Диагноз вакансии из ленты. Уже разобранная вакансия — без повторного списания."""
    for job in await list_history(db, user, limit=200):
        if (job.raw_json or {}).get("source") == "trudvsem" and job.raw_json.get("id") == vacancy_id:
            gens = await job_generations(db, user, job.id)
            if "diagnosis" in gens:
                return job, gens["diagnosis"]
    item = await feed.get_item(company_code, vacancy_id)
    return await diagnose(db, user, item.to_vacancy())
