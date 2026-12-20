"""Pydantic request/response schemas for the Plan Readiness API."""
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ScoreRequest(BaseModel):
    as_of_date: str = Field("2026-12-15", description="Readiness as-of date (YYYY-MM-DD).")
    plan_version: Optional[str] = Field(
        None, description="Filter to a single plan version, e.g. '2026-12 final'."
    )
    period_month: Optional[str] = Field(
        None, description="Restrict builds to a calendar month, e.g. '2026-12'."
    )


class WhatIfRequest(ScoreRequest):
    extra_stock: Dict[str, float] = Field(
        default_factory=dict,
        description="Hypothetical extra usable stock per RM code, e.g. {'RM-GLS-60B': 1200}.",
    )
    reliability_scale: float = Field(1.0, description="Multiply every vendor's on-time rate (0 to 1 after capping).")
    vendor_reliability: Dict[str, float] = Field(
        default_factory=dict, description="Set specific vendors' on-time rate, e.g. {'V03': 0.9}.")


class HealthResponse(BaseModel):
    status: str
    tables_loaded: int
    as_of: str


class ScoreResponse(BaseModel):
    as_of_date: str
    plan_version: Optional[str] = None
    period_month: Optional[str] = None
    message: Optional[str] = None
    overall_score: float
    overall_score_percent: float
    confirmed_score_percent: Optional[float] = None
    built_qty: float = 0.0
    stock_snapshot_date: Optional[str] = None
    stock_age_days: Optional[int] = None
    chase_groups: List[Dict[str, Any]] = []
    total_planned_qty: float
    value_at_risk: float
    num_builds: int
    num_at_risk: int
    builds: List[Dict[str, Any]]
    by_day: List[Dict[str, Any]]
    chase_list: List[Dict[str, Any]]
    parameters: Dict[str, str]


class ChaseItem(BaseModel):
    so_id: str
    fg_code: str
    build_date: str
    rm_code: str
    deficit_qty: float
    value_at_stake: float
    urgency_days: int
    impact_score: float
    reason: str
    suggested_action: str
    owner: str
    vendor_id: Optional[str]
    po_id: Optional[str]
    severity: str


class WhatIfResponse(BaseModel):
    base_score: float
    whatif_score: float
    delta_points: float
    extra_stock: Dict[str, float]
    reliability_scale: float = 1.0
    vendor_reliability: Dict[str, float] = {}