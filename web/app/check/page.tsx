import type { Metadata } from "next";
import { GuestCheck } from "./GuestCheck";

export const metadata: Metadata = {
  title: "Проверить резюме бесплатно",
  description: "Бесплатная проверка резюме без регистрации: что мешает получать приглашения и как это исправить. Можно под конкретную вакансию.",
  alternates: { canonical: "/check" },
};

export default function Page() {
  return <GuestCheck />;
}
