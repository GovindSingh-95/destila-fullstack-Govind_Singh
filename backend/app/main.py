"""FastAPI application: Plan Readiness Score API.

One-command start:  uvicorn app.main:app --reload   (from app/backend)
or                  python -m app.main
DB: SQLite by default (DATABASE_URL env switches to Postgres).
Data: CSVs are seeded into the DB on startup via app.etl.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import backtest, drilldown, etl, inbox, quality, score
from .database import engine, Base
from .schemas import (
    ChaseItem, HealthResponse, ScoreRequest, ScoreResponse, WhatIfRequest,
    WhatIfResponse,
)

# Built frontend (produced by `npm run build` in app/frontend). Served at "/" so
# `uvicorn app.main:app` alone is a complete, one-command app.
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"

app = FastAPI(title="Destila · Plan Readiness Score", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory cache of the loaded source tables (refreshed on /seed).
DATA: dict = {}


@app.on_event("startup")
def _startup() -> None:
    """Create tables and seed the database from the CSV extracts."""
    Base.metadata.create_all(bind=engine)
    global DATA
    DATA = etl.load_all()


@app.get("/health", response_model=HealthResponse)
def health():
    return {
        "status": "ok",
        "tables_loaded": len(DATA),
        "as_of": score.AS_OF_DEFAULT,
    }


@app.post("/seed")
def seed():
    """Re-load the CSV extracts into the database and refresh the in-memory cache."""
    global DATA
    DATA = etl.load_all()
    return {"seeded": True, "tables": len(DATA)}


def _compute(request: ScoreRequest, detail: bool = True) -> dict:
    return score.compute_readiness(
        as_of_date=request.as_of_date,
        plan_version=request.plan_version,
        period_month=request.period_month,
        data=DATA or None,
        detail=detail,
    )


@app.post("/score", response_model=ScoreResponse)
def compute_score(request: ScoreRequest):
    """Plan Readiness Score as of a date, with per-build detail and chase list."""
    try:
        result = _compute(request)
        # Cache for download endpoint
        app._last_score = {
            "as_of_date": result["as_of_date"],
            "overall_score": result["overall_score"],
            "overall_score_percent": result["overall_score_percent"],
            "total_planned_qty": result["total_planned_qty"],
            "value_at_risk": result["value_at_risk"],
            "num_builds": result["num_builds"],
            "num_at_risk": result["num_at_risk"],
            "chase_list": result["chase_list"],
            "parameters": result["parameters"],
        }
        return result
    except Exception as exc:  # pragma: no cover
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/score", response_model=ScoreResponse)
def compute_score_get(
    as_of_date: str = Query(score.AS_OF_DEFAULT),
    plan_version: Optional[str] = Query(None),
    period_month: Optional[str] = Query(None),
):
    result = _compute(ScoreRequest(
        as_of_date=as_of_date,
        plan_version=plan_version,
        period_month=period_month,
    ))
    # Cache for download endpoint
    app._last_score = {
        "as_of_date": result["as_of_date"],
        "overall_score": result["overall_score"],
        "overall_score_percent": result["overall_score_percent"],
        "total_planned_qty": result["total_planned_qty"],
        "value_at_risk": result["value_at_risk"],
        "num_builds": result["num_builds"],
        "num_at_risk": result["num_at_risk"],
        "chase_list": result["chase_list"],
        "parameters": result["parameters"],
    }
    return result


@app.get("/chase-list")
def chase_list(
    as_of_date: str = Query(score.AS_OF_DEFAULT),
    plan_version: Optional[str] = Query(None),
    period_month: Optional[str] = Query(None),
):
    """Ranked chase list: which part to chase first, with owner and severity."""
    result = _compute(ScoreRequest(
        as_of_date=as_of_date,
        plan_version=plan_version,
        period_month=period_month,
    ), detail=False)
    return result["chase_list"]


@app.get("/builds/{plan_line_id}")
def build_detail(plan_line_id: str,
                 as_of_date: str = Query(score.AS_OF_DEFAULT)):
    """Drill-down for a single planned build: parts, bottleneck, readiness."""
    result = _compute(ScoreRequest(as_of_date=as_of_date))
    for b in result["builds"]:
        if b["plan_line_id"] == plan_line_id:
            return b
    raise HTTPException(status_code=404, detail="Build not found")


@app.post("/what-if", response_model=WhatIfResponse)
def what_if(request: WhatIfRequest):
    """What-if: add hypothetical stock per RM and see the score change."""
    base = score.compute_readiness(
        as_of_date=request.as_of_date, plan_version=request.plan_version,
        period_month=request.period_month, data=DATA or None, headline_only=True)
    updated = score.compute_readiness(
        as_of_date=request.as_of_date,
        plan_version=request.plan_version,
        period_month=request.period_month,
        data=DATA or None,
        extra_stock=request.extra_stock or {},
        headline_only=True,
        reliability_scale=request.reliability_scale,
        reliability_override=request.vendor_reliability or None,
    )
    return {
        "base_score": base["overall_score_percent"],
        "whatif_score": updated["overall_score_percent"],
        "delta_points": round(updated["overall_score_percent"] - base["overall_score_percent"], 2),
        "extra_stock": request.extra_stock,
        "reliability_scale": request.reliability_scale,
        "vendor_reliability": request.vendor_reliability,
    }


@app.get("/sensitivity")
def sensitivity(as_of_date: str = Query(score.AS_OF_DEFAULT), period_month: Optional[str] = Query(None)):
    """How much the score depends on suppliers keeping their promises."""
    month = period_month or as_of_date[:7]
    vendor_ids = list(DATA["vendors"]["vendor_id"]) if "vendors" in DATA and not DATA["vendors"].empty else []
    scenarios = [
        ("No promised deliveries arrive", dict(reliability_scale=0.0)),
        ("Vendors half as reliable as their record", dict(reliability_scale=0.5)),
        ("Vendors as reliable as their record (the score)", dict()),
        ("Every vendor delivers on time", dict(reliability_override={v: 1.0 for v in vendor_ids})),
    ]
    out = []
    for label, kw in scenarios:
        r = score.compute_readiness(as_of_date, period_month=month, data=DATA or None, headline_only=True, **kw)
        out.append({"label": label, "score_percent": r["overall_score_percent"]})
    return {"as_of_date": as_of_date, "period_month": month, "scenarios": out}


@app.get("/inbox")
def value_chain_inbox():
    """The pack's Value Chain Inbox, with facet counts and a cross-check against the score."""
    return inbox.inbox_payload(DATA)


