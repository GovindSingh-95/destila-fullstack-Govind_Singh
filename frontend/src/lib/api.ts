/// <reference types="vite/client" />

const BASE = (import.meta.env.VITE_API_BASE || "/").replace(/\/$/, "");

async function api(path: string, opts: RequestInit = {}) {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...opts.headers },
    ...opts,
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export const score = (params: {
  as_of_date?: string;
  plan_version?: string;
  period_month?: string;
}) =>
  api("/score", {
    method: "POST",
    body: JSON.stringify(params),
  });

export const chaseList = (params: {
  as_of_date?: string;
  plan_version?: string;
  period_month?: string;
}) => api("/chase-list?" + new URLSearchParams(params as Record<string, string>));

export const buildDetail = (planLineId: string, as_of_date?: string) =>
  api(`/builds/${planLineId}` + (as_of_date ? `?as_of_date=${as_of_date}` : ""));

export const whatIf = (params: {
  as_of_date?: string;
  plan_version?: string;
  period_month?: string;
  extra_stock?: Record<string, number>;
  reliability_scale?: number;
  vendor_reliability?: Record<string, number>;
}) => api("/what-if", { method: "POST", body: JSON.stringify(params) });

export const seed = () => api("/seed", { method: "POST" });
export const health = () => api("/health");

export const inbox = () => api("/inbox");
export const partDetail = (rm: string, as_of_date: string) =>
  api(`/part/${encodeURIComponent(rm)}?as_of_date=${as_of_date}`);
export const backtest = (month: string) => api(`/backtest?month=${month}`);
export const dataQuality = (as_of_date: string) => api(`/data-quality?as_of_date=${as_of_date}`);
export const sensitivity = (as_of_date: string) => api(`/sensitivity?as_of_date=${as_of_date}`);
