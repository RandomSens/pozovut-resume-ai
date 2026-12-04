from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user
from app.db.models import Product, User
from app.db.session import get_db
from app.logging import log
from app.services import billing

router = APIRouter(prefix="/api", tags=["billing"])


@router.get("/billing/products")
async def products():
    return billing.catalog()


class PayIn(BaseModel):
    product: Product
    email: str
    confirmation: str = "redirect"  # redirect | qr


@router.post("/billing/pay")
async def pay(body: PayIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    payment, url = await billing.create_payment(db, user, body.product, body.email, body.confirmation)
    return {"payment_id": payment.id, "confirmation_url": url}


@router.get("/billing/payments/{payment_id}")
async def payment_status(payment_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    p = await billing.refresh_payment(db, user, payment_id)
    await db.refresh(user)
    return {"status": p.status.value, "balance": await billing.balance(db, user)}


@router.post("/webhook/yookassa")
async def yookassa_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    """ЮKassa ждёт 200. Ошибку проверки логируем и отвечаем 500 — ЮKassa повторит уведомление."""
    payload = await request.json()
    try:
        await billing.handle_webhook(db, payload)
    except Exception as e:
        log.error("webhook_failed", error=str(e), event=payload.get("event"))
        raise
    return {"ok": True}
