"""Приём резюме: текст / PDF / DOCX → нормализованный текст."""

import io
import re

from app.config import get_settings
from app.logging import log
from app.services.errors import ServiceError

MAX_FILE_BYTES = 10 * 1024 * 1024


def normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _from_pdf(data: bytes) -> str:
    import pdfplumber

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def _from_docx(data: bytes) -> str:
    import docx

    d = docx.Document(io.BytesIO(data))
    return "\n".join(p.text for p in d.paragraphs)


def extract_text(data: bytes, filename: str) -> str:
    if len(data) > MAX_FILE_BYTES:
        raise ServiceError("Файл больше 10 МБ. Пришлите резюме поменьше или текстом.")
    name = filename.lower()
    try:
        if name.endswith(".pdf"):
            text = _from_pdf(data)
        elif name.endswith(".docx"):
            text = _from_docx(data)
        elif name.endswith((".txt", ".md")):
            text = data.decode("utf-8", errors="replace")
        else:
            raise ServiceError("Поддерживаются PDF, DOCX и TXT.")
    except ServiceError:
        raise
    except Exception:
        raise ServiceError("Не удалось прочитать файл. Пришлите другой файл или вставьте текст.") from None
    return validate_text(text)


def validate_text(text: str) -> str:
    text = normalize(text)
    if len(text) < 200:
        raise ServiceError(
            "Не вижу резюме: текста слишком мало. Если PDF — это скан, вставьте текст вручную."
        )
    return text[: get_settings().max_resume_chars]


async def ensure_is_resume(text: str) -> None:
    """Отсекаем то, что резюме не является (статья, вакансия, переписка): иначе диагноз сочиняет «опыт».

    Если проверка недоступна (LLM упал, ответ не JSON) — не блокируем пользователя.
    """
    from app.services.llm import get_llm
    from app.services.tailoring import PROMPTS
    from app.services.vacancy import parse_extraction

    try:
        r = await get_llm().complete((PROMPTS / "is_resume.md").read_text("utf-8"),
                                     "<текст>\n" + text[:4000] + "\n</текст>", temperature=0.0)
    except ServiceError:
        log.warning("resume_check_failed")
        return
    data = parse_extraction(r.text) or {}
    if data.get("is_resume") is False:
        looks = str(data.get("looks_like") or "").strip()[:60]
        log.info("resume_rejected", looks_like=looks)
        raise ServiceError(
            "Это не похоже на резюме" + (f" — скорее на «{looks}»" if looks else "") + ". "
            "Пришлите своё резюме: опыт работы или учёбы, проекты, навыки. Можно файлом PDF/DOCX или текстом."
        )
