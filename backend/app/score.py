"""
Plan Readiness Score engine.

Pure, testable functions operating on pandas DataFrames. A thin wrapper
(load_from_db) reads the same tables out of SQLite/Postgres so the API and the
unit tests share one code path.

Readiness definition
--------------------
A build is "ready" for a part only when that part is:
  * booked in (grn_date <= as_of), AND
  * passed incoming quality control (qty_passed), AND
  * physically in stock (latest usable inventory snapshot <= as_of).

"What does 'ready' mean?" -> received + passed QC + in stores. Promised-but-not-
received qty is credited separately as inbound (discounted by supplier
reliability) so a month-start score isn't systematically pessimistic.

Algorithm
---------
1. Planned builds (final plan, period), less units already built by as_of,
   -> explode via approved BOM.
   needed_qty = planned_qty * qty_per_fg.
2. Available qty per RM = usable stock (latest snapshot <= as_of) +
   QC-passed receipts booked in after that snapshot (and <= as_of) +
   expected inbound (approved POs promised by month-end x vendor reliability).
3. FIFO-allocate available RM to builds needing it (by build_date asc).
   readiness(part) = allocated / needed (capped at 100%).
   readiness(build) = min over its parts -> the bottleneck part.
4. Month/day score = quantity-weighted average of build readiness.
   Value at risk = sum((1 - readiness) * planned_qty * unit_price).
5. Chase list = one action per bottleneck part, ranked by business impact.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import pandas as pd

logger = logging.getLogger("destila.score")

AS_OF_DEFAULT = "2026-12-15"  # "today" in the data
REASON_NONE = "nothing in stock or on the way"
REASON_SHORT = "stock plus expected deliveries fall short"


def load_from_db(data_dir) -> Dict[str, pd.DataFrame]:
    """Read all core tables out of the database into DataFrames."""
    from sqlalchemy import create_engine
    import os

    db_url = os.getenv("DATABASE_URL", "sqlite:///./destila.db")
    engine = create_engine(db_url)
    tables = [
        "sales_orders", "sales_order_lines", "production_plan",
        "production_actuals", "products", "bom", "purchase_orders",
        "purchase_order_lines", "receipts", "quality_checks",
        "inventory_snapshots", "customers", "vendors", "people",
    ]
    data: Dict[str, pd.DataFrame] = {}
    for t in tables:
        try:
            data[t] = pd.read_sql_table(t, engine)
        except Exception as exc:  # pragma: no cover - table may not exist yet
            logger.warning("Could not read table %s: %s", t, exc)
            data[t] = pd.DataFrame()
    return data


def _to_date(s) -> pd.Series:
    return pd.to_datetime(s, errors="coerce")


def _unit_price_index(sol: pd.DataFrame) -> Dict[Tuple[str, str], float]:
    """Map (so_id, fg_code) -> unit_price. If several lines match, average."""
    idx: Dict[Tuple[str, str], List[float]] = {}
    for _, r in sol.iterrows():
        key = (r["so_id"], r["fg_code"])
        try:
            idx.setdefault(key, []).append(float(r["unit_price"]))
        except (TypeError, ValueError):
            continue
    return {k: sum(v) / len(v) for k, v in idx.items()}


def _rm_owners(pol: pd.DataFrame, po: pd.DataFrame, people: pd.DataFrame,
               as_of: Optional[pd.Timestamp] = None) -> Dict[str, dict]:
    """Map rm_code -> who to chase: buyer of the earliest still-open approved PO.

    Draft POs are ignored. If nothing is outstanding, the latest approved PO's
    buyer is returned with open_po_qty = 0 so callers can say "no open PO".
    """
    owners: Dict[str, dict] = {}
    if pol.empty or po.empty:
        return owners
    m = pol.merge(po[["po_id", "buyer_id", "vendor_id", "status", "approved_at"]],
                  on="po_id", how="left")
    m = m[m["status"] == "approved"].copy()
    if as_of is not None:
        m = m[_to_date(m["approved_at"]) <= as_of]
    m["qty"] = pd.to_numeric(m["qty"], errors="coerce")
    m["qty_received"] = pd.to_numeric(m["qty_received"], errors="coerce").fillna(0)
    m["outstanding"] = (m["qty"] - m["qty_received"]).clip(lower=0)
    m["promised"] = _to_date(m["promised_date"])
    pnames = people.set_index("person_id")["name"].to_dict() if not people.empty else {}
    for rm, grp in m.groupby("rm_code"):
        open_ = grp[grp["outstanding"] > 0].sort_values("promised")
        top = open_.iloc[0] if not open_.empty else grp.sort_values("promised").iloc[-1]
        owners[rm] = {
            "po_id": top["po_id"],
            "buyer": pnames.get(top["buyer_id"], str(top["buyer_id"])),
            "vendor_id": top.get("vendor_id"),
            "promised_date": top["promised"],
            "open_po_qty": float(open_["outstanding"].sum()),
        }
    return owners


@dataclass
class BuildReadiness:
    plan_line_id: str
    build_date: pd.Timestamp
    so_id: str
    fg_code: str
    planned_qty: float
    readiness: float  # 0..1
    value: Optional[float]
    bottleneck_part: Optional[str]
    bottleneck_reason: Optional[str]
    deficit_qty: float
    parts: List[dict]
    original_qty: float = 0.0
    built_qty: float = 0.0
    readiness_now: float = 0.0
    product_name: str = ""
    category: str = ""


def compute_readiness(
    as_of_date: str = AS_OF_DEFAULT,
    plan_version: Optional[str] = None,
    period_month: Optional[str] = None,
    data: Optional[Dict[str, pd.DataFrame]] = None,
    extra_stock: Optional[Dict[str, float]] = None,
    detail: bool = True,
    reliability_scale: float = 1.0,
    reliability_override: Optional[Dict[str, float]] = None,
    headline_only: bool = False,
) -> dict:
    """Compute the Plan Readiness Score as of `as_of_date`.

    Returns headline score, per-build detail, chase list, per-day breakdown.
    Every build < 100% names the part holding it back and why.
    """
    if data is None:
        from .etl import DATA_DIR
        data = load_from_db(DATA_DIR)

    as_of = pd.Timestamp(as_of_date)
    plan = _filter_plan(data["production_plan"], plan_version, period_month)
    if plan.empty:
        return _empty_result(as_of_date, "No final planned builds for this period.")

    # Month-end is used to credit deliveries suppliers have promised to bring
    # in during the month (discounted by supplier reliability). A readiness
    # score taken at month-start that only counts stock already in hand would
    # systematically under-predict a month whose trucks arrive in-month - this
    # is exactly what the November back-test revealed (predicted 10% vs 39%
    # actually built).
    if period_month:
        month_end = pd.Timestamp(period_month + "-01") + pd.offsets.MonthEnd(0)
    else:
        month_end = plan["build_date"].max()

    plan, built_total = _subtract_built(plan, data["production_actuals"], as_of)
    build_parts, builds_with_bom = _explode_bom(plan, data["bom"])
    available = _compute_available(data, as_of, month_end, reliability_scale, reliability_override)
    if extra_stock:
        extra_series = pd.Series(extra_stock)
        available = available.add(extra_series, fill_value=0)
    if headline_only:  # just the number: skips per-build detail, owners, chase list
        pct = _fast_pct(plan, build_parts, builds_with_bom, available, built_total)
        return {"overall_score_percent": round(pct, 2), "overall_score": round(pct / 100, 4)}
    allocation = _allocate_fifo(build_parts, available)

    unit_price_index = _unit_price_index(data["sales_order_lines"])
    owners = _rm_owners(data["purchase_order_lines"], data["purchase_orders"], data["people"], as_of)

    builds, total_planned_qty, total_weighted_readiness, value_at_risk = _score_builds(
        plan, build_parts, builds_with_bom, allocation, available,
        unit_price_index, owners,
    )

    snaps = _to_date(data["inventory_snapshots"]["snapshot_date"]).dropna()
    snaps = snaps[snaps <= as_of]
    stock_date = snaps.max() if len(snaps) else None
    _attach_quantities(builds, plan, data["products"])
    month_qty = built_total + total_planned_qty
    overall_score = (built_total + total_weighted_readiness) / month_qty if month_qty > 0 else 0.0

    # Confirmed = only stock and receipts already in hand (no inbound credit).
    confirmed_pct = None
    if detail:
        now = _readiness_now(build_parts, data, as_of, extra_stock)
        for b in builds:
            b.readiness_now = min(b.readiness, now.get(b.plan_line_id, 0.0)) if b.planned_qty > 0 else 1.0
        confirmed = built_total + sum(b.readiness_now * b.planned_qty for b in builds)
        confirmed_pct = round(confirmed / month_qty * 100, 2) if month_qty > 0 else 0.0
    else:
        for b in builds:
            b.readiness_now = b.readiness

    by_day = _by_day(builds, unit_price_index)
    chase = _build_chase_list(builds, owners, unit_price_index, as_of)
    groups = []
    if detail:
        groups = _chase_groups(
            builds, owners, unit_price_index, as_of, available, _vendor_reliability(data),
            base_pct=_fast_pct(plan, build_parts, builds_with_bom, available, built_total),
            rerun=lambda extra: _fast_pct(
                plan, build_parts, builds_with_bom,
                available.add(pd.Series(extra), fill_value=0), built_total),
        )

    return {
        "as_of_date": as_of_date,
        "plan_version": plan_version or "(multiple)",
        "period_month": period_month,
        "overall_score": round(overall_score, 4),
        "overall_score_percent": round(overall_score * 100, 2),
        "total_planned_qty": round(month_qty, 2),
        "built_qty": round(built_total, 2),
        "confirmed_score_percent": confirmed_pct,
        "stock_snapshot_date": str(stock_date.date()) if stock_date is not None else None,
        "stock_age_days": (as_of - stock_date).days if stock_date is not None else None,
        "value_at_risk": round(value_at_risk, 2),
        "num_builds": sum(1 for b in builds if b.planned_qty > 0),
        "num_at_risk": sum(1 for b in builds if b.planned_qty > 0 and b.readiness < 1),
        "builds": [_build_to_dict(b) for b in builds],
        "by_day": by_day,
        "chase_list": chase,
        "chase_groups": groups,
        "parameters": {
            "ready_definition": "GRN'd + passed QC + in usable stock",
            "allocation": "FIFO by build date per raw material",
            "bom": "approved BOMs only; pending BOM blocks the build",
            "inbound_credit": "promised, approved PO qty expected by month-end, "
            "discounted by vendor on-time reliability",
        },
    }


def _filter_plan(plan, plan_version, period_month):
    plan = plan.copy()
    plan = plan[plan["plan_status"] == "final"].copy()
    if plan_version:
        plan = plan[plan["plan_version"] == plan_version].copy()
    plan["build_date"] = _to_date(plan["build_date"])
    if period_month:
        start = pd.Timestamp(period_month + "-01")
        end = start + pd.offsets.MonthEnd(0)
        plan = plan[(plan["build_date"] >= start) & (plan["build_date"] <= end)].copy()
    return plan


def _subtract_built(plan, actuals, as_of):
    """Split each plan line into built-so-far and remaining (same order, product, month).

    Lines are kept even when fully built so the month view can show them.
    """
    a = actuals.copy()
    a["build_date"] = _to_date(a["build_date"])
    a = a[a["build_date"] <= as_of]
    a["month"] = a["build_date"].dt.to_period("M")
    a["built_qty"] = pd.to_numeric(a["built_qty"], errors="coerce").fillna(0)
    pool = a.groupby(["so_id", "fg_code", "month"])["built_qty"].sum().to_dict()

    plan = plan.sort_values("build_date").copy()
    plan["original_qty"] = pd.to_numeric(plan["planned_qty"], errors="coerce")
    plan["planned_qty"] = plan["original_qty"]
    plan["built_qty"] = 0.0
    built_total = 0.0
    used_list = []
    for so, fg, bd, orig in zip(plan["so_id"], plan["fg_code"], plan["build_date"], plan["original_qty"]):
        key = (so, fg, bd.to_period("M"))
        used = min(pool.get(key, 0.0), orig)
        pool[key] = pool.get(key, 0.0) - used
        used_list.append(used)
        built_total += used
    plan["built_qty"] = used_list
    plan["planned_qty"] = plan["original_qty"] - plan["built_qty"]
    return plan, built_total


def _attach_quantities(builds, plan, products):
    """Copy original/built qty and product names onto each BuildReadiness."""
    q = plan.set_index("plan_line_id")[["original_qty", "built_qty"]].to_dict("index")
    names, cats = {}, {}
    if products is not None and not products.empty:
        names = products.set_index("product_code")["name"].to_dict()
        cats = products.set_index("product_code")["category"].to_dict()
    for b in builds:
        v = q.get(b.plan_line_id, {})
        b.original_qty = float(v.get("original_qty", b.planned_qty))
        b.built_qty = float(v.get("built_qty", 0.0))
        b.product_name = str(names.get(b.fg_code, b.fg_code))
        b.category = str(cats.get(b.fg_code, ""))


def _readiness_now(build_parts, data, as_of, extra_stock=None):
    """Per-build readiness counting only what is already in stores / booked in."""
    avail = _compute_available(data, as_of, None)
    if extra_stock:
        avail = avail.add(pd.Series(extra_stock), fill_value=0)
    alloc = _allocate_fifo(build_parts, avail)
    out: Dict[str, float] = {}
    for plid, rm, need in zip(build_parts["plan_line_id"], build_parts["rm_code"], build_parts["needed_qty"]):
        need = float(need)
        r = min(1.0, alloc.get((plid, rm), 0.0) / need) if need > 0 else 1.0
        out[plid] = min(out.get(plid, 1.0), r)
    return out


def _explode_bom(plan, bom):
    bom = bom.copy()
    bom["qty_per_fg"] = pd.to_numeric(bom["qty_per_fg"], errors="coerce")
    approved_bom = bom[bom["bom_status"] == "approved"]
    build_parts = plan.merge(
        approved_bom[["fg_code", "rm_code", "qty_per_fg"]], on="fg_code", how="inner",
    )
    build_parts["planned_qty"] = pd.to_numeric(build_parts["planned_qty"], errors="coerce")
    build_parts["needed_qty"] = build_parts["planned_qty"] * build_parts["qty_per_fg"]
    return build_parts, set(build_parts["plan_line_id"].unique())


def _vendor_reliability(data):
    """Per-vendor on-time reliability from history (receipts vs promised date).

    reliability = qty received on/before promised date / qty promised.
    Falls back to 0.60 when a vendor has no history (conservative).
    """
    pol = data["purchase_order_lines"][["po_line_id", "po_id", "rm_code", "promised_date", "qty", "qty_received"]].copy()
    po = data["purchase_orders"][["po_id", "vendor_id", "status", "approved_at"]].copy()
    if pol.empty or po.empty:
        return {}
    m = pol.merge(po, on="po_id", how="left")
    m = m[m["status"] == "approved"].copy()
    m["promised_date"] = _to_date(m["promised_date"])
    m["qty"] = pd.to_numeric(m["qty"], errors="coerce")
    m["qty_received"] = pd.to_numeric(m["qty_received"], errors="coerce")
    rc = data["receipts"][["po_line_id", "grn_date"]].copy()
    rc["grn_date"] = _to_date(rc["grn_date"])
    m = m.merge(rc, on="po_line_id", how="left")
    ontime = m[m["grn_date"] <= m["promised_date"]]
    rel = {}
    for vid, grp in m.groupby("vendor_id"):
        prom = grp["qty"].sum()
        if prom <= 0:
            rel[vid] = 0.60
            continue
        rel[vid] = float(ontime[ontime["vendor_id"] == vid]["qty_received"].sum() / prom)
    return {k: max(0.0, min(1.0, v)) for k, v in rel.items()}


def _expected_inbound(data, as_of, month_end, rel_scale=1.0, rel_override=None):
    """Outstanding approved PO qty expected to arrive by month-end, per RM,
    weighted by the vendor's historical reliability."""
    pol = data["purchase_order_lines"].copy()
    po = data["purchase_orders"][["po_id", "vendor_id", "status", "approved_at"]].copy()
    if pol.empty or po.empty:
        return {}
    pol["promised_date"] = _to_date(pol["promised_date"])
    pol["qty"] = pd.to_numeric(pol["qty"], errors="coerce")
    pol["qty_received"] = pd.to_numeric(pol["qty_received"], errors="coerce")
    m = pol.merge(po[["po_id", "vendor_id", "status", "approved_at"]], on="po_id", how="left")
    m["approved_at"] = _to_date(m["approved_at"])
    m = m[(m["status"] == "approved") & (m["approved_at"] <= as_of)].copy()
    if month_end is not None:
        m = m[m["promised_date"] <= month_end]
    m["outstanding"] = (m["qty"] - m["qty_received"]).clip(lower=0)
    clamp = lambda v: max(0.0, min(1.0, float(v)))
    rel = {k: clamp(v * rel_scale) for k, v in _vendor_reliability(data).items()}
    if rel_override:
        rel.update({k: clamp(v) for k, v in rel_override.items()})
    m["reliability"] = m["vendor_id"].map(rel).fillna(clamp(0.60 * rel_scale))
    m["expected"] = m["outstanding"] * m["reliability"]
    return m.groupby("rm_code")["expected"].sum()


