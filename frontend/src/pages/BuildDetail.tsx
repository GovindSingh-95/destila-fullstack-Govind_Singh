import { useState } from "react";
import PartDrill from "../components/PartDrill";
import { dayLabel, inr, n0, pct1 } from "../lib/format";

export default function BuildDetail({
  build,
  asOf,
  setPage,
  setSelectedBuild,
}: {
  build: any;
  asOf: string;
  setPage: (p: string) => void;
  setSelectedBuild: (b: any) => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const back = () => {
    setSelectedBuild(null);
    setPage("dashboard");
  };
  const parts: any[] = [...(build.parts ?? [])].sort((a, b) => a.readiness - b.readiness);
  const done = build.planned_qty <= 0;

  return (
    <section className="page">
      <button className="linklike inline" onClick={back}>Back to the month</button>
      <h1 className="pagehead">{build.product_name || build.fg_code}</h1>
      <p className="sub">
        Order <span className="mono">{build.so_id}</span>, build day {dayLabel(build.build_date)}.{" "}
        {done
          ? `All ${n0(build.original_qty)} units are already built.`
          : `${n0(build.planned_qty)} of ${n0(build.original_qty)} units still to build${build.built_qty > 0 ? `, ${n0(build.built_qty)} done` : ""}. Parts cover ${pct1(build.readiness * 100)} of it.`}
      </p>

      {!done && build.bottleneck_part && (
        <div className="panel">
          <h3>Held up by <span className="mono">{build.bottleneck_part}</span></h3>
          <p className="why">
            {build.bottleneck_reason}. About {inr((build.value ?? 0) * (1 - build.readiness))} of this build is waiting on parts.
          </p>
        </div>
      )}

      {parts.length > 0 && (
        <div className="panel">
          <h3>Parts for the remaining units</h3>
          <ul className="parts">
            {parts.map((p) => (
              <li key={p.rm_code}>
                <button className="partrow" aria-expanded={open === p.rm_code}
                  onClick={() => setOpen(open === p.rm_code ? null : p.rm_code)}>
                  <span className="mono">{p.rm_code}</span>
                  <span className="need" aria-hidden="true">
                    <i className="seg now" style={{ width: `${Math.min(100, p.readiness * 100)}%` }} />
                    <i className="seg short" style={{ width: `${Math.max(0, 100 - p.readiness * 100)}%` }} />
                  </span>
                  <span>
                    gets {n0(p.allocated_qty)} of {n0(p.needed_qty)}
                    {p.deficit_qty > 0 ? `, short ${n0(p.deficit_qty)}` : ""}
                  </span>
                  <span className="more">{open === p.rm_code ? "Hide POs" : "Show POs"}</span>
                </button>
                {open === p.rm_code && <PartDrill rm={p.rm_code} asOf={asOf} />}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
