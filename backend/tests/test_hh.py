import asyncio

import pytest

from app.services.errors import ServiceError
from app.services.hh import extract_vacancy_id, parse_vacancy_text, strip_html, vacancy_from_json


@pytest.mark.parametrize("value,expected", [
    ("https://hh.ru/vacancy/123456789", "123456789"),
    ("https://spb.hh.ru/vacancy/12345678?from=search", "12345678"),
    ("hh.kz/vacancy/1234567/", "1234567"),
    ("98765432", "98765432"),
    ("https://hh.ru/employer/123", None),
    ("просто текст", None),
])
def test_extract_vacancy_id(value, expected):
    assert extract_vacancy_id(value) == expected


def test_vacancy_from_json():
    v = vacancy_from_json({
        "id": "42", "name": "Python-разработчик", "employer": {"name": "Ромашка"},
        "key_skills": [{"name": "Python"}, {"name": "PostgreSQL"}],
        "description": "<p>Ищем <strong>разработчика</strong></p><ul><li>FastAPI</li></ul>",
        "experience": {"name": "От 3 до 6 лет"},
    })
    assert v.hh_id == "42" and v.employer == "Ромашка"
    assert "Ключевые навыки: Python, PostgreSQL" in v.text
    assert "• FastAPI" in v.text and "<" not in v.text


def test_strip_html_entities():
    assert strip_html("a&nbsp;&amp;<br>b") == "a\xa0&\nb"


def test_short_pasted_vacancy_rejected():
    with pytest.raises(ServiceError):
        parse_vacancy_text("коротко")


def test_pasted_vacancy_title_is_short():
    v = parse_vacancy_text("Backend-разработчик Python. Компания ищет разработчика. " + "Требования: Python. " * 20)
    assert v.title == "Backend-разработчик Python"


async def test_gigachat_bad_key_not_retried(monkeypatch):
    from gigachat.exceptions import ResponseError

    from app.services import llm
    from app.services.errors import ExternalServiceError

    calls = []
    p = llm.GigaChatProvider.__new__(llm.GigaChatProvider)

    class Client:
        async def achat(self, chat):
            calls.append(1)
            raise ResponseError("https://ngw", 400, b"Invalid credentials", {})

    p._client = Client()
    p._slots = asyncio.Semaphore(1)
    with pytest.raises(ExternalServiceError, match="недоступна"):
        await p.complete("s", "u")
    assert len(calls) == 1



async def test_gigachat_quota_not_retried():
    from gigachat.exceptions import ResponseError

    from app.services import llm
    from app.services.errors import ExternalServiceError

    calls = []
    p = llm.GigaChatProvider.__new__(llm.GigaChatProvider)

    class Client:
        async def achat(self, chat):
            calls.append(1)
            raise ResponseError("https://gigachat", 402, b"Payment Required", {})

    p._client, p._slots = Client(), asyncio.Semaphore(1)
    with pytest.raises(ExternalServiceError):
        await p.complete("s", "u")
    assert len(calls) == 1
