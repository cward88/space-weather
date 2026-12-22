"""SQLite storage. History accumulates here, beyond the 1-30 days NOAA serves."""
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "spaceweather.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS readings (
    metric TEXT NOT NULL, ts TEXT NOT NULL, value REAL NOT NULL, source TEXT,
    PRIMARY KEY (metric, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS events (
    kind TEXT NOT NULL, id TEXT NOT NULL, ts TEXT NOT NULL, title TEXT, body TEXT,
    PRIMARY KEY (kind, id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS feed_status (
    feed TEXT PRIMARY KEY, last_success TEXT, last_attempt TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS nasa_calls (
    id INTEGER PRIMARY KEY, ts TEXT NOT NULL, status INTEGER,
    rate_limit INTEGER, remaining INTEGER);
CREATE INDEX IF NOT EXISTS nasa_calls_ts ON nasa_calls (ts);
"""


def stamp(dt=None):
    return (dt or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")


def hours_ago(hours):
    return stamp(datetime.now(timezone.utc) - timedelta(hours=hours))


@contextmanager
def connect(path=None):
    path = Path(path or os.environ.get("SPACEWEATHER_DB") or DEFAULT_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(path), timeout=30)
    db.row_factory = sqlite3.Row
    try:
        db.executescript(SCHEMA)
        with db:
            yield db
    finally:
        db.close()


def save(db, readings, events):
    """Insert new rows; update existing ones, since NOAA revises recent values."""
    if any(r[0] == "kp_forecast" for r in readings):
        db.execute("DELETE FROM readings WHERE metric = 'kp_forecast'")
    db.executemany(
        "INSERT INTO readings VALUES (?,?,?,?) ON CONFLICT (metric, ts) DO UPDATE "
        "SET value = excluded.value, source = excluded.source",
        readings,
    )
    db.executemany(
        "INSERT INTO events VALUES (?,?,?,?,?) ON CONFLICT (kind, id) DO UPDATE "
        "SET ts = excluded.ts, title = excluded.title, body = excluded.body",
        events,
    )


def record_status(db, feed, error=None):
    now = stamp()
    db.execute(
        "INSERT INTO feed_status VALUES (?,?,?,?) ON CONFLICT (feed) DO UPDATE SET "
        "last_success = COALESCE(excluded.last_success, last_success), "
        "last_attempt = excluded.last_attempt, error = excluded.error",
        (feed, None if error else now, now, error),
    )


def latest(db, metric):
    return db.execute(
        "SELECT * FROM readings WHERE metric = ? ORDER BY ts DESC LIMIT 1", (metric,)
    ).fetchone()


def history(db, metric, hours):
    return db.execute(
        "SELECT ts, value, source FROM readings WHERE metric = ? AND ts >= ? ORDER BY ts",
        (metric, hours_ago(hours)),
    ).fetchall()


def bucketed(db, metric, hours, bucket_seconds, how="avg"):
    """[[unix time, value], ...], one point per time bucket."""
    if how not in ("avg", "max"):
        raise ValueError(how)
    rows = db.execute(
        "SELECT MIN(CAST(strftime('%s', ts) AS INTEGER)) AS t, {}(value) AS v FROM readings "
        "WHERE metric = ? AND ts >= ? "
        "GROUP BY CAST(strftime('%s', ts) AS INTEGER) / ? ORDER BY t".format(how),
        (metric, hours_ago(hours), bucket_seconds),
    )
    return [[r["t"], r["v"]] for r in rows]


def record_call(db, status, limit, remaining):
    db.execute("INSERT INTO nasa_calls (ts, status, rate_limit, remaining) VALUES (?,?,?,?)",
               (stamp(), status, limit, remaining))


def calls_since(db, hours):
    return db.execute("SELECT COUNT(*) FROM nasa_calls WHERE ts > ?",
                      (hours_ago(hours),)).fetchone()[0]


def last_rate_limit(db):
    return db.execute("SELECT * FROM nasa_calls WHERE rate_limit IS NOT NULL "
                      "AND remaining IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()


def recent_events(db, kind, limit):
    return db.execute(
        "SELECT * FROM events WHERE kind = ? ORDER BY ts DESC LIMIT ?", (kind, limit)
    ).fetchall()


def statuses(db):
    return db.execute("SELECT * FROM feed_status ORDER BY feed").fetchall()
