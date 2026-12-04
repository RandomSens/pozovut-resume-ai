"""Страховка от выдуманных навыков в ответе LLM (детерминированная, без модели).

Модель иногда переносит требования вакансии в список навыков кандидата. В разделах
«Ключевые навыки» и «Теги для hh.ru» пункт удаляется, если:
- в нём есть «именованный» термин (латиница, аббревиатура, имя собственное вроде «Яндекс Директ»),
  которого нет в исходном резюме;
- или меньше половины его значимых слов встречается в исходном резюме («привлечение клиентов»,
  «креативные идеи»). Сравнение по первым 5 буквам, чтобы ловить разные формы слова.
"""

import re
from difflib import SequenceMatcher

_SECTION = re.compile(r"^(#{2,3}\s*(Ключевые навыки|Теги[^\n]*))\s*$", re.M | re.I)
_NEXT_HEADING = re.compile(r"^#{1,3}\s|^---\s*$", re.M)
_WORD = re.compile(r"[A-Za-zА-Яа-яЁё0-9][A-Za-zА-Яа-яЁё0-9+#.\-]*")


# латиница, неотличимая от кириллицы: «1C» и «1С», «PHP» и «РНР» — для сравнения это одно и то же
_HOMOGLYPHS = str.maketrans("acekmhoptxyb", "асекмнортхуь")


def _norm(text: str) -> str:
    return text.lower().translate(_HOMOGLYPHS)


# одно и то же разными словами — чтобы «таргет VK» не считался выдумкой при «таргет ВК» в резюме
_ALIASES = {"vk": "вконтакте", "вк": "вконтакте", "тг": "telegram", "телеграм": "telegram",
            "телеграмм": "telegram", "эксель": "excel", "гит": "git"}


def _stem(w: str) -> str:
    raw = w.lower().strip(".-")
    w = _norm(_ALIASES.get(raw, raw))  # синонимы — до замены похожих букв, иначе «vk» станет «vк»
    return w[:5] if re.fullmatch(r"[а-яё]+", w) else w


def _proper_nouns(text: str) -> set[str]:
    """Слова, написанные с заглавной не в начале предложения/строки — имена продуктов и компаний."""
    out = set()
    for m in re.finditer(r"(?<=[a-zа-яё0-9,;:)»\"] )([A-ZА-ЯЁ][a-zа-яё]+)", text):
        out.add(m.group(1).lower())
    return out


def _named_terms(item: str, proper: set[str]) -> list[str]:
    terms = []
    for w in _WORD.findall(item):
        if (re.search(r"[A-Za-z]", w) or re.fullmatch(r"[А-ЯЁ0-9]{2,}", w) or w.lower() in proper) and len(w) >= 2:
            terms.append(w)
    return terms


def _supported(term: str, source: str) -> bool:
    if _stem(term) in source:
        return True
    # составные «Яндекс.Карты», «Node.js», «1С-Бухгалтерия»: каждая часть по корню (4 буквы — «Карты»/«Картах»)
    parts = [p for p in re.split(r"[.\-:]", term) if len(p) >= 2]
    return len(parts) > 1 and all(_norm(p)[:4] in source for p in parts)


# общие слова, которые сами по себе ничего не утверждают
_STOP = {"работа", "работы", "опыт", "опыта", "знание", "знания", "умение", "навык", "навыки", "владение",
         "уверенный", "уверенное", "базовые", "основы", "ведение", "через", "также", "своих"}


def _unsupported(item: str, source: str, proper: set[str]) -> bool:
    if any(not _supported(t, source) for t in _named_terms(item, proper)):
        return True
    words = [w for w in _WORD.findall(item) if len(w) >= 4 and w.lower() not in _STOP and not w.isdigit()]
    if not words:
        return False
    found = sum(_supported(w, source) for w in words)
    return found * 2 < len(words)


def strip_unsupported_skills(md: str, resume_text: str, vacancy_text: str) -> tuple[str, list[str]]:
    source = " ".join(_stem(w) for w in _WORD.findall(resume_text)) + " " + _norm(resume_text)
    proper = _proper_nouns(vacancy_text) - _proper_nouns(resume_text)
    removed: list[str] = []

    def clean_items(body: str) -> str:
        lines = body.split("\n")  # split, а не splitlines: сохраняем перевод строки в конце
        result = []
        for line in lines:
            bullet = re.match(r"^\s*[-*•]\s+(.*)$", line)
            if bullet:  # список пунктами
                if _unsupported(bullet.group(1), source, proper):
                    removed.append(bullet.group(1).strip())
                    continue
                result.append(line)
            elif "," in line:  # список через запятую
                keep = []
                for item in line.split(","):
                    bad = _unsupported(item, source, proper)
                    (removed.append(item.strip()) if bad else keep.append(item.strip()))
                result.append(", ".join(k for k in keep if k))
            else:
                result.append(line)
        return "\n".join(result)

    out, pos = [], 0
    for m in _SECTION.finditer(md):
        start = m.end()
        nxt = _NEXT_HEADING.search(md, start + 1)
        end = nxt.start() if nxt else len(md)
        out.append(md[pos:start])
        out.append(clean_items(md[start:end]))
        pos = end
    out.append(md[pos:])
    return "".join(out), removed


