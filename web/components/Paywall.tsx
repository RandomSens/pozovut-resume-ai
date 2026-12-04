"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, type Catalog, type Me } from "@/lib/api";
import { credits } from "@/lib/site";

const rub = (n: number) => n.toLocaleString("ru-RU") + " ₽";

export function Paywall({ me, title = "Не хватает кредитов" }: { me: Me; title?: string }) {
  const [cat, setCat] = useState<Catalog | null>(null);
  const [email, setEmail] = useState(me.receipt_email || "");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const subscribed = me.balance.plan !== "free";

  useEffect(() => {
    api<Catalog>("/billing/products").then(setCat).catch((e) => setError((e as Error).message));
  }, []);

  const pay = async (product: string) => {
    setBusy(product);
    setError(null);
    try {
      const r = await api<{ payment_id: number; confirmation_url: string }>("/billing/pay", {
        method: "POST",
        body: JSON.stringify({ product, email }),
      });
      window.location.href = r.confirmation_url;
    } catch (e) {
      setError((e as Error).message);
      setBusy(null);
    }
  };

  const ok = email.includes("@") && !busy;
  const buy = (product: string, label: string) => (
    <button className="btn" style={{ width: "100%" }} disabled={!ok} onClick={() => pay(product)}>
      {busy === product ? <span className="spinner" /> : label}
    </button>
  );

  return (
    <div className="card stack" id="pay">
      <h2 style={{ margin: 0 }}>{title}</h2>
      <p className="muted" style={{ margin: 0 }}>
        Оплата разовая, по СБП через приложение банка. Без автопродления: закончится срок — просто оплатите снова.
      </p>
      <label>
        Email для кассового чека
        <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@mail.ru" />
      </label>
      {!cat ? (
        <div className="spinner" />
      ) : (
        <div className="grid">
          {cat.plans.map((p) => (
            <div className="card stack" key={p.plan} style={{ gap: 10 }}>
              <h3 style={{ margin: 0 }}>{p.title}</h3>
              <div className="muted">{credits(p.credits)} каждые {cat.period_days} дней</div>
              <div className="price" style={{ margin: 0 }}>{rub(p.month.price_rub)} <small>/ месяц</small></div>
              {buy(p.month.product, "На месяц")}
              <button className="btn secondary" style={{ width: "100%" }} disabled={!ok} onClick={() => pay(p.half_year.product)}>
                {busy === p.half_year.product ? <span className="spinner" /> : `На 6 месяцев — ${rub(p.half_year.price_rub)} (≈${rub(p.half_year.per_month_rub)}/мес)`}
              </button>
            </div>
          ))}
          {subscribed && (
            <div className="card stack" style={{ gap: 10 }}>
              <h3 style={{ margin: 0 }}>Докупить кредиты</h3>
              <div className="muted">{credits(cat.pack.credits)}, не сгорают</div>
              <div className="price" style={{ margin: 0 }}>{rub(cat.pack.price_rub)}</div>
              {buy(cat.pack.product, "Купить пакет")}
            </div>
          )}
        </div>
      )}
      {error && <div className="error">{error}</div>}
      <p className="muted" style={{ fontSize: 13, margin: 0 }}>
        Оплачивая, вы принимаете <Link href="/oferta">оферту</Link>. <Link href="/pricing">Подробнее о тарифах</Link>
      </p>
    </div>
  );
}
