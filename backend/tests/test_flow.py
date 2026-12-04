from app.services import llm
from app.services.errors import ExternalServiceError
from tests.conftest import VACANCY


async def test_requires_login(client):
    client.cookies.clear()
    assert (await client.get("/api/me")).status_code == 401


async def test_resume_requires_consent(client):
    await client.post("/api/auth/dev", json={"tg_id": 555})
    r = await client.post("/api/resume", data={"text": "x" * 300})
    assert r.status_code == 400 and "согласие" in r.json()["detail"]


async def test_credits_then_paywall(user_client):
    """5 стартовых кредитов: диагноз (1) + адаптация (3) = 4, ещё диагноз (1) — и баланс пуст."""
    c = user_client
    d = (await c.post("/api/diagnosis", json={"vacancy": VACANCY})).json()
    assert "Покрытие" in d["diagnosis"]["text"]
    r = await c.post("/api/tailor", json={"job_id": d["job"]["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["balance"]["total"] == 1
    # повторный клик по той же вакансии — без списания
    assert (await c.post("/api/tailor", json={"job_id": d["job"]["id"]})).json()["balance"]["total"] == 1
    d = (await c.post("/api/diagnosis", json={"vacancy": VACANCY})).json()
    r = await c.post("/api/tailor", json={"job_id": d["job"]["id"]})
    assert r.status_code == 402 and "нужно 3, у вас 0" in r.json()["detail"]
    job = (await c.get(f"/api/jobs/{d['job']['id']}")).json()
    assert "diagnosis" in job and "resume" not in job and "cover" not in job  # без оплаты — только диагноз
    assert (await c.post("/api/diagnosis", json={"vacancy": VACANCY})).status_code == 402


async def test_refund_on_llm_failure(user_client, monkeypatch):
    c = user_client
    d = (await c.post("/api/diagnosis", json={"vacancy": VACANCY})).json()

    async def boom(*a, **k):
        raise ExternalServiceError("Нейросеть сейчас перегружена.")

    monkeypatch.setattr(llm.FakeProvider, "complete", boom)
    r = await c.post("/api/tailor", json={"job_id": d["job"]["id"]})
    assert r.status_code == 502
    assert (await c.get("/api/me")).json()["balance"]["total"] == 4  # диагноз списан, адаптация вернулась


async def test_foreign_job_is_hidden(user_client, client):
    d = (await user_client.post("/api/diagnosis", json={"vacancy": VACANCY})).json()
    await client.post("/api/auth/dev", json={"tg_id": 777})
    assert (await client.post("/api/tailor", json={"job_id": d["job"]["id"]})).status_code == 404


async def test_delete_data(user_client):
    c = user_client
    d = (await c.post("/api/diagnosis", json={"vacancy": VACANCY})).json()
    assert (await c.delete("/api/me/data")).status_code == 200
    me = (await c.get("/api/me")).json()
    assert me["consent"] is False and me["has_resume"] is False
    assert (await c.get(f"/api/jobs/{d['job']['id']}")).status_code == 404


async def test_docx_download(user_client):
    d = (await user_client.post("/api/diagnosis", json={"vacancy": VACANCY})).json()
    r = await user_client.get(f"/api/generations/{d['diagnosis']['id']}/docx")
    assert r.status_code == 200 and r.content[:2] == b"PK"


async def test_not_a_resume_rejected(client):
    await client.post("/api/auth/dev", json={"tg_id": 31337})
    await client.post("/api/me/consent")
    r = await client.post("/api/resume", data={"text": "НЕ РЕЗЮМЕ. " + "Инструкция к кнопке «Поправить». " * 10})
    assert r.status_code == 400 and "не похоже на резюме" in r.json()["detail"]
    assert (await client.get("/api/me")).json()["has_resume"] is False
