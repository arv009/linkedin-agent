"""LinkedIn Agent · multi-user

    streamlit run app/streamlit_app.py

Everyone signs in with their own account and sees only their own data, drafts and connections.
Tabs: Dashboard, Review Queue, AI Marketing, Data & ML. Settings: Connections, Account, Team (admins).
"""
import base64
import html

import streamlit as st
import ui

from linkedin_agent import auth, oauth

st.set_page_config(page_title="LinkedIn Agent · Arvin Marketing Pro", page_icon=str(ui.STATIC / "icon_navy.png"),
                   layout="wide")
ui.export_secrets()
ui.setup_page()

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
HERO_POINTS = [
    ("✦", "Posts written from your own results", "The AI learns what works for your audience before it writes."),
    ("✓", "Nothing goes out without you", "Every post waits in your Review Queue for your approval."),
    ("◷", "Scheduled at your best times", "Approved posts go to LinkedIn through Buffer, on time."),
]


def hero():
    logo = base64.b64encode((ui.STATIC / "logo_white.png").read_bytes()).decode()
    points = "".join(f'<div class="hero-item"><div class="ic">{ic}</div><div><div class="t">{html.escape(t)}</div>'
                     f'<div class="d">{html.escape(d)}</div></div></div>' for ic, t, d in HERO_POINTS)
    st.html(f'<img src="data:image/png;base64,{logo}" style="height:58px">'
            '<div class="hero-title">Grow on LinkedIn<br>with an AI teammate <em>you</em> control.</div>'
            '<div class="hero-sub">Write, review, schedule and learn from every post, all in one place.</div>'
            + points)


def signup_form(first: bool):
    with st.form("signup", border=False):
        name = st.text_input("Full name", placeholder="Ana Santos")
        email = st.text_input("Email", key="signup_email", placeholder="you@company.com")
        c = st.columns(2)
        pw = c[0].text_input("Password", type="password", help="At least 8 characters")
        pw2 = c[1].text_input("Repeat password", type="password")
        code = st.text_input("Team sign-up code", type="password",
                             help="Ask your admin for it.") if auth.signup_code_required() else ""
        if st.form_submit_button("Create admin account" if first else "Create account", type="primary",
                                 width="stretch"):
            if pw != pw2:
                st.error("The passwords don't match.", icon=":material/error:")
                return
            try:
                st.session_state.user = auth.sign_up(email, name, pw, code)
                st.rerun()
            except auth.AuthError as e:
                st.error(str(e), icon=":material/error:")


def login_screen():
    st.html("<div style='height:1.5vh'></div>")
    left, right = st.columns([1.15, 1], gap="large")
    with left, st.container(key="hero"):
        hero()
    with right, st.container(key="authcard"):
        first = auth.user_count() == 0
        st.markdown("### Create the admin account" if first else "### Welcome back")
        st.caption("You're the first one here, so this account manages the team." if first
                   else "Sign in to your LinkedIn workspace.")
        ui.show_flash()
        if first:
            signup_form(first=True)
            return
        signin, signup = st.tabs(["Sign in", "Create account"])
        with signin, st.form("signin", border=False):
            email = st.text_input("Email", placeholder="you@company.com")
            pw = st.text_input("Password", type="password")
            if st.form_submit_button("Sign in", type="primary", width="stretch"):
                try:
                    st.session_state.user = auth.sign_in(email, pw)
                    st.rerun()
                except auth.AuthError as e:
                    st.error(str(e), icon=":material/error:")
            st.caption("Forgot your password? Ask your admin to reset it.")
        with signup:
            signup_form(first=False)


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
        st.Page("views/dashboard.py", title="Dashboard", icon=":material/space_dashboard:", default=True),
        st.Page("views/review.py", title="Review Queue", icon=":material/fact_check:"),
        st.Page("views/ai_marketing.py", title="AI Marketing", icon=":material/auto_awesome:"),
        st.Page("views/data.py", title="Data & ML", icon=":material/query_stats:"),
    ],
    "Settings": [st.Page("views/brand_kit.py", title="Brand Kit", icon=":material/palette:"),
                 st.Page("views/connections.py", title="Connections", icon=":material/hub:"),
                 st.Page("views/account.py", title="Account", icon=":material/person:")]
    + ([st.Page("views/team.py", title="Team", icon=":material/group:")] if fresh["role"] == "admin" else []),
}
ui.logo()
nav = st.navigation(pages)
with st.sidebar:
    st.html(f'<div class="side-user"><div class="av">{ui.initials(fresh["name"])}</div><div>'
            f'<div class="nm">{html.escape(fresh["name"])}</div>'
            f'<div class="em">{html.escape(fresh["email"])}</div></div></div>')
    if st.button("Sign out", icon=":material/logout:", width="stretch", type="tertiary"):
        st.session_state.clear()
        st.rerun()
nav.run()
