import type { Metadata } from "next";
import { AccountApp } from "./AccountApp";

export const metadata: Metadata = { title: "Личный кабинет", robots: { index: false } };

export default function Page() {
  return <AccountApp />;
}
