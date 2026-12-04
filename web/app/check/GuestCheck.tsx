"use client";

import Link from "next/link";
import { useState } from "react";
import { Markdown } from "@/components/Markdown";
import { api } from "@/lib/api";
import { credits, TARIFFS } from "@/lib/site";

type Result = { kind: "diagnosis" | "check"; title: string | null; employer: string | null; text: string };

export function GuestCheck() {
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [withVacancy, setWithVacancy] = useState(false);
  const [vacancy, setVacancy] = useState("");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Result | null>(null);

  const ready = consent && (file || text.trim().length >= 200) && (!withVacancy || vacancy.trim().length >= 200);

  const submit = async () => {
    setBusy(true);
    setError(null);
    const fd = new FormData();
    fd.append("consent", "true");
    if (file) fd.append("file", file);
    else fd.append("text", text);
    if (withVacancy) fd.append("vacancy", vacancy);
    try {
      setResult(await api<Result>("/guest/check", { method: "POST", body: fd }));
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (result)
    return (
      <div className="container narrow section stack">
        <h1 style={{ margin: 0 }}>
          {result.kind === "diagnosis" ? `Диагноз: ${result.title ?? "вакансия"}` : "Проверка резюме"}
          {result.employer && <span className="muted"> · {result.employer}</span>}
        </h1>
        <div className="card"><Markdown text={result.text} /></div>
        <div className="card notes stack" style={{ gap: 10 }}>
          <h3 style={{ margin: 0 }}>Дальше — резюме под вакансию и сопроводительное</h3>
          <p style={{ margin: 0 }}>
            Войдите через Telegram — дарим {credits(TARIFFS.freeCredits)}: хватит на диагноз и адаптацию. Резюме перепишем
            под требования вакансии только из ваших реальных фактов.
          </p>
          <div className="row">
            <Link href="/app" className="btn">Войти и адаптировать</Link>
            <button className="btn secondary" onClick={() => setResult(null)}>Проверить другое</button>
          </div>
        </div>
      </div>
    );

  return (
    <div className="container narrow section stack">
      <div>
        <h1 style={{ margin: "0 0 8px" }}>Проверить резюме бесплатно</h1>
        <p className="muted" style={{ margin: 0 }}>
          Без регистрации. Скажем честно, что мешает получать приглашения и как это исправить. Добавьте вакансию —
          разберём, почему могут отсеять именно на неё.
        </p>
      </div>

      <div className="card stack">
        <h2 style={{ margin: 0, fontSize: 18 }}>Резюме</h2>
        <div className="row">
          <label className="btn secondary">
            {file ? `Файл: ${file.name}` : "Загрузить PDF / DOCX"}
            <input type="file" accept=".pdf,.docx,.txt" hidden onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </label>
          {file ? (
            <button className="btn link" onClick={() => setFile(null)}>убрать файл</button>
          ) : (
            <span className="muted">или вставьте текст:</span>
          )}
        </div>
        {!file && (
          <textarea value={text} onChange={(e) => setText(e.target.value)} placeholder="Скопируйте сюда текст резюме целиком" />
        )}

        <label className="check">
          <input type="checkbox" checked={withVacancy} onChange={(e) => setWithVacancy(e.target.checked)} />
          <span>Проверить под конкретную вакансию</span>
        </label>
        {withVacancy && (
          <textarea
            value={vacancy}
            onChange={(e) => setVacancy(e.target.value)}
            placeholder="Откройте вакансию, выделите всю страницу (Ctrl+A), скопируйте и вставьте сюда"
          />
        )}

        <label className="check">
          <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
          <span style={{ fontSize: 14 }}>
            Согласен(на) на обработку персональных данных по <Link href="/privacy" target="_blank">Политике</Link>.
            Без входа мы не сохраняем ни резюме, ни результат.
          </span>
        </label>
        {error && <div className="error">{error}</div>}
        <div className="row">
          <button className="btn" onClick={submit} disabled={!ready || busy}>
            {busy ? <><span className="spinner" /> Проверяю… до минуты</> : withVacancy ? "Получить диагноз" : "Проверить резюме"}
          </button>
          <span className="muted" style={{ fontSize: 13 }}>2 проверки в сутки без входа</span>
        </div>
      </div>
    </div>
  );
}
