from __future__ import annotations

import math
from typing import Any, Literal

from app.services.performance import position_performance, unrealized_performance

AllocationGroupBy = Literal["symbol", "account", "institution", "kind", "asset_class"]


def _money_amount(obj: Any) -> float | None:
    if isinstance(obj, dict):
        val = obj.get("amount")
    else:
        val = obj
    if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
        return float(val)
    return None


def allocation_segments(row: dict[str, Any]) -> list[dict[str, Any]]:
    amount = row["amount"]
    if row["is_cash"]:
        return [{"kind": "cash", "amount": amount}]
    cost_basis = row["cost_basis"]
    gain = row["gain"]
    if cost_basis is None or gain is None:
        return [{"kind": "value", "amount": amount}]
    if gain <= 0:
        return [{"kind": "basis", "amount": amount}]
    parts = [
        {"kind": "basis", "amount": cost_basis},
        {"kind": "gain", "amount": gain},
    ]
    return [p for p in parts if p["amount"] > 0]


def compute_allocation(
    account_details: list[dict[str, Any]],
    group_by: AllocationGroupBy = "symbol",
    asset_tags: dict[str, dict[str, Any]] | None = None,
    include_cash: bool = True,
) -> dict[str, Any]:
    """Compute consolidated allocation weights, cost basis, unrealized gains, and concentration."""
    tags = asset_tags or {}
    buckets: dict[str, dict[str, Any]] = {}
    partial = False

    def add(
        key: str,
        label: str,
        value_amount: float | None,
        is_cash: bool,
        perf: dict[str, Any] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        nonlocal partial
        if not label.strip():
            partial = True
            return
        valid_val = value_amount is not None and math.isfinite(value_amount)
        if not valid_val:
            partial = True
        prev = buckets.get(key)
        basis = perf["cost_basis"] if perf else None
        valid_basis = basis is not None and math.isfinite(basis) and basis >= 0

        next_cost_basis: float | None
        if not is_cash and valid_val and valid_basis and (prev is None or prev["cost_basis"] is not None):
            next_cost_basis = (prev["cost_basis"] if prev else 0.0) + float(basis)
        else:
            next_cost_basis = None

        prev_mbv = prev["missing_basis_value"] if prev else 0.0
        perf_mbv = perf["missing_basis_value"] if perf else 0.0
        next_mbv = None if (prev_mbv is None or perf_mbv is None) else float(prev_mbv) + float(perf_mbv)

        merged_extra = dict(prev.get("meta", {})) if prev else {}
        if extra:
            merged_extra.update({k: v for k, v in extra.items() if v is not None})

        buckets[key] = {
            "key": key,
            "label": label,
            "amount": (prev["amount"] if prev else 0.0) + (float(value_amount) if valid_val else 0.0),
            "cost_basis": next_cost_basis,
            "is_cash": is_cash if prev is None else (prev["is_cash"] and is_cash),
            "basis_estimated": (prev["basis_estimated"] if prev else False)
            or (bool(perf["basis_estimated"]) if perf else False),
            "missing_basis_value": next_mbv,
            "position_count": (prev["position_count"] if prev else 0) + (0 if is_cash else 1),
            "meta": merged_extra,
        }

    for detail in account_details:
        acct = detail.get("account") or {}
        acct_name = str(acct.get("name") or "Unnamed account")
        acct_inst = str(acct.get("institution") or "Unknown institution")
        acct_id = str(acct.get("id") or acct_name)

        balances = (detail.get("balances") or {}).get("data")
        positions_data = (detail.get("positions") or {}).get("data")
        positions = positions_data.get("rows") if isinstance(positions_data, dict) else None

        if not balances or positions is None:
            partial = True

        has_cash = False
        for bal in balances or []:
            amt = _money_amount(bal)
            if amt is not None:
                has_cash = True
            if include_cash:
                if group_by == "account":
                    add(f"account:{acct_id}", acct_name, amt, True, extra={"institution": acct_inst})
                elif group_by == "institution":
                    add(f"institution:{acct_inst}", acct_inst, amt, True)
                else:
                    add("cash", "Cash", amt, True, extra={"asset_class": "Cash"})

        for pos in positions or []:
            val_amt = _money_amount(pos.get("value"))
            if pos.get("cashEquivalent"):
                # SnapTrade cash already includes cash equivalents; only use as partial fallback when cash absent.
                if not has_cash:
                    partial = True
                    if include_cash:
                        if group_by == "account":
                            add(f"account:{acct_id}", acct_name, val_amt, True, extra={"institution": acct_inst})
                        elif group_by == "institution":
                            add(f"institution:{acct_inst}", acct_inst, val_amt, True)
                        else:
                            add("cash", "Cash", val_amt, True, extra={"asset_class": "Cash"})
                continue

            symbol = str(pos.get("symbol") or "").strip()
            perf = position_performance(pos)
            tag = tags.get(symbol.upper())

            if group_by == "symbol":
                add(
                    f"symbol:{symbol}",
                    symbol,
                    val_amt,
                    False,
                    perf,
                    extra={
                        "asset_class": tag["asset_class"] if tag else None,
                        "region": tag["region"] if tag else None,
                        "theme": tag["theme"] if tag else None,
                    },
                )
            elif group_by == "account":
                add(f"account:{acct_id}", acct_name, val_amt, False, perf, extra={"institution": acct_inst})
            elif group_by == "institution":
                add(f"institution:{acct_inst}", acct_inst, val_amt, False, perf)
            elif group_by == "kind":
                kind_label = str(pos.get("kind") or "other").replace("_", " ").title()
                add(f"kind:{kind_label.lower()}", kind_label, val_amt, False, perf)
            elif group_by == "asset_class":
                ac = tag["asset_class"] if tag else "Unclassified"
                add(f"asset_class:{ac.lower()}", ac, val_amt, False, perf)

    raw_rows = [r for r in buckets.values() if abs(r["amount"]) > 1e-9]
    raw_rows.sort(key=lambda r: (-r["amount"], r["label"]))

    total = sum(r["amount"] for r in raw_rows)
    chartable = math.isfinite(total) and total > 0 and all(r["amount"] >= 0 for r in raw_rows)

    rows: list[dict[str, Any]] = []
    for r in raw_rows:
        perf = unrealized_performance(r["amount"], r["cost_basis"])
        pct = (r["amount"] / total) * 100.0 if chartable else None
        enriched = {
            "symbol": r["label"],
            "key": r["key"],
            "amount": r["amount"],
            "percent": pct,
            "cost_basis": perf["cost_basis"],
            "gain": perf["gain"],
            "gain_percent": perf["gain_percent"],
            "is_cash": r["is_cash"],
            "basis_estimated": r["basis_estimated"],
            "missing_basis_value": r["missing_basis_value"],
            "position_count": r["position_count"],
            "asset_class": r["meta"].get("asset_class"),
            "region": r["meta"].get("region"),
            "theme": r["meta"].get("theme"),
            "institution": r["meta"].get("institution"),
        }
        enriched["segments"] = allocation_segments(enriched)
        rows.append(enriched)

    # Concentration metrics (non-negative weights only)
    concentration: dict[str, float | None] = {
        "top_1_pct": None,
        "top_3_pct": None,
        "top_5_pct": None,
        "hhi": None,
    }
    if chartable and rows:
        pcts = [float(r["percent"]) for r in rows if r["percent"] is not None]
        concentration = {
            "top_1_pct": round(sum(pcts[:1]), 2),
            "top_3_pct": round(sum(pcts[:3]), 2),
            "top_5_pct": round(sum(pcts[:5]), 2),
            "hhi": round(sum((p / 100.0) ** 2 for p in pcts), 4),
        }

    return {
        "group_by": group_by,
        "partial": partial,
        "total": total,
        "chartable": chartable,
        "concentration": concentration,
        "rows": rows,
    }
