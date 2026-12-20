"""Hand-calculated tests for the score logic, on tiny invented data.

Each test builds a factory small enough to check by hand, so the expected
numbers are worked out on paper rather than copied from the code's output.
"""
import pandas as pd

from app.score import compute_readiness

AS_OF = "2026-12-15"


def _frame(rows, cols):
    return pd.DataFrame(rows, columns=cols) if rows else pd.DataFrame(columns=cols)


def make_data(plan, stock=(), receipts=(), actuals=(), bom_status="approved", pos=()):
    """plan: (line_id, date, qty). stock: (snapshot_date, rm, qty).
    receipts: (receipt_id, grn_date, qty, qty_passed) all on part R.
    pos: (po_line_id, status, qty, qty_received, promised) open PO lines for R."""
    plan_rows = [(i, "v1", "final", d, f"SO-{i}", "F", q) for i, d, q in plan]
    pol = [("PL1", "PO1", "R", "2026-11-01", 1000, 1000)]  # fully received: no inbound credit
    po = [("PO1", "V1", "approved", "2026-10-01", "P1")]
    for k, (plid, status, qty, got, promised) in enumerate(pos):
        pol.append((plid, f"PO-X{k}", "R", promised, qty, got))
        po.append((f"PO-X{k}", "V1", status, "2026-10-01", "P1"))
    return {
        "production_plan": _frame(plan_rows, ["plan_line_id", "plan_version", "plan_status", "build_date", "so_id", "fg_code", "planned_qty"]),
        "bom": _frame([("F", "R", 1, "approved" if bom_status == "approved" else "pending")], ["fg_code", "rm_code", "qty_per_fg", "bom_status"]),
        "inventory_snapshots": _frame([(d, "R", None, q) for d, _, q in stock] if False else [(d, rm, None, q) for d, rm, q in stock], ["snapshot_date", "rm_code", "so_id", "qty_usable"]),
        "receipts": _frame([(rid, "PL1", q, d) for rid, d, q, _ in receipts], ["receipt_id", "po_line_id", "qty", "grn_date"]),
        "quality_checks": _frame([(rid, qp) for rid, _, _, qp in receipts], ["receipt_id", "qty_passed"]),
        "purchase_order_lines": _frame(pol, ["po_line_id", "po_id", "rm_code", "promised_date", "qty", "qty_received"]),
        "purchase_orders": _frame(po, ["po_id", "vendor_id", "status", "approved_at", "buyer_id"]),
        "sales_order_lines": _frame([(f"SO-{i}", "F", 10.0) for i, _, _ in plan], ["so_id", "fg_code", "unit_price"]),
        "production_actuals": _frame(actuals, ["build_date", "so_id", "fg_code", "built_qty"]),
        "people": _frame([("P1", "Priya")], ["person_id", "name"]),
        "products": _frame([("F", "Test product", "Chimney")], ["product_code", "name", "category"]),
    }


def _r(data, as_of=AS_OF, **kw):
    return compute_readiness(as_of, data=data, period_month="2026-12", **kw)


def _ready(res):
    return [b["readiness"] for b in res["builds"]]


def test_shortage_goes_to_earlier_build_first():
    # stock 150, two builds of 100: first gets all 100, second gets 50 of 100
    d = make_data([("A", "2026-12-20", 100), ("B", "2026-12-21", 100)], stock=[("2026-12-15", "R", 150)])
    res = _r(d)
    assert _ready(res) == [1.0, 0.5]
    assert res["overall_score"] == 0.75


def test_same_day_ties_are_deterministic():
    d = make_data([("B", "2026-12-20", 100), ("A", "2026-12-20", 100)], stock=[("2026-12-15", "R", 100)])
    res = _r(d)
    by_id = {b["plan_line_id"]: b["readiness"] for b in res["builds"]}
    assert by_id == {"A": 1.0, "B": 0.0}  # plan_line_id breaks the tie