_COVERAGE = re.compile(r"^(#{1,3}\s*Покрытие требований:\s*)\d+\s*%", re.M)


def fix_coverage(md: str) -> str:
    """Процент покрытия считаем сами по таблице диагноза: модели ошибаются в арифметике.

    Считаем по всем требованиям таблицы: пометку «(обяз.)» модели ставят непоследовательно
    (бывает, только у пробелов — тогда выходило 0%). ✅ = 1, ⚠️ = 0.5, ❌ = 0.
    """
    must = [ln for ln in md.splitlines() if ln.strip().startswith("|") and re.search("[✅⚠❌]", ln)]
    if not must or not _COVERAGE.search(md):
        return md
    score = sum(1.0 if "✅" in ln else 0.5 if "⚠" in ln else 0.0 for ln in must)
    pct = round(100 * score / len(must))
    return _COVERAGE.sub(lambda m: f"{m.group(1)}{pct}%", md, count=1)


def fix_contacts(md: str, resume_text: str) -> str:
    """Строка контактов под ФИО: модель иногда искажает слова («Saint Pyotrsburg» вместо «Saint Petersburg»).

    Слово, которого нет в исходнике, но которое очень похоже на исходное, возвращаем к исходному написанию.
    Трогаем только строку контактов — там должно быть ровно то, что написал кандидат.
    """
    lines = md.split("\n")
    name_idx = next((i for i, ln in enumerate(lines) if ln.startswith("# ")), None)
    if name_idx is None:
        return md
    idx = next((i for i in range(name_idx + 1, min(name_idx + 4, len(lines))) if lines[i].strip()), None)
    if idx is None or lines[idx].startswith(("#", "**")):
        return md
    source_words = set(re.findall(r"[A-Za-zА-Яа-яЁё]{4,}", resume_text))
    lower = {w.lower() for w in source_words}

    def repl(m: re.Match) -> str:
        w = m.group(0)
        if w.lower() in lower:
            return w
        best = max(source_words, key=lambda s: SequenceMatcher(None, w.lower(), s.lower()).ratio(), default=None)
        if best and SequenceMatcher(None, w.lower(), best.lower()).ratio() >= 0.75:
            return best
        return w

    lines[idx] = re.sub(r"[A-Za-zА-Яа-яЁё]{4,}", repl, lines[idx])
    # куски контактов, которых нет в исходнике (модель подставляет город из вакансии), — убираем.
    # Резюме не на русском пропускаем: там город честно переводится («Saint Petersburg» → «Санкт-Петербург»).
    letters = re.findall(r"[A-Za-zА-Яа-яЁё]", resume_text)
    if letters and sum(c.isascii() for c in letters) / len(letters) <= 0.5:
        src = _norm(resume_text)
        parts = [p.strip() for p in re.split(r"\s*[·|•]\s*", lines[idx])]
        keep = [p for p in parts if p and (
            not re.search(r"[A-Za-zА-Яа-яЁё]{3,}", p)  # телефон
            or any(_norm(w) in src for w in re.findall(r"[A-Za-zА-Яа-яЁё0-9@._+-]{3,}", p)))]
        lines[idx] = " · ".join(keep)
        if not keep:
            del lines[idx]
    return "\n".join(lines)


_SERVICE_NOTE = re.compile(r"\s*[-*]?\s*(Не добавлено|По вашему пожеланию)\s*:", re.I)


def strip_service_notes(text: str) -> str:
    """Служебные пометки модели («Не добавлено: …») не должны попасть в письмо работодателю."""
    return "\n".join(ln for ln in text.splitlines() if not _SERVICE_NOTE.match(ln)).strip()


# общие слова из графы «чем подтверждается» — сами по себе ничего не доказывают
_EVIDENCE_STOP = {"опыт", "резюм", "указа", "упоми", "подтв", "канди", "работ", "навык", "знани", "имеет",
                  "также", "налич", "умени", "облас", "сфере", "требо"}
UNVERIFIED_NOTE = ("⚠️ Часть подтверждений не нашлась в вашем резюме — эти пункты отмечены как пробелы. "
                   "Если такой опыт есть, ответьте на уточняющие вопросы ниже.")


