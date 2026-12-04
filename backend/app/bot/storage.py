"""Хранилище FSM aiogram в Postgres: шаг диалога («жду резюме», «отвечаю на вопросы») не теряется
при перезапуске бота."""

from typing import Any

from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StorageKey
from sqlalchemy import select

from app.db.models import BotState
from app.db.session import SessionLocal


def _key(k: StorageKey) -> str:
    return f"{k.bot_id}:{k.chat_id}:{k.user_id}:{k.thread_id or 0}:{k.business_connection_id or ''}:{k.destiny}"


class PgStorage(BaseStorage):
    async def _row(self, db, key: StorageKey) -> BotState:
        row = await db.get(BotState, _key(key))
        if row is None:
            row = BotState(key=_key(key), state=None, data={})
            db.add(row)
        return row

    async def set_state(self, key: StorageKey, state: str | State | None = None) -> None:
        async with SessionLocal() as db:
            row = await self._row(db, key)
            row.state = state.state if isinstance(state, State) else state
            await db.commit()

    async def get_state(self, key: StorageKey) -> str | None:
        async with SessionLocal() as db:
            return await db.scalar(select(BotState.state).where(BotState.key == _key(key)))

    async def set_data(self, key: StorageKey, data: dict[str, Any]) -> None:
        async with SessionLocal() as db:
            row = await self._row(db, key)
            row.data = dict(data)
            await db.commit()

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        async with SessionLocal() as db:
            data = await db.scalar(select(BotState.data).where(BotState.key == _key(key)))
            return dict(data or {})

    async def close(self) -> None:
        pass
