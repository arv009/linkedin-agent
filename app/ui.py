"""Shared helpers for the pages: import paths, settings, the signed-in user, and the design system
(styles, page headers, KPI cards, status chips, LinkedIn-style post previews)."""
import base64
import html
import io
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
STATIC = Path(__file__).resolve().parent / "static"
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

NAVY, BLUE, GOLD, INK, MUTED = "#050D31", "#2149C9", "#F1C21B", "#0B1533", "#6B7489"


def export_secrets() -> None:
    """Streamlit Secrets -> environment variables (top level and one [section] deep)."""
    try:
        secrets = st.secrets.to_dict()
    except Exception:  # noqa: BLE001 - no secrets file locally
        return
    for key, value in secrets.items():
        if isinstance(value, dict):
            for k2, v2 in value.items():
                if not isinstance(v2, dict):
                    os.environ[k2.upper()] = str(v2)
        else:
            os.environ[key] = str(value)


export_secrets()


# ---------- signed-in user ----------

def user() -> dict:
    return st.session_state["user"]


def uid() -> int:
    return int(user()["id"])


def is_admin() -> bool:
    return user().get("role") == "admin"


def initials(name: str) -> str:
    parts = [p for p in re.split(r"\s+", name.strip()) if p]
    return ("".join(p[0] for p in parts[:2]) or "?").upper()


def greeting() -> str:
    from linkedin_agent.timeutil import now_local

    h = now_local().hour
    return "Good morning" if h < 12 else ("Good afternoon" if h < 18 else "Good evening")


# ---------- messages ----------

def flash(msg: str, kind: str = "success"):
    st.session_state["flash"] = (kind, msg)


def show_flash():
    if "flash" in st.session_state:
        kind, msg = st.session_state.pop("flash")
        icon = {"success": ":material/check_circle:", "error": ":material/error:", "warning": ":material/warning:",
                "info": ":material/info:"}.get(kind)
        getattr(st, kind)(msg, icon=icon)


def base_url() -> str:
    """The app's own URL, used as the redirect URL for Connect buttons. APP_URL overrides auto-detection."""
    if os.getenv("APP_URL"):
        return os.environ["APP_URL"].rstrip("/") + "/"
    headers = st.context.headers
    host = headers.get("Host", "localhost:8501")
    local = host.startswith(("localhost", "127.0.0.1"))
    proto = headers.get("X-Forwarded-Proto") or ("http" if local else "https")
    return f"{proto}://{host}/"


def pct(x) -> str:
    try:
        return f"{float(x):.2%}"
    except (TypeError, ValueError):
        return "–"


def to_json(obj) -> str:
    return json.dumps(obj, indent=2, default=str)


# ---------- design system ----------

