"""Кредиты, тарифы и платежи ЮKassa (СБП). Общий для бота и сайта.

API ЮKassa вызывается напрямую через httpx (асинхронно): https://yookassa.ru/developers/api
"""

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Payment, PayMethod, PayStatus, Plan, Product, User
from app.logging import log
from app.services import referral
from app.services.errors import ExternalServiceError, NotFound, PaymentRequired, ServiceError

YOOKASSA_API = "https://api.yookassa.ru/v3"


@dataclass
class ProductInfo:
    title: str
    receipt_title: str
    price_rub: int
    plan: Plan | None = None  # подписка: какой тариф и на сколько месяцев
    months: int = 0
    credits: int = 0  # пакет: сколько кредитов
    offered: bool = True  # устаревшие продукты не продаём, но умеем начислить по старым платежам


@dataclass
class Spend:
    """Сколько списано и откуда — чтобы вернуть ровно это при сбое."""

    sub: int = 0
    credits: int = 0
    free_check: bool = False


PLAN_TITLES = {Plan.pro: "Pro", Plan.premium: "Premium", Plan.active_search: "Активный поиск"}


def products() -> dict[Product, ProductInfo]:
    s = get_settings()
    brand = "«Позовут»"

    def sub(plan: Plan, months: int, price: int) -> ProductInfo:
        period = "месяц" if months == 1 else f"{months} месяцев"
        return ProductInfo(f"{PLAN_TITLES[plan]} на {period}",
                           f"Доступ к сервису {brand}, тариф {PLAN_TITLES[plan]}, {period}", price, plan, months)

    return {
        Product.pro_1m: sub(Plan.pro, 1, s.pro_price_1m),
        Product.pro_6m: sub(Plan.pro, 6, s.pro_price_6m),
        Product.premium_1m: sub(Plan.premium, 1, s.premium_price_1m),
        Product.premium_6m: sub(Plan.premium, 6, s.premium_price_6m),
        Product.pack_50: ProductInfo(f"Пакет {s.pack_credits} кредитов",
                                     f"Пакет {s.pack_credits} кредитов сервиса {brand}", s.pack_price_rub,
                                     credits=s.pack_credits),
        Product.sub_active_search: ProductInfo("Активный поиск", "Активный поиск", 690, Plan.premium, 1,
                                               offered=False),
        Product.pack_25: ProductInfo("Пакет 25 адаптаций", "Пакет 25 адаптаций", 349,
                                     credits=25 * s.cost_adaptation, offered=False),
    }


def allowance(plan: Plan) -> int:
    s = get_settings()
    by_plan = {Plan.pro: s.pro_credits, Plan.premium: s.premium_credits, Plan.active_search: s.premium_credits}
    return by_plan.get(plan, 0)


def costs() -> dict[str, int]:
    s = get_settings()
    return {"diagnosis": s.cost_diagnosis, "adaptation": s.cost_adaptation,
            "interview": s.cost_interview, "check": s.cost_check}


def catalog() -> dict:
    """Всё о тарифах для сайта и бота — из одного места."""
    s = get_settings()
    plans = []
    for plan, (m1, m6) in {Plan.pro: (Product.pro_1m, Product.pro_6m),
                           Plan.premium: (Product.premium_1m, Product.premium_6m)}.items():
        p1, p6 = products()[m1].price_rub, products()[m6].price_rub
        plans.append({"plan": plan.value, "title": PLAN_TITLES[plan], "credits": allowance(plan),
                      "month": {"product": m1.value, "price_rub": p1},
                      "half_year": {"product": m6.value, "price_rub": p6, "per_month_rub": round(p6 / 6)}})
    return {
        "free": {"credits": s.free_credits, "checks": s.free_checks},
        "plans": plans,
        "pack": {"product": Product.pack_50.value, "credits": s.pack_credits, "price_rub": s.pack_price_rub},
        "costs": costs(),
        "period_days": s.sub_period_days,
        "auto_renew": False,
    }


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:  # SQLite в тестах отдаёт naive
        return dt.replace(tzinfo=UTC)
    return dt


def subscription_active(user: User) -> bool:
    exp = _aware(user.plan_expires_at)
    return user.plan in PLAN_TITLES and exp is not None and exp > datetime.now(UTC)


