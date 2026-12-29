from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from app.db import read_db, write_db
from app.services.fx import FxLookupCache, sync_fx_rates, upsert_fx_rates
from app.services.snapshot import merge_saved_portfolio
from app.services.snaptrade_client import load_portfolio, normalize_position


def test_snaptrade_position_normalization_and_options_multiplier() -> None:
    # Stock / ETF
    etf = normalize_position(
        {
            "units": 10,
            "price": 250.5,
            "cost_basis": 200.0,
            "instrument": {"symbol": "VTI", "kind": "etf", "description": "Index ETF"},
            "tax_lots": [{"original_purchase_date": "2025-02-01T00:00:00Z", "quantity": 10, "cost_basis": 2000.0}],
        }
    )
    assert etf["value"]["amount"] == pytest.approx(2505.0)
    assert etf["costBasis"]["amount"] == pytest.approx(2000.0)
    assert etf["acquiredDate"] == "2025-02-01"

    # Option uses contract multiplier
    opt = normalize_position(
        {
            "units": 2,
            "price": 3.5,
            "cost_basis": 2.0,
            "instrument": {"symbol": "OPT1", "kind": "option", "multiplier": 100, "description": "Call Option"},
        }
    )
    assert opt["value"]["amount"] == pytest.approx(700.0)
    assert opt["costBasis"]["amount"] == pytest.approx(400.0)

    # Unsupported derivative kind leaves value unavailable (None) rather than guessing
    fut = normalize_position(
        {
            "units": 1,
            "price": 5000.0,
            "instrument": {"symbol": "ES", "kind": "future", "description": "Future"},
        }
    )
    assert fut["value"]["amount"] is None


def test_load_portfolio_partial_failure_and_merge_saved() -> None:
    class FakeResp:
        def __init__(self, body):
            self.body = body

    class FakeAccountInfo:
        def list_user_accounts(self, timeout: float):
            return FakeResp(
                [
                    {
                        "id": "a1",
                        "brokerage_authorization": "c1",
                        "name": "Broker A",
                        "institution_name": "Inst A",
                        "number": "99990001",
                        "balance": {"total": {"amount": 1000.0}},
                    }
                ]
            )

        def get_user_account_balance(self, account_id: str, timeout: float):
            return FakeResp([{"cash": 250.0}])

        def get_all_account_positions(self, account_id: str, timeout: float):
            raise RuntimeError("transient outage")

    class FakeConnections:
        def list_brokerage_authorizations(self, timeout: float):
            return FakeResp([{"id": "c1", "brokerage": {"display_name": "Inst A"}, "disabled": False}])

    class FakeClient:
        account_information = FakeAccountInfo()
        connections = FakeConnections()

    loaded = load_portfolio(FakeClient())
    assert loaded["accounts"]["error"] is None
    assert loaded["details"][0]["balances"]["data"] == [{"amount": 250.0}]
    assert loaded["details"][0]["positions"]["error"] is not None

    # Merging with a prior good snapshot retains prior positions with error notice
    previous = {
        **loaded,
        "details": [
            {
                **loaded["details"][0],
                "positions": {
                    "data": {"asOf": "2026-12-27T20:00:00Z", "rows": [{"symbol": "VTI"}]},
                    "error": None,
                    "retrievedAt": "2026-12-27T22:00:00Z",
                },
            }
        ],
    }
    merged = merge_saved_portfolio(loaded, previous)
    assert merged["details"][0]["positions"]["data"]["rows"] == [{"symbol": "VTI"}]
    assert merged["details"][0]["positions"]["error"] is not None


def test_fx_sync_and_weekend_lookup(temp_db: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "base": "USD",
                "rates": {
                    "2026-12-29": {"JPY": 156.25},
                    "2026-12-30": {"JPY": 157.50},
                },
            },
        )

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as mock_http:
        res = sync_fx_rates(start_date=date(2026, 12, 29), trigger="manual", client=mock_http)

    assert res["status"] == "success"
    assert res["inserted"] == 2

    with write_db(temp_db) as conn:
        ins, upd = upsert_fx_rates(conn, {date(2026, 12, 30): Decimal("157.75")})
        assert (ins, upd) == (0, 1)

    with read_db(temp_db) as conn:
        fx = FxLookupCache(conn)
        assert fx.latest == pytest.approx(157.75)
        # Weekend / future date falls back to nearest prior available rate
        assert fx.rate_on_or_before("2026-12-31") == pytest.approx(157.75)
        assert fx.rate_on_or_before("2026-11-15") == pytest.approx(150.0)
        # Date before earliest falls back to earliest rate
        assert fx.rate_on_or_before("2020-01-01") == pytest.approx(150.0)
