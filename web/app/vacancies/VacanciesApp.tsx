"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Paywall } from "@/components/Paywall";
import { TelegramLogin } from "@/components/TelegramLogin";
import { api, ApiError, type Me } from "@/lib/api";
import { credits } from "@/lib/site";

type Item = {
  id: string;
  company_code: string;
  title: string;
  company: string | null;
  region: string | null;
  salary: string | null;
  schedule: string | null;
  remote: boolean;
  experience_years: number | null;
  url: string | null;
  created: string | null;
  snippet: string;
  match: number | null;
  matched: string[];
  missing: string[];
};
type Feed = {
  query: string;
  default_query: string | null;
  total: number;
  page: number;
  has_more: boolean;
  items: Item[];
  regions: string[];
};

export function VacanciesApp() {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [state, setState] = useState<"loading" | "anon" | "ready">("loading");
  const [q, setQ] = useState("");
  const [region, setRegion] = useState("");
  const [remote, setRemote] = useState(false);
  const [data, setData] = useState<Feed | null>(null);
  const [busy, setBusy] = useState(false);
  const [diag, setDiag] = useState<string | null>(null);
  const [paywall, setPaywall] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const search = useCallback(async (query: string, reg: string, rem: boolean, page = 0) => {
    setBusy(true);
    setError(null);
    try {
      const p = new URLSearchParams({ q: query, region: reg, remote: String(rem), page: String(page) });
      const r = await api<Feed>(`/feed?${p}`);
      setData((prev) => {
        if (page === 0 || !prev) return r;
        const seen = new Set(prev.items.map((x) => x.id)); // расширенный поиск на 1-й странице мог дать те же вакансии
        return { ...r, items: [...prev.items, ...r.items.filter((x) => !seen.has(x.id))] };
      });
      if (!query && r.query) setQ(r.query);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    api<Me>("/me")
      .then((m) => {
        setMe(m);
        setState("ready");
        if (m.consent && m.has_resume) search("", "", false);
      })
      .catch((e) => (e instanceof ApiError && e.status === 401 ? setState("anon") : setError((e as Error).message)));
  }, [search]);

  const diagnose = async (it: Item) => {
    setDiag(it.id);
    setError(null);
    try {
      const r = await api<{ job: { id: number } }>("/feed/diagnosis", {
        method: "POST",
        body: JSON.stringify({ company_code: it.company_code, vacancy_id: it.id }),
      });
      router.push(`/app?job=${r.job.id}`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 402) setPaywall(true);
      setError((e as Error).message);
      setDiag(null);
    }
  };

  if (state === "loading")
    return <div className="container" style={{ paddingTop: 48 }}>{error ? <div className="error">{error}</div> : <div className="spinner" />}</div>;

  if (state === "anon")
    return (
      <div className="container narrow" style={{ paddingTop: 48 }}>
        <h1>Подбор вакансий</h1>
        <p className="muted">Войдите через Telegram — подберём вакансии под ваше резюме.</p>
        <TelegramLogin />
      </div>
    );

  if (me && (!me.consent || !me.has_resume))
    return (
      <div className="container narrow" style={{ paddingTop: 48 }}>
        <h1>Подбор вакансий</h1>
        <p>Сначала загрузите резюме — вакансии подбираются под него.</p>
        <Link href="/app" className="btn">Загрузить резюме</Link>
      </div>
    );

  return (
    <div className="container stack" style={{ paddingTop: 28 }}>
      <div>
        <h1 style={{ margin: "0 0 6px" }}>Подбор вакансий</h1>
        <p className="muted" style={{ margin: 0 }}>
          Вакансии из открытой базы «Работа России». Процент — совпадение требований с вашим резюме по ключевым словам:
          быстрый ориентир, бесплатно. Точный разбор — диагноз за {credits(me?.balance.costs.diagnosis ?? 1)}.
        </p>
      </div>

      <form
        className="card row"
        style={{ alignItems: "flex-end" }}
        onSubmit={(e) => {
          e.preventDefault();
          search(q, region, remote);
        }}
      >
        <label className="stack" style={{ gap: 4, flex: "2 1 220px" }}>
          <span style={{ fontSize: 14 }}>Должность</span>
          <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder={data?.default_query ?? "Например, бухгалтер"} />
        </label>
        <label className="stack" style={{ gap: 4, flex: "1 1 180px" }}>
          <span style={{ fontSize: 14 }}>Регион</span>
          <select value={region} onChange={(e) => setRegion(e.target.value)} className="select">
            <option value="">Вся Россия</option>
            {(data?.regions ?? []).map((r) => <option key={r}>{r}</option>)}
          </select>
        </label>
        <label className="check" style={{ flex: "0 0 auto", paddingBottom: 10 }}>
          <input type="checkbox" checked={remote} onChange={(e) => setRemote(e.target.checked)} />
          <span>Удалённо</span>
        </label>
        <button className="btn" type="submit" disabled={busy || !q.trim()}>
          {busy && !data?.items.length ? <span className="spinner" /> : "Найти"}
        </button>
      </form>

      {error && <div className="error">{error}</div>}
      {paywall && me && <Paywall me={me} />}

      {data && !data.query && (
        <div className="notice">Не нашли должность в резюме — впишите выше, какую работу ищете, и нажмите «Найти».</div>
      )}
      {data && data.query && (
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>
          «{data.query}» — найдено {data.total.toLocaleString("ru-RU")}, показаны самые подходящие из первых {data.items.length}.
        </p>
      )}

      <div className="stack">
        {data?.items.map((it) => (
          <article className="card vac" key={it.id}>
            <div className="vac-score" title="Совпадение требований с резюме по ключевым словам">
              {it.match !== null ? <><b>{it.match}%</b><span>совпадение</span></> : <span>мало данных</span>}
            </div>
            <div className="stack" style={{ gap: 6, minWidth: 0 }}>
              <h3 style={{ margin: 0 }}>{it.title}</h3>
              <div className="muted" style={{ fontSize: 14 }}>
                {[it.company, it.region].filter(Boolean).join(" · ")}
              </div>
              <div style={{ fontSize: 14 }}>
                {[it.salary, it.schedule, it.experience_years ? `опыт от ${it.experience_years} г.` : null].filter(Boolean).join(" · ")}
              </div>
              {(it.matched.length > 0 || it.missing.length > 0) && (
                <div className="row" style={{ gap: 6 }}>
                  {it.matched.map((t) => <span className="chip ok" key={"m" + t}>{t}</span>)}
                  {it.missing.map((t) => <span className="chip miss" key={"x" + t}>{t}</span>)}
                </div>
              )}
              {it.snippet && <p className="muted" style={{ margin: 0, fontSize: 14 }}>{it.snippet}…</p>}
              <div className="row">
                <button className="btn small" onClick={() => diagnose(it)} disabled={!!diag}>
                  {diag === it.id ? <><span className="spinner" /> Делаю диагноз…</> : `Диагноз · ${credits(me?.balance.costs.diagnosis ?? 1)}`}
                </button>
                {it.url && (
                  <a className="btn secondary small" href={it.url} target="_blank" rel="noopener noreferrer">
                    Открыть вакансию ↗
                  </a>
                )}
              </div>
            </div>
          </article>
        ))}
      </div>

      {data?.has_more && (
        <button className="btn secondary" style={{ alignSelf: "flex-start" }} disabled={busy}
                onClick={() => search(data.query, region, remote, data.page + 1)}>
          {busy ? <span className="spinner" /> : "Показать ещё"}
        </button>
      )}
      {data && data.query && data.items.length === 0 && !busy && (
        <p>Ничего не нашлось. Попробуйте другую формулировку или уберите фильтры.</p>
      )}
    </div>
  );
}
