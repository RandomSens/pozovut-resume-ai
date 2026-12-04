"""Лента вакансий из открытого API «Работы России» (opendata.trudvsem.ru) с оценкой совпадения.

Источник легальный и бесплатный: открытые данные государственного портала, без ключа. hh.ru не
используем — API для соискателей закрыт, а сбор с сайта нарушает их правила.

Процент совпадения считается без LLM — по ключевым словам (быстро и бесплатно). Это ориентир, а не
диагноз: точный разбор — платный диагноз по вакансии в один клик.
"""

import re
import time
from dataclasses import dataclass, field

import httpx

from app.config import get_settings
from app.logging import log
from app.services.errors import ExternalServiceError, NotFound
from app.services.guard import _named_terms, _norm, _stem
from app.services.hh import Vacancy, strip_html

API = "https://opendata.trudvsem.ru/api/v1"
PAGE_SIZE = 100
CACHE_TTL_S = 30 * 60

# крупные регионы; коды — 13 цифр КЛАДР, как в API
REGIONS: dict[str, str] = {
    "Москва": "7700000000000",
    "Санкт-Петербург": "7800000000000",
    "Московская область": "5000000000000",
    "Ленинградская область": "4700000000000",
    "Новосибирская область": "5400000000000",
    "Свердловская область": "6600000000000",
    "Республика Татарстан": "1600000000000",
    "Нижегородская область": "5200000000000",
    "Краснодарский край": "2300000000000",
    "Самарская область": "6300000000000",
    "Ростовская область": "6100000000000",
    "Республика Башкортостан": "0200000000000",
    "Челябинская область": "7400000000000",
    "Пермский край": "5900000000000",
    "Воронежская область": "3600000000000",
    "Красноярский край": "2400000000000",
}

# слова из объявлений, которые есть почти везде и ничего не говорят о совпадении
_STOP = {"опыт", "работы", "работа", "знани", "умени", "налич", "требо", "обяза", "высше", "средн", "образо",
         "профе", "ответ", "комму", "внима", "испол", "добро", "желан", "навык", "работ", "дисци", "обуча",
         "услов", "компа", "сотру", "колле", "задач", "спосо", "умеет", "владе", "специ", "уровн", "основ",
         "техни", "прави", "докум", "срок", "резюм", "ваканс", "клиен", "необх", "отлич", "хорош", "успеш",
         "junior", "middle", "middle+", "senior", "lead", "team"}
MIN_TERMS = 3  # меньше значимых требований — процент не показываем: он был бы случайным


@dataclass
class FeedItem:
    id: str
    company_code: str
    title: str
    company: str | None
    region: str | None
    salary_min: int | None
    salary_max: int | None
    schedule: str | None
    experience_years: int | None
    education: str | None
    requirements: str
    duty: str
    benefit: str | None
    url: str | None
    created: str | None
    skills: list[str] = field(default_factory=list)

    @property
    def remote(self) -> bool:
        return bool(re.search(r"(?i)удал[её]нн|дистанц", " ".join(filter(None, [self.schedule, self.duty]))))

    def text(self) -> str:
        """Текст вакансии для диагноза — уже чистый, очистка через LLM не нужна."""
        parts = [f"Должность: {self.title}"]
        if self.company:
            parts.append(f"Компания: {self.company}")
        if self.region:
            parts.append(f"Регион: {self.region}")
        if self.salary_min or self.salary_max:
            parts.append(f"Зарплата: {_salary(self.salary_min, self.salary_max)}")
        if self.schedule:
            parts.append(f"График: {self.schedule}")
        if self.experience_years is not None:
            parts.append(f"Требуемый опыт: от {self.experience_years} лет" if self.experience_years else
                         "Требуемый опыт: без опыта")
        if self.education:
            parts.append(f"Образование: {self.education}")
        if self.skills:
            parts.append("Ключевые навыки: " + ", ".join(self.skills))
        if self.requirements:
            parts.append("\nТребования:\n" + self.requirements)
        if self.duty:
            parts.append("\nОбязанности:\n" + self.duty)
        if self.benefit:
            parts.append("\nУсловия:\n" + self.benefit)
        return "\n".join(parts)

    def to_vacancy(self) -> Vacancy:
        return Vacancy(title=self.title, text=self.text()[:20000], employer=self.company,
                       raw={"source": "trudvsem", "id": self.id, "company_code": self.company_code, "url": self.url})


