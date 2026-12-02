"""Each person's connected accounts (Buffer key, Canva and Google tokens), encrypted in the database.

The encryption key comes from APP_SECRET_KEY. Without it (local use), a random key is created once in
data/.secret_key. Changing or losing the key means everyone has to connect their accounts again.
"""
import base64
import hashlib
import json
import os

from cryptography.fernet import Fernet, InvalidToken

from . import db


def _fernet() -> Fernet:
    secret = os.getenv("APP_SECRET_KEY")
    if not secret:
        path = db.DATA_DIR / ".secret_key"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(Fernet.generate_key().decode())
            os.chmod(path, 0o600)
        secret = path.read_text().strip()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def save(user_id: int, provider: str, data: dict, account: str | None = None) -> None:
    token = _fernet().encrypt(json.dumps(data).encode()).decode()
    db.run("INSERT INTO connections (user_id, provider, secret, account, updated_at) VALUES (?, ?, ?, ?, ?) "
           "ON CONFLICT(user_id, provider) DO UPDATE SET secret = excluded.secret, account = excluded.account, "
           "updated_at = excluded.updated_at", (user_id, provider, token, account, db.now()))


def load(user_id: int, provider: str) -> dict | None:
    r = db.one("SELECT secret FROM connections WHERE user_id = ? AND provider = ?", (user_id, provider))
    if not r:
        return None
    try:
        return json.loads(_fernet().decrypt(r["secret"].encode()))
    except InvalidToken:
        return None  # the app's secret key changed: treat as not connected


def account(user_id: int, provider: str) -> str | None:
    r = db.one("SELECT account FROM connections WHERE user_id = ? AND provider = ?", (user_id, provider))
    return r["account"] if r else None


def delete(user_id: int, provider: str) -> None:
    db.run("DELETE FROM connections WHERE user_id = ? AND provider = ?", (user_id, provider))


def connected(user_id: int, provider: str) -> bool:
    return load(user_id, provider) is not None
