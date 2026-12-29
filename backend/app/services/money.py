from __future__ import annotations

import math
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal

DisplayCurrency = Literal["USD", "JPY"]


def numeric(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        f = float(value)
        return f if math.isfinite(f) else None
    if isinstance(value, Decimal):
        f = float(value)
        return f if math.isfinite(f) else None
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            f = float(s)
        except ValueError:
            return None
        return f if math.isfinite(f) else None
    return None


def valid_iso_date(value: str | None) -> bool:
    if not value or len(value) != 10:
        return False
    try:
        parsed = date.fromisoformat(value)
        return parsed.isoformat() == value
    except ValueError:
        return False


def parse_timestamp(value: str | None) -> str | None:
    if not value or not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except ValueError:
        return None


def parse_timestamp_dt(value: str | None) -> datetime | None:
    iso = parse_timestamp(value)
    if iso is None:
        return None
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def is_stale(value: str | None, now: datetime | None = None) -> bool:
    dt = parse_timestamp_dt(value)
    if dt is None:
        return True
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    delta = (ref - dt).total_seconds()
    return delta < -300 or delta > 86400


def convert_usd(
    usd_amount: float | None,
    currency: DisplayCurrency,
    usd_jpy_rate: float | None,
) -> float | None:
    if usd_amount is None or not math.isfinite(usd_amount):
        return None
    if currency == "USD":
        return round(usd_amount, 2)
    if usd_jpy_rate is None or not math.isfinite(usd_jpy_rate) or usd_jpy_rate <= 0:
        return None
    return float(round(usd_amount * usd_jpy_rate, 0))


def format_cents_str(value: float) -> str:
    """Round a dollar amount to integer cents and render exact 2-decimal string."""
    cents = int(round(value * 100))
    sign = "-" if cents < 0 else ""
    abs_cents = abs(cents)
    return f"{sign}{abs_cents // 100}.{abs_cents % 100:02d}"
