export const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";
export const BOT_USERNAME = process.env.NEXT_PUBLIC_BOT_USERNAME || "pozovut_bot";
export const DEV_LOGIN = process.env.NEXT_PUBLIC_DEV_LOGIN === "true";

// Реквизиты для юр. страниц — ЗАПОЛНИТЬ перед подключением ЮKassa.
export const LEGAL = {
  name: process.env.NEXT_PUBLIC_LEGAL_NAME || "ИП <Фамилия Имя Отчество>",
  inn: process.env.NEXT_PUBLIC_LEGAL_INN || "<ИНН>",
  ogrnip: process.env.NEXT_PUBLIC_LEGAL_OGRNIP || "<ОГРНИП>",
  address: process.env.NEXT_PUBLIC_LEGAL_ADDRESS || "<адрес регистрации>",
  email: process.env.NEXT_PUBLIC_LEGAL_EMAIL || "<email для обращений>",
  phone: process.env.NEXT_PUBLIC_LEGAL_PHONE || "<телефон>",
};

// Тарифы для статичных страниц (лендинг, /pricing, оферта). Источник правды — backend/app/config.py
// (GET /api/billing/products): меняете там — меняйте и здесь. Оплата и баланс берут данные из API.
export const TARIFFS = {
  freeCredits: 5,
  freeChecks: 1,
  costs: { diagnosis: 1, adaptation: 3, interview: 1, check: 2 },
  plans: [
    { id: "pro", title: "Pro", credits: 120, month: 390, halfYear: 1790 },
    { id: "premium", title: "Premium", credits: 300, month: 690, halfYear: 3190 },
  ],
  pack: { credits: 50, price: 150 },
};

/** 1 кредит, 2 кредита, 5 кредитов */
export function credits(n: number): string {
  const n10 = n % 10, n100 = n % 100;
  const w = n10 === 1 && n100 !== 11 ? "кредит" : [2, 3, 4].includes(n10) && ![12, 13, 14].includes(n100) ? "кредита" : "кредитов";
  return `${n} ${w}`;
}