def _compute_available(data, as_of, month_end=None, rel_scale=1.0, rel_override=None):
    """Available qty per RM = usable stock (latest snapshot <= as_of) +
    QC-passed receipts booked in since that snapshot + expected inbound.

    Expected inbound = outstanding approved PO qty promised to arrive by
    month-end, discounted by the vendor's historical on-time reliability. This
    keeps a month-start readiness score from systematically under-predicting a
    month whose trucks arrive in-month.
    """
    inv = data["inventory_snapshots"].copy()
    inv["snapshot_date"] = _to_date(inv["snapshot_date"])
    inv["qty_usable"] = pd.to_numeric(inv["qty_usable"], errors="coerce")
    past = inv[inv["snapshot_date"] <= as_of]
    snap_date = past["snapshot_date"].max()
    stock_per_rm = past[past["snapshot_date"] == snap_date].groupby("rm_code")["qty_usable"].sum()

    receipts = data["receipts"].copy()
    receipts["grn_date"] = _to_date(receipts["grn_date"])
    receipts["qty"] = pd.to_numeric(receipts["qty"], errors="coerce")
    qc = data["quality_checks"].copy()
    qc["qty_passed"] = pd.to_numeric(qc["qty_passed"], errors="coerce")
    received = receipts.merge(qc[["receipt_id", "qty_passed"]], on="receipt_id", how="left")
    received = received[(received["grn_date"] > snap_date) & (received["grn_date"] <= as_of)].copy()
    received["usable_qty"] = received["qty_passed"].fillna(0)
    pol = data["purchase_order_lines"][["po_line_id", "rm_code"]].copy()
    received = received.merge(pol, on="po_line_id", how="left")
    received_per_rm = received.groupby("rm_code")["usable_qty"].sum()

    availability = stock_per_rm.add(received_per_rm, fill_value=0).fillna(0)
    if month_end is not None:
        inbound = _expected_inbound(data, as_of, month_end, rel_scale, rel_override)
        availability = availability.add(pd.Series(inbound), fill_value=0)
    return availability.fillna(0)


