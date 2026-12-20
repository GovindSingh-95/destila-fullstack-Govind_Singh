import { dayLabel, n0, weekdayLetter } from "../lib/format";

type Cell = {
  built: number;
  now: number;
  exp: number;
  short: number;
  total: number;
  ids: string[];
};

const empty = (): Cell => ({ built: 0, now: 0, exp: 0, short: 0, total: 0, ids: [] });

export type CellKey = { fg: string; date: string } | null;

/** Production board: a row per product, a column per build day. Each square is
 *  stacked built / ready / expected / short, so the weakest days stand out. */
export default function Board({
  builds,
  asOf,
  focusIds,
  selected,
  onSelect,
}: {
  builds: any[];
  asOf: string;
  focusIds: Set<string> | null;
  selected: CellKey;
  onSelect: (k: CellKey) => void;
}) {
  const dates = Array.from(new Set(builds.map((b) => b.build_date))).sort();
  const products = new Map<string, { name: string; category: string }>();
  const cells = new Map<string, Cell>();
  for (const b of builds) {
    products.set(b.fg_code, { name: b.product_name || b.fg_code, category: b.category || "Other" });
    const key = b.fg_code + "|" + b.build_date;
    const c = cells.get(key) ?? empty();
    const rem = b.planned_qty ?? 0;
    const ready = (b.readiness ?? 0) * rem;
    const now = Math.min(b.readiness_now ?? 0, b.readiness ?? 0) * rem;
    c.built += b.built_qty ?? 0;
    c.now += now;
    c.exp += ready - now;
    c.short += rem - ready;
    c.total += b.original_qty ?? rem;
    c.ids.push(b.plan_line_id);
    cells.set(key, c);
  }
  const byCat = new Map<string, string[]>();
  Array.from(products.entries())
    .sort((a, b) => a[1].name.localeCompare(b[1].name))
    .forEach(([fg, p]) => byCat.set(p.category, [...(byCat.get(p.category) ?? []), fg]));
  const firstAfter = dates.find((x) => x > asOf);

  return (
    <div className="board-scroll">
      <div className="board" role="grid" aria-label="Readiness by product and build day">
        <div className="board-row board-head">
          <div className="board-label" />
          {dates.map((dt) => (
            <div key={dt} className={"board-day" + (dt === firstAfter ? " asof" : "")} title={dayLabel(dt)}>
              <b>{Number(dt.slice(8))}</b>
              <span>{weekdayLetter(dt)}</span>
            </div>
          ))}
        </div>
        {Array.from(byCat.entries()).map(([cat, fgs]) => (
          <div key={cat} className="board-group">
            <div className="board-cat">{cat}</div>
            {fgs.map((fg) => (
              <div key={fg} className="board-row" role="row">
                <div className="board-label" title={products.get(fg)!.name}>
                  {products.get(fg)!.name}
                </div>
                {dates.map((dt) => {
                  const c = cells.get(fg + "|" + dt);
                  const cls = "board-cell" + (dt === firstAfter ? " asof" : "");
                  if (!c) return <div key={dt} className={cls} />;
                  const hit = focusIds ? c.ids.some((i) => focusIds.has(i)) : false;
                  const sel = selected?.fg === fg && selected?.date === dt;
                  const h = (v: number) => `${(v / (c.total || 1)) * 100}%`;
                  return (
                    <div key={dt} className={cls}>
                      <button
                        className={"tile" + (sel ? " sel" : "") + (hit ? " hit" : "") + (focusIds && !hit ? " dim" : "")}
                        onClick={() => onSelect(sel ? null : { fg, date: dt })}
                        aria-pressed={sel}
                        aria-label={`${products.get(fg)!.name}, ${dayLabel(dt)}: ${n0(c.total)} planned, ${n0(c.built)} built, ${n0(c.now)} ready, ${n0(c.exp)} expected from suppliers, ${n0(c.short)} short`}
                      >
                        <i className="seg built" style={{ height: h(c.built) }} />
                        <i className="seg now" style={{ height: h(c.now) }} />
                        <i className="seg exp" style={{ height: h(c.exp) }} />
                        <i className="seg short" style={{ height: h(c.short) }} />
                      </button>
                    </div>
                  );
                })}
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}
