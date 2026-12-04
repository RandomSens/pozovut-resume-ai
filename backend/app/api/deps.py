from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import User
from app.db.session import get_db
from app.services.auth import COOKIE, decode_session


async def current_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    tg_id = decode_session(request.cookies.get(COOKIE, ""))
    user = await db.scalar(select(User).where(User.tg_id == tg_id)) if tg_id else None
    if not user:
        raise HTTPException(401, "Войдите через Telegram.")
    return user


async def admin_user(user: User = Depends(current_user)) -> User:
    if not get_settings().admin_tg_id or user.tg_id != get_settings().admin_tg_id:
        raise HTTPException(403, "Только для владельца.")
    return user
