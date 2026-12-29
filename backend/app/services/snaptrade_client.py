from __future__ import annotations

from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from snaptrade_client import SnapTrade, SnapTradeAuth

from app.config import settings
from app.services.money import numeric, parse_timestamp

_UNIT_MULTIPLIER_KINDS = frozenset({"stock", "preferred_stock", "etf", "adr", "cef", "mutualfund", "crypto"})


def to_plain(obj: Any) -> Any:
    """Convert SnapTrade SDK frozendict/model objects to plain Python dicts/lists."""
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, Mapping):
        return {str(k): to_plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_plain(item) for item in obj]
    if hasattr(obj, "to_dict") and callable(obj.to_dict):
        return to_plain(obj.to_dict())
    return obj


def create_snaptrade_client(
    client_id: str | None = None,
    consumer_key: str | None = None,
) -> SnapTrade | None:
    cid = (client_id if client_id is not None else settings.snaptrade_client_id).strip()
    ckey = (consumer_key if consumer_key is not None else settings.snaptrade_consumer_key).strip()
    if not cid or not ckey:
        return None
    return SnapTrade(
        auth=SnapTradeAuth.personal_api_key(client_id=cid, consumer_key=ckey),
    )


def is_snaptrade_configured() -> bool:
    return bool(settings.snaptrade_client_id.strip() and settings.snaptrade_consumer_key.strip())


def safe_error(exc: BaseException) -> str:
    status = getattr(exc, "status", None)
    if status is None:
        resp = getattr(exc, "response", None)
        status = getattr(resp, "status_code", None) or getattr(resp, "status", None)
    if status in (401, 403):
        return "Access denied. Check your Personal API credentials and brokerage connection."
    if status == 429:
        return "SnapTrade rate limit reached during sync. Saved data will update on the next sync."
    return "Could not retrieve this data from SnapTrade during sync. The next sync will try again."


def normalize_account(raw: dict[str, Any]) -> dict[str, Any]:
    a = to_plain(raw)
    number = a.get("number")
    suffix = str(number)[-4:] if isinstance(number, str) and number else None
    balance = a.get("balance") or {}
    total = balance.get("total") or {}
    sync_status = a.get("sync_status") or {}
    holdings_sync = sync_status.get("holdings") or {}
    return {
        "id": str(a.get("id") or ""),
        "connectionId": str(a.get("brokerage_authorization") or ""),
        "name": str(a.get("name") or "Unnamed account"),
        "institution": str(a.get("institution_name") or "Unknown institution"),
        "suffix": suffix,
        "type": str(a.get("raw_type") or a.get("account_category") or "Type unavailable"),
        "total": {"amount": numeric(total.get("amount"))},
        "holdingsAt": parse_timestamp(holdings_sync.get("last_successful_sync")),
        "holdingsUnavailable": holdings_sync.get("holdings_unavailable") is True,
        "syncing": holdings_sync.get("initial_sync_completed") is False,
    }


def normalize_balance(raw: dict[str, Any]) -> dict[str, float | None]:
    b = to_plain(raw)
    return {"amount": numeric(b.get("cash"))}


def normalize_position(raw: dict[str, Any]) -> dict[str, Any]:
    p = to_plain(raw)
    units = numeric(p.get("units"))
    price = numeric(p.get("price"))
    instrument = p.get("instrument") or {}
    kind = str(instrument.get("kind") or "other")

    if kind == "option":
        multiplier = numeric(instrument.get("multiplier"))
    elif kind in _UNIT_MULTIPLIER_KINDS:
        multiplier = 1.0
    else:
        multiplier = None

    value = numeric(units * price * multiplier) if (units is not None and price is not None and multiplier is not None) else None
    unit_basis = numeric(p.get("cost_basis"))
    cost_basis = (
        numeric(units * unit_basis * multiplier)
        if (units is not None and unit_basis is not None and multiplier is not None)
        else None
    )

    raw_lots = p.get("tax_lots") or []
    lots = []
    for lot in raw_lots:
        ts = parse_timestamp(lot.get("original_purchase_date"))
        lots.append(
            {
                "date": ts[:10] if ts else None,
                "quantity": numeric(lot.get("quantity")),
                "costBasis": {"amount": numeric(lot.get("cost_basis"))},
            }
        )

    acquired_date = lots[0]["date"] if len(lots) == 1 else None
    return {
        "symbol": str(instrument.get("symbol") or ""),
        "costBasis": {"amount": cost_basis},
        "acquiredDate": acquired_date,
        "lots": lots,
        "cashEquivalent": p.get("cash_equivalent") is True,
        "description": str(instrument.get("description") or kind),
        "kind": kind,
        "units": units,
        "price": {"amount": price},
        "value": {"amount": value},
    }


