"""LLM за интерфейсом. Основной провайдер — GigaChat (данные в РФ).

Провайдер переключается через LLM_PROVIDER. `fake` — детерминированный ответ для
тестов и локальной разработки без ключей.
"""

import asyncio
import json
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

from app.config import get_settings
from app.logging import log
from app.services.errors import ExternalServiceError


@dataclass
class LLMResult:
    text: str
    tokens_in: int
    tokens_out: int

    @property
    def cost_rub(self) -> float:
        rate = get_settings().llm_cost_per_1k_tokens_rub
        return round((self.tokens_in + self.tokens_out) / 1000 * rate, 4)


class LLMProvider(Protocol):
    async def complete(self, system: str, user: str, temperature: float = 0.3) -> LLMResult: ...


class GigaChatProvider:
    def __init__(self) -> None:
        from gigachat import GigaChat

        s = get_settings()
        self._client = GigaChat(
            credentials=s.gigachat_credentials,
            scope=s.gigachat_scope,
            model=s.gigachat_model,
            verify_ssl_certs=s.gigachat_verify_ssl,
            ca_bundle_file=s.gigachat_ca_bundle_file if s.gigachat_verify_ssl else None,
            timeout=s.llm_timeout_s,
        )
        self._slots = asyncio.Semaphore(s.llm_max_concurrency)

    async def complete(self, system: str, user: str, temperature: float = 0.3) -> LLMResult:
        from gigachat.models import Chat, Messages, MessagesRole

        chat = Chat(
            messages=[
                Messages(role=MessagesRole.SYSTEM, content=system),
                Messages(role=MessagesRole.USER, content=user),
            ],
            temperature=temperature,
            max_tokens=4000,
        )
        delay = 2.0
        for attempt in range(5):
            try:
                async with self._slots:  # очередь: лишние запросы ждут, а не ловят 429
                    resp = await self._client.achat(chat)
                usage = resp.usage
                return LLMResult(
                    text=resp.choices[0].message.content.strip(),
                    tokens_in=usage.prompt_tokens if usage else 0,
                    tokens_out=usage.completion_tokens if usage else 0,
                )
            except Exception as e:  # SDK бросает разные типы: сеть, 429, 5xx, ошибки ключа
                status = _status(e)
                if status == 402:  # закончились оплаченные токены — нужен пакет в кабинете Сбера
                    log.error("llm_quota_exhausted", provider="gigachat")
                    raise ExternalServiceError("Нейросеть временно недоступна. Мы уже разбираемся.") from e
                if status in (400, 401, 403):  # неверный ключ/scope или запрос — повтор не поможет
                    log.error("llm_rejected", provider="gigachat", status=status, error=type(e).__name__)
                    raise ExternalServiceError("Нейросеть временно недоступна. Мы уже разбираемся.") from e
                log.warning("llm_error", provider="gigachat", attempt=attempt, status=status,
                            error=type(e).__name__)
                await asyncio.sleep(delay)
                delay *= 2
        raise ExternalServiceError("Нейросеть сейчас перегружена. Попробуйте через минуту.")


def _status(e: Exception) -> int | None:
    """HTTP-статус из исключений SDK GigaChat: ResponseError(url, status_code, content, headers)."""
    from gigachat.exceptions import GigaChatException

    if isinstance(e, GigaChatException) and len(e.args) > 1 and isinstance(e.args[1], int):
        return e.args[1]
    return None


class FakeProvider:
    """Для тестов: возвращает узнаваемый ответ, не обращаясь к сети."""

    async def complete(self, system: str, user: str, temperature: float = 0.3) -> LLMResult:
        if "ПОДГОТОВКА К СОБЕСЕДОВАНИЮ" in system:
            text = ("## Вопросы по вашему опыту\n**Расскажите про REST API.** Как ответить: опишите API склада.\n\n"
                    "## Вопросы о пробелах\n**Был ли Kubernetes?** Как ответить честно: нет, готов изучить.\n\n"
                    "## Что спросить у работодателя\n- Какие задачи на первые 3 месяца?")
        elif "РАЗБОР РЕЗЮМЕ БЕЗ ВАКАНСИИ" in system:
            text = ("## Главное\nРезюме понятное, но без результатов.\n\n## Что хорошо\n- Есть стек\n\n"
                    "## Что мешает\n- Обязанности вместо результатов\n\n## Как исправить\nБыло: … → Стало: …\n\n"
                    "## Вопросы, которые усилят резюме\n1. Сколько пользователей?\n\n"
                    "## Теги для блока «Ключевые навыки» на hh.ru\nPython")
        elif "РЕЗЮМЕ ЛИ ЭТО" in system:  # в тестах «не резюме» помечаем явно
            not_resume = "НЕ РЕЗЮМЕ" in user
            text = json.dumps({"is_resume": not not_resume, "looks_like": "тестовый текст"}, ensure_ascii=False)
        elif "ПРАВКА ПО ПОЖЕЛАНИЮ" in system:
            current = user.split("<текущий текст>\n", 1)[1].split("\n</текущий текст>", 1)[0]
            text = current + "\n\n(правка по пожеланию)"
        elif "ПРОВЕРКА ФАКТОВ" in system:
            text = user.split("<текст для проверки>\n", 1)[1].rsplit("\n</текст для проверки>", 1)[0]
        elif "ИЗВЛЕЧЬ ВАКАНСИЮ" in system:
            body = user.removeprefix("<страница>\n").removesuffix("\n</страница>")
            first = body.strip().splitlines()[0][:80]
            text = json.dumps({"is_vacancy": True, "title": first,
                               "employer": None, "text": body}, ensure_ascii=False)
        elif "ДИАГНОЗ" in system:
            text = (
                "## Покрытие требований: 60%\n\n| Требование | Подтверждение | Статус |\n"
                "|---|---|---|\n| Python | Опыт в резюме | ✅ |\n| Kubernetes | — | ❌ пробел |\n\n"
                "## Почему могут отсеять\n- Нет Kubernetes\n\n## Что сделать\n- Пет-проект с k8s\n\n"
                "## Вопросы, которые усилят резюме\n1. Работали ли вы с **Kubernetes** хотя бы в пет-проектах?\n"
                "2. Сколько пользователей было у сервиса?"
            )
        elif "СОПРОВОДИТЕЛЬНОЕ" in system:
            text = "Здравствуйте!\n\nМеня заинтересовала вакансия… (тестовый ответ)"
        else:
            text = "# Python-разработчик\n\n## О себе\nТестовое резюме.\n\n## Опыт\n- Разработал API"
        return LLMResult(text=text, tokens_in=len(user) // 4, tokens_out=len(text) // 4)


@lru_cache
def get_llm() -> LLMProvider:
    provider = get_settings().llm_provider
    if provider == "fake":
        return FakeProvider()
    if provider == "gigachat":
        return GigaChatProvider()
    raise ValueError(f"Неизвестный LLM_PROVIDER: {provider}")