def _allocate_fifo(build_parts, available):
    """FIFO-allocate each RM's available stock to builds (by build_date, then plan_line_id)."""
    allocation = {}
    pools: Dict[str, float] = {}
    bp = build_parts.sort_values(["rm_code", "build_date", "plan_line_id"])
    for plid, rm, need in zip(bp["plan_line_id"], bp["rm_code"], bp["needed_qty"]):
        pool = pools.get(rm)
        if pool is None:
            pool = float(available.get(rm, 0.0))
        need = float(need)
        take = min(pool, need)
        allocation[(plid, rm)] = take
        pools[rm] = pool - take
    return allocation


def _fast_pct(plan, build_parts, builds_with_bom, available, built_total):
    """Headline score (percent) only - same maths as the full run, no detail.
    Used to re-score cheaply for each 'what if this part were fixed'."""
    alloc = _allocate_fifo(build_parts, available)
    rd: Dict[str, float] = {}
    for plid, rm, need in zip(build_parts["plan_line_id"], build_parts["rm_code"], build_parts["needed_qty"]):
        need = float(need)
        r = min(1.0, alloc.get((plid, rm), 0.0) / need) if need > 0 else 1.0
        rd[plid] = min(rd.get(plid, 1.0), r)
    rd = {k: round(v, 4) for k, v in rd.items()}  # same rounding as the detailed path
    open_qty = weighted = 0.0
    for plid, q in zip(plan["plan_line_id"], plan["planned_qty"]):
        if q <= 0:
            continue
        open_qty += q
        weighted += (rd.get(plid, 0.0) if plid in builds_with_bom else 0.0) * q
    month = built_total + open_qty
    return (built_total + weighted) / month * 100 if month > 0 else 0.0


