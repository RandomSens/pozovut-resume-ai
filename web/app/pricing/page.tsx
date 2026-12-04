import type { Metadata } from "next";
import Link from "next/link";
import { PricesTable } from "@/components/PricesTable";
import { credits, TARIFFS } from "@/lib/site";

export const metadata: Metadata = {
  title: "Тарифы",
  description: `${credits(TARIFFS.freeCredits)} в подарок. Pro — от ${TARIFFS.plans[0].month} ₽ в месяц. Оплата разовая, без автопродления.`,
  alternates: { canonical: "/pricing" },
};

const rub = (n: number) => n.toLocaleString("ru-RU") + " ₽";

export default function Pricing() {
  const c = TARIFFS.costs;
  return (
    <div className="container section">
      <h1>Тарифы</h1>
      <p className="muted" style={{ maxWidth: 640 }}>
        Платите кредитами за действия. Оплата разовая — без автопродления и без привязки карты: закончится срок,
        оплатите снова, если нужно.
      </p>

      <div style={{ marginTop: 24 }}>
        <PricesTable />
      </div>

      <h2 style={{ marginTop: 40 }}>Сколько стоит действие</h2>
      <div className="card" style={{ padding: 0 }}>
        <ul className="list" style={{ padding: "0 20px" }}>
          <li><span>Диагноз: почему резюме могут отсеять и что сделать</span><strong>{credits(c.diagnosis)}</strong></li>
          <li><span>Адаптация: резюме под вакансию + сопроводительное, с проверкой каждого факта</span><strong>{credits(c.adaptation)}</strong></li>
          <li><span>Вопросы к собеседованию с честными ответами</span><strong>{credits(c.interview)}</strong></li>
          <li><span>Проверка резюме без вакансии</span><strong>{credits(c.check)} · первая бесплатно</strong></li>
          <li><span>Правки по пожеланию («короче», «официальнее»)</span><strong>бесплатно, 3 на вакансию</strong></li>
        </ul>
      </div>

      <h2 style={{ marginTop: 40 }}>Как работают кредиты</h2>
      <ul style={{ maxWidth: 720 }}>
        <li>Кредиты подписки обновляются каждые 30 дней и не копятся. Списываются первыми.</li>
        <li>Подаренные и докупленные кредиты не сгорают.</li>
        <li>
          Не хватило — при активной подписке можно докупить {credits(TARIFFS.pack.credits)} за {rub(TARIFFS.pack.price)}.
        </li>
        <li>Если нейросеть не ответила, кредиты возвращаются автоматически.</li>
      </ul>

      <p style={{ marginTop: 24 }}>
        <Link href="/app" className="btn">Начать — {credits(TARIFFS.freeCredits)} в подарок</Link>
      </p>
      <p className="muted" style={{ fontSize: 14 }}>
        Оплата по СБП через ЮKassa, кассовый чек — на email. Баланс общий для сайта и Telegram-бота. Условия — в{" "}
        <Link href="/oferta">публичной оферте</Link>.
      </p>
    </div>
  );
}
