from __future__ import annotations

import hashlib
import json
import logging
import math
import sqlite3
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from typing import Any

from app.config import settings
from app.db import read_db, write_db
from app.services.money import valid_iso_date
from app.services.snaptrade_client import create_snaptrade_client, to_plain

logger = logging.getLogger(__name__)

_NON_TRADES = frozenset(
    {
        "DEPOSIT",
        "SPINOFF",
        "REALIZEDGAINLOSS",
        "DIVIDEND",
        "SUBSTITUTE_DIVIDEND",
        "CONTRIBUTION",
        "WITHDRAWAL",
        "INTEREST",
        "FEE",
        "TAX",
        "TRANSFER",
        "EXTERNAL_ASSET_TRANSFER_IN",
        "EXTERNAL_ASSET_TRANSFER_OUT",
        "SPLIT",
        "ADJUSTMENT",
        "STOCK_DIVIDEND",
    }
)


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _day(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    candidate = value[:10]
    return candidate if valid_iso_date(candidate) else None


def _abs_num(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return abs(float(value))
    return None


def _symbol_key(symbol: str) -> str:
    return "".join(symbol.split()).upper()


def normalize_activity(raw_obj: dict[str, Any]) -> dict[str, Any] | None:
    raw = to_plain(raw_obj)
    act_type = str(raw.get("type") or "").upper()
    if act_type in _NON_TRADES:
        return None

    if act_type in ("BUY", "REI", "DIVIDENDREINVEST"):
        side: str | None = "BUY"
    elif act_type == "SELL":
        side = "SELL"
    else:
        side = None

    trade_date = _day(raw.get("trade_date"))
    settlement = _day(raw.get("settlement_date"))
    opt_sym = raw.get("option_symbol") or {}
    sym_obj = raw.get("symbol") or {}
    symbol = str(opt_sym.get("ticker") or sym_obj.get("symbol") or "").strip().upper()

    qty = _abs_num(raw.get("units"))
    price = _abs_num(raw.get("price"))
    amount = _abs_num(raw.get("amount"))
    fee = _abs_num(raw.get("fee"))
    curr_obj = raw.get("currency") or {}
    currency = str(curr_obj.get("code") or "")
    raw_id = str(raw.get("id") or "")
    eff_date = trade_date or settlement

    issue: str | None = None
    if side is None:
        issue = "Unsupported activity type; review required"
    elif not raw_id or not symbol or not eff_date or not qty:
        issue = "Missing trade identity, date, symbol or quantity"
    elif currency != "USD":
        issue = "Currency is not confirmed USD"

    return {
        "id": raw_id,
        "type": act_type,
        "date": eff_date,
        "settlement": settlement,
        "symbol": symbol,
        "quantity": qty,
        "price": price,
        "amount": amount,
        "currency": currency,
        "fee": fee,
        "side": side,
        "optionAction": str(raw.get("option_type") or ""),
        "issue": issue,
    }


def fetch_activities(
    account_info_client: Any,
    account_id: str,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    offset = 0
    expected: int | None = None
    timeout = settings.snaptrade_timeout_seconds

    for _page in range(100):
        response = None
        for attempt in range(4):
            try:
                response = account_info_client.get_account_activities(
                    account_id=account_id,
                    offset=offset,
                    limit=1000,
                    timeout=timeout,
                )
                break
            except Exception as exc:
                status = getattr(exc, "status", None)
                if status is None:
                    resp = getattr(exc, "response", None)
                    status = getattr(resp, "status_code", None) or getattr(resp, "status", None)
                if attempt >= 3 or (status != 429 and not (isinstance(status, int) and status >= 500)):
                    raise RuntimeError("Activity request failed") from exc
                sleep_fn(float(2**attempt))

        body = to_plain(response.body) if response is not None else {}
        data = body.get("data")
        pagination = body.get("pagination") or {}
        if not isinstance(data, list):
            raise RuntimeError("Invalid activity page")
        if pagination.get("offset") is not None and pagination["offset"] != offset:
            raise RuntimeError("Invalid activity offset")
        if pagination.get("total") is not None:
            total = pagination["total"]
            if not isinstance(total, int) or total < 0 or (expected is not None and expected != total):
                raise RuntimeError("Activity history changed during pagination")
            expected = total

        for raw in data:
            rid = raw.get("id") if isinstance(raw, dict) else None
            if rid and rid in seen:
                raise RuntimeError("Repeated activity page or ID")
            if rid:
                seen.add(rid)
            item = normalize_activity(raw)
            if item is not None:
                result.append(item)

        offset += len(data)
        if expected is not None and offset > expected:
            raise RuntimeError("Invalid activity count")
        limit = pagination.get("limit") or 1000
        if (expected is not None and offset == expected) or (expected is None and len(data) < limit):
            return result
        if not data:
            raise RuntimeError("Incomplete activity history")

    raise RuntimeError("Activity pagination limit exceeded")


def _near_date(activity: dict[str, Any], row: dict[str, Any]) -> bool:
    row_dt = date.fromisoformat(row["date"])
    for d_str in (activity.get("date"), activity.get("settlement")):
        if d_str and valid_iso_date(d_str):
            if abs((date.fromisoformat(d_str) - row_dt).days) <= 4:
                return True
    return False


def _same_economics(activity: dict[str, Any], row: dict[str, Any]) -> bool:
    qty = activity.get("quantity")
    if qty is None or abs(float(row["quantity"]) - float(qty)) > 1e-6:
        return False
    a_amt = activity.get("amount")
    r_amt = row.get("amount")
    a_price = activity.get("price")
    r_price = row.get("price")
    if a_amt is not None and r_amt is not None:
        diff = abs(float(r_amt) - float(a_amt))
        if diff < 1e-6:
            return True
        return diff <= 0.02 and (
            a_price is None or r_price is None or abs(float(r_price) - float(a_price)) <= 0.0001
        )
    return a_price is not None and r_price is not None and abs(float(r_price) - float(a_price)) <= 0.0001


def set_trade_account_link(account_id: str, account: str, institution: str, covered_through: str) -> dict[str, str]:
    aid = account_id.strip()
    acct = account.strip()
    inst = institution.strip()
    cov = covered_through.strip()
    if not aid or not acct or not inst or not valid_iso_date(cov):
        raise ValueError("Invalid trade account mapping")
    with write_db() as conn:
        conn.execute(
            """
            INSERT INTO trade_account_links (accountId, account, institution, coveredThrough)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(accountId) DO UPDATE SET
                account = excluded.account,
                institution = excluded.institution,
                coveredThrough = excluded.coveredThrough
            """,
            (aid, acct, inst, cov),
        )
    return {"accountId": aid, "account": acct, "institution": inst, "coveredThrough": cov}


def delete_trade_account_link(account_id: str) -> bool:
    with write_db() as conn:
        cur = conn.execute("DELETE FROM trade_account_links WHERE accountId = ?", (account_id,))
        return cur.rowcount > 0


def list_trade_account_links(conn: sqlite3.Connection | None = None) -> list[dict[str, str]]:
    def _query(c: sqlite3.Connection) -> list[dict[str, str]]:
        exists = c.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'trade_account_links'"
        ).fetchone()
        if exists is None:
            return []
        return [
            {
                "accountId": str(r["accountId"]),
                "account": str(r["account"]),
                "institution": str(r["institution"]),
                "coveredThrough": str(r["coveredThrough"]),
            }
            for r in c.execute(
                "SELECT accountId, account, institution, coveredThrough FROM trade_account_links ORDER BY institution, account"
            ).fetchall()
        ]

    if conn is not None:
        return _query(conn)
    with read_db() as c:
        return _query(c)


def list_review_records(conn: sqlite3.Connection | None = None) -> list[dict[str, Any]]:
    def _query(c: sqlite3.Connection) -> list[dict[str, Any]]:
        exists = c.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'trade_sync_records'"
        ).fetchone()
        if exists is None:
            return []
        rows = c.execute(
            """
            SELECT accountId, activityId, body, status, tradeId, reason, observedAt
            FROM trade_sync_records
            WHERE status = 'review'
            ORDER BY observedAt DESC, accountId, activityId
            """
        ).fetchall()
        return [
            {
                "accountId": str(r["accountId"]),
                "activityId": str(r["activityId"]),
                "activity": json.loads(str(r["body"])),
                "status": str(r["status"]),
                "tradeId": r["tradeId"],
                "reason": str(r["reason"]),
                "observedAt": str(r["observedAt"]),
            }
            for r in rows
        ]

    if conn is not None:
        return _query(conn)
    with read_db() as c:
        return _query(c)


def record_activities(
    account_id: str,
    activities: list[dict[str, Any]],
    observed_at: str,
) -> dict[str, int]:
    with write_db() as conn:
        link_row = conn.execute(
            "SELECT accountId, account, institution, coveredThrough FROM trade_account_links WHERE accountId = ?",
            (account_id,),
        ).fetchone()
        link = dict(link_row) if link_row is not None else None

        rows: list[dict[str, Any]] = []
        if link is not None:
            db_rows = conn.execute(
                "SELECT id, date, symbol, side, quantity, amount, price, source FROM historical_trades WHERE account = ? AND institution = ?",
                (link["account"], link["institution"]),
            ).fetchall()
            rows = [dict(r) for r in db_rows]

        counts = {"added": 0, "matched": 0, "review": 0, "unchanged": 0}
        for a in activities:
            body = json.dumps(a, sort_keys=True, separators=(",", ":"))
            activity_id = a["id"] or f"missing:{_sha256(body)}"
            prior = conn.execute(
                "SELECT * FROM trade_sync_records WHERE accountId = ? AND activityId = ?",
                (account_id, activity_id),
            ).fetchone()
            if prior is not None and str(prior["body"]) == body and str(prior["status"]) != "review":
                counts["unchanged"] += 1
                continue

            status = "review"
            trade_id: str | None = str(prior["tradeId"]) if (prior is not None and prior["tradeId"] is not None) else None
            reason = a.get("issue") or ("" if link is not None else "Account mapping required")

            if prior is not None and prior["tradeId"] is not None and (str(prior["body"]) != body or str(prior["status"]) == "review"):
                reason = "Previously linked activity changed; existing trade retained"

            if not reason and link is not None:
                nearby = [
                    r
                    for r in rows
                    if r["side"] == a["side"]
                    and _symbol_key(r["symbol"]) == _symbol_key(a["symbol"])
                    and _near_date(a, r)
                ]
                exact = [r for r in nearby if _same_economics(a, r)]
                competitors = [
                    other
                    for other in activities
                    if other is not a
                    and any(
                        other.get("side") == r["side"]
                        and _symbol_key(str(other.get("symbol") or "")) == _symbol_key(r["symbol"])
                        and _near_date(other, r)
                        and _same_economics(other, r)
                        for r in exact
                    )
                ]
                claimed = any(
                    conn.execute(
                        "SELECT 1 FROM trade_sync_records WHERE tradeId = ? AND NOT (accountId = ? AND activityId = ?)",
                        (r["id"], account_id, activity_id),
                    ).fetchone()
                    is not None
                    for r in exact
                )
                if len(exact) == 1 and not competitors and not claimed:
                    status = "matched"
                    trade_id = str(exact[0]["id"])
                    reason = "Matched account, symbol, side, quantity, economics and nearby trade/settlement date"
                elif any(
                    r["source"] != "SnapTrade activity" or abs(float(r["quantity"]) - float(a["quantity"])) <= 1e-6
                    for r in nearby
                ):
                    reason = "Potential duplicate, split adjustment, correction or ambiguous fills"
                elif str(a["date"]) <= str(link["coveredThrough"]):
                    reason = "Unmatched activity inside imported coverage"
                else:
                    status = "added"
                    trade_id = f"snaptrade:{_sha256(f'{account_id}:{activity_id}')}"
                    notes_parts = [
                        "Dividend reinvestment" if a["type"] in ("REI", "DIVIDENDREINVEST") else "",
                        a.get("optionAction") or "",
                        "Reported USD amount; may include fees. Not realized profit.",
                    ]
                    notes = ". ".join(p for p in notes_parts if p)
                    conn.execute(
                        """
                        INSERT INTO historical_trades (
                            id, date, symbol, description, account, institution, side,
                            quantity, price, amount, dateBasis, source, notes
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            trade_id,
                            a["date"],
                            a["symbol"],
                            a["symbol"],
                            link["account"],
                            link["institution"],
                            a["side"],
                            str(a["quantity"]),
                            None if a["price"] is None else str(a["price"]),
                            None if a["amount"] is None else str(a["amount"]),
                            "Reported trade or settlement date",
                            "SnapTrade activity",
                            notes,
                        ),
                    )
                    rows.append(
                        {
                            "id": trade_id,
                            "date": a["date"],
                            "symbol": a["symbol"],
                            "side": a["side"],
                            "quantity": str(a["quantity"]),
                            "price": None if a["price"] is None else str(a["price"]),
                            "amount": None if a["amount"] is None else str(a["amount"]),
                            "source": "SnapTrade activity",
                        }
                    )
                    reason = "New activity after imported coverage"

            conn.execute(
                """
                INSERT INTO trade_sync_records (accountId, activityId, body, status, tradeId, reason, observedAt)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(accountId, activityId) DO UPDATE SET
                    body = excluded.body,
                    status = excluded.status,
                    tradeId = excluded.tradeId,
                    reason = excluded.reason,
                    observedAt = excluded.observedAt
                """,
                (account_id, activity_id, body, status, trade_id, reason, observed_at),
            )
            counts[status] += 1

        conn.execute(
            """
            INSERT INTO trade_sync_state (accountId, attemptedAt, succeededAt, failed)
            VALUES (?, ?, ?, 0)
            ON CONFLICT(accountId) DO UPDATE SET
                attemptedAt = excluded.attemptedAt,
                succeededAt = excluded.succeededAt,
                failed = 0
            """,
            (account_id, observed_at, observed_at),
        )
        return counts


def record_sync_failure(account_id: str, observed_at: str) -> None:
    with write_db() as conn:
        conn.execute(
            """
            INSERT INTO trade_sync_state (accountId, attemptedAt, succeededAt, failed)
            VALUES (?, ?, NULL, 1)
            ON CONFLICT(accountId) DO UPDATE SET
                attemptedAt = excluded.attemptedAt,
                failed = 1
            """,
            (account_id, observed_at),
        )


def replay_saved_activities() -> dict[str, int]:
    """Replay previously fetched activities against updated links without calling SnapTrade."""
    with read_db() as conn:
        states = conn.execute(
            "SELECT accountId, attemptedAt FROM trade_sync_state WHERE failed = 0 ORDER BY accountId"
        ).fetchall()
        batches = []
        for s in states:
            recs = conn.execute(
                "SELECT body FROM trade_sync_records WHERE accountId = ? ORDER BY activityId",
                (s["accountId"],),
            ).fetchall()
            batches.append(
                (str(s["accountId"]), str(s["attemptedAt"]), [json.loads(str(r["body"])) for r in recs])
            )

    totals = {"added": 0, "matched": 0, "review": 0, "unchanged": 0}
    for aid, obs, acts in batches:
        c = record_activities(aid, acts, obs)
        for k in totals:
            totals[k] += c[k]
    return totals


def sync_trades(
    client: Any = None,
    trigger: str = "manual",
) -> dict[str, Any]:
    run_id = str(uuid.uuid4())
    observed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    with write_db() as conn:
        conn.execute(
            "INSERT INTO sync_runs (id, job, trigger, started_at, status) VALUES (?, 'trades', ?, ?, 'running')",
            (run_id, trigger, observed_at),
        )

    st_client = client if client is not None else create_snaptrade_client()
    if st_client is None:
        finished_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        with write_db() as conn:
            conn.execute(
                "UPDATE sync_runs SET finished_at = ?, status = 'failed', error = ? WHERE id = ?",
                (finished_at, "SnapTrade credentials are not configured.", run_id),
            )
        raise RuntimeError("SnapTrade credentials are not configured.")

    try:
        accts_resp = st_client.account_information.list_user_accounts(timeout=settings.snaptrade_timeout_seconds)
        accounts = to_plain(accts_resp.body) or []
    except Exception:
        record_sync_failure("__account_list__", observed_at)
        finished_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        with write_db() as conn:
            conn.execute(
                "UPDATE sync_runs SET finished_at = ?, status = 'failed', error = ? WHERE id = ?",
                (finished_at, "Could not list brokerage accounts.", run_id),
            )
        return {"id": run_id, "job": "trades", "status": "failed", "failed": 1, "added": 0, "matched": 0, "review": 0, "unchanged": 0}

    totals = {"failed": 0, "added": 0, "matched": 0, "review": 0, "unchanged": 0}

    def _sync_one(acct: dict[str, Any]) -> dict[str, int]:
        aid = str(acct.get("id") or "")
        if not aid:
            return {"failed": 1, "added": 0, "matched": 0, "review": 0, "unchanged": 0}
        try:
            acts = fetch_activities(st_client.account_information, aid)
            c = record_activities(aid, acts, observed_at)
            return {"failed": 0, **c}
        except Exception:
            record_sync_failure(aid, observed_at)
            return {"failed": 1, "added": 0, "matched": 0, "review": 0, "unchanged": 0}

    with ThreadPoolExecutor(max_workers=2) as pool:
        for res in pool.map(_sync_one, accounts):
            for k in totals:
                totals[k] += res[k]

    with write_db() as conn:
        conn.execute("DELETE FROM trade_sync_state WHERE accountId = '__account_list__'")
        finished_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        status = "partial" if totals["failed"] > 0 else "success"
        summary = f"+{totals['added']} added, {totals['matched']} matched, {totals['review']} review"
        if totals["failed"]:
            summary += f", {totals['failed']} failed"
        conn.execute(
            "UPDATE sync_runs SET finished_at = ?, status = ?, summary = ? WHERE id = ?",
            (finished_at, status, summary, run_id),
        )

    return {
        "id": run_id,
        "job": "trades",
        "trigger": trigger,
        "status": status,
        "summary": summary,
        "started_at": observed_at,
        "finished_at": finished_at,
        **totals,
    }