CSS = f"""
<style>
:root {{ --navy:{NAVY}; --blue:{BLUE}; --gold:{GOLD}; --ink:{INK}; --muted:{MUTED};
        --line:#E3E6EE; --soft:#F5F6FA; --card:#FFFFFF; }}
[data-testid="stMainBlockContainer"] {{ padding-top: 2.2rem; max-width: 1240px; }}
h1, h2, h3 {{ letter-spacing: -0.02em; }}

/* sidebar */
[data-testid="stSidebar"] {{ border-right: none; }}
[data-testid="stSidebarHeader"] img {{ height: 2.6rem; }}
[data-testid="stNavSectionHeader"] {{ text-transform: uppercase; letter-spacing: .08em; font-size: .7rem;
    color: #8C97BD !important; font-weight: 600; }}
[data-testid="stSidebarNavLink"] {{ border-radius: 10px; margin: 1px 0; }}
[data-testid="stSidebarNavLink"] span {{ color: #DCE2F5; font-weight: 500; }}
[data-testid="stSidebarNavLink"]:hover {{ background: #111C4A; }}
[data-testid="stSidebarNavLink"][aria-current="page"] {{ background: #16245C; box-shadow: inset 3px 0 0 var(--gold); }}
[data-testid="stSidebarNavLink"][aria-current="page"] span {{ color: #FFFFFF; font-weight: 600; }}
.side-user {{ display:flex; gap:.7rem; align-items:center; padding:.75rem; border-radius:12px; background:#111C4A;
    margin-top:.5rem; }}
.side-user .av {{ width:38px; height:38px; border-radius:50%; background:var(--gold); color:var(--navy);
    display:flex; align-items:center; justify-content:center; font-weight:700; font-size:.9rem; flex:none; }}
.side-user .nm {{ color:#fff; font-weight:600; font-size:.9rem; line-height:1.2; }}
.side-user .em {{ color:#8C97BD; font-size:.75rem; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;
    max-width:150px; }}

/* page header */
.page-head {{ margin: 0 0 1.2rem 0; }}
.page-head .eyebrow {{ color: var(--blue); font-weight: 600; font-size: .78rem; letter-spacing: .08em;
    text-transform: uppercase; margin-bottom: .2rem; }}
.page-head h1 {{ font-size: 2rem; margin: 0; padding: 0; color: var(--ink); }}
.page-head p {{ color: var(--muted); margin: .35rem 0 0 0; font-size: .97rem; max-width: 760px; }}

/* cards: st.container(border=True, key="card_...") */
div[class*="st-key-card_"] {{ background: var(--card); border-radius: 14px !important;
    box-shadow: 0 1px 2px rgba(11,21,51,.04), 0 4px 16px rgba(11,21,51,.04); }}
.card-title {{ font-weight: 600; font-size: 1rem; color: var(--ink); margin-bottom: .1rem; }}
.card-sub {{ color: var(--muted); font-size: .84rem; margin-bottom: .4rem; }}

/* KPI tiles */
.kpis {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: .9rem; margin-bottom: 1rem; }}
.kpi {{ background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 1rem 1.1rem;
    box-shadow: 0 1px 2px rgba(11,21,51,.04); }}
.kpi .lb {{ color: var(--muted); font-size: .8rem; font-weight: 500; }}
.kpi .vl {{ font-size: 1.7rem; font-weight: 700; color: var(--ink); line-height: 1.25; margin-top: .2rem; }}
.kpi .dl {{ font-size: .78rem; font-weight: 600; margin-top: .15rem; }}
.kpi .dl.up {{ color: #138A5E; }} .kpi .dl.down {{ color: #C0392B; }} .kpi .dl.flat {{ color: var(--muted); }}
.kpi.accent {{ background: var(--navy); border-color: var(--navy); }}
.kpi.accent .lb {{ color: #AEB8DA; }} .kpi.accent .vl {{ color: #fff; }} .kpi.accent .dl {{ color: var(--gold); }}

/* chips */
.chip {{ display:inline-flex; align-items:center; gap:.3rem; padding: .16rem .6rem; border-radius: 999px;
    font-size: .74rem; font-weight: 600; white-space: nowrap; }}
.chip.pending {{ background:#FFF6D6; color:#8A6A00; }} .chip.approved {{ background:#E6EEFF; color:#1A3AA3; }}
.chip.scheduled {{ background:#E3F6EE; color:#0F6E4A; }} .chip.rejected {{ background:#FDECEA; color:#A93226; }}
.chip.failed {{ background:#FDECEA; color:#A93226; }} .chip.muted {{ background:#EEF0F5; color:#4B5470; }}
.chip.gold {{ background: var(--gold); color: var(--navy); }}

/* empty state */
.empty {{ text-align:center; padding: 2.2rem 1rem; border: 1.5px dashed #CBD2E1; border-radius: 14px;
    background: #FAFBFD; }}
.empty .t {{ font-weight:600; font-size:1.05rem; color: var(--ink); }}
.empty .b {{ color: var(--muted); font-size:.9rem; margin-top:.3rem; }}

/* getting started */
.steps {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap:.8rem; }}
.step {{ border:1px solid var(--line); border-radius:12px; padding:.85rem 1rem; background:#fff; }}
.step .n {{ width:26px; height:26px; border-radius:50%; display:inline-flex; align-items:center;
    justify-content:center; font-weight:700; font-size:.8rem; background:#EEF0F5; color:#4B5470; }}
.step.done .n {{ background:#138A5E; color:#fff; }}
.step .h {{ font-weight:600; margin-top:.45rem; color:var(--ink); }}
.step .s {{ color:var(--muted); font-size:.82rem; }}
.step.done .h {{ color:#4B5470; text-decoration: line-through; text-decoration-color:#9AA3B8; }}
.progress {{ height:8px; border-radius:99px; background:#EEF0F5; overflow:hidden; margin:.4rem 0 1rem; }}
.progress > div {{ height:100%; background: linear-gradient(90deg, var(--blue), var(--gold)); border-radius:99px; }}

/* LinkedIn post preview */
.li-post {{ background:#fff; border:1px solid #E0DFDC; border-radius:10px; font-family: -apple-system,
    system-ui, "Segoe UI", Roboto, sans-serif; color:#191919; overflow:hidden; }}
.li-head {{ display:flex; gap:.6rem; padding: .8rem .9rem .3rem; align-items:center; }}
.li-av {{ width:46px; height:46px; border-radius:50%; background: var(--navy); color: var(--gold);
    display:flex; align-items:center; justify-content:center; font-weight:700; flex:none; }}
.li-name {{ font-weight:600; font-size:.9rem; line-height:1.2; }}
.li-sub {{ color:#666; font-size:.75rem; line-height:1.3; }}
.li-text {{ padding: .3rem .9rem .7rem; font-size:.88rem; line-height:1.45; white-space: normal;
    word-wrap: break-word; }}
.li-text .tag {{ color:#0A66C2; font-weight:600; }}
.li-fold {{ display:flex; align-items:center; gap:.5rem; color:#666; font-size:.72rem; margin:.45rem 0; }}
.li-fold::before, .li-fold::after {{ content:""; flex:1; border-top: 1px dashed #C9CCD3; }}
.li-rest {{ color:#555; }}
.li-img {{ width:100%; display:block; border-top:1px solid #EEE; }}
.li-imgwrap {{ position:relative; }}
.li-badge {{ position:absolute; top:10px; right:10px; background:rgba(0,0,0,.65); color:#fff; font-size:.72rem;
    padding:.15rem .5rem; border-radius:6px; font-weight:600; }}
.li-actions {{ display:flex; justify-content:space-around; border-top:1px solid #EEE; padding:.5rem;
    color:#666; font-size:.8rem; font-weight:600; }}

/* login */
div.st-key-hero {{ background: radial-gradient(1200px 500px at -10% -20%, #1C2E7A 0%, var(--navy) 55%);
    border-radius: 20px; padding: 2.4rem 2.2rem !important; min-height: 560px; }}
div.st-key-hero * {{ color: #E8ECF7; }}
.hero-title {{ font-size: 2.15rem; font-weight: 800; line-height: 1.15; color:#fff !important; margin: 1.6rem 0 .6rem; }}
.hero-title em {{ font-style: normal; color: var(--gold) !important; }}
.hero-sub {{ color:#B8C2E3 !important; font-size: 1rem; margin-bottom: 1.6rem; }}
.hero-item {{ display:flex; gap:.8rem; align-items:flex-start; margin-bottom: 1rem; }}
.hero-item .ic {{ width:34px; height:34px; border-radius:10px; background: rgba(241,194,27,.14);
    color: var(--gold) !important; display:flex; align-items:center; justify-content:center; font-weight:700; flex:none; }}
.hero-item .t {{ font-weight:600; color:#fff !important; }}
.hero-item .d {{ font-size:.86rem; color:#AEB8DA !important; }}
div.st-key-authcard {{ background:#fff; border-radius:20px; padding: 2rem 2rem !important;
    box-shadow: 0 10px 40px rgba(11,21,51,.08); border:1px solid var(--line); }}

/* widgets */
.stButton button, .stDownloadButton button, .stLinkButton a, .stFormSubmitButton button {{ font-weight: 600; }}
[data-baseweb="tab-list"] {{ gap: .3rem; }}
[data-baseweb="tab"] {{ font-weight: 600; }}
[data-testid="stChatMessage"] {{ background: #fff; border: 1px solid var(--line); border-radius: 14px; }}
[data-testid="stExpander"] details {{ border-radius: 12px; background:#fff; }}
.muted {{ color: var(--muted); font-size: .85rem; }}
</style>
"""


