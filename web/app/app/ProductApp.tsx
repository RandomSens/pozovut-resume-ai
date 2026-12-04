"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Markdown } from "@/components/Markdown";
import { Consent } from "@/components/Consent";
import { Paywall } from "@/components/Paywall";
import { TelegramLogin } from "@/components/TelegramLogin";
import { api, ApiError, type Balance, type Costs, type Gen, type JobItem, type Me } from "@/lib/api";
import { mdToPlain, splitResume } from "@/lib/resume";
import { credits } from "@/lib/site";

type Job = { id: number; title: string; employer: string | null };
type Result = { diagnosis?: Gen; resume?: Gen; cover?: Gen; interview?: Gen; revisions_left?: number };

export function ProductApp() {
  const [me, setMe] = useState<Me | null>(null);
  const [state, setState] = useState<"loading" | "anon" | "ready">("loading");
  const [jobs, setJobs] = useState<JobItem[]>([]);
  const [job, setJob] = useState<Job | null>(null);
  const [result, setResult] = useState<Result>({});
  const [editResume, setEditResume] = useState(false);
  const [paywall, setPaywall] = useState(false);
  const [check, setCheck] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const params = useSearchParams();

  const load = useCallback(async () => {
    try {
      const m = await api<Me>("/me");
      setMe(m);
      setState("ready");
      if (m.consent) setJobs(await api<JobItem[]>("/jobs"));
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setState("anon");
      else setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const jobParam = params.get("job");
  useEffect(() => {
    if (!jobParam || state !== "ready") return;
    const j = jobs.find((x) => String(x.id) === jobParam);
    if (j && job?.id !== j.id) openJob(j);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobParam, jobs, state]);

  async function openJob(j: JobItem) {
    setError(null);
    setPaywall(false);
    setJob(j);
    try {
      setResult(await api<Result>(`/jobs/${j.id}`));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const setBalance = useCallback((balance: Balance) => setMe((m) => (m ? { ...m, balance } : m)), []);

  if (state === "loading")
    return (
      <div className="container" style={{ paddingTop: 48 }}>
        {error ? (
          <div className="error">
            {error} <button className="btn link" onClick={() => { setError(null); load(); }}>Повторить</button>
          </div>
        ) : (
          <div className="spinner" />
        )}
      </div>
    );

  if (state === "anon")
    return (
      <div className="container narrow" style={{ paddingTop: 48 }}>
        <h1>Вход</h1>
        <p className="muted">
          Войдите через Telegram — тот же аккаунт и баланс, что в нашем боте. Пароль не нужен.
        </p>
        <TelegramLogin />
        {error && <p className="error">{error}</p>}
      </div>
    );

  if (!me) return null;

  if (!me.consent) return <Consent onDone={load} />;

  return (
    <div className="container app-layout">
      <aside className="side">
        <BalanceCard me={me} />
        <button className="btn small" style={{ width: "100%", marginTop: 12 }} onClick={() => { setJob(null); setResult({}); setPaywall(false); }}>
          + Новая вакансия
        </button>
        {jobs.length > 0 && (
          <>
            <h4>История</h4>
            <ul>
              {jobs.map((j) => (
                <li key={j.id}>
                  <button className={job?.id === j.id ? "active" : ""} onClick={() => openJob(j)}>
                    {j.title}
                    {j.employer && <span className="muted"> · {j.employer}</span>}
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
        <p style={{ marginTop: 16, display: "grid", gap: 6 }}>
          <Link href="/vacancies">Подобрать вакансии →</Link>
          <Link href="/account">Личный кабинет →</Link>
        </p>
      </aside>

      <section className="stack">
        <PaymentReturn paymentId={params.get("payment")} onPaid={setBalance} />
        {error && <div className="error">{error}</div>}

        {(!me.has_resume || editResume) ? (
          <ResumeUpload
            hasResume={me.has_resume}
            onSaved={() => { setEditResume(false); load(); }}
            onCancel={me.has_resume ? () => setEditResume(false) : undefined}
          />
        ) : (
          <div className="card stack" style={{ gap: 12 }}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <span className="muted" style={{ flex: "1 1 300px" }}>
                Резюме: {me.resume_preview?.slice(0, 120)}…
              </span>
              <div className="row">
                <ResumeCheckButton
                  free={me.balance.free_checks_left > 0}
                  cost={me.balance.costs.check}
                  onDone={(text, b) => { setCheck(text); setBalance(b); }}
                  onPaywall={() => setPaywall(true)}
                  onError={setError}
                />
                <button className="btn secondary small" onClick={() => setEditResume(true)}>Заменить</button>
              </div>
            </div>
            {check && (
              <div className="stack" style={{ gap: 8 }}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <strong>Проверка резюме</strong>
                  <button className="btn link" onClick={() => setCheck(null)}>Скрыть</button>
                </div>
                <Markdown text={check} />
              </div>
            )}
          </div>
        )}

        {me.has_resume && !job && (
          <VacancyForm
            onDone={(j, d) => {
              setJob(j);
              setResult({ diagnosis: d });
              setJobs((list) => [{ ...j, created_at: new Date().toISOString() }, ...list]);
            }}
            onPaywall={() => setPaywall(true)}
            cost={me.balance.costs.diagnosis}
            onError={setError}
          />
        )}

        {job && (
          <Results
            job={job}
            result={result}
            onTailored={(r, c, b, left) => { setResult((x) => ({ ...x, resume: r, cover: c, revisions_left: left })); setBalance(b); }}
            onRevised={(g, left) => setResult((x) => ({ ...x, [g.type]: g, revisions_left: left }))}
            onDiagnosis={(d) => setResult((x) => ({ ...x, diagnosis: d }))}
            onInterview={(g, b) => { setResult((x) => ({ ...x, interview: g })); setBalance(b); }}
            costs={me.balance.costs}
            onPaywall={() => setPaywall(true)}
            onError={setError}
          />
        )}
        {paywall && <Paywall me={me} />}
      </section>
    </div>
  );
}

function BalanceCard({ me }: { me: Me }) {
  const b = me.balance;
  return (
    <div className="card" style={{ padding: 16 }}>
      <div style={{ fontWeight: 600 }}>{me.first_name || me.username || "Вы"}</div>
      <div style={{ fontSize: 22, fontWeight: 700, margin: "4px 0" }}>{credits(b.total)}</div>
      <div className="muted" style={{ fontSize: 13 }}>
        {b.plan !== "free" ? (
          <>{b.plan_title} до {b.plan_expires_at?.slice(0, 10)} · по подписке {b.sub_credits}/{b.sub_allowance}<br /></>
        ) : null}
        Диагноз — {b.costs.diagnosis}, адаптация — {b.costs.adaptation}
      </div>
      <Link href="/pricing" style={{ fontSize: 14 }}>Тарифы</Link>
    </div>
  );
}

function ResumeUpload({ hasResume, onSaved, onCancel }: { hasResume: boolean; onSaved: () => void; onCancel?: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (form: FormData) => {
    setBusy(true);
    setError(null);
    try {
      await api("/resume", { method: "POST", body: form });
      onSaved();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card stack">
      <h2 style={{ margin: 0 }}>{hasResume ? "Новое резюме" : "Шаг 1. Ваше резюме"}</h2>
      <div className="row">
        <label className="btn secondary">
          Загрузить PDF / DOCX
          <input
            type="file"
            accept=".pdf,.docx,.txt"
            hidden
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (!f) return;
              const fd = new FormData();
              fd.append("file", f);
              submit(fd);
            }}
          />
        </label>
        <span className="muted">или вставьте текст:</span>
      </div>
      <textarea value={text} onChange={(e) => setText(e.target.value)} placeholder="Скопируйте сюда текст резюме целиком" />
      {error && <div className="error">{error}</div>}
      <div className="row">
        <button
          className="btn"
          disabled={busy || text.trim().length < 200}
          onClick={() => {
            const fd = new FormData();
            fd.append("text", text);
            submit(fd);
          }}
        >
          {busy ? <span className="spinner" /> : "Сохранить резюме"}
        </button>
        {onCancel && <button className="btn secondary" onClick={onCancel}>Отмена</button>}
      </div>
    </div>
  );
}

function VacancyForm({
  onDone, onPaywall, onError, cost,
}: {
  onDone: (j: Job, d: Gen) => void;
  onPaywall: () => void;
  onError: (e: string | null) => void;
  cost: number;
}) {
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <div className="card stack">
      <h2 style={{ margin: 0 }}>Шаг 2. Вакансия</h2>
      <p className="muted" style={{ margin: 0 }}>
        Откройте вакансию на hh.ru или любом другом сайте, выделите всю страницу (Ctrl+A, на телефоне — «Выбрать всё»),
        скопируйте и вставьте сюда. Меню, баннеры и прочее лишнее уберём сами.
      </p>
      <textarea
        value={value}
        onChange={(e) => setValue(e.target.value)}
        placeholder="Вставьте текст вакансии"
        style={{ minHeight: 200 }}
      />
      <div className="row">
        <button
          className="btn"
          disabled={busy || value.trim().length < 3}
          onClick={async () => {
            setBusy(true);
            onError(null);
            try {
              const r = await api<{ job: Job; diagnosis: Gen }>("/diagnosis", {
                method: "POST",
                body: JSON.stringify({ vacancy: value }),
              });
              onDone(r.job, r.diagnosis);
            } catch (e) {
              if (e instanceof ApiError && e.status === 402) onPaywall();
              onError((e as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          {busy ? <><span className="spinner" /> Анализирую… до минуты</> : `Получить диагноз — ${credits(cost)}`}
        </button>
      </div>
    </div>
  );
}

function Results({
  job, result, onTailored, onRevised, onDiagnosis, onInterview, costs, onPaywall, onError,
}: {
  job: Job;
  result: Result;
  onTailored: (r: Gen, c: Gen, b: Balance, revisionsLeft: number) => void;
  onRevised: (g: Gen, revisionsLeft: number) => void;
  onDiagnosis: (d: Gen) => void;
  onInterview: (g: Gen, b: Balance) => void;
  costs: Costs;
  onPaywall: () => void;
  onError: (e: string | null) => void;
}) {
  const [tab, setTab] = useState<"diagnosis" | "resume" | "cover" | "interview">("diagnosis");
  const [busy, setBusy] = useState(false);
  const tailored = !!(result.resume && result.cover);
  // ответы добавлены после адаптации — резюме можно пересобрать с новыми фактами
  const stale = tailored && !!result.diagnosis && result.diagnosis.created_at > result.resume!.created_at;

  useEffect(() => setTab(result.resume ? "resume" : "diagnosis"), [job.id, result.resume]);

  const tailor = async () => {
    setBusy(true);
    onError(null);
    try {
      const r = await api<{ resume: Gen; cover: Gen; balance: Balance; revisions_left: number }>("/tailor", {
        method: "POST",
        body: JSON.stringify({ job_id: job.id }),
      });
      onTailored(r.resume, r.cover, r.balance, r.revisions_left);
      setTab("resume");
    } catch (e) {
      if (e instanceof ApiError && e.status === 402) onPaywall();
      else onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const prepare = async () => {
    setBusy(true);
    onError(null);
    try {
      const r = await api<{ gen: Gen; balance: Balance }>(`/jobs/${job.id}/interview`, { method: "POST" });
      onInterview(r.gen, r.balance);
    } catch (e) {
      if (e instanceof ApiError && e.status === 402) onPaywall();
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const gen = result[tab];
  return (
    <div className="card">
      <h2 style={{ marginTop: 0 }}>
        {job.title}
        {job.employer && <span className="muted"> · {job.employer}</span>}
      </h2>
      <div className="tabs">
        <button className={tab === "diagnosis" ? "active" : ""} onClick={() => setTab("diagnosis")}>Диагноз</button>
        {tailored && <button className={tab === "resume" ? "active" : ""} onClick={() => setTab("resume")}>Резюме</button>}
        {tailored && <button className={tab === "cover" ? "active" : ""} onClick={() => setTab("cover")}>Сопроводительное</button>}
        <button className={tab === "interview" ? "active" : ""} onClick={() => setTab("interview")}>Собеседование</button>
      </div>
      {tab === "interview" && !result.interview && (
        <div className="stack" style={{ gap: 12, alignItems: "flex-start" }}>
          <p className="muted" style={{ margin: 0 }}>
            Вопросы, которые вероятнее всего зададут по этой вакансии, и на что опираться в ответе — только на ваш реальный
            опыт. Для пробелов — как ответить честно.
          </p>
          <button className="btn" onClick={prepare} disabled={busy}>
            {busy ? <><span className="spinner" /> Готовлю вопросы… около минуты</> : `Подготовить вопросы — ${credits(costs.interview)}`}
          </button>
        </div>
      )}
      {gen && <Output key={gen.id} gen={gen} />}
      {gen && (gen.type === "resume" || gen.type === "cover") && (
        <Revise key={`rev-${gen.id}`} gen={gen} left={result.revisions_left ?? 0} onRevised={onRevised} onError={onError} />
      )}
      {tab === "diagnosis" && result.diagnosis?.questions && result.diagnosis.questions.length > 0 && (
        <Questions key={result.diagnosis.id} jobId={job.id} questions={result.diagnosis.questions} onDone={onDiagnosis} onError={onError} />
      )}
      {(!tailored || stale) && result.diagnosis && tab !== "interview" && (
        <div className="row" style={{ marginTop: 20 }}>
          <button className="btn" onClick={tailor} disabled={busy}>
            {busy ? (
              <><span className="spinner" /> Пишу резюме и письмо, сверяю факты… 1–2 минуты</>
            ) : stale ? (
              `Обновить резюме с учётом ответов — ${credits(costs.adaptation)}`
            ) : (
              `Адаптировать резюме + письмо — ${credits(costs.adaptation)}`
            )}
          </button>
        </div>
      )}
    </div>
  );
}

function Questions({
  jobId, questions, onDone, onError,
}: {
  jobId: number;
  questions: string[];
  onDone: (d: Gen) => void;
  onError: (e: string | null) => void;
}) {
  const [answers, setAnswers] = useState<string[]>(() => questions.map(() => ""));
  const [busy, setBusy] = useState(false);
  const filled = answers.some((a) => a.trim());

  const submit = async () => {
    setBusy(true);
    onError(null);
    try {
      const r = await api<{ diagnosis: Gen }>(`/jobs/${jobId}/answers`, {
        method: "POST",
        body: JSON.stringify({ answers: questions.map((q, i) => ({ question: q, answer: answers[i] })) }),
      });
      onDone(r.diagnosis);
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card notes stack" style={{ marginTop: 20 }}>
      <div>
        <h3 style={{ margin: "0 0 4px" }}>Усилить резюме</h3>
        <p className="muted" style={{ margin: 0, fontSize: 14 }}>
          Ответьте коротко и только правду — ответы станут частью вашего резюме для этой и следующих вакансий.
          Не было — оставьте поле пустым. Мы ничего не додумываем за вас.
        </p>
      </div>
      {questions.map((q, i) => (
        <label key={i} className="stack" style={{ gap: 6 }}>
          <span style={{ fontWeight: 600, fontSize: 15 }}>{q}</span>
          <input
            type="text"
            value={answers[i]}
            maxLength={1000}
            onChange={(e) => setAnswers((a) => a.map((x, j) => (j === i ? e.target.value : x)))}
            placeholder="Ваш ответ"
          />
        </label>
      ))}
      <div className="row">
        <button className="btn secondary" onClick={submit} disabled={busy || !filled}>
          {busy ? <><span className="spinner" /> Пересчитываю диагноз…</> : "Добавить ответы и пересчитать диагноз"}
        </button>
      </div>
    </div>
  );
}

function Revise({
  gen, left, onRevised, onError,
}: {
  gen: Gen;
  left: number;
  onRevised: (g: Gen, left: number) => void;
  onError: (e: string | null) => void;
}) {
  const [wish, setWish] = useState("");
  const [busy, setBusy] = useState(false);
  const what = gen.type === "resume" ? "резюме" : "письмо";

  const submit = async () => {
    setBusy(true);
    onError(null);
    try {
      const r = await api<{ gen: Gen; revisions_left: number }>(`/generations/${gen.id}/revise`, {
        method: "POST",
        body: JSON.stringify({ wish }),
      });
      onRevised(r.gen, r.revisions_left);
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (left <= 0)
    return <p className="muted" style={{ fontSize: 14 }}>Бесплатные правки для этой вакансии закончились — текст можно отредактировать вручную.</p>;

  return (
    <div className="stack" style={{ gap: 8, marginTop: 16 }}>
      <label htmlFor={`wish-${gen.id}`} style={{ fontWeight: 600 }}>Поправить {what}</label>
      <div className="row" style={{ flexWrap: "nowrap" }}>
        <input
          id={`wish-${gen.id}`}
          type="text"
          value={wish}
          maxLength={500}
          onChange={(e) => setWish(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && wish.trim().length >= 3 && !busy && submit()}
          placeholder="Например: короче, акцент на руководстве командой, официальнее"
        />
        <button className="btn secondary" onClick={submit} disabled={busy || wish.trim().length < 3}>
          {busy ? <span className="spinner" /> : "Поправить"}
        </button>
      </div>
      <span className="muted" style={{ fontSize: 13 }}>
        Бесплатно, осталось {left}. Добавить то, чего нет в резюме, нельзя — перепишем только честно.
      </span>
    </div>
  );
}

function Output({ gen }: { gen: Gen }) {
  // у резюме служебные заметки (теги для hh.ru, «Что изменено») показываем отдельно — в документ они не идут
  const [body, notes] = gen.type === "resume" ? splitResume(gen.text) : [gen.text, ""];
  const [text, setText] = useState(body);
  const [editing, setEditing] = useState(false);
  const [copied, setCopied] = useState(false);

  const download = () => {
    const blob = new Blob([mdToPlain(text)], { type: "text/plain;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `pozovut-${gen.type}-${gen.id}.txt`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  return (
    <div className="stack">
      <div className="row">
        <button className="btn secondary small" onClick={async () => { await navigator.clipboard.writeText(mdToPlain(text)); setCopied(true); setTimeout(() => setCopied(false), 1500); }}>
          {copied ? "Скопировано" : "Копировать текст"}
        </button>
        <button className="btn secondary small" onClick={() => setEditing((v) => !v)}>
          {editing ? "Готово" : "Редактировать"}
        </button>
        {text === body ? (
          <a className="btn secondary small" href={`/api/generations/${gen.id}/docx`}>Скачать DOCX</a>
        ) : (
          <button className="btn secondary small" onClick={download}>Скачать .txt (с правками)</button>
        )}
      </div>
      {editing ? (
        <textarea value={text} onChange={(e) => setText(e.target.value)} style={{ minHeight: 480, fontFamily: "ui-monospace, monospace", fontSize: 14 }} />
      ) : (
        <div className={gen.type === "resume" ? "resume-doc" : undefined}>
          <Markdown text={text} />
        </div>
      )}
      {notes && (
        <div className="card notes">
          <Markdown text={notes} />
        </div>
      )}
      {gen.type !== "diagnosis" && (
        <p className="notice" style={{ margin: 0 }}>Проверьте текст перед отправкой: всё ли верно о вашем опыте. Откликаетесь вы сами.</p>
      )}
    </div>
  );
}

function PaymentReturn({ paymentId, onPaid }: { paymentId: string | null; onPaid: (b: Balance) => void }) {
  const [status, setStatus] = useState<string | null>(null);
  useEffect(() => {
    if (!paymentId) return;
    let tries = 0;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const r = await api<{ status: string; balance: Balance }>(`/billing/payments/${paymentId}`);
        setStatus(r.status);
        if (r.status === "succeeded") return onPaid(r.balance);
        if (r.status === "canceled") return;
      } catch {}
      if (++tries < 20) timer = setTimeout(poll, 3000);
    };
    poll();
    return () => clearTimeout(timer);
  }, [paymentId, onPaid]);

  if (!paymentId || !status) return null;
  if (status === "succeeded") return <div className="notice" style={{ background: "var(--accent-soft)", color: "var(--accent)" }}>Оплата прошла — спасибо! Баланс обновлён.</div>;
  if (status === "canceled") return <div className="error">Платёж отменён. Деньги не списаны.</div>;
  return <div className="notice">Ждём подтверждения оплаты от банка…</div>;
}


function ResumeCheckButton({
  free, cost, onDone, onPaywall, onError,
}: {
  free: boolean;
  cost: number;
  onDone: (text: string, b: Balance) => void;
  onPaywall: () => void;
  onError: (e: string | null) => void;
}) {
  const [busy, setBusy] = useState(false);
  return (
    <button
      className="btn secondary small"
      disabled={busy}
      onClick={async () => {
        setBusy(true);
        onError(null);
        try {
          const r = await api<{ text: string; balance: Balance }>("/resume/check", { method: "POST" });
          onDone(r.text, r.balance);
        } catch (e) {
          if (e instanceof ApiError && e.status === 402) onPaywall();
          onError((e as Error).message);
        } finally {
          setBusy(false);
        }
      }}
    >
      {busy ? <span className="spinner" /> : `Проверить резюме · ${free ? "бесплатно" : credits(cost)}`}
    </button>
  );
}
