from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.session import get_db
from app.services import auth, users

router = APIRouter(prefix="/api/auth", tags=["auth"])
REF_COOKIE = "pozovut_ref"


def _login_response(request: Request, tg_id: int, redirect: str = "/app") -> RedirectResponse:
    s = get_settings()
    resp = RedirectResponse(redirect, status_code=303)
    resp.set_cookie(auth.COOKIE, auth.create_session(tg_id), httponly=True, secure=not s.is_dev,
                    samesite="lax", max_age=s.jwt_ttl_days * 86400)
    resp.delete_cookie(REF_COOKIE)
    return resp


@router.get("/telegram")
async def telegram_callback(request: Request, db: AsyncSession = Depends(get_db)):
    """data-auth-url Telegram Login Widget: Telegram редиректит сюда с подписанными полями."""
    data = auth.verify_telegram_login(dict(request.query_params))
    await users.get_or_create(db, int(data["id"]), data.get("username"), data.get("first_name"),
                              ref_code=request.cookies.get(REF_COOKIE))
    return _login_response(request, int(data["id"]))


class DevLogin(BaseModel):
    tg_id: int


@router.post("/dev")
async def dev_login(body: DevLogin, request: Request, db: AsyncSession = Depends(get_db)):
    """Только ENV=dev: вход без виджета (виджет требует домен, привязанный в BotFather)."""
    if not get_settings().is_dev:
        raise HTTPException(404)
    await users.get_or_create(db, body.tg_id, "dev", "Dev", ref_code=request.cookies.get(REF_COOKIE))
    return _login_response(request, body.tg_id)


@router.post("/logout")
async def logout():
    resp = RedirectResponse("/", status_code=303)
    resp.delete_cookie(auth.COOKIE)
    return resp
