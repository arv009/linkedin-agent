"""Import LinkedIn analytics exports (.xlsx) into the training data and the follower/audience history.

Two export types from LinkedIn (Analytics > Download):
- Post performance (sheet "POST PERFORMANCE"): one row per post with impressions, reach, reactions,
  comments, reposts, saves, sends.
- Aggregate analytics (sheets "MOST RECENT POSTS", "FOLLOWERS", "AUDIENCE DEMOGRAPHICS", ...): recent posts,
  total followers and new followers per day, and who your audience is.

The exports have no captions or posting times: the post text is the words from the post's link and the time
is unknown (only the date), so those rows teach the model about media type, day and results, not wording or
hour. Parsing only; dataset.py stores the results per user.
"""
import io
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from .schema import STANDARD_COLUMNS, combine, to_standard

SOURCE = "linkedin_export"
AUDIENCE_COLUMNS = ["category", "value", "percentage", "kind", "as_of"]
MEDIA = {"text": "none", "image": "image", "video": "video", "document": "carousel", "carousel": "carousel",
         "poll": "poll", "article": "article", "repost": "repost", "event": "event"}


class ImportError_(Exception):
    pass


def _num(v) -> float | None:
    s = str(v).replace(",", "").strip()
    if s in ("", "nan", "None", "-"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _date(v) -> date | None:
    if isinstance(v, (datetime, pd.Timestamp)):
        return v.date()
    try:
        return datetime.strptime(str(v).strip(), "%m/%d/%Y").date()
    except ValueError:
        return None


def _slug_text(url: str) -> str:
    """Words from the post link, e.g. .../posts/name_marketing-smallbusiness-share-753...-R6mh -> 'marketing smallbusiness'."""
    m = re.search(r"/posts/[^_/]+_([^/?]+)", url)
    if not m:
        return ""
    words = m.group(1).split("-")
    cut = next((i for i, w in enumerate(words) if w.isdigit() and len(w) > 10), len(words))
    words = [w for w in words[:cut] if w not in ("share", "activity", "ugcPost")]
    return " ".join(words)


def _header_table(raw: pd.DataFrame, first_col: str) -> pd.DataFrame | None:
    """The table that starts at the row whose first cell is `first_col`."""
    col0 = raw[0].astype(str).str.strip()
    hits = col0[col0 == first_col].index
    if not len(hits):
        return None
    start = hits[0]
    table = raw.iloc[start + 1:].copy()
    table.columns = [str(c).strip() for c in raw.iloc[start]]
    return table[table[first_col].notna() & (table[first_col].astype(str).str.strip() != "")]


def _posts(table: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for _, r in table.iterrows():
        url = str(r.get("Post URL", "")).strip()
        day = _date(r.get("Post Publish Date"))
        if not url.startswith("http") or not day:
            continue
        sends = _num(r.get("Sends")) or 0
        rows.append({
            "post_id": url.split("?")[0], "platform": "linkedin", "posted_at": pd.Timestamp(day),
            "text": _slug_text(url),
            "media_type": MEDIA.get(str(r.get("Post type", "")).strip().lower(), "none"),
            "impressions": _num(r.get("Impressions")), "reach": _num(r.get("Members reached")),
            "likes": _num(r.get("Reactions")), "comments": _num(r.get("Comments")),
            "shares": (_num(r.get("Reposts")) or 0) + sends, "clicks": None, "saves": _num(r.get("Saves")),
            "source": SOURCE})
    return to_standard(pd.DataFrame(rows, columns=STANDARD_COLUMNS), SOURCE) if rows else pd.DataFrame()


def parse(data: bytes | str | Path) -> dict:
    """Read one export file. Returns posts (standard table), followers_total, followers_date,
    new_followers [(date, n)], audience rows."""
    try:
        sheets = pd.read_excel(io.BytesIO(data) if isinstance(data, bytes) else data, sheet_name=None,
                               header=None, dtype=str)
    except Exception as e:  # noqa: BLE001  (bad or non-Excel file)
        raise ImportError_(f"Couldn't read that file as an Excel export ({e}).") from e
    out = {"posts": pd.DataFrame(), "followers_total": None, "followers_date": None, "new_followers": [],
           "audience": []}
    for name in ("POST PERFORMANCE", "MOST RECENT POSTS"):
        if name in sheets:
            table = _header_table(sheets[name], "Post URL")
            if table is not None:
                out["posts"] = combine(out["posts"], _posts(table)) if not out["posts"].empty else _posts(table)
    if "FOLLOWERS" in sheets:
        raw = sheets["FOLLOWERS"]
        first = str(raw.iloc[0, 0])
        m = re.search(r"(\d{1,2}/\d{1,2}/\d{4})", first)
        if m and _num(raw.iloc[0, 1]) is not None:
            out["followers_total"], out["followers_date"] = int(_num(raw.iloc[0, 1])), _date(m.group(1))
        table = _header_table(raw, "Date")
        if table is not None:
            out["new_followers"] = [(_date(r["Date"]), int(_num(r["New followers"]) or 0))
                                    for _, r in table.iterrows() if _date(r["Date"])]
    for name, kind in (("AUDIENCE DEMOGRAPHICS", "followers"), ("CONTENT DEMOGRAPHICS", "post viewers")):
        if name in sheets:
            table = _header_table(sheets[name], "Top Demographics")
            if table is not None:
                out["audience"] += [{"category": str(r["Top Demographics"]), "value": str(r["Value"]),
                                     "percentage": str(r["Percentage"]), "kind": kind}
                                    for _, r in table.iterrows()]
    if out["posts"].empty and out["followers_total"] is None and not out["audience"]:
        raise ImportError_("This doesn't look like a LinkedIn analytics export (no posts, followers or audience).")
    return out
