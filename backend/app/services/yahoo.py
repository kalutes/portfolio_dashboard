from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote as url_quote

import httpx

from app.config import settings


@dataclass(frozen=True)
class Quote:
    price: float
    as_of: str
    retrieved_at: str


def parse_yahoo_quote(
    payload: Any,
    expected_symbol: str,
    now: datetime | None = None,
) -> Quote:
    if not isinstance(payload, dict):
        raise ValueError("Invalid quote response")
    chart = payload.get("chart")
    if not isinstance(chart, dict):
        raise ValueError("Invalid quote response")
    result = chart.get("result")
    if chart.get("error") or not isinstance(result, list) or len(result) != 1 or not isinstance(result[0], dict):
        raise ValueError("Quote unavailable")
    meta = result[0].get("meta")
    if not isinstance(meta, dict):
        raise ValueError("Invalid quote response")

    symbol = meta.get("symbol")
    if not isinstance(symbol, str) or symbol.upper() != expected_symbol.upper():
        raise ValueError("Unexpected quote symbol")

    price = meta.get("regularMarketPrice")
    if not isinstance(price, (int, float)) or isinstance(price, bool) or not math.isfinite(price) or price <= 0:
        raise ValueError("Invalid quote price")

    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)

    market_time = meta.get("regularMarketTime")
    if (
        not isinstance(market_time, (int, float))
        or isinstance(market_time, bool)
        or not math.isfinite(market_time)
        or market_time <= 0
        or market_time > ref.timestamp() + 300
    ):
        raise ValueError("Invalid quote time")

    as_of_dt = datetime.fromtimestamp(float(market_time), tz=timezone.utc)
    return Quote(
        price=float(price),
        as_of=as_of_dt.isoformat().replace("+00:00", "Z"),
        retrieved_at=ref.isoformat().replace("+00:00", "Z"),
    )


def get_yahoo_quote(symbol: str, client: httpx.Client | None = None) -> Quote:
    url = f"https://query2.finance.yahoo.com/v8/finance/chart/{url_quote(symbol, safe='')}?interval=1d&range=5d"
    owns_client = client is None
    http = client or httpx.Client(
        timeout=settings.yahoo_timeout_seconds,
        follow_redirects=False,
    )
    try:
        resp = http.get(
            url,
            headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
        )
        if resp.status_code != 200:
            raise RuntimeError("Yahoo quote request failed")
        return parse_yahoo_quote(resp.json(), symbol)
    finally:
        if owns_client:
            http.close()
