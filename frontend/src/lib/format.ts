// Number and date helpers. Indian digit grouping and lakh/crore for rupees.

export const n0 = (v: number | null | undefined) =>
  v == null || Number.isNaN(v) ? "–" : Math.round(v).toLocaleString("en-IN");

export const pct1 = (v: number | null | undefined) =>
  v == null || Number.isNaN(v) ? "–" : v.toFixed(1) + "%";

export const inr = (v: number | null | undefined) => {
  if (v == null || Number.isNaN(v)) return "–";
  const a = Math.abs(v);
  if (a >= 1e7) return "₹" + (v / 1e7).toFixed(1) + " crore";
  if (a >= 1e5) return "₹" + (v / 1e5).toFixed(1) + " lakh";
  return "₹" + Math.round(v).toLocaleString("en-IN");
};

const d = (iso: string) => new Date(iso + "T00:00:00");
export const dayLabel = (iso: string) =>
  d(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
export const monthLabel = (iso: string) =>
  d(iso).toLocaleDateString("en-GB", { month: "long", year: "numeric" });
export const weekdayLetter = (iso: string) => "SMTWTFS"[d(iso).getDay()];
export const weekdayName = (iso: string) =>
  d(iso).toLocaleDateString("en-GB", { weekday: "short" });
