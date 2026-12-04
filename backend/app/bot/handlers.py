"""Хендлеры бота. Вся логика — в app.services (общая с сайтом)."""

import asyncio
import io
import re

from aiogram import Bot, F, Router
from aiogram.enums import ChatAction, ParseMode
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, ErrorEvent, Message
from aiogram.types import User as TgUser
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import keyboards as kb
from app.bot import texts
from app.config import get_settings
from app.db.models import Job, PayStatus, Product, User
from app.logging import log
from app.services import billing, checkup, export, feed, referral, resume, tailoring, users
from app.services.errors import PaymentRequired, ServiceError

router = Router()
TG_LIMIT = 4000


class Flow(StatesGroup):
    resume = State()
    vacancy = State()
    email = State()
    answers = State()
    wish = State()


async def load_user(db: AsyncSession, tg: TgUser, ref: str | None = None) -> User:
    user, _ = await users.get_or_create(db, tg.id, tg.username, tg.first_name, ref_code=ref)
    return user


async def send_long(message: Message, md: str, **kwargs) -> None:
    """Markdown от LLM → HTML Telegram; > 4096 символов делим по строкам (теги не рвутся: они построчные)."""
    chunks, cur = [], ""
    for line in export.markdown_to_tg_html(md).split("\n"):
        if cur and len(cur) + len(line) + 1 > TG_LIMIT:
            chunks.append(cur)
            cur = ""
        cur += line + "\n"
    chunks = [c for c in [*chunks, cur] if c.strip()]
    for i, chunk in enumerate(chunks):
        await message.answer(chunk, parse_mode=ParseMode.HTML, **(kwargs if i == len(chunks) - 1 else {}))


async def keep_typing(bot: Bot, chat_id: int, stop: asyncio.Event) -> None:
    while not stop.is_set():
        await bot.send_chat_action(chat_id, ChatAction.TYPING)
        try:
            await asyncio.wait_for(stop.wait(), timeout=4.5)
        except TimeoutError:
            pass


async def ask_resume_or_vacancy(message: Message, db: AsyncSession, user: User, state: FSMContext) -> None:
    if user.pd_consent_at is None:
        await message.answer(texts.consent_text(), reply_markup=kb.consent())
    elif await tailoring.get_resume(db, user) is None:
        await state.set_state(Flow.resume)
        await message.answer("Пришлите резюме: файл PDF/DOCX или просто вставьте текст.")
    else:
        await state.set_state(Flow.vacancy)
        await message.answer(texts.VACANCY_HINT + "\n\nНовое резюме — /resume")


@router.message(CommandStart())
async def start(message: Message, command: CommandObject, db: AsyncSession, state: FSMContext):
    ref = command.args[4:] if command.args and command.args.startswith("ref_") else None
    user = await load_user(db, message.from_user, ref)
    b = await billing.balance(db, user)
    await message.answer(texts.start_text(b))
    await ask_resume_or_vacancy(message, db, user, state)


@router.message(Command("help"))
async def help_(message: Message):
    await message.answer(texts.HELP)


@router.callback_query(F.data == "consent")
async def consent(cb: CallbackQuery, db: AsyncSession, state: FSMContext):
    user = await load_user(db, cb.from_user)
    await users.give_consent(db, user)
    await cb.answer("Спасибо!")
    await cb.message.edit_reply_markup()
    await ask_resume_or_vacancy(cb.message, db, user, state)


@router.message(Command("resume"))
async def cmd_resume(message: Message, db: AsyncSession, state: FSMContext):
    user = await load_user(db, message.from_user)
    if user.pd_consent_at is None:
        return await message.answer(texts.consent_text(), reply_markup=kb.consent())
    await state.set_state(Flow.resume)
    await message.answer("Пришлите новое резюме: PDF/DOCX или текст.")


