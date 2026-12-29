from __future__ import annotations

import math
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Literal
from zoneinfo import ZoneInfo

from app.config import settings
from app.db import read_db
from app.services.allocation import AllocationGroupBy, compute_allocation
from app.services.exclusions import exclusion_reason, read_account_exclusions
from app.services.fx import FxLookupCache
from app.services.manual import read_manual_portfolio
from app.services.money import DisplayCurrency, convert_usd, is_stale, numeric, valid_iso_date
from app.services.performance import position_performance, unrealized_performance
from app.services.snapshot import load_snapshot_sources, read_saved_portfolio
from app.services.snaptrade_client import is_snaptrade_configured
from app.services.tags import load_asset_tags_map
from app.services.trades import list_review_records, list_trade_account_links


def _today_local() -> str:
    return datetime.now(ZoneInfo(settings.sync_timezone)).date().isoformat()


def _sum_money_amounts(amounts: list[float | None]) -> float | None:
    valid = [a for a in amounts if a is not None and math.isfinite(a)]
    if not valid and any(a is None for a in amounts):
        return None
    return sum(valid)


def _load_bundle(conn: sqlite3.Connection) -> dict[str, Any]:
    saved = read_saved_portfolio(conn)
    exclusions = read_account_exclusions(conn)
    manual = read_manual_portfolio(conn)
    tags = load_asset_tags_map(conn)
    fx = FxLookupCache(conn)

    details: list[dict[str, Any]] = []
    if saved is not None:
        for d in saved.get("details") or []:
            acct = d.get("account") or {}
            details.append(
                {
                    **d,
                    "manual": False,
                    "notes": [],
                    "exclusionReason": exclusion_reason(str(acct.get("id") or ""), exclusions),
                }
            )
    for d in manual.get("details") or []:
        details.append({**d, "exclusionReason": None})

    def _sort_key(d: dict[str, Any]) -> tuple[int, float, str]:
        amt = (d.get("account") or {}).get("total", {}).get("amount")
        if amt is None or not math.isfinite(float(amt)):
            return (1, 0.0, str((d.get("account") or {}).get("name") or ""))
        return (0, -float(amt), str((d.get("account") or {}).get("name") or ""))

    details.sort(key=_sort_key)

    return {
        "saved": saved,
        "exclusions": exclusions,
        "manual": manual,
        "tags": tags,
        "fx": fx,
        "details": details,
    }


def _money_val(usd: float | None, currency: DisplayCurrency, rate: float | None) -> float | None:
    return convert_usd(usd, currency, rate)


