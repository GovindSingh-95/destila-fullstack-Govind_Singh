import { useState } from "react";
import Board, { CellKey } from "../components/Board";
import MonthBar from "../components/MonthBar";
import { dayLabel, inr, monthLabel, n0, pct1, weekdayName } from "../lib/format";

export default function Dashboard({
  data,
  loading,
  focusPart,
  setFocusPart,
  setPage,
  setSelectedBuild,
  sens,
}: {
  sens: any;
  data: any;
  loading: boolean;
  focusPart: string | null;
  setFocusPart: (p: string | null) => void;
  setPage: (p: string) => void;
  setSelectedBuild: (b: any) => void;
}) {
  const [sel, setSel] = useState<CellKey>(null);

  if (!data) {
    return (
      <section className="page">
        <p className="state">{loading ? "Working out the score…" : "No score yet. Press Refresh."}</p>
      </section>
    );
  }
  if (data.message) {
    return (
      <section className="page">
        <p className="state">{data.message}</p>
      </section>
    );
  }

  const days: any[] = data.by_day ?? [];
  const sum = (k: string) => days.reduce((a, d) => a + (d[k] ?? 0), 0);
  const parts = {
    built: sum("built_qty"),
    now: sum("ready_now_qty"),
    exp: sum("expected_qty"),
    short: sum("short_qty"),
  };
  const groups: any[] = data.chase_groups ?? [];
  const top = groups[0];
  const month = data.period_month ? monthLabel(data.period_month + "-01").split(" ")[0] : "The";
  const score = data.overall_score_percent as number;
  const focus = focusPart ? groups.find((g) => g.rm_code === focusPart) : null;
  const focusIds = focus ? new Set<string>(focus.build_ids) : null;
  const picked = sel
    ? (data.builds as any[]).filter((b) => b.fg_code === sel.fg && b.build_date === sel.date)
    : [];

  return (
    <section className={"page" + (loading ? " busy" : "")}>
      <div className="hero">
        <div className="hero-main">
          <div className="headline">
            <span className="big">{pct1(score)}</span>
            <h1>of {month}’s plan can be built on time</h1>
          </div>
          <MonthBar parts={parts} />
          <p className="note">
            {pct1(data.confirmed_score_percent)} is covered by stock and receipts already booked in. The
            rest counts on supplier deliveries, discounted by each vendor’s on-time record.{" "}
            {sens && (
              <>
                {" "}Allowing for suppliers, it could be as low as {pct1(sens.scenarios[0].score_percent)} (no promised
                delivery arrives) or as high as {pct1(sens.scenarios[sens.scenarios.length - 1].score_percent)} (every
                vendor on time).{" "}
              </>
            )}
            {n0(data.built_qty)} of {n0(data.total_planned_qty)} units are already built.{" "}
            {data.stock_snapshot_date
              ? `Stock was last counted on ${dayLabel(data.stock_snapshot_date)}${
                  data.stock_age_days > 0 ? `, ${data.stock_age_days} ${data.stock_age_days === 1 ? "day" : "days"} ago` : ""
                }.`
              : "There is no stock count on or before this date, so nothing counts as in stock."}
          </p>
        </div>

        <aside className="first" aria-label="What to chase first">
          {top ? (
            <>
              <h2>Chase {top.rm_code} first</h2>
              {top.points_if_fixed != null && (
                <p className="lift">
                  <b>+{top.points_if_fixed.toFixed(1)} points</b> if it is fixed: {pct1(score)} to{" "}
                  {pct1(score + top.points_if_fixed)}
                </p>
              )}
              <p className="why">{top.reason}.</p>
              <dl className="facts">
                <div><dt>Holds back</dt><dd>{n0(top.builds_blocked)} builds, {inr(top.value_at_stake)} of product</dd></div>
                <div><dt>Stock</dt><dd>has {n0(top.available_qty)}; open builds need {n0(top.needed_qty)}</dd></div>
                <div><dt>First needed</dt><dd>{weekdayName(top.first_build)} {dayLabel(top.first_build)}{top.first_build < data.as_of_date ? ", overdue" : ""}</dd></div>
                <div><dt>Owner</dt><dd>{top.owner}</dd></div>
              </dl>
              <p className="step">{top.suggested_action}.</p>
              <div className="actions">
                <button className="btn" onClick={() => setFocusPart(focusPart === top.rm_code ? null : top.rm_code)}>
                  {focusPart === top.rm_code ? "Clear highlight" : "Show on board"}
                </button>
                <button className="btn ghost" onClick={() => setPage("chase")}>
                  All {groups.length} actions
                </button>
              </div>
              {groups.length > 1 && (
                <ul className="next">
                  {groups.slice(1, 4).map((g) => (
                    <li key={g.rm_code}>
                      <button className="linklike" onClick={() => setFocusPart(g.rm_code)}>
                        <span className="mono">{g.rm_code}</span>
                        <span>{g.points_if_fixed ? `+${g.points_if_fixed.toFixed(1)} pts` : inr(g.value_at_stake)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </>
          ) : (
            <>
              <h2>Nothing to chase</h2>
              <p className="why">Every open build has the parts it needs.</p>
            </>
          )}
        </aside>
      </div>

      <div className="board-head-row">
        <div>
          <h2>Build days</h2>
          <p className="sub">
            One square per product per build day. Taller orange means more units short.
            {focus && (
              <>
                {" "}Highlighting builds held up by <b className="mono">{focus.rm_code}</b>.{" "}
                <button className="linklike inline" onClick={() => setFocusPart(null)}>Clear</button>
              </>
            )}
          </p>
        </div>
        <ul className="legend">
          <li><i className="sw built" />Built</li>
          <li><i className="sw now" />Ready</li>
          <li><i className="sw exp" />Expected</li>
          <li><i className="sw short" />Short</li>
        </ul>
      </div>

      <Board builds={data.builds ?? []} asOf={data.as_of_date} focusIds={focusIds} selected={sel} onSelect={setSel} />
      <p className="board-note">The heavy line marks the as-of date; days before it show what is still unbuilt.</p>

      {sel && (
        <div className="panel" aria-live="polite">
          <h3>
            {picked[0]?.product_name ?? sel.fg}, {dayLabel(sel.date)}
          </h3>
          <ul className="buildlist">
            {picked.map((b) => (
              <li key={b.plan_line_id}>
                <button
                  className="buildrow"
                  onClick={() => {
                    setSelectedBuild(b);
                    setPage("detail");
                  }}
                >
                  <span className="mono">{b.so_id}</span>
                  <span>
                    {b.planned_qty > 0 ? `${n0(b.planned_qty)} to build` : "fully built"}
                    {b.built_qty > 0 && b.planned_qty > 0 ? `, ${n0(b.built_qty)} done` : ""}
                  </span>
                  <span className="mini">
                    <i className="seg now" style={{ width: `${Math.min(b.readiness_now, b.readiness) * 100}%` }} />
                    <i className="seg exp" style={{ width: `${(b.readiness - Math.min(b.readiness_now, b.readiness)) * 100}%` }} />
                  </span>
                  <span className="why">
                    {b.planned_qty <= 0
                      ? "Done"
                      : b.readiness >= 1
                        ? "Covered"
                        : `Held up by ${b.bottleneck_part ?? b.bottleneck_reason}`}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