def _salary(lo: int | None, hi: int | None) -> str:
    if lo and hi and hi != lo:
        return f"{lo:,} – {hi:,} ₽".replace(",", " ")
    if lo:
        return f"от {lo:,} ₽".replace(",", " ")
    return f"до {hi:,} ₽".replace(",", " ") if hi else ""


def _int(v) -> int | None:
    try:
        return int(float(v)) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def parse(v: dict) -> FeedItem:
    """Без контактного лица и телефонов работодателя — это персональные данные, нам они не нужны."""
    req = v.get("requirement") or {}
    return FeedItem(
        id=str(v.get("id", "")),
        company_code=str((v.get("company") or {}).get("companycode", "")),
        title=(v.get("job-name") or "Вакансия").strip()[:300],
        company=((v.get("company") or {}).get("name") or "").strip() or None,
        region=((v.get("region") or {}).get("name") or "").strip() or None,
        salary_min=_int(v.get("salary_min")) or None,
        salary_max=_int(v.get("salary_max")) or None,
        schedule=(v.get("schedule") or "").strip() or None,
        experience_years=_int(req.get("experience")),
        education=(req.get("education") or "").strip() or None,
        requirements=strip_html(v.get("requirements") or ""),
        duty=strip_html(v.get("duty") or ""),
        benefit=strip_html(v.get("benefit") or "") or None,
        url=v.get("vac_url"),
        created=v.get("creation-date"),
        skills=[str(s) for s in (v.get("skills") or []) if s][:20],
    )


# ---------- загрузка с кэшем ----------

_cache: dict[str, tuple[float, object]] = {}
_items: dict[str, tuple[float, FeedItem]] = {}  # по id — для диагноза из ленты без повторного запроса


def _cached(key: str):
    hit = _cache.get(key)
    return hit[1] if hit and time.monotonic() - hit[0] < CACHE_TTL_S else None


async def _get(path: str, params: dict) -> dict:
    headers = {"User-Agent": get_settings().hh_user_agent}
    try:
        async with httpx.AsyncClient(base_url=API, timeout=20, headers=headers) as client:
            r = await client.get(path, params=params)
    except httpx.HTTPError as e:
        log.warning("trudvsem_network", error=type(e).__name__)
        raise ExternalServiceError("База вакансий сейчас не отвечает. Попробуйте через минуту.") from e
    if r.status_code != 200:
        log.warning("trudvsem_status", status=r.status_code)
        raise ExternalServiceError("База вакансий сейчас не отвечает. Попробуйте через минуту.")
    return r.json()


async def search(query: str, region: str | None = None, page: int = 0) -> tuple[list[FeedItem], int]:
    query = query.strip()[:100]
    path = f"/vacancies/region/{region}" if region else "/vacancies"
    key = f"{path}|{query.lower()}|{page}"
    if (hit := _cached(key)) is not None:
        return hit
    data = await _get(path, {"text": query, "limit": PAGE_SIZE, "offset": page})
    raw = ((data.get("results") or {}).get("vacancies")) or []
    items = [parse(x["vacancy"]) for x in raw if x.get("vacancy")]
    now = time.monotonic()
    for it in items:
        _items[it.id] = (now, it)
    total = int((data.get("meta") or {}).get("total") or 0)
    _cache[key] = (now, (items, total))
    return items, total


async def get_item(company_code: str, vacancy_id: str) -> FeedItem:
    if (hit := _items.get(vacancy_id)) and time.monotonic() - hit[0] < CACHE_TTL_S:
        return hit[1]
    if not re.fullmatch(r"\d{5,15}", company_code) or not re.fullmatch(r"[0-9a-f-]{36}", vacancy_id):
        raise NotFound("Вакансия не найдена.")
    data = await _get(f"/vacancies/vacancy/{company_code}/{vacancy_id}", {})
    raw = ((data.get("results") or {}).get("vacancies")) or []
    if not raw:
        raise NotFound("Вакансия не найдена — возможно, её уже закрыли.")
    item = parse(raw[0]["vacancy"])
    _items[item.id] = (time.monotonic(), item)
    return item


# ---------- совпадение с резюме ----------

_WORDS = re.compile(r"[A-Za-zА-Яа-яЁё0-9][A-Za-zА-Яа-яЁё0-9+#.\-]*")


