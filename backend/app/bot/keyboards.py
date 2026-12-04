from urllib.parse import urlparse

from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.config import get_settings
from app.services import billing


def consent() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Согласен(на)", callback_data="consent")
    return kb.as_markup()


def after_diagnosis(job_id: int, has_questions: bool = False) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    c = billing.costs()
    if has_questions:
        kb.button(text="💬 Ответить на вопросы — усилить резюме", callback_data=f"answer:{job_id}")
    kb.button(text=f"✍️ Адаптировать резюме + письмо · {c['adaptation']} кр.", callback_data=f"tailor:{job_id}")
    kb.button(text=f"🎤 Вопросы к собеседованию · {c['interview']} кр.", callback_data=f"interview:{job_id}")
    kb.button(text="Другая вакансия", callback_data="newvacancy")
    kb.adjust(1)
    return kb.as_markup()


def products(with_pack: bool = False) -> InlineKeyboardMarkup:
    """Подписки; пакет кредитов — только тем, у кого подписка активна."""
    kb = InlineKeyboardBuilder()
    for p, info in billing.products().items():
        if not info.offered or (info.credits and not with_pack):
            continue
        kb.button(text=f"{info.title} — {info.price_rub} ₽", callback_data=f"buy:{p.value}")
    kb.adjust(1)
    return kb.as_markup()


def pay_link(url: str, payment_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="Оплатить по СБП", url=url)
    kb.button(text="Я оплатил(а) — проверить", callback_data=f"paycheck:{payment_id}")
    kb.adjust(1)
    return kb.as_markup()


def site_is_public() -> bool:
    """Telegram отклоняет кнопки со ссылками на localhost — весь ответ падает с BadRequest."""
    host = urlparse(get_settings().public_base_url).hostname or ""
    return (get_settings().public_base_url.startswith("https://") and "." in host
            and not host.endswith((".localhost", ".test", ".local")) and not host.startswith("127."))


def open_web(path: str = "/app") -> InlineKeyboardMarkup | None:
    if not site_is_public():
        return None
    kb = InlineKeyboardBuilder()
    kb.button(text="Открыть на сайте", url=f"{get_settings().public_base_url}{path}")
    return kb.as_markup()


def confirm_delete() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="Да, удалить", callback_data="delete:yes")
    kb.button(text="Отмена", callback_data="delete:no")
    return kb.as_markup()


def answering() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="Пропустить", callback_data="ans:skip")
    kb.button(text="Закончить", callback_data="ans:done")
    return kb.as_markup()


def revise(gen_id: int, what: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text=f"✏️ Поправить {what}", callback_data=f"rev:{gen_id}")
    return kb.as_markup()


def feed_item(company_code: str, vacancy_id: str, url: str | None) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text=f"Диагноз · {billing.costs()['diagnosis']} кр.", callback_data=f"fd:{company_code}:{vacancy_id}")
    if url and url.startswith("https://"):
        kb.button(text="Открыть вакансию", url=url)
    kb.adjust(2)
    return kb.as_markup()


def feed_more(offset: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="Ещё вакансии", callback_data=f"fm:{offset}")
    return kb.as_markup()
