"""Вакансия из того, что прислал пользователь: скопированный текст страницы или ссылка hh.ru.

Основной путь — текст: пользователь копирует страницу вакансии (Ctrl+A → Ctrl+C) с любого сайта,
LLM вырезает из неё меню, баннеры и прочий мусор. Ссылка hh.ru работает, только если задан
HH_APP_TOKEN: с 15.12.2025 hh выдаёт доступ к API лишь приложениям работодателей.
"""

import json
import re
from functools import lru_cache
from pathlib import Path

from app.config import get_settings
from app.logging import log
from app.services import hh
from app.services.errors import ServiceError
from app.services.hh import Vacancy
from app.services.llm import LLMResult, get_llm

MAX_INPUT_CHARS = 30000
COPY_HINT = (
    "Откройте вакансию, выделите всю страницу (Ctrl+A или «Выбрать всё»), скопируйте и вставьте сюда — "
    "лишнее мы уберём сами."
)


@lru_cache
def _prompt() -> str:
    return (Path(__file__).resolve().parent.parent / "prompts" / "extract_vacancy.md").read_text("utf-8")


def parse_extraction(raw: str) -> dict | None:
    """Достаёт JSON из ответа модели (бывает обёрнут в ```json или с текстом вокруг)."""
    start, end = raw.find("{"), raw.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(raw[start : end + 1], strict=False)  # модели часто ставят \n прямо в строках
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def looks_like_link(value: str) -> bool:
    return len(value) < 300 and bool(re.match(r"^\s*(https?://|www\.|\S+\.\S+/)\S*\s*$", value))


async def from_text(text: str) -> tuple[Vacancy, LLMResult | None]:
    text = text.strip()[:MAX_INPUT_CHARS]
    if len(text) < 200:
        raise ServiceError("Текста слишком мало для вакансии. " + COPY_HINT)
    try:
        result = await get_llm().complete(_prompt(), "<страница>\n" + text + "\n</страница>", temperature=0.0)
    except ServiceError:
        log.warning("vacancy_extract_failed")
        return hh.parse_vacancy_text(text), None
    data = parse_extraction(result.text)
    if data is None:
        log.warning("vacancy_extract_bad_json")
        return hh.parse_vacancy_text(text), result
    if data.get("is_vacancy") is False:
        raise ServiceError("Не похоже на текст вакансии. " + COPY_HINT)
    clean = str(data.get("text") or "").strip()
    if len(clean) < 100:  # модель вернула огрызок — надёжнее отдать исходный текст
        clean = text
    title = str(data.get("title") or "").strip()[:200] or hh.parse_vacancy_text(clean).title
    employer = str(data.get("employer") or "").strip()[:200] or None
    if employer and employer.lower() == "null":
        employer = None
    parts = [f"Должность: {title}"] + ([f"Компания: {employer}"] if employer else []) + ["", clean]
    return Vacancy(title=title, text="\n".join(parts)[:20000], employer=employer, raw={"source": "pasted"}), result


async def resolve(value: str) -> tuple[Vacancy, LLMResult | None]:
    value = value.strip()
    vid = hh.extract_vacancy_id(value) if len(value) < 300 else None
    if vid:
        if not get_settings().hh_app_token:
            raise ServiceError("По ссылке текст вакансии не получить. " + COPY_HINT)
        return await hh.fetch_vacancy(vid), None
    if looks_like_link(value):
        raise ServiceError("Ссылки мы не открываем. " + COPY_HINT)
    return await from_text(value)
