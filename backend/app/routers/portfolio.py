from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query

from app.services import analytics
from app.services.allocation import AllocationGroupBy
from app.services.money import DisplayCurrency

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])


@router.get("/overview")
def overview(currency: DisplayCurrency = Query(default="USD")) -> dict[str, Any]:
    return analytics.get_portfolio_overview(currency=currency)


@router.get("/allocation")
def allocation(
    group_by: AllocationGroupBy = Query(default="symbol"),
    currency: DisplayCurrency = Query(default="USD"),
    include_cash: bool = Query(default=True),
) -> dict[str, Any]:
    return analytics.get_allocation_report(group_by=group_by, currency=currency, include_cash=include_cash)


@router.get("/holdings")
def holdings(
    account: str | None = Query(default=None),
    symbol: str | None = Query(default=None),
    asset_class: str | None = Query(default=None),
    include_excluded: bool = Query(default=False),
    include_lots: bool = Query(default=True),
    currency: DisplayCurrency = Query(default="USD"),
) -> dict[str, Any]:
    return analytics.list_holdings_report(
        account=account,
        symbol=symbol,
        asset_class=asset_class,
        include_excluded=include_excluded,
        include_lots=include_lots,
        currency=currency,
    )


@router.get("/history")
def history(
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    granularity: Literal["daily", "weekly", "monthly"] = Query(default="daily"),
    currency: DisplayCurrency = Query(default="USD"),
) -> dict[str, Any]:
    try:
        return analytics.get_portfolio_history(
            start_date=start_date,
            end_date=end_date,
            granularity=granularity,
            currency=currency,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/history/{day}")
def historical_day(
    day: str,
    currency: DisplayCurrency = Query(default="USD"),
) -> dict[str, Any]:
    try:
        detail = analytics.get_historical_snapshot(day, currency=currency)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if detail is None:
        raise HTTPException(status_code=404, detail="No history for this date.")
    return detail