def setup_page() -> None:
    """Styles and the sidebar logo; call once per run before the page content."""
    st.html(CSS)


def logo() -> None:
    st.logo(str(STATIC / "logo_white.png"), icon_image=str(STATIC / "icon_white.png"), size="large")


def header(title: str, subtitle: str = "", eyebrow: str = "") -> None:
    st.html(f'<div class="page-head">{f"<div class=eyebrow>{html.escape(eyebrow)}</div>" if eyebrow else ""}'
            f'<h1>{html.escape(title)}</h1>{f"<p>{html.escape(subtitle)}</p>" if subtitle else ""}</div>')


def card(key: str):
    """A white, bordered card; use as `with ui.card("name"):`."""
    return st.container(border=True, key=f"card_{key}")


def card_title(title: str, sub: str = "") -> None:
    st.html(f'<div class="card-title">{html.escape(title)}</div>'
            + (f'<div class="card-sub">{html.escape(sub)}</div>' if sub else ""))


def kpis(items: list[dict]) -> None:
    """items: {label, value, delta?, trend? ('up'|'down'|'flat'), accent?}"""
    tiles = []
    for k in items:
        d = k.get("delta")
        arrow = {"up": "▲ ", "down": "▼ "}.get(k.get("trend", "flat"), "")
        tiles.append(f'<div class="kpi{" accent" if k.get("accent") else ""}">'
                     f'<div class="lb">{html.escape(k["label"])}</div><div class="vl">{html.escape(str(k["value"]))}</div>'
                     + (f'<div class="dl {k.get("trend", "flat")}">{arrow}{html.escape(d)}</div>' if d else
                        '<div class="dl flat">&nbsp;</div>') + "</div>")
    st.html(f'<div class="kpis">{"".join(tiles)}</div>')