@app.get("/part/{rm_code}")
def part_drilldown(rm_code: str, as_of_date: str = Query(score.AS_OF_DEFAULT)):
    """Every PO line, receipt and stock count behind one part."""
    detail = drilldown.part_detail(DATA, rm_code, as_of_date)
    if detail is None:
        raise HTTPException(status_code=404, detail="Unknown part")
    return detail


@app.get("/backtest")
def backtest_month(month: Optional[str] = Query(None)):
    """Score a month using only what was known at its start; compare with actual output."""
    months = backtest.available_months(DATA)
    month = month or "2026-11"
    if month not in months:
        raise HTTPException(status_code=404, detail=f"No final plan for {month}")
    result = backtest.run_backtest(DATA, month)
    result["months"] = months
    return result


@app.get("/data-quality")
def data_quality(as_of_date: str = Query(score.AS_OF_DEFAULT)):
    return quality.build_report(DATA, as_of_date)


# ---- Serve the built SPA. API routes above are registered first and take
# precedence; everything else falls back to index.html (client-side routing). ----
app.mount(
    "/assets",
    StaticFiles(directory=str(FRONTEND_DIST / "assets")),
    name="assets",
)


@app.get("/", include_in_schema=False)
def root():
    return FileResponse(FRONTEND_DIST / "index.html")


@app.get("/download", include_in_schema=False)
def download_score():
    """Download the last computed score as JSON."""
    # Use a simple in-memory cache: last result keyed by session-less approach
    # We store it on the app state
    if not hasattr(app, "_last_score"):
        raise HTTPException(status_code=404, detail="No score computed yet")
    return JSONResponse(content=app._last_score)


@app.get("/{path:path}", include_in_schema=False)
def spa_fallback(path: str):
    return FileResponse(FRONTEND_DIST / "index.html")