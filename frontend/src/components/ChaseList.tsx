import { downloadCsv } from "../lib/csv";
import { dayLabel, inr, n0 } from "../lib/format";

export default function ChaseList({
  data,
  loading,
  setPage,
  setFocusPart,
}: {
  data: any;
  loading: boolean;
  setPage: (p: string) => void;
  setFocusPart: (p: string | null) => void;
}) {
  const groups: any[] = data?.chase_groups ?? [];
  if (!data) {
    return (
      <section className="page">
        <p className="state">{loading ? "Working out the chase list…" : "No score yet. Press Refresh."}</p>
      </section>
    );
  }
  const maxPts = Math.max(0.1, ...groups.map((g) => g.points_if_fixed ?? 0));

  return (
    <section className="page">
      <h1 className="pagehead">What to chase first</h1>
      <p className="sub">
        One action per part, ranked by how many points of the score it would win back. Points are
        measured by re-scoring the month with that part fully supplied.
      </p>
      {groups.length === 0 && <p className="state">Nothing is short.</p>}
      {groups.length > 0 && (
        <p>
          <button className="btn ghost sm" onClick={() => downloadCsv(`chase-list-${data.as_of_date}.csv`, groups, [
            ["rm_code", "Part"], ["points_if_fixed", "Points gained if fixed"], ["builds_blocked", "Builds held up"],
            ["value_at_stake", "Value at stake"], ["needed_qty", "Needed"], ["available_qty", "Available"],
            ["first_build", "First build"], ["owner", "Owner"], ["vendor_id", "Vendor"], ["po_id", "PO"],
            ["promised_date", "Promised"], ["reason", "Why"], ["suggested_action", "Next step"],
          ])}>Download CSV for buyers</button>
        </p>
      )}
      <ol className="chase">
        {groups.map((g, i) => (
          <li key={g.rm_code} className="chase-item">
            <div className="chase-rank">{i + 1}</div>
            <div className="chase-body">
              <div className="chase-top">
                <h2 className="mono">{g.rm_code}</h2>
                <span className={`badge ${String(g.severity).toLowerCase()}`}>
                  {g.urgency_days === 0 ? "Needed now" : `Needed in ${g.urgency_days} days`}
                </span>
              </div>
              <p className="why">{g.reason}.</p>
              <p className="meta">
                Holds back {n0(g.builds_blocked)} builds ({g.products.slice(0, 2).join(", ")}
                {g.products.length > 2 ? ` and ${g.products.length - 2} more` : ""}), {inr(g.value_at_stake)} of
                product. Has {n0(g.available_qty)}; open builds this month need {n0(g.needed_qty)}. First needed {dayLabel(g.first_build)}{g.first_build < data.as_of_date ? " (overdue)" : ""}.
              </p>
              {g.points_if_fixed === 0 && (
                <p className="meta">
                  Supplying this alone changes nothing yet: other parts hold up the same builds. It matters once
                  those are fixed.
                </p>
              )}
              <p className="meta">
                <b>{g.owner}</b>
                {g.vendor_id ? `, vendor ${g.vendor_id}` : ""}
                {g.po_id ? `, ${g.po_id} promised ${g.promised_date ? dayLabel(g.promised_date) : "no date"}` : ""}.{" "}
                {g.suggested_action}.
              </p>
              <button
                className="linklike inline"
                onClick={() => {
                  setFocusPart(g.rm_code);
                  setPage("dashboard");
                }}
              >
                Show these builds on the board
              </button>
            </div>
            <div className="chase-gain">
              {g.points_if_fixed != null ? (
                g.points_if_fixed > 0 ? (
                  <>
                    <b>+{g.points_if_fixed.toFixed(1)}</b>
                    <span>points</span>
                    <i style={{ width: `${(g.points_if_fixed / maxPts) * 100}%` }} />
                  </>
                ) : (
                  <span>no gain alone</span>
                )
              ) : (
                <span>not scored</span>
              )}
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}
