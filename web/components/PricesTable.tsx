import { credits, TARIFFS } from "@/lib/site";

const rub = (n: number) => n.toLocaleString("ru-RU") + " ₽";

/** Тарифы таблицей — одна на лендинге и на /pricing (а не три одинаковые карточки). */
export function PricesTable() {
  const perVacancy = TARIFFS.costs.diagnosis + TARIFFS.costs.adaptation;
  return (
    <table className="lp-prices">
      <thead>
        <tr><th></th><th>Бесплатно</th>{TARIFFS.plans.map((p) => <th key={p.id}>{p.title}</th>)}</tr>
      </thead>
      <tbody>
        <tr>
          <td>Цена</td>
          <td>0 ₽</td>
          {TARIFFS.plans.map((p) => (
            <td key={p.id}>{rub(p.month)} / мес<br /><span className="muted">{rub(p.halfYear)} за 6 мес</span></td>
          ))}
        </tr>
        <tr>
          <td>Кредиты</td>
          <td>{credits(TARIFFS.freeCredits)} при регистрации</td>
          {TARIFFS.plans.map((p) => <td key={p.id}>{credits(p.credits)} каждые 30 дней</td>)}
        </tr>
        <tr>
          <td>Хватит примерно на</td>
          <td>диагноз и адаптацию</td>
          {TARIFFS.plans.map((p) => (
            <td key={p.id}>{Math.floor(p.credits / perVacancy)} вакансий: диагноз + резюме + письмо</td>
          ))}
        </tr>
        <tr>
          <td>Проверка резюме</td>
          <td>1 бесплатно</td>
          {TARIFFS.plans.map((p) => <td key={p.id}>{credits(TARIFFS.costs.check)}</td>)}
        </tr>
      </tbody>
    </table>
  );
}
