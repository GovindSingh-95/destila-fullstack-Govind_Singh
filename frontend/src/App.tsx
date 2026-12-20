import { useCallback, useEffect, useRef, useState } from "react";
import { health, score, sensitivity } from "./lib/api";
import AsOfSlider from "./components/AsOfSlider";
import ChaseList from "./components/ChaseList";
import Backtest from "./pages/Backtest";
import BuildDetail from "./pages/BuildDetail";
import Dashboard from "./pages/Dashboard";
import DataQuality from "./pages/DataQuality";
import ValueChainInbox from "./pages/ValueChainInbox";
import WhatIf from "./pages/WhatIf";

type Page = "dashboard" | "chase" | "whatif" | "backtest" | "quality" | "inbox" | "detail";

const TABS: [Page, string][] = [
  ["dashboard", "Month"],
  ["chase", "Chase list"],
  ["whatif", "What-if"],
  ["backtest", "Back-test"],
  ["quality", "Data checks"],
  ["inbox", "Inbox"],
];

export default function App() {
  const [page, setPage] = useState<Page>("dashboard");
  const [asOf, setAsOf] = useState<string>("2026-12-15");
  const [data, setData] = useState<any>(null);
  const [sens, setSens] = useState<any>(null);
  const [selectedBuild, setSelectedBuild] = useState<any>(null);
  const [focusPart, setFocusPart] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const latest = useRef(0);

  const nav = (p: string) => setPage(p as Page);

  const load = useCallback(async () => {
    const ticket = ++latest.current;
    setLoading(true);
    setErr(null);
    try {
      const d = await score({ as_of_date: asOf, period_month: asOf.slice(0, 7) });
      if (ticket !== latest.current) return; // a newer request replaced this one
      setData(d);
      setFocusPart(null);
      setSens(null);
      sensitivity(asOf).then((x) => ticket === latest.current && setSens(x)).catch(() => null);
    } catch (e: any) {
      if (ticket === latest.current) setErr(e.message || "Failed to load score");
    } finally {
      if (ticket === latest.current) setLoading(false);
    }
  }, [asOf]);

  useEffect(() => {
    health().catch(() => null);
    load();
  }, [load]);

  const current: Page = page === "detail" ? "dashboard" : page;

  return (
    <div className="app">
      <nav className="top">
        <div className="wrap">
          <span className="brand">Destila <span>plan readiness</span></span>
          <div className="tabs">
            {TABS.map(([id, label]) => (
              <button key={id} className={"tab" + (current === id ? " on" : "")} onClick={() => nav(id)}>
                {label}
              </button>
            ))}
          </div>
          <div className="asof-pick">
            <label htmlFor="asof">As of</label>
            <input id="asof" className="input" type="date" value={asOf} onChange={(e) => e.target.value && setAsOf(e.target.value)} />
            <button className="btn ghost sm" onClick={load}>Refresh</button>
          </div>
        </div>
      </nav>

      <main className="wrap">
        {err && (
          <div className="error" role="alert">
            <p>{err}</p>
            <button className="btn sm" onClick={load}>Retry</button>
          </div>
        )}
        {page === "dashboard" && <AsOfSlider asOf={asOf} setAsOf={setAsOf} />}
        {page === "dashboard" && (
          <Dashboard
            data={data}
            sens={sens}
            loading={loading}
            focusPart={focusPart}
            setFocusPart={setFocusPart}
            setPage={nav}
            setSelectedBuild={setSelectedBuild}
          />
        )}
        {page === "chase" && (
          <ChaseList data={data} loading={loading} setPage={nav} setFocusPart={setFocusPart} />
        )}
        {page === "whatif" && <WhatIf asOf={asOf} groups={data?.chase_groups ?? []} setPage={nav} />}
        {page === "backtest" && <Backtest />}
        {page === "quality" && <DataQuality asOf={asOf} />}
        {page === "inbox" && <ValueChainInbox setPage={nav} />}
        {page === "detail" && selectedBuild && (
          <BuildDetail build={selectedBuild} asOf={asOf} setPage={nav} setSelectedBuild={setSelectedBuild} />
        )}
      </main>
      <footer className="wrap">Invented factory data for the Destila take-home. Do not publish.</footer>
    </div>
  );
}
