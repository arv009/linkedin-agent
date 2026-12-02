"""Account: your details and password."""
import streamlit as st
from ui import flash, show_flash, uid, user

from linkedin_agent import auth

st.title("Account")
show_flash()
u = user()
st.markdown(f"**{u['name']}** · {u['email']} · {u['role']}")
st.caption(f"Member since {u['created_at'][:10]}")

with st.form("pw", clear_on_submit=True):
    st.markdown("##### Change password")
    old = st.text_input("Current password", type="password")
    new = st.text_input("New password (8+ characters)", type="password")
    new2 = st.text_input("Repeat new password", type="password")
    if st.form_submit_button("Change password", type="primary"):
        if new != new2:
            st.error("The new passwords don't match.")
        else:
            try:
                auth.change_password(uid(), old, new)
                flash("Password changed.")
                st.rerun()
            except auth.AuthError as e:
                st.error(str(e))
