from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.services import analytics, trades
from app.services.money import DisplayCurrency

router = APIRouter(prefix="/api/trades", tags=["trades"])


class TradeLinkBody(BaseModel):
    account_id: str
    account: str
    institution: str
    covered_through: str


@router.get("")
def list_trades(
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    symbol: str | None = Query(default=None),
    account: str | None = Query(default=None),
    side: Literal["BUY", "SELL"] | None = Query(default=None),
    query: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    currency: DisplayCurrency = Query(default="USD"),
) -> dict[str, Any]:
    try:
        return analytics.search_trades_report(
            start_date=start_date,
            end_date=end_date,
            symbol=symbol,
            account=account,
            side=side,
            query=query,
            limit=limit,
            offset=offset,
            currency=currency,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/monthly")
def monthly_trades(
    months: int = Query(default=12, ge=1, le=120),
    currency: DisplayCurrency = Query(default="USD"),
) -> dict[str, Any]:
    return analytics.get_monthly_trade_activity(months=months, currency=currency)


@router.get("/links")
def get_links() -> list[dict[str, str]]:
    return trades.list_trade_account_links()


@router.put("/links")
def upsert_link(body: TradeLinkBody) -> dict[str, str]:
    try:
        return trades.set_trade_account_link(
            body.account_id,
            body.account,
            body.institution,
            body.covered_through,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/links/{account_id}")
def delete_link(account_id: str) -> dict[str, Any]:
    deleted = trades.delete_trade_account_link(account_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Trade account link not found.")
    return {"deleted": True, "accountId": account_id}


@router.post("/replay")
def replay() -> dict[str, int]:
    return trades.replay_saved_activities()
