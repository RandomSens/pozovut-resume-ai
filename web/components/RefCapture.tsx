"use client";

import { useEffect } from "react";

/** Запоминает ?ref=<code> в cookie: бэкенд прочитает её при первом входе. */
export function RefCapture() {
  useEffect(() => {
    const ref = new URLSearchParams(window.location.search).get("ref");
    if (ref && /^[a-z0-9]{4,16}$/.test(ref)) {
      document.cookie = `pozovut_ref=${ref}; path=/; max-age=${60 * 60 * 24 * 30}; samesite=lax`;
    }
  }, []);
  return null;
}
