from app.services.guard import strip_unsupported_skills

RESUME = "Python-разработчик. Навыки: Python, FastAPI, PostgreSQL, pytest, Git, Linux. Работала в 1С:Бухгалтерия."
VACANCY = "Требования: Python, FastAPI, Docker, Kafka. Опыт с 1С:ЗУП и НДС. Реклама в Яндекс Директ и VK Ads."

MD = """# Python-разработчик

## Ключевые навыки
Python, FastAPI, PostgreSQL, Docker (есть желание освоить), Kafka, Git, коммуникабельность

## Опыт работы
- Работал с Docker — это не раздел навыков, не трогаем

---
## Теги для блока «Ключевые навыки» на hh.ru
Python, FastAPI, Docker, Яндекс Директ, НДС, 1С:ЗУП, pytest, Linux

## Что изменено
- Пробелы: Docker, Kafka
"""


def test_strips_vacancy_terms_absent_in_resume():
    out, removed = strip_unsupported_skills(MD, RESUME, VACANCY)
    skills = out.split("## Ключевые навыки")[1].split("##")[0]
    tags = out.split("hh.ru")[1].split("##")[0]
    assert "Docker" not in skills and "Kafka" not in skills
    assert "Python, FastAPI, PostgreSQL" in skills and "Git" in skills
    assert "коммуникабельность" not in skills  # качества нет в резюме — тоже выдумка
    for bad in ("Docker", "Яндекс Директ", "НДС", "ЗУП"):
        assert bad not in tags
    assert "pytest" in tags and "Linux" in tags
    assert "Работал с Docker" in out and "Пробелы: Docker, Kafka" in out  # прочие разделы не трогаем
    assert len(removed) == 7


def test_bulleted_skills():
    md = "## Ключевые навыки\n- Таргет ВКонтакте\n- Яндекс Метрика\n- Копирайтинг\n\n## Опыт\n"
    out, removed = strip_unsupported_skills(md, "Таргет ВКонтакте, копирайтинг", "Нужны Яндекс Метрика и ВКонтакте")
    assert "Яндекс Метрика" not in out and "Таргет ВКонтакте" in out and "Копирайтинг" in out
    assert removed == ["Яндекс Метрика"]


def test_clean_output_untouched():
    md = "## Ключевые навыки\nPython, FastAPI\n"
    assert strip_unsupported_skills(md, RESUME, VACANCY) == (md, [])


def test_latin_lookalikes_are_same_skill():
    md = "## Ключевые навыки\n1C:Бухгалтерия 8.3, Excel\n"  # «1C» латиницей
    out, removed = strip_unsupported_skills(md, "Работала в 1С:Бухгалтерия 8.3, Excel", "Нужен 1С:ЗУП")
    assert removed == [] and "1C:Бухгалтерия 8.3" in out


def test_vague_unsupported_tags_removed():
    resume = "Вела ВКонтакте и Telegram, запускала таргетированную рекламу с бюджетом 30 000 ₽. Копирайтинг."
    md = ("## Теги для блока «Ключевые навыки» на hh.ru\n"
          "ВКонтакте, таргетированная реклама, копирайтинг, аналитика, привлечение клиентов, креативные идеи, "
          "управление рекламным бюджетом\n")
    out, removed = strip_unsupported_skills(md, resume, "")
    assert removed == ["аналитика", "привлечение клиентов", "креативные идеи"]
    assert "таргетированная реклама" in out and "управление рекламным бюджетом" in out


def test_fix_coverage_counts_required_rows():
    from app.services.guard import fix_coverage

    md = ("## Покрытие требований: 80%\n\n| Требование | Подтверждение | Статус |\n|---|---|---|\n"
          "| Python (обяз.) | есть | ✅ |\n| FastAPI (обяз.) | есть | ✅ |\n| PostgreSQL (обяз.) | частично | ⚠️ |\n"
          "| Docker (обяз.) | — | ❌ |\n| Redis | — | ❌ |\n")
    assert fix_coverage(md).startswith("## Покрытие требований: 50%")  # (1+1+0.5+0+0)/5
    assert fix_coverage("## Покрытие требований: 50%\nбез таблицы") == "## Покрытие требований: 50%\nбез таблицы"


def test_aliases_vk():
    md = "## Ключевые навыки\nТаргетированная реклама VK, ТГ\n"
    out, removed = strip_unsupported_skills(md, "Навыки: таргет ВК, Telegram", "")
    assert removed == [] and "VK" in out


def test_fix_contacts_restores_mangled_city():
    from app.services.guard import fix_contacts

    src = "Ivan Volkov\nivan@example.com | +7 900 555-66-77 | Saint Petersburg"
    md = "# Ivan Volkov\n+7 900 555-66-77 · ivan@example.com · Saint Pyotrsburg\n\n**Желаемая должность:** QA\n"
    assert "Saint Petersburg" in fix_contacts(md, src)
    # переведённый город (нет похожего слова) и прочий текст не трогаем
    md2 = "# Ivan Volkov\nivan@example.com · Санкт-Петербург\n\n## Опыт работы\nPyotrsburg"
    assert fix_contacts(md2, src) == md2


