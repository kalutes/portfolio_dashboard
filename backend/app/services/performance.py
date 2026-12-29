from __future__ import annotations

import math
from typing import Any


def unrealized_performance(value: float | None, basis: float | None) -> dict[str, float | None]:
    """Unrealized price gain only; missing or negative basis is never treated as zero cost."""
    cost_basis = basis if basis is not None and math.isfinite(basis) and basis >= 0 else None
    gain: float | None = None
    if value is not None and math.isfinite(value) and cost_basis is not None:
        diff = value - cost_basis
        if math.isfinite(diff):
            gain = diff
    gain_pct: float | None = None
    if gain is not None and cost_basis is not None and cost_basis > 0:
        ratio = (gain / cost_basis) * 100.0
        if math.isfinite(ratio):
            gain_pct = ratio
    return {
        "cost_basis": cost_basis,
        "gain": gain,
        "gain_percent": gain_pct,
    }


def _money_amount(obj: Any) -> float | None:
    if isinstance(obj, dict):
        val = obj.get("amount")
    else:
        val = obj
    if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
        return float(val)
    return None


def position_performance(position: dict[str, Any]) -> dict[str, Any]:
    """Display-only estimate. Never mutates missing source basis in the database."""
    value = _money_amount(position.get("value"))
    reported_basis = _money_amount(position.get("costBasis"))
    reported = unrealized_performance(value, reported_basis)
    if reported["cost_basis"] is not None:
        return {
            **reported,
            "basis_estimated": False,
            "missing_basis_value": 0.0,
        }

    known_basis = 0.0
    missing_fraction = 1.0
    units = position.get("units")
    lots = position.get("lots") or []
    quantifiable_lots = [
        lot
        for lot in lots
        if isinstance(lot.get("quantity"), (int, float))
        and not isinstance(lot.get("quantity"), bool)
        and math.isfinite(lot["quantity"])
        and lot["quantity"] >= 0
    ]
    if (
        isinstance(units, (int, float))
        and not isinstance(units, bool)
        and math.isfinite(units)
        and units > 0
        and lots
        and sum(float(lot["quantity"]) for lot in quantifiable_lots) <= units * (1.0 + 1e-12)
    ):
        known_units = 0.0
        for lot in quantifiable_lots:
            qty = float(lot["quantity"])
            basis = _money_amount(lot.get("costBasis"))
            if qty > 0 and basis is not None and basis >= 0:
                known_units += qty
                known_basis += basis
        missing_fraction = max(0.0, (units - known_units) / units)
        if abs(units - known_units) <= units * 1e-12:
            missing_fraction = 0.0

    missing_basis_value: float | None
    if missing_fraction == 0.0:
        missing_basis_value = 0.0
    elif value is not None and value >= 0:
        missing_basis_value = value * missing_fraction
    else:
        missing_basis_value = None

    estimated_basis = None if missing_basis_value is None else known_basis + missing_basis_value
    perf = unrealized_performance(value, estimated_basis)
    return {
        **perf,
        "basis_estimated": missing_fraction > 0.0,
        "missing_basis_value": missing_basis_value,
    }
