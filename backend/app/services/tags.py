from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

from app.db import read_db, write_db


def _normalize_symbol(symbol: str) -> str:
    cleaned = symbol.strip().upper()
    if not cleaned or len(cleaned) > 80:
        raise ValueError("Symbol must be 1–80 non-empty characters.")
    return cleaned


def _clean_optional(value: str | None, max_len: int = 120) -> str | None:
    if value is None:
        return None
    s = value.strip()
    if not s:
        return None
    if len(s) > max_len:
        raise ValueError(f"Field exceeds maximum length of {max_len} characters.")
    return s


def load_asset_tags_map(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    rows = conn.execute(
        "SELECT symbol, asset_class, region, theme, notes, updated_at FROM asset_tags ORDER BY symbol"
    ).fetchall()
    return {
        str(r["symbol"]).upper(): {
            "symbol": str(r["symbol"]).upper(),
            "asset_class": str(r["asset_class"]),
            "region": r["region"],
            "theme": r["theme"],
            "notes": r["notes"],
            "updated_at": str(r["updated_at"]),
        }
        for r in rows
    }


def list_asset_tags() -> list[dict[str, Any]]:
    with read_db() as conn:
        return list(load_asset_tags_map(conn).values())


def upsert_asset_tag(
    symbol: str,
    asset_class: str,
    region: str | None = None,
    theme: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    sym = _normalize_symbol(symbol)
    ac = asset_class.strip()
    if not ac or len(ac) > 80:
        raise ValueError("asset_class must be 1–80 non-empty characters.")
    reg = _clean_optional(region, 80)
    thm = _clean_optional(theme, 80)
    nts = _clean_optional(notes, 500)
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    with write_db() as conn:
        conn.execute(
            """
            INSERT INTO asset_tags (symbol, asset_class, region, theme, notes, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol) DO UPDATE SET
                asset_class = excluded.asset_class,
                region = excluded.region,
                theme = excluded.theme,
                notes = excluded.notes,
                updated_at = excluded.updated_at
            """,
            (sym, ac, reg, thm, nts, now_iso),
        )
    return {
        "symbol": sym,
        "asset_class": ac,
        "region": reg,
        "theme": thm,
        "notes": nts,
        "updated_at": now_iso,
    }


def upsert_asset_tags_batch(tags: list[dict[str, Any]]) -> list[dict[str, Any]]:
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    normalized: list[tuple[str, str, str | None, str | None, str | None]] = []
    for item in tags:
        sym = _normalize_symbol(str(item.get("symbol", "")))
        ac = str(item.get("asset_class", "")).strip()
        if not ac or len(ac) > 80:
            raise ValueError(f"asset_class for {sym} must be 1–80 non-empty characters.")
        reg = _clean_optional(item.get("region"), 80)
        thm = _clean_optional(item.get("theme"), 80)
        nts = _clean_optional(item.get("notes"), 500)
        normalized.append((sym, ac, reg, thm, nts))

    with write_db() as conn:
        for sym, ac, reg, thm, nts in normalized:
            conn.execute(
                """
                INSERT INTO asset_tags (symbol, asset_class, region, theme, notes, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    asset_class = excluded.asset_class,
                    region = excluded.region,
                    theme = excluded.theme,
                    notes = excluded.notes,
                    updated_at = excluded.updated_at
                """,
                (sym, ac, reg, thm, nts, now_iso),
            )
    return [
        {
            "symbol": sym,
            "asset_class": ac,
            "region": reg,
            "theme": thm,
            "notes": nts,
            "updated_at": now_iso,
        }
        for sym, ac, reg, thm, nts in normalized
    ]


def delete_asset_tag(symbol: str) -> bool:
    sym = _normalize_symbol(symbol)
    with write_db() as conn:
        cur = conn.execute("DELETE FROM asset_tags WHERE symbol = ?", (sym,))
        return cur.rowcount > 0