def test_verify_diagnosis_downgrades_unsupported_rows():
    from app.services.guard import UNVERIFIED_NOTE, verify_diagnosis

    resume = "Python-разработчик в ООО «Ромашка», FastAPI, PostgreSQL. Ответ: никакие"
    md = ("## Покрытие требований: 100%\n\n| Требование | Чем подтверждается в резюме | Статус |\n|---|---|---|\n"
          "| Python (обяз.) | Python-разработчик в «Ромашке» | ✅ |\n"
          "| Аналитическое мышление (обяз.) | желание развиваться в этой области | ✅ |\n"
          "| Инициативность | стремление развивать аналитику | ⚠️ |\n\n## Почему могут отсеять\nПричин нет")
    out = verify_diagnosis(md, resume)
    assert out.startswith("## Покрытие требований: 33%")
    assert "| Python (обяз.) | Python-разработчик в «Ромашке» | ✅ |" in out
    assert "| Аналитическое мышление (обяз.) | нет в резюме | ❌ |" in out
    assert "Инициативность | нет в резюме | ❌" in out
    assert out.index(UNVERIFIED_NOTE) < out.index("## Почему могут отсеять")


def test_verify_diagnosis_keeps_honest_table():
    from app.services.guard import verify_diagnosis

    md = ("## Покрытие требований: 50%\n\n| Требование | Чем подтверждается | Статус |\n|---|---|---|\n"
          "| FastAPI | разрабатывал REST API на FastAPI | ✅ |\n| Docker | — | ❌ |\n")
    out = verify_diagnosis(md, "Разрабатывал REST API на FastAPI")
    assert "нет в резюме" not in out and out.startswith("## Покрытие требований: 50%")


def test_verify_diagnosis_named_requirement_and_english():
    from app.services.guard import verify_diagnosis

    md = ("## Покрытие требований: 0%\n\n| Требование | Чем подтверждается | Статус |\n|---|---|---|\n"
          "| 1С:Бухгалтерия 8.3 (обяз.) | опыт работы в программе | ✅ |\n")
    assert "нет в резюме" not in verify_diagnosis(md, "Работала в 1С:Бухгалтерия 8.3")
    md_en = md.replace("1С:Бухгалтерия 8.3", "Ручное тестирование")
    md_en = md_en.replace("опыт работы в программе", "пишет тест-кейсы")
    assert "нет в резюме" not in verify_diagnosis(md_en, "QA Engineer. Wrote 400+ manual test cases in TestRail")


def test_clean_resume_output_removes_template_traces():
    from app.services.guard import clean_resume_output

    md = ("# Иван Иванов\nТелефон · Email · Telegram · Город\n\n**Желаемая должность:** Стажёр\n\n"
          "## Опыт работы\nРаздела \"Опыт работы\" нет, так как в резюме отсутствует информация.\n\n"
          "## Образование\n### КФУ\nПрограммная инженерия, 2027\n\n"
          "## Курсы и повышение квалификации\nСведения о курсах отсутствуют.\n\n"
          "## Ключевые навыки\nPython, Git\n\n## Что изменено\n- Отсутствует опыт работы — указано как пробел\n")
    out = clean_resume_output(md)
    assert "Телефон · Email" not in out and "Опыт работы" not in out and "Курсы" not in out
    assert "## Образование\n### КФУ" in out and "Python, Git" in out
    assert "Отсутствует опыт работы — указано как пробел" in out  # «Что изменено» не трогаем
    real = "# Иван Иванов\n+7 900 000-00-00 · ivan@mail.ru · Казань\n\n## Опыт работы\n- Разработал API\n"
    assert clean_resume_output(real) == real
    assert clean_resume_output("# Иван\n+7 900 · <email> · <город>\n") == "# Иван\n+7 900\n"


def test_fix_contacts_drops_invented_city():
    from app.services.guard import fix_contacts

    src = "Иван Петров\nСтудент КФУ, ivan@mail.ru, +7 900 111-22-33"
    md = "# Иван Петров\n+7 900 111-22-33 · ivan@mail.ru · Москва\n\n## Образование\n"
    assert fix_contacts(md, src).split("\n")[1] == "+7 900 111-22-33 · ivan@mail.ru"
    md_only_city = "# Иван Петров\nМосква\n\n## Образование\n"
    assert "Москва" not in fix_contacts(md_only_city, src)
    md_real = "# Иван Петров\n+7 900 111-22-33 · Казань\n"
    assert "Казань" in fix_contacts(md_real, src + "\nг. Казань")


def test_compound_skill_matches_inflected_source():
    md = "## Ключевые навыки\nЯндекс.Карты, 1С\n"
    out, removed = strip_unsupported_skills(md, "Строил маршруты в Яндекс Картах, работа в 1С", "")
    assert removed == [] and "Яндекс.Карты" in out


def test_clean_interview_drops_knowledge_claims_in_gaps():
    from app.services.guard import clean_interview

    md = ("## Вопросы по вашему опыту\n**Вопрос.** API?\nКак сказать: Я знаком с FastAPI по работе.\n\n"
          "## Вопросы о пробелах\n**Вопрос.** Kafka?\nКак ответить честно: Опыта с Kafka нет. "
          "Но я знаком с концепцией очередей сообщений. Готов изучить на курсе.\n")
    out = clean_interview(md)
    assert "Опыта с Kafka нет. Готов изучить на курсе." in out
    assert "концепцией" not in out
    assert "Я знаком с FastAPI по работе." in out  # раздел опыта не трогаем — там опора на резюме