def get_portfolio_overview(currency: DisplayCurrency = "USD") -> dict[str, Any]:
    with read_db() as conn:
        bundle = _load_bundle(conn)
        saved = bundle["saved"]
        manual = bundle["manual"]
        tags = bundle["tags"]
        fx: FxLookupCache = bundle["fx"]
        details = bundle["details"]
        rate = fx.latest

        included = [d for d in details if not d["exclusionReason"]]
        excluded_count = len(details) - len(included)

        total_usd = _sum_money_amounts([(d["account"].get("total") or {}).get("amount") for d in included])
        cash_amounts: list[float | None] = []
        for d in included:
            for b in (d.get("balances") or {}).get("data") or []:
                cash_amounts.append(b.get("amount"))
        cash_usd = _sum_money_amounts(cash_amounts) if cash_amounts else 0.0

        # Aggregate invested positions cost basis & unrealized gain/loss
        invested_usd = 0.0
        known_basis_usd = 0.0
        basis_available = True
        basis_estimated_any = False
        position_count = 0
        distinct_symbols: set[str] = set()

        for d in included:
            rows = ((d.get("positions") or {}).get("data") or {}).get("rows") or []
            for p in rows:
                position_count += 1
                if p.get("cashEquivalent"):
                    continue
                sym = str(p.get("symbol") or "").strip().upper()
                if sym:
                    distinct_symbols.add(sym)
                val = (p.get("value") or {}).get("amount")
                if val is not None and math.isfinite(float(val)):
                    invested_usd += float(val)
                perf = position_performance(p)
                if perf["cost_basis"] is None:
                    basis_available = False
                else:
                    known_basis_usd += float(perf["cost_basis"])
                if perf["basis_estimated"]:
                    basis_estimated_any = True

        agg_perf = unrealized_performance(invested_usd, known_basis_usd if basis_available else None)

        tagged_symbols = sum(1 for s in distinct_symbols if s in tags)
        missing_totals = sum(1 for d in included if (d["account"].get("total") or {}).get("amount") is None)
        missing_cash = any(
            not ((d.get("balances") or {}).get("data") or [])
            or any(b.get("amount") is None for b in ((d.get("balances") or {}).get("data") or []))
            for d in included
        )
        has_partial_errors = bool(
            manual.get("error")
            or (saved is not None and ((saved.get("accounts") or {}).get("error") or (saved.get("connections") or {}).get("error")))
            or any(
                (d.get("balances") or {}).get("error") or (d.get("positions") or {}).get("error")
                for d in included
            )
        )

        # History coverage stats
        hist_row = conn.execute(
            "SELECT COUNT(*) AS n, MIN(date) AS min_d, MAX(date) AS max_d FROM portfolio_values"
        ).fetchone()
        through_row = conn.execute("SELECT value FROM metadata WHERE key = 'historicalThrough'").fetchone()

        # Trade stats
        trade_count = int(conn.execute("SELECT COUNT(*) AS n FROM historical_trades").fetchone()["n"])
        attempted_row = conn.execute("SELECT MAX(attemptedAt) AS v FROM trade_sync_state").fetchone()
        pending_review = int(
            conn.execute("SELECT COUNT(*) AS n FROM trade_sync_records WHERE status = 'review'").fetchone()["n"]
        )
        failed_trade_accts = int(
            conn.execute("SELECT COUNT(*) AS n FROM trade_sync_state WHERE failed = 1").fetchone()["n"]
        )

        account_summaries = []
        now = datetime.now(timezone.utc)
        for d in details:
            acct = d["account"]
            acct_total_usd = (acct.get("total") or {}).get("amount")
            acct_cash_list = [b.get("amount") for b in ((d.get("balances") or {}).get("data") or [])]
            acct_cash_usd = _sum_money_amounts(acct_cash_list) if acct_cash_list else None
            pos_data = (d.get("positions") or {}).get("data")
            pos_rows = (pos_data or {}).get("rows") or []
            as_of = (pos_data or {}).get("asOf") or acct.get("holdingsAt")
            acct_err = (d.get("positions") or {}).get("error") or (d.get("balances") or {}).get("error")

            account_summaries.append(
                {
                    "id": acct["id"],
                    "raw_manual_id": acct.get("rawManualId"),
                    "name": acct["name"],
                    "institution": acct["institution"],
                    "suffix": acct.get("suffix"),
                    "type": acct.get("type"),
                    "manual": bool(d["manual"]),
                    "excluded": bool(d["exclusionReason"]),
                    "exclusion_reason": d["exclusionReason"],
                    "total": _money_val(acct_total_usd, currency, rate),
                    "total_usd": round(float(acct_total_usd), 2) if acct_total_usd is not None else None,
                    "cash": _money_val(acct_cash_usd, currency, rate),
                    "position_count": len(pos_rows),
                    "as_of": as_of,
                    "stale": is_stale(as_of, now),
                    "syncing": bool(acct.get("syncing")),
                    "holdings_unavailable": bool(acct.get("holdingsUnavailable")),
                    "notes": d.get("notes") or [],
                    "error": acct_err,
                }
            )

        connections = ((saved or {}).get("connections") or {}).get("data") or []
        return {
            "as_of_date": _today_local(),
            "last_synced_at": (saved or {}).get("retrievedAt"),
            "display_currency": currency,
            "latest_usd_jpy_rate": rate,
            "fx_rate_date": fx.latest_date,
            "total_value": _money_val(total_usd, currency, rate),
            "total_value_usd": round(float(total_usd), 2) if total_usd is not None else None,
            "invested_value": _money_val(invested_usd, currency, rate),
            "brokerage_cash": _money_val(cash_usd, currency, rate),
            "total_cost_basis": _money_val(agg_perf["cost_basis"], currency, rate),
            "total_unrealized_gain": _money_val(agg_perf["gain"], currency, rate),
            "total_unrealized_gain_pct": round(agg_perf["gain_percent"], 2) if agg_perf["gain_percent"] is not None else None,
            "basis_estimated": basis_estimated_any,
            "included_account_count": len(included),
            "excluded_account_count": excluded_count,
            "position_count": position_count,
            "missing_totals_count": missing_totals,
            "missing_cash": missing_cash,
            "has_partial_errors": has_partial_errors,
            "accounts": account_summaries,
            "connections": connections,
            "tagging": {
                "total_symbols": len(distinct_symbols),
                "tagged_symbols": tagged_symbols,
                "untagged_symbols": len(distinct_symbols) - tagged_symbols,
                "tagged_pct": round((tagged_symbols / len(distinct_symbols)) * 100.0, 1) if distinct_symbols else 100.0,
            },
            "trade_sync": {
                "attempted_at": attempted_row["v"] if attempted_row else None,
                "pending_review": pending_review,
                "failed_accounts": failed_trade_accts,
                "total_trades": trade_count,
            },
            "history_coverage": {
                "days": int(hist_row["n"]),
                "earliest_date": hist_row["min_d"],
                "latest_date": hist_row["max_d"],
                "historical_through": str(through_row["value"]) if through_row else None,
            },
            "cashflow_url": settings.cashflow_url.strip() or None,
        }


