from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.services import analytics
from app.services.fx import sync_fx_rates
from app.services.manual import load_manual_portfolio
from app.services.snapshot import run_snapshot_sync
from app.services.trades import sync_trades

router = APIRouter(prefix="/api/sync", tags=["sync"])


@router.get("/status")
def sync_status() -> dict[str, Any]:
    return analytics.get_sync_health()


@router.post("/snapshot")
def trigger_snapshot() -> dict[str, Any]:
    try:
        return run_snapshot_sync(trigger="manual", force_quotes=True)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/trades")
def trigger_trades() -> dict[str, Any]:
    try:
        return sync_trades(trigger="manual")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/fx")
def trigger_fx() -> dict[str, Any]:
    try:
        return sync_fx_rates(trigger="manual")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/quotes")
def trigger_manual_quotes() -> dict[str, Any]:
    result = load_manual_portfolio(force_quotes=True)
    if result.get("error"):
        raise HTTPException(status_code=500, detail=result["error"])
    return {"status": "ok", "accounts": len(result["details"])}


@router.post("/all")
def trigger_all() -> dict[str, Any]:
    out: dict[str, Any] = {}
    try:
        out["fx"] = sync_fx_rates(trigger="manual")
    except Exception as exc:
        out["fx"] = {"status": "failed", "error": str(exc)}
    try:
        out["snapshot"] = run_snapshot_sync(trigger="manual", force_quotes=True)
    except Exception as exc:
        out["snapshot"] = {"status": "failed", "error": str(exc)}
    try:
        out["trades"] = sync_trades(trigger="manual")
    except Exception as exc:
        out["trades"] = {"status": "failed", "error": str(exc)}
    return out
