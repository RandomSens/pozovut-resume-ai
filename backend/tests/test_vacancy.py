import pytest

from app.config import get_settings
from app.services import vacancy
from app.services.errors import ServiceError
from app.services.llm import FakeProvider, LLMResult
from tests.conftest import VACANCY

PAGE = (
    "Войти Работодателям Помощь Найти работу\n"
    + VACANCY
    + "\nПохожие вакансии\nПринять cookie\n© HeadHunter"
)


def test_parse_extraction_with_fences():
    assert vacancy.parse_extraction('```json\n{"is_vacancy": true, "title": "A"}\n```') == {
        "is_vacancy": True, "title": "A"}
    assert vacancy.parse_extraction("нет json") is None


async def test_link_without_token_asks_to_copy():
    assert not get_settings().hh_app_token
    with pytest.raises(ServiceError, match="Ctrl\\+A"):
        await vacancy.resolve("https://hh.ru/vacancy/123456789")


async def test_other_site_link_rejected():
    with pytest.raises(ServiceError, match="Ссылки мы не открываем"):
        await vacancy.resolve("https://career.habr.com/vacancies/1000123")


async def test_clean_page_dump(monkeypatch):
    async def fake(self, system, user, temperature=0.3):
        assert "ИЗВЛЕЧЬ ВАКАНСИЮ" in system and "cookie" in user
        return LLMResult('{"is_vacancy": true, "title": "Backend-разработчик Python", '
                         '"employer": "Ромашка", "text": "' + VACANCY + '"}', 1000, 300)

    monkeypatch.setattr(FakeProvider, "complete", fake)
    v, cost = await vacancy.resolve(PAGE)
    assert v.title == "Backend-разработчик Python" and v.employer == "Ромашка"
    assert "cookie" not in v.text and "Kubernetes" in v.text
    assert cost.tokens_in == 1000


async def test_not_a_vacancy(monkeypatch):
    async def fake(self, system, user, temperature=0.3):
        return LLMResult('{"is_vacancy": false, "title": "", "employer": null, "text": ""}', 10, 10)

    monkeypatch.setattr(FakeProvider, "complete", fake)
    with pytest.raises(ServiceError, match="Не похоже"):
        await vacancy.resolve("Это моё резюме. " * 30)


async def test_bad_json_falls_back_to_raw(monkeypatch):
    async def fake(self, system, user, temperature=0.3):
        return LLMResult("Извините, не могу", 10, 10)

    monkeypatch.setattr(FakeProvider, "complete", fake)
    v, _ = await vacancy.resolve(VACANCY)
    assert v.title == "Backend-разработчик Python" and "Kubernetes" in v.text