def get_allocation_report(
    group_by: AllocationGroupBy = "symbol",
    currency: DisplayCurrency = "USD",
    include_cash: bool = True,
) -> dict[str, Any]:
    with read_db() as conn:
        bundle = _load_bundle(conn)
        fx: FxLookupCache = bundle["fx"]
        rate = fx.latest
        included = [d for d in bundle["details"] if not d["exclusionReason"]]
        alloc = compute_allocation(
            included,
            group_by=group_by,
            asset_tags=bundle["tags"],
            include_cash=include_cash,
        )

    rows = []
    for r in alloc["rows"]:
        rows.append(
            {
                "symbol": r["symbol"],
                "key": r["key"],
                "amount": _money_val(r["amount"], currency, rate),
                "amount_usd": round(r["amount"], 2),
                "percent": round(r["percent"], 2) if r["percent"] is not None else None,
                "cost_basis": _money_val(r["cost_basis"], currency, rate),
                "gain": _money_val(r["gain"], currency, rate),
                "gain_percent": round(r["gain_percent"], 2) if r["gain_percent"] is not None else None,
                "is_cash": r["is_cash"],
                "basis_estimated": r["basis_estimated"],
                "missing_basis_value": _money_val(r["missing_basis_value"], currency, rate),
                "position_count": r["position_count"],
                "asset_class": r["asset_class"],
                "region": r["region"],
                "theme": r["theme"],
                "institution": r["institution"],
                "segments": [
                    {"kind": s["kind"], "amount": _money_val(s["amount"], currency, rate) or 0.0, "amount_usd": round(s["amount"], 2)}
                    for s in r["segments"]
                ],
            }
        )

    return {
        "group_by": group_by,
        "display_currency": currency,
        "latest_usd_jpy_rate": rate,
        "partial": alloc["partial"],
        "chartable": alloc["chartable"],
        "total": _money_val(alloc["total"], currency, rate),
        "total_usd": round(alloc["total"], 2),
        "concentration": alloc["concentration"],
        "rows": rows,
    }