def normalize_connection(raw: dict[str, Any]) -> dict[str, str]:
    c = to_plain(raw)
    brokerage = c.get("brokerage") or {}
    name = (
        str(brokerage.get("display_name") or "").strip()
        or str(brokerage.get("name") or "").strip()
        or str(c.get("name") or "").strip()
        or "Brokerage connection"
    )
    disabled = c.get("disabled")
    if disabled is True:
        status = "Reconnect in SnapTrade"
    elif disabled is False:
        status = "Connected"
    else:
        status = "Status unknown"
    return {
        "id": str(c.get("id") or ""),
        "name": name,
        "status": status,
    }


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _section(fn: Any) -> dict[str, Any]:
    try:
        return {"data": fn(), "error": None, "retrievedAt": _now_iso()}
    except Exception as exc:
        return {"data": None, "error": safe_error(exc), "retrievedAt": _now_iso()}


def load_portfolio(client: Any) -> dict[str, Any]:
    """Fetch accounts, connections, balances, and positions concurrently from SnapTrade."""
    timeout = settings.snaptrade_timeout_seconds

    def _fetch_accounts() -> list[dict[str, Any]]:
        resp = client.account_information.list_user_accounts(timeout=timeout)
        body = to_plain(resp.body)
        return [normalize_account(a) for a in (body or [])]

    def _fetch_connections() -> list[dict[str, str]]:
        resp = client.connections.list_brokerage_authorizations(timeout=timeout)
        body = to_plain(resp.body)
        return [normalize_connection(c) for c in (body or [])]

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_accts = pool.submit(_section, _fetch_accounts)
        f_conns = pool.submit(_section, _fetch_connections)
        accounts = f_accts.result()
        connections = f_conns.result()

    acct_list: list[dict[str, Any]] = accounts["data"] or []

    def _fetch_detail(acct: dict[str, Any]) -> dict[str, Any]:
        aid = acct["id"]

        def _bal() -> list[dict[str, float | None]]:
            resp = client.account_information.get_user_account_balance(account_id=aid, timeout=timeout)
            return [normalize_balance(b) for b in (to_plain(resp.body) or [])]

        def _pos() -> dict[str, Any]:
            resp = client.account_information.get_all_account_positions(account_id=aid, timeout=timeout)
            body = to_plain(resp.body) or {}
            rows = [normalize_position(p) for p in (body.get("results") or [])]
            freshness_obj = body.get("data_freshness") or {}
            return {
                "rows": rows,
                "asOf": parse_timestamp(freshness_obj.get("as_of")),
            }

        with ThreadPoolExecutor(max_workers=2) as inner:
            f_bal = inner.submit(_section, _bal)
            f_pos = inner.submit(_section, _pos)
            return {
                "account": acct,
                "balances": f_bal.result(),
                "positions": f_pos.result(),
            }

    if acct_list:
        with ThreadPoolExecutor(max_workers=min(4, len(acct_list))) as pool:
            details = list(pool.map(_fetch_detail, acct_list))
    else:
        details = []

    return {
        "accounts": accounts,
        "connections": connections,
        "details": details,
        "retrievedAt": _now_iso(),
    }
