from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.db import init_db, write_db
from app.services.allocation import compute_allocation
from app.services.manual import (
    ManualInputError,
    delete_manual_account,
    load_manual_portfolio,
    manual_account_detail,
    save_manual_account,
    save_manual_holding,
)
from app.services.performance import position_performance, unrealized_performance
from app.services.snapshot import append_snapshot, normalize_snapshot
from app.services.trades import fetch_activities, normalize_activity, record_activities, replay_saved_activities, set_trade_account_link
from app.services.yahoo import Quote, parse_yahoo_quote


def test_init_db_and_frozen_triggers(tmp_path: Path) -> None:
    db_path = tmp_path / "portfolio.sqlite"
    init_db(db_path)
    # Idempotent second init succeeds cleanly
    init_db(db_path)

    # Frozen history triggers enforce append-only & no backfill
    with write_db(db_path) as conn:
        conn.execute("INSERT INTO portfolio_values VALUES ('2026-05-01', '100.00', '100.00', 0, 0, 0, NULL)")
        conn.execute("UPDATE metadata SET value = '2026-05-01' WHERE key = 'historicalThrough'")

    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        with write_db(db_path) as conn:
            conn.execute("UPDATE portfolio_values SET knownValue = '200.00' WHERE date = '2026-05-01'")

    with pytest.raises(sqlite3.IntegrityError, match="frozen"):
        with write_db(db_path) as conn:
            conn.execute("INSERT INTO portfolio_values VALUES ('2026-04-01', '90.00', '90.00', 0, 0, 0, NULL)")


def test_performance_and_allocation_invariants() -> None:
    # Missing/negative basis is not zero-cost
    assert unrealized_performance(1000.0, None)["cost_basis"] is None
    assert unrealized_performance(1000.0, -50.0)["cost_basis"] is None
    # Zero basis has dollar gain but undefined percentage
    zero_p = unrealized_performance(500.0, 0.0)
    assert zero_p["gain"] == 500.0
    assert zero_p["gain_percent"] is None

    # Lot-level fallback treats uncovered fraction as break-even
    pos = {
        "value": {"amount": 5000.0},
        "costBasis": {"amount": None},
        "units": 100.0,
        "lots": [
            {"quantity": 50.0, "costBasis": {"amount": 2000.0}},
            {"quantity": 50.0, "costBasis": {"amount": None}},
        ],
    }
    perf = position_performance(pos)
    assert perf["basis_estimated"] is True
    assert perf["missing_basis_value"] == pytest.approx(2500.0)
    assert perf["cost_basis"] == pytest.approx(4500.0)
    assert perf["gain"] == pytest.approx(500.0)

    # Cash equivalent not double-counted when cash balance present
    detail = {
        "account": {"id": "a1", "name": "Main", "institution": "Broker"},
        "balances": {"data": [{"amount": 1000.0}]},
        "positions": {
            "data": {
                "rows": [
                    {
                        "symbol": "VTI",
                        "value": {"amount": 4000.0},
                        "costBasis": {"amount": 3000.0},
                        "units": 20.0,
                        "lots": [],
                        "cashEquivalent": False,
                        "kind": "etf",
                    },
                    {
                        "symbol": "MMF",
                        "value": {"amount": 1000.0},
                        "costBasis": {"amount": 1000.0},
                        "units": 1000.0,
                        "lots": [],
                        "cashEquivalent": True,
                        "kind": "mutualfund",
                    },
                ]
            }
        },
    }
    alloc = compute_allocation([detail], group_by="symbol")
    assert alloc["total"] == pytest.approx(5000.0)
    by_sym = {r["symbol"]: r for r in alloc["rows"]}
    assert by_sym["Cash"]["amount"] == pytest.approx(1000.0)
    assert by_sym["VTI"]["segments"] == [{"kind": "basis", "amount": 3000.0}, {"kind": "gain", "amount": 1000.0}]

    # Grouping by asset_class uses asset_tags
    alloc_ac = compute_allocation([detail], group_by="asset_class", asset_tags={"VTI": {"asset_class": "US Equity"}})
    assert {r["symbol"] for r in alloc_ac["rows"]} == {"US Equity", "Cash"}


def test_manual_crud_and_yahoo_parsing(temp_db: Path) -> None:
    acct = save_manual_account("Retirement Plan", "Custodian Co")
    holding = save_manual_holding(
        account_id=acct["id"],
        symbol="VTI",
        description="Index ETF",
        quantity=10.0,
        quote_symbol="VTI",
        manual_value=1500.0,
        manual_as_of="2026-12-01",
        cost_basis=1200.0,
        acquired_date="2025-05-01",
    )
    assert holding["symbol"] == "VTI"

    with pytest.raises(ManualInputError):
        save_manual_holding(account_id=acct["id"], symbol="BAD", quantity=1.0)  # neither quote nor manual value

    now = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
    parsed = parse_yahoo_quote(
        {"chart": {"result": [{"meta": {"symbol": "VTI", "regularMarketPrice": 185.5, "regularMarketTime": int(now.timestamp()) - 3600}}]}},
        "VTI",
        now=now,
    )
    assert parsed.price == 185.5

    loaded = load_manual_portfolio(get_quote=lambda _s: Quote(price=185.5, as_of="2026-12-28T20:00:00Z", retrieved_at="2026-12-29T00:00:00Z"))
    assert loaded["error"] is None
    assert loaded["details"][0]["account"]["total"]["amount"] == pytest.approx(1855.0)

    # Newer manual date overrides older quote
    detail = manual_account_detail(
        acct,
        [{**holding, "quotePrice": 185.5, "quoteAsOf": "2026-11-01T00:00:00Z", "manualValue": 1900.0, "manualAsOf": "2026-12-10"}],
        set(),
        now=now,
    )
    assert detail["account"]["total"]["amount"] == pytest.approx(1900.0)
    assert delete_manual_account(acct["id"]) is True