def refresh_period(user: User) -> None:
    """Кредиты подписки обновляются раз в период (30 дней) и не копятся; без подписки их нет."""
    if not subscription_active(user):
        user.sub_credits = 0
        return
    now = datetime.now(UTC)
    period = timedelta(days=get_settings().sub_period_days)
    start = _aware(user.sub_period_start)
    if start is None:
        user.sub_period_start, user.sub_credits = now, allowance(user.plan)
    elif now >= start + period:
        user.sub_period_start = start + period * ((now - start) // period)
        user.sub_credits = allowance(user.plan)


async def balance(db: AsyncSession, user: User) -> dict:
    s = get_settings()
    before = (user.sub_credits, user.sub_period_start)
    refresh_period(user)
    if (user.sub_credits, user.sub_period_start) != before:
        await db.commit()
    active = subscription_active(user)
    renews = None
    if active and user.sub_period_start:
        nxt = _aware(user.sub_period_start) + timedelta(days=s.sub_period_days)
        renews = nxt.isoformat() if nxt < _aware(user.plan_expires_at) else None
    return {
        "plan": user.plan.value if active else Plan.free.value,
        "plan_title": PLAN_TITLES.get(user.plan, "Бесплатный") if active else "Бесплатный",
        "plan_expires_at": _aware(user.plan_expires_at).isoformat() if active else None,
        "sub_credits": user.sub_credits if active else 0,
        "sub_allowance": allowance(user.plan) if active else 0,
        "sub_renews_at": renews,
        "credits": user.credits,
        "total": (user.sub_credits if active else 0) + user.credits,
        "free_checks_left": max(0, s.free_checks - user.free_checks_used),
        "costs": costs(),
    }


async def spend(db: AsyncSession, user: User, cost: int, *, free_check: bool = False) -> Spend:
    """Атомарно списывает кредиты: сначала кредиты подписки, потом свои. free_check — бесплатная проверка резюме."""
    u = await db.scalar(select(User).where(User.id == user.id).with_for_update())
    refresh_period(u)
    if free_check and u.free_checks_used < get_settings().free_checks:
        u.free_checks_used += 1
        result = Spend(free_check=True)
    else:
        from_sub = min(u.sub_credits, cost)
        from_own = cost - from_sub
        if from_own > u.credits:
            have = u.sub_credits + u.credits
            await db.rollback()
            await db.refresh(user)  # после rollback объект протух — вызывающий код ещё читает тариф
            raise PaymentRequired(
                f"Не хватает кредитов: нужно {cost}, у вас {have}. "
                "Выберите тариф — оплата разовая, без автопродления."
            )
        u.sub_credits -= from_sub
        u.credits -= from_own
        result = Spend(sub=from_sub, credits=from_own)
    await db.commit()
    await db.refresh(user)
    return result


async def refund(db: AsyncSession, user: User, spent: Spend) -> None:
    user_id = user.id  # после rollback атрибуты протухают — берём id заранее
    await db.rollback()
    u = await db.scalar(select(User).where(User.id == user_id).with_for_update())
    u.sub_credits += spent.sub
    u.credits += spent.credits
    if spent.free_check:
        u.free_checks_used = max(0, u.free_checks_used - 1)
    await db.commit()
    await db.refresh(user)


async def list_payments(db: AsyncSession, user: User, limit: int = 50) -> list[Payment]:
    return list((await db.scalars(
        select(Payment).where(Payment.user_id == user.id).order_by(Payment.created_at.desc()).limit(limit)
    )).all())


def validate_email(email: str) -> str:
    email = email.strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 254:
        raise ServiceError("Укажите корректный email — на него придёт чек.")
    return email


# ---------- ЮKassa ----------

def _auth() -> tuple[str, str]:
    s = get_settings()
    if not (s.yookassa_shop_id and s.yookassa_secret_key):
        raise ServiceError("Оплата временно недоступна.")
    return s.yookassa_shop_id, s.yookassa_secret_key


def build_payment_request(product: Product, email: str, return_url: str, confirmation: str) -> dict:
    s = get_settings()
    info = products()[product]
    value = f"{info.price_rub:.2f}"
    conf: dict = {"type": "qr"} if confirmation == "qr" else {"type": "redirect", "return_url": return_url}
    receipt: dict = {
        "customer": {"email": email},
        "items": [{
            "description": info.receipt_title[:128],
            "quantity": "1.00",
            "amount": {"value": value, "currency": "RUB"},
            "vat_code": s.yookassa_vat_code,
            "payment_mode": "full_payment",
            "payment_subject": "service",
        }],
    }
    if s.yookassa_tax_system_code:
        receipt["tax_system_code"] = s.yookassa_tax_system_code
    return {
        "amount": {"value": value, "currency": "RUB"},
        "capture": True,
        "payment_method_data": {"type": "sbp"},
        "confirmation": conf,
        "description": info.title[:128],
        "receipt": receipt,
        "metadata": {"product": product.value},
    }


async def create_payment(
    db: AsyncSession, user: User, product: Product, email: str, confirmation: str = "redirect"
) -> tuple[Payment, str]:
    """Создаёт платёж СБП. Возвращает (payment, url): ссылку на оплату или данные для QR."""
    info = products()[product]
    if not info.offered:
        raise ServiceError("Этот тариф больше не продаётся. Выберите другой.")
    if info.credits and not subscription_active(user):
        raise ServiceError("Пакет кредитов докупается при активной подписке Pro или Premium.")
    email = validate_email(email)
    user.receipt_email = email
    s = get_settings()
    key = uuid.uuid4().hex
    payment = Payment(
        user_id=user.id, amount_rub=products()[product].price_rub, method=PayMethod.sbp,
        product=product, idempotence_key=key, status=PayStatus.pending,
    )
    db.add(payment)
    await db.flush()
    body = build_payment_request(product, email, f"{s.public_base_url}/app?payment={payment.id}", confirmation)
    body["metadata"]["payment_id"] = str(payment.id)
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.post(f"{YOOKASSA_API}/payments", json=body, auth=_auth(),
                                  headers={"Idempotence-Key": key})
    except httpx.HTTPError as e:
        await db.rollback()
        log.error("yookassa_network", error=str(e))
        raise ExternalServiceError("Платёжный сервис не отвечает. Попробуйте позже.") from e
    if r.status_code >= 300:
        await db.rollback()
        log.error("yookassa_create_failed", status=r.status_code, body=r.text[:500])
        raise ExternalServiceError("Не удалось создать платёж. Попробуйте позже.")
    data = r.json()
    payment.provider_payment_id = data["id"]
    await db.commit()
    c = data.get("confirmation") or {}
    url = c.get("confirmation_url") or c.get("confirmation_data") or ""
    log.info("payment_created", payment_id=payment.id, product=product.value, user_id=user.id)
    return payment, url


async def fetch_provider_payment(provider_payment_id: str) -> dict:
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.get(f"{YOOKASSA_API}/payments/{provider_payment_id}", auth=_auth())
    if r.status_code != 200:
        raise ExternalServiceError("Не удалось проверить платёж.")
    return r.json()


async def apply_payment_status(db: AsyncSession, provider_payment_id: str, status: str) -> Payment | None:
    """Идемпотентно применяет статус платежа. Начисление — только один раз."""
    p = await db.scalar(
        select(Payment).where(Payment.provider_payment_id == provider_payment_id).with_for_update()
    )
    if p is None:
        log.warning("payment_unknown", provider_payment_id=provider_payment_id)
        return None
    if p.status != PayStatus.pending:
        await db.rollback()
        return p  # уже обработан — повторный вебхук ничего не начисляет
    if status == "canceled":
        p.status = PayStatus.canceled
    elif status == "succeeded":
        p.status = PayStatus.succeeded
        user = await db.scalar(select(User).where(User.id == p.user_id).with_for_update())
        if user:
            _grant(user, p.product)
            await referral.reward_on_first_payment(db, user)
        log.info("payment_succeeded", payment_id=p.id, product=p.product.value, amount=p.amount_rub)
    else:
        await db.rollback()
        return p
    await db.commit()
    return p


def _grant(user: User, product: Product) -> None:
    info = products()[product]
    if info.plan:
        now = datetime.now(UTC)
        exp = _aware(user.plan_expires_at)
        active = subscription_active(user)
        # продление или смена тарифа при активной подписке — оплаченное время не теряется
        start = exp if active and exp else now
        if not active or user.plan != info.plan:  # новый период: полный запас кредитов нового тарифа
            user.sub_period_start, user.sub_credits = now, allowance(info.plan)
        user.plan = info.plan
        user.plan_expires_at = start + timedelta(days=get_settings().sub_period_days * info.months)
    if info.credits:
        user.credits += info.credits


async def handle_webhook(db: AsyncSession, payload: dict) -> None:
    """Вебхук ЮKassa. Подлинность: не доверяем телу — перезапрашиваем платёж через API."""
    obj = payload.get("object") or {}
    pid = obj.get("id")
    if not pid or payload.get("event") not in ("payment.succeeded", "payment.canceled"):
        return
    real = await fetch_provider_payment(pid)
    await apply_payment_status(db, pid, real.get("status", ""))


async def refresh_payment(db: AsyncSession, user: User, payment_id: int) -> Payment:
    """Для клиента: проверить статус, если вебхук задерживается."""
    p = await db.get(Payment, payment_id)
    if not p or p.user_id != user.id:
        raise NotFound("Платёж не найден.")
    if p.status == PayStatus.pending and p.provider_payment_id:
        real = await fetch_provider_payment(p.provider_payment_id)
        p = await apply_payment_status(db, p.provider_payment_id, real.get("status", "")) or p
    return p
