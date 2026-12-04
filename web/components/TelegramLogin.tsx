"use client";

import { useEffect, useRef } from "react";
import { BOT_USERNAME, DEV_LOGIN } from "@/lib/site";

/**
 * Telegram Login Widget: https://core.telegram.org/widgets/login
 * После входа Telegram редиректит на data-auth-url с подписанными полями;
 * бэкенд проверяет подпись, ставит httpOnly-cookie и отправляет на /app.
 */
export function TelegramLogin() {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const s = document.createElement("script");
    s.src = "https://telegram.org/js/telegram-widget.js?22";
    s.async = true;
    s.setAttribute("data-telegram-login", BOT_USERNAME);
    s.setAttribute("data-size", "large");
    s.setAttribute("data-radius", "10");
    s.setAttribute("data-request-access", "write");
    s.setAttribute("data-auth-url", `${window.location.origin}/api/auth/telegram`);
    el.appendChild(s);
    return () => {
      el.innerHTML = "";
    };
  }, []);

  return (
    <div className="stack" style={{ alignItems: "flex-start" }}>
      <div ref={ref} />
      {DEV_LOGIN && (
        <form method="post" action="/api/auth/dev" onSubmit={devLogin}>
          <button className="btn secondary small" type="submit">
            Dev-вход (только локально)
          </button>
        </form>
      )}
    </div>
  );
}

async function devLogin(e: React.FormEvent) {
  e.preventDefault();
  await fetch("/api/auth/dev", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tg_id: 100001 }),
  });
  window.location.href = "/app";
}
