"""Each person's LinkedIn dataset: uploaded files, Buffer results, follower history and audience.

Posts live in data/users/<id>/posts.csv in the standard table (schema.py). Until someone has MIN_REAL real
posts, the model and insights also use the bundled LinkedIn sample data, and everything says so.
"""
import io
import re
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from . import db, linkedin_export
from .schema import STANDARD_COLUMNS, combine, to_standard

SAMPLE_CSV = db.ROOT / "data" / "sample" / "linkedin_sample.csv"
MIN_REAL = 30

# Column names seen in LinkedIn, Buffer, Shield, Taplio, Sprout... exports -> our standard columns.
COLUMN_ALIASES = {
    "post_id": ["post id", "post_id", "id", "update id", "permalink", "post link", "post url", "url", "link"],
    "posted_at": ["posted_at", "created date", "publish time", "published", "published at", "date", "created time",
                  "posted", "post date", "posted date", "sent at", "timestamp", "created at"],
    "text": ["text", "post title", "update title", "message", "caption", "content", "description",
             "post text", "post commentary", "commentary", "title", "post"],
    "media_type": ["media_type", "post type", "content type", "media type", "type", "format"],
    "impressions": ["impressions", "views", "impressions (organic)", "post impressions", "total impressions"],
    "reach": ["reach", "unique impressions", "members reached", "people reached", "unique views"],
    "likes": ["likes", "reactions", "post reactions", "total reactions"],
    "comments": ["comments", "post comments", "total comments"],
    "shares": ["shares", "reposts", "post shares", "total reposts"],
    "clicks": ["clicks", "link clicks", "clicks (organic)", "post clicks"],
    "saves": ["saves", "saved"],
}
MAPPABLE = list(COLUMN_ALIASES)
REQUIRED = ["posted_at", "impressions"]


class DataError(Exception):
    pass


def _posts_path(uid: int) -> Path:
    return db.user_dir(uid) / "posts.csv"


def uploads_dir(uid: int) -> Path:
    d = db.user_dir(uid) / "uploads"
    d.mkdir(exist_ok=True)
    return d


# ---------- reading the dataset ----------

def real_posts(uid: int) -> pd.DataFrame:
    p = _posts_path(uid)
    if not p.exists():
        return pd.DataFrame(columns=STANDARD_COLUMNS)
    df = pd.read_csv(p)
    df["posted_at"] = pd.to_datetime(df["posted_at"], errors="coerce", format="mixed")
    return df


def sample_posts() -> pd.DataFrame:
    df = pd.read_csv(SAMPLE_CSV)
    df["posted_at"] = pd.to_datetime(df["posted_at"], errors="coerce", format="mixed")
    return df


def training_frame(uid: int) -> tuple[pd.DataFrame, str]:
    """Rows for the model and insights, and the mode: 'real' (enough real posts) or 'sample'."""
    real = real_posts(uid)
    if len(real) >= MIN_REAL:
        return real, "real"
    return (combine(sample_posts(), real) if not real.empty else sample_posts()), "sample"


def counts(uid: int) -> dict:
    real = real_posts(uid)
    return {"real": len(real), "sources": real["source"].value_counts().to_dict() if not real.empty else {}}


def add_posts(uid: int, new: pd.DataFrame) -> int:
    """Merge posts into the dataset (a newer copy of the same post replaces the old one). Returns the total."""
    new = new.assign(platform="linkedin")
    existing = real_posts(uid)
    merged = combine(existing, new) if not existing.empty else combine(new)
    merged.to_csv(_posts_path(uid), index=False)
    return len(merged)


def delete_source(uid: int, source: str) -> int:
    df = real_posts(uid)
    kept = df[df["source"] != source]
    kept.to_csv(_posts_path(uid), index=False)
    return len(df) - len(kept)


def clear(uid: int) -> None:
    _posts_path(uid).unlink(missing_ok=True)
    db.run("DELETE FROM followers WHERE user_id = ?", (uid,))
    db.run("DELETE FROM audience WHERE user_id = ?", (uid,))


# ---------- uploads ----------

def read_table(name: str, data: bytes) -> pd.DataFrame:
    """A CSV or Excel file as a table (first sheet for Excel)."""
    try:
        if name.lower().endswith((".xlsx", ".xls")):
            return pd.read_excel(io.BytesIO(data))
        return pd.read_csv(io.BytesIO(data), sep=None, engine="python", encoding_errors="replace")
    except Exception as e:  # noqa: BLE001 - shown to the user
        raise DataError(f"{name}: couldn't read the file ({e}).") from e


def is_linkedin_export(name: str, data: bytes) -> bool:
    if not name.lower().endswith(".xlsx"):
        return False
    try:
        names = pd.ExcelFile(io.BytesIO(data)).sheet_names
    except Exception:  # noqa: BLE001
        return False
    return bool({"POST PERFORMANCE", "MOST RECENT POSTS", "FOLLOWERS", "AUDIENCE DEMOGRAPHICS"} & set(names))


