"""Team (admins only): add people, change roles, reset passwords, turn accounts off."""
import os

import pandas as pd
import streamlit as st
import ui
from ui import flash, is_admin, show_flash, uid

from linkedin_agent import auth

if not is_admin():
    st.error("Only admins can manage the team.")
    st.stop()

ui.header("Team", "Everyone has their own workspace: their own data, drafts, model and connections.",
          eyebrow="Settings")
show_flash()

code = os.getenv("SIGNUP_CODE")
st.info(f"People can create their own account with the team sign-up code (set as SIGNUP_CODE)."
        if code else "Anyone who can open the app can create an account. Set **SIGNUP_CODE** in the app's settings "
        "to require a code, or add people below.")

with st.expander("Add a person", icon=":material/person_add:"):
    with st.form("add_user", clear_on_submit=True):
        c = st.columns(3)
        name = c[0].text_input("Name")
        email = c[1].text_input("Email")
        role = c[2].selectbox("Role", ["member", "admin"])
        pw = st.text_input("Temporary password (8+ characters; they can change it under Account)", type="password")
        if st.form_submit_button("Add", type="primary"):
            try:
                auth.create_user(email, name, pw, role)
                flash(f"Added {name}. Share the temporary password with them privately.")
                st.rerun()
            except auth.AuthError as e:
                st.error(str(e))

users = auth.list_users()
st.dataframe(pd.DataFrame(users).assign(active=lambda d: d["active"].astype(bool)), hide_index=True,
             width="stretch")

labels = {u["id"]: f"{u['name']} ({u['email']})" for u in users}
pick = st.selectbox("Manage", list(labels), format_func=labels.get)
target = next(u for u in users if u["id"] == pick)
c = st.columns(3)
try:
    new_role = "member" if target["role"] == "admin" else "admin"
    if c[0].button(f"Make {new_role}", width="stretch"):
        auth.set_role(pick, new_role)
        flash(f"{target['name']} is now {new_role}.")
        st.rerun()
    if c[1].button("Turn off" if target["active"] else "Turn on", width="stretch",
                   disabled=pick == uid()):
        auth.set_active(pick, not target["active"])
        st.rerun()
    if c[2].button("Reset password", width="stretch", disabled=pick == uid()):
        st.success(f"Temporary password for {target['name']}: `{auth.admin_reset_password(pick)}` "
                   "(shown once; share it privately)")
except auth.AuthError as e:
    st.error(str(e))
