"""Data-quality report: what is wrong or odd in the extract, and what we did about it."""
from __future__ import annotations

from typing import Dict, List

import pandas as pd

from . import etl, score


def _n(s):
    return pd.to_numeric(s, errors="coerce")


def _check(id_, title, count, where, handling, effect=None):
    return {"id": id_, "title": title, "count": int(count), "where": where,
            "handling": handling, "effect": effect}


def build_report(data: Dict[str, pd.DataFrame], as_of: str = score.AS_OF_DEFAULT) -> dict:
    as_of_ts = pd.Timestamp(as_of)
    checks: List[dict] = []
    load = etl.LOAD_REPORT

    # exact duplicates the loader dropped
    for table, note in (("production_actuals", "production_actuals"), ("purchase_order_lines", "purchase_order_lines")):
        n = load.get(table, {}).get("duplicates_dropped", 0)
        effect = None
        if n and table == "production_actuals":
            raw = pd.read_csv(etl.TABLES_DIR / "production_actuals.csv")
            dup_units = float(_n(raw[raw.duplicated()]["built_qty"]).sum())
            all_units = float(_n(raw["built_qty"]).sum())
            effect = (f"They carry {dup_units:,.0f} of {all_units:,.0f} built units "
                      f"({dup_units / all_units:.1%}). If these are genuine repeat batches, built quantity is understated.")
        checks.append(_check(f"dup_{table}", f"Identical duplicate rows in {note}", n, f"{table}.csv",
                             "Exact duplicates are dropped at load; the count is logged.", effect))

    rc = data["receipts"]
    checks.append(_check("no_gate", "Receipts with no gate date", rc["gate_date"].isna().sum(), "receipts.csv",
                         "Not used in scoring. A receipt counts when it is booked in (GRN date)."))

    po = data["purchase_orders"]
    draft_ids = set(po.loc[po["status"] == "draft", "po_id"])
    pol = data["purchase_order_lines"]
    draft_qty = float(_n(pol.loc[pol["po_id"].isin(draft_ids), "qty"]).sum())
    checks.append(_check("draft_po", "Draft purchase orders", len(draft_ids), "purchase_orders.csv",
                         "Draft POs give no inbound credit and are never named as the owner to chase.",
                         f"{draft_qty:,.0f} units sit on draft PO lines and are ignored."))

    bom = data["bom"]
    approved = set(bom.loc[bom["bom_status"] == "approved", "fg_code"])
    plan = data["production_plan"]
    plan = plan[plan["plan_status"] == "final"]
    blocked = int((~plan["fg_code"].isin(approved)).sum())
    checks.append(_check("pending_bom", "Planned builds whose product has no approved BOM", blocked,
                         "bom.csv, production_plan.csv", "Those builds score 0% with the reason 'BOM not approved'."))

    over = int((_n(pol["qty_received"]) > _n(pol["qty"])).sum())
    checks.append(_check("over_receipt", "PO lines received above the ordered quantity", over,
                         "purchase_order_lines.csv", "Outstanding quantity is floored at zero, never negative."))

    q = data["quality_checks"]
    rej, ok = float(_n(q["qty_rejected"]).sum()), float(_n(q["qty_passed"]).sum())
    checks.append(_check("rejects", "Quantity rejected at incoming quality control", rej, "quality_checks.csv",
                         "Only the passed quantity counts as usable.", f"Reject rate {rej / (rej + ok):.2%}."))

    sol = data["sales_order_lines"]
    priced = set(zip(sol["so_id"], sol["fg_code"]))
    unpriced = sum((a, b) not in priced for a, b in zip(plan["so_id"], plan["fg_code"]))
    checks.append(_check("no_price", "Planned builds with no sales-order price", unpriced,
                         "production_plan.csv, sales_order_lines.csv",
                         "Value is left blank and excluded from value at risk; never guessed."))

    inv = data["inventory_snapshots"].copy()
    inv["qty_usable"] = _n(inv["qty_usable"])
    no_po = sorted(set(bom["rm_code"]) - set(pol["rm_code"]))
    latest = inv[inv["snapshot_date"] == inv["snapshot_date"].max()].groupby("rm_code")["qty_usable"].sum()
    stocked = [r for r in no_po if latest.get(r, 0) > 0]
    unstocked = [r for r in no_po if latest.get(r, 0) <= 0]
    checks.append(_check("stock_no_po", "Parts with stock but no purchase orders at all", len(stocked),
                         "bom.csv, purchase_order_lines.csv",
                         "Treated as a fixed pile of stock. Their stock moves between counts with no receipts, "
                         "so they look restocked outside the PO system.",
                         "See the Back-test screen for what happens if they are treated as always available. "
                         "Parts: " + ", ".join(stocked)))
    checks.append(_check("nothing_no_po", "Parts with no stock and no purchase orders", len(unstocked),
                         "bom.csv", "Left as short; nothing in the data can supply them.",
                         ("Parts: " + ", ".join(unstocked)) if unstocked else None))

    rel = score._vendor_reliability(data)
    names = data["vendors"].set_index("vendor_id")["name"].to_dict() if not data["vendors"].empty else {}
    low = {v: r for v, r in rel.items() if r < 0.2}

    # Checked by hand: is the low on-time rate real? Compare with eventual delivery.
    approved_ids = set(po.loc[po["status"] == "approved", "po_id"])
    pl = pol[pol["po_id"].isin(approved_ids)].assign(
        prom=pd.to_datetime(pol["promised_date"], errors="coerce"), q=_n(pol["qty"]))
    rcm = data["receipts"].assign(
        grn=pd.to_datetime(data["receipts"]["grn_date"], errors="coerce"),
        rq=_n(data["receipts"]["qty"])).merge(pl[["po_line_id", "prom"]], on="po_line_id")
    delay = (rcm["grn"] - rcm["prom"]).dt.days
    due = pl[pl["prom"] <= as_of_ts]
    got = rcm.groupby("po_line_id")["rq"].sum()
    eventual = float(due["po_line_id"].map(got).fillna(0).sum() / due["q"].sum()) if due["q"].sum() else 0.0
    median_late = float(delay[delay > 0].median()) if (delay > 0).any() else 0.0
    checks.append(_check(
        "low_reliability", "Vendors that delivered on time less than 20% of the time", len(low),
        "purchase_order_lines.csv, receipts.csv",
        "Promised deliveries are discounted by each vendor's on-time rate. The rate is real, but it treats a "
        "delivery 3 days late like one 40 days late, so it is a cautious estimate.",
        f"{len(low)} of {len(rel)} vendors with history. Late receipts arrive a median {median_late:.0f} days after "
        f"the promised date, yet {eventual:.0%} of the quantity due so far has arrived eventually. "
        + "Lowest: " + "; ".join(f"{names.get(v, v)} {r:.0%}" for v, r in sorted(low.items(), key=lambda x: x[1])[:4])))

    dates = pd.to_datetime(inv["snapshot_date"]).drop_duplicates().sort_values()
    prior = dates[dates <= as_of_ts]
    age = int((as_of_ts - prior.max()).days) if len(prior) else None
    checks.append(_check("snapshot_cadence", "Stock counts are weekly, not daily", len(dates), "inventory_snapshots.csv",
                         "The latest count on or before the as-of date is used; nothing between counts is estimated.",
                         f"At {as_of} the latest count is {age} day(s) old." if age is not None else None))

    tables = [{"table": t, **v} for t, v in sorted(load.items())]
    return {"as_of_date": as_of, "checks": checks, "tables": tables}
