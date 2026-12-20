import { dayLabel } from "../lib/format";

type Day = { date: string; predicted_pct: number; actual_pct: number };

/** Predicted vs actual share of each build day's plan that was ready / built. */
export default function PredActualChart({ days }: { days: Day[] }) {
  if (days.length === 0) return null;
  const W = 760, H = 220, L = 40, R = 12, T = 12, B = 28;
  const x = (i: number) => L + (days.length === 1 ? (W - L - R) / 2 : (i / (days.length - 1)) * (W - L - R));
  const y = (v: number) => T + (1 - Math.min(100, Math.max(0, v)) / 100) * (H - T - B);
  const line = (k: "predicted_pct" | "actual_pct") => days.map((d, i) => `${x(i)},${y(d[k])}`).join(" ");
  const avg = (k: "predicted_pct" | "actual_pct") => days.reduce((a, d) => a + d[k], 0) / days.length;
  return (
    <div className="chartwrap">
      <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img"
        aria-label={`Per build day, predicted readiness averages ${avg("predicted_pct").toFixed(0)}% and the share actually built averages ${avg("actual_pct").toFixed(0)}%`}>
        {[0, 25, 50, 75, 100].map((g) => (
          <g key={g}>
            <line x1={L} x2={W - R} y1={y(g)} y2={y(g)} stroke="var(--line)" />
            <text x={L - 8} y={y(g) + 4} textAnchor="end" fontSize="11" fill="var(--muted)">{g}%</text>
          </g>
        ))}
        <polyline points={line("predicted_pct")} fill="none" stroke="var(--short)" strokeWidth="2.5" />
        <polyline points={line("actual_pct")} fill="none" stroke="var(--built)" strokeWidth="2.5" />
        {days.map((d, i) => (
          <g key={d.date}>
            <circle cx={x(i)} cy={y(d.predicted_pct)} r="3" fill="var(--short)" />
            <circle cx={x(i)} cy={y(d.actual_pct)} r="3" fill="var(--built)" />
          </g>
        ))}
        <text x={L} y={H - 8} fontSize="11" fill="var(--muted)">{dayLabel(days[0].date)}</text>
        <text x={W - R} y={H - 8} fontSize="11" fill="var(--muted)" textAnchor="end">{dayLabel(days[days.length - 1].date)}</text>
      </svg>
      <ul className="legend">
        <li><i className="sw short" />Predicted on day one</li>
        <li><i className="sw built" />Actually built</li>
      </ul>
    </div>
  );
}