@router.message(Command("vacancy"))
@router.callback_query(F.data == "newvacancy")
async def cmd_vacancy(event: Message | CallbackQuery, db: AsyncSession, state: FSMContext):
    msg = event.message if isinstance(event, CallbackQuery) else event
    if isinstance(event, CallbackQuery):
        await event.answer()
    user = await load_user(db, event.from_user)
    await ask_resume_or_vacancy(msg, db, user, state)


@router.message(Flow.resume, F.document)
async def resume_file(message: Message, bot: Bot, db: AsyncSession, state: FSMContext):
    doc = message.document
    if doc.file_size and doc.file_size > resume.MAX_FILE_BYTES:
        return await message.answer("Файл больше 10 МБ. Пришлите поменьше или текстом.")
    buf = io.BytesIO()
    await bot.download(doc, destination=buf)
    await _save_resume(message, db, state, lambda: resume.extract_text(buf.getvalue(), doc.file_name or ""))


@router.message(Flow.resume, F.text & ~F.text.startswith("/"))
async def resume_text(message: Message, db: AsyncSession, state: FSMContext):
    await _save_resume(message, db, state, lambda: resume.validate_text(message.text))


async def _save_resume(message: Message, db: AsyncSession, state: FSMContext, extract) -> None:
    user = await load_user(db, message.from_user)
    try:
        text = await asyncio.to_thread(extract)  # pdfplumber синхронный
        await tailoring.save_resume(db, user, text)
    except ServiceError as e:
        return await message.answer(e.message)
    await state.set_state(Flow.vacancy)
    preview = text[:300].rstrip() + ("…" if len(text) > 300 else "")
    await message.answer(f"Резюме сохранено. Начало:\n\n{preview}\n\n"
                         "Если текст распознан криво — пришлите резюме текстом.\n\n"
                         + texts.VACANCY_HINT)


@router.message(Flow.vacancy, F.text & ~F.text.startswith("/"))
async def vacancy(message: Message, bot: Bot, db: AsyncSession):
    user = await load_user(db, message.from_user)
    stop = asyncio.Event()
    typing = asyncio.create_task(keep_typing(bot, message.chat.id, stop))
    await message.answer("Изучаю вакансию и резюме… обычно 20–60 секунд.")
    try:
        job, gen = await tailoring.diagnose(db, user, message.text)
    except ServiceError as e:
        return await message.answer(e.message)
    finally:
        stop.set()
        await typing
    await send_diagnosis(message, job, gen)


async def send_diagnosis(message: Message, job, gen) -> None:
    title = f"**Диагноз: {job.title}**" + (f" — {job.employer}" if job.employer else "")
    has_q = bool(tailoring.extract_questions(gen.output_text))
    await send_long(message, title + "\n\n" + gen.output_text, reply_markup=kb.after_diagnosis(job.id, has_q))


@router.callback_query(F.data.startswith("tailor:"))
async def do_tailor(cb: CallbackQuery, bot: Bot, db: AsyncSession):
    await cb.answer("Готовлю резюме и письмо…")
    user = await load_user(db, cb.from_user)
    job_id = int(cb.data.split(":")[1])
    stop = asyncio.Event()
    typing = asyncio.create_task(keep_typing(bot, cb.message.chat.id, stop))
    await cb.message.answer("Пишу резюме под вакансию и письмо, потом сверяю каждый факт с вашим резюме… 1–2 минуты.")
    try:
        r, c = await tailoring.tailor(db, user, job_id)
    except PaymentRequired as e:
        return await cb.message.answer(e.message + "\n\n" + texts.tariffs_text(),
                                       reply_markup=kb.products(with_pack=billing.subscription_active(user)))
    except ServiceError as e:
        return await cb.message.answer(e.message)
    finally:
        stop.set()
        await typing
    await send_resume(cb.message, r)
    await send_cover(cb.message, c)
    b = await billing.balance(db, user)
    await cb.message.answer("Проверьте текст перед отправкой и откликайтесь сами.\n\n" + texts.balance_text(b),
                            reply_markup=kb.open_web())


# ---------- проверка резюме и собеседование ----------

