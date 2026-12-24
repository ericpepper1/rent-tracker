"""SQLite storage: one file (data/prices.db), safe to re-run on the same day."""
from __future__ import annotations

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "prices.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS observations (
    scraped_on  TEXT NOT NULL,          -- YYYY-MM-DD
    building    TEXT NOT NULL,
    plan        TEXT NOT NULL,
    unit        TEXT NOT NULL DEFAULT '',
    price       INTEGER NOT NULL,
    beds        REAL,
    baths       REAL,
    sqft        INTEGER,
    available   TEXT,
    PRIMARY KEY (scraped_on, building, plan, unit)
);
CREATE TABLE IF NOT EXISTS api_usage (
    service     TEXT NOT NULL,
    month       TEXT NOT NULL,           -- YYYY-MM
    count       INTEGER NOT NULL,
    PRIMARY KEY (service, month)
);
CREATE TABLE IF NOT EXISTS runs (
    scraped_on  TEXT NOT NULL,
    building    TEXT NOT NULL,
    status      TEXT NOT NULL,           -- ok | empty | error
    count       INTEGER NOT NULL,
    message     TEXT,
    PRIMARY KEY (scraped_on, building)
);
"""


def connect(path: Path = DB_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def save_listings(conn, day: str, building: str, listings) -> None:
    # Replace today's rows for this building so a re-run doesn't leave stale units behind
    conn.execute("DELETE FROM observations WHERE scraped_on=? AND building=?", (day, building))
    conn.executemany(
        "INSERT OR REPLACE INTO observations VALUES (?,?,?,?,?,?,?,?,?)",
        [(day, building, l.plan, l.unit, l.price, l.beds, l.baths, l.sqft, l.available) for l in listings],
    )


def save_run(conn, day: str, building: str, status: str, count: int, message: str = "") -> None:
    conn.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?)", (day, building, status, count, message))
