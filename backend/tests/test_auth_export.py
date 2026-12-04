import hashlib
import hmac
import time

import pytest

from app.services import auth
from app.services.errors import ServiceError
from app.services.export import markdown_to_docx


def sign(data: dict) -> dict:
    check = "\n".join(f"{k}={data[k]}" for k in sorted(data))
    secret = hashlib.sha256(b"123:TEST").digest()
    return {**data, "hash": hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()}


def test_telegram_login_valid():
    data = sign({"id": "5", "first_name": "Аня", "auth_date": str(int(time.time()))})
    assert auth.verify_telegram_login(data)["id"] == "5"


def test_telegram_login_tampered():
    data = sign({"id": "5", "auth_date": str(int(time.time()))})
    data["id"] = "6"
    with pytest.raises(ServiceError):
        auth.verify_telegram_login(data)


def test_telegram_login_expired():
    with pytest.raises(ServiceError):
        auth.verify_telegram_login(sign({"id": "5", "auth_date": str(int(time.time()) - 200000)}))


def test_jwt_roundtrip():
    assert auth.decode_session(auth.create_session(77)) == 77
    assert auth.decode_session("garbage") is None


def test_docx_export():
    data = markdown_to_docx("# Заголовок\n## О себе\n- **Python** опыт\n| a | b |\n|---|---|\n| 1 | 2 |")
    assert data[:2] == b"PK"


async def test_widget_callback_sets_cookie(client):
    data = sign({"id": "9001", "username": "anya", "auth_date": str(int(time.time()))})
    r = await client.get("/api/auth/telegram", params=data)
    assert r.status_code == 303 and auth.COOKIE in r.cookies
    assert (await client.get("/api/me")).json()["tg_id"] == 9001
