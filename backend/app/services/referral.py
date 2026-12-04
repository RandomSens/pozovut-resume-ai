import secrets
import string

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Referral, User
from app.logging import log

_ALPHABET = string.ascii_lowercase + string.digits


def new_code() -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(8))


def links(user: User) -> dict:
    s = get_settings()
    return {
        "code": user.referral_code,
        "bot": f"https://t.me/{s.bot_username}?start=ref_{user.referral_code}",
        "web": f"{s.public_base_url}/?ref={user.referral_code}",
    }


async def attribute(db: AsyncSession, new_user: User, code: str | None) -> None:
    """Вызывается только при создании пользователя. Самоприглашение невозможно."""
    if not code:
        return
    referrer = await db.scalar(select(User).where(User.referral_code == code.strip().lower()))
    if not referrer or referrer.id == new_user.id:
        return
    new_user.referred_by = referrer.id
    db.add(Referral(referrer_id=referrer.id, referee_id=new_user.id))


async def reward_on_first_payment(db: AsyncSession, user: User) -> None:
    """Награда рефереру за первую оплату приглашённого.

    Атрибуция бывает только при создании юзера, поэтому первая же успешная оплата после неё —
    первая. Повторно не начисляем: reward_granted + блокировка строки.
    """
    ref = await db.scalar(
        select(Referral).where(Referral.referee_id == user.id, Referral.reward_granted.is_(False))
        .with_for_update()
    )
    if not ref:
        return
    referrer = await db.scalar(select(User).where(User.id == ref.referrer_id).with_for_update())
    if referrer:
        referrer.credits += get_settings().referral_reward_credits
        ref.reward_granted = True
        log.info("referral_reward", referrer_id=referrer.id, referee_id=user.id)


async def stats(db: AsyncSession, user: User) -> dict:
    refs = (await db.scalars(select(Referral).where(Referral.referrer_id == user.id))).all()
    return {"invited": len(refs), "paid": sum(1 for r in refs if r.reward_granted)}
