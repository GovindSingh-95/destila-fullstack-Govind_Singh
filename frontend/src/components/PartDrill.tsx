import { useEffect, useState } from "react";
import { partDetail } from "../lib/api";
import { dayLabel, n0, pct1 } from "../lib/format";

function Spark({ points }: { points: { date: string; qty: number }[] }) {
  if (points.length < 2) return null;
  const W = 260, H = 46;
  const lo = Math.min(...points.map((p) => p.qty)), hi = Math.max(...points.map((p) => p.qty));
  const span = hi - lo || 1;
  const xy = points.map((p, i) => `${(i / (points.length - 1)) * W},${H - 4 - ((p.qty - lo) / span) * (H - 8)}`);
  return (
    <svg className="spark" viewBox={`0 0 ${W} ${H}`} role="img"
      aria-label={`Stock by weekly count, from ${n0(points[0].qty)} to ${n0(points[points.length - 1].qty)}`}>
      <polyline points={xy.join(" ")} fill="none" stroke="var(--now)" strokeWidth="2" />
    </svg>
  );
}

/** Every PO line, receipt and stock count behind one part. */
export default function PartDrill({ rm, asOf }: { rm: string; asOf: string }) {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    partDetail(rm, asOf).then((x) => live && setD(x)).catch((e) => live && setErr(e.message));
    return () => { live = false; };
  }, [rm, asOf]);

  if (err) return <p className="why">Could not load this part ({err}).</p>;
  if (!d) return <p className="state small">Loading…</p>;

  return (
    <div className="drill">
      {d.note && <p className="why">{d.note}</p>}
      <div className="drill-top">
        <div>
          <p className="small">Weekly stock count</p>
          <Spark points={d.stock_history} />
          <p className="small">
            {d.stock_now != null ? `${n0(d.stock_now)} in stock at the last count.` : "No stock counts."}{" "}
            {d.open_po_qty > 0 ? `${n0(d.open_po_qty)} still due on open POs.` : ""}
          </p>
        </div>
        {d.vendors.length > 0 && (
          <ul className="vend">
            {d.vendors.map((v: any) => (
              <li key={v.vendor_id}>
                <b>{v.name ?? v.vendor_id}</b>
                <span>{v.po_lines} PO lines, on time {v.on_time_rate != null ? pct1(v.on_time_rate * 100) : "no record"}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
      {d.po_lines.length > 0 && (
        <div className="tablewrap">
          <table className="table">
            <thead>
              <tr><th>PO</th><th>Vendor</th><th>Buyer</th><th>Ordered</th><th>Received</th><th>Promised</th><th>Status</th></tr>
            </thead>
            <tbody>
              {d.po_lines.slice(0, 12).map((l: any, i: number) => (
                <tr key={l.po_id + i}>
                  <td className="mono">{l.po_id}</td>
                  <td>{l.vendor_name ?? l.vendor_id}</td>
                  <td>{l.buyer ?? "–"}</td>
                  <td>{n0(l.qty)}</td>
                  <td>{n0(l.qty_received)}</td>
                  <td>{l.promised_date ? dayLabel(l.promised_date) : "–"}</td>
                  <td>
                    {l.status !== "approved" ? l.status
                      : l.outstanding <= 0 ? "Received"
                      : l.overdue_days > 0 ? `${n0(l.outstanding)} overdue ${l.overdue_days}d`
                      : `${n0(l.outstanding)} due`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {d.po_lines.length > 12 && <p className="small">Showing 12 of {d.po_lines.length} PO lines.</p>}
    </div>
  );
}
