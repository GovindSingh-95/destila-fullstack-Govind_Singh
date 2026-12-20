import { useEffect, useState } from "react";
import { sensitivity, whatIf } from "../lib/api";
import { n0, pct1 } from "../lib/format";

type Scenario =
  | { kind: "stock"; rm: string; qty: number }
  | { kind: "vendor"; vendor: string; pct: number }
  | { kind: "scale"; pct: number };

const describe = (s: Scenario) =>
  s.kind === "stock" ? `Add ${n0(s.qty)} of ${s.rm}`
  : s.kind === "vendor" ? `Vendor ${s.vendor} delivers on time ${s.pct}% of the time`
  : `Every vendor delivers ${s.pct}% as reliably as their record`;

export default function WhatIf({ asOf, groups, setPage }: { asOf: string; groups: any[]; setPage: (p: string) => void }) {
  const [list, setList] = useState<Scenario[]>([]);
  const [results, setResults] = useState<any[] | null>(null);
  const [sens, setSens] = useState<any>(null);
  const [kind, setKind] = useState<Scenario["kind"]>("stock");
  const [rm, setRm] = useState("");
  const [qty, setQty] = useState("");
  const [vendor, setVendor] = useState("");
  const [pct, setPct] = useState("100");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    sensitivity(asOf).then((x) => live && setSens(x)).catch(() => live && setSens(null));
    return () => { live = false; };
  }, [asOf]);

  const vendors = Array.from(new Set(groups.map((g) => g.vendor_id).filter(Boolean))) as string[];
  const add = (s: Scenario) => { setList((l) => (l.length < 5 ? [...l, s] : l)); setResults(null); };
  const addForm = () => {
    if (kind === "stock" && rm.trim() && Number(qty) > 0) add({ kind, rm: rm.trim(), qty: Number(qty) });
    else if (kind === "vendor" && vendor.trim() && pct !== "") add({ kind, vendor: vendor.trim(), pct: Number(pct) });
    else if (kind === "scale" && pct !== "") add({ kind, pct: Number(pct) });
  };

  const run = async () => {
    setBusy(true);
    setErr(null);
    try {
      const out = await Promise.all(
        list.map((s) =>
          whatIf({
            as_of_date: asOf,
            period_month: asOf.slice(0, 7),
            extra_stock: s.kind === "stock" ? { [s.rm]: s.qty } : {},
            vendor_reliability: s.kind === "vendor" ? { [s.vendor]: s.pct / 100 } : {},
            reliability_scale: s.kind === "scale" ? s.pct / 100 : 1,
          })
        )
      );
      setResults(out);
    } catch (e: any) {
      setErr(e.message || "Could not run the scenarios");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="page">
      <h1 className="pagehead">What-if</h1>
      <p className="sub">
        Try a few changes and compare them side by side. Each scenario is scored on its own against today's score.
      </p>

      {sens && (
        <div className="panel">
          <h3>How much does the score depend on suppliers?</h3>
          <ul className="sens">
            {sens.scenarios.map((s: any) => (
              <li key={s.label}>
                <span>{s.label}</span>
                <span className="sensbar"><i style={{ width: `${s.score_percent}%` }} /></span>
                <b>{pct1(s.score_percent)}</b>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="panel">
        <h3>Scenarios</h3>
        {groups.length > 0 && (
          <p className="why">
            Quick add:{" "}
            {groups.slice(0, 4).map((g) => (
              <button key={g.rm_code} className="chip" onClick={() => add({ kind: "stock", rm: g.rm_code, qty: Math.ceil(g.deficit_qty) })}>
                supply {g.rm_code}
              </button>
            ))}
          </p>
        )}
        <div className="scenform">
          <label className="filter">
            <span>Change</span>
            <select className="input" value={kind} onChange={(e) => setKind(e.target.value as Scenario["kind"])}>
              <option value="stock">Add stock for a part</option>
              <option value="vendor">Set one vendor's on-time rate</option>
              <option value="scale">Scale every vendor's on-time rate</option>
            </select>
          </label>
          {kind === "stock" && (
            <>
              <label className="filter"><span>Part code</span>
                <input className="input" list="parts" placeholder="RM-…" value={rm} onChange={(e) => setRm(e.target.value)} />
                <datalist id="parts">{groups.map((g) => <option key={g.rm_code} value={g.rm_code} />)}</datalist>
              </label>
              <label className="filter"><span>Extra units</span>
                <input className="input" type="number" min={0} value={qty} onChange={(e) => setQty(e.target.value)} /></label>
            </>
          )}
          {kind === "vendor" && (
            <>
              <label className="filter"><span>Vendor ID</span>
                <input className="input" list="vendors" placeholder="V03" value={vendor} onChange={(e) => setVendor(e.target.value)} />
                <datalist id="vendors">{vendors.map((v) => <option key={v} value={v} />)}</datalist>
              </label>
              <label className="filter"><span>On time, %</span>
                <input className="input" type="number" min={0} max={100} value={pct} onChange={(e) => setPct(e.target.value)} /></label>
            </>
          )}
          {kind === "scale" && (
            <label className="filter"><span>Percent of their record</span>
              <input className="input" type="number" min={0} max={1000} value={pct} onChange={(e) => setPct(e.target.value)} /></label>
          )}
          <button className="btn ghost" onClick={addForm}>Add</button>
        </div>

        {list.length > 0 && (
          <ul className="scenlist">
            {list.map((s, i) => (
              <li key={i}>
                <span>{describe(s)}</span>
                <button className="linklike inline" onClick={() => { setList(list.filter((_, j) => j !== i)); setResults(null); }}>Remove</button>
              </li>
            ))}
          </ul>
        )}
        <div className="actions">
          <button className="btn" onClick={run} disabled={busy || list.length === 0}>{busy ? "Scoring…" : "Compare scenarios"}</button>
        </div>
        {err && <p className="why" role="alert">{err}</p>}
      </div>

      {results && (
        <div className="tablewrap">
          <table className="table">
            <thead><tr><th>Scenario</th><th className="r">Score</th><th className="r">Change</th></tr></thead>
            <tbody>
              <tr><td>Today's score</td><td className="r">{pct1(results[0].base_score)}</td><td className="r">–</td></tr>
              {results.map((r, i) => (
                <tr key={i}>
                  <td>{describe(list[i])}</td>
                  <td className="r">{pct1(r.whatif_score)}</td>
                  <td className="r"><b>{r.delta_points > 0 ? "+" : ""}{r.delta_points.toFixed(1)} pts</b></td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="small">A change of 0 means that part or vendor is not what is limiting the score right now.</p>
        </div>
      )}
      <p><button className="btn ghost" onClick={() => setPage("dashboard")}>Back to the month</button></p>
    </section>
  );
}