def _score_builds(plan, build_parts, builds_with_bom, allocation, available,
                  unit_price_index, owners):
    builds = []
    total_planned_qty = 0.0
    total_weighted_readiness = 0.0
    value_at_risk = 0.0

    parts_by_build = {k: g for k, g in build_parts.groupby("plan_line_id")}
    for _, b in plan.iterrows():
        plid = b["plan_line_id"]
        parts = parts_by_build.get(plid, build_parts.iloc[0:0])
        planned_qty = float(b["planned_qty"])

        if planned_qty <= 0:  # fully built already
            builds.append(BuildReadiness(
                plid, b["build_date"], b["so_id"], b["fg_code"],
                0.0, 1.0, _value(b, unit_price_index), None, None, 0.0, []))
            continue

        if plid not in builds_with_bom:
            builds.append(BuildReadiness(
                plid, b["build_date"], b["so_id"], b["fg_code"],
                planned_qty, 0.0, _value(b, unit_price_index),
                None, "BOM not approved", planned_qty, []))
            total_planned_qty += planned_qty
            continue

        part_details = []
        build_readiness = 1.0
        bottleneck_part = None
        bottleneck_reason = None
        max_deficit = 0.0
        for _, p in parts.iterrows():
            rm = p["rm_code"]
            needed = float(p["needed_qty"])
            allocated = float(allocation.get((plid, rm), 0.0))
            readiness_part = min(1.0, allocated / needed) if needed > 0 else 1.0
            deficit = needed - allocated
            reason = None
            if readiness_part < 1.0:
                reason = (REASON_NONE if available.get(rm, 0) == 0 else REASON_SHORT)
            part_details.append({
                "rm_code": rm, "needed_qty": needed, "allocated_qty": allocated,
                "readiness": round(readiness_part, 4), "deficit_qty": round(deficit, 2),
                "reason": reason,
            })
            if readiness_part < build_readiness:
                build_readiness = readiness_part
                bottleneck_part = rm
                bottleneck_reason = reason or "short supply"
                max_deficit = deficit

        build_readiness = round(build_readiness, 4)
        value = _value(b, unit_price_index)
        builds.append(BuildReadiness(
            plid, b["build_date"], b["so_id"], b["fg_code"],
            planned_qty, build_readiness, value, bottleneck_part,
            bottleneck_reason, round(max_deficit, 2), part_details))

        total_planned_qty += planned_qty
        total_weighted_readiness += build_readiness * planned_qty
        price = _unit_price_from_build(b, unit_price_index)
        if price is not None:
            value_at_risk += (1 - build_readiness) * planned_qty * price

    return builds, total_planned_qty, total_weighted_readiness, value_at_risk