def auto_map(columns) -> dict:
    """{their column: standard column} for the columns we recognise."""
    lookup = {str(c).lower().strip(): c for c in columns}
    mapping = {}
    for std, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in lookup and lookup[alias] not in mapping:
                mapping[lookup[alias]] = std
                break
    return mapping


def _clean_number(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.astype(str).str.replace(r"[,%\s]", "", regex=True), errors="coerce")


def apply_mapping(df: pd.DataFrame, mapping: dict, name: str) -> pd.DataFrame:
    """Turn an uploaded table into standard LinkedIn post rows using {their column: standard column}."""
    mapping = {k: v for k, v in mapping.items() if v}
    missing = [c for c in REQUIRED if c not in mapping.values()]
    if missing:
        raise DataError(f"Pick which column holds: {', '.join(missing)}.")
    out = df[list(mapping)].rename(columns=mapping)
    out = out.loc[:, ~out.columns.duplicated()]
    for col in ("impressions", "reach", "likes", "comments", "shares", "clicks", "saves"):
        if col in out:
            out[col] = _clean_number(out[col])
    if "post_id" not in out:
        out["post_id"] = [f"{Path(name).stem}_{i}" for i in range(len(out))]
    out["platform"] = "linkedin"
    std = to_standard(out, source=f"upload:{name}")
    std = std[std["posted_at"].notna()]
    if std.empty:
        raise DataError(f"{name}: no rows with a readable date.")
    return std


def save_upload(uid: int, name: str, data: bytes) -> None:
    safe = re.sub(r"[^A-Za-z0-9._ -]+", "_", Path(name).name)[:120]
    (uploads_dir(uid) / safe).write_bytes(data)


def uploaded_files(uid: int) -> list[dict]:
    return [{"file": p.name, "size_kb": round(p.stat().st_size / 1024, 1),
             "uploaded": pd.Timestamp(p.stat().st_mtime, unit="s").strftime("%b %d, %Y %H:%M")}
            for p in sorted(uploads_dir(uid).iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
            if p.is_file()]


def import_linkedin_export(uid: int, name: str, data: bytes) -> dict:
    """LinkedIn Analytics > Export (.xlsx): posts, follower history and audience."""
    try:
        parsed = linkedin_export.parse(data)
    except linkedin_export.ImportError_ as e:
        raise DataError(f"{name}: {e}") from e
    out = {"posts": 0, "followers": None, "audience": 0}
    if not parsed["posts"].empty:
        posts = parsed["posts"].assign(source=f"linkedin_export")
        add_posts(uid, posts)
        out["posts"] = len(posts)
    if parsed["followers_total"] is not None:
        out["followers"] = parsed["followers_total"]
        _save_followers(uid, parsed["followers_total"], parsed["followers_date"], parsed["new_followers"])
    if parsed["audience"]:
        as_of = (parsed["followers_date"] or date.today()).isoformat()
        db.run("DELETE FROM audience WHERE user_id = ?", (uid,))
        for r in parsed["audience"]:
            db.run("INSERT INTO audience (user_id, category, value, percentage, kind, as_of) VALUES (?, ?, ?, ?, ?, ?)",
                   (uid, r["category"], r["value"], r["percentage"], r["kind"], as_of))
        out["audience"] = len(parsed["audience"])
    save_upload(uid, name, data)
    return out


# ---------- followers & audience ----------

def _save_followers(uid: int, total: int, on: date, new_per_day: list) -> None:
    """Save today's total and work back through 'new followers per day' to fill earlier days."""
    gained = dict(new_per_day)
    totals = {on: total}
    day = on
    while day in gained:
        totals[day - timedelta(days=1)] = totals[day] - gained[day]
        day -= timedelta(days=1)
    for d, value in totals.items():
        save_followers(uid, int(value), d, "LinkedIn export")


def save_followers(uid: int, total: int, on: date, source: str = "manual") -> None:
    db.run("INSERT INTO followers (user_id, day, total, source) VALUES (?, ?, ?, ?) "
           "ON CONFLICT(user_id, day) DO UPDATE SET total = excluded.total, source = excluded.source",
           (uid, on.isoformat(), int(total), source))


def followers(uid: int) -> pd.DataFrame:
    rows = db.rows("SELECT day, total, source FROM followers WHERE user_id = ? ORDER BY day", (uid,))
    df = pd.DataFrame(rows, columns=["day", "total", "source"])
    df["day"] = pd.to_datetime(df["day"])
    return df


def audience(uid: int) -> list[dict]:
    return db.rows("SELECT category, value, percentage, kind FROM audience WHERE user_id = ?", (uid,))


def audience_summary(uid: int, limit: int = 3) -> str:
    by_cat: dict[str, list[str]] = {}
    for r in audience(uid):
        if r["kind"] == "followers" and r["category"] != "Company":
            by_cat.setdefault(r["category"], []).append(f"{r['value']} ({r['percentage']})")
    return "; ".join(f"{c}: {', '.join(v[:limit])}" for c, v in by_cat.items())