async def _with_typing(bot: Bot, chat_id: int, coro):
    stop = asyncio.Event()
    typing = asyncio.create_task(keep_typing(bot, chat_id, stop))
    try:
        return await coro
    finally:
        stop.set()
        await typing


@router.message(Command("check"))
async def cmd_check(message: Message, bot: Bot, db: AsyncSession, state: FSMContext):
    user = await load_user(db, message.from_user)
    if user.pd_consent_at is None or await tailoring.get_resume(db, user) is None:
        return await ask_resume_or_vacancy(message, db, user, state)
    await message.answer("Разбираю резюме… около минуты.")
    try:
        text = await _with_typing(bot, message.chat.id, checkup.check_resume(db, user))
    except PaymentRequired as e:
        return await message.answer(e.message + "\n\n" + texts.tariffs_text(),
                                    reply_markup=kb.products(with_pack=billing.subscription_active(user)))
    except ServiceError as e:
        return await message.answer(e.message)
    await send_long(message, text)
    await message.answer("Хотите проверить под конкретную вакансию? Пришлите её текст.")


@router.callback_query(F.data.startswith("interview:"))
async def do_interview(cb: CallbackQuery, bot: Bot, db: AsyncSession):
    await cb.answer()
    user = await load_user(db, cb.from_user)
    await cb.message.answer("Готовлю вопросы к собеседованию… около минуты.")
    try:
        gen = await _with_typing(bot, cb.message.chat.id, tailoring.interview(db, user, int(cb.data.split(":")[1])))
    except PaymentRequired as e:
        return await cb.message.answer(e.message + "\n\n" + texts.tariffs_text(),
                                       reply_markup=kb.products(with_pack=billing.subscription_active(user)))
    except ServiceError as e:
        return await cb.message.answer(e.message)
    await send_long(cb.message, "## Подготовка к собеседованию\n\n" + gen.output_text)


# ---------- лента вакансий ----------

FEED_PAGE = 5


def _feed_card(it: dict) -> str:
    head = (f"**{it['match']}%** · " if it["match"] is not None else "") + f"**{it['title']}**"
    lines = [head, ", ".join(filter(None, [it["company"], it["region"]]))]
    if it["salary"] or it["schedule"]:
        lines.append(" · ".join(filter(None, [it["salary"], it["schedule"]])))
    if it["matched"]:
        lines.append("Совпадает: " + ", ".join(it["matched"]))
    if it["missing"]:
        lines.append("Не хватает: " + ", ".join(it["missing"]))
    if it["match"] is None:
        lines.append("Требований мало — точно скажет диагноз.")
    return "\n".join(lines)


async def _show_feed(message: Message, user: User, db: AsyncSession, state: FSMContext, offset: int) -> None:
    data = await state.get_data()
    query = data.get("feed_query")
    resume_obj = await tailoring.get_resume(db, user)
    try:
        result = await feed.feed(tailoring.resume_source(resume_obj), query)
    except ServiceError as e:
        return await message.answer(e.message)
    items = result["items"][offset:offset + FEED_PAGE]
    if not items:
        return await message.answer(f"По запросу «{query}» вакансий больше нет. Попробуйте другой: /feed <должность>")
    if offset == 0:
        await message.answer(f"Вакансии «{query}» из базы «Работа России» — {result['total']} шт. "
                             "Сверху — с наибольшим совпадением с вашим резюме (по ключевым словам).")
    for it in items:
        await send_long(message, _feed_card(it), reply_markup=kb.feed_item(it["company_code"], it["id"], it["url"]))
    if offset + FEED_PAGE < len(result["items"]):
        await message.answer("Показать ещё?", reply_markup=kb.feed_more(offset + FEED_PAGE))


@router.message(Command("feed"))
async def cmd_feed(message: Message, command: CommandObject, db: AsyncSession, state: FSMContext):
    user = await load_user(db, message.from_user)
    resume_obj = await tailoring.get_resume(db, user) if user.pd_consent_at else None
    if resume_obj is None:
        return await ask_resume_or_vacancy(message, db, user, state)
    query = (command.args or "").strip() or feed.guess_query(tailoring.resume_source(resume_obj))
    if not query:
        return await message.answer("Напишите, какую должность искать: /feed Python-разработчик")
    await state.update_data(feed_query=query[:100])
    await message.answer("Ищу вакансии…")
    await _show_feed(message, user, db, state, 0)


