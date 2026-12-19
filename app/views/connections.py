"""Connections: each person connects their own Buffer, Canva and Google Drive."""
import os

import streamlit as st
import ui
from ui import base_url, flash, is_admin, show_flash, uid

from linkedin_agent import agent, buffer_api, db, drive, image_host, oauth, vault

ui.header("Connections", "Your own accounts. Each teammate connects theirs; keys and sign-ins are stored encrypted and "
          "only used for you.", eyebrow="Settings")
show_flash()


def status(ok: bool, yes="Connected", no="Not connected", warn=False) -> str:
    return ui.chip(("● " + yes) if ok else no, "scheduled" if ok else ("pending" if warn else "muted"))


def card_head(title: str, desc: str, badge: str):
    c = st.columns([3, 1.4], vertical_alignment="top")
    with c[0]:
        ui.card_title(title, desc)
    c[1].html(f'<div style="text-align:right">{badge}</div>')


redirect = base_url()
left, right = st.columns(2, gap="medium")

# ---------- Buffer ----------
with left, ui.card("buffer"):
    ok = buffer_api.configured(uid())
    card_head("Buffer", "Schedules approved posts to LinkedIn and brings back their results.", status(ok))
    if ok:
        st.caption(f"Account: **{vault.account(uid(), 'buffer')}**")
        try:
            chans = buffer_api.linkedin_channels(buffer_api.client_for(uid()))
        except buffer_api.BufferError as e:
            st.error(str(e))
            chans = None
        if chans:
            labels = {c["id"]: f"{c.get('displayName') or c.get('name')} ({c.get('type') or 'profile'})" for c in chans}
            current = db.get_setting(uid(), "buffer_channel")
            ids = list(labels)
            pick = st.selectbox("Post to", ids, format_func=labels.get,
                                index=ids.index(current) if current in ids else 0, disabled=len(ids) == 1)
            if pick != current:
                db.set_setting(uid(), "buffer_channel", pick)
        elif chans == []:
            st.warning("No LinkedIn channel in this Buffer account. Connect your LinkedIn inside Buffer first.")
        if st.button("Disconnect", key="dc_buffer", type="tertiary", icon=":material/link_off:"):
            vault.delete(uid(), "buffer")
            st.rerun()
    else:
        with st.form("buffer", border=False):
            key = st.text_input("Buffer API key", type="password", placeholder="Paste your key",
                                help="publish.buffer.com → Settings → API → create a key")
            if st.form_submit_button("Connect Buffer", type="primary", icon=":material/link:") and key.strip():
                try:
                    chans = buffer_api.connect(uid(), key)
                    flash(f"Buffer connected ({len(chans)} LinkedIn channel(s)).")
                    st.rerun()
                except buffer_api.BufferError as e:
                    st.error(str(e))
        st.caption("First connect your LinkedIn profile or page inside Buffer, then create an API key under "
                   "**publish.buffer.com → Settings → API**.")

# ---------- Canva & Google Drive ----------
for col, provider in ((right, "canva"), (left, "google_drive")):
    p = oauth.PROVIDERS[provider]
    ok = vault.connected(uid(), provider)
    missing = oauth.missing_config(provider)
    with col, ui.card(provider):
        badge = status(ok, no="Needs admin setup" if missing and not ok else "Not connected", warn=bool(missing))
        card_head(p["name"], p["what"], badge)
        if ok:
            if vault.account(uid(), provider):
                st.caption(f"Signed in as **{vault.account(uid(), provider)}**")
            b = st.columns(2)
            if provider == "google_drive" and b[0].button("Test", key="drive_test", icon=":material/check_circle:"):
                try:
                    names = [f["name"] for f in drive.search(uid(), limit=5)]
                    st.success("Recent files: " + (", ".join(names) or "(none)"))
                except drive.DriveError as e:
                    st.error(str(e))
            if b[1].button("Disconnect", key=f"dc_{provider}", type="tertiary", icon=":material/link_off:"):
                vault.delete(uid(), provider)
                st.rerun()
        elif missing:
            st.caption("Your admin needs to register the app with " + p["name"] + " first.")
            if is_admin():
                with st.expander("Admin setup"):
                    st.markdown(p["setup"])
                    st.code(redirect, language=None)
                    st.code("\n".join(f'{v} = "..."' for v in p["needs"]), language="toml")
        else:
            if st.button(f"Connect {p['name']}", key=f"cn_{provider}", type="primary", icon=":material/link:"):
                st.session_state[f"auth_{provider}"] = oauth.auth_url(uid(), provider, redirect)
            if st.session_state.get(f"auth_{provider}"):
                st.link_button("Continue to sign in ↗", st.session_state.pop(f"auth_{provider}"))
                st.caption("Opens in a new tab. Come back here when you're done.")
        if is_admin() and not missing:
            with st.expander("Admin: redirect URL"):
                st.caption(f"Add this exact address to the {p['name']} settings "
                           + ("(Your integrations → Authentication)." if provider == "canva"
                              else "(OAuth client → Authorized redirect URIs)."))
                st.code(redirect, language=None)

# ---------- App-wide ----------
st.html("<div style='height:.6rem'></div>")
ui.card_title("App-wide services", "Shared by the whole team and set by an admin in the app's settings.")
c = st.columns(2, gap="medium")
with c[0], ui.card("claude"):
    ok = agent.configured()
    card_head("Claude AI", f"Powers AI Marketing · {agent.model_name(agent.MODEL)}",
              status(ok, "Ready", "Needs setup", warn=True))
    if not ok and is_admin():
        st.code('ANTHROPIC_API_KEY = "sk-ant-..."', language="toml")
with c[1], ui.card("cloudinary"):
    ok = image_host.configured()
    card_head("Cloudinary", "Hosts post images so Buffer can attach them. Text-only posts don't need it.",
              status(ok, "Ready", "Needs setup", warn=True))
    if not ok and is_admin():
        st.code('CLOUDINARY_URL = "cloudinary://API_KEY:API_SECRET@CLOUD_NAME"', language="toml")
if is_admin() and not os.getenv("APP_SECRET_KEY"):
    st.caption(":material/key: Set APP_SECRET_KEY when deploying so saved connections stay readable after updates.")
