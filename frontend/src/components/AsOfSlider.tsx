import { useEffect, useRef, useState } from "react";
import { dayLabel } from "../lib/format";

const MIN = "2026-10-05"; // first stock count
const MAX = "2026-12-31";
const DAY = 86_400_000;
const toIdx = (iso: string) => Math.round((Date.parse(iso) - Date.parse(MIN)) / DAY);
const toIso = (i: number) => new Date(Date.parse(MIN) + i * DAY).toISOString().slice(0, 10);
const LAST = toIdx(MAX);

/** Drag the as-of date. The score, board and chase list are recomputed from only what was known then. */
export default function AsOfSlider({ asOf, setAsOf }: { asOf: string; setAsOf: (d: string) => void }) {
  const [idx, setIdx] = useState(() => Math.min(LAST, Math.max(0, toIdx(asOf))));
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => {
    setIdx(Math.min(LAST, Math.max(0, toIdx(asOf))));
  }, [asOf]);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  const change = (i: number) => {
    setIdx(i);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setAsOf(toIso(i)), 300);
  };

  return (
    <div className="timeline">
      <label htmlFor="timeslider">Time travel</label>
      <input
        id="timeslider"
        type="range"
        min={0}
        max={LAST}
        value={idx}
        onChange={(e) => change(Number(e.target.value))}
        aria-valuetext={dayLabel(toIso(idx))}
      />
      <output htmlFor="timeslider">Scored as of {dayLabel(toIso(idx))}</output>
    </div>
  );
}