def list_holdings_report(
    *,
    account: str | None = None,
    symbol: str | None = None,
    asset_class: str | None = None,
    include_excluded: bool = False,
    include_lots: bool = False,
    currency: DisplayCurrency = "USD",
) -> dict[str, Any]:
    with read_db() as conn:
        bundle = _load_bundle(conn)
        fx: FxLookupCache = bundle["fx"]
        rate = fx.latest
        tags = bundle["tags"]
        details = bundle["details"]

    acct_q = account.strip().lower() if account and account.strip() else None
    sym_q = symbol.strip().upper() if symbol and symbol.strip() else None
    ac_q = asset_class.strip().lower() if asset_class and asset_class.strip() else None

    holdings: list[dict[str, Any]] = []
    total_val_usd = 0.0
    total_basis_usd = 0.0
    basis_all_known = True

    for d in details:
        if d["exclusionReason"] and not include_excluded:
            continue
        acct = d["account"]
        if acct_q:
            haystack = f"{acct['id']} {acct['name']} {acct['institution']}".lower()
            if acct_q not in haystack:
                continue

        pos_data = (d.get("positions") or {}).get("data")
        as_of = (pos_data or {}).get("asOf") or acct.get("holdingsAt")
        for p in (pos_data or {}).get("rows") or []:
            sym = str(p.get("symbol") or "").strip()
            if sym_q and sym_q not in sym.upper():
                continue

            tag = tags.get(sym.upper())
            resolved_ac = "Cash" if p.get("cashEquivalent") else (tag["asset_class"] if tag else "Unclassified")
            if ac_q and ac_q != resolved_ac.lower():
                continue

            val_usd = (p.get("value") or {}).get("amount")
            price_usd = (p.get("price") or {}).get("amount")
            perf = position_performance(p)
            if val_usd is not None and math.isfinite(float(val_usd)):
                total_val_usd += float(val_usd)
            if not p.get("cashEquivalent"):
                if perf["cost_basis"] is None:
                    basis_all_known = False
                else:
                    total_basis_usd += float(perf["cost_basis"])

            item: dict[str, Any] = {
                "id": p.get("id"),
                "account_id": acct["id"],
                "raw_manual_id": acct.get("rawManualId"),
                "account_name": acct["name"],
                "institution": acct["institution"],
                "manual": bool(d["manual"]),
                "excluded": bool(d["exclusionReason"]),
                "symbol": sym,
                "description": p.get("description") or sym,
                "kind": p.get("kind") or "other",
                "cash_equivalent": bool(p.get("cashEquivalent")),
                "units": p.get("units"),
                "price": _money_val(price_usd, currency, rate),
                "price_usd": round(float(price_usd), 4) if price_usd is not None else None,
                "value": _money_val(val_usd, currency, rate),
                "value_usd": round(float(val_usd), 2) if val_usd is not None else None,
                "cost_basis": _money_val(perf["cost_basis"], currency, rate),
                "gain": _money_val(perf["gain"], currency, rate),
                "gain_percent": round(perf["gain_percent"], 2) if perf["gain_percent"] is not None else None,
                "basis_estimated": bool(perf["basis_estimated"]),
                "missing_basis_value": _money_val(perf["missing_basis_value"], currency, rate),
                "acquired_date": p.get("acquiredDate"),
                "as_of": as_of,
                "asset_class": tag["asset_class"] if tag else None,
                "region": tag["region"] if tag else None,
                "theme": tag["theme"] if tag else None,
                "quote_symbol": p.get("quoteSymbol"),
                "manual_value": p.get("manualValue"),
                "manual_as_of": p.get("manualAsOf"),
                "lot_count": len(p.get("lots") or []),
            }
            if include_lots:
                item["lots"] = [
                    {
                        "date": lot.get("date"),
                        "quantity": lot.get("quantity"),
                        "cost_basis": _money_val((lot.get("costBasis") or {}).get("amount"), currency, rate),
                    }
                    for lot in (p.get("lots") or [])
                ]
            holdings.append(item)

    holdings.sort(key=lambda h: (-(h["value_usd"] if h["value_usd"] is not None else -1.0), h["symbol"]))

    return {
        "display_currency": currency,
        "latest_usd_jpy_rate": rate,
        "count": len(holdings),
        "total_value": _money_val(total_val_usd, currency, rate),
        "total_cost_basis": _money_val(total_basis_usd if basis_all_known else None, currency, rate),
        "holdings": holdings,
    }


def list_untagged_symbols(currency: DisplayCurrency = "USD") -> dict[str, Any]:
    """List current non-cash symbols that have no asset_tags classification yet, ranked by value."""
    with read_db() as conn:
        bundle = _load_bundle(conn)
        fx: FxLookupCache = bundle["fx"]
        rate = fx.latest
        tags = bundle["tags"]
        included = [d for d in bundle["details"] if not d["exclusionReason"]]

    by_sym: dict[str, dict[str, Any]] = {}
    for d in included:
        for p in ((d.get("positions") or {}).get("data") or {}).get("rows") or []:
            if p.get("cashEquivalent"):
                continue
            sym = str(p.get("symbol") or "").strip().upper()
            if not sym or sym in tags:
                continue
            val = float((p.get("value") or {}).get("amount") or 0.0)
            entry = by_sym.setdefault(
                sym,
                {
                    "symbol": sym,
                    "description": str(p.get("description") or sym),
                    "kind": str(p.get("kind") or "other"),
                    "total_value_usd": 0.0,
                    "accounts": set(),
                },
            )
            entry["total_value_usd"] += val
            entry["accounts"].add(d["account"]["name"])

    items = sorted(by_sym.values(), key=lambda x: (-x["total_value_usd"], x["symbol"]))
    return {
        "display_currency": currency,
        "untagged_count": len(items),
        "symbols": [
            {
                "symbol": x["symbol"],
                "description": x["description"],
                "kind": x["kind"],
                "total_value": _money_val(x["total_value_usd"], currency, rate),
                "accounts": sorted(x["accounts"]),
            }
            for x in items
        ],
    }


