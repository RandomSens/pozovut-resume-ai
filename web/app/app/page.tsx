import type { Metadata } from "next";
import { Suspense } from "react";
import { ProductApp } from "./ProductApp";

export const metadata: Metadata = { title: "Адаптация резюме", robots: { index: false } };

export default function Page() {
  return (
    <Suspense>
      <ProductApp />
    </Suspense>
  );
}
