from __future__ import annotations

from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel

from app.services import analytics, tags

_READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
_WRITE_IDEMPOTENT = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)
_WRITE_DESTRUCTIVE = ToolAnnotations(
    read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=False
)


class AssetTagSpec(BaseModel):
    symbol: str
    asset_class: str
    region: str | None = None
    theme: str | None = None
    notes: str | None = None


mcp_server = MCPServer(
    name="portfolio",
    title="Portfolio Investment MCP",
    instructions=(
        "Personal investment portfolio tracker (brokerage accounts via SnapTrade + manual holdings, "
        "cost basis, unrealized gains, frozen daily historical valuations, and trade history) supporting USD and JPY. "
        "CROSS-MCP NET WORTH GUIDELINE: Pair with the `cashflow` MCP server for complete personal finance analysis. "
        "There is NO double-counting between servers: `cashflow` tracks bank checking/savings/credit cards and spending, "
        "while `portfolio` tracks brokerage cash and investment holdings. "
        "Total Liquid Net Worth = cashflow.get_financial_overview(currency).total_bank_cash + "
        "portfolio.get_portfolio_overview(currency).total_value. "
        "Pass the same `currency` ('USD' or 'JPY') to both servers to aggregate cleanly without manual FX conversion. "
        "Use `get_monthly_trade_activity` alongside `cashflow.get_monthly_cashflow` to compare monthly cash surplus "
        "against capital deployed into investments. "
        "READ-ONLY CORE & ASSET TAGS OVERLAY: Core brokerage holdings, cost basis, frozen daily history, and trades "
        "are strictly read-only. You may manage the `asset_tags` classification overlay (`symbol -> asset_class, region, theme`) "
        "to enable true asset-class allocation analysis via `get_allocation(group_by='asset_class')`. "
        "Always call `list_asset_tags()` and `list_untagged_symbols()` first to maintain a clean, consistent taxonomy "
        "(e.g. 'US Equity', 'International Equity', 'Fixed Income', 'Crypto', 'Alternatives', 'Cash')."
    ),
)


# --- Read-only Portfolio Analytics & Discovery Tools ---


@mcp_server.tool(annotations=_READ_ONLY)
def get_portfolio_overview(currency: Literal["USD", "JPY"] = "USD") -> dict[str, Any]:
    """Get total portfolio value, invested value, brokerage cash, total cost basis & unrealized gain/loss, account summaries, latest USD/JPY FX rate, tagging coverage, and sync status."""
    return analytics.get_portfolio_overview(currency=currency)


@mcp_server.tool(annotations=_READ_ONLY)
def get_allocation(
    group_by: Literal["symbol", "account", "institution", "kind", "asset_class"] = "symbol",
    currency: Literal["USD", "JPY"] = "USD",
    include_cash: bool = True,
) -> dict[str, Any]:
    """Get consolidated portfolio weights, values, cost basis, unrealized gain/loss, estimated-basis flags, and concentration metrics (top-1/3/5 weight & HHI) grouped by symbol, account, institution, instrument kind, or asset_class."""
    return analytics.get_allocation_report(group_by=group_by, currency=currency, include_cash=include_cash)


@mcp_server.tool(annotations=_READ_ONLY)
def list_holdings(
    account: str | None = None,
    symbol: str | None = None,
    asset_class: str | None = None,
    include_excluded: bool = False,
    include_lots: bool = False,
    currency: Literal["USD", "JPY"] = "USD",
) -> dict[str, Any]:
    """List granular positions across brokerage and manual accounts with units, price, value, cost basis, unrealized gain/loss, asset tags, and optional tax-lot breakdown."""
    return analytics.list_holdings_report(
        account=account,
        symbol=symbol,
        asset_class=asset_class,
        include_excluded=include_excluded,
        include_lots=include_lots,
        currency=currency,
    )


@mcp_server.tool(annotations=_READ_ONLY)
def get_portfolio_history(
    start_date: str | None = None,
    end_date: str | None = None,
    granularity: Literal["daily", "weekly", "monthly"] = "monthly",
    currency: Literal["USD", "JPY"] = "USD",
) -> dict[str, Any]:
    """Get historical portfolio valuation time series (YYYY-MM-DD bounds) with period change, peak, and max drawdown stats. Defaults to 'monthly' granularity for compact multi-year analysis; use 'daily' for short windows."""
    return analytics.get_portfolio_history(
        start_date=start_date,
        end_date=end_date,
        granularity=granularity,
        currency=currency,
    )