@router.callback_query(F.data.startswith("fm:"))
async def feed_more(cb: CallbackQuery, db: AsyncSession, state: FSMContext):
    await cb.answer()
    await cb.message.edit_reply_markup()
    user = await load_user(db, cb.from_user)
    await _show_feed(cb.message, user, db, state, int(cb.data.split(":")[1]))


@router.callback_query(F.data.startswith("fd:"))
async def feed_diagnosis(cb: CallbackQuery, bot: Bot, db: AsyncSession):
    await cb.answer("Делаю диагноз…")
    user = await load_user(db, cb.from_user)
    _, company_code, vacancy_id = cb.data.split(":", 2)
    await cb.message.answer("Изучаю вакансию и резюме… обычно 20–40 секунд.")
    try:
        job, gen = await _with_typing(bot, cb.message.chat.id,
                                      tailoring.diagnose_from_feed(db, user, company_code, vacancy_id))
    except PaymentRequired as e:
        return await cb.message.answer(e.message + "\n\n" + texts.tariffs_text(),
                                       reply_markup=kb.products(with_pack=billing.subscription_active(user)))
    except ServiceError as e:
        return await cb.message.answer(e.message)
    await send_diagnosis(cb.message, job, gen)


# ---------- уточняющие вопросы ----------

@router.callback_query(F.data.startswith("answer:"))
async def start_answers(cb: CallbackQuery, db: AsyncSession, state: FSMContext):
    await cb.answer()
    user = await load_user(db, cb.from_user)
    job_id = int(cb.data.split(":")[1])
    gens = await tailoring.job_generations(db, user, job_id)
    questions = tailoring.extract_questions(gens["diagnosis"].output_text) if "diagnosis" in gens else []
    if not questions:
        return await cb.message.answer("Вопросов к резюме нет — можно сразу адаптировать.")
    await state.set_state(Flow.answers)
    await state.update_data(job_id=job_id, questions=questions, idx=0, answers=[])
    await cb.message.answer(
        "Отвечайте коротко и только правду — ответы станут частью вашего резюме для этой и следующих "
        "вакансий. Не знаете или не было — жмите «Пропустить»."
    )
    await _ask_next(cb.message, state)


