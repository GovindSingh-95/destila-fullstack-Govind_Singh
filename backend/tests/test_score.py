"""Unit tests for the Plan Readiness Score engine.

Tests load the CSV extracts directly (no database) so the score maths can be
validated in isolation.
"""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import pytest

from app.score import compute_readiness

TEST_DIR = Path(__file__).resolve().parent          # .../app/backend/tests
# Locate the workspace data folder robustly (cwd may be the workspace root).
candidates = [
    TEST_DIR.parents[2] / "data" / "tables",   # <project>/data/tables (data beside app/)
    TEST_DIR.parents[1] / "data" / "tables",   # <project>/app/data/tables
    TEST_DIR.parents[3] / "data" / "tables",
    TEST_DIR.parents[4] / "data" / "tables",   # .../<outer>/data/tables
    Path.cwd() / "data" / "tables",
]
DATA_DIR = next((c for c in candidates if c.exists()), candidates[0])


def _load_data() -> dict:
    """Read every core CSV into a DataFrame dict (light cleaning only)."""
    files = {
        "sales_orders": "sales_orders.csv",
        "sales_order_lines": "sales_order_lines.csv",
        "production_plan": "production_plan.csv",
        "production_actuals": "production_actuals.csv",
        "products": "products.csv",
        "bom": "bom.csv",
        "purchase_orders": "purchase_orders.csv",
        "purchase_order_lines": "purchase_order_lines.csv",
        "receipts": "receipts.csv",
        "quality_checks": "quality_checks.csv",
        "inventory_snapshots": "inventory_snapshots.csv",
        "customers": "customers.csv",
        "vendors": "vendors.csv",
        "people": "people.csv",
    }
    data = {}
    for key, fname in files.items():
        df = pd.read_csv(DATA_DIR / fname, dtype=str, keep_default_na=False,
                         na_values=["", "NA", "N/A", "null", "None"]).replace("", pd.NA)
        data[key] = df
    return data


DATA = _load_data()


def test_structure_and_ranges():
    res = compute_readiness(as_of_date="2026-12-15", plan_version="2026-12 final", data=DATA)
    assert 0 <= res["overall_score"] <= 1
    assert 0 <= res["overall_score_percent"] <= 100
    assert res["num_builds"] > 0
    assert res["as_of_date"] == "2026-12-15"
    assert res["plan_version"] == "2026-12 final"
    assert isinstance(res["chase_list"], list)
    assert isinstance(res["by_day"], list)
    # every build has required keys
    for b in res["builds"]:
        for k in ("plan_line_id", "build_date", "fg_code", "planned_qty",
                  "readiness", "bottleneck_part", "bottleneck_reason", "parts"):
            assert k in b
        assert 0 <= b["readiness"] <= 1


def test_chase_list_sorted_by_impact():
    res = compute_readiness(as_of_date="2026-12-15", plan_version="2026-12 final", data=DATA)
    scores = [a["impact_score"] for a in res["chase_list"]]
    assert scores == sorted(scores, reverse=True)
    for a in res["chase_list"]:
        assert a["severity"] in ("Critical", "Warning", "Watch")
        assert a["owner"]  # every action has an owner


def test_december_vs_november_scores():
    dec = compute_readiness(as_of_date="2026-12-15", plan_version="2026-12 final", data=DATA)
    nov = compute_readiness(as_of_date="2026-11-01", plan_version="2026-11 final", data=DATA)
    # both computable; December is "this month" (half done), November is back-test month
    assert dec["num_builds"] > 0
    assert nov["num_builds"] > 0
    # scores should be sane percentages
    assert 0 <= dec["overall_score_percent"] <= 100
    assert 0 <= nov["overall_score_percent"] <= 100


def test_what_if_extra_stock_improves_or_holds():
    base = compute_readiness(as_of_date="2026-12-15", plan_version="2026-12 final", data=DATA)
    # find a bottleneck RM and hypothetically stock it
    bottleneck_rms = [b["bottleneck_part"] for b in base["builds"] if b["bottleneck_part"]]
    if bottleneck_rms:
        rm = bottleneck_rms[0]
        need = max((p["needed_qty"] for b in base["builds"] for p in b["parts"]
                    if p["rm_code"] == rm), default=100)
        boosted = compute_readiness(
            as_of_date="2026-12-15", plan_version="2026-12 final",
            data=DATA, extra_stock={rm: need},
        )
        assert boosted["overall_score_percent"] >= base["overall_score_percent"]


def test_bom_not_approved_blocks_build():
    res = compute_readiness(as_of_date="2026-12-15", plan_version="2026-12 final", data=DATA)
    blocked = [b for b in res["builds"] if b["bottleneck_reason"] == "BOM not approved"]
    for b in blocked:
        assert b["readiness"] == 0


def test_empty_period_returns_empty():
    res = compute_readiness(as_of_date="2026-12-15", plan_version="2026-12 final",
                            period_month="1999-01", data=DATA)
    assert res["num_builds"] == 0
    assert res["builds"] == []
    assert "message" in res