"""Клиент hh.ru API — необязательный путь.

С 15.12.2025 hh выдаёт доступ к API только приложениям работодателей, анонимные запросы к
/vacancies отвечают 403. Работает, только если задан HH_APP_TOKEN. Основной путь —
скопированный текст вакансии (app/services/vacancy.py).
"""

import asyncio
import html
import re
from dataclasses import dataclass, field

import httpx

from app.config import get_settings
from app.logging import log
from app.services.errors import ExternalServiceError, ServiceError

API = "https://api.hh.ru"
_ID_RE = re.compile(r"(?:hh\.[a-z]+/vacancy/|^)(\d{5,12})(?:[/?#]|$)")


@dataclass
class Vacancy:
    title: str
    text: str  # нормализованный текст для промпта
    employer: str | None = None
    hh_id: str | None = None
    key_skills: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)


def extract_vacancy_id(value: str) -> str | None:
    """Достаёт id из ссылки hh.ru/vacancy/{id} (любой поддомен) или из голого id."""
    m = _ID_RE.search(value.strip())
    return m.group(1) if m else None


def strip_html(s: str) -> str:
    s = re.sub(r"<\s*(br|/p|/li|/h\d)\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<li[^>]*>", "• ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def vacancy_from_json(d: dict) -> Vacancy:
    skills = [k["name"] for k in d.get("key_skills") or [] if k.get("name")]
    employer = (d.get("employer") or {}).get("name")
    parts = [f"Должность: {d.get('name', '')}"]
    if employer:
        parts.append(f"Компания: {employer}")
    if exp := (d.get("experience") or {}).get("name"):
        parts.append(f"Требуемый опыт: {exp}")
    if sched := (d.get("schedule") or {}).get("name"):
        parts.append(f"График: {sched}")
    if skills:
        parts.append("Ключевые навыки: " + ", ".join(skills))
    parts.append("\nОписание:\n" + strip_html(d.get("description") or ""))
    return Vacancy(
        title=d.get("name") or "Вакансия",
        text="\n".join(parts),
        employer=employer,
        hh_id=str(d.get("id")) if d.get("id") else None,
        key_skills=skills,
        raw=d,
    )


def parse_vacancy_text(text: str) -> Vacancy:
    text = text.strip()
    if len(text) < 200:
        raise ServiceError("Текст вакансии слишком короткий. Вставьте описание целиком.")
    first = re.split(r"(?<=[.!?])\s", text.splitlines()[0], maxsplit=1)[0].rstrip(".")
    title = first if len(first) <= 100 else first[:97].rstrip() + "…"
    return Vacancy(title=title, text=text[:20000], raw={"source": "pasted"})


async def fetch_vacancy(vacancy_id: str, retries: int = 3) -> Vacancy:
    s = get_settings()
    headers = {"User-Agent": s.hh_user_agent, "HH-User-Agent": s.hh_user_agent}
    if s.hh_app_token:
        headers["Authorization"] = f"Bearer {s.hh_app_token}"
    delay = 1.0
    async with httpx.AsyncClient(base_url=API, timeout=15, headers=headers) as client:
        for attempt in range(retries):
            try:
                r = await client.get(f"/vacancies/{vacancy_id}")
            except httpx.HTTPError as e:
                log.warning("hh_network_error", error=str(e), attempt=attempt)
                await asyncio.sleep(delay)
                delay *= 2
                continue
            if r.status_code == 200:
                return vacancy_from_json(r.json())
            if r.status_code == 404:
                raise ServiceError("Вакансия не найдена — возможно, она в архиве или удалена.")
            if r.status_code == 429:
                await asyncio.sleep(float(r.headers.get("Retry-After", delay)))
                delay *= 2
                continue
            if r.status_code in (401, 403):
                log.warning("hh_forbidden", status=r.status_code, has_token=bool(s.hh_app_token))
                raise ExternalServiceError(
                    "hh.ru не отдал вакансию по ссылке. Скопируйте текст вакансии со страницы и вставьте его сюда."
                )
            log.warning("hh_bad_status", status=r.status_code)
            await asyncio.sleep(delay)
            delay *= 2
    raise ExternalServiceError(
        "hh.ru сейчас не отвечает. Попробуйте позже или вставьте текст вакансии."
    )
