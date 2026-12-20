"""Back-test: score a month using only what was known at its start, then compare
with what the factory actually built."""
from __future__ import annotations

from typing import Dict, List, Optional

import pandas as pd

from . import score


def data_as_of(data: Dict[str, pd.DataFrame], as_of: pd.Timestamp) -> Dict[str, pd.DataFrame]:
    """A copy of the tables as they would have looked on `as_of`.

    Removes anything dated after it and recomputes each PO line's received
    quantity from the receipts booked by then (the stored qty_received is today's
    figure, which would leak the future into the back-test).
    """
    d = dict(data)
    rc = data["receipts"].copy()
    rc["grn_date"] = pd.to_datetime(rc["grn_date"], errors="coerce")
    rc = rc[rc["grn_date"] <= as_of]
    d["receipts"] = rc
    d["quality_checks"] = data["quality_checks"][data["quality_checks"]["receipt_id"].isin(rc["receipt_id"])]

    got = rc.assign(q=pd.to_numeric(rc["qty"], errors="coerce")).groupby("po_line_id")["q"].sum()
    po = data["purchase_orders"].copy()
    if "created_at" in po:  # drop POs raised after the cut-off
        created = pd.to_datetime(po["created_at"], errors="coerce")
        po = po[(created <= as_of) | created.isna()]
    d["purchase_orders"] = po
    pol = data["purchase_order_lines"][data["purchase_order_lines"]["po_id"].isin(po["po_id"])].copy()
    pol["qty_received"] = pol["po_line_id"].map(got).fillna(0)
    d["purchase_order_lines"] = pol

    inv = data["inventory_snapshots"].copy()
    inv["snapshot_date"] = pd.to_datetime(inv["snapshot_date"], errors="coerce")
    d["inventory_snapshots"] = inv[inv["snapshot_date"] <= as_of]
    act = data["production_actuals"].copy()
    act["build_date"] = pd.to_datetime(act["build_date"], errors="coerce")
    d["production_actuals"] = act[act["build_date"] <= as_of]
    return d


def available_months(data: Dict[str, pd.DataFrame]) -> List[str]:
    plan = data["production_plan"]
    plan = plan[plan["plan_status"] == "final"]
    return sorted(pd.to_datetime(plan["build_date"]).dt.strftime("%Y-%m").unique())


def _parts_stocked_without_po(data, as_of) -> List[str]:
    no_po = set(data["bom"]["rm_code"]) - set(data["purchase_order_lines"]["rm_code"])
    inv = data["inventory_snapshots"]
    inv = inv[pd.to_datetime(inv["snapshot_date"], errors="coerce") <= as_of]
    stocked = set(inv.loc[pd.to_numeric(inv["qty_usable"], errors="coerce") > 0, "rm_code"])
    return sorted(no_po & stocked)


def run_backtest(data: Dict[str, pd.DataFrame], month: str) -> Optional[dict]:
    start = pd.Timestamp(month + "-01")
    end = start + pd.offsets.MonthEnd(0)
    plan = score._filter_plan(data["production_plan"], None, month)
    if plan.empty:
        return None

    inv_dates = pd.to_datetime(data["inventory_snapshots"]["snapshot_date"], errors="coerce").dropna()
    as_of = max(start, inv_dates.min())
    note = None
    if as_of > start:
        note = (f"The first stock count is {as_of.date()}, so this month is scored from then "
                f"instead of {start.date()}.")
    as_of_s = str(as_of.date())

    known = data_as_of(data, as_of)
    res = score.compute_readiness(as_of_s, period_month=month, data=known)
    full = score.compute_readiness(as_of_s, period_month=month, data=data, headline_only=True)

    done, built_total = score._subtract_built(plan, data["production_actuals"], end)
    planned_total = float(done["original_qty"].sum())
    actual_pct = built_total / planned_total * 100 if planned_total else 0.0
    last_actual = pd.to_datetime(data["production_actuals"]["build_date"], errors="coerce").max()

    pred_day = {d["date"]: d["score"] * 100 for d in res["by_day"]}
    by_day = []
    for dt, g in done.groupby(done["build_date"].dt.date):
        orig = float(g["original_qty"].sum())
        by_day.append({
            "date": str(dt), "planned_qty": orig,
            "predicted_pct": round(pred_day.get(str(dt), 0.0), 2),
            "actual_pct": round(float(g["built_qty"].sum()) / orig * 100, 2) if orig else 0.0,
        })

    predicted = res["overall_score_percent"]
    groups = res["chase_groups"]
    top = [{"rm_code": g["rm_code"], "points_if_fixed": g["points_if_fixed"],
            "builds_blocked": g["builds_blocked"], "reason": g["reason"]} for g in groups[:3]]
    top_pts = groups[0]["points_if_fixed"] if groups and groups[0]["points_if_fixed"] is not None else None

    stocked_no_po = _parts_stocked_without_po(known, as_of)
    variant = None
    if stocked_no_po:
        v = score.compute_readiness(as_of_s, period_month=month, data=known, headline_only=True,
                                    extra_stock={rm: 1e9 for rm in stocked_no_po})["overall_score_percent"]
        variant = {
            "label": "Parts that are stocked but never bought on a PO are treated as always available",
            "parts": stocked_no_po, "predicted_pct": v, "gap_pts": round(actual_pct - v, 2),
        }

    return {
        "month": month, "as_of_date": as_of_s, "note": note,
        "partial": bool(pd.notna(last_actual) and end > last_actual),
        "actuals_to": str(last_actual.date()) if pd.notna(last_actual) else None,
        "planned_qty": planned_total, "built_qty": round(built_total, 2),
        "predicted_pct": predicted, "actual_pct": round(actual_pct, 2),
        "gap_pts": round(actual_pct - predicted, 2),
        "leak_effect_pts": round(full["overall_score_percent"] - predicted, 2),
        "top_parts": top,
        "predicted_if_top_fixed": round(predicted + top_pts, 2) if top_pts is not None else None,
        "variant": variant,
        "by_day": by_day,
        "limits": [
            "Plan lines, BOM approvals and PO status are the versions in the extract; the pack has no history of when they changed.",
            "Actual built is matched to plan lines by order, product and month, capped at the planned quantity.",
        ],
    }
