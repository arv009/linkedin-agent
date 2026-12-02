"""LinkedIn Agent · multi-user

    streamlit run app/streamlit_app.py

Everyone signs in with their own account and sees only their own data, drafts and connections.
Tabs: Dashboard, Review Queue, AI Marketing, Data & ML. Settings: Connections, Account, Team (admins).
"""
import streamlit as st
import ui

from linkedin_agent import auth, oauth

st.set_page_config(page_title="LinkedIn Agent", page_icon=":material/work:", layout="wide")
ui.export_secrets()

# 1) Coming back from a Connect button (Canva / Google): ?code=...&state=...
#    The one-time state says which person started it, so this works even before signing in again.
params = st.query_params.to_dict()
if "state" in params and ("code" in params or "error" in params):
    try:
        cb_uid, message = oauth.handle_callback(params)
        signed_in = st.session_state.get("user", {}).get("id")
        if signed_in and signed_in != cb_uid:
            ui.flash("That connection belongs to a different account than the one signed in here.", "warning")
        else:
            ui.flash(message + " You can close this tab and refresh the original one.")
    except oauth.ConnectError as e:
        ui.flash(str(e), "error")
    st.query_params.clear()


# 2) Sign in / sign up.
def login_screen():
    _, mid, _ = st.columns([1, 1.3, 1])
    with mid:
        st.markdown("## :material/work: LinkedIn Agent")
        st.caption("AI-assisted LinkedIn content: write, review, schedule and learn from your results.")
        ui.show_flash()
        first = auth.user_count() == 0
        tabs = st.tabs(["Create the admin account"] if first else ["Sign in", "Create account"])
        if not first:
            with tabs[0], st.form("signin"):
                email = st.text_input("Email")
                pw = st.text_input("Password", type="password")
                if st.form_submit_button("Sign in", type="primary", width="stretch"):
                    try:
                        st.session_state.user = auth.sign_in(email, pw)
                        st.rerun()
                    except auth.AuthError as e:
                        st.error(str(e))
        with tabs[-1], st.form("signup"):
            if first:
                st.info("No accounts yet. The first account is the admin, who can add teammates.")
            name = st.text_input("Your name")
            email = st.text_input("Email", key="signup_email")
            pw = st.text_input("Password (8+ characters)", type="password")
            pw2 = st.text_input("Repeat password", type="password")
            code = st.text_input("Team sign-up code", type="password",
                                 help="Ask your admin.") if auth.signup_code_required() else ""
            if st.form_submit_button("Create account", type="primary", width="stretch"):
                if pw != pw2:
                    st.error("The passwords don't match.")
                else:
                    try:
                        st.session_state.user = auth.sign_up(email, name, pw, code)
                        st.rerun()
                    except auth.AuthError as e:
                        st.error(str(e))


if "user" not in st.session_state:
    login_screen()
    st.stop()

# Refresh the user's details each run (an admin may have changed their role or turned the account off).
fresh = auth.get_user(st.session_state.user["id"])
if not fresh or not fresh["active"]:
    st.session_state.clear()
    st.rerun()
st.session_state.user = fresh

# 3) Pages.
pages = {
    "Workspace": [
        st.Page("views/dashboard.py", title="Dashboard", icon=":material/dashboard:", default=True),
        st.Page("views/review.py", title="Review Queue", icon=":material/rate_review:"),
        st.Page("views/ai_marketing.py", title="AI Marketing", icon=":material/auto_awesome:"),
        st.Page("views/data.py", title="Data & ML", icon=":material/database:"),
    ],
    "Settings": [st.Page("views/connections.py", title="Connections", icon=":material/hub:"),
                 st.Page("views/account.py", title="Account", icon=":material/person:")]
    + ([st.Page("views/team.py", title="Team", icon=":material/group:")] if fresh["role"] == "admin" else []),
}
nav = st.navigation(pages)
with st.sidebar:
    st.markdown(f"**{fresh['name']}**  \n{fresh['email']}")
    st.caption("Admin" if fresh["role"] == "admin" else "Member")
    if st.button("Sign out", icon=":material/logout:", width="stretch"):
        st.session_state.clear()
        st.rerun()
nav.run()
