"""Account: your details and password."""
import html
from datetime import datetime

import streamlit as st
import ui
from ui import flash, show_flash, uid, user

from linkedin_agent import auth

ui.header("Account", "Your profile and sign-in.", eyebrow="Settings")
show_flash()
u = user()

left, right = st.columns([1, 1.3], gap="medium")
with left, ui.card("profile"):
    st.html(f'<div style="display:flex;gap:1rem;align-items:center">'
            f'<div class="li-av" style="width:64px;height:64px;font-size:1.3rem">{ui.initials(u["name"])}</div>'
            f'<div><div class="card-title" style="font-size:1.15rem">{html.escape(u["name"])}</div>'
            f'<div class="card-sub">{html.escape(u["email"])}</div>'
            f'{ui.chip("Admin" if u["role"] == "admin" else "Member", "gold" if u["role"] == "admin" else "muted")}'
            f'</div></div>')
    st.caption(f"Member since {datetime.fromisoformat(u['created_at']):%B %d, %Y}")
with right, ui.card("password"):
    ui.card_title("Change password", "At least 8 characters.")
    with st.form("pw", clear_on_submit=True, border=False):
        old = st.text_input("Current password", type="password")
        c = st.columns(2)
        new = c[0].text_input("New password", type="password")
        new2 = c[1].text_input("Repeat new password", type="password")
        if st.form_submit_button("Change password", type="primary", icon=":material/lock_reset:"):
            if new != new2:
                st.error("The new passwords don't match.")
            else:
                try:
                    auth.change_password(uid(), old, new)
                    flash("Password changed.")
                    st.rerun()
                except auth.AuthError as e:
                    st.error(str(e))