def get_portfolio_history(
    start_date: str | None = None,
    end_date: str | None = None,
    granularity: Literal["daily", "weekly", "monthly"] = "daily",
    currency: DisplayCurrency = "USD",
) -> dict[str, Any]:
    with read_db() as conn:
        fx = FxLookupCache(conn)
        clauses: list[str] = []
        params: list[Any] = []
        if start_date:
            if not valid_iso_date(start_date):
                raise ValueError("Invalid start_date; expected YYYY-MM-DD.")
            clauses.append("date >= ?")
            params.append(start_date)
        if end_date:
            if not valid_iso_date(end_date):
                raise ValueError("Invalid end_date; expected YYYY-MM-DD.")
            clauses.append("date <= ?")
            params.append(end_date)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"""
            SELECT date, totalValue, knownValue, unpricedHoldings, estimatedHoldings, stale
            FROM portfolio_values
            {where}
            ORDER BY date ASC
            """,
            params,
        ).fetchall()

    raw_points = [
        {
            "day": str(r["date"]),
            "total_usd": numeric(r["totalValue"]),
            "known_usd": float(numeric(r["knownValue"]) or 0.0),
            "missing": int(r["unpricedHoldings"]),
            "estimated": int(r["estimatedHoldings"]),
            "stale": bool(r["stale"] == 1),
        }
        for r in rows
    ]

    if granularity == "monthly" and raw_points:
        by_bucket: dict[str, dict[str, Any]] = {}
        for p in raw_points:
            by_bucket[p["day"][:7]] = p
        selected = list(by_bucket.values())
    elif granularity == "weekly" and raw_points:
        by_bucket = {}
        for p in raw_points:
            y, w, _ = datetime.fromisoformat(p["day"]).isocalendar()
            by_bucket[f"{y}-W{w:02d}"] = p
        selected = list(by_bucket.values())
    else:
        selected = raw_points

    points: list[dict[str, Any]] = []
    for p in selected:
        day_rate = fx.rate_on_or_before(p["day"]) if currency == "JPY" else None
        points.append(
            {
                "day": p["day"],
                "total": _money_val(p["total_usd"], currency, day_rate),
                "known": _money_val(p["known_usd"], currency, day_rate) or 0.0,
                "missing": p["missing"],
                "estimated": p["estimated"],
                "stale": p["stale"],
            }
        )

    # Summary statistics over selected series
    summary: dict[str, Any] = {
        "point_count": len(points),
        "start_date": points[0]["day"] if points else None,
        "end_date": points[-1]["day"] if points else None,
        "start_value": points[0]["known"] if points else None,
        "end_value": points[-1]["known"] if points else None,
        "change": None,
        "change_pct": None,
        "peak_value": None,
        "peak_date": None,
        "max_drawdown_pct": None,
        "unpriced_days": sum(1 for p in points if p["missing"] > 0),
        "stale_days": sum(1 for p in points if p["stale"]),
    }
    if points:
        start_v = float(points[0]["known"])
        end_v = float(points[-1]["known"])
        diff = end_v - start_v
        summary["change"] = round(diff, 0 if currency == "JPY" else 2)
        if start_v > 0:
            summary["change_pct"] = round((diff / start_v) * 100.0, 2)
        running_peak = -math.inf
        peak_val = -math.inf
        peak_day = points[0]["day"]
        max_dd = 0.0
        for p in points:
            v = float(p["known"])
            if v > peak_val:
                peak_val = v
                peak_day = p["day"]
            if v > running_peak:
                running_peak = v
            if running_peak > 0:
                dd = ((v - running_peak) / running_peak) * 100.0
                if dd < max_dd:
                    max_dd = dd
        summary["peak_value"] = round(peak_val, 0 if currency == "JPY" else 2)
        summary["peak_date"] = peak_day
        summary["max_drawdown_pct"] = round(max_dd, 2)

    return {
        "display_currency": currency,
        "granularity": granularity,
        "latest_usd_jpy_rate": fx.latest,
        "summary": summary,
        "points": points,
    }