def _by_day(builds, unit_price_index):
    """Per build day: built, ready now, expected (inbound credit) and short quantities."""
    rows = []
    for b in builds:
        price = _unit_price_from_build(b, unit_price_index) or 0
        rem = b.planned_qty
        ready_total = b.readiness * rem
        ready_now = min(b.readiness_now, b.readiness) * rem
        rows.append({
            "date": str(b.build_date.date()),
            "original": b.original_qty, "built": b.built_qty,
            "ready_now": ready_now, "expected": ready_total - ready_now,
            "short": rem - ready_total,
            "value_at_risk": (rem - ready_total) * price,
        })
    by_day = []
    if rows:
        df = pd.DataFrame(rows)
        for date, g in df.groupby("date"):
            orig = g["original"].sum()
            by_day.append({
                "date": date,
                "score": round((g["built"].sum() + g["ready_now"].sum() + g["expected"].sum()) / orig, 4) if orig else 0,
                "planned_qty": round(orig, 2),
                "built_qty": round(g["built"].sum(), 2),
                "ready_now_qty": round(g["ready_now"].sum(), 2),
                "expected_qty": round(g["expected"].sum(), 2),
                "short_qty": round(g["short"].sum(), 2),
                "value_at_risk": round(g["value_at_risk"].sum(), 2),
            })
    by_day.sort(key=lambda d: d["date"])
    return by_day


