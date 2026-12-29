from __future__ import annotations

import hashlib
import json
import logging
import math
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from app.db import read_db, write_db
from app.services.exclusions import exclusion_reason, read_account_exclusions
from app.services.manual import load_manual_portfolio
from app.services.money import format_cents_str, is_stale, numeric, valid_iso_date
from app.services.snaptrade_client import create_snaptrade_client, load_portfolio

logger = logging.getLogger(__name__)


def _source_key(scope: str, ident: str) -> str:
    return f"{scope}:{hashlib.sha256(ident.encode('utf-8')).hexdigest()}"


def _valid(n: float | None) -> float | None:
    return float(n) if (n is not None and math.isfinite(n)) else None


def read_saved_portfolio(conn: sqlite3.Connection | None = None) -> dict[str, Any] | None:
    def _query(c: sqlite3.Connection) -> dict[str, Any] | None:
        exists = c.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'dashboard_state'"
        ).fetchone()
        if exists is None:
            return None
        row = c.execute("SELECT body FROM dashboard_state WHERE id = 1").fetchone()
        return json.loads(str(row["body"])) if row is not None else None

    if conn is not None:
        return _query(conn)
    with read_db() as c:
        return _query(c)


def load_snapshot_sources(conn: sqlite3.Connection | None = None) -> list[dict[str, Any]]:
    def _query(c: sqlite3.Connection) -> list[dict[str, Any]]:
        exists = c.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'latest_sources'"
        ).fetchone()
        if exists is None:
            return []
        rows = c.execute("SELECT source, section, observedAt, holdings FROM latest_sources ORDER BY source, section").fetchall()
        return [
            {
                "source": str(r["source"]),
                "section": str(r["section"]),
                "observedAt": str(r["observedAt"]),
                "holdings": json.loads(str(r["holdings"])),
            }
            for r in rows
        ]

    if conn is not None:
        return _query(conn)
    with read_db() as c:
        return _query(c)


def merge_saved_portfolio(
    next_p: dict[str, Any],
    previous_p: dict[str, Any] | None,
) -> dict[str, Any]:
    """Preserve successful sections and timestamps when a later sync fails."""

    def merge_section(current: dict[str, Any], prior: dict[str, Any] | None) -> dict[str, Any]:
        if current.get("error") and prior is not None and prior.get("data") is not None:
            return {
                **prior,
                "error": "Latest sync could not update this section. Showing the last saved data.",
            }
        return current

    accounts = merge_section(next_p["accounts"], previous_p["accounts"] if previous_p else None)
    base_details = next_p["details"] if next_p["accounts"].get("data") is not None else (
        previous_p["details"] if previous_p else []
    )
    prev_by_id = {d["account"]["id"]: d for d in (previous_p["details"] if previous_p else [])}

    merged_details: list[dict[str, Any]] = []
    for d in base_details:
        prior = prev_by_id.get(d["account"]["id"])
        if next_p["accounts"].get("data") is None:
            merged_details.append(
                {
                    **d,
                    "positions": {
                        **d["positions"],
                        "error": "Latest account sync failed. Showing the last saved holdings.",
                    },
                }
            )
            continue

        acct = d["account"]
        positions = d["positions"]
        if acct.get("syncing") or acct.get("holdingsUnavailable"):
            positions = {
                **positions,
                "data": None,
                "error": "Brokerage holdings unavailable during the last sync.",
            }
        balances = d["balances"]
        bal_data = balances.get("data")
        if isinstance(bal_data, list) and any(b.get("amount") is None for b in bal_data):
            balances = {
                **balances,
                "error": "Cash balance unavailable during the last sync.",
            }

        merged_details.append(
            {
                **d,
                "balances": merge_section(balances, prior["balances"] if prior else None),
                "positions": merge_section(positions, prior["positions"] if prior else None),
            }
        )

    return {
        **next_p,
        "accounts": accounts,
        "details": merged_details,
        "connections": merge_section(next_p["connections"], previous_p["connections"] if previous_p else None),
    }