def get_historical_snapshot(day: str, currency: DisplayCurrency = "USD") -> dict[str, Any] | None:
    if not valid_iso_date(day):
        raise ValueError("Invalid date; expected YYYY-MM-DD.")
    with read_db() as conn:
        val_row = conn.execute(
            "SELECT date, totalValue, knownValue, unpricedHoldings, estimatedHoldings, stale, retrievedAt FROM portfolio_values WHERE date = ?",
            (day,),
        ).fetchone()
        if val_row is None:
            return None
        fx = FxLookupCache(conn)
        day_rate = fx.rate_on_or_before(day) if currency == "JPY" else None
        h_rows = conn.execute(
            """
            SELECT symbol, quantity, value, method, previousAnchor, nextAnchor
            FROM portfolio_holdings
            WHERE date = ?
            ORDER BY CAST(value AS REAL) DESC, symbol ASC
            """,
            (day,),
        ).fetchall()

    return {
        "day": str(val_row["date"]),
        "display_currency": currency,
        "fx_rate_used": day_rate,
        "total": _money_val(numeric(val_row["totalValue"]), currency, day_rate),
        "known": _money_val(numeric(val_row["knownValue"]), currency, day_rate),
        "missing": int(val_row["unpricedHoldings"]),
        "estimated": int(val_row["estimatedHoldings"]),
        "stale": bool(val_row["stale"] == 1),
        "retrieved_at": val_row["retrievedAt"],
        "holdings": [
            {
                "symbol": str(r["symbol"]),
                "quantity": numeric(r["quantity"]),
                "value": _money_val(numeric(r["value"]), currency, day_rate),
                "method": str(r["method"]),
                "previous": r["previousAnchor"],
                "next": r["nextAnchor"],
            }
            for r in h_rows
        ],
    }


def compare_portfolio_dates(
    date_a: str,
    date_b: str,
    currency: DisplayCurrency = "USD",
) -> dict[str, Any]:
    if not valid_iso_date(date_a) or not valid_iso_date(date_b):
        raise ValueError("Dates must use YYYY-MM-DD format.")

    with read_db() as conn:
        def _resolve_day(target: str) -> str | None:
            exact = conn.execute("SELECT date FROM portfolio_values WHERE date = ?", (target,)).fetchone()
            if exact:
                return str(exact["date"])
            prior = conn.execute(
                "SELECT date FROM portfolio_values WHERE date <= ? ORDER BY date DESC LIMIT 1",
                (target,),
            ).fetchone()
            if prior:
                return str(prior["date"])
            earliest = conn.execute("SELECT date FROM portfolio_values ORDER BY date ASC LIMIT 1").fetchone()
            return str(earliest["date"]) if earliest else None

        res_a = _resolve_day(date_a)
        res_b = _resolve_day(date_b)
        if res_a is None or res_b is None:
            raise ValueError("No historical snapshots available to compare.")

    snap_a = get_historical_snapshot(res_a, currency=currency)
    snap_b = get_historical_snapshot(res_b, currency=currency)
    assert snap_a is not None and snap_b is not None

    def _agg(snap: dict[str, Any]) -> dict[str, float]:
        totals: dict[str, float] = defaultdict(float)
        for h in snap["holdings"]:
            if h["value"] is not None:
                totals[h["symbol"]] += float(h["value"])
        return totals

    map_a = _agg(snap_a)
    map_b = _agg(snap_b)
    all_syms = sorted(set(map_a) | set(map_b))

    movers = []
    added = []
    removed = []
    dec_places = 0 if currency == "JPY" else 2
    for sym in all_syms:
        va = map_a.get(sym, 0.0)
        vb = map_b.get(sym, 0.0)
        delta = vb - va
        if sym not in map_a:
            added.append({"symbol": sym, "value_b": round(vb, dec_places)})
        elif sym not in map_b:
            removed.append({"symbol": sym, "value_a": round(va, dec_places)})
        movers.append(
            {
                "symbol": sym,
                "value_a": round(va, dec_places),
                "value_b": round(vb, dec_places),
                "delta": round(delta, dec_places),
                "delta_pct": round((delta / va) * 100.0, 2) if va > 0 else None,
            }
        )

    movers.sort(key=lambda m: abs(m["delta"]), reverse=True)
    known_a = float(snap_a["known"] or 0.0)
    known_b = float(snap_b["known"] or 0.0)
    total_delta = known_b - known_a

    return {
        "display_currency": currency,
        "requested_date_a": date_a,
        "requested_date_b": date_b,
        "date_a": res_a,
        "date_b": res_b,
        "value_a": round(known_a, dec_places),
        "value_b": round(known_b, dec_places),
        "delta": round(total_delta, dec_places),
        "delta_pct": round((total_delta / known_a) * 100.0, 2) if known_a > 0 else None,
        "added_symbols": sorted(added, key=lambda x: -x["value_b"]),
        "removed_symbols": sorted(removed, key=lambda x: -x["value_a"]),
        "top_movers": movers[:20],
    }


