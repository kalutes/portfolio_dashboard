from __future__ import annotations

import math
import re
import sqlite3
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from app.db import read_db, write_db
from app.services.money import parse_timestamp_dt, valid_iso_date
from app.services.yahoo import Quote, get_yahoo_quote

_QUOTE_SYMBOL_RE = re.compile(r"^[A-Za-z0-9.^=_-]+$")


class ManualInputError(ValueError):
    pass


def _validate_text(val: str, label: str, required: bool = True, max_len: int = 120) -> str:
    cleaned = val.strip()
    if (required and not cleaned) or len(cleaned) > max_len:
        raise ManualInputError(f"{label}: enter a value of at most {max_len} characters.")
    return cleaned


def _validate_date_not_future(val: str | None, label: str) -> str | None:
    if val is None or not val.strip():
        return None
    s = val.strip()
    today = datetime.now(timezone.utc).date().isoformat()
    if not valid_iso_date(s) or s > today:
        raise ManualInputError(f"{label}: enter a valid, non-future YYYY-MM-DD date.")
    return s


def _validate_number(val: float, label: str) -> float:
    if not math.isfinite(val) or abs(val) > 1e15:
        raise ManualInputError(f"{label}: value is outside the supported range.")
    return float(val)


def read_manual_snapshot(conn: sqlite3.Connection) -> dict[str, list[dict[str, Any]]]:
    accounts = [
        {"id": str(r["id"]), "name": str(r["name"]), "institution": str(r["institution"])}
        for r in conn.execute("SELECT id, name, institution FROM manual_accounts ORDER BY name, id").fetchall()
    ]
    holdings = [
        {
            "id": str(r["id"]),
            "accountId": str(r["accountId"]),
            "symbol": str(r["symbol"]),
            "description": str(r["description"]),
            "quantity": float(r["quantity"]),
            "cashEquivalent": bool(r["cashEquivalent"] == 1),
            "quoteSymbol": str(r["quoteSymbol"]),
            "manualValue": None if r["manualValue"] is None else float(r["manualValue"]),
            "manualAsOf": r["manualAsOf"],
            "costBasis": None if r["costBasis"] is None else float(r["costBasis"]),
            "acquiredDate": r["acquiredDate"],
            "quotePrice": None if r["quotePrice"] is None else float(r["quotePrice"]),
            "quoteAsOf": r["quoteAsOf"],
            "quoteRetrievedAt": r["quoteRetrievedAt"],
        }
        for r in conn.execute("SELECT * FROM manual_holdings ORDER BY symbol, id").fetchall()
    ]
    return {"accounts": accounts, "holdings": holdings}


def save_manual_account(name: str, institution: str, account_id: str | None = None) -> dict[str, Any]:
    clean_name = _validate_text(name, "Account name", True, 120)
    clean_inst = _validate_text(institution, "Institution", True, 120)
    aid = account_id.strip() if account_id and account_id.strip() else str(uuid.uuid4())
    with write_db() as conn:
        if account_id and account_id.strip():
            existing = conn.execute("SELECT id FROM manual_accounts WHERE id = ?", (aid,)).fetchone()
            if existing is None:
                raise ManualInputError("Account no longer exists.")
            conn.execute(
                "UPDATE manual_accounts SET name = ?, institution = ? WHERE id = ?",
                (clean_name, clean_inst, aid),
            )
        else:
            conn.execute(
                "INSERT INTO manual_accounts (id, name, institution) VALUES (?, ?, ?)",
                (aid, clean_name, clean_inst),
            )
    return {"id": aid, "name": clean_name, "institution": clean_inst}


def delete_manual_account(account_id: str) -> bool:
    with write_db() as conn:
        cur = conn.execute("DELETE FROM manual_accounts WHERE id = ?", (account_id,))
        return cur.rowcount > 0


