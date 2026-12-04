import type { Metadata } from "next";
import { Golos_Text, Unbounded } from "next/font/google";
import { Footer, Header } from "@/components/Header";
import { SITE_URL } from "@/lib/site";
import "./globals.css";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: { default: "Позовут — резюме под каждую вакансию", template: "%s — Позовут" },
  description:
    "Честный диагноз, почему резюме отсеивают, резюме под конкретную вакансию hh.ru и сопроводительное письмо. Без выдуманного опыта.",
  openGraph: {
    type: "website",
    locale: "ru_RU",
    siteName: "Позовут",
    title: "Позовут — чтобы на резюме откликались",
    description: "Диагноз резюме под вакансию hh.ru, адаптированное резюме и сопроводительное письмо.",
  },
  alternates: { canonical: "/" },
};

const head = Unbounded({ subsets: ["latin", "cyrillic"], weight: ["700"], variable: "--font-head", display: "swap" });
const body = Golos_Text({ subsets: ["latin", "cyrillic"], weight: ["400", "600"], variable: "--font-body", display: "swap" });

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ru" className={`${head.variable} ${body.variable}`}>
      <body>
        <Header />
        <main>{children}</main>
        <Footer />
      </body>
    </html>
  );
}
