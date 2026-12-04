import pytest

from app.services import feed
from tests.conftest import set_user

V = lambda vid, title, req, **kw: {"vacancy": {  # noqa: E731
    "id": vid, "job-name": title, "requirements": req, "duty": kw.get("duty", "Разработка сервисов"),
    "company": {"companycode": "1027700000000", "name": kw.get("company", "ООО Тест")},
    "region": {"name": kw.get("region", "Город Москва")}, "salary_min": kw.get("salary", 100000), "salary_max": 0,
    "schedule": kw.get("schedule", "Полный рабочий день"), "requirement": {"experience": "1"},
    "vac_url": f"https://trudvsem.ru/vacancy/card/1027700000000/{vid}",
    "contact_person": "Иванова Анна", "contact_list": [{"contact_type": "Телефон", "contact_value": "+7 900"}],
}}

GOOD = "11111111-1111-1111-1111-111111111111"
WEAK = "22222222-2222-2222-2222-222222222222"
REMOTE = "33333333-3333-3333-3333-333333333333"
DATA = [
    V(GOOD, "Python-разработчик", "Python, FastAPI, PostgreSQL, Docker, Kubernetes"),
    V(WEAK, "Разработчик", "Ответственность"),
    V(REMOTE, "Backend-разработчик Python", "Python, Django, Redis, Celery", schedule="Удаленная работа"),
]
calls = []


@pytest.fixture(autouse=True)
def fake_trudvsem(monkeypatch):
    feed._cache.clear()
    feed._items.clear()

    async def fake_get(path, params):
        calls.append((path, dict(params)))
        if path.startswith("/vacancies/vacancy/"):
            vid = path.rsplit("/", 1)[1]
            return {"meta": {"total": 1}, "results": {"vacancies": [v for v in DATA if v["vacancy"]["id"] == vid]}}
        return {"meta": {"total": len(DATA)}, "results": {"vacancies": DATA}}

    monkeypatch.setattr(feed, "_get", fake_get)


def test_parse_drops_employer_contacts():
    it = feed.parse(DATA[0]["vacancy"])
    assert "Иванова" not in it.text() and "+7 900" not in it.text()
    assert "Должность: Python-разработчик" in it.text() and "Компания: ООО Тест" in it.text()


def test_match_scores_and_terms():
    resume = "Python-разработчик. FastAPI, PostgreSQL, Git."
    m = feed.match(feed.parse(DATA[0]["vacancy"]), resume)
    assert 40 <= m["score"] <= 90
    assert {"Python", "FastAPI", "PostgreSQL"} <= set(m["matched"]) and {"Docker", "Kubernetes"} <= set(m["missing"])
    assert feed.match(feed.parse(DATA[1]["vacancy"]), resume)["score"] is None  # мало требований — без процента


def test_guess_and_broader_query():
    assert feed.guess_query("Иван\n**Желаемая должность:** Бухгалтер по расчётам\n") == "Бухгалтер по расчётам"
    assert feed.guess_query("Иван Петров\nPython-разработчик\n+7 900") == "Python-разработчик"
    assert feed.guess_query("Иван Петров. Python-разработчик. ООО «Ромашка» 2021-2024") == "Python-разработчик"
    assert feed.broader_query("Python-разработчик") == "Python" and feed.broader_query("Бухгалтер") is None
    assert feed.broader_query("Главный бухгалтер") == "Главный"


async def test_feed_api_sorted_remote_and_diagnosis_once(user_client):
    c = user_client
    r = (await c.get("/api/feed", params={"q": "python"})).json()
    assert [it["id"] for it in r["items"]][0] in (GOOD, REMOTE) and r["items"][-1]["match"] is None
    assert "Москва" in r["regions"]
    assert {it["id"] for it in (await c.get("/api/feed", params={"q": "python", "remote": "true"})).json()["items"]} \
        == {REMOTE}
    calls.clear()
    await c.get("/api/feed", params={"q": "python", "region": "Москва"})
    assert calls[0][0] == "/vacancies/region/7700000000000"

    body = {"company_code": "1027700000000", "vacancy_id": GOOD}
    d1 = (await c.post("/api/feed/diagnosis", json=body)).json()
    assert d1["job"]["title"] == "Python-разработчик" and "Покрытие" in d1["diagnosis"]["text"]
    assert (await c.get("/api/me")).json()["balance"]["total"] == 4
    d2 = (await c.post("/api/feed/diagnosis", json=body)).json()  # та же вакансия — без списания
    assert d2["job"]["id"] == d1["job"]["id"] and (await c.get("/api/me")).json()["balance"]["total"] == 4


async def test_feed_requires_resume(client):
    await client.post("/api/auth/dev", json={"tg_id": 60606})
    r = await client.get("/api/feed")
    assert r.status_code == 400 and "резюме" in r.json()["detail"]


async def test_feed_diagnosis_rejects_bad_ids(user_client):
    await set_user(user_client.tg_id, credits=5)
    r = await user_client.post("/api/feed/diagnosis", json={"company_code": "../../x", "vacancy_id": "nope"})
    assert r.status_code == 404
    assert (await user_client.get("/api/me")).json()["balance"]["total"] == 5  # кредит вернулся
