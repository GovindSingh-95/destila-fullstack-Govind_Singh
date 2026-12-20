import { useEffect, useState } from "react";
import { dataQuality } from "../lib/api";
import { n0 } from "../lib/format";

export default function DataQuality({ asOf }: { asOf: string }) {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    dataQuality(asOf).then((x) => live && setD(x)).catch((e) => live && setErr(e.message));
    return () => { live = false; };
  }, [asOf]);

  if (err) return <section className="page"><p className="state">Could not load the data checks ({err}).</p></section>;
  if (!d) return <section className="page"><p className="state">Checking the data…</p></section>;

  return (
    <section className="page">
      <h1 className="pagehead">Data checks</h1>
      <p className="sub">
        What is odd in the factory extract, and exactly what the score does about each. Nothing is dropped or
        guessed without appearing here.
      </p>
      <ol className="checks">
        {d.checks.map((c: any) => (
          <li key={c.id} className="check">
            <div className={"check-count" + (c.count === 0 ? " zero" : "")}>{n0(c.count)}</div>
            <div>
              <h2>{c.title}</h2>
              <p className="small">{c.where}</p>
              <p className="why"><b>What the score does:</b> {c.handling}</p>
              {c.effect && <p className="why"><b>Effect:</b> {c.effect}</p>}
            </div>
          </li>
        ))}
      </ol>

      <h2 className="subhead">What was loaded</h2>
      <div className="tablewrap">
        <table className="table">
          <thead><tr><th>Table</th><th>Rows in file</th><th>Rows loaded</th><th>Duplicates dropped</th><th>Columns with blanks</th></tr></thead>
          <tbody>
            {d.tables.map((t: any) => (
              <tr key={t.table}>
                <td className="mono">{t.table}</td>
                <td>{n0(t.rows_in_file)}</td>
                <td>{n0(t.rows_loaded)}</td>
                <td>{t.duplicates_dropped ? n0(t.duplicates_dropped) : "–"}</td>
                <td className="small">
                  {Object.entries(t.nulls).map(([k, v]) => `${k} (${v})`).join(", ") || "–"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
