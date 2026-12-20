import { useEffect, useState } from "react";
import PredActualChart from "../components/PredActualChart";
import { backtest } from "../lib/api";
import { dayLabel, monthLabel, n0, pct1 } from "../lib/format";

const MONTHS = ["2026-10", "2026-11", "2026-12"];

export default function Backtest() {
  const [all, setAll] = useState<Record<string, any>>({});
  const [month, setMonth] = useState("2026-11");
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    Promise.all(MONTHS.map((m) => backtest(m).then((r) => [m, r] as const)))
      .then((rs) => live && setAll(Object.fromEntries(rs)))
      .catch((e) => live && setErr(e.message));
    return () => { live = false; };
  }, []);

  if (err) return <section className="page"><p className="state">Could not run the back-test ({err}).</p></section>;
  const b = all[month];
  if (!b) return <section className="page"><p className="state">Running the back-test…</p></section>;
  const mname = (m: string) => monthLabel(m + "-01").split(" ")[0];
  const done = MONTHS.filter((m) => all[m] && !all[m].partial && all[m].variant);
  const fits = done.filter((m) => Math.abs(all[m].variant.gap_pts) <= 5).map(mname);
  const misses = done.filter((m) => Math.abs(all[m].variant.gap_pts) > 5).map(mname);
  const verdict =
    fits.length && misses.length
      ? `That lands within 5 points for ${fits.join(", ")} but misses ${misses.join(", ")} by more, so I have not made it the default.`
      : misses.length
        ? `That misses ${misses.join(", ")} by more than 5 points, so I have not made it the default.`
        : `That lands within 5 points in every completed month, but I would test it on more data before using it.`;
  const miss = (g: number) => `${Math.abs(g).toFixed(1)} points ${g > 0 ? "too low" : "too high"}`;

  return (
    <section className="page">
      <h1 className="pagehead">Back-test</h1>
      <p className="sub">
        Score a past month using only what was known at its start, then compare with what was actually built.
        It shows how far the number can be trusted.
      </p>

      <div className="tablewrap">
        <table className="table">
          <thead>
            <tr><th>Month</th><th>Predicted</th><th>Actually built</th><th>Miss</th><th>If stocked parts with no POs were always available</th></tr>
          </thead>
          <tbody>
            {MONTHS.map((m) => {
              const r = all[m];
              return (
                <tr key={m} className={m === month ? "rowon" : ""}>
                  <td><button className="linklike inline" onClick={() => setMonth(m)}>{monthLabel(m + "-01")}</button>{r.partial && <span className="small"> (to {dayLabel(r.actuals_to)})</span>}</td>
                  <td>{pct1(r.predicted_pct)}</td>
                  <td>{pct1(r.actual_pct)}</td>
                  <td>{r.partial ? "not final" : miss(r.gap_pts)}</td>
                  <td>{r.variant ? `${pct1(r.variant.predicted_pct)}${r.partial ? "" : `, ${miss(r.variant.gap_pts)}`}` : "–"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <h2 className="subhead">{monthLabel(month + "-01")}</h2>
      <p className="why">
        Scored as of {dayLabel(b.as_of_date)}, the month looked <b>{pct1(b.predicted_pct)}</b> buildable. The factory
        {b.partial ? ` had built ${pct1(b.actual_pct)} by ${dayLabel(b.actuals_to)}` : ` actually built ${pct1(b.actual_pct)}`}{" "}
        ({n0(b.built_qty)} of {n0(b.planned_qty)} units).
        {!b.partial && <> The score was {miss(b.gap_pts)}.</>}
      </p>
      {b.note && <p className="small">{b.note}</p>}

      <PredActualChart days={b.by_day} />
      {b.by_day.filter((d: any) => d.predicted_pct <= 1).length >= b.by_day.length / 2 && (
        <p className="small">
          The orange line drops to zero once a part that most builds share runs out: the earliest builds use it up,
          so the score expects nothing after them. See the first part below.
        </p>
      )}

      <div className="panel">
        <h3>What held it back</h3>
        <ul className="plain">
          {b.top_parts.map((p: any) => (
            <li key={p.rm_code}>
              <span className="mono">{p.rm_code}</span>: blocks {n0(p.builds_blocked)} builds
              {p.points_if_fixed != null && (p.points_if_fixed > 0
                ? <>, worth +{p.points_if_fixed.toFixed(1)} points if supplied</>
                : <>, no gain on its own while other parts hold the same builds</>)}. {p.reason}.
            </li>
          ))}
        </ul>
        {b.predicted_if_top_fixed != null && !b.partial && (
          <p className="why">Supplying the top part alone would have predicted {pct1(b.predicted_if_top_fixed)}.</p>
        )}
      </div>

      {b.variant && (
        <div className="panel">
          <h3>An experiment, not a fix</h3>
          <p className="why">
            {b.variant.parts.length} parts are stocked but have never appeared on a purchase order, and their stock
            moves between counts with no receipts. If they are treated as always available, {monthLabel(month + "-01").split(" ")[0]} is
            predicted at {pct1(b.variant.predicted_pct)}
            {!b.partial && <> ({miss(b.variant.gap_pts)})</>}.
          </p>
          <p className="small mono">{b.variant.parts.join(", ")}</p>
          <p className="why">{verdict} It needs a better reason than "it improves one month" before it goes into the score.</p>
        </div>
      )}

      <div className="panel">
        <h3>Limits of this test</h3>
        <ul className="plain">
          <li>
            Using today's PO figures instead of those known at the time would have changed this month's score by{" "}
            {b.leak_effect_pts.toFixed(1)} points, which is why the back-test rebuilds the data as it stood then.
          </li>
          {b.limits.map((l: string) => <li key={l}>{l}</li>)}
        </ul>
      </div>
    </section>
  );
}
