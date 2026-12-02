"""Accounts and sign-in.

Passwords are stored as salted scrypt hashes (never in plain text). The first account created becomes the
admin. After that, people can sign up only with the team's SIGNUP_CODE (if one is set), or an admin adds them
on the Team page.
"""
import base64
import hashlib
import hmac
import os
import re
import secrets

from . import db

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 8
_N, _R, _P = 2 ** 14, 8, 1


class AuthError(Exception):
    pass


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_b64, digest_b64 = stored.split("$")
        salt, digest = base64.b64decode(salt_b64), base64.b64decode(digest_b64)
    except ValueError:
        return False
    test = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=len(digest))
    return hmac.compare_digest(test, digest)


def user_count() -> int:
    return db.one("SELECT COUNT(*) AS n FROM users")["n"]


def signup_code_required() -> bool:
    return bool(os.getenv("SIGNUP_CODE")) and user_count() > 0


def _check_new(email: str, name: str, password: str) -> str:
    email = email.strip().lower()
    if not EMAIL_RE.match(email):
        raise AuthError("Enter a valid email address.")
    if not name.strip():
        raise AuthError("Enter your name.")
    if len(password) < MIN_PASSWORD:
        raise AuthError(f"Use a password with at least {MIN_PASSWORD} characters.")
    if db.one("SELECT id FROM users WHERE email = ?", (email,)):
        raise AuthError("There's already an account with that email. Sign in instead.")
    return email


def create_user(email: str, name: str, password: str, role: str | None = None) -> dict:
    email = _check_new(email, name, password)
    role = role or ("admin" if user_count() == 0 else "member")
    uid = db.run("INSERT INTO users (email, name, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
                 (email, name.strip(), hash_password(password), role, db.now()))
    return get_user(uid)


def sign_up(email: str, name: str, password: str, code: str = "") -> dict:
    if signup_code_required() and not hmac.compare_digest(code.strip(), os.environ["SIGNUP_CODE"]):
        raise AuthError("That sign-up code isn't right. Ask your admin for the team's code.")
    return create_user(email, name, password)


def sign_in(email: str, password: str) -> dict:
    u = db.one("SELECT * FROM users WHERE email = ?", (email.strip().lower(),))
    # Always run a hash so a wrong email takes as long as a wrong password.
    ok = verify_password(password, u["password_hash"] if u else hash_password("x"))
    if not u or not ok:
        raise AuthError("Wrong email or password.")
    if not u["active"]:
        raise AuthError("This account is turned off. Ask your admin.")
    db.run("UPDATE users SET last_login = ? WHERE id = ?", (db.now(), u["id"]))
    return get_user(u["id"])


def get_user(user_id: int) -> dict | None:
    return db.one("SELECT id, email, name, role, active, created_at, last_login FROM users WHERE id = ?",
                  (user_id,))


def list_users() -> list[dict]:
    return db.rows("SELECT id, email, name, role, active, created_at, last_login FROM users ORDER BY id")


def change_password(user_id: int, old: str, new: str) -> None:
    u = db.one("SELECT password_hash FROM users WHERE id = ?", (user_id,))
    if not u or not verify_password(old, u["password_hash"]):
        raise AuthError("Your current password isn't right.")
    if len(new) < MIN_PASSWORD:
        raise AuthError(f"Use a password with at least {MIN_PASSWORD} characters.")
    db.run("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(new), user_id))


def admin_reset_password(user_id: int) -> str:
    """Give someone a new temporary password (shown once to the admin)."""
    temp = secrets.token_urlsafe(9)
    db.run("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(temp), user_id))
    return temp


def set_role(user_id: int, role: str) -> None:
    if role not in ("admin", "member"):
        raise AuthError("Unknown role.")
    if role == "member" and _admins() == [user_id]:
        raise AuthError("There must be at least one admin.")
    db.run("UPDATE users SET role = ? WHERE id = ?", (role, user_id))


def set_active(user_id: int, active: bool) -> None:
    if not active and _admins() == [user_id]:
        raise AuthError("You can't turn off the only admin.")
    db.run("UPDATE users SET active = ? WHERE id = ?", (int(active), user_id))


def _admins() -> list[int]:
    return [r["id"] for r in db.rows("SELECT id FROM users WHERE role = 'admin' AND active = 1")]
