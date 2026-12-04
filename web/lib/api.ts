export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T = any>(path: string, init: RequestInit = {}): Promise<T> {
  const isForm = init.body instanceof FormData;
  const res = await fetch(`/api${path}`, {
    credentials: "include",
    ...init,
    headers: isForm ? init.headers : { "Content-Type": "application/json", ...init.headers },
  });
  if (!res.ok) {
    let msg = "Что-то пошло не так. Попробуйте ещё раз.";
    try {
      msg = (await res.json()).detail || msg;
    } catch {}
    throw new ApiError(res.status, typeof msg === "string" ? msg : "Ошибка запроса");
  }
  return res.json();
}

export type Costs = { diagnosis: number; adaptation: number; interview: number; check: number };

export type Balance = {
  plan: "free" | "pro" | "premium" | "active_search";
  plan_title: string;
  plan_expires_at: string | null;
  sub_credits: number; // кредиты подписки — обновляются раз в 30 дней, сгорают
  sub_allowance: number;
  sub_renews_at: string | null;
  credits: number; // свои — не сгорают
  total: number;
  free_checks_left: number;
  costs: Costs;
};

export type Catalog = {
  free: { credits: number; checks: number };
  plans: {
    plan: "pro" | "premium";
    title: string;
    credits: number;
    month: { product: string; price_rub: number };
    half_year: { product: string; price_rub: number; per_month_rub: number };
  }[];
  pack: { product: string; credits: number; price_rub: number };
  costs: Costs;
  period_days: number;
  auto_renew: boolean;
};

export type Me = {
  tg_id: number;
  username: string | null;
  first_name: string | null;
  consent: boolean;
  receipt_email: string | null;
  has_resume: boolean;
  resume_preview: string | null;
  balance: Balance;
  referral: { code: string; bot: string; web: string; invited: number; paid: number; reward_credits: number };
  is_admin: boolean;
};

export type Gen = {
  id: number;
  type: "diagnosis" | "resume" | "cover" | "interview";
  text: string;
  created_at: string;
  questions?: string[]; // у диагноза: уточняющие вопросы к кандидату
};
export type JobItem = { id: number; title: string; employer: string | null; created_at: string };
