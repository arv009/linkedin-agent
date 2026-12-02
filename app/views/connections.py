"""Connections: each person connects their own Buffer, Canva and Google Drive."""
import os

import streamlit as st
from ui import base_url, flash, is_admin, show_flash, uid

from linkedin_agent import agent, buffer_api, db, drive, image_host, oauth, vault

st.title("Connections")
st.caption("Your own accounts. Each teammate connects theirs; keys and tokens are stored encrypted and only used "
           "for you.")
show_flash()


def badge(ok: bool, label_ok="Connected", label_no="Not connected") -> str:
    return f":green-badge[{label_ok}]" if ok else f":gray-badge[{label_no}]"


# ---------- Buffer ----------
with st.container(border=True):
    ok = buffer_api.configured(uid())
    st.markdown(f"#### Buffer {badge(ok)}")
    st.caption("Schedules approved posts to your LinkedIn and brings back post results for the dashboard and "
               "the model.")
    if ok:
        st.caption(f"Account: {vault.account(uid(), 'buffer')}")
        try:
            chans = buffer_api.linkedin_channels(buffer_api.client_for(uid()))
        except buffer_api.BufferError as e:
            st.error(str(e))
            chans = []
        if chans:
            labels = {c["id"]: f"{c.get('displayName') or c.get('name')} ({c.get('type') or 'profile'})" for c in chans}
            current = db.get_setting(uid(), "buffer_channel")
            ids = list(labels)
            pick = st.selectbox("Post to", ids, format_func=labels.get,
                                index=ids.index(current) if current in ids else 0, disabled=len(ids) == 1)
            if pick != current:
                db.set_setting(uid(), "buffer_channel", pick)
        elif not st.session_state.get("_buffer_err"):
            st.warning("No LinkedIn channel in this Buffer account. Connect your LinkedIn profile or page inside Buffer.")
        if st.button("Disconnect Buffer"):
            vault.delete(uid(), "buffer")
            st.rerun()
    else:
        st.markdown("1. In Buffer, connect your LinkedIn profile or page.\n"
                    "2. Go to **publish.buffer.com → Settings → API** and create a key.\n3. Paste it here:")
        with st.form("buffer"):
            key = st.text_input("Buffer API key", type="password")
            if st.form_submit_button("Connect Buffer", type="primary") and key.strip():
                try:
                    chans = buffer_api.connect(uid(), key)
                    flash(f"Buffer connected ({len(chans)} LinkedIn channel(s)).")
                    st.rerun()
                except buffer_api.BufferError as e:
                    st.error(str(e))

# ---------- Canva & Google Drive ----------
redirect = base_url()
for provider in ("canva", "google_drive"):
    p = oauth.PROVIDERS[provider]
    ok = vault.connected(uid(), provider)
    missing = oauth.missing_config(provider)
    with st.container(border=True):
        top, act = st.columns([4, 1.3], vertical_alignment="center")
        with top:
            st.markdown(f"#### {p['name']} {badge(ok)}" + (" :orange-badge[App setup needed]" if missing and not ok else ""))
            st.caption(p["what"])
            if ok and vault.account(uid(), provider):
                st.caption(f"Signed in as **{vault.account(uid(), provider)}**")
        with act:
            if ok:
                if st.button("Disconnect", key=f"dc_{provider}", width="stretch"):
                    vault.delete(uid(), provider)
                    st.rerun()
            elif missing:
                st.button("Connect", key=f"cn_{provider}", disabled=True, width="stretch")
            else:
                if st.button("Connect", key=f"cn_{provider}", type="primary", width="stretch"):
                    st.session_state[f"auth_{provider}"] = oauth.auth_url(uid(), provider, redirect)
                if st.session_state.get(f"auth_{provider}"):
                    st.link_button("Open sign-in ↗", st.session_state.pop(f"auth_{provider}"),
                                   width="stretch")
        if ok and provider == "google_drive" and st.button("Test Drive", key="drive_test"):
            try:
                names = [f["name"] for f in drive.search(uid(), limit=5)]
                st.success("Recent files: " + (", ".join(names) or "(none)"))
            except drive.DriveError as e:
                st.error(str(e))
        if missing and not ok:
            with st.expander("App setup (admin)"):
                st.markdown(p["setup"])
                st.code(redirect, language=None)
                st.code("\n".join(f'{v} = "..."' for v in p["needs"]), language="toml")

# ---------- App-wide services (set by the admin) ----------
st.subheader("App-wide services")
st.caption("Shared by the whole team and set in the app's settings (.env or Streamlit Secrets) by an admin.")
c = st.columns(2)
with c[0].container(border=True):
    ok = agent.configured()
    st.markdown(f"#### Claude AI {badge(ok, 'Ready', 'Needs setup')}")
    st.caption(f"Powers AI Marketing. Model: {agent.model_name(agent.MODEL)}.")
    if not ok and is_admin():
        st.code('ANTHROPIC_API_KEY = "sk-ant-..."', language="toml")
with c[1].container(border=True):
    ok = image_host.configured()
    st.markdown(f"#### Cloudinary {badge(ok, 'Ready', 'Needs setup')}")
    st.caption("Hosts approved graphics at a public link so Buffer can attach them. Text-only posts don't need it.")
    if not ok and is_admin():
        st.code('CLOUDINARY_URL = "cloudinary://API_KEY:API_SECRET@CLOUD_NAME"', language="toml")
if is_admin() and not os.getenv("APP_SECRET_KEY"):
    st.caption("Tip for deploying: set APP_SECRET_KEY so saved connections stay readable after a redeploy.")
