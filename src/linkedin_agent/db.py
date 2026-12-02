"""The app database (SQLite): users, each user's connected accounts, review-queue drafts, follower history.

Every row that belongs to a person has a user_id, and every query filters on it, so people only ever see
their own drafts, data and connections.
"""
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
DATA_DIR = Path(os.getenv("APP_DATA_DIR") or ROOT / "data")
DB_PATH = DATA_DIR / "app.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'member',        -- admin | member
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    last_login TEXT
);
CREATE TABLE IF NOT EXISTS connections (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,                      -- buffer | canva | google_drive
    secret TEXT NOT NULL,                        -- encrypted JSON (tokens / API key)
    account TEXT,                                -- shown to the user, e.g. an email
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, provider)
);
CREATE TABLE IF NOT EXISTS settings (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    value TEXT,
    PRIMARY KEY (user_id, key)
);
CREATE TABLE IF NOT EXISTS oauth_pending (
    state TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    provider TEXT NOT NULL,
    redirect_uri TEXT NOT NULL,
    verifier TEXT,
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    media_type TEXT DEFAULT 'none',              -- none | image | carousel
    graphic_spec TEXT,                           -- JSON plan for the image (layout, headline, ...)
    image_path TEXT,                             -- local graphic (cover for carousels)
    slide_paths TEXT,                            -- JSON list of carousel slide images
    image_url TEXT,                              -- public link sent to Buffer
    canva_design_id TEXT,
    canva_edit_url TEXT,
    suggested_time TEXT,                         -- ISO local time
    predicted_engagement REAL,
    agent_notes TEXT,
    status TEXT NOT NULL DEFAULT 'pending',      -- pending | approved | scheduled | rejected | failed
    reviewer_note TEXT,
    buffer_post_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS drafts_user ON drafts(user_id, status);
CREATE TABLE IF NOT EXISTS followers (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    total INTEGER NOT NULL,
    source TEXT,
    PRIMARY KEY (user_id, day)
);
CREATE TABLE IF NOT EXISTS audience (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category TEXT, value TEXT, percentage TEXT, kind TEXT, as_of TEXT
);
"""

_ready = False


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def conn():
    global _ready
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    if not _ready:
        con.executescript(SCHEMA)
        _ready = True
    try:
        yield con
        con.commit()
    finally:
        con.close()


def rows(sql: str, params=()) -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute(sql, params).fetchall()]


def one(sql: str, params=()) -> dict | None:
    r = rows(sql, params)
    return r[0] if r else None


def run(sql: str, params=()) -> int:
    """Execute a write; returns the new row id (for inserts)."""
    with conn() as c:
        return c.execute(sql, params).lastrowid


# ---------- per-user settings ----------

def get_setting(user_id: int, key: str, default=None):
    r = one("SELECT value FROM settings WHERE user_id = ? AND key = ?", (user_id, key))
    return r["value"] if r else default


def set_setting(user_id: int, key: str, value) -> None:
    run("INSERT INTO settings (user_id, key, value) VALUES (?, ?, ?) "
        "ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value", (user_id, key, value))


def user_dir(user_id: int) -> Path:
    """Each person's own folder for uploaded files, the trained model and generated graphics."""
    d = DATA_DIR / "users" / str(int(user_id))
    d.mkdir(parents=True, exist_ok=True)
    return d
