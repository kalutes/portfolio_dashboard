from __future__ import annotations

import secrets
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.config import settings

_write_lock = threading.RLock()
_db_path_override: Path | None = None

_CORE_HISTORY_DDL = """
CREATE TABLE IF NOT EXISTS metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS portfolio_values (
    date TEXT PRIMARY KEY,
    totalValue TEXT,
    knownValue TEXT NOT NULL,
    unpricedHoldings INTEGER NOT NULL,
    estimatedHoldings INTEGER NOT NULL,
    stale INTEGER NOT NULL CHECK(stale IN (0,1)),
    retrievedAt TEXT
) STRICT;

CREATE TABLE IF NOT EXISTS portfolio_holdings (
    date TEXT NOT NULL REFERENCES portfolio_values(date),
    key TEXT NOT NULL,
    symbol TEXT NOT NULL,
    quantity TEXT,
    value TEXT,
    method TEXT NOT NULL,
    previousAnchor TEXT,
    nextAnchor TEXT,
    PRIMARY KEY(date, key)
) STRICT;
"""

_HISTORY_TRIGGERS_DDL = """
CREATE TRIGGER IF NOT EXISTS totals_no_update BEFORE UPDATE ON portfolio_values
BEGIN SELECT RAISE(ABORT, 'Daily history is append-only'); END;

CREATE TRIGGER IF NOT EXISTS totals_no_delete BEFORE DELETE ON portfolio_values
BEGIN SELECT RAISE(ABORT, 'Daily history is append-only'); END;

CREATE TRIGGER IF NOT EXISTS holdings_no_update BEFORE UPDATE ON portfolio_holdings
BEGIN SELECT RAISE(ABORT, 'Daily history is append-only'); END;

CREATE TRIGGER IF NOT EXISTS holdings_no_delete BEFORE DELETE ON portfolio_holdings
BEGIN SELECT RAISE(ABORT, 'Daily history is append-only'); END;

CREATE TRIGGER IF NOT EXISTS totals_no_backfill BEFORE INSERT ON portfolio_values
WHEN NEW.date <= (SELECT value FROM metadata WHERE key='historicalThrough')
BEGIN SELECT RAISE(ABORT, 'Historical seed is frozen'); END;

CREATE TRIGGER IF NOT EXISTS holdings_no_backfill BEFORE INSERT ON portfolio_holdings
WHEN NEW.date <= (SELECT value FROM metadata WHERE key='historicalThrough')
BEGIN SELECT RAISE(ABORT, 'Historical seed is frozen'); END;
"""

