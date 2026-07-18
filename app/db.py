"""SQLite storage for ICS feeds and cached calendar events.

Single-file sqlite database, accessed via the stdlib sqlite3 module so we
keep the dependency surface small. A module-level lock serialises writes.
"""
from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timezone

DB_PATH = os.environ.get(
    "DB_PATH",
    os.path.join(os.path.dirname(__file__), "..", "data", "rsscalendar.db"),
)

_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS feeds (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL,
    url          TEXT NOT NULL,
    username     TEXT,
    password     TEXT,
    last_fetched TEXT,
    last_error   TEXT
);

CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    feed_id     INTEGER NOT NULL REFERENCES feeds(id) ON DELETE CASCADE,
    uid         TEXT NOT NULL,
    summary     TEXT,
    description TEXT,
    location    TEXT,
    start_dt    TEXT NOT NULL,
    end_dt      TEXT,
    url         TEXT,
    UNIQUE(feed_id, uid, start_dt)
);

CREATE INDEX IF NOT EXISTS idx_events_start ON events(start_dt);
CREATE INDEX IF NOT EXISTS idx_events_feed ON events(feed_id);
"""


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
    with _lock, _conn() as c:
        c.executescript(SCHEMA)


# --- feeds -----------------------------------------------------------------


def list_feeds() -> list[sqlite3.Row]:
    with _conn() as c:
        return c.execute("SELECT * FROM feeds ORDER BY id").fetchall()


def get_feed(feed_id: int) -> sqlite3.Row | None:
    with _conn() as c:
        return c.execute("SELECT * FROM feeds WHERE id = ?", (feed_id,)).fetchone()


def add_feed(name: str, url: str, username: str | None, password: str | None) -> int:
    with _lock, _conn() as c:
        cur = c.execute(
            "INSERT INTO feeds (name, url, username, password) VALUES (?,?,?,?)",
            (name, url, username or None, password or None),
        )
        return cur.lastrowid


def delete_feed(feed_id: int) -> None:
    with _lock, _conn() as c:
        c.execute("DELETE FROM feeds WHERE id = ?", (feed_id,))


def update_feed_status(feed_id: int, last_fetched: str, error: str | None) -> None:
    with _lock, _conn() as c:
        c.execute(
            "UPDATE feeds SET last_fetched = ?, last_error = ? WHERE id = ?",
            (last_fetched, error, feed_id),
        )


# --- events ----------------------------------------------------------------


def replace_events_for_feed(feed_id: int, events: list[dict]) -> None:
    with _lock, _conn() as c:
        c.execute("DELETE FROM events WHERE feed_id = ?", (feed_id,))
        c.executemany(
            """INSERT OR REPLACE INTO events
               (feed_id, uid, summary, description, location, start_dt, end_dt, url)
               VALUES (?,?,?,?,?,?,?,?)""",
            [
                (
                    feed_id,
                    e["uid"],
                    e["summary"],
                    e["description"],
                    e["location"],
                    e["start_dt"],
                    e["end_dt"],
                    e["url"],
                )
                for e in events
            ],
        )


def list_upcoming_events(
    start: datetime, end: datetime, limit: int = 200
) -> list[sqlite3.Row]:
    with _conn() as c:
        return c.execute(
            """SELECT e.*, f.name AS feed_name FROM events e
               JOIN feeds f ON f.id = e.feed_id
               WHERE e.start_dt >= ? AND e.start_dt <= ?
               ORDER BY e.start_dt ASC LIMIT ?""",
            (start.isoformat(), end.isoformat(), limit),
        ).fetchall()