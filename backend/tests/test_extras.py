from app.config import get_settings
from tests.conftest import RESUME, VACANCY


async def test_guest_diagnosis_check_consent_and_quota(client):
    client.cookies.clear()
    form = {"text": RESUME, "consent": "true"}
    r = await client.post("/api/guest/check", data={**form, "consent": "false"})
    assert r.status_code == 400 and "согласие" in r.json()["detail"]

    r = (await client.post("/api/guest/check", data={**form, "vacancy": VACANCY})).json()
    assert r["kind"] == "diagnosis" and "Покрытие" in r["text"]
    r = (await client.post("/api/guest/check", data=form)).json()
    assert r["kind"] == "check" and "Главное" in r["text"]
    # лимит на IP — дальше просим войти
    r = await client.post("/api/guest/check", data=form)
    assert r.status_code == 429 and "Войдите через Telegram" in r.json()["detail"]
    assert get_settings().guest_daily_per_client == 2


async def test_guest_rejects_not_a_resume(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "guest_daily_per_client", 100)
    r = await client.post("/api/guest/check", data={"text": "НЕ РЕЗЮМЕ. " + "рецепт борща " * 30, "consent": "true"})
    assert r.status_code == 400 and "не похоже на резюме" in r.json()["detail"]


async def test_resume_check_first_free_then_paid(user_client):
    c = user_client
    r = (await c.post("/api/resume/check")).json()
    assert "Главное" in r["text"] and r["balance"]["total"] == 5 and r["balance"]["free_checks_left"] == 0
    r = (await c.post("/api/resume/check")).json()
    assert r["balance"]["total"] == 3


async def test_interview_cost_repeat_and_ownership(user_client, client):
    c = user_client
    jid = (await c.post("/api/diagnosis", json={"vacancy": VACANCY})).json()["job"]["id"]
    r = (await c.post(f"/api/jobs/{jid}/interview")).json()
    assert r["gen"]["type"] == "interview" and "Вопросы о пробелах" in r["gen"]["text"]
    assert r["balance"]["total"] == 3  # 5 − диагноз − собеседование
    again = (await c.post(f"/api/jobs/{jid}/interview")).json()
    assert again["gen"]["id"] == r["gen"]["id"] and again["balance"]["total"] == 3
    assert (await c.get(f"/api/jobs/{jid}")).json()["interview"]["id"] == r["gen"]["id"]
    client.cookies.clear()
    await client.post("/api/auth/dev", json={"tg_id": 70707})
    assert (await client.post(f"/api/jobs/{jid}/interview")).status_code == 404
