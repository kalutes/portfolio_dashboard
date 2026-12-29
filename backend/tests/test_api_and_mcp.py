from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import settings


def _mcp_rpc(client: TestClient, method: str, params: dict | None = None, headers: dict | None = None) -> dict:
    payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    req_headers = {"Accept": "application/json, text/event-stream", **(headers or {})}
    resp = client.post("/mcp", json=payload, headers=req_headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_rest_api_overview_allocation_history_trades_and_tags(api_client: TestClient) -> None:
    # Health
    assert api_client.get("/api/health").json() == {"status": "ok"}

    # Overview in USD (excludes acct-dup-2)
    ov = api_client.get("/api/portfolio/overview?currency=USD").json()
    assert ov["display_currency"] == "USD"
    assert ov["included_account_count"] == 1
    assert ov["excluded_account_count"] == 1
    assert ov["total_value"] == pytest.approx(25000.0)
    assert ov["brokerage_cash"] == pytest.approx(2000.0)
    assert ov["latest_usd_jpy_rate"] == pytest.approx(155.0)
    assert ov["tagging"]["untagged_symbols"] == 2

    # Overview in JPY converts via latest FX rate (155.0)
    ov_jpy = api_client.get("/api/portfolio/overview?currency=JPY").json()
    assert ov_jpy["display_currency"] == "JPY"
    assert ov_jpy["total_value"] == pytest.approx(25000.0 * 155.0)

    # Tagging symbols updates allocation(group_by='asset_class')
    r = api_client.put("/api/tags", json={"symbol": "vti", "asset_class": "US Equity", "region": "US"})
    assert r.status_code == 200
    assert r.json()["symbol"] == "VTI"

    alloc = api_client.get("/api/portfolio/allocation?group_by=asset_class&currency=USD").json()
    labels = {row["symbol"] for row in alloc["rows"]}
    assert labels == {"US Equity", "Unclassified", "Cash"}

    # History series (daily & monthly) + day detail
    hist_m = api_client.get("/api/portfolio/history?granularity=monthly&currency=USD").json()
    assert hist_m["summary"]["point_count"] == 3
    assert hist_m["summary"]["change"] == pytest.approx(5000.0)
    day_detail = api_client.get("/api/portfolio/history/2026-12-28?currency=USD").json()
    assert day_detail["day"] == "2026-12-28"
    assert len(day_detail["holdings"]) == 3

    # Trades search & monthly activity
    tr = api_client.get("/api/trades?side=BUY&currency=USD").json()
    assert tr["total_count"] == 2
    assert tr["summary"]["total_bought"] == pytest.approx(6150.0)
    tr_m = api_client.get("/api/trades/monthly?months=12&currency=USD").json()
    assert tr_m["months"][0]["month"] == "2026-12"
    assert tr_m["months"][0]["net_deployed"] == pytest.approx(850.0)

    # Exclusions toggle via API
    assert api_client.delete("/api/exclusions/acct-dup-2").status_code == 200
    ov2 = api_client.get("/api/portfolio/overview?currency=USD").json()
    assert ov2["included_account_count"] == 2
    assert api_client.put("/api/exclusions", json={"account_id": "acct-dup-2", "reason": "Re-excluded"}).status_code == 200


def test_mcp_streamable_http_tools_and_asset_tag_overlay(api_client: TestClient) -> None:
    tools_res = _mcp_rpc(api_client, "tools/list")
    tool_names = {t["name"] for t in tools_res["result"]["tools"]}
    expected = {
        "get_portfolio_overview",
        "get_allocation",
        "list_holdings",
        "get_portfolio_history",
        "get_historical_snapshot",
        "compare_portfolio_dates",
        "search_trades",
        "get_monthly_trade_activity",
        "get_sync_health",
        "list_asset_tags",
        "list_untagged_symbols",
        "upsert_asset_tags",
        "delete_asset_tag",
    }
    assert expected.issubset(tool_names)

    # Call get_portfolio_overview in JPY
    ov_call = _mcp_rpc(
        api_client,
        "tools/call",
        {"name": "get_portfolio_overview", "arguments": {"currency": "JPY"}},
    )
    assert not ov_call["result"].get("isError")
    ov_data = ov_call["result"]["structuredContent"]
    assert ov_data["display_currency"] == "JPY"
    assert ov_data["total_value"] == pytest.approx(25000.0 * 155.0)

    # Batch tag untagged symbols via MCP
    untagged = _mcp_rpc(api_client, "tools/call", {"name": "list_untagged_symbols", "arguments": {}})
    assert untagged["result"]["structuredContent"]["untagged_count"] == 2

    upsert = _mcp_rpc(
        api_client,
        "tools/call",
        {
            "name": "upsert_asset_tags",
            "arguments": {
                "items": [
                    {"symbol": "VTI", "asset_class": "US Equity", "region": "US", "theme": "Broad Index"},
                    {"symbol": "VXUS", "asset_class": "International Equity", "region": "Ex-US"},
                ]
            },
        },
    )
    assert upsert["result"]["structuredContent"]["saved_count"] == 2

    # Compare two historical dates
    cmp_res = _mcp_rpc(
        api_client,
        "tools/call",
        {
            "name": "compare_portfolio_dates",
            "arguments": {"date_a": "2026-10-31", "date_b": "2026-12-28", "currency": "USD"},
        },
    )
    cmp_data = cmp_res["result"]["structuredContent"]
    assert cmp_data["delta"] == pytest.approx(5000.0)
    assert any(a["symbol"] == "VXUS" for a in cmp_data["added_symbols"])

    # Delete tag
    del_res = _mcp_rpc(api_client, "tools/call", {"name": "delete_asset_tag", "arguments": {"symbol": "VXUS"}})
    assert del_res["result"]["structuredContent"]["deleted"] is True


def test_password_auth_gates_api_and_mcp(temp_db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "app_password", "super-secret-pass")
    from app.main import app

    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/portfolio/overview").status_code == 401
        assert client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code == 401

        # Bearer auth succeeds for REST & MCP
        headers = {"Authorization": "Bearer super-secret-pass"}
        assert client.get("/api/portfolio/overview", headers=headers).status_code == 200
        tools_res = _mcp_rpc(client, "tools/list", headers=headers)
        assert len(tools_res["result"]["tools"]) >= 13

        # Browser login sets cookie
        assert client.post("/api/auth/login", json={"password": "wrong"}).status_code == 401
        login_resp = client.post("/api/auth/login", json={"password": "super-secret-pass"})
        assert login_resp.status_code == 200
        assert client.get("/api/portfolio/overview").status_code == 200
        assert client.post("/api/auth/logout").status_code == 200
        assert client.get("/api/portfolio/overview").status_code == 401
