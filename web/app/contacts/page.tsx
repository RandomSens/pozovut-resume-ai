import type { Metadata } from "next";
import { BOT_USERNAME, LEGAL } from "@/lib/site";

export const metadata: Metadata = { title: "Контакты и реквизиты", alternates: { canonical: "/contacts" } };

export default function Contacts() {
  return (
    <div className="container narrow section legal">
      <h1>Контакты и реквизиты</h1>
      <p>
        Поддержка: <a href={`mailto:${LEGAL.email}`}>{LEGAL.email}</a>, Telegram:{" "}
        <a href={`https://t.me/${BOT_USERNAME}`}>@{BOT_USERNAME}</a>
      </p>
      <h2>Реквизиты</h2>
      <p>
        {LEGAL.name}<br />
        ИНН: {LEGAL.inn}<br />
        ОГРНИП: {LEGAL.ogrnip}<br />
        Адрес: {LEGAL.address}<br />
        Телефон: {LEGAL.phone}<br />
        Email: {LEGAL.email}
      </p>
    </div>
  );
}