def _terms(text: str, weight: float) -> dict[str, float]:
    """Значимые термины: названия (латиница, аббревиатуры) весят вдвое больше обычных слов."""
    out: dict[str, float] = {}
    named = {_stem(t) for t in _named_terms(text, set())}
    for w in _WORDS.findall(text):
        st = _stem(w)
        if len(w) < 4 and st not in named:
            continue
        if st[:5] in _STOP or w.isdigit():
            continue
        out[st] = max(out.get(st, 0), weight * (2 if st in named else 1))
    return out


def match(item: FeedItem, resume_text: str) -> dict:
    vac = _terms(item.requirements + " " + " ".join(item.skills), 1.0)
    for st, wt in _terms(item.title, 1.5).items():  # слова из названия должности — важнее
        vac[st] = max(vac.get(st, 0), wt)
    src = " ".join(_stem(w) for w in _WORDS.findall(resume_text)) + " " + _norm(resume_text)
    if len(vac) < MIN_TERMS:
        return {"score": None, "matched": [], "missing": []}
    hit = {t: w for t, w in vac.items() if t in src}
    score = round(100 * sum(hit.values()) / sum(vac.values()))
    # показываем человеку названия, а не корни
    names = {_stem(t): t.rstrip(".,;:-") for t in _named_terms(
        item.requirements + " " + item.title + " " + " ".join(item.skills), set()) if _stem(t) in vac}
    matched = [names[t] for t in hit if t in names][:6]
    missing = [names[t] for t in vac if t not in hit and t in names][:6]
    return {"score": max(0, min(100, score)), "matched": matched, "missing": missing}


def guess_query(resume_text: str) -> str | None:
    """Должность для поиска: «Желаемая должность: …» или короткая строка-заголовок в начале резюме."""
    # «Желаемая должность: X» и «**Желаемая должность:** X» (так пишет наш генератор резюме)
    if m := re.search(r"(?im)^\s*(?:\*\*)?желаемая должность\s*(?:\*\*)?\s*[:—-]\s*(?:\*\*)?\s*(.+)$", resume_text):
        return m.group(1).strip(" *")[:60]
    lines = [ln.strip(" #*") for ln in resume_text.splitlines() if ln.strip()]
    # резюме бывает одной строкой: «Иван Петров. Python-разработчик. ООО …» — смотрим и предложения
    parts = lines[1:5] if len(lines) > 1 else [p.strip() for p in re.split(r"[.;]\s+", resume_text[:300])][1:5]
    for part in parts:
        if 3 <= len(part) <= 50 and not re.search(r"[@\d|·:«»]", part) and len(part.split()) <= 5:
            return part
    return None


def item_out(item: FeedItem, m: dict) -> dict:
    return {
        "id": item.id, "company_code": item.company_code, "title": item.title, "company": item.company,
        "region": item.region, "salary": _salary(item.salary_min, item.salary_max) or None,
        "schedule": item.schedule, "remote": item.remote, "experience_years": item.experience_years,
        "url": item.url, "created": item.created,
        "snippet": (item.requirements or item.duty)[:280],
        "match": m["score"], "matched": m["matched"], "missing": m["missing"],
    }


def broader_query(query: str) -> str | None:
    """Поиск API ищет все слова сразу («Python-разработчик» — 28, «python» — 398). Главное слово:
    название технологии, если есть, иначе первое слово."""
    words = [w for w in re.split(r"[\s\-/,()]+", query) if len(w) >= 2]
    if len(words) < 2:
        return None
    named = [w for w in words if re.search(r"[A-Za-z]", w) or re.fullmatch(r"[А-ЯЁ0-9]{2,}", w)]
    return (named or words)[0]


async def feed(resume_text: str, query: str, region: str | None = None, remote: bool = False,
               page: int = 0) -> dict:
    items, total = await search(query, region, page)
    if page == 0 and total < 50 and (broad := broader_query(query)):
        more, more_total = await search(broad, region, 0)
        seen = {it.id for it in items}
        items += [it for it in more if it.id not in seen]
        total = max(total, more_total)
    if remote:
        items = [it for it in items if it.remote]
    scored = [(match(it, resume_text), it) for it in items]
    scored.sort(key=lambda p: (p[0]["score"] or 0), reverse=True)
    return {"query": query, "total": total, "page": page, "has_more": (page + 1) * PAGE_SIZE < total,
            "items": [item_out(it, m) for m, it in scored]}
