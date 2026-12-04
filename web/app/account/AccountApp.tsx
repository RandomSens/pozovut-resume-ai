"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Consent } from "@/components/Consent";
import { Paywall } from "@/components/Paywall";
import { TelegramLogin } from "@/components/TelegramLogin";
import { api, ApiError, type JobItem, type Me } from "@/lib/api";
import { credits } from "@/lib/site";

type ResumeInfo = { text: string | null; extra_facts: string | null; updated_at: string | null };
type PaymentRow = { id: number; product: string; amount_rub: number; status: string; created_at: string };

const STATUS: Record<string, string> = { succeeded: "Оплачен", pending: "Ожидает оплаты", canceled: "Отменён" };
const fmtDate = (iso: string) => new Date(iso).toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: "numeric" });

export function AccountApp() {
  const [me, setMe] = useState<Me | null>(null);
  const [state, setState] = useState<"loading" | "anon" | "ready">("loading");
  const [jobs, setJobs] = useState<JobItem[]>([]);
  const [payments, setPayments] = useState<PaymentRow[]>([]);
  const [resume, setResume] = useState<ResumeInfo>({ text: null, extra_facts: null, updated_at: null });
  const [buy, setBuy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const m = await api<Me>("/me");
      setMe(m);
      setState("ready");
      const [j, p, r] = await Promise.all([
        m.consent ? api<JobItem[]>("/jobs") : Promise.resolve([]),
        api<PaymentRow[]>("/payments"),
        api<ResumeInfo>("/resume"),
      ]);
      setJobs(j);
      setPayments(p);
      setResume(r);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setState("anon");
      else setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const act = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
      await load();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  if (state === "loading")
    return (
      <div className="container" style={{ paddingTop: 48 }}>
        {error ? <div className="error">{error}</div> : <div className="spinner" />}
      </div>
    );

  if (state === "anon")
    return (
      <div className="container narrow" style={{ paddingTop: 48 }}>
        <h1>Личный кабинет</h1>
        <p className="muted">Войдите через Telegram — тот же аккаунт и баланс, что в боте.</p>
        <TelegramLogin />
      </div>
    );

  if (!me) return null;
  if (!me.consent) return <Consent onDone={load} />;

  const b = me.balance;
  return (
    <div className="container narrow stack" style={{ paddingTop: 32 }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div>
          <h1 style={{ margin: 0 }}>Личный кабинет</h1>
          <div className="muted">
            {me.first_name || "Без имени"}
            {me.username && ` · @${me.username}`}
          </div>
        </div>
        <Link href="/app" className="btn">Новая вакансия</Link>
      </div>

      {error && <div className="error">{error}</div>}

      <section className="card stack">
        <h2 style={{ margin: 0 }}>Тариф и баланс</h2>
        <div className="grid">
          <Stat label="Тариф" value={b.plan_title}
                hint={b.plan !== "free" && b.plan_expires_at ? `до ${fmtDate(b.plan_expires_at)}, без автопродления` : undefined} />
          <Stat label="Всего кредитов" value={String(b.total)} />
          {b.plan !== "free" && (
            <Stat label="По подписке" value={`${b.sub_credits} из ${b.sub_allowance}`}
                  hint={b.sub_renews_at ? `обновятся ${fmtDate(b.sub_renews_at)}` : "до конца подписки"} />
          )}
          <Stat label="Свои" value={String(b.credits)} hint="не сгорают" />
        </div>
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>
          Диагноз — {credits(b.costs.diagnosis)}, адаптация — {credits(b.costs.adaptation)}, собеседование —{" "}
          {credits(b.costs.interview)}, проверка резюме — {credits(b.costs.check)}
          {b.free_checks_left ? " (первая бесплатно)" : ""}.
        </p>
        <div className="row">
          <button className="btn secondary" onClick={() => setBuy((v) => !v)}>
            {buy ? "Скрыть тарифы" : b.plan !== "free" ? "Продлить или докупить кредиты" : "Купить кредиты"}
          </button>
          <Link href="/pricing" className="muted" style={{ fontSize: 14 }}>Подробнее о тарифах</Link>
        </div>
        {buy && <Paywall me={me} title="Пополнить баланс" />}
      </section>

      <section className="card stack">
        <h2 style={{ margin: 0 }}>Резюме</h2>
        {resume.text ? (
          <>
            <p className="muted" style={{ margin: 0, fontSize: 14 }}>
              Обновлено {resume.updated_at && fmtDate(resume.updated_at)} · {resume.text.length} символов
            </p>
            <details>
              <summary style={{ cursor: "pointer" }}>Показать текст</summary>
              <pre style={{ whiteSpace: "pre-wrap", font: "inherit", fontSize: 14, marginTop: 12 }}>{resume.text}</pre>
            </details>
            {resume.extra_facts && (
              <details>
                <summary style={{ cursor: "pointer" }}>Уточнения — ваши ответы на вопросы</summary>
                <pre style={{ whiteSpace: "pre-wrap", font: "inherit", fontSize: 14, marginTop: 12 }}>{resume.extra_facts}</pre>
                <button className="btn secondary small" onClick={() => confirm("Удалить все уточнения?") && act(() => api("/resume/facts", { method: "DELETE" }))}>
                  Очистить уточнения
                </button>
              </details>
            )}
            <div className="row">
              <Link href="/app" className="btn secondary small">Заменить</Link>
              <button className="btn secondary small" onClick={() => confirm("Удалить резюме?") && act(() => api("/resume", { method: "DELETE" }))}>
                Удалить
              </button>
            </div>
          </>
        ) : (
          <p style={{ margin: 0 }}>
            Резюме ещё не загружено. <Link href="/app">Загрузить</Link>
          </p>
        )}
      </section>

      <section className="card stack">
        <h2 style={{ margin: 0 }}>Мои вакансии</h2>
        {jobs.length === 0 ? (
          <p className="muted" style={{ margin: 0 }}>Пока пусто.</p>
        ) : (
          <ul className="list">
            {jobs.map((j) => (
              <li key={j.id}>
                <div style={{ minWidth: 0 }}>
                  <div className="ellipsis">{j.title}</div>
                  <div className="muted" style={{ fontSize: 13 }}>
                    {j.employer && `${j.employer} · `}{fmtDate(j.created_at)}
                  </div>
                </div>
                <div className="row" style={{ flexWrap: "nowrap" }}>
                  <Link href={`/app?job=${j.id}`} className="btn secondary small">Открыть</Link>
                  <button className="btn link" aria-label="Удалить" onClick={() => confirm("Удалить вакансию и результаты по ней?") && act(() => api(`/jobs/${j.id}`, { method: "DELETE" }))}>
                    Удалить
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card stack">
        <h2 style={{ margin: 0 }}>Платежи</h2>
        {payments.length === 0 ? (
          <p className="muted" style={{ margin: 0 }}>Платежей не было.</p>
        ) : (
          <ul className="list">
            {payments.map((p) => (
              <li key={p.id}>
                <div>
                  <div>{p.product}</div>
                  <div className="muted" style={{ fontSize: 13 }}>{fmtDate(p.created_at)} · {STATUS[p.status] || p.status}</div>
                </div>
                <strong style={{ whiteSpace: "nowrap" }}>{p.amount_rub} ₽</strong>
              </li>
            ))}
          </ul>
        )}
        <EmailForm initial={me.receipt_email} onSaved={load} />
      </section>

      <section className="card stack">
        <h2 style={{ margin: 0 }}>Пригласить друга</h2>
        <p style={{ margin: 0 }}>
          Когда приглашённый впервые оплатит тариф, вы получите +{me.referral.reward_credits} адаптации.
        </p>
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>
          Приглашено: {me.referral.invited} · оплатили: {me.referral.paid}
        </p>
        <ShareLink label="Ссылка на сайт" url={me.referral.web} />
        <ShareLink label="Ссылка на бота" url={me.referral.bot} />
      </section>

      <section className="card stack">
        <h2 style={{ margin: 0 }}>Данные и выход</h2>
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>
          Удаление стирает резюме, вакансии и результаты и отзывает согласие на обработку данных. Баланс и тариф
          сохранятся. Подробнее — в <Link href="/privacy">Политике</Link>.
        </p>
        <div className="row">
          <button
            className="btn secondary small"
            style={{ color: "var(--danger)" }}
            onClick={() => confirm("Удалить все ваши данные? Это нельзя отменить.") && act(() => api("/me/data", { method: "DELETE" }))}
          >
            Удалить мои данные
          </button>
          <form method="post" action="/api/auth/logout">
            <button className="btn secondary small" type="submit">Выйти</button>
          </form>
        </div>
      </section>
    </div>
  );
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div>
      <div className="muted" style={{ fontSize: 13 }}>{label}</div>
      <div style={{ fontSize: 22, fontWeight: 700 }}>{value}</div>
      {hint && <div className="muted" style={{ fontSize: 13 }}>{hint}</div>}
    </div>
  );
}

function EmailForm({ initial, onSaved }: { initial: string | null; onSaved: () => void }) {
  const [email, setEmail] = useState(initial || "");
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <form
      className="stack"
      style={{ gap: 8 }}
      onSubmit={async (e) => {
        e.preventDefault();
        try {
          await api("/me/email", { method: "PUT", body: JSON.stringify({ email }) });
          setMsg("Сохранено");
          onSaved();
        } catch (err) {
          setMsg((err as Error).message);
        }
      }}
    >
      <label htmlFor="email" style={{ fontSize: 14 }}>Email для кассовых чеков</label>
      <div className="row" style={{ flexWrap: "nowrap" }}>
        <input id="email" type="email" value={email} onChange={(e) => { setEmail(e.target.value); setMsg(null); }} placeholder="you@mail.ru" />
        <button className="btn secondary" type="submit">Сохранить</button>
      </div>
      {msg && <span className="muted" style={{ fontSize: 14 }}>{msg}</span>}
    </form>
  );
}

function ShareLink({ label, url }: { label: string; url: string }) {
  const [copied, setCopied] = useState(false);
  const canShare = typeof navigator !== "undefined" && "share" in navigator;
  return (
    <div className="stack" style={{ gap: 6 }}>
      <span style={{ fontSize: 14 }}>{label}</span>
      <div className="row" style={{ flexWrap: "nowrap" }}>
        <input type="text" readOnly value={url} onFocus={(e) => e.target.select()} />
        <button className="btn secondary small" onClick={async () => { await navigator.clipboard.writeText(url); setCopied(true); }}>
          {copied ? "Скопировано" : "Копировать"}
        </button>
        {canShare && (
          <button className="btn secondary small" onClick={() => navigator.share({ title: "Позовут", text: "Помогает адаптировать резюме под вакансию", url }).catch(() => {})}>
            Поделиться
          </button>
        )}
      </div>
    </div>
  );
}
