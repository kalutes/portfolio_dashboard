from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.db import init_db, set_db_path_override, write_db


@pytest.fixture()
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create a fresh isolated SQLite DB with synthetic portfolio, history, trades, and FX data."""
    db_path = tmp_path / "portfolio.sqlite"
    set_db_path_override(db_path)
    monkeypatch.setattr(settings, "enable_scheduler", False)
    monkeypatch.setattr(settings, "app_password", "")
    monkeypatch.setattr(settings, "snaptrade_client_id", "")
    monkeypatch.setattr(settings, "snaptrade_consumer_key", "")
    init_db(db_path)

    # Seed synthetic dashboard_state, historical valuations, trades, FX rates, and manual holdings
    sample_dashboard = {
        "accounts": {
            "data": [
                {
                    "id": "acct-broker-1",
                    "connectionId": "conn-1",
                    "name": "Sample Brokerage",
                    "institution": "Example Broker",
                    "suffix": "1234",
                    "type": "Individual",
                    "total": {"amount": 25000.0},
                    "holdingsAt": "2026-12-28T20:00:00Z",
                    "holdingsUnavailable": False,
                    "syncing": False,
                },
                {
                    "id": "acct-dup-2",
                    "connectionId": "conn-1",
                    "name": "Duplicate Account",
                    "institution": "Example Broker",
                    "suffix": "5678",
                    "type": "Individual",
                    "total": {"amount": 25000.0},
                    "holdingsAt": "2026-12-28T20:00:00Z",
                    "holdingsUnavailable": False,
                    "syncing": False,
                },
            ],
            "error": None,
            "retrievedAt": "2026-12-28T22:00:00Z",
        },
        "connections": {
            "data": [{"id": "conn-1", "name": "Example Broker", "status": "Connected"}],
            "error": None,
            "retrievedAt": "2026-12-28T22:00:00Z",
        },
        "details": [
            {
                "account": {
                    "id": "acct-broker-1",
                    "connectionId": "conn-1",
                    "name": "Sample Brokerage",
                    "institution": "Example Broker",
                    "suffix": "1234",
                    "type": "Individual",
                    "total": {"amount": 25000.0},
                    "holdingsAt": "2026-12-28T20:00:00Z",
                    "holdingsUnavailable": False,
                    "syncing": False,
                },
                "balances": {
                    "data": [{"amount": 2000.0}],
                    "error": None,
                    "retrievedAt": "2026-12-28T22:00:00Z",
                },
                "positions": {
                    "data": {
                        "asOf": "2026-12-28T20:00:00Z",
                        "rows": [
                            {
                                "symbol": "VTI",
                                "costBasis": {"amount": 15000.0},
                                "acquiredDate": "2024-01-15",
                                "lots": [
                                    {"date": "2024-01-15", "quantity": 100.0, "costBasis": {"amount": 15000.0}}
                                ],
                                "cashEquivalent": False,
                                "description": "Total Stock Market ETF",
                                "kind": "etf",
                                "units": 100.0,
                                "price": {"amount": 180.0},
                                "value": {"amount": 18000.0},
                            },
                            {
                                "symbol": "VXUS",
                                "costBasis": {"amount": None},
                                "acquiredDate": None,
                                "lots": [
                                    {"date": "2025-03-01", "quantity": 50.0, "costBasis": {"amount": 2200.0}},
                                    {"date": "2025-06-01", "quantity": 50.0, "costBasis": {"amount": None}},
                                ],
                                "cashEquivalent": False,
                                "description": "Total International ETF",
                                "kind": "etf",
                                "units": 100.0,
                                "price": {"amount": 50.0},
                                "value": {"amount": 5000.0},
                            },
                            {
                                "symbol": "SPAXX",
                                "costBasis": {"amount": 2000.0},
                                "acquiredDate": None,
                                "lots": [],
                                "cashEquivalent": True,
                                "description": "Money Market",
                                "kind": "mutualfund",
                                "units": 2000.0,
                                "price": {"amount": 1.0},
                                "value": {"amount": 2000.0},
                            },
                        ],
                    },
                    "error": None,
                    "retrievedAt": "2026-12-28T22:00:00Z",
                },
            },
            {
                "account": {
                    "id": "acct-dup-2",
                    "connectionId": "conn-1",
                    "name": "Duplicate Account",
                    "institution": "Example Broker",
                    "suffix": "5678",
                    "type": "Individual",
                    "total": {"amount": 25000.0},
                    "holdingsAt": "2026-12-28T20:00:00Z",
                    "holdingsUnavailable": False,
                    "syncing": False,
                },
                "balances": {"data": [{"amount": 2000.0}], "error": None, "retrievedAt": "2026-12-28T22:00:00Z"},
                "positions": {"data": {"asOf": "2026-12-28T20:00:00Z", "rows": []}, "error": None, "retrievedAt": "2026-12-28T22:00:00Z"},
            },
        ],
        "retrievedAt": "2026-12-28T22:00:00Z",
    }

    with write_db(db_path) as conn:
        conn.execute("INSERT OR REPLACE INTO dashboard_state (id, body) VALUES (1, ?)", (json.dumps(sample_dashboard),))
        conn.execute(
            "INSERT INTO account_exclusions (accountId, reason) VALUES ('acct-dup-2', 'Synthetic duplicate account')"
        )
        # Seed frozen history rows (insert before setting historicalThrough)
        conn.execute(
            "INSERT INTO portfolio_values VALUES ('2026-10-31', '20000.00', '20000.00', 0, 0, 0, '2026-10-31T22:00:00Z')"
        )
        conn.execute(
            "INSERT INTO portfolio_holdings VALUES ('2026-10-31', 'symbol:VTI', 'VTI', '100', '16000.00', 'market_close', NULL, NULL)"
        )
        conn.execute(
            "INSERT INTO portfolio_holdings VALUES ('2026-10-31', 'cash:USD', 'CASH', '4000', '4000.00', 'cash_at_par', NULL, NULL)"
        )
        conn.execute(
            "INSERT INTO portfolio_values VALUES ('2026-11-30', '23000.00', '23000.00', 0, 0, 0, '2026-11-30T22:00:00Z')"
        )
        conn.execute(
            "INSERT INTO portfolio_holdings VALUES ('2026-11-30', 'symbol:VTI', 'VTI', '100', '17500.00', 'daily_snapshot', '2026-11-30', NULL)"
        )
        conn.execute(
            "INSERT INTO portfolio_holdings VALUES ('2026-11-30', 'symbol:VXUS', 'VXUS', '100', '3500.00', 'daily_snapshot', '2026-11-30', NULL)"
        )
        conn.execute(
            "INSERT INTO portfolio_holdings VALUES ('2026-11-30', 'cash:USD', 'CASH', '2000', '2000.00', 'daily_snapshot', '2026-11-30', NULL)"
        )
        conn.execute(
            "INSERT INTO portfolio_values VALUES ('2026-12-28', '25000.00', '25000.00', 0, 0, 0, '2026-12-28T22:00:00Z')"
        )
        conn.execute(
            "INSERT INTO portfolio_holdings VALUES ('2026-12-28', 'symbol:VTI', 'VTI', '100', '18000.00', 'daily_snapshot', '2026-12-28', NULL)"
        )
        conn.execute(
            "INSERT INTO portfolio_holdings VALUES ('2026-12-28', 'symbol:VXUS', 'VXUS', '100', '5000.00', 'daily_snapshot', '2026-12-28', NULL)"
        )
        conn.execute(
            "INSERT INTO portfolio_holdings VALUES ('2026-12-28', 'cash:USD', 'CASH', '2000', '2000.00', 'daily_snapshot', '2026-12-28', NULL)"
        )
        conn.execute("UPDATE metadata SET value = '2026-10-31' WHERE key = 'historicalThrough'")

        # Synthetic trades
        conn.execute(
            """
            INSERT INTO historical_trades VALUES
            ('tr-1', '2026-11-10', 'VXUS', 'Total International ETF', 'Sample Brokerage', 'Example Broker', 'BUY', '100', '44.00', '4400.00', 'Trade date', 'Imported', ''),
            ('tr-2', '2026-12-05', 'VTI', 'Total Stock Market ETF', 'Sample Brokerage', 'Example Broker', 'BUY', '10', '175.00', '1750.00', 'Trade date', 'Imported', ''),
            ('tr-3', '2026-12-12', 'VTI', 'Total Stock Market ETF', 'Sample Brokerage', 'Example Broker', 'SELL', '5', '180.00', '900.00', 'Trade date', 'Imported', '')
            """
        )

        # Synthetic FX rates
        conn.execute("INSERT INTO fx_rates VALUES ('2026-10-31', 'USD', 'JPY', '150.0', 'frankfurter')")
        conn.execute("INSERT INTO fx_rates VALUES ('2026-12-28', 'USD', 'JPY', '155.0', 'frankfurter')")

    yield db_path
    set_db_path_override(None)


@pytest.fixture()
def api_client(temp_db: Path) -> TestClient:
    from app.main import app

    with TestClient(app) as client:
        yield client
