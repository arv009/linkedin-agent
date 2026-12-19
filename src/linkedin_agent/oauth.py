"""Connect buttons for Canva and Google Drive: each person signs in to their own account.

The app needs one registered app per service (CANVA_CLIENT_ID/SECRET, GOOGLE_CLIENT_ID/SECRET) with the app's
URL as the redirect URL. Tokens are saved encrypted per user (vault.py).
"""
import base64
import hashlib
import os
import secrets
import time
import urllib.parse

import requests

from . import db, vault

CANVA_AUTH = "https://www.canva.com/api/oauth/authorize"
CANVA_TOKEN = "https://api.canva.com/rest/v1/oauth/token"
CANVA_SCOPES = ["design:content:read", "design:content:write", "design:meta:read", "asset:read", "asset:write",
                "brandtemplate:meta:read", "brandtemplate:content:read"]
GOOGLE_SCOPES = ["openid", "email", "https://www.googleapis.com/auth/drive.readonly",
                 "https://www.googleapis.com/auth/drive.file"]

PROVIDERS = {
    "canva": {"name": "Canva", "needs": ["CANVA_CLIENT_ID", "CANVA_CLIENT_SECRET"],
              "what": "Open post graphics in Canva to polish them, use brand templates, and bring the result back.",
              "setup": "canva.com/developers > Create integration. Enable the design, asset and brandtemplate scopes "
                       "and add the redirect URL below under Authentication."},
    "google_drive": {"name": "Google Drive", "needs": ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"],
                     "what": "Import data files from Drive, let the AI read your brand docs and briefs, and save graphics.",
                     "setup": "console.cloud.google.com > enable the Google Drive API > Credentials > OAuth client "
                              "(Web application). Add the redirect URL below as an Authorized redirect URI."},
}


class ConnectError(Exception):
    pass


def missing_config(provider: str) -> list[str]:
    return [v for v in PROVIDERS[provider]["needs"] if not os.getenv(v)]


def canva_basic_auth() -> dict:
    cid, secret = os.getenv("CANVA_CLIENT_ID"), os.getenv("CANVA_CLIENT_SECRET")
    if not cid or not secret:
        raise ConnectError("The app's Canva integration isn't set up (CANVA_CLIENT_ID / CANVA_CLIENT_SECRET).")
    return {"Authorization": "Basic " + base64.b64encode(f"{cid}:{secret}".encode()).decode()}


def auth_url(uid: int, provider: str, redirect_uri: str) -> str:
    missing = missing_config(provider)
    if missing:
        raise ConnectError(f"Ask your admin to add {', '.join(missing)} to the app's settings.")
    state = secrets.token_urlsafe(24)
    verifier = None
    if provider == "canva":
        verifier = secrets.token_urlsafe(64)[:96]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        url = CANVA_AUTH + "?" + urllib.parse.urlencode({
            "code_challenge": challenge, "code_challenge_method": "S256", "scope": " ".join(CANVA_SCOPES),
            "response_type": "code", "client_id": os.environ["CANVA_CLIENT_ID"], "state": state,
            "redirect_uri": redirect_uri}, quote_via=urllib.parse.quote)
    else:
        url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
            "client_id": os.environ["GOOGLE_CLIENT_ID"], "redirect_uri": redirect_uri, "response_type": "code",
            "scope": " ".join(GOOGLE_SCOPES), "access_type": "offline", "prompt": "consent", "state": state})
    db.run("DELETE FROM oauth_pending WHERE created < ?", (time.time() - 900,))
    db.run("INSERT INTO oauth_pending (state, user_id, provider, redirect_uri, verifier, created) VALUES (?, ?, ?, ?, ?, ?)",
           (state, uid, provider, redirect_uri, verifier, time.time()))
    return url


def handle_callback(params: dict) -> tuple[int, str]:
    """Finish a sign-in after the service redirects back with ?code=&state=. Returns (user_id, message).
    The one-time state ties the result to the person who clicked Connect."""
    state = params.get("state", "")
    entry = db.one("SELECT * FROM oauth_pending WHERE state = ? AND created > ?", (state, time.time() - 900))
    db.run("DELETE FROM oauth_pending WHERE state = ?", (state,))
    if not entry:
        raise ConnectError("This sign-in link expired or was already used. Click Connect again.")
    provider, uid = entry["provider"], entry["user_id"]
    name = PROVIDERS[provider]["name"]
    if params.get("error"):
        msg = f"{name}: {params.get('error_description') or params['error']}"
        if "redirect" in msg.lower():
            msg += (f" This app sent {entry['redirect_uri']} . Add exactly that address (same http/https, "
                    f"same ending /) to the {name} settings, and check the client ID belongs to that integration.")
        raise ConnectError(msg)
    if not params.get("code"):
        raise ConnectError("No authorization code came back. Click Connect again.")
    if provider == "canva":
        tok = _check(requests.post(CANVA_TOKEN, headers=canva_basic_auth(), timeout=30, data={
            "grant_type": "authorization_code", "code": params["code"], "code_verifier": entry["verifier"],
            "redirect_uri": entry["redirect_uri"]}), "Canva sign-in")
        save_canva_token(uid, tok)
    else:
        tok = _check(requests.post("https://oauth2.googleapis.com/token", timeout=30, data={
            "code": params["code"], "client_id": os.environ["GOOGLE_CLIENT_ID"],
            "client_secret": os.environ["GOOGLE_CLIENT_SECRET"], "redirect_uri": entry["redirect_uri"],
            "grant_type": "authorization_code"}), "Google sign-in")
        if not tok.get("refresh_token"):
            raise ConnectError("Google didn't return a refresh token. Remove the app at "
                               "myaccount.google.com/permissions and connect again.")
        email = None
        try:
            email = requests.get("https://openidconnect.googleapis.com/v1/userinfo", timeout=30,
                                 headers={"Authorization": f"Bearer {tok['access_token']}"}).json().get("email")
        except (requests.RequestException, ValueError):
            pass
        vault.save(uid, "google_drive", {"token": tok["access_token"], "refresh_token": tok["refresh_token"],
                                         "token_uri": "https://oauth2.googleapis.com/token",
                                         "client_id": os.environ["GOOGLE_CLIENT_ID"],
                                         "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
                                         "scopes": GOOGLE_SCOPES}, account=email)
    return uid, f"{name} connected."


def save_canva_token(uid: int, tok: dict) -> None:
    tok = dict(tok)
    tok["expires_at"] = time.time() + int(tok.get("expires_in", 14400)) - 120
    vault.save(uid, "canva", tok, account="Canva account")


def _check(resp: requests.Response, what: str) -> dict:
    try:
        data = resp.json()
    except ValueError:
        data = {"error": resp.text[:200]}
    if resp.status_code >= 400 or "error" in data:
        err = data.get("error")
        msg = err.get("message") if isinstance(err, dict) else (data.get("error_description") or err)
        raise ConnectError(f"{what} failed: {msg}")
    return data
