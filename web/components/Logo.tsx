import { BRAND } from "@/lib/brand";

// Геометрия знака — из brand/logo-light.svg без изменений; слово набрано Unbounded 700, как в макете.
const MARK = (
  <>
    <circle cx="30" cy="50" r="13" fill="#F04A16" />
    <path d="M46.7 30.1 A26 26 0 0 1 46.7 69.9" fill="none" stroke="#F04A16" strokeWidth="9" strokeLinecap="round" />
    <path d="M57 17.8 A42 42 0 0 1 57 82.2" fill="none" stroke="#F04A16" strokeWidth="9" strokeLinecap="round" />
  </>
);

export function Logo({ height = 28, light = false }: { height?: number; light?: boolean }) {
  return (
    <svg viewBox="0 0 440 100" height={height} role="img" aria-label={BRAND.name} style={{ display: "block", width: "auto" }}>
      {MARK}
      <text x="104" y="50" dominantBaseline="central" fontFamily="var(--font-head), sans-serif" fontWeight="700"
            fontSize="64" letterSpacing="-1.9" fill={light ? "#F6F6F3" : "#111111"}>
        {BRAND.wordmark}
      </text>
    </svg>
  );
}

export function Mark({ size = 18, color = "#F04A16" }: { size?: number; color?: string }) {
  return (
    <svg viewBox="10 0 76 100" height={size} aria-hidden="true" style={{ display: "block", width: "auto" }}>
      <circle cx="30" cy="50" r="13" fill={color} />
      <path d="M46.7 30.1 A26 26 0 0 1 46.7 69.9" fill="none" stroke={color} strokeWidth="9" strokeLinecap="round" />
      <path d="M57 17.8 A42 42 0 0 1 57 82.2" fill="none" stroke={color} strokeWidth="9" strokeLinecap="round" />
    </svg>
  );
}