async def _ask_next(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    qs, idx = data["questions"], data["idx"]
    await message.answer(f"Вопрос {idx + 1} из {len(qs)}:\n{qs[idx]}", reply_markup=kb.answering())


async def _advance(message: Message, state: FSMContext, db: AsyncSession, bot: Bot, tg_user: TgUser,
                   answer: str | None) -> None:
    data = await state.get_data()
    answers = data["answers"] + ([[data["questions"][data["idx"]], answer]] if answer else [])
    idx = data["idx"] + 1
    await state.update_data(answers=answers, idx=idx)
    if idx < len(data["questions"]):
        return await _ask_next(message, state)
    await _finish_answers(message, state, db, bot, tg_user)


async def _finish_answers(message: Message, state: FSMContext, db: AsyncSession, bot: Bot,
                          tg_user: TgUser) -> None:
    data = await state.get_data()
    await state.set_state(Flow.vacancy)
    if not data.get("answers"):
        return await message.answer("Ничего не добавили. Можно адаптировать резюме как есть — кнопка выше.")
    user = await load_user(db, tg_user)
    stop = asyncio.Event()
    typing = asyncio.create_task(keep_typing(bot, message.chat.id, stop))
    await message.answer("Спасибо! Добавляю ответы к резюме и пересчитываю диагноз…")
    try:
        job, gen = await tailoring.add_answers(db, user, data["job_id"], [tuple(a) for a in data["answers"]])
    except ServiceError as e:
        return await message.answer(e.message)
    finally:
        stop.set()
        await typing
    await send_diagnosis(message, job, gen)


@router.message(Flow.answers, F.text & ~F.text.startswith("/"))
async def answer_text(message: Message, state: FSMContext, db: AsyncSession, bot: Bot):
    await _advance(message, state, db, bot, message.from_user, message.text.strip()[:1000])


@router.callback_query(Flow.answers, F.data.startswith("ans:"))
async def answer_button(cb: CallbackQuery, state: FSMContext, db: AsyncSession, bot: Bot):
    await cb.answer()
    await cb.message.edit_reply_markup()
    if cb.data == "ans:done":
        return await _finish_answers(cb.message, state, db, bot, cb.from_user)
    await _advance(cb.message, state, db, bot, cb.from_user, None)


async def send_resume(message: Message, gen) -> None:
    resume_md, notes_md = export.split_resume(gen.output_text)
    await message.answer_document(
        BufferedInputFile(export.markdown_to_docx(resume_md), filename=f"rezume-{gen.job_id}-{gen.id}.docx"),
        caption="Резюме под вакансию — файл для отклика. Текст ниже.",
    )
    if notes_md:
        await send_long(message, resume_md)
        await send_long(message, notes_md, reply_markup=kb.revise(gen.id, "резюме"))
    else:
        await send_long(message, resume_md, reply_markup=kb.revise(gen.id, "резюме"))


async def send_cover(message: Message, gen) -> None:
    await send_long(message, "## Сопроводительное письмо\n\n" + gen.output_text,
                    reply_markup=kb.revise(gen.id, "письмо"))


# ---------- правка по пожеланию ----------

@router.callback_query(F.data.startswith("rev:"))
async def start_revision(cb: CallbackQuery, state: FSMContext):
    await cb.answer()
    await state.set_state(Flow.wish)
    await state.update_data(gen_id=int(cb.data.split(":")[1]))
    await cb.message.answer(
        "Что поправить? Например: «короче, на одну страницу», «акцент на руководстве командой», "
        "«более официальный тон». Добавить то, чего нет в резюме, я не смогу — только честно переписать."
    )


@router.message(Flow.wish, F.text & ~F.text.startswith("/"))
async def do_revision(message: Message, bot: Bot, db: AsyncSession, state: FSMContext):
    data = await state.get_data()
    await state.set_state(Flow.vacancy)
    user = await load_user(db, message.from_user)
    stop = asyncio.Event()
    typing = asyncio.create_task(keep_typing(bot, message.chat.id, stop))
    await message.answer("Переписываю и сверяю факты… около минуты.")
    try:
        gen = await tailoring.revise(db, user, data["gen_id"], message.text)
    except ServiceError as e:
        return await message.answer(e.message)
    finally:
        stop.set()
        await typing
    await (send_resume if gen.type.value == "resume" else send_cover)(message, gen)
    job = await db.get(Job, gen.job_id)
    await message.answer(f"Осталось правок для этой вакансии: {tailoring.revisions_left(job)}.")


@router.message(Command("balance"))
async def cmd_balance(message: Message, db: AsyncSession):
    user = await load_user(db, message.from_user)
    await message.answer(texts.balance_text(await billing.balance(db, user)))


@router.message(Command("buy"))
async def cmd_buy(message: Message, db: AsyncSession):
    user = await load_user(db, message.from_user)
    await message.answer(texts.tariffs_text(),
                         reply_markup=kb.products(with_pack=billing.subscription_active(user)))


@router.callback_query(F.data.startswith("buy:"))
async def buy(cb: CallbackQuery, db: AsyncSession, state: FSMContext):
    await cb.answer()
    product = Product(cb.data.split(":")[1])
    user = await load_user(db, cb.from_user)
    if user.receipt_email:
        return await _create_payment(cb.message, db, user, product, user.receipt_email)
    await state.update_data(product=product.value)
    await state.set_state(Flow.email)
    await cb.message.answer("Укажите email — на него придёт кассовый чек (54-ФЗ).")


@router.message(Flow.email, F.text & ~F.text.startswith("/"))
async def email(message: Message, db: AsyncSession, state: FSMContext):
    data = await state.get_data()
    user = await load_user(db, message.from_user)
    if await _create_payment(message, db, user, Product(data["product"]), message.text):
        await state.set_state(Flow.vacancy)


async def _create_payment(message: Message, db: AsyncSession, user: User, product: Product, email: str) -> bool:
    try:
        payment, url = await billing.create_payment(db, user, product, email)
    except ServiceError as e:
        await message.answer(e.message)
        return False
    await message.answer(f"Сумма: {payment.amount_rub} ₽. Оплата по СБП — откроется приложение банка.",
                         reply_markup=kb.pay_link(url, payment.id))
    return True


@router.callback_query(F.data.startswith("paycheck:"))
async def paycheck(cb: CallbackQuery, db: AsyncSession):
    user = await load_user(db, cb.from_user)
    try:
        p = await billing.refresh_payment(db, user, int(cb.data.split(":")[1]))
    except ServiceError as e:
        return await cb.answer(e.message, show_alert=True)
    if p.status == PayStatus.succeeded:
        await db.refresh(user)
        await cb.answer("Оплата прошла!")
        await cb.message.answer("Спасибо! Оплата получена.\n\n" + texts.balance_text(await billing.balance(db, user)))
    elif p.status == PayStatus.canceled:
        await cb.answer("Платёж отменён.", show_alert=True)
    else:
        await cb.answer("Оплата ещё не поступила. Проверьте через минуту.", show_alert=True)


@router.message(Command("account"))
async def cmd_account(message: Message):
    if not kb.site_is_public():
        return await message.answer("Личный кабинет на сайте заработает после запуска сайта. "
                                    "Пока баланс — /balance, приглашения — /ref.")
    await message.answer("Личный кабинет: история вакансий, платежи, резюме, рефералы.",
                         reply_markup=kb.open_web("/account"))


@router.message(Command("ref"))
async def cmd_ref(message: Message, db: AsyncSession):
    user = await load_user(db, message.from_user)
    links = referral.links(user)
    st = await referral.stats(db, user)
    await message.answer(
        f"Пригласите друга: когда он впервые оплатит тариф, вы получите "
        f"{texts.cr(get_settings().referral_reward_credits)}.\n\n"
        f"Ссылка на бота: {links['bot']}\nНа сайт: {links['web']}\n\n"
        f"Приглашено: {st['invited']}, оплатили: {st['paid']}"
    )


@router.message(Command("delete"))
async def cmd_delete(message: Message):
    await message.answer("Удалить ваше резюме, вакансии и результаты? Баланс и тариф сохранятся.",
                         reply_markup=kb.confirm_delete())


@router.callback_query(F.data.startswith("delete:"))
async def delete(cb: CallbackQuery, db: AsyncSession, state: FSMContext):
    await cb.message.edit_reply_markup()
    if cb.data != "delete:yes":
        return await cb.answer("Отменено")
    user = await load_user(db, cb.from_user)
    await users.delete_data(db, user)
    await state.clear()
    await cb.answer()
    log.info("user_data_deleted", user_id=user.id)
    await cb.message.answer("Готово: данные удалены, согласие отозвано. Чтобы начать заново — /start")


# ---------- владелец ----------

def is_admin(message: Message) -> bool:
    return bool(get_settings().admin_tg_id) and message.from_user.id == get_settings().admin_tg_id


ADMIN_HELP = (
    "Команды владельца:\n"
    "/stats — сводка\n"
    "/user <tg_id или @ник> — карточка пользователя\n"
    "/give <кто> <N> — начислить N кредитов (минус — списать)\n"
    "/sub <кто> <pro|premium> <дней> — выдать тариф"
)


@router.message(Command("stats"))
async def cmd_stats(message: Message, db: AsyncSession):
    if not is_admin(message):
        return
    s = await users.admin_stats(db)
    await message.answer(
        f"Пользователей: {s['users']}\nПлатящих: {s['paying']}\nВыручка: {s['revenue_rub']} ₽\n"
        f"Генераций: {s['generations']}\nРасход на токены: {s['llm_cost_rub']} ₽\n\n" + ADMIN_HELP
    )


async def _admin_target(message: Message, command: CommandObject, db: AsyncSession, nargs: int):
    args = (command.args or "").split()
    if len(args) != nargs:
        await message.answer(ADMIN_HELP)
        return None, args
    target = await users.find(db, args[0])
    if not target:
        await message.answer(f"Не нашёл пользователя «{args[0]}». Он должен хотя бы раз написать боту /start.")
        return None, args
    return target, args


def _card_text(c: dict) -> str:
    plan = (f"{c['plan_title']} до {c['plan_expires_at'][:10]}, по подписке {c['sub_credits']}/{c['sub_allowance']}"
            if c["plan"] != "free" else "бесплатный")
    return (f"@{c['username'] or '—'} · tg_id {c['tg_id']} · id {c['id']}\nС {c['created_at']}, "
            f"согласие: {'да' if c['consent'] else 'нет'}\nТариф: {plan}\nСвои кредиты: {c['credits']}, "
            f"проверок резюме бесплатно: {c['free_checks_left']}\n"
            f"Вакансий: {c['jobs']}, оплат: {c['payments']} на {c['paid_rub']} ₽")


@router.message(Command("user"))
async def cmd_user(message: Message, command: CommandObject, db: AsyncSession):
    if not is_admin(message):
        return
    target, _ = await _admin_target(message, command, db, 1)
    if target:
        await message.answer(_card_text(await users.card(db, target)))


@router.message(Command("give"))
async def cmd_give(message: Message, command: CommandObject, db: AsyncSession):
    if not is_admin(message):
        return
    target, args = await _admin_target(message, command, db, 2)
    if not target:
        return
    if not re.fullmatch(r"-?\d{1,4}", args[1]):
        return await message.answer("Число должно быть целым, например /give @user 5")
    await users.admin_adjust(db, message.from_user.id, target, credits=int(args[1]))
    await db.refresh(target)
    await message.answer("Готово.\n\n" + _card_text(await users.card(db, target)))


@router.message(Command("sub"))
async def cmd_sub(message: Message, command: CommandObject, db: AsyncSession):
    if not is_admin(message):
        return
    target, args = await _admin_target(message, command, db, 3)
    if not target:
        return
    if args[1] not in ("pro", "premium") or not re.fullmatch(r"\d{1,4}", args[2]):
        return await message.answer("Формат: /sub @user pro 30")
    await users.admin_adjust(db, message.from_user.id, target, plan=args[1], days=int(args[2]))
    await db.refresh(target)
    await message.answer("Готово.\n\n" + _card_text(await users.card(db, target)))


@router.error()
async def on_error(event: ErrorEvent):
    """Любой непойманный сбой: пишем в лог и отвечаем пользователю, а не молчим."""
    log.error("bot_unhandled", error=type(event.exception).__name__, detail=str(event.exception)[:300])
    upd = event.update
    msg = upd.message or (upd.callback_query.message if upd.callback_query else None)
    if msg:
        try:
            await msg.answer("Что-то пошло не так. Попробуйте ещё раз — или /start.")
        except Exception:  # чат недоступен — тут уже ничего не сделать
            pass
    return True


@router.message(F.document | F.text)
async def fallback(message: Message, bot: Bot, db: AsyncSession, state: FSMContext):
    """Состояние потерялось (например, рестарт бота): ведём пользователя дальше по шагам."""
    user = await load_user(db, message.from_user)
    if (message.text and not message.text.startswith("/") and user.pd_consent_at
            and await tailoring.get_resume(db, user)):
        await state.set_state(Flow.vacancy)
        return await vacancy(message, bot, db)
    await ask_resume_or_vacancy(message, db, user, state)
