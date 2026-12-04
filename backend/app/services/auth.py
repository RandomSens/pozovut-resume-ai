"""Проверка Telegram Login Widget и JWT-сессии.

https://core.telegram.org/widgets/login#checking-authorization
"""

import hashlib
import hmac
import time
from datetime import UTC, datetime, timedelta

import jwt

from app.config import get_settings
from app.services.errors import ServiceError

COOKIE = "pozovut_session"
MAX_AUTH_AGE_S = 24 * 3600


def verify_telegram_login(data: dict[str, str]) -> dict[str, str]:
    data = {k: str(v) for k, v in data.items() if v is not None}
    received = data.pop("hash", "")
    check_string = "\n".join(f"{k}={data[k]}" for k in sorted(data))
    secret = hashlib.sha256(get_settings().bot_token.encode()).digest()
    expected = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    if not received or not hmac.compare_digest(expected, received):
        raise ServiceError("Не удалось подтвердить вход через Telegram.")
    if time.time() - int(data.get("auth_date", "0")) > MAX_AUTH_AGE_S:
        raise ServiceError("Ссылка входа устарела. Войдите ещё раз.")
    return data


def create_session(tg_id: int) -> str:
    s = get_settings()
    exp = datetime.now(UTC) + timedelta(days=s.jwt_ttl_days)
    return jwt.encode({"sub": str(tg_id), "exp": exp}, s.jwt_secret, algorithm="HS256")


def decode_session(token: str) -> int | None:
    try:
        payload = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])
        return int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