def _empty_result(as_of_date, message):
    return {
        "as_of_date": as_of_date,
        "overall_score": 0.0,
        "overall_score_percent": 0.0,
        "total_planned_qty": 0.0,
        "value_at_risk": 0.0,
        "num_builds": 0,
        "num_at_risk": 0,
        "builds": [],
        "by_day": [],
        "chase_list": [],
        "message": message,
        "parameters": {},
    }


def _value(b, unit_price_index):
    price = _unit_price_from_build(b, unit_price_index)
    if price is None:
        return None
    return float(b["planned_qty"]) * price


def _unit_price_from_build(b, unit_price_index):
    """Unit price for a plan row (Series/dict) or a BuildReadiness object."""
    try:
        if hasattr(b, "so_id"):
            key = (b.so_id, b.fg_code)
        else:
            key = (b["so_id"], b["fg_code"])
        return unit_price_index.get(key)
    except Exception:
        return None


def _build_chase_list(builds, owners, unit_price_index, as_of):
    """One chase action per bottleneck part, ranked by business impact."""
    actions = []
    for b in builds:
        if b.readiness >= 1 or b.planned_qty <= 0:
            continue
        for p in b.parts:
            if p["readiness"] >= 1 or not p["reason"]:
                continue
            rm = p["rm_code"]
            price = _unit_price_from_build(b, unit_price_index) or 0
            deficit = p["deficit_qty"]
            fg_short = b.planned_qty * (1 - p["readiness"])     # finished units this part holds back
            urgency_days = max((b.build_date - as_of).days, 0)  # 0 = due/overdue today
            impact = fg_short * price / max(1, urgency_days)    # sooner build = bigger impact
            owner_info = owners.get(rm, {})
            actions.append({
                "so_id": b.so_id,
                "fg_code": b.fg_code,
                "build_date": str(b.build_date.date()),
                "rm_code": rm,
                "deficit_qty": round(deficit, 2),
                "fg_units_short": round(fg_short, 2),
                "value_at_stake": round(fg_short * price, 2),
                "urgency_days": urgency_days,
                "impact_score": round(impact, 2),
                "reason": p["reason"],
                "suggested_action": _suggest_action(p["reason"]),
                "owner": owner_info.get("buyer", "Procurement team"),
                "vendor_id": owner_info.get("vendor_id"),
                "po_id": owner_info.get("po_id"),
                "severity": _severity(urgency_days, deficit),
            })
    actions.sort(key=lambda a: a["impact_score"], reverse=True)
    return actions