_OPERATIONAL_DDL = """
CREATE TABLE IF NOT EXISTS dashboard_state (
    id INTEGER PRIMARY KEY CHECK(id=1),
    body TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS latest_sources (
    source TEXT NOT NULL,
    section TEXT NOT NULL,
    observedAt TEXT NOT NULL,
    holdings TEXT NOT NULL,
    PRIMARY KEY(source, section)
) STRICT;

CREATE TABLE IF NOT EXISTS account_exclusions (
    accountId TEXT PRIMARY KEY CHECK(length(trim(accountId)) > 0),
    reason TEXT NOT NULL CHECK(length(trim(reason)) > 0)
) STRICT;

CREATE TABLE IF NOT EXISTS historical_trades (
    id TEXT PRIMARY KEY,
    date TEXT NOT NULL,
    symbol TEXT NOT NULL,
    description TEXT NOT NULL,
    account TEXT NOT NULL,
    institution TEXT NOT NULL,
    side TEXT NOT NULL CHECK(side IN ('BUY', 'SELL')),
    quantity TEXT NOT NULL,
    price TEXT,
    amount TEXT,
    dateBasis TEXT NOT NULL,
    source TEXT NOT NULL,
    notes TEXT NOT NULL
) STRICT;

CREATE INDEX IF NOT EXISTS historical_trades_date
    ON historical_trades(date DESC, id);

CREATE TABLE IF NOT EXISTS trade_account_links (
    accountId TEXT PRIMARY KEY,
    account TEXT NOT NULL,
    institution TEXT NOT NULL,
    coveredThrough TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS trade_sync_records (
    accountId TEXT NOT NULL,
    activityId TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('matched', 'added', 'review')),
    tradeId TEXT REFERENCES historical_trades(id),
    reason TEXT NOT NULL,
    observedAt TEXT NOT NULL,
    PRIMARY KEY(accountId, activityId)
) STRICT;

CREATE INDEX IF NOT EXISTS trade_sync_trade
    ON trade_sync_records(tradeId);

CREATE TABLE IF NOT EXISTS trade_sync_state (
    accountId TEXT PRIMARY KEY,
    attemptedAt TEXT NOT NULL,
    succeededAt TEXT,
    failed INTEGER NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS manual_accounts (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    institution TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS manual_holdings (
    id TEXT PRIMARY KEY,
    accountId TEXT NOT NULL REFERENCES manual_accounts(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    description TEXT NOT NULL,
    quantity REAL NOT NULL,
    cashEquivalent INTEGER NOT NULL CHECK(cashEquivalent IN (0, 1)),
    quoteSymbol TEXT NOT NULL,
    manualValue REAL,
    manualAsOf TEXT,
    costBasis REAL,
    acquiredDate TEXT,
    quotePrice REAL,
    quoteAsOf TEXT,
    quoteRetrievedAt TEXT
) STRICT;

CREATE TABLE IF NOT EXISTS fx_rates (
    rate_date TEXT NOT NULL,
    base_currency TEXT NOT NULL,
    quote_currency TEXT NOT NULL,
    rate TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'frankfurter',
    PRIMARY KEY(rate_date, base_currency, quote_currency)
) STRICT;

CREATE TABLE IF NOT EXISTS asset_tags (
    symbol TEXT PRIMARY KEY CHECK(length(trim(symbol)) > 0),
    asset_class TEXT NOT NULL CHECK(length(trim(asset_class)) > 0),
    region TEXT,
    theme TEXT,
    notes TEXT,
    updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS sync_runs (
    id TEXT PRIMARY KEY,
    job TEXT NOT NULL,
    trigger TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    summary TEXT,
    error TEXT
) STRICT;

CREATE INDEX IF NOT EXISTS sync_runs_started
    ON sync_runs(started_at DESC);
"""


def set_db_path_override(path: Path | None) -> None:
    """Used by tests to point all DB operations at an isolated temp SQLite file."""
    global _db_path_override
    _db_path_override = path


def get_db_path(path: Path | str | None = None) -> Path:
    if path is not None:
        return Path(path)
    if _db_path_override is not None:
        return _db_path_override
    return settings.resolved_db_path()


def _connect(path: Path, readonly: bool = False) -> sqlite3.Connection:
    if readonly:
        uri = f"file:{path.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=5.0, isolation_level=None)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), timeout=5.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.execute("PRAGMA foreign_keys = ON;")
    if not readonly:
        conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def read_db(path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    db_path = get_db_path(path)
    conn = _connect(db_path, readonly=True)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def write_db(path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    db_path = get_db_path(path)
    with _write_lock:
        conn = _connect(db_path, readonly=False)
        try:
            conn.execute("BEGIN IMMEDIATE;")
            yield conn
            if conn.in_transaction:
                conn.execute("COMMIT;")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()


def init_db(path: Path | str | None = None) -> Path:
    """Initialize schema safely without mutating frozen history or triggers."""
    db_path = get_db_path(path)
    with _write_lock:
        conn = _connect(db_path, readonly=False)
        try:
            conn.executescript(_CORE_HISTORY_DDL)
            conn.executescript(_HISTORY_TRIGGERS_DDL)
            conn.executescript(_OPERATIONAL_DDL)

            conn.execute("BEGIN IMMEDIATE;")
            try:
                sv = conn.execute("SELECT value FROM metadata WHERE key = 'schemaVersion'").fetchone()
                if sv is None:
                    conn.execute("INSERT INTO metadata (key, value) VALUES ('schemaVersion', '1')")
                elif sv["value"] != "1":
                    raise RuntimeError(f"Unsupported portfolio database schemaVersion: {sv['value']}")

                if conn.execute("SELECT 1 FROM metadata WHERE key = 'historicalThrough'").fetchone() is None:
                    conn.execute("INSERT INTO metadata (key, value) VALUES ('historicalThrough', '1900-01-01')")
                if conn.execute("SELECT 1 FROM metadata WHERE key = 'revision'").fetchone() is None:
                    conn.execute(
                        "INSERT INTO metadata (key, value) VALUES ('revision', ?)",
                        (secrets.token_hex(32),),
                    )
                conn.execute("COMMIT;")
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK;")
                raise
        finally:
            conn.close()

    return db_path
