import os
import tempfile

_db = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ.update(
    DATABASE_URL=os.environ.get("TEST_DATABASE_URL", f"sqlite+aiosqlite:///{_db}"),
    LLM_PROVIDER="fake",
    ENV="dev",
    BOT_TOKEN="123:TEST",
    JWT_SECRET="test",
    YOOKASSA_SHOP_ID="shop",
    YOOKASSA_SECRET_KEY="secret",
    ADMIN_TG_ID="1",
    RATE_LIMIT_PER_MINUTE="100",
)

import httpx  # noqa: E402
import pytest  # noqa: E402

from app.db.models import Base  # noqa: E402
from app.db.session import engine  # noqa: E402
from app.main import app  # noqa: E402

RESUME = (
    "Иван Петров\nPython-разработчик\nОпыт работы: ООО «Ромашка», 2021–2024, backend-разработчик.\n"
    "Разработал REST API на FastAPI, PostgreSQL. Сократил время ответа сервиса на 30%.\n"
    "Навыки: Python, FastAPI, PostgreSQL, Docker, Git.\nОбразование: МГТУ, 2021."
)
VACANCY = (
    "Backend-разработчик Python\nКомпания ищет backend-разработчика. Требования: Python 3, FastAPI, "
    "PostgreSQL, Docker, Kubernetes, опыт от 3 лет. Будет плюсом: Kafka, Redis. Задачи: разработка "
    "микросервисов, код-ревью, участие в архитектуре. Условия: удалёнка, ДМС."
)


@pytest.fixture(scope="session", autouse=True)
async def schema():
    async with engine.begin() as conn:
        if engine.dialect.name != "sqlite":
            # постоянная тестовая БД: чистим схему, но только если это явно тестовая база
            assert "test" in (engine.url.database or ""), "TEST_DATABASE_URL должен указывать на БД с «test» в имени"
            await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


@pytest.fixture
async def client():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


_next_id = [1000]


@pytest.fixture
async def user_client(client):
    """Залогиненный клиент с согласием и резюме."""
    _next_id[0] += 1
    r = await client.post("/api/auth/dev", json={"tg_id": _next_id[0]})
    assert r.status_code == 303
    assert (await client.post("/api/me/consent")).status_code == 200
    assert (await client.post("/api/resume", data={"text": RESUME})).status_code == 200
    client.tg_id = _next_id[0]
    return client


async def set_user(tg_id: int, **fields):
    """Прямо в БД: начислить кредиты, сдвинуть период подписки и т.п. — для сценариев тестов."""
    from sqlalchemy import select

    from app.db.models import User
    from app.db.session import SessionLocal

    async with SessionLocal() as db:
        u = await db.scalar(select(User).where(User.tg_id == tg_id))
        for k, v in fields.items():
            setattr(u, k, v(getattr(u, k)) if callable(v) else v)
        await db.commit()
