"""Value Chain Inbox: the pack's list of open problems, plus a cross-check
against what the score engine says."""
from __future__ import annotations

from typing import Dict, List

import pandas as pd

from . import score

STAGE_ORDER = [
    "BOM not approved", "PO not raised", "PO awaiting approval",
    "PO raised (with supplier)", "Partly received", "Received, short",
    "In quality check",
]
FACETS = ["stage", "severity", "owner", "customer", "root_cause"]
BUILD_KEY = ["so_id", "fg_code", "build_date"]


def build_value(df: pd.DataFrame) -> float:
    """Value at risk with each build counted once. The pack repeats a build's value
    on every short-part row, so summing rows would count it once per part."""
    if df.empty:
        return 0.0
    return float(df.groupby(BUILD_KEY, dropna=False)["value_at_risk"].max().sum())


def _clean(df: pd.DataFrame) -> List[dict]:
    out = df.copy()
    for col in ("so_due_date", "build_date"):
        if col in out:
            out[col] = pd.to_datetime(out[col], errors="coerce").dt.strftime("%Y-%m-%d")
    out = out.astype(object).where(pd.notna(out), None)
    return out.to_dict("records")


def _facet(df: pd.DataFrame, col: str) -> List[dict]:
    rows = [{"value": v, "count": int(len(g)), "value_at_risk": build_value(g)}
            for v, g in df.groupby(col, dropna=False)]
    if col == "stage":
        rows.sort(key=lambda r: STAGE_ORDER.index(r["value"]) if r["value"] in STAGE_ORDER else 99)
    else:
        rows.sort(key=lambda r: -r["count"])
    return rows


def reconcile(df: pd.DataFrame, data: Dict[str, pd.DataFrame],
              as_of: str = score.AS_OF_DEFAULT) -> dict:
    """Compare the inbox's parts with the parts the score engine flags."""
    res = score.compute_readiness(as_of, period_month=as_of[:7], data=data)
    ours = {g["rm_code"] for g in res["chase_groups"]}
    theirs = set(df["rm_code"].dropna())
    return {
        "as_of": as_of,
        "inbox_parts": len(theirs),
        "engine_parts": len(ours),
        "in_both": sorted(ours & theirs),
        "only_engine": sorted(ours - theirs),
        "inbox_value_at_risk": build_value(df),
        "engine_value_at_risk": float(res["value_at_risk"]),
        "inbox_build_dates": [str(pd.to_datetime(df["build_date"]).min().date()),
                              str(pd.to_datetime(df["build_date"]).max().date())],
    }


def inbox_payload(data: Dict[str, pd.DataFrame]) -> dict:
    df = data.get("value_chain_inbox")
    if df is None or df.empty:
        return {"rows": [], "facets": {}, "totals": {"rows": 0}, "reconcile": None}
    df = df.copy()
    for c in ("value_at_risk", "so_value", "planned_qty", "qty_needed", "qty_usable", "days_in_stage"):
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return {
        "rows": _clean(df),
        "facets": {c: _facet(df, c) for c in FACETS},
        "totals": {
            "rows": int(len(df)),
            "value_at_risk": build_value(df),
            "row_value_sum": float(df["value_at_risk"].sum()),
            "builds": int(len(df.drop_duplicates(BUILD_KEY))),
            "parts": int(df["rm_code"].nunique()),
            "orders": int(df["so_id"].nunique()),
        },
        "reconcile": reconcile(df, data),
    }
