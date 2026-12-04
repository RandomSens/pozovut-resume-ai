"""Запуск бота: python -m app.bot (long polling)."""

import asyncio

from aiogram import Bot, Dispatcher
from aiogram.types import BotCommand

from app.bot.handlers import router
from app.bot.middleware import DbMiddleware, InFlight
from app.bot.storage import PgStorage
from app.config import get_settings
from app.logging import log, setup_logging

SHUTDOWN_GRACE_S = 110  # меньше stop_grace_period бота в docker-compose (120 с)


async def main() -> None:
    setup_logging()
    bot = Bot(get_settings().bot_token)
    dp = Dispatcher(storage=PgStorage())
    inflight = InFlight()
    dp.update.outer_middleware(inflight)
    dp.update.middleware(DbMiddleware())

    async def wait_inflight() -> None:
        # polling уже остановлен — новых апдейтов нет; даём текущим генерациям (до ~1–2 мин) закончиться
        if inflight.count:
            log.info("bot_shutdown_waiting", inflight=inflight.count)
            try:
                await asyncio.wait_for(inflight.idle.wait(), timeout=SHUTDOWN_GRACE_S)
            except TimeoutError:
                log.warning("bot_shutdown_timeout", inflight=inflight.count)

    dp.shutdown.register(wait_inflight)
    dp.include_router(router)
    await bot.set_my_commands([
        BotCommand(command="start", description="Начать"),
        BotCommand(command="vacancy", description="Новая вакансия"),
        BotCommand(command="resume", description="Новое резюме"),
        BotCommand(command="feed", description="Подобрать вакансии"),
        BotCommand(command="check", description="Проверить резюме без вакансии"),
        BotCommand(command="balance", description="Баланс"),
        BotCommand(command="buy", description="Тарифы"),
        BotCommand(command="ref", description="Пригласить друга"),
        BotCommand(command="account", description="Личный кабинет"),
        BotCommand(command="delete", description="Удалить мои данные"),
    ])
    log.info("bot_started")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
