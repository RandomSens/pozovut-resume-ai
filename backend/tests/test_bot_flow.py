"""Сквозной сценарий бота без Telegram: апдейты подаём в Dispatcher, ответы ловит фейковая сессия."""

import itertools
from datetime import UTC, datetime

import pytest
from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.methods import AnswerCallbackQuery, SendChatAction, SendDocument, SendMessage
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from app.bot.handlers import router
from app.bot.middleware import DbMiddleware, InFlight
from app.bot.storage import PgStorage
from tests.conftest import RESUME, VACANCY

TG_ID = 777001
_ids = itertools.count(1)


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.sent: list = []

    async def make_request(self, bot, method, timeout=None):
        self.sent.append(method)
        if isinstance(method, SendMessage | SendDocument):
            return Message(message_id=next(_ids), date=datetime.now(UTC), chat=Chat(id=method.chat_id, type="private"),
                           text=getattr(method, "text", None), caption=getattr(method, "caption", None))
        if isinstance(method, SendChatAction | AnswerCallbackQuery):
            return True
        return True

    async def close(self):
        pass

    async def stream_content(self, *a, **k):  # не используется
        yield b""


@pytest.fixture(scope="module")
def harness():  # один Dispatcher на модуль: router можно подключить только к одному диспетчеру
    session = FakeSession()
    bot = Bot("123:TEST", session=session)
    dp = Dispatcher(storage=PgStorage())  # то же хранилище, что в проде
    dp.update.middleware(DbMiddleware())
    dp.include_router(router)
    user = User(id=TG_ID, is_bot=False, first_name="Тест", username="tester")
    chat = Chat(id=TG_ID, type="private")

    async def text(t: str, uid: int = TG_ID):
        session.sent.clear()
        sender = user if uid == TG_ID else User(id=uid, is_bot=False, first_name="Админ")
        msg = Message(message_id=next(_ids), date=datetime.now(UTC), chat=Chat(id=uid, type="private"),
                      from_user=sender, text=t)
        await dp.feed_update(bot, Update(update_id=next(_ids), message=msg))
        return session.sent

    async def click(data: str):
        session.sent.clear()
        msg = Message(message_id=next(_ids), date=datetime.now(UTC), chat=chat, from_user=user, text="…")
        cb = CallbackQuery(id=str(next(_ids)), from_user=user, chat_instance="x", data=data, message=msg)
        await dp.feed_update(bot, Update(update_id=next(_ids), callback_query=cb))
        return session.sent

    return text, click


def texts(sent) -> str:
    return "\n".join((getattr(m, "text", None) or getattr(m, "caption", None) or "") for m in sent)


def buttons(sent) -> list[str]:
    out = []
    for m in sent:
        markup = getattr(m, "reply_markup", None)
        for row in getattr(markup, "inline_keyboard", None) or []:
            out += [b.callback_data or b.url for b in row]
    return out


async def test_full_bot_flow(harness):
    text, click = harness
    sent = await text("/start")
    assert "Позовут" in texts(sent) and "consent" in buttons(sent)

    sent = await click("consent")
    assert "Пришлите резюме" in texts(sent)

    sent = await text(RESUME)
    assert "Резюме сохранено" in texts(sent)

    sent = await text("https://hh.ru/vacancy/123456789")  # без токена hh — подсказка скопировать текст
    assert "Ctrl+A" in texts(sent)

    sent = await text(VACANCY)
    out = texts(sent)
    assert "<b>Диагноз:" in out and "##" not in out and "**" not in out  # HTML, без сырого Markdown
    assert all(m.parse_mode == "HTML" for m in sent if isinstance(m, SendMessage) and "Диагноз" in (m.text or ""))
    job_btn = next(b for b in buttons(sent) if b.startswith("answer:"))
    job_id = int(job_btn.split(":")[1])
    assert f"tailor:{job_id}" in buttons(sent) and f"interview:{job_id}" in buttons(sent)
    assert not any(b and b.startswith("https://localhost") for b in buttons(sent))

    # уточняющие вопросы: ответ, пропуск — и пересчёт диагноза
    sent = await click(job_btn)
    assert "Вопрос 1 из 2" in texts(sent)
    sent = await text("Да, поднимал minikube в пет-проекте")
    assert "Вопрос 2 из 2" in texts(sent)
    sent = await click("ans:skip")
    assert "Добавляю ответы" in texts(sent) and "<b>Диагноз:" in texts(sent)

    # адаптация: файл, резюме без служебных заметок, заметки и письмо отдельно, итог с балансом
    sent = await click(f"tailor:{job_id}")
    docs = [m for m in sent if isinstance(m, SendDocument)]
    assert len(docs) == 1
    out = texts(sent)
    assert "Сопроводительное письмо" in out and "Всего: 1 кредит" in out  # 5 − диагноз 1 − адаптация 3
    assert not any(b and "localhost" in b for b in buttons(sent))

    rev = [b for b in buttons(sent) if b and b.startswith("rev:")]
    assert len(rev) == 2  # «поправить резюме» и «поправить письмо»
    sent = await click(rev[0])
    assert "Что поправить" in texts(sent)
    sent = await text("короче, на одну страницу")
    assert any(isinstance(m, SendDocument) for m in sent)  # новая версия резюме — снова файлом
    assert "Осталось правок для этой вакансии: 2" in texts(sent)

    sent = await text("/check")  # первая проверка резюме — бесплатно
    assert "<b>Главное</b>" in texts(sent) and "##" not in texts(sent)

    sent = await click(f"interview:{job_id}")  # последний кредит
    assert "Подготовка к собеседованию" in texts(sent) and "Вопросы о пробелах" in texts(sent)
    sent = await click(f"interview:{job_id}")  # повтор — бесплатно, тот же результат
    assert "Подготовка к собеседованию" in texts(sent)

    sent = await text("/check")  # вторая проверка — 2 кредита, а их нет
    assert "Не хватает кредитов" in texts(sent) and "без автопродления" in texts(sent)
    assert any(b and b.startswith("buy:pro_1m") for b in buttons(sent))
    assert not any(b and b.startswith("buy:pack") for b in buttons(sent))  # пакет — только с подпиской

    sent = await text("/account")  # сайт не на домене — без кнопки, но и без падения
    assert "после запуска сайта" in texts(sent)

    sent = await text("/balance")
    assert "Всего: 0 кредитов" in texts(sent)


