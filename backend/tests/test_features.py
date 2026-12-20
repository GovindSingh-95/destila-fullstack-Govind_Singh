"""Tests for the back-test, drill-down, inbox and reliability what-if."""
import pandas as pd
import pytest

from app import backtest, drilldown, inbox
from app.score import compute_readiness
from test_logic import _frame, make_data


def _with_vendors(d):
    d["vendors"] = _frame([("V1", "Acme Co")], ["vendor_id", "name"])
    return d


# ---- back-test: no future knowledge ------------------------------------

def test_data_as_of_hides_later_receipts_and_recomputes_received():
    d = make_data([("A", "2026-12-20", 100)],
                  receipts=[("RC1", "2026-12-10", 60, 60), ("RC2", "2026-12-18", 40, 40)])
    view = backtest.data_as_of(d, pd.Timestamp("2026-12-15"))
    assert list(view["receipts"]["receipt_id"]) == ["RC1"]
    line = view["purchase_order_lines"].set_index("po_line_id").loc["PL1"]
    assert line["qty_received"] == 60          # not today's 1000


def test_data_as_of_drops_later_snapshots_actuals_and_pos():
    d = make_data([("A", "2026-12-20", 100)],
                  stock=[("2026-12-07", "R", 10), ("2026-12-21", "R", 99)],
                  actuals=[("2026-12-10", "SO-A", "F", 5), ("2026-12-25", "SO-A", "F", 50)])
    d["purchase_orders"]["created_at"] = ["2026-10-01"]
    view = backtest.data_as_of(d, pd.Timestamp("2026-12-15"))
    assert len(view["inventory_snapshots"]) == 1
    assert view["production_actuals"]["built_qty"].tolist() == [5]


def test_backtest_predicted_vs_actual_by_hand():
    # stock 100 covers build A only: predicted 100 of 200 = 50%.
    # factory actually built 60 units in the month: 60 of 200 = 30%.
    d = make_data([("A", "2026-11-10", 100), ("B", "2026-11-11", 100)],
                  stock=[("2026-11-01", "R", 100)],
                  actuals=[("2026-11-10", "SO-A", "F", 60)])
    r = backtest.run_backtest(d, "2026-11")
    assert r["as_of_date"] == "2026-11-01"
    assert r["predicted_pct"] == 50.0
    assert r["actual_pct"] == 30.0
    assert r["gap_pts"] == -20.0
    assert [x["date"] for x in r["by_day"]] == ["2026-11-10", "2026-11-11"]


def test_backtest_unknown_month_returns_none():
    d = make_data([("A", "2026-11-10", 100)], stock=[("2026-11-01", "R", 100)])
    assert backtest.run_backtest(d, "2027-05") is None


# ---- drill-down ----------------------------------------------------------

def test_part_detail_lists_open_po_first_and_overdue_days():
    d = _with_vendors(make_data(
        [("A", "2026-12-20", 100)],
        stock=[("2026-12-07", "R", 10), ("2026-12-14", "R", 30)],
        pos=[("PL2", "approved", 200, 50, "2026-12-10")]))
    p = drilldown.part_detail(d, "R", "2026-12-15")
    assert p["stock_now"] == 30
    assert [s["qty"] for s in p["stock_history"]] == [10, 30]
    first = p["po_lines"][0]
    assert first["outstanding"] == 150 and first["overdue_days"] == 5
    assert first["vendor_name"] == "Acme Co"
    assert p["open_po_qty"] == 150 and p["note"] is None


def test_part_detail_part_without_pos_explains_itself():
    d = _with_vendors(make_data([("A", "2026-12-20", 100)], stock=[("2026-12-14", "Z", 5)]))
    p = drilldown.part_detail(d, "Z", "2026-12-15")
    assert p["po_lines"] == [] and "No purchase orders" in p["note"]


def test_part_detail_unknown_part():
    d = _with_vendors(make_data([("A", "2026-12-20", 100)], stock=[("2026-12-14", "R", 5)]))
    assert drilldown.part_detail(d, "NOPE") is None


# ---- reliability what-if -------------------------------------------------