def search_trades_report(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    symbol: str | None = None,
    account: str | None = None,
    side: Literal["BUY", "SELL"] | None = None,
    query: str | None = None,
    limit: int = 100,
    offset: int = 0,
    currency: DisplayCurrency = "USD",
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if start_date:
        if not valid_iso_date(start_date):
            raise ValueError("Invalid start_date")
        clauses.append("date >= ?")
        params.append(start_date)
    if end_date:
        if not valid_iso_date(end_date):
            raise ValueError("Invalid end_date")
        clauses.append("date <= ?")
        params.append(end_date)
    if symbol and symbol.strip():
        clauses.append("UPPER(symbol) LIKE ?")
        params.append(f"%{symbol.strip().upper()}%")
    if side:
        clauses.append("side = ?")
        params.append(side)
    if account and account.strip():
        acct_term = account.strip()
        clauses.append("(institution || ' · ' || account = ? OR LOWER(account) LIKE ? OR LOWER(institution) LIKE ?)")
        params.extend([acct_term, f"%{acct_term.lower()}%", f"%{acct_term.lower()}%"])
    if query and query.strip():
        q = f"%{query.strip().lower()}%"
        clauses.append(
            "(LOWER(symbol) LIKE ? OR LOWER(description) LIKE ? OR LOWER(account) LIKE ? OR LOWER(institution) LIKE ? OR date LIKE ?)"
        )
        params.extend([q, q, q, q, q])

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    safe_limit = max(1, min(limit, 500))
    safe_offset = max(0, offset)

    with read_db() as conn:
        fx = FxLookupCache(conn)
        all_accts = [
            f"{r['institution']} · {r['account']}"
            for r in conn.execute(
                "SELECT DISTINCT institution, account FROM historical_trades ORDER BY institution, account"
            ).fetchall()
        ]
        summary_rows = conn.execute(
            f"SELECT date, side, amount FROM historical_trades {where}",
            params,
        ).fetchall()
        total_count = len(summary_rows)
        page_rows = conn.execute(
            f"SELECT * FROM historical_trades {where} ORDER BY date DESC, id ASC LIMIT ? OFFSET ?",
            [*params, safe_limit, safe_offset],
        ).fetchall()

    bought = 0.0
    sold = 0.0
    buy_count = 0
    sell_count = 0
    for sr in summary_rows:
        amt_usd = numeric(sr["amount"])
        day_rate = fx.rate_on_or_before(str(sr["date"])) if currency == "JPY" else None
        amt = _money_val(amt_usd, currency, day_rate) or 0.0
        if sr["side"] == "BUY":
            buy_count += 1
            bought += amt
        else:
            sell_count += 1
            sold += amt

    dec_places = 0 if currency == "JPY" else 2
    trades = []
    for r in page_rows:
        day = str(r["date"])
        day_rate = fx.rate_on_or_before(day) if currency == "JPY" else None
        price_usd = numeric(r["price"])
        amt_usd = numeric(r["amount"])
        trades.append(
            {
                "id": str(r["id"]),
                "date": day,
                "symbol": str(r["symbol"]),
                "description": str(r["description"]),
                "account": str(r["account"]),
                "institution": str(r["institution"]),
                "side": str(r["side"]),
                "quantity": float(numeric(r["quantity"]) or 0.0),
                "price": _money_val(price_usd, currency, day_rate),
                "price_usd": round(price_usd, 4) if price_usd is not None else None,
                "amount": _money_val(amt_usd, currency, day_rate),
                "amount_usd": round(amt_usd, 2) if amt_usd is not None else None,
                "date_basis": str(r["dateBasis"]),
                "source": str(r["source"]),
                "notes": str(r["notes"]),
            }
        )

    return {
        "display_currency": currency,
        "latest_usd_jpy_rate": fx.latest,
        "total_count": total_count,
        "has_more": safe_offset + len(trades) < total_count,
        "accounts": all_accts,
        "summary": {
            "buy_count": buy_count,
            "sell_count": sell_count,
            "total_bought": round(bought, dec_places),
            "total_sold": round(sold, dec_places),
            "net_deployed": round(bought - sold, dec_places),
        },
        "trades": trades,
    }


def get_monthly_trade_activity(
    months: int = 12,
    currency: DisplayCurrency = "USD",
) -> dict[str, Any]:
    """Monthly YYYY-MM aggregate of buys, sells, and net capital deployed (aligned with cashflow.get_monthly_cashflow)."""
    with read_db() as conn:
        fx = FxLookupCache(conn)
        rows = conn.execute(
            "SELECT date, symbol, side, amount FROM historical_trades ORDER BY date DESC"
        ).fetchall()

    buckets: dict[str, dict[str, Any]] = {}
    for r in rows:
        day = str(r["date"])
        ym = day[:7]
        b = buckets.setdefault(
            ym,
            {"month": ym, "bought": 0.0, "sold": 0.0, "buy_count": 0, "sell_count": 0, "symbols": defaultdict(float)},
        )
        amt_usd = numeric(r["amount"])
        day_rate = fx.rate_on_or_before(day) if currency == "JPY" else None
        amt = _money_val(amt_usd, currency, day_rate) or 0.0
        if r["side"] == "BUY":
            b["bought"] += amt
            b["buy_count"] += 1
            b["symbols"][str(r["symbol"])] += amt
        else:
            b["sold"] += amt
            b["sell_count"] += 1
            b["symbols"][str(r["symbol"])] -= amt

    dec_places = 0 if currency == "JPY" else 2
    max_months = max(1, min(months, 120))
    ordered_months = sorted(buckets.keys(), reverse=True)[:max_months]

    result_months = []
    for ym in ordered_months:
        b = buckets[ym]
        top_syms = sorted(b["symbols"].items(), key=lambda kv: -abs(kv[1]))[:5]
        result_months.append(
            {
                "month": ym,
                "bought": round(b["bought"], dec_places),
                "sold": round(b["sold"], dec_places),
                "net_deployed": round(b["bought"] - b["sold"], dec_places),
                "buy_count": b["buy_count"],
                "sell_count": b["sell_count"],
                "top_symbols": [
                    {"symbol": s, "net_amount": round(v, dec_places)} for s, v in top_syms
                ],
            }
        )

    return {
        "display_currency": currency,
        "latest_usd_jpy_rate": fx.latest,
        "months": result_months,
    }


def get_sync_health() -> dict[str, Any]:
    with read_db() as conn:
        saved = read_saved_portfolio(conn)
        sources = load_snapshot_sources(conn)
        exclusions = read_account_exclusions(conn)
        links = list_trade_account_links(conn)
        review_items = list_review_records(conn)
        fx = FxLookupCache(conn)

        hist_latest = conn.execute(
            "SELECT date, stale, unpricedHoldings, retrievedAt FROM portfolio_values ORDER BY date DESC LIMIT 1"
        ).fetchone()
        trade_states = [
            {
                "accountId": str(r["accountId"]),
                "attemptedAt": str(r["attemptedAt"]),
                "succeededAt": r["succeededAt"],
                "failed": bool(r["failed"] == 1),
            }
            for r in conn.execute("SELECT * FROM trade_sync_state ORDER BY accountId").fetchall()
        ]
        recent_runs = [
            {
                "id": str(r["id"]),
                "job": str(r["job"]),
                "trigger": str(r["trigger"]),
                "started_at": str(r["started_at"]),
                "finished_at": r["finished_at"],
                "status": str(r["status"]),
                "summary": r["summary"],
                "error": r["error"],
            }
            for r in conn.execute("SELECT * FROM sync_runs ORDER BY started_at DESC LIMIT 20").fetchall()
        ]

    now = datetime.now(timezone.utc)
    stale_sources = sum(1 for s in sources if is_stale(s.get("observedAt"), now))
    connections = ((saved or {}).get("connections") or {}).get("data") or []
    saved_accounts = ((saved or {}).get("accounts") or {}).get("data") or []

    return {
        "snaptrade_configured": is_snaptrade_configured(),
        "last_portfolio_sync": (saved or {}).get("retrievedAt"),
        "connections": connections,
        "brokerage_accounts": [
            {
                "id": a["id"],
                "name": a["name"],
                "institution": a["institution"],
                "suffix": a.get("suffix"),
                "excluded": any(e["accountId"] == a["id"] for e in exclusions),
            }
            for a in saved_accounts
        ],
        "latest_snapshot": {
            "date": str(hist_latest["date"]) if hist_latest else None,
            "stale": bool(hist_latest["stale"] == 1) if hist_latest else False,
            "unpriced_holdings": int(hist_latest["unpricedHoldings"]) if hist_latest else 0,
            "retrieved_at": hist_latest["retrievedAt"] if hist_latest else None,
        },
        "cached_sources_count": len(sources),
        "stale_sources_count": stale_sources,
        "fx_latest_date": fx.latest_date,
        "fx_latest_rate": fx.latest,
        "exclusions": exclusions,
        "trade_account_links": links,
        "trade_sync_state": trade_states,
        "pending_review_count": len(review_items),
        "review_queue": review_items[:50],
        "recent_runs": recent_runs,
    }
