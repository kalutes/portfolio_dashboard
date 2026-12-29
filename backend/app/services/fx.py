from __future__ import annotations

import logging
import sqlite3
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import httpx

from app.config import settings
from app.db import read_db, write_db

logger = logging.getLogger(__name__)

FRANKFURTER_BASE_URL = "https://api.frankfurter.dev/v1"


def upsert_fx_rates(
    conn: sqlite3.Connection,
    rates_by_date: dict[date, Decimal],
    base_currency: str = "USD",
    quote_currency: str = "JPY",
    source: str = "frankfurter",
) -> tuple[int, int]:
    """Upsert daily FX rates. Returns (inserted, updated)."""
    inserted = 0
    updated = 0
    for rate_date, rate_val in sorted(rates_by_date.items()):
        d_str = rate_date.isoformat()
        rate_str = str(rate_val)
        existing = conn.execute(
            """
            SELECT rate FROM fx_rates
            WHERE rate_date = ? AND base_currency = ? AND quote_currency = ?
            """,
            (d_str, base_currency, quote_currency),
        ).fetchone()
        if existing is None:
            conn.execute(
                """
                INSERT INTO fx_rates (rate_date, base_currency, quote_currency, rate, source)
                VALUES (?, ?, ?, ?, ?)
                """,
                (d_str, base_currency, quote_currency, rate_str, source),
            )
            inserted += 1
        elif existing["rate"] != rate_str:
            conn.execute(
                """
                UPDATE fx_rates SET rate = ?, source = ?
                WHERE rate_date = ? AND base_currency = ? AND quote_currency = ?
                """,
                (rate_str, source, d_str, base_currency, quote_currency),
            )
            updated += 1
    return inserted, updated


def sync_fx_rates(
    start_date: date | None = None,
    trigger: str = "manual",
    client: httpx.Client | None = None,
) -> dict[str, object]:
    """Fetch USD->JPY daily rates from Frankfurter (ECB). Backfills from 2024-01-01 if empty."""
    run_id = str(uuid.uuid4())
    started_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    with write_db() as conn:
        conn.execute(
            """
            INSERT INTO sync_runs (id, job, trigger, started_at, status)
            VALUES (?, 'fx', ?, ?, 'running')
            """,
            (run_id, trigger, started_at),
        )

    try:
        if start_date is None:
            with read_db() as conn:
                row = conn.execute(
                    """
                    SELECT rate_date FROM fx_rates
                    WHERE base_currency = 'USD' AND quote_currency = 'JPY'
                    ORDER BY rate_date DESC LIMIT 1
                    """
                ).fetchone()
            if row is None:
                start_date = date(2024, 1, 1)
            else:
                start_date = date.fromisoformat(row["rate_date"]) - timedelta(days=7)

        url = f"{FRANKFURTER_BASE_URL}/{start_date.isoformat()}.."
        params = {"base": "USD", "symbols": "JPY"}
        owns_client = client is None
        http = client or httpx.Client(timeout=settings.fx_timeout_seconds)
        try:
            resp = http.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
        finally:
            if owns_client:
                http.close()

        rates_by_date: dict[date, Decimal] = {}
        raw_rates = data.get("rates", {})
        if "JPY" in raw_rates and not isinstance(raw_rates["JPY"], dict):
            rates_by_date[date.fromisoformat(data["date"])] = Decimal(str(raw_rates["JPY"]))
        else:
            for d_str, pair in raw_rates.items():
                if isinstance(pair, dict) and "JPY" in pair:
                    rates_by_date[date.fromisoformat(d_str)] = Decimal(str(pair["JPY"]))

        finished_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        with write_db() as conn:
            inserted, updated = upsert_fx_rates(conn, rates_by_date)
            summary = f"+{inserted} inserted, ~{updated} updated"
            conn.execute(
                """
                UPDATE sync_runs SET finished_at = ?, status = 'success', summary = ?
                WHERE id = ?
                """,
                (finished_at, summary, run_id),
            )
        return {
            "id": run_id,
            "job": "fx",
            "trigger": trigger,
            "status": "success",
            "inserted": inserted,
            "updated": updated,
            "summary": summary,
            "started_at": started_at,
            "finished_at": finished_at,
        }
    except Exception as exc:
        finished_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        with write_db() as conn:
            conn.execute(
                """
                UPDATE sync_runs SET finished_at = ?, status = 'failed', error = ?
                WHERE id = ?
                """,
                (finished_at, "FX sync failed", run_id),
            )
        logger.warning("FX rate sync failed: %s", type(exc).__name__)
        raise


class FxLookupCache:
    """In-memory sorted lookup for nearest-prior-date USD/JPY rates (handles weekends/holidays)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        rows = conn.execute(
            """
            SELECT rate_date, rate FROM fx_rates
            WHERE base_currency = 'USD' AND quote_currency = 'JPY'
            ORDER BY rate_date ASC
            """
        ).fetchall()
        self._dates: list[str] = [str(r["rate_date"]) for r in rows]
        self._rates: list[float] = [float(r["rate"]) for r in rows]

    @property
    def latest(self) -> float | None:
        return self._rates[-1] if self._rates else None

    @property
    def latest_date(self) -> str | None:
        return self._dates[-1] if self._dates else None

    def rate_on_or_before(self, target_day: str) -> float | None:
        if not self._dates:
            return None
        lo, hi = 0, len(self._dates) - 1
        idx = -1
        while lo <= hi:
            mid = (lo + hi) // 2
            if self._dates[mid] <= target_day:
                idx = mid
                lo = mid + 1
            else:
                hi = mid - 1
        if idx >= 0:
            return self._rates[idx]
        return self._rates[0]
