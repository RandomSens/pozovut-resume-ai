import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

from app.config import get_settings
from app.db.models import Plan, Product
from app.services import billing
from tests.conftest import VACANCY, set_user

created: list[dict] = []
provider_status: dict[str, str] = {}
last_pid = [""]


@pytest.fixture(autouse=True)
def fake_yookassa(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"].startswith("Basic ")
        if request.method == "POST":
            import json
            body = json.loads(request.content)
            assert request.headers["Idempotence-Key"]
            pid = f"yk-{uuid.uuid4().hex[:12]}"  # уникально и между запусками на постоянной тестовой БД
            created.append(body)
            last_pid[0] = pid
            provider_status[pid] = "pending"
            return httpx.Response(200, json={"id": pid, "status": "pending",
                                             "confirmation": {"type": "redirect", "confirmation_url": "https://pay"}})
        pid = request.url.path.rsplit("/", 1)[1]
        return httpx.Response(200, json={"id": pid, "status": provider_status[pid]})

    fake = SimpleNamespace(HTTPError=httpx.HTTPError,
                           AsyncClient=lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(billing, "httpx", fake)


def test_payment_request_has_sbp_and_receipt():
    body = billing.build_payment_request(Product.pro_1m, "a@b.ru", "https://x/app", "redirect")
    assert body["payment_method_data"] == {"type": "sbp"} and body["capture"] is True
    item = body["receipt"]["items"][0]
    assert body["receipt"]["customer"]["email"] == "a@b.ru"
    assert item["amount"]["value"] == "390.00" == body["amount"]["value"]
    assert billing.build_payment_request(Product.pack_50, "a@b.ru", "", "qr")["confirmation"] == {"type": "qr"}


def test_catalog_matches_settings():
    cat = billing.catalog()
    assert [p["title"] for p in cat["plans"]] == ["Pro", "Premium"]
    pro = cat["plans"][0]
    assert pro["month"]["price_rub"] == 390 and pro["half_year"]["price_rub"] == 1790 and pro["credits"] == 120
    assert cat["pack"] == {"product": "pack_50", "credits": 50, "price_rub": 150}
    assert cat["auto_renew"] is False and cat["costs"]["adaptation"] == 3


async def _pay(c, product="pro_1m"):
    r = await c.post("/api/billing/pay", json={"product": product, "email": "me@example.ru"})
    assert r.status_code == 200, r.text
    return r.json()["payment_id"], last_pid[0]


async def _webhook(c, pid, event="payment.succeeded"):
    return await c.post("/api/webhook/yookassa", json={"event": event, "object": {"id": pid}})


async def _balance(c):
    return (await c.get("/api/me")).json()["balance"]


async def test_pack_requires_subscription(user_client):
    r = await user_client.post("/api/billing/pay", json={"product": "pack_50", "email": "me@example.ru"})
    assert r.status_code == 400 and "активной подписке" in r.json()["detail"]
    r = await user_client.post("/api/billing/pay", json={"product": "pack_25", "email": "me@example.ru"})
    assert r.status_code == 400  # устаревший продукт не продаём


async def test_subscription_webhook_once_and_forged(user_client):
    c = user_client
    _, pid = await _pay(c)
    await _webhook(c, pid)  # подделка: API ЮKassa говорит pending — ничего не меняем
    assert (await _balance(c))["plan"] == "free"
    provider_status[pid] = "succeeded"
    await _webhook(c, pid)
    await _webhook(c, pid)  # повтор
    b = await _balance(c)
    assert b["plan"] == "pro" and b["sub_credits"] == 120 and b["credits"] == 5 and b["total"] == 125
    # пакет — теперь можно, начисляется один раз
    _, pid2 = await _pay(c, "pack_50")
    provider_status[pid2] = "succeeded"
    await _webhook(c, pid2)
    await _webhook(c, pid2)
    assert (await _balance(c))["credits"] == 55


async def test_half_year_premium_and_poll(user_client):
    c = user_client
    payment_id, pid = await _pay(c, "premium_6m")
    provider_status[pid] = "succeeded"
    r = (await c.get(f"/api/billing/payments/{payment_id}")).json()  # вебхук ещё не пришёл
    b = r["balance"]
    assert r["status"] == "succeeded" and b["plan"] == "premium" and b["sub_credits"] == 300
    days = (datetime.fromisoformat(b["plan_expires_at"]) - datetime.now(UTC)).days
    assert 178 <= days <= 180
    assert b["sub_renews_at"] is not None  # кредиты обновятся через 30 дней, подписка — дольше


async def test_spend_order_period_refresh_and_expiry(user_client):
    c = user_client
    await set_user(c.tg_id, plan=Plan.pro, plan_expires_at=datetime.now(UTC) + timedelta(days=40),
                   sub_period_start=datetime.now(UTC), sub_credits=2, credits=5)
    await c.post("/api/diagnosis", json={"vacancy": VACANCY})
    b = await _balance(c)
    assert b["sub_credits"] == 1 and b["credits"] == 5  # сначала кредиты подписки
    d = (await c.post("/api/diagnosis", json={"vacancy": VACANCY})).json()
    await c.post("/api/tailor", json={"job_id": d["job"]["id"]})
    b = await _balance(c)
    assert b["sub_credits"] == 0 and b["credits"] == 2  # остаток — из своих
    # прошёл период — кредиты подписки снова полные, свои на месте
    await set_user(c.tg_id, sub_period_start=datetime.now(UTC) - timedelta(days=31))
    b = await _balance(c)
    assert b["sub_credits"] == 120 and b["credits"] == 2
    # подписка кончилась — кредиты подписки сгорают, свои остаются
    await set_user(c.tg_id, plan_expires_at=datetime.now(UTC) - timedelta(days=1))
    b = await _balance(c)
    assert b["plan"] == "free" and b["sub_credits"] == 0 and b["total"] == 2


async def test_bad_email(user_client):
    r = await user_client.post("/api/billing/pay", json={"product": "pro_1m", "email": "nope"})
    assert r.status_code == 400


async def test_referral_reward_once(client):
    await client.post("/api/auth/dev", json={"tg_id": 4242})
    ref = (await client.get("/api/me")).json()["referral"]["code"]
    client.cookies.clear()
    client.cookies.set("pozovut_ref", ref)
    await client.post("/api/auth/dev", json={"tg_id": 4243})
    for _ in range(2):
        _, pid = await _pay(client, "pro_1m")
        provider_status[pid] = "succeeded"
        await _webhook(client, pid)
    client.cookies.clear()
    await client.post("/api/auth/dev", json={"tg_id": 4242})
    me = (await client.get("/api/me")).json()
    assert me["balance"]["credits"] == get_settings().free_credits + get_settings().referral_reward_credits
    assert me["referral"]["invited"] == 1 and me["referral"]["paid"] == 1


async def test_self_referral_ignored(client):
    await client.post("/api/auth/dev", json={"tg_id": 5151})
    code = (await client.get("/api/me")).json()["referral"]["code"]
    client.cookies.set("pozovut_ref", code)
    await client.post("/api/auth/dev", json={"tg_id": 5151})  # существующий юзер — атрибуции нет
    assert (await client.get("/api/me")).json()["referral"]["invited"] == 0


async def test_admin_stats(client):
    await client.post("/api/auth/dev", json={"tg_id": 1})
    s = (await client.get("/api/admin/stats")).json()
    assert s["revenue_rub"] > 0 and s["paying"] >= 1
    client.cookies.clear()
    await client.post("/api/auth/dev", json={"tg_id": 2})
    assert (await client.get("/api/admin/stats")).status_code == 403