def _fmt_date(ts) -> str:
    """'26 Nov' (no strftime %-d, which Windows lacks)."""
    return f"{ts.day} {ts.strftime('%b')}"


def _suggest_action(reason):
    if reason == "BOM not approved":
        return "Approve BOM before parts can be ordered"
    if reason == REASON_NONE:
        return "Raise PO / confirm stock with supplier"
    return "Expedite supplier delivery or split shipment"


def _severity(urgency_days, deficit):
    if urgency_days <= 7:
        return "Critical"
    if urgency_days <= 14:
        return "Warning"
    return "Watch"


def _build_to_dict(b):
    return {
        "plan_line_id": b.plan_line_id,
        "build_date": str(b.build_date.date()),
        "so_id": b.so_id,
        "fg_code": b.fg_code,
        "planned_qty": b.planned_qty,
        "original_qty": b.original_qty,
        "built_qty": b.built_qty,
        "product_name": b.product_name,
        "category": b.category,
        "readiness_now": b.readiness_now,
        "readiness": b.readiness,
        "readiness_percent": round(b.readiness * 100, 2),
        "value": round(b.value, 2) if b.value is not None else None,
        "bottleneck_part": b.bottleneck_part,
        "bottleneck_reason": b.bottleneck_reason,
        "deficit_qty": b.deficit_qty,
        "parts": b.parts,
    }


