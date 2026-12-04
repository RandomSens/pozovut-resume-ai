// Те же правила, что в backend/app/services/export.py: заметки (теги, «Что изменено») — отдельно от резюме.
const NOTES = /^(?:-{3,}\s*\n+)?#{1,3}\s*(Теги|Что изменено)/im;

export function splitResume(md: string): [string, string] {
  const m = NOTES.exec(md);
  if (!m) return [md.trim(), ""];
  const resume = md.slice(0, m.index).trimEnd().replace(/\n-{3,}\s*$/, "").trimEnd();
  return [resume, md.slice(m.index).replace(/^[-\s]+/, "").trim()];
}

/** Markdown → обычный текст для вставки в hh.ru, почту, мессенджер. */
export function mdToPlain(md: string): string {
  return md
    .split("\n")
    .filter((l) => !/^\s*-{3,}\s*$/.test(l))
    .map((l) => l.replace(/^#{1,6}\s+/, "").replace(/^\s*[-*]\s+/, "• ").replace(/\*\*(.+?)\*\*/g, "$1"))
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}