@mcp_server.tool(annotations=_READ_ONLY)
def get_historical_snapshot(
    date: str,
    currency: Literal["USD", "JPY"] = "USD",
) -> dict[str, Any]:
    """Get the exact consolidated holdings, quantities, values, and valuation methods recorded on a specific historical date (YYYY-MM-DD)."""
    snap = analytics.get_historical_snapshot(date, currency=currency)
    if snap is None:
        return {"found": False, "day": date, "error": "No historical snapshot recorded for this date."}
    return {"found": True, **snap}


@mcp_server.tool(annotations=_READ_ONLY)
def compare_portfolio_dates(
    date_a: str,
    date_b: str,
    currency: Literal["USD", "JPY"] = "USD",
) -> dict[str, Any]:
    """Compare portfolio snapshots on two dates (YYYY-MM-DD): total value delta, added/removed symbols, and top position value movers (date_b minus date_a)."""
    return analytics.compare_portfolio_dates(date_a=date_a, date_b=date_b, currency=currency)


@mcp_server.tool(annotations=_READ_ONLY)
def search_trades(
    start_date: str | None = None,
    end_date: str | None = None,
    symbol: str | None = None,
    account: str | None = None,
    side: Literal["BUY", "SELL"] | None = None,
    query: str | None = None,
    limit: int = 100,
    currency: Literal["USD", "JPY"] = "USD",
) -> dict[str, Any]:
    """Search recorded historical buys and sells with date/symbol/account/side filters plus bought, sold, and net deployed totals."""
    return analytics.search_trades_report(
        start_date=start_date,
        end_date=end_date,
        symbol=symbol,
        account=account,
        side=side,
        query=query,
        limit=limit,
        currency=currency,
    )


@mcp_server.tool(annotations=_READ_ONLY)
def get_monthly_trade_activity(
    months: int = 12,
    currency: Literal["USD", "JPY"] = "USD",
) -> dict[str, Any]:
    """Get monthly (YYYY-MM) buy/sell/net capital deployed totals aligned with cashflow.get_monthly_cashflow for savings vs. investment rate analysis."""
    return analytics.get_monthly_trade_activity(months=months, currency=currency)


@mcp_server.tool(annotations=_READ_ONLY)
def get_sync_health() -> dict[str, Any]:
    """Check brokerage connection health, last snapshot & FX sync times, stale carried-forward sources, account exclusions, trade account links, and pending trade review items."""
    return analytics.get_sync_health()


@mcp_server.tool(annotations=_READ_ONLY)
def list_asset_tags() -> list[dict[str, Any]]:
    """List all defined symbol asset classification tags (asset_class, region, theme, notes)."""
    return tags.list_asset_tags()


@mcp_server.tool(annotations=_READ_ONLY)
def list_untagged_symbols(currency: Literal["USD", "JPY"] = "USD") -> dict[str, Any]:
    """List current non-cash portfolio symbols without an asset_tags classification, ranked by market value."""
    return analytics.list_untagged_symbols(currency=currency)


# --- Scoped Asset Classification Overlay Write Tools (never mutate holdings/history/trades) ---


@mcp_server.tool(annotations=_WRITE_IDEMPOTENT)
def upsert_asset_tags(items: list[AssetTagSpec]) -> dict[str, Any]:
    """Create or update symbol asset classification tags in batch (e.g. symbol='VTI', asset_class='US Equity', region='US', theme='Broad Index'). Never mutates brokerage holdings or history."""
    saved = tags.upsert_asset_tags_batch([item.model_dump() for item in items])
    return {"saved_count": len(saved), "tags": saved}


@mcp_server.tool(annotations=_WRITE_DESTRUCTIVE)
def delete_asset_tag(symbol: str) -> dict[str, Any]:
    """Remove an asset classification tag for a symbol (never modifies holdings or history)."""
    deleted = tags.delete_asset_tag(symbol)
    return {"symbol": symbol.strip().upper(), "deleted": deleted}


def create_mcp_http_app():
    """Build the Streamable HTTP Starlette app suitable for LAN / TrueNAS hosting at /mcp."""
    return mcp_server.streamable_http_app(
        streamable_http_path="/mcp",
        host="0.0.0.0",
        stateless_http=True,
        json_response=True,
    )