def save_manual_holding(
    *,
    account_id: str,
    symbol: str,
    description: str = "",
    quantity: float = 1.0,
    cash_equivalent: bool = False,
    quote_symbol: str = "",
    manual_value: float | None = None,
    manual_as_of: str | None = None,
    cost_basis: float | None = None,
    acquired_date: str | None = None,
    holding_id: str | None = None,
) -> dict[str, Any]:
    clean_symbol = _validate_text(symbol, "Symbol", True, 80)
    clean_desc = _validate_text(description, "Description", False, 240)
    clean_qty = _validate_number(quantity, "Quantity")
    clean_quote = _validate_text(quote_symbol, "Quote symbol", False, 40)
    if clean_quote and not _QUOTE_SYMBOL_RE.match(clean_quote):
        raise ManualInputError("Quote symbol contains unsupported characters.")

    clean_manual_val = _validate_number(manual_value, "Manual value") if manual_value is not None else None
    clean_manual_as_of = _validate_date_not_future(manual_as_of, "Manual valuation date")
    clean_cost_basis = _validate_number(cost_basis, "Cost basis") if cost_basis is not None else None
    if clean_cost_basis is not None and clean_cost_basis < 0:
        raise ManualInputError("Total cost basis must be zero or positive.")
    clean_acquired = _validate_date_not_future(acquired_date, "Acquisition date")

    if clean_manual_val is None and not clean_quote:
        raise ManualInputError("Enter a manual total value or a quote symbol.")
    if clean_manual_val is not None and clean_manual_as_of is None:
        raise ManualInputError("Enter a valid, non-future manual valuation date.")
    if clean_manual_val is None:
        clean_manual_as_of = None
    if clean_acquired and clean_manual_as_of and clean_acquired > clean_manual_as_of:
        raise ManualInputError("Acquisition date cannot be after the manual valuation date.")
    if clean_quote and clean_qty == 0:
        raise ManualInputError("A quoted holding needs a nonzero quantity.")

    hid = holding_id.strip() if holding_id and holding_id.strip() else str(uuid.uuid4())
    with write_db() as conn:
        if conn.execute("SELECT 1 FROM manual_accounts WHERE id = ?", (account_id,)).fetchone() is None:
            raise ManualInputError("Account no longer exists.")
        if holding_id and holding_id.strip():
            cur = conn.execute(
                """
                UPDATE manual_holdings SET
                    symbol = ?, description = ?, quantity = ?, cashEquivalent = ?,
                    quoteSymbol = ?, manualValue = ?, manualAsOf = ?,
                    costBasis = ?, acquiredDate = ?,
                    quotePrice = NULL, quoteAsOf = NULL, quoteRetrievedAt = NULL
                WHERE id = ? AND accountId = ?
                """,
                (
                    clean_symbol,
                    clean_desc,
                    clean_qty,
                    1 if cash_equivalent else 0,
                    clean_quote,
                    clean_manual_val,
                    clean_manual_as_of,
                    clean_cost_basis,
                    clean_acquired,
                    hid,
                    account_id,
                ),
            )
            if cur.rowcount == 0:
                raise ManualInputError("Holding no longer exists.")
        else:
            conn.execute(
                """
                INSERT INTO manual_holdings (
                    id, accountId, symbol, description, quantity, cashEquivalent,
                    quoteSymbol, manualValue, manualAsOf, costBasis, acquiredDate
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    hid,
                    account_id,
                    clean_symbol,
                    clean_desc,
                    clean_qty,
                    1 if cash_equivalent else 0,
                    clean_quote,
                    clean_manual_val,
                    clean_manual_as_of,
                    clean_cost_basis,
                    clean_acquired,
                ),
            )

    return {
        "id": hid,
        "accountId": account_id,
        "symbol": clean_symbol,
        "description": clean_desc,
        "quantity": clean_qty,
        "cashEquivalent": cash_equivalent,
        "quoteSymbol": clean_quote,
        "manualValue": clean_manual_val,
        "manualAsOf": clean_manual_as_of,
        "costBasis": clean_cost_basis,
        "acquiredDate": clean_acquired,
        "quotePrice": None,
        "quoteAsOf": None,
        "quoteRetrievedAt": None,
    }


def delete_manual_holding(holding_id: str) -> bool:
    with write_db() as conn:
        cur = conn.execute("DELETE FROM manual_holdings WHERE id = ?", (holding_id,))
        return cur.rowcount > 0


def manual_account_detail(
    account: dict[str, Any],
    holdings: list[dict[str, Any]],
    errors: set[str],
    now: datetime | None = None,
) -> dict[str, Any]:
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    notes: list[str] = []
    valuations: list[dict[str, Any]] = []

    for h in holdings:
        has_quote = h.get("quotePrice") is not None and bool(h.get("quoteAsOf"))
        quote_val = float(h["quotePrice"]) * float(h["quantity"]) if has_quote else None
        q_dt = parse_timestamp_dt(h.get("quoteAsOf")) if has_quote else None
        m_dt = parse_timestamp_dt(h.get("manualAsOf"))

        use_quote = (
            quote_val is not None
            and math.isfinite(quote_val)
            and q_dt is not None
            and (m_dt is None or q_dt >= m_dt)
        )
        amount = quote_val if use_quote else h.get("manualValue")
        as_of = h.get("quoteAsOf") if use_quote else h.get("manualAsOf")

        if h["id"] in errors:
            notes.append(
                f"{h['symbol']}: Yahoo quote unavailable; {'value unavailable' if amount is None else 'showing last-known value'}."
            )
        as_of_dt = parse_timestamp_dt(as_of)
        if as_of_dt is None or (ref - as_of_dt).total_seconds() > 86400:
            notes.append(
                f"{h['symbol']}: {'valuation is over 24 hours old' if as_of else 'valuation date unavailable'}."
            )
        valuations.append({"holding": h, "amount": amount, "as_of": as_of, "use_quote": use_quote})

    total = sum(float(v["amount"]) for v in valuations) if all(v["amount"] is not None for v in valuations) else None
    cash_rows = [v for v in valuations if v["holding"]["cashEquivalent"]]
    cash = sum(float(v["amount"]) for v in cash_rows) if all(v["amount"] is not None for v in cash_rows) else None

    dated = sorted(str(v["as_of"]) for v in valuations if v["as_of"])
    as_of = dated[0] if len(dated) == len(valuations) and dated else None
    retrieved_at = ref.isoformat().replace("+00:00", "Z")
    if total is None:
        notes.append("Account total unavailable because one or more holdings have no valuation.")

    return {
        "manual": True,
        "notes": notes,
        "account": {
            "id": f"manual:{account['id']}",
            "rawManualId": account["id"],
            "connectionId": "",
            "name": account["name"],
            "institution": account["institution"],
            "suffix": None,
            "type": "Manual account",
            "total": {"amount": total},
            "holdingsAt": as_of,
            "holdingsUnavailable": False,
            "syncing": False,
        },
        "balances": {
            "data": [{"amount": cash}],
            "retrievedAt": retrieved_at,
            "error": None,
        },
        "positions": {
            "data": {
                "asOf": as_of,
                "rows": [
                    {
                        "id": v["holding"]["id"],
                        "symbol": v["holding"]["symbol"],
                        "costBasis": {"amount": v["holding"]["costBasis"]},
                        "acquiredDate": v["holding"]["acquiredDate"],
                        "lots": [],
                        "cashEquivalent": bool(v["holding"]["cashEquivalent"]),
                        "description": (
                            f"{v['holding']['description'] or v['holding']['symbol']} · "
                            f"{'Yahoo' if v['use_quote'] else 'Manual'} · "
                            f"{str(v['as_of'])[:10] if v['as_of'] else 'Undated'}"
                        ),
                        "kind": "other",
                        "units": float(v["holding"]["quantity"]),
                        "price": {"amount": float(v["holding"]["quotePrice"]) if v["use_quote"] else None},
                        "value": {"amount": float(v["amount"]) if v["amount"] is not None else None},
                        "quoteSymbol": v["holding"]["quoteSymbol"],
                        "manualValue": v["holding"]["manualValue"],
                        "manualAsOf": v["holding"]["manualAsOf"],
                    }
                    for v in valuations
                ],
            },
            "retrievedAt": retrieved_at,
            "error": None,
        },
    }


def read_manual_portfolio(conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Read saved manual valuations only (never fetches quotes)."""
    try:
        if conn is not None:
            snapshot = read_manual_snapshot(conn)
        else:
            with read_db() as c:
                snapshot = read_manual_snapshot(c)
        details = []
        for acct in snapshot["accounts"]:
            acct_holdings = [h for h in snapshot["holdings"] if h["accountId"] == acct["id"]]
            detail = manual_account_detail(acct, acct_holdings, set())
            detail["balances"]["retrievedAt"] = detail["account"]["holdingsAt"] or ""
            detail["positions"]["retrievedAt"] = detail["account"]["holdingsAt"] or ""
            details.append(detail)
        return {"details": details, "error": None}
    except Exception:
        return {"details": [], "error": "Saved manual holdings are unavailable."}


def refresh_manual_quotes(
    snapshot: dict[str, list[dict[str, Any]]],
    get_quote: Callable[[str], Quote] = get_yahoo_quote,
    save_quote: Callable[[dict[str, Any], Quote], None] | None = None,
    now: datetime | None = None,
    force: bool = False,
) -> tuple[list[dict[str, Any]], set[str]]:
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)

    holdings = [dict(h) for h in snapshot["holdings"]]
    errors: set[str] = set()

    def _is_due(h: dict[str, Any]) -> bool:
        if not h.get("quoteSymbol"):
            return False
        if force or not h.get("quoteRetrievedAt"):
            return True
        ret_dt = parse_timestamp_dt(h.get("quoteRetrievedAt"))
        return ret_dt is None or (ref - ret_dt).total_seconds() >= 300

    due = [h for h in holdings if _is_due(h)]
    symbols = list(dict.fromkeys(h["quoteSymbol"] for h in due))

    def _default_save(h: dict[str, Any], q: Quote) -> None:
        with write_db() as conn:
            conn.execute(
                """
                UPDATE manual_holdings
                SET quotePrice = ?, quoteAsOf = ?, quoteRetrievedAt = ?
                WHERE id = ? AND quoteSymbol = ? AND quantity = ?
                """,
                (q.price, q.as_of, q.retrieved_at, h["id"], h["quoteSymbol"], h["quantity"]),
            )

    saver = save_quote or _default_save

    def _fetch(sym: str) -> tuple[str, Quote | None]:
        try:
            return sym, get_quote(sym)
        except Exception:
            return sym, None

    if symbols:
        with ThreadPoolExecutor(max_workers=min(4, len(symbols))) as pool:
            results = dict(pool.map(_fetch, symbols))
    else:
        results = {}

    for h in due:
        q = results.get(h["quoteSymbol"])
        if q is None:
            errors.add(h["id"])
            continue
        try:
            saver(h, q)
        except Exception:
            errors.add(h["id"])
        h["quotePrice"] = q.price
        h["quoteAsOf"] = q.as_of
        h["quoteRetrievedAt"] = q.retrieved_at

    return holdings, errors


def load_manual_portfolio(
    get_quote: Callable[[str], Quote] = get_yahoo_quote,
    force_quotes: bool = False,
) -> dict[str, Any]:
    try:
        with read_db() as conn:
            snapshot = read_manual_snapshot(conn)
        holdings, errors = refresh_manual_quotes(snapshot, get_quote=get_quote, force=force_quotes)
        details = [
            manual_account_detail(
                acct,
                [h for h in holdings if h["accountId"] == acct["id"]],
                errors,
            )
            for acct in snapshot["accounts"]
        ]
        return {"details": details, "error": None}
    except Exception:
        return {"details": [], "error": "Manual holdings could not be loaded."}