async def test_state_survives_restart(harness):
    """Шаг диалога хранится в БД: новый Dispatcher (как после рестарта) продолжает с того же места."""
    text, _ = harness
    await text("/start")
    from aiogram.fsm.storage.base import StorageKey

    key = StorageKey(bot_id=123, chat_id=TG_ID, user_id=TG_ID)
    state = await PgStorage().get_state(key)
    assert state is not None  # бот ждёт резюме/согласие — и это переживёт перезапуск
    await PgStorage().set_data(key, {"job_id": 5})
    assert await PgStorage().get_data(key) == {"job_id": 5}


async def test_inflight_waits_for_handlers():
    import asyncio

    mw = InFlight()
    release = asyncio.Event()

    async def handler(event, data):
        await release.wait()

    task = asyncio.create_task(mw(handler, None, {}))
    await asyncio.sleep(0)
    assert mw.count == 1 and not mw.idle.is_set()
    release.set()
    await task
    assert mw.count == 0 and mw.idle.is_set()


async def test_admin_commands(harness):
    text, _ = harness
    await text("/start")  # пользователь существует
    admin = 1  # ADMIN_TG_ID в conftest

    assert await text("/give @tester 5") == []  # не владелец — молчим
    out = texts(await text("/user @tester", uid=admin))
    assert "tg_id 777001" in out

    out = texts(await text("/give @tester 5", uid=admin))
    assert "Готово" in out and "Свои кредиты: 5" in out
    out = texts(await text("/sub 777001 pro 30", uid=admin))
    assert "Pro до" in out and "120/120" in out
    assert "Формат" in texts(await text("/sub @tester 30 дней", uid=admin))
    assert "Не нашёл" in texts(await text("/give @nobody 1", uid=admin))
    assert "целым" in texts(await text("/give @tester пять", uid=admin))
    assert "Команды владельца" in texts(await text("/give", uid=admin))


async def test_feed_in_bot(harness, monkeypatch):
    from app.services import feed
    from tests.conftest import set_user
    from tests.test_feed import DATA, GOOD

    feed._cache.clear()

    async def fake_get(path, params):
        if path.startswith("/vacancies/vacancy/"):
            return {"meta": {"total": 1}, "results": {"vacancies": [v for v in DATA if v["vacancy"]["id"] in path]}}
        return {"meta": {"total": len(DATA)}, "results": {"vacancies": DATA}}

    monkeypatch.setattr(feed, "_get", fake_get)
    text, click = harness
    await set_user(TG_ID, credits=0, sub_credits=0)
    sent = await text("/feed python")
    out = texts(sent)
    assert "Работа России" in out and "<b>Python-разработчик</b>" in out and "Не хватает:" in out
    fd = [b for b in buttons(sent) if b and b.startswith("fd:")]
    assert len(fd) == 3 and all(len(b.encode()) <= 64 for b in fd)  # лимит callback_data в Telegram
    assert any(b and b.startswith("https://trudvsem.ru/") for b in buttons(sent))

    good = next(b for b in fd if b.endswith(GOOD))
    assert "Не хватает кредитов" in texts(await click(good))
    await set_user(TG_ID, credits=2)
    sent = await click(good)
    assert "<b>Диагноз: Python-разработчик</b>" in texts(sent)
