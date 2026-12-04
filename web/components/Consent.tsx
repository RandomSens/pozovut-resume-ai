"use client";

import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";

export function Consent({ onDone }: { onDone: () => void }) {
  const [checked, setChecked] = useState(false);
  return (
    <div className="container narrow" style={{ paddingTop: 48 }}>
      <h1>Согласие на обработку данных</h1>
      <p>Резюме содержит персональные данные. Мы храним их на серверах в России и используем только для работы сервиса.</p>
      <label className="check">
        <input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} />
        <span>
          Я даю согласие на обработку персональных данных в соответствии с{" "}
          <Link href="/privacy" target="_blank">Политикой</Link> и принимаю{" "}
          <Link href="/oferta" target="_blank">оферту</Link>.
        </span>
      </label>
      <p>
        <button className="btn" disabled={!checked} onClick={async () => { await api("/me/consent", { method: "POST" }); onDone(); }}>
          Продолжить
        </button>
      </p>
    </div>
  );
}