def test_snapshot_carry_forward_and_idempotency(temp_db: Path) -> None:
    now = datetime(2026, 12, 29, 22, 0, tzinfo=timezone.utc)
    portfolio = {
        "accounts": {"data": [{"id": "a1"}, {"id": "a-excl"}], "error": None, "retrievedAt": now.isoformat()},
        "connections": {"data": [{"id": "c1", "name": "B", "status": "Connected"}], "error": None, "retrievedAt": now.isoformat()},
        "details": [
            {
                "account": {"id": "a1", "connectionId": "c1", "holdingsAt": now.isoformat(), "syncing": False, "holdingsUnavailable": False},
                "balances": {"data": [{"amount": 100.05}], "error": None},
                "positions": {
                    "data": {
                        "asOf": now.isoformat(),
                        "rows": [
                            {"symbol": "AAA", "kind": "stock", "units": 2.0, "value": {"amount": 200.104}, "cashEquivalent": False},
                            {"symbol": "MMF", "kind": "mutualfund", "units": 100.0, "value": {"amount": 100.05}, "cashEquivalent": True},
                        ],
                    },
                    "error": None,
                },
            },
            {
                "account": {"id": "a-excl", "connectionId": "c1", "holdingsAt": now.isoformat(), "syncing": False, "holdingsUnavailable": False},
                "balances": {"data": [{"amount": 9999.0}], "error": None},
                "positions": {"data": {"asOf": now.isoformat(), "rows": []}, "error": None},
            },
        ],
        "retrievedAt": now.isoformat(),
    }
    exclusions = [{"accountId": "a-excl", "reason": "Excluded"}]
    snap1 = normalize_snapshot(portfolio, {"details": [], "error": None}, now=now, previous=[], exclusions=exclusions)
    assert snap1["date"] == "2026-12-29"
    assert append_snapshot(snap1) is True
    # Second append on same UTC day is idempotent
    assert append_snapshot(snap1) is False

    # Outage on next day carries forward only non-excluded source and marks stale
    next_day = datetime(2026, 12, 30, 22, 0, tzinfo=timezone.utc)
    failed_portfolio = {
        "accounts": {"data": None, "error": "Outage", "retrievedAt": next_day.isoformat()},
        "connections": {"data": None, "error": "Outage", "retrievedAt": next_day.isoformat()},
        "details": [],
        "retrievedAt": next_day.isoformat(),
    }
    snap2 = normalize_snapshot(
        failed_portfolio,
        {"details": [], "error": None},
        now=next_day,
        previous=snap1["sources"],
        exclusions=exclusions,
    )
    assert snap2["stale"] is True
    assert sum(h["value"] for h in snap2["holdings"] if h["value"] is not None) == pytest.approx(300.154)
    assert append_snapshot(snap2) is True


def test_trade_sync_matching_and_review_queue(temp_db: Path) -> None:
    # Unmapped account queues for review
    act_existing = normalize_activity(
        {
            "id": "act-1",
            "type": "BUY",
            "trade_date": "2026-11-10T10:00:00Z",
            "symbol": {"symbol": "VXUS"},
            "units": 100,
            "price": 44.0,
            "amount": -4400.0,
            "currency": {"code": "USD"},
        }
    )
    act_new = normalize_activity(
        {
            "id": "act-2",
            "type": "BUY",
            "trade_date": "2026-12-20T10:00:00Z",
            "symbol": {"symbol": "VTI"},
            "units": 2,
            "price": 182.0,
            "amount": -364.0,
            "currency": {"code": "USD"},
        }
    )
    assert act_existing is not None and act_new is not None
    # Non-trade filtered out
    assert normalize_activity({"id": "div-1", "type": "DIVIDEND", "amount": 10}) is None

    c1 = record_activities("acct-broker-1", [act_existing, act_new], "2026-12-28T22:00:00Z")
    assert c1["review"] == 2 and c1["added"] == 0

    # Link account covering through 2026-12-15 and replay without API calls
    set_trade_account_link("acct-broker-1", "Sample Brokerage", "Example Broker", "2026-12-15")
    c2 = replay_saved_activities()
    assert c2["matched"] == 1
    assert c2["added"] == 1
    assert c2["review"] == 0

    # Pagination verification
    class FakeAccountInfo:
        def get_account_activities(self, account_id: str, offset: int, limit: int, timeout: float):
            class Resp:
                body = {
                    "data": [
                        {
                            "id": f"p-{offset}",
                            "type": "BUY",
                            "trade_date": "2026-12-21",
                            "symbol": {"symbol": "VTI"},
                            "units": 1,
                            "price": 180.0,
                            "amount": -180.0,
                            "currency": {"code": "USD"},
                        }
                    ],
                    "pagination": {"offset": offset, "limit": 1, "total": 2},
                }

            return Resp()

    fetched = fetch_activities(FakeAccountInfo(), "acct-broker-1", sleep_fn=lambda _: None)
    assert len(fetched) == 2
