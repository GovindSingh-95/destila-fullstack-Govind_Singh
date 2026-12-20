import { useEffect, useMemo, useState } from "react";
import { inbox } from "../lib/api";
import { downloadCsv } from "../lib/csv";
import { dayLabel, inr, n0 } from "../lib/format";

type SortKey = "severity" | "days_in_stage" | "value_at_risk";
const SEV_RANK: Record<string, number> = { Critical: 0, Warning: 1, Watch: 2 };

export default function ValueChainInbox({ setPage }: { setPage: (p: string) => void }) {
  const [data, setData] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [stage, setStage] = useState("");
  const [severity, setSeverity] = useState("");
  const [owner, setOwner] = useState("");
  const [customer, setCustomer] = useState("");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: "value_at_risk", dir: -1 });
  const [limit, setLimit] = useState(100);

  useEffect(() => {
    inbox().then(setData).catch((e) => setErr(e.message));
  }, []);

  const rows: any[] = useMemo(() => {
    if (!data) return [];
    const needle = q.trim().toLowerCase();
    const list = (data.rows as any[]).filter(
      (r) =>
        (!stage || r.stage === stage) &&
        (!severity || r.severity === severity) &&
        (!owner || r.owner === owner) &&
        (!customer || r.customer === customer) &&
        (!needle ||
          [r.so_id, r.rm_code, r.rm_name, r.fg_name, r.vendor, r.po_id, r.customer]
            .some((v) => String(v ?? "").toLowerCase().includes(needle)))
    );
    const val = (r: any) => (sort.key === "severity" ? SEV_RANK[r.severity] ?? 9 : r[sort.key] ?? 0);
    return list.sort((a, b) => (val(a) - val(b)) * sort.dir);
  }, [data, stage, severity, owner, customer, q, sort]);

  if (err) return <section className="page"><p className="state">Could not load the inbox ({err}).</p></section>;
  if (!data) return <section className="page"><p className="state">Loading the inbox…</p></section>;

  const total = data.totals.value_at_risk as number;
  // The pack repeats a build's value on every short-part row, so count each build once.
  const buildMax = new Map<string, number>();
  rows.forEach((r) => {
    const k = `${r.so_id}|${r.fg_code}|${r.build_date}`;
    buildMax.set(k, Math.max(buildMax.get(k) ?? 0, r.value_at_risk ?? 0));
  });
  const shownValue = Array.from(buildMax.values()).reduce((a, v) => a + v, 0);
  const filtered = stage || severity || owner || customer || q;
  const clear = () => { setStage(""); setSeverity(""); setOwner(""); setCustomer(""); setQ(""); };
  const sortBy = (key: SortKey) => setSort((s) => ({ key, dir: s.key === key ? (s.dir === 1 ? -1 : 1) : -1 }));
  const arrow = (key: SortKey) => (sort.key === key ? (sort.dir === 1 ? " ▲" : " ▼") : "");
  const select = (label: string, value: string, set: (v: string) => void, facet: any[]) => (
    <label className="filter">
      <span>{label}</span>
      <select className="input" value={value} onChange={(e) => set(e.target.value)}>
        <option value="">All</option>
        {facet.map((f) => <option key={f.value} value={f.value}>{f.value} ({f.count})</option>)}
      </select>
    </label>
  );
  const rec = data.reconcile;

  return (
    <section className="page">
      <h1 className="pagehead">Value Chain Inbox</h1>
      <p className="sub">
        {n0(data.totals.rows)} open problems across {n0(data.totals.builds)} builds and {n0(data.totals.parts)} parts,{" "}
        {inr(total)} of product at risk. A build with several short parts has several rows but is counted once.
        Pick a stage to see who is holding things up.
      </p>

      <div className="stagebar" role="group" aria-label="Filter by stage">
        {data.facets.stage.map((f: any) => (
          <button key={f.value} className={"stagecell" + (stage === f.value ? " on" : "")}
            style={{ flexGrow: Math.max(f.value_at_risk, total * 0.06) }}
            aria-pressed={stage === f.value} onClick={() => setStage(stage === f.value ? "" : f.value)}>
            <b>{f.value}</b>
            <span>{n0(f.count)} rows, {inr(f.value_at_risk)}</span>
          </button>
        ))}
      </div>

      <div className="filters">
        {select("Severity", severity, setSeverity, data.facets.severity)}
        {select("Owner", owner, setOwner, data.facets.owner)}
        {select("Customer", customer, setCustomer, data.facets.customer)}
        <label className="filter grow">
          <span>Search</span>
          <input className="input" placeholder="Order, part, product, supplier or PO" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
      </div>

      <div className="resultbar">
        <p>
          <b>{n0(rows.length)}</b> {rows.length === 1 ? "row" : "rows"}, {n0(buildMax.size)} builds, {inr(shownValue)} at risk
          {filtered && <> · <button className="linklike inline" onClick={clear}>Clear filters</button></>}
        </p>
        <button className="btn ghost sm" disabled={!rows.length}
          onClick={() => downloadCsv("value-chain-inbox.csv", rows, [
            ["severity", "Severity"], ["customer", "Customer"], ["so_id", "Order"], ["so_due_date", "Order due"],
            ["fg_name", "Product"], ["build_date", "Build date"], ["rm_code", "Part"], ["rm_name", "Part name"],
            ["qty_needed", "Needed"], ["qty_usable", "Usable"], ["stage", "Stage"], ["owner", "Owner"],
            ["days_in_stage", "Days in stage"], ["root_cause", "Root cause"], ["vendor", "Supplier"],
            ["po_id", "PO"], ["value_at_risk", "Build value (repeats per part)"],
          ])}>
          Download CSV
        </button>
      </div>

      <div className="tablewrap">
        <table className="table inbox">
          <thead>
            <tr>
              <th><button className="th" onClick={() => sortBy("severity")}>Severity{arrow("severity")}</button></th>
              <th>Order</th><th>Product</th><th>Part</th><th>Stage</th><th>Owner</th>
              <th><button className="th" onClick={() => sortBy("days_in_stage")}>Days{arrow("days_in_stage")}</button></th>
              <th>Supplier</th>
              <th className="r"><button className="th" onClick={() => sortBy("value_at_risk")}title="Value of the build this row belongs to; rows for the same build repeat it">Build value{arrow("value_at_risk")}</button></th>
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, limit).map((r, i) => (
              <tr key={`${r.so_id}-${r.rm_code}-${i}`}>
                <td><span className={`badge ${String(r.severity).toLowerCase()}`}>{r.severity}</span></td>
                <td><span className="mono">{r.so_id}</span><br /><span className="small">{r.customer}</span></td>
                <td>{r.fg_name}<br /><span className="small">builds {r.build_date ? dayLabel(r.build_date) : "–"}</span></td>
                <td>{r.rm_name}<br /><span className="small mono">{r.rm_code}</span> <span className="small">has {n0(r.qty_usable)} of {n0(r.qty_needed)}</span></td>
                <td>{r.stage}<br /><span className="small">{r.root_cause}</span></td>
                <td>{r.owner}</td>
                <td>{n0(r.days_in_stage)}</td>
                <td>{r.vendor ?? "–"}<br /><span className="small mono">{r.po_id ?? ""}</span></td>
                <td className="r">{inr(r.value_at_risk)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > limit && (
        <p><button className="btn ghost sm" onClick={() => setLimit(limit + 100)}>Show 100 more ({n0(rows.length - limit)} left)</button></p>
      )}
      {rows.length === 0 && <p className="state">No rows match these filters.</p>}

      {rec && (
        <div className="panel">
          <h3>How this compares with the readiness score</h3>
          <p className="why">
            This list covers {n0(rec.inbox_parts)} parts on builds from {dayLabel(rec.inbox_build_dates[0])} to{" "}
            {dayLabel(rec.inbox_build_dates[1])}, with {inr(rec.inbox_value_at_risk)} of product at risk (each build counted once). For December, the score
            engine flags {n0(rec.engine_parts)} parts and {inr(rec.engine_value_at_risk)}, after crediting expected
            deliveries and sharing stock between builds first-come, first-served. The two are not expected to match
            one for one.
          </p>
          <p className="why">
            {rec.in_both.length > 0 && <>Both flag <span className="mono">{rec.in_both.join(", ")}</span>. </>}
            {rec.only_engine.length > 0 && (
              <>Only the score flags <span className="mono">{rec.only_engine.join(", ")}</span>; the inbox does not
              list it at all. See the part's purchase history in the <button className="linklike inline" onClick={() => setPage("backtest")}>back-test</button>.</>
            )}
          </p>
        </div>
      )}
    </section>
  );
}
