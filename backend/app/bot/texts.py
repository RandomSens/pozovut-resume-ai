from app.config import get_settings


def credits_word(n: int) -> str:
    n10, n100 = n % 10, n % 100
    if n10 == 1 and n100 != 11:
        return "кредит"
    if n10 in (2, 3, 4) and n100 not in (12, 13, 14):
        return "кредита"
    return "кредитов"


def cr(n: int) -> str:
    return f"{n} {credits_word(n)}"


def start_text(b: dict) -> str:
    c = b["costs"]
    return (
        "Привет! Я «Позовут» — помогаю, чтобы на резюме откликались.\n\n"
        "Как это работает:\n"
        "1. Пришлите резюме — PDF, DOCX или текстом.\n"
        "2. Скопируйте страницу вакансии с hh.ru или другого сайта и пришлите текст.\n"
        f"3. Получите честный диагноз: почему резюме могут отсеять — {cr(c['diagnosis'])}.\n"
        f"4. Затем — резюме под эту вакансию и сопроводительное письмо — {cr(c['adaptation'])}.\n\n"
        f"На вашем счёте {cr(b['total'])}. Подбор вакансий под резюме — /feed. "
        "Проверка резюме без вакансии — /check"
        + (" (первая бесплатно)" if b["free_checks_left"] else "") + ".\n\n"
        "Я ничего не выдумываю: только переформулирую и подсвечиваю ваш реальный опыт."
    )


def consent_text() -> str:
    url = get_settings().public_base_url
    return (
        "Резюме — это персональные данные. Чтобы продолжить, подтвердите согласие на их "
        f"обработку по Политике: {url}/privacy\n\n"
        "Данные хранятся на серверах в РФ. Удалить их можно в любой момент командой /delete."
    )


VACANCY_HINT = (
    "Пришлите текст вакансии: откройте её на hh.ru или другом сайте, нажмите «Выбрать всё», "
    "скопируйте и вставьте сюда. Меню и прочее лишнее я уберу сам."
)

HELP = (
    "Команды:\n"
    "/start — начать\n"
    "/resume — загрузить новое резюме\n"
    "/vacancy — разобрать новую вакансию\n"
    "/balance — кредиты и тариф\n"
    "/check — проверить резюме без вакансии\n"
    "/feed [должность] — подобрать вакансии под резюме\n"
    "/buy — тарифы\n"
    "/ref — пригласить друга\n"
    "/delete — удалить мои данные\n"
    "/account — личный кабинет на сайте\n"
)


def balance_text(b: dict) -> str:
    c = b["costs"]
    lines = []
    if b["plan"] != "free":
        lines.append(f"Тариф {b['plan_title']} до {b['plan_expires_at'][:10]}. "
                     f"Кредитов по подписке: {b['sub_credits']} из {b['sub_allowance']}"
                     + (f", обновятся {b['sub_renews_at'][:10]}" if b["sub_renews_at"] else "") + ".")
    lines.append(f"Свои кредиты (не сгорают): {b['credits']}")
    lines.append(f"Всего: {cr(b['total'])}")
    lines.append(f"\nДиагноз — {cr(c['diagnosis'])}, адаптация — {cr(c['adaptation'])}, "
                 f"вопросы к собеседованию — {cr(c['interview'])}, проверка резюме — {cr(c['check'])}"
                 + (" (первая бесплатно)" if b["free_checks_left"] else "") + ".")
    if not get_settings().public_base_url.startswith("https://localhost"):
        lines.append(f"\nИстория, платежи и рефералы — в кабинете: {get_settings().public_base_url}/account")
    return "\n".join(lines)


def tariffs_text() -> str:
    from app.services import billing

    cat = billing.catalog()
    lines = ["Тарифы — оплата разовая, без автопродления:\n"]
    for p in cat["plans"]:
        lines.append(f"• {p['title']}: {p['credits']} кредитов в месяц — {p['month']['price_rub']} ₽ за месяц "
                     f"или {p['half_year']['price_rub']} ₽ за 6 месяцев (≈{p['half_year']['per_month_rub']} ₽/мес)")
    pk = cat["pack"]
    lines.append(f"• Докупить {pk['credits']} кредитов — {pk['price_rub']} ₽ (при активной подписке, не сгорают)")
    c = cat["costs"]
    lines.append(f"\nДиагноз — {cr(c['diagnosis'])}, адаптация (резюме + письмо) — {cr(c['adaptation'])}, "
                 f"вопросы к собеседованию — {cr(c['interview'])}. Правки по пожеланию — бесплатно.")
    return "\n".join(lines)
