import Link from "next/link";
import { Logo } from "@/components/Logo";
import { BRAND } from "@/lib/brand";
import { LEGAL } from "@/lib/site";

export function Header() {
  return (
    <header className="site">
      <div className="container">
        <Link href="/" className="logo" aria-label={`${BRAND.name} — на главную`}>
          <Logo height={26} />
        </Link>
        <nav className="main">
          <Link href="/#how" className="hide-sm">Как работает</Link>
          <Link href="/vacancies" className="hide-sm">Вакансии</Link>
          <Link href="/check" className="hide-sm">Проверить резюме</Link>
          <Link href="/pricing" className="hide-sm">Тарифы</Link>
          <Link href="/app">Войти</Link>
          <a href={BRAND.botUrl} className="btn small">Открыть бота</a>
        </nav>
      </div>
    </header>
  );
}

export function Footer() {
  return (
    <footer className="site">
      <div className="container cols">
        <div>
          <Logo height={24} />
          <p style={{ marginTop: 12 }}>Резюме под каждую вакансию — только из твоих реальных фактов.</p>
          <p>
            Бот: <a href={BRAND.botUrl}>{BRAND.botHandle}</a>
          </p>
        </div>
        <div>
          <p><Link href="/check">Проверить резюме</Link></p>
          <p><Link href="/vacancies">Подбор вакансий</Link></p>
          <p><Link href="/pricing">Тарифы</Link></p>
          <p><Link href="/account">Личный кабинет</Link></p>
        </div>
        <div>
          <p>{LEGAL.name}, ИНН {LEGAL.inn}</p>
          <p><Link href="/privacy">Политика обработки персональных данных</Link></p>
          <p><Link href="/oferta">Публичная оферта</Link></p>
          <p><Link href="/contacts">Контакты и реквизиты</Link></p>
          <p>© {new Date().getFullYear()} {BRAND.name}</p>
        </div>
      </div>
    </footer>
  );
}
