"""Shared helpers for the pages: import paths, settings, the signed-in user, messages."""
import json
import os
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")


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


def user() -> dict:
    """The signed-in person (pages only run after sign-in)."""
    return st.session_state["user"]


def uid() -> int:
    return int(user()["id"])


def is_admin() -> bool:
    return user().get("role") == "admin"


def flash(msg: str, kind: str = "success"):
    st.session_state["flash"] = (kind, msg)


def show_flash():
    if "flash" in st.session_state:
        kind, msg = st.session_state.pop("flash")
        getattr(st, kind)(msg)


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
