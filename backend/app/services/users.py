from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Generation, Job, LlmUsage, Payment, PayStatus, Resume, User
from app.logging import log
from app.services import referral


async def get_or_create(
    db: AsyncSession, tg_id: int, username: str | None = None, first_name: str | None = None,
    ref_code: str | None = None,
) -> tuple[User, bool]:
    user = await db.scalar(select(User).where(User.tg_id == tg_id))
    if user:
        if username and user.username != username:
            user.username = username
            await db.commit()
        return user, False
    for _ in range(5):
        user = User(tg_id=tg_id, username=username, first_name=first_name,
                    referral_code=referral.new_code(), credits=get_settings().free_credits)
        db.add(user)
        try:
            await db.flush()
        except IntegrityError:  # коллизия кода или гонка создания
            await db.rollback()
            existing = await db.scalar(select(User).where(User.tg_id == tg_id))
            if existing:
                return existing, False
            continue
        await referral.attribute(db, user, ref_code)
        await db.commit()
        return user, True
    raise RuntimeError("не удалось создать пользователя")


async def give_consent(db: AsyncSession, user: User) -> None:
    if user.pd_consent_at is None:
        user.pd_consent_at = datetime.now(UTC)
        await db.commit()


async def delete_data(db: AsyncSession, user: User) -> None:
    """152-ФЗ: удаляем резюме, вакансии, генерации и отзываем согласие.

    Аккаунт (tg_id, баланс) и платежи остаются: баланс оплачен, а сведения о платежах
    нужны для бухгалтерского и налогового учёта.
    """
    await db.execute(delete(Generation).where(Generation.user_id == user.id))
    await db.execute(delete(Job).where(Job.user_id == user.id))
    await db.execute(delete(Resume).where(Resume.user_id == user.id))
    user.pd_consent_at = None
    user.receipt_email = None
    await db.commit()


async def admin_stats(db: AsyncSession) -> dict:
    users = await db.scalar(select(func.count(User.id)))
    paying = await db.scalar(
        select(func.count(func.distinct(Payment.user_id))).where(Payment.status == PayStatus.succeeded)
    )
    revenue = await db.scalar(
        select(func.coalesce(func.sum(Payment.amount_rub), 0)).where(Payment.status == PayStatus.succeeded)
    )
    gens = await db.scalar(select(func.count(Generation.id)))
    cost = await db.scalar(select(func.coalesce(func.sum(Generation.cost_rub), 0.0)))
    cost += await db.scalar(select(func.coalesce(func.sum(LlmUsage.cost_rub), 0.0)))  # гости, проверки резюме
    return {"users": users or 0, "paying": paying or 0, "revenue_rub": int(revenue or 0),
            "generations": gens or 0, "llm_cost_rub": round(float(cost or 0), 2)}


# ---------- поддержка: действия владельца ----------

async def find(db: AsyncSession, query: str) -> User | None:
    """По tg_id или @username."""
    q = query.strip().lstrip("@")
    if q.isdigit():
        return await db.scalar(select(User).where(User.tg_id == int(q)))
    return await db.scalar(select(User).where(func.lower(User.username) == q.lower()))


async def card(db: AsyncSession, user: User) -> dict:
    from app.services import billing  # billing импортирует referral → без цикла на уровне модуля

    paid = (await db.execute(
        select(func.count(Payment.id), func.coalesce(func.sum(Payment.amount_rub), 0))
        .where(Payment.user_id == user.id, Payment.status == PayStatus.succeeded)
    )).one()
    jobs = await db.scalar(select(func.count(Job.id)).where(Job.user_id == user.id))
    return {
        "id": user.id, "tg_id": user.tg_id, "username": user.username,
        "created_at": user.created_at.date().isoformat() if user.created_at else None,
        "consent": user.pd_consent_at is not None, "jobs": jobs or 0,
        "payments": paid[0], "paid_rub": int(paid[1]), **await billing.balance(db, user),
    }


async def admin_adjust(db: AsyncSession, admin_tg_id: int, user: User, *, credits: int = 0,
                       plan: str | None = None, days: int = 0) -> None:
    """Ручные действия поддержки: начислить/списать кредиты, выдать тариф на N дней."""
    from datetime import timedelta

    from app.db.models import Plan
    from app.services import billing

    if credits:
        user.credits = max(0, user.credits + credits)
    if plan and days:
        new_plan = Plan(plan)
        now = datetime.now(UTC)
        exp = billing._aware(user.plan_expires_at)
        active = billing.subscription_active(user)
        start = exp if active and exp else now
        if not active or user.plan != new_plan:
            user.sub_period_start, user.sub_credits = now, billing.allowance(new_plan)
        user.plan, user.plan_expires_at = new_plan, start + timedelta(days=days)
    await db.commit()
    log.info("admin_adjust", admin_tg_id=admin_tg_id, user_id=user.id, credits=credits, plan=plan, days=days)