def test_reliability_scale_and_override_move_score_in_order():
    d = make_data([("A", "2026-12-20", 100)], stock=[("2026-12-14", "R", 50)],
                  receipts=[("RC0", "2026-10-30", 1000, 1000)],
                  pos=[("PL2", "approved", 50, 0, "2026-12-18")])
    kw = dict(data=d, period_month="2026-12", detail=False)
    none = compute_readiness("2026-12-15", reliability_scale=0.0, **kw)["overall_score_percent"]
    base = compute_readiness("2026-12-15", **kw)["overall_score_percent"]
    best = compute_readiness("2026-12-15", reliability_override={"V1": 1.0}, **kw)["overall_score_percent"]
    assert none == 50.0 and best == 100.0 and none < base < best


# ---- inbox ---------------------------------------------------------------

def _inbox_frame():
    return pd.DataFrame([
        dict(so_id="SO-1", fg_code="F", rm_code="R", value_at_risk=100.0, stage="PO not raised", severity="Critical",
             owner="A", customer="C1", root_cause="No PO", build_date="2026-12-20", so_due_date="2026-12-30"),
        dict(so_id="SO-2", fg_code="F", rm_code="Q", value_at_risk=50.0, stage="PO raised (with supplier)", severity="Watch",
             owner="B", customer="C1", root_cause="Late", build_date="2027-01-05", so_due_date=None),
    ])


def test_inbox_payload_counts_facets_and_dates():
    d = make_data([("A", "2026-12-20", 100)], stock=[("2026-12-14", "R", 50)])
    d["value_chain_inbox"] = _inbox_frame()
    out = inbox.inbox_payload(d)
    assert out["totals"]["rows"] == 2 and out["totals"]["value_at_risk"] == 150.0
    for col in ("stage", "severity", "owner", "customer", "root_cause"):
        assert sum(f["count"] for f in out["facets"][col]) == 2
    assert [f["value"] for f in out["facets"]["stage"]] == ["PO not raised", "PO raised (with supplier)"]
    assert out["rows"][0]["build_date"] == "2026-12-20"
    assert out["rows"][1]["so_due_date"] is None


def test_inbox_reconcile_names_parts_only_the_engine_flags():
    d = make_data([("A", "2026-12-20", 100)], stock=[("2026-12-14", "R", 50)])
    d["value_chain_inbox"] = _inbox_frame().iloc[1:]      # inbox only knows part Q
    rec = inbox.inbox_payload(d)["reconcile"]
    assert rec["only_engine"] == ["R"] and rec["in_both"] == []


def test_headline_only_matches_the_full_engine():
    d = make_data([("A", "2026-12-20", 100), ("B", "2026-12-21", 70)],
                  stock=[("2026-12-14", "R", 90)],
                  receipts=[("RC0", "2026-10-30", 1000, 1000)],
                  actuals=[("2026-12-10", "SO-A", "F", 30)],
                  pos=[("PL2", "approved", 50, 0, "2026-12-18")])
    for kw in ({}, {"extra_stock": {"R": 13.0}}, {"reliability_scale": 0.5}, {"reliability_override": {"V1": 1.0}}):
        full = compute_readiness("2026-12-15", data=d, period_month="2026-12", **kw)
        fast = compute_readiness("2026-12-15", data=d, period_month="2026-12", headline_only=True, **kw)
        assert fast["overall_score_percent"] == full["overall_score_percent"], kw


def test_inbox_counts_each_build_once_not_once_per_part():
    d = make_data([("A", "2026-12-20", 100)], stock=[("2026-12-14", "R", 50)])
    f = _inbox_frame()
    extra = f.iloc[[0]].assign(rm_code="Z")          # same build, a second short part
    d["value_chain_inbox"] = pd.concat([f, extra], ignore_index=True)
    out = inbox.inbox_payload(d)
    assert out["totals"]["rows"] == 3 and out["totals"]["builds"] == 2
    assert out["totals"]["value_at_risk"] == 150.0      # 100 + 50, not 100 + 100 + 50
    assert out["totals"]["row_value_sum"] == 250.0
    stage = {f["value"]: f for f in out["facets"]["stage"]}
    assert stage["PO not raised"]["count"] == 2 and stage["PO not raised"]["value_at_risk"] == 100.0


def test_chase_group_needed_qty_is_every_open_build_not_just_the_short_ones():
    # stock 150; build A (100) is covered, build B (100) is 50 short.
    d = make_data([("A", "2026-12-20", 100), ("B", "2026-12-21", 100)], stock=[("2026-12-14", "R", 150)])
    g = compute_readiness("2026-12-15", data=d, period_month="2026-12")["chase_groups"][0]
    assert g["needed_qty"] == 200 and g["available_qty"] == 150 and g["deficit_qty"] == 50