def verify_diagnosis(md: str, resume_text: str) -> str:
    """✅/⚠️ без опоры на резюме → ❌. Модель любит засчитывать «желание развиваться» как опыт.

    Опора есть, если хотя бы одно значимое слово из графы «чем подтверждается» встречается в резюме
    (включая ответы на уточняющие вопросы). Затем пересчитываем процент покрытия.
    """
    letters = re.findall(r"[A-Za-zА-Яа-яЁё]", resume_text)
    if letters and sum(c.isascii() for c in letters) / len(letters) > 0.5:
        return fix_coverage(md)  # резюме не на русском: подтверждения в диагнозе — перевод, слова не совпадут
    source = {_stem(w) for w in _WORD.findall(resume_text) if len(w) >= 4}
    source_all = " ".join(_stem(w) for w in _WORD.findall(resume_text))
    changed = False
    out = []
    for line in md.splitlines():
        if line.strip().startswith("|") and re.search("[✅⚠]", line):
            cells = line.strip().strip("|").split("|")
            status_i = next(i for i, c in enumerate(cells) if re.search("[✅⚠❌]", c))
            evidence = cells[status_i - 1] if status_i >= 1 else ""
            words = [w for w in _WORD.findall(evidence) if len(w) >= 4 and _stem(w)[:5] not in _EVIDENCE_STOP]
            # названия продуктов/технологий из самого требования, которые есть в резюме, — тоже опора
            named = [t for t in _named_terms(cells[0], set()) if _supported(t, source_all)]
            if words and not named and not any(_stem(w) in source for w in words):
                cells[status_i - 1] = " нет в резюме "
                cells[status_i] = re.sub("✅|⚠️|⚠", "❌", cells[status_i])
                line = "| " + " | ".join(c.strip() for c in cells) + " |"
                changed = True
        out.append(line)
    if changed:  # заметка сразу под таблицей
        last = max(i for i, ln in enumerate(out) if ln.strip().startswith("|"))
        out[last + 1:last + 1] = ["", UNVERIFIED_NOTE]
    md = "\n".join(out)
    return fix_coverage(md)


_PLACEHOLDER_WORDS = {"телефон", "тел", "email", "e-mail", "почта", "telegram", "телеграм", "город", "контакты",
                      "фио", "имя", "фамилия"}
_EMPTY_NOTE = re.compile(r"(?i)раздел\w*\b.*\bнет\b|отсутству|не указан|нет (информации|сведений|данных)")
_KEEP_SECTIONS = re.compile(r"(?i)теги|что изменено")


def clean_resume_output(md: str) -> str:
    """Убираем следы шаблона: заглушки контактов, «<…>», разделы с пояснением «раздела нет, так как…»."""
    lines = []
    for line in md.split("\n"):
        line = re.sub(r"\s*(?:[·|,]\s*)?<[^<>\n]{1,40}>", "", line)  # «<телефон>» и т.п.
        words = [w.lower() for w in re.findall(r"[A-Za-zА-Яа-яЁё-]+", line)]
        if words and all(w in _PLACEHOLDER_WORDS for w in words) and not line.startswith("#"):
            continue  # строка из одних заглушек: «Телефон · Email · Telegram · Город»
        lines.append(line)

    out, i = [], 0
    while i < len(lines):
        if lines[i].startswith("## ") and not _KEEP_SECTIONS.search(lines[i]):
            j = i + 1
            while j < len(lines) and not re.match(r"#{1,2}\s", lines[j]):
                j += 1
            body = [ln for ln in lines[i + 1:j] if ln.strip()]
            if body and all(_EMPTY_NOTE.search(ln) for ln in body):
                i = j  # раздел-пустышка — целиком
                continue
        out.append(lines[i])
        i += 1
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"


_KNOWLEDGE_CLAIM = re.compile(r"(?i)\b(знаком[а-я]*|понимаю принцип[а-я]*|имею (общее )?представлени[а-я]*|"
                              r"разбираюсь|в курсе|знаю основы|знаю принцип[а-я]*)\b")


def clean_interview(md: str) -> str:
    """В ответах о пробелах модель любит «я знаком с концепцией X» — это заявление о знаниях, которых нет
    в резюме, и его легко проверят на собеседовании. Такие предложения выбрасываем, «готов изучить» оставляем."""
    out, in_gaps = [], False
    for line in md.split("\n"):
        if line.startswith("## "):
            in_gaps = "пробел" in line.lower()
        elif in_gaps and _KNOWLEDGE_CLAIM.search(line):
            parts = re.split(r"(?<=[.!?])\s+", line)
            kept = [p for p in parts if not _KNOWLEDGE_CLAIM.search(p)]
            # «Но я знаком…» выпало — следующее «Тем не менее/Однако» без опоры тоже звучит странно, но смысл верный
            line = " ".join(kept)
        out.append(line)
    return "\n".join(out)
