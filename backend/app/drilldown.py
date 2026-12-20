"""Part drill-down: every PO line, receipt and stock count behind one part."""
from __future__ import annotations

from typing import Dict, Optional

import pandas as pd

from . import score


def _s(v):
    """JSON-safe scalar."""
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return None
    if isinstance(v, pd.Timestamp):
        return str(v.date())
    if hasattr(v, "item"):  # numpy scalar -> plain Python
        return v.item()
    return v


def part_detail(data: Dict[str, pd.DataFrame], rm_code: str,
                as_of: str = score.AS_OF_DEFAULT) -> Optional[dict]:
    as_of_ts = pd.Timestamp(as_of)
    bom, inv = data["bom"], data["inventory_snapshots"].copy()
    if rm_code not in set(bom["rm_code"]) and rm_code not in set(inv["rm_code"]):
        return None

    inv["snapshot_date"] = pd.to_datetime(inv["snapshot_date"], errors="coerce")
    inv["qty_usable"] = pd.to_numeric(inv["qty_usable"], errors="coerce")
    hist = (inv[(inv["rm_code"] == rm_code) & (inv["snapshot_date"] <= as_of_ts)]
            .groupby("snapshot_date")["qty_usable"].sum().sort_index())
    stock_history = [{"date": str(d.date()), "qty": float(q)} for d, q in hist.items()]

    vendors = data["vendors"].set_index("vendor_id")["name"].to_dict() if not data["vendors"].empty else {}
    people = data["people"].set_index("person_id")["name"].to_dict() if not data["people"].empty else {}
    rel = score._vendor_reliability(data)

    pol = data["purchase_order_lines"]
    pol = pol[pol["rm_code"] == rm_code].merge(
        data["purchase_orders"][["po_id", "vendor_id", "status", "buyer_id", "approved_at"]],
        on="po_id", how="left")
    pol = pol.assign(
        qty=pd.to_numeric(pol["qty"], errors="coerce"),
        qty_received=pd.to_numeric(pol["qty_received"], errors="coerce").fillna(0),
        promised=pd.to_datetime(pol["promised_date"], errors="coerce"),
    )
    pol["outstanding"] = (pol["qty"] - pol["qty_received"]).clip(lower=0)
    pol["open"] = (pol["outstanding"] > 0) & (pol["status"] == "approved")
    pol = pol.sort_values(["open", "promised"], ascending=[False, True])

    po_lines = []
    for r in pol.head(40).itertuples():
        overdue = int((as_of_ts - r.promised).days) if (r.open and pd.notna(r.promised) and r.promised < as_of_ts) else 0
        po_lines.append({
            "po_id": r.po_id, "status": r.status,
            "vendor_id": _s(r.vendor_id), "vendor_name": vendors.get(r.vendor_id),
            "buyer": people.get(r.buyer_id), "qty": _s(r.qty), "qty_received": _s(r.qty_received),
            "outstanding": _s(r.outstanding), "promised_date": _s(r.promised),
            "overdue_days": overdue,
        })

    rc = data["receipts"].merge(pol[["po_line_id", "po_id"]], on="po_line_id", how="inner")
    rc["grn_date"] = pd.to_datetime(rc["grn_date"], errors="coerce")
    rc = rc[rc["grn_date"] <= as_of_ts].merge(
        data["quality_checks"][["receipt_id", "qty_passed"]], on="receipt_id", how="left")
    rc = rc.sort_values("grn_date", ascending=False).head(8)
    receipts = [{"grn_date": _s(r.grn_date), "po_id": r.po_id,
                 "qty": _s(pd.to_numeric(r.qty, errors="coerce")),
                 "qty_passed": _s(pd.to_numeric(r.qty_passed, errors="coerce"))}
                for r in rc.itertuples()]

    vend = []
    for vid, grp in pol.groupby("vendor_id"):
        vend.append({"vendor_id": vid, "name": vendors.get(vid), "po_lines": int(len(grp)),
                     "on_time_rate": rel.get(vid)})

    open_qty = float(pol.loc[pol["open"], "outstanding"].sum()) if len(pol) else 0.0
    note = None
    if pol.empty:
        note = ("No purchase orders exist for this part. Its stock moves between counts, so it is "
                "probably restocked outside the PO system, which the score does not model.")
    return {
        "rm_code": rm_code, "as_of_date": as_of,
        "stock_now": stock_history[-1]["qty"] if stock_history else None,
        "stock_history": stock_history, "open_po_qty": open_qty,
        "po_lines": po_lines, "receipts": receipts, "vendors": vend, "note": note,
    }
