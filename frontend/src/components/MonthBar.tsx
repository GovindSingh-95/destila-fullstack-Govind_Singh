import { n0 } from "../lib/format";

type Parts = { built: number; now: number; exp: number; short: number };

/** The month's planned quantity split into built, ready now, expected and short. */
export default function MonthBar({ parts }: { parts: Parts }) {
  const total = parts.built + parts.now + parts.exp + parts.short || 1;
  const w = (v: number) => `${(v / total) * 100}%`;
  const items: [string, string, number][] = [
    ["built", "Already built", parts.built],
    ["now", "Ready: parts in stores", parts.now],
    ["exp", "Expected from suppliers", parts.exp],
    ["short", "Short", parts.short],
  ];
  return (
    <div className="monthbar">
      <div
        className="monthbar-track"
        role="img"
        aria-label={items.map(([, l, v]) => `${l}: ${n0(v)} units`).join(", ")}
      >
        {items.map(([k, , v]) => (
          <span key={k} className={`seg ${k}`} style={{ width: w(v) }} />
        ))}
      </div>
      <dl className="monthbar-key">
        {items.map(([k, label, v]) => (
          <div key={k}>
            <dt>
              <i className={`sw ${k}`} />
              {label}
            </dt>
            <dd>{n0(v)} units</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