def _chase_groups(builds, owners, unit_price_index, as_of, available, reliability,
                  base_pct, rerun, max_rerun=10):
    """One chase action per part: what it holds back, who owns it, and the
    score points gained if it were fully fixed (measured by re-scoring)."""
    total_need: Dict[str, float] = {}   # what every open build needs of each part
    for b in builds:
        if b.planned_qty > 0:
            for p in b.parts:
                total_need[p["rm_code"]] = total_need.get(p["rm_code"], 0.0) + p["needed_qty"]
    groups: Dict[str, dict] = {}
    for b in builds:
        if b.planned_qty <= 0 or b.readiness >= 1:
            continue
        price = _unit_price_from_build(b, unit_price_index) or 0
        for p in b.parts:
            if p["readiness"] >= 1 or not p["reason"]:
                continue
            g = groups.setdefault(p["rm_code"], {
                "rm_code": p["rm_code"], "build_ids": [], "deficit_qty": 0.0,
                "fg_units_short": 0.0, "value_at_stake": 0.0,
                "first_build": b.build_date, "products": set(),
            })
            short = b.planned_qty * (1 - p["readiness"])
            g["build_ids"].append(b.plan_line_id)
            g["deficit_qty"] += p["deficit_qty"]
            g["fg_units_short"] += short
            g["value_at_stake"] += short * price
            g["first_build"] = min(g["first_build"], b.build_date)
            g["products"].add(b.product_name or b.fg_code)

    out = []
    for rm, g in groups.items():
        o = owners.get(rm)
        first = g["first_build"]
        urgency = max((first - as_of).days, 0)
        have = float(available.get(rm, 0.0))
        vendor = o.get("vendor_id") if o else None
        promised = o.get("promised_date") if o else None
        if not o or o.get("open_po_qty", 0) <= 0:
            reason = "No open purchase order for this part"
            action = "Raise a PO, or confirm where this part is stocked from"
        elif pd.notna(promised) and promised > first:
            reason = f"Supplier promised {_fmt_date(promised)}, after the first build that needs it ({_fmt_date(first)})"
            action = "Ask the supplier to pull the delivery forward or split the shipment"
        else:
            rel = reliability.get(vendor)
            tail = f"; vendor has delivered on time {rel:.0%} of the time" if rel is not None else ""
            reason = f"Open PO due {_fmt_date(promised) if pd.notna(promised) else 'on an unknown date'}{tail}"
            action = "Expedite and get a firm delivery date"
        out.append({
            "rm_code": rm,
            "builds_blocked": len(g["build_ids"]),
            "build_ids": g["build_ids"],
            "products": sorted(g["products"]),
            "needed_qty": round(total_need.get(rm, 0.0), 2),
            "available_qty": round(have, 2),
            "deficit_qty": round(g["deficit_qty"], 2),
            "fg_units_short": round(g["fg_units_short"], 2),
            "value_at_stake": round(g["value_at_stake"], 2),
            "first_build": str(first.date()),
            "urgency_days": urgency,
            "severity": _severity(urgency, g["deficit_qty"]),
            "reason": reason,
            "suggested_action": action,
            "owner": o["buyer"] if o else "Procurement team",
            "vendor_id": vendor,
            "po_id": o["po_id"] if o and o.get("open_po_qty", 0) > 0 else None,
            "promised_date": str(promised.date()) if o and pd.notna(promised) else None,
            "points_if_fixed": None,
        })
    out.sort(key=lambda x: x["value_at_stake"], reverse=True)
    for item in out[:max_rerun]:
        item["points_if_fixed"] = round(rerun({item["rm_code"]: item["deficit_qty"]}) - base_pct, 2)
    out.sort(key=lambda x: (-(x["points_if_fixed"] if x["points_if_fixed"] is not None else -1), -x["value_at_stake"]))
    return out
