from __future__ import annotations

import sqlite3

from app.db import read_db, write_db


def exclusion_reason(account_id: str, exclusions: list[dict[str, str]]) -> str | None:
    for entry in exclusions:
        if entry["accountId"] == account_id:
            return entry["reason"]
    return None


def read_account_exclusions(conn: sqlite3.Connection | None = None) -> list[dict[str, str]]:
    def _query(c: sqlite3.Connection) -> list[dict[str, str]]:
        exists = c.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'account_exclusions'"
        ).fetchone()
        if exists is None:
            return []
        rows = c.execute("SELECT accountId, reason FROM account_exclusions ORDER BY accountId").fetchall()
        return [{"accountId": str(r["accountId"]), "reason": str(r["reason"])} for r in rows]

    if conn is not None:
        return _query(conn)
    with read_db() as c:
        return _query(c)


def set_account_exclusion(account_id: str, reason: str) -> dict[str, str]:
    aid = account_id.strip()
    rsn = reason.strip()
    if not aid or not rsn or len(rsn) > 1000:
        raise ValueError("Invalid account exclusion: non-empty accountId and reason required.")
    with write_db() as conn:
        conn.execute(
            """
            INSERT INTO account_exclusions (accountId, reason) VALUES (?, ?)
            ON CONFLICT(accountId) DO UPDATE SET reason = excluded.reason
            """,
            (aid, rsn),
        )
    return {"accountId": aid, "reason": rsn}


def remove_account_exclusion(account_id: str) -> bool:
    aid = account_id.strip()
    if not aid:
        raise ValueError("Invalid accountId.")
    with write_db() as conn:
        cur = conn.execute("DELETE FROM account_exclusions WHERE accountId = ?", (aid,))
        return cur.rowcount > 0