def normalize_snapshot(
    portfolio: dict[str, Any],
    manual: dict[str, Any],
    now: datetime | None = None,
    previous: list[dict[str, Any]] | None = None,
    exclusions: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Normalize brokerage + manual holdings into an appendable daily snapshot with carry-forward."""
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    observed_at = ref.isoformat().replace("+00:00", "Z")
    prev_sources = previous or []
    excl_list = exclusions or []

    excluded_sources = {_source_key("snaptrade", e["accountId"]) for e in excl_list}
    old = {f"{s['source']}:{s['section']}": s for s in prev_sources}

    sources: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []

    def add_unknown(key: str, symbol: str) -> None:
        rows.append(
            {
                "key": key,
                "symbol": symbol,
                "quantity": None,
                "value": None,
                "stale": True,
                "asOf": None,
            }
        )

    def carry(source: str, section: str) -> None:
        if source in excluded_sources:
            return
        prior = old.get(f"{source}:{section}")
        if prior is not None:
            sources.append(prior)
            for h in prior["holdings"]:
                rows.append({**h, "stale": True})
        else:
            add_unknown(
                f"unreported:{source}:{section}",
                "Unreported cash" if section == "cash" else "Unreported holdings",
            )

    def unavailable_scope(scope: str) -> None:
        prior_list = [
            s for s in prev_sources if s["source"].startswith(f"{scope}:") and s["source"] not in excluded_sources
        ]
        if not prior_list:
            add_unknown(f"unreported:{scope}", f"Unreported {scope} holdings")
        for s in prior_list:
            carry(s["source"], s["section"])

    def record_current(source: str, section: str, holdings: list[dict[str, Any]]) -> None:
        prior = old.get(f"{source}:{section}")
        prior_by_key = {p["key"]: p for p in (prior["holdings"] if prior else [])}
        resolved: list[dict[str, Any]] = []
        for h in holdings:
            before = prior_by_key.get(h["key"])
            if (
                h["value"] is None
                and h["quantity"] is not None
                and before is not None
                and before.get("value") is not None
                and before.get("quantity")
            ):
                est_val = _valid((float(h["quantity"]) * float(before["value"])) / float(before["quantity"]))
                resolved.append(
                    {
                        **h,
                        "value": est_val,
                        "stale": True,
                        "asOf": before.get("asOf") or (prior["observedAt"] if prior else None),
                    }
                )
            else:
                resolved.append(h)
        sources.append({"source": source, "section": section, "observedAt": observed_at, "holdings": resolved})
        rows.extend(resolved)

    def process_account(detail: dict[str, Any], scope: str) -> None:
        acct = detail["account"]
        if scope == "snaptrade" and exclusion_reason(acct["id"], excl_list):
            return
        source = _source_key(scope, acct["id"])
        pos_data = (detail.get("positions") or {}).get("data")
        as_of = (pos_data.get("asOf") if isinstance(pos_data, dict) else None) or acct.get("holdingsAt")

        conn_bad = False
        if scope == "snaptrade":
            conns = portfolio.get("connections") or {}
            if conns.get("error"):
                conn_bad = True
            else:
                for c in conns.get("data") or []:
                    if c.get("id") == acct.get("connectionId") and c.get("status") != "Connected":
                        conn_bad = True
                        break

        stale_flag = is_stale(as_of, ref) or bool(detail.get("notes")) or conn_bad

        bal_sec = detail.get("balances") or {}
        bal_data = bal_sec.get("data")
        if (
            bal_sec.get("error")
            or not isinstance(bal_data, list)
            or not bal_data
            or any(_valid(numeric(b.get("amount"))) is None for b in bal_data)
        ):
            carry(source, "cash")
        else:
            cash_total = sum(float(b["amount"]) for b in bal_data)
            record_current(
                source,
                "cash",
                [
                    {
                        "key": "cash:USD",
                        "symbol": "CASH",
                        "quantity": _valid(cash_total),
                        "value": _valid(cash_total),
                        "stale": stale_flag,
                        "asOf": as_of,
                    }
                ],
            )

        pos_sec = detail.get("positions") or {}
        if acct.get("syncing") or acct.get("holdingsUnavailable") or pos_sec.get("error") or not isinstance(pos_data, dict):
            carry(source, "positions")
        else:
            pos_rows = [
                {
                    "key": f"{'option' if p.get('kind') == 'option' else 'symbol'}:{p.get('symbol') or ''}",
                    "symbol": p.get("symbol") or "Unreported symbol",
                    "quantity": _valid(numeric(p.get("units"))),
                    "value": _valid(numeric((p.get("value") or {}).get("amount"))),
                    "stale": stale_flag,
                    "asOf": as_of,
                }
                for p in (pos_data.get("rows") or [])
                if not p.get("cashEquivalent")
            ]
            record_current(source, "positions", pos_rows)

    accts_sec = portfolio.get("accounts") or {}
    accts_data = accts_sec.get("data")
    if accts_sec.get("error") or not isinstance(accts_data, list) or len(accts_data) != len(portfolio.get("details") or []):
        unavailable_scope("snaptrade")
    else:
        for d in portfolio["details"]:
            process_account(d, "snaptrade")

    if manual.get("error"):
        unavailable_scope("manual")
    else:
        for d in manual.get("details") or []:
            process_account(d, "manual")

    combined: dict[str, dict[str, Any]] = {}
    for orig in rows:
        if orig["value"] is None:
            base_key = f"unreported:{orig['symbol']}" if orig["key"].startswith("unreported:") else orig["key"]
            h = {
                **orig,
                "key": f"{base_key}:unpriced",
                "symbol": f"{orig['symbol']} (unpriced)",
            }
        else:
            h = orig

        before = combined.get(h["key"])
        if before is None:
            combined[h["key"]] = h
        else:
            qty = None if (before["quantity"] is None or h["quantity"] is None) else _valid(before["quantity"] + h["quantity"])
            val = None if (before["value"] is None or h["value"] is None) else _valid(before["value"] + h["value"])
            as_of_merged = min(before["asOf"], h["asOf"]) if (before.get("asOf") and h.get("asOf")) else None
            combined[h["key"]] = {
                **h,
                "quantity": qty,
                "value": val,
                "stale": bool(before["stale"] or h["stale"]),
                "asOf": as_of_merged,
            }

    holdings = [h for h in combined.values() if h["quantity"] != 0 or h["value"] != 0]
    return {
        "date": observed_at[:10],
        "retrievedAt": observed_at,
        "holdings": holdings,
        "stale": any(h["stale"] for h in holdings),
        "sources": sources,
    }


def append_snapshot(snapshot: dict[str, Any]) -> bool:
    """Atomically update dashboard_state and append today's historical snapshot (first write per UTC day wins)."""
    snap_date = str(snapshot.get("date") or "")
    retrieved_at = str(snapshot.get("retrievedAt") or "")
    if not valid_iso_date(snap_date) or retrieved_at[:10] != snap_date:
        raise ValueError("Invalid snapshot date")

    with write_db() as conn:
        sv = conn.execute("SELECT value FROM metadata WHERE key = 'schemaVersion'").fetchone()
        if sv is None or sv["value"] != "1":
            raise ValueError("Unsupported history schema")
        through = conn.execute("SELECT value FROM metadata WHERE key = 'historicalThrough'").fetchone()
        if through is None or snap_date <= str(through["value"]):
            raise ValueError("Historical seed is frozen")

        if snapshot.get("dashboard") is not None:
            conn.execute(
                """
                INSERT INTO dashboard_state (id, body) VALUES (1, ?)
                ON CONFLICT(id) DO UPDATE SET body = excluded.body
                """,
                (json.dumps(snapshot["dashboard"]),),
            )

        if conn.execute("SELECT 1 FROM portfolio_values WHERE date = ?", (snap_date,)).fetchone() is not None:
            return False

        validated_rows: list[dict[str, Any]] = []
        for h in snapshot.get("holdings") or []:
            key = str(h.get("key") or "")
            symbol = str(h.get("symbol") or "").strip()
            qty = h.get("quantity")
            val = h.get("value")
            if (
                not key
                or not symbol
                or (qty is not None and not math.isfinite(float(qty)))
                or (val is not None and (not math.isfinite(float(val)) or abs(float(val)) > 1e13))
            ):
                raise ValueError("Invalid snapshot holding")
            cents = None if val is None else int(round(float(val) * 100))
            validated_rows.append({**h, "key": key, "symbol": symbol, "cents": cents})

        total_cents = sum(r["cents"] for r in validated_rows if r["cents"] is not None)
        total_str = format_cents_str(total_cents / 100.0)
        any_unpriced = any(r["cents"] is None for r in validated_rows)
        unpriced_count = sum(1 for r in validated_rows if r["cents"] is None)
        stale_count = sum(1 for r in validated_rows if r.get("stale"))
        is_row_stale = 1 if (snapshot.get("stale") or stale_count > 0) else 0

        conn.execute(
            """
            INSERT INTO portfolio_values (
                date, totalValue, knownValue, unpricedHoldings, estimatedHoldings, stale, retrievedAt
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                snap_date,
                None if any_unpriced else total_str,
                total_str,
                unpriced_count,
                stale_count,
                is_row_stale,
                retrieved_at,
            ),
        )

        for r in validated_rows:
            val_str = None if r["cents"] is None else format_cents_str(r["cents"] / 100.0)
            qty_str = None if r["quantity"] is None else str(r["quantity"])
            as_of_day = str(r["asOf"])[:10] if r.get("asOf") else None
            method = "daily_snapshot_stale_estimate" if r.get("stale") else "daily_snapshot"
            conn.execute(
                """
                INSERT INTO portfolio_holdings (
                    date, key, symbol, quantity, value, method, previousAnchor, nextAnchor
                ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL)
                """,
                (snap_date, r["key"], r["symbol"], qty_str, val_str, method, as_of_day),
            )

        if snapshot.get("sources") is not None:
            conn.execute("DELETE FROM latest_sources")
            for src in snapshot["sources"]:
                conn.execute(
                    "INSERT INTO latest_sources (source, section, observedAt, holdings) VALUES (?, ?, ?, ?)",
                    (src["source"], src["section"], src["observedAt"], json.dumps(src["holdings"])),
                )

        conn.execute(
            "INSERT OR REPLACE INTO metadata (key, value) VALUES ('revision', ?)",
            (secrets.token_hex(32),),
        )
        return True


def run_snapshot_sync(
    trigger: str = "manual",
    client: Any = None,
    force_quotes: bool = False,
) -> dict[str, Any]:
    """Fetch brokerage + manual quotes, update dashboard_state, and append daily snapshot."""
    run_id = str(uuid.uuid4())
    started_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    with write_db() as conn:
        conn.execute(
            "INSERT INTO sync_runs (id, job, trigger, started_at, status) VALUES (?, 'snapshot', ?, ?, 'running')",
            (run_id, trigger, started_at),
        )

    try:
        st_client = client if client is not None else create_snaptrade_client()
        if st_client is None:
            raise RuntimeError("SnapTrade credentials are not configured.")

        portfolio = load_portfolio(st_client)
        manual = load_manual_portfolio(force_quotes=force_quotes)

        with read_db() as conn:
            previous_portfolio = read_saved_portfolio(conn)
            exclusions = read_account_exclusions(conn)
            prev_sources = load_snapshot_sources(conn)

        snapshot = normalize_snapshot(
            portfolio,
            manual,
            now=datetime.now(timezone.utc),
            previous=prev_sources,
            exclusions=exclusions,
        )
        snapshot["dashboard"] = merge_saved_portfolio(portfolio, previous_portfolio)
        appended = append_snapshot(snapshot)

        finished_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        summary = (
            f"Appended snapshot for {snapshot['date']} ({len(snapshot['holdings'])} holdings)"
            if appended
            else f"Updated live dashboard ({snapshot['date']} snapshot already recorded)"
        )
        with write_db() as conn:
            conn.execute(
                "UPDATE sync_runs SET finished_at = ?, status = 'success', summary = ? WHERE id = ?",
                (finished_at, summary, run_id),
            )
        return {
            "id": run_id,
            "job": "snapshot",
            "trigger": trigger,
            "status": "success",
            "appended": appended,
            "date": snapshot["date"],
            "summary": summary,
            "started_at": started_at,
            "finished_at": finished_at,
        }
    except Exception as exc:
        finished_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        err_msg = str(exc) if isinstance(exc, (RuntimeError, ValueError)) else "Snapshot sync failed"
        with write_db() as conn:
            conn.execute(
                "UPDATE sync_runs SET finished_at = ?, status = 'failed', error = ? WHERE id = ?",
                (finished_at, err_msg, run_id),
            )
        logger.warning("Snapshot sync failed: %s", type(exc).__name__)
        raise
