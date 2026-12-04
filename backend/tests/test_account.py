from tests.conftest import VACANCY
from tests.test_billing import _pay, fake_yookassa  # noqa: F401 — фикстура мока ЮKassa


async def test_email_set_and_validate(user_client):
    c = user_client
    assert (await c.put("/api/me/email", json={"email": "плохой"})).status_code == 400
    assert (await c.put("/api/me/email", json={"email": "me@mail.ru"})).json()["receipt_email"] == "me@mail.ru"
    assert (await c.get("/api/me")).json()["receipt_email"] == "me@mail.ru"
    assert (await c.put("/api/me/email", json={"email": ""})).json()["receipt_email"] is None


async def test_payments_history(user_client):
    await _pay(user_client)
    rows = (await user_client.get("/api/payments")).json()
    assert len(rows) == 1 and rows[0]["status"] == "pending" and rows[0]["amount_rub"] == 390
    assert rows[0]["product"] == "Pro на месяц"


async def test_delete_job_and_resume(user_client, client):
    c = user_client
    d = (await c.post("/api/diagnosis", json={"vacancy": VACANCY})).json()
    jid = d["job"]["id"]
    assert (await c.delete(f"/api/jobs/{jid}")).status_code == 200
    assert (await c.get(f"/api/jobs/{jid}")).status_code == 404
    assert jid not in [j["id"] for j in (await c.get("/api/jobs")).json()]
    assert (await c.delete("/api/resume")).status_code == 200
    assert (await c.get("/api/me")).json()["has_resume"] is False


async def test_cannot_delete_foreign_job(user_client, client):
    d = (await user_client.post("/api/diagnosis", json={"vacancy": VACANCY})).json()
    client.cookies.clear()
    await client.post("/api/auth/dev", json={"tg_id": 8888})
    assert (await client.delete(f"/api/jobs/{d['job']['id']}")).status_code == 404