def test_only_latest_snapshot_counts():
    d = make_data([("A", "2026-12-20", 100)], stock=[("2026-12-07", "R", 500), ("2026-12-14", "R", 50)])
    assert _ready(_r(d)) == [0.5]


def test_rows_in_the_latest_snapshot_are_summed():
    d = make_data([("A", "2026-12-20", 100), ("B", "2026-12-21", 100)],
                  stock=[("2026-12-14", "R", 100), ("2026-12-14", "R", 50)])
    assert _ready(_r(d)) == [1.0, 0.5]


def test_receipt_before_snapshot_is_not_added_again():
    # received 2 Dec, snapshot 14 Dec already contains it
    d = make_data([("A", "2026-12-20", 100)], stock=[("2026-12-14", "R", 40)],
                  receipts=[("RC1", "2026-12-02", 60, 60)])
    assert _ready(_r(d)) == [0.4]


def test_receipt_after_snapshot_adds_only_qc_passed():
    # 60 booked in on 15 Dec, only 50 passed quality check
    d = make_data([("A", "2026-12-20", 100)], stock=[("2026-12-14", "R", 30)],
                  receipts=[("RC1", "2026-12-15", 60, 50)])
    assert _ready(_r(d)) == [0.8]


def test_partly_built_counts_as_done():
    # plan 100, 40 already built, no stock: score = 40 done / 100
    d = make_data([("A", "2026-12-10", 100)], actuals=[("2026-12-10", "SO-A", "F", 40)])
    res = _r(d)
    assert res["overall_score"] == 0.4
    assert res["built_qty"] == 40
    assert res["builds"][0]["planned_qty"] == 60  # still to build


def test_future_data_is_ignored():
    d = make_data([("A", "2026-12-20", 100)], stock=[("2026-12-14", "R", 10), ("2026-12-21", "R", 999)],
                  actuals=[("2026-12-25", "SO-A", "F", 100)],
                  receipts=[("RC1", "2026-12-18", 90, 90)])
    res = _r(d)
    assert res["overall_score"] == 0.1 and res["built_qty"] == 0


def test_unapproved_bom_blocks_build():
    d = make_data([("A", "2026-12-20", 100)], stock=[("2026-12-14", "R", 500)], bom_status="pending")
    res = _r(d)
    assert res["overall_score"] == 0.0
    assert res["builds"][0]["bottleneck_reason"] == "BOM not approved"


def test_chase_group_names_owner_and_points_gained():
    # one part short by 50 for the only build: fixing it lifts the score 50 points
    d = make_data([("A", "2026-12-20", 100)], stock=[("2026-12-14", "R", 50)],
                  pos=[("PL2", "approved", 200, 0, "2027-01-30")])
    res = _r(d)
    g = res["chase_groups"][0]
    assert g["rm_code"] == "R" and g["deficit_qty"] == 50 and g["points_if_fixed"] == 50.0
    assert g["owner"] == "Priya" and g["po_id"] == "PO-X0"


def test_draft_po_is_not_the_owner_or_inbound():
    d = make_data([("A", "2026-12-20", 100)], stock=[("2026-12-14", "R", 50)],
                  pos=[("PL2", "draft", 200, 0, "2026-12-18")])
    res = _r(d)
    assert _ready(res) == [0.5]                       # draft PO gives no inbound credit
    assert "No open purchase order" in res["chase_groups"][0]["reason"]


def test_confirmed_score_excludes_expected_inbound():
    # 50 in stock + an approved PO for 50 due before month end; vendor delivered
    # its earlier PO on time, so reliability is 1000 / (1000 + 50) = 95%
    d = make_data([("A", "2026-12-20", 100)], stock=[("2026-12-14", "R", 50)],
                  receipts=[("RC0", "2026-10-30", 1000, 1000)],
                  pos=[("PL2", "approved", 50, 0, "2026-12-18")])
    res = _r(d)
    assert res["confirmed_score_percent"] == 50.0
    assert abs(res["overall_score_percent"] - (50 + 50 * 1000 / 1050)) < 0.1