def trend(cur: float, prev: float, suffix: str = "vs prior 30 days") -> dict:
    if not prev:
        return {"delta": None, "trend": "flat"}
    ch = (cur - prev) / prev
    return {"delta": f"{ch:+.0%} {suffix}", "trend": "up" if ch > 0.005 else ("down" if ch < -0.005 else "flat")}


STATUS_LABEL = {"pending": "Needs review", "approved": "Approved", "scheduled": "Scheduled", "rejected": "Rejected",
                "failed": "Failed"}


def chip(text: str, tone: str = "muted") -> str:
    return f'<span class="chip {tone}">{html.escape(text)}</span>'


def status_chip(status: str) -> str:
    return chip(STATUS_LABEL.get(status, status.title()), status)


def empty(title: str, body: str = "") -> None:
    st.html(f'<div class="empty"><div class="t">{html.escape(title)}</div>'
            + (f'<div class="b">{html.escape(body)}</div>' if body else "") + "</div>")


def steps(items: list[dict]) -> None:
    """Getting-started checklist: items {title, sub, done}."""
    done = sum(i["done"] for i in items)
    st.html(f'<div class="muted">{done} of {len(items)} done</div>'
            f'<div class="progress"><div style="width:{done / len(items) * 100:.0f}%"></div></div>'
            '<div class="steps">' + "".join(
                f'<div class="step{" done" if i["done"] else ""}"><span class="n">{"✓" if i["done"] else n}</span>'
                f'<div class="h">{html.escape(i["title"])}</div><div class="s">{html.escape(i["sub"])}</div></div>'
                for n, i in enumerate(items, start=1)) + "</div>")


@st.cache_data(show_spinner=False, max_entries=200)
def _thumb(path: str, mtime: float, width: int = 560) -> str:
    from PIL import Image

    im = Image.open(path)
    im.thumbnail((width, width * 2))
    buf = io.BytesIO()
    if im.mode in ("RGBA", "LA", "P"):  # keep transparency (logos)
        im.convert("RGBA").save(buf, "PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    im.convert("RGB").save(buf, "JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def thumb_src(path: str) -> str | None:
    p = Path(path)
    return _thumb(str(p), p.stat().st_mtime) if p.exists() else None


HOOK_CHARS = 210  # roughly what LinkedIn shows before "…see more" on desktop


def _fmt(text: str) -> str:
    """Escape for HTML, keep line breaks, and color hashtags (never the # inside an escaped entity like &#x27;)."""
    t = html.escape(text, quote=False).replace("\n", "<br>")
    return re.sub(r"(?<![&\w])(#\w+)", r'<span class="tag">\1</span>', t)


def linkedin_preview(text: str, name: str, subtitle: str = "", images: list[str] | None = None,
                     when: str = "Now") -> None:
    """How the post will look in the LinkedIn feed, with the "see more" fold marked."""
    text = text.strip()
    # LinkedIn shows about 3 lines (blank lines count) or ~210 characters, whichever comes first.
    cut = len(text)
    three_lines = len("\n".join(text.split("\n")[:3]))
    if three_lines < len(text) and three_lines <= HOOK_CHARS:
        cut = three_lines
    elif len(text) > HOOK_CHARS:
        space = text.rfind(" ", 0, HOOK_CHARS)
        cut = space if space > HOOK_CHARS * 0.6 else HOOK_CHARS
    head, rest = text[:cut].rstrip(), text[cut:].lstrip("\n")
    body = _fmt(head)
    if rest.strip():
        body += '<div class="li-fold">…see more</div>' + f'<span class="li-rest">{_fmt(rest)}</span>'
    img = ""
    imgs = [p for p in (images or []) if Path(p).exists()]
    if imgs:
        badge = f'<span class="li-badge">1 / {len(imgs)} · document</span>' if len(imgs) > 1 else ""
        img = f'<div class="li-imgwrap"><img class="li-img" src="{thumb_src(imgs[0])}">{badge}</div>'
    st.html(f'<div class="li-post"><div class="li-head"><div class="li-av">{initials(name)}</div><div>'
            f'<div class="li-name">{html.escape(name)}</div><div class="li-sub">{html.escape(subtitle)}</div>'
            f'<div class="li-sub">{html.escape(when)} · 🌐</div></div></div><div class="li-text">{body}</div>{img}'
            '<div class="li-actions"><span>👍 Like</span><span>💬 Comment</span><span>🔁 Repost</span>'
            '<span>➤ Send</span></div></div>')


def fmt_time(value) -> str:
    if not value:
        return "Not set"
    try:
        from linkedin_agent.timeutil import local_tz

        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if t.tzinfo:
            t = t.astimezone(local_tz())
        return t.strftime("%a %b %d, %I:%M %p").replace(" 0", " ")
    except ValueError:
        return str(value)[:16]
