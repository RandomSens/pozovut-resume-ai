"""Оформление Markdown-вывода LLM: резюме отдельно от заметок, DOCX и HTML для Telegram."""

import html
import io
import re

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

_BOLD = re.compile(r"\*\*(.+?)\*\*")
# служебные разделы после резюме: в документ и в «чистое» резюме они не попадают
_NOTES = re.compile(r"^(?:-{3,}\s*\n+)?#{1,3}\s*(Теги|Что изменено)", re.M | re.I)


def split_resume(md: str) -> tuple[str, str]:
    """(резюме, заметки): заметки — теги для hh.ru и «Что изменено»."""
    m = _NOTES.search(md)
    if not m:
        return md.strip(), ""
    resume = re.sub(r"\n-{3,}\s*$", "", md[: m.start()].rstrip()).rstrip()
    return resume, md[m.start():].lstrip("-\n ").strip()


# ---------- DOCX ----------

FONT = "Arial"
GREY = RGBColor(0x55, 0x55, 0x55)


def _runs(paragraph, text: str, size: float | None = None, color: RGBColor | None = None) -> None:
    pos = 0
    parts = []
    for m in _BOLD.finditer(text):
        parts += [(text[pos:m.start()], False), (m.group(1), True)]
        pos = m.end()
    parts.append((text[pos:], False))
    for chunk, bold in parts:
        if not chunk:
            continue
        run = paragraph.add_run(chunk)
        run.bold = bold or None
        if size:
            run.font.size = Pt(size)
        if color is not None:
            run.font.color.rgb = color


def _bottom_border(paragraph) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for k, v in (("w:val", "single"), ("w:sz", "6"), ("w:space", "1"), ("w:color", "999999")):
        bottom.set(qn(k), v)
    borders.append(bottom)
    p_pr.append(borders)


def _spacing(paragraph, before: float = 0, after: float = 2) -> None:
    fmt = paragraph.paragraph_format
    fmt.space_before, fmt.space_after = Pt(before), Pt(after)


def markdown_to_docx(md: str) -> bytes:
    """Строгое резюме: Arial 10.5, чёрный текст, разделы с линией, поля 2 см, без «синих» стилей Word."""
    d = docx.Document()
    for section in d.sections:
        section.top_margin = section.bottom_margin = Cm(1.8)
        section.left_margin = section.right_margin = Cm(2)
    normal = d.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)  # иначе кириллица может уйти в другой шрифт
    normal.paragraph_format.space_after = Pt(2)

    seen_name = False
    for line in md.splitlines():
        s = line.rstrip()
        if not s.strip() or re.fullmatch(r"-{3,}", s.strip()):
            continue
        if m := re.match(r"^#\s+(.*)", s):  # ФИО
            p = d.add_paragraph()
            _runs(p, f"**{m.group(1).strip()}**", size=18)
            _spacing(p, 0, 2)
            seen_name = True
        elif m := re.match(r"^##\s+(.*)", s):  # раздел
            p = d.add_paragraph()
            _runs(p, f"**{m.group(1).strip().upper()}**", size=11)
            _spacing(p, 12, 4)
            _bottom_border(p)
        elif m := re.match(r"^###\s+(.*)", s):  # место работы / учёбы
            p = d.add_paragraph()
            _runs(p, f"**{m.group(1).strip()}**", size=11)
            _spacing(p, 6, 0)
        elif m := re.match(r"^\s*[-*•]\s+(.*)", s):
            p = d.add_paragraph(style="List Bullet")
            _runs(p, m.group(1))
            _spacing(p, 0, 1)
        elif s.startswith("|"):
            if re.match(r"^\|[\s\-:|]+\|$", s):
                continue
            _runs(d.add_paragraph(), " — ".join(c.strip() for c in s.strip("|").split("|")))
        else:
            p = d.add_paragraph()
            # строка контактов сразу под ФИО и периоды работы — серым, мельче
            is_meta = (seen_name and len(d.paragraphs) == 2) or re.match(r"^[А-ЯЁа-яё]+\s+\d{4}|^\d{4}", s)
            _runs(p, s, size=9.5 if is_meta else None, color=GREY if is_meta else None)
            if s.startswith("**Желаемая"):
                _spacing(p, 6, 2)
    for p in d.paragraphs:
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


# ---------- Telegram ----------

def _inline(text: str) -> str:
    text = html.escape(text, quote=False)
    return _BOLD.sub(r"<b>\1</b>", text)


def _table_row(s: str) -> str | None:
    if re.match(r"^\|[\s\-:|]+\|$", s):
        return None
    cells = [c.strip() for c in s.strip().strip("|").split("|")]
    status = next((c for c in cells if re.search("[✅⚠❌]", c)), None)
    if status:  # строка диагноза: «✅ Требование — чем подтверждается»
        rest = [c for c in cells if c is not status and c]
        return f"{_inline(status)} {_inline(rest[0]) if rest else ''}" + (
            f" — {_inline(rest[1])}" if len(rest) > 1 else "")
    if cells and re.fullmatch(r"(?i)требование|статус|чем подтверждается.*", cells[0]):
        return None  # шапка таблицы
    return " — ".join(_inline(c) for c in cells if c)


def markdown_to_tg_html(md: str) -> str:
    """Markdown → HTML для parse_mode=HTML. Каждая строка закрывает свои теги — сообщения можно резать по строкам."""
    out: list[str] = []
    for line in md.splitlines():
        s = line.rstrip()
        if re.fullmatch(r"\s*-{3,}\s*", s):
            continue
        if m := re.match(r"^#{1,2}\s+(.*)", s):
            if out and out[-1] != "":
                out.append("")
            out.append(f"<b>{_inline(m.group(1).strip().replace('**', ''))}</b>")
        elif m := re.match(r"^#{3,}\s+(.*)", s):
            out.append(f"<b>{_inline(m.group(1).strip().replace('**', ''))}</b>")
        elif m := re.match(r"^\s*[-*•]\s+(.*)", s):
            out.append(f"• {_inline(m.group(1))}")
        elif m := re.match(r"^\s*(\d+)[.)]\s+(.*)", s):
            out.append(f"{m.group(1)}. {_inline(m.group(2))}")
        elif s.lstrip().startswith("|"):
            row = _table_row(s)
            if row:
                out.append(row)
        else:
            out.append(_inline(s))
    text = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", text).strip()
