import type { Metadata } from "next";
import { Suspense } from "react";
import { VacanciesApp } from "./VacanciesApp";

export const metadata: Metadata = { title: "Подбор вакансий", robots: { index: false } };

export default function Page() {
  return (
    <Suspense>
      <VacanciesApp />
    </Suspense>
  );
}
