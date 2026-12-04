import type { Metadata } from "next";

export const metadata: Metadata = { title: "Блог", alternates: { canonical: "/blog" } };

export default function Blog() {
  return (
    <div className="container narrow section">
      <h1>Блог</h1>
      <p className="muted">Скоро здесь появятся статьи о том, как проходить отбор на hh.ru.</p>
    </div>
  );
}
