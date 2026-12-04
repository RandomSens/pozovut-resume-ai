import io

import docx

from app.services.export import markdown_to_docx, markdown_to_tg_html, split_resume

RESUME = """# Смирнов Алексей
+7 900 000-00-00 · alexey@example.ru

**Желаемая должность:** Backend-разработчик (Python)

## Опыт работы
### Python-разработчик — ООО «Логистик Софт»
Март 2023 — по настоящее время
- Разработал REST API на **FastAPI** для учёта <остатков> & партий

## Ключевые навыки
Python, FastAPI, PostgreSQL

---
## Теги для блока «Ключевые навыки» на hh.ru
Python, FastAPI

## Что изменено
- Переставлены навыки
"""


def test_split_resume_moves_notes_out():
    resume, notes = split_resume(RESUME)
    assert resume.endswith("Python, FastAPI, PostgreSQL")
    assert "Теги" not in resume and "---" not in resume
    assert notes.startswith("## Теги") and "Что изменено" in notes
    assert split_resume("# Имя\nтекст") == ("# Имя\nтекст", "")


def test_tg_html_has_no_raw_markdown_and_is_escaped():
    out = markdown_to_tg_html(split_resume(RESUME)[0])
    assert "#" not in out and "**" not in out
    assert "<b>Смирнов Алексей</b>" in out and "<b>Желаемая должность:</b>" in out
    assert "• Разработал REST API на <b>FastAPI</b> для учёта &lt;остатков&gt; &amp; партий" in out


def test_tg_html_diagnosis_table():
    md = ("## Покрытие требований: 60%\n\n| Требование | Чем подтверждается | Статус |\n|---|---|---|\n"
          "| Python (обяз.) | 3 года опыта | ✅ |\n| Docker | — | ❌ |\n")
    out = markdown_to_tg_html(md)
    assert "<b>Покрытие требований: 60%</b>" in out
    assert "✅ Python (обяз.) — 3 года опыта" in out and "❌ Docker — —" in out
    assert "Требование" not in out and "|" not in out


def test_docx_is_clean_resume():
    data = markdown_to_docx(split_resume(RESUME)[0])
    d = docx.Document(io.BytesIO(data))
    texts = [p.text for p in d.paragraphs]
    assert texts[0] == "Смирнов Алексей" and d.paragraphs[0].runs[0].bold
    assert "ОПЫТ РАБОТЫ" in texts and "КЛЮЧЕВЫЕ НАВЫКИ" in texts
    assert not any("Теги" in t or "#" in t or "**" in t for t in texts)
    assert all(not p.style.name.startswith("Heading") for p in d.paragraphs)
