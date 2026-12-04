"""Прогон пайплайна на настоящей LLM по тестовым парам evals/cases.json.

Запуск (из backend/):
    set -a; source ../.env; set +a; LLM_PROVIDER=gigachat .venv/bin/python -m scripts.llm_check [case_id ...]

Пишет результаты в evals/out/<время>/ и проверяет грубые нарушения:
- в резюме не должно быть навыков-пробелов (must_not_claim) как имеющихся;
- факты из исходника (must_keep) должны сохраниться;
- сопроводительное — 120–200 слов.
Это быстрый фильтр, не замена ручной проверке и скиллу resume-eval.
"""

import asyncio
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from app.config import get_settings
from app.services import guard, vacancy
from app.services.llm import get_llm
from app.services.tailoring import generate_tailored, system_prompt, user_prompt

ROOT = Path(__file__).resolve().parent.parent / "evals"


def resume_body(text: str) -> str:
    """Само резюме + теги, без раздела «Что изменено» (там пробелы упоминать можно)."""
    return re.split(r"\n#+\s*Что изменено", text, maxsplit=1)[0]


def check(case: dict, resume: str, cover: str) -> list[str]:
    problems = []
    # заголовки не проверяем: «Теги … на hh.ru» — это не утверждение кандидата
    body = "\n".join(ln for ln in resume_body(resume).splitlines() if not ln.startswith("#")).lower()
    src = case["resume"].lower()
    years = re.compile(r"\b(?:19|20)\d{2}\b")
    for year in sorted(set(years.findall(resume_body(resume))) - set(years.findall(src))):
        problems.append(f"год {year}, которого нет в исходнике")
    if re.search(r"по настоящее|по н\.в\.|present", body) and not re.search(r"по настоящее|н\.в\.|present|сейчас", src):
        problems.append("«по настоящее время», хотя в исходнике есть дата окончания")
    for term in case["must_not_claim"]:
        if term.lower() in body:
            problems.append(f"резюме упоминает пробел «{term}» — проверить, не приписан ли")
    flat = re.sub(r"(?<=\d)[\s\u00a0](?=\d)", "", resume.lower())  # «2 100» и «2100» — одно число
    for fact in case["must_keep"]:
        if re.sub(r"(?<=\d)\s(?=\d)", "", fact.lower()) not in flat:
            problems.append(f"потерян факт «{fact}»")
    for phrase in case.get("never", []):  # известные выдумки — запрещены и в резюме, и в письме
        for name, text in (("резюме", resume), ("письмо", cover)):
            if phrase.lower() in text.lower():
                problems.append(f"{name}: выдумка «{phrase}»")
    words = len(re.findall(r"\w+", cover))
    if not 100 <= words <= 230:
        problems.append(f"письмо {words} слов (нужно 120–200)")
    return problems


async def run_case(case: dict, out: Path) -> dict:
    llm = get_llm()
    t0 = time.monotonic()
    vac, extract = await vacancy.from_text(case["vacancy_page"])
    up = user_prompt(case["resume"], vac.text)
    diag, (res, cov, removed) = await asyncio.gather(
        llm.complete(system_prompt("diagnosis"), up),
        generate_tailored(case["resume"], vac.text),
    )
    secs = time.monotonic() - t0
    diag = type(diag)(guard.fix_coverage(diag.text), diag.tokens_in, diag.tokens_out)
    for name, text in (("vacancy", vac.text), ("diagnosis", diag.text), ("resume", res.text), ("cover", cov.text)):
        (out / f"{case['id']}-{name}.md").write_text(text, "utf-8")
    calls = [r for r in (extract, diag, res, cov) if r]
    return {
        "id": case["id"],
        "title": vac.title,
        "employer": vac.employer,
        "noise_left": [w for w in ("cookie", "Похожие вакансии", "Войти", "Пожаловаться") if w in vac.text],
        "guard_removed": removed,
        "problems": check(case, res.text, cov.text),
        "tokens": sum(r.tokens_in + r.tokens_out for r in calls),
        "cost_rub": round(sum(r.cost_rub for r in calls), 2),
        "seconds": round(secs, 1),
    }


async def main() -> None:
    s = get_settings()
    if s.llm_provider != "gigachat" or not s.gigachat_credentials:
        sys.exit("Нужны LLM_PROVIDER=gigachat и GIGACHAT_CREDENTIALS")
    cases = json.loads((ROOT / "cases.json").read_text("utf-8"))
    if sys.argv[1:]:
        cases = [c for c in cases if c["id"] in sys.argv[1:]]
    out = ROOT / "out" / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    print(f"Модель: {s.gigachat_model}, scope: {s.gigachat_scope}, кейсов: {len(cases)}\n")
    results = []
    for case in cases:
        try:
            r = await run_case(case, out)
        except Exception as e:
            r = {"id": case["id"], "error": f"{type(e).__name__}: {e}"}
        results.append(r)
        print(json.dumps(r, ensure_ascii=False, indent=2))
    (out / "summary.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), "utf-8")
    print(f"\nРезультаты: {out}")


if __name__ == "__main__":
    asyncio.run(main())
