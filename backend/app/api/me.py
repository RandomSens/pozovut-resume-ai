from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import admin_user, current_user
from app.config import get_settings
from app.db.models import User
from app.db.session import get_db
from app.services import billing, referral, tailoring, users

router = APIRouter(prefix="/api", tags=["me"])


@router.get("/me")
async def me(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    resume = await tailoring.get_resume(db, user)
    return {
        "tg_id": user.tg_id,
        "username": user.username,
        "first_name": user.first_name,
        "consent": user.pd_consent_at is not None,
        "receipt_email": user.receipt_email,
        "has_resume": resume is not None,
        "resume_preview": resume.raw_text[:400] if resume else None,
        "balance": await billing.balance(db, user),
        "referral": {**referral.links(user), **await referral.stats(db, user),
                     "reward_credits": get_settings().referral_reward_credits},
        "is_admin": user.tg_id == get_settings().admin_tg_id,
    }


@router.post("/me/consent")
async def consent(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await users.give_consent(db, user)
    return {"ok": True}


class EmailIn(BaseModel):
    email: str


@router.put("/me/email")
async def set_email(body: EmailIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    user.receipt_email = billing.validate_email(body.email) if body.email.strip() else None
    await db.commit()
    return {"receipt_email": user.receipt_email}


@router.get("/payments")
async def payments(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    titles = {p.value: i.title for p, i in billing.products().items()}
    return [
        {"id": p.id, "product": titles.get(p.product.value, p.product.value), "amount_rub": p.amount_rub,
         "status": p.status.value, "created_at": p.created_at.isoformat()}
        for p in await billing.list_payments(db, user)
    ]


@router.delete("/me/data")
async def delete_my_data(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await users.delete_data(db, user)
    return {"ok": True}


@router.get("/admin/stats")
async def admin_stats(_: User = Depends(admin_user), db: AsyncSession = Depends(get_db)):
    return await users.admin_stats(db)
