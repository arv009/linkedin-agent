"""Canva Connect API for one person (their own Canva sign-in).

Uploading images, creating designs and exporting work on any Canva plan. Brand templates and autofill need
Canva Pro, Teams or Enterprise. Canva refresh tokens are single-use, so every refresh saves the new one.
"""
import base64
import json
import time
from pathlib import Path

import requests

from . import oauth, vault

API = "https://api.canva.com/rest/v1"


class CanvaError(Exception):
    pass


class CanvaClient:
    def __init__(self, uid: int):
        self.uid = uid
        self.token = vault.load(uid, "canva")
        if not self.token:
            raise CanvaError("Canva isn't connected. Use Connect on the Connections page.")
        self.http = requests.Session()

    def _access_token(self) -> str:
        if time.time() >= self.token.get("expires_at", 0):
            resp = self.http.post(oauth.CANVA_TOKEN, headers=oauth.canva_basic_auth(), timeout=30,
                                  data={"grant_type": "refresh_token", "refresh_token": self.token["refresh_token"]})
            if resp.status_code != 200:
                raise CanvaError("Canva sign-in expired. Connect Canva again on the Connections page.")
            oauth.save_canva_token(self.uid, resp.json())
            self.token = vault.load(self.uid, "canva")
        return self.token["access_token"]

    def _request(self, method: str, path: str, **kw) -> dict:
        headers = {"Authorization": f"Bearer {self._access_token()}", **kw.pop("headers", {})}
        for attempt in range(4):
            resp = self.http.request(method, f"{API}{path}", headers=headers, timeout=60, **kw)
            if resp.status_code == 429 and attempt < 3:
                time.sleep(int(resp.headers.get("Retry-After", 2 ** attempt * 5)))
                continue
            break
        if resp.status_code >= 400:
            try:
                err = resp.json()
                msg = f"{err.get('code')}: {err.get('message')}"
            except ValueError:
                msg = resp.text[:300]
            raise CanvaError(f"Canva API {resp.status_code}: {msg}")
        return resp.json()

    def _wait(self, path: str, timeout: float = 120) -> dict:
        delay, waited = 1.0, 0.0
        while waited < timeout:
            job = self._request("GET", path)["job"]
            if job["status"] == "success":
                return job
            if job["status"] == "failed":
                raise CanvaError(f"Canva job failed: {job.get('error', {}).get('code', 'unknown error')}")
            time.sleep(delay)
            waited += delay
            delay = min(delay * 2, 8)
        raise CanvaError("Canva took too long. Try again.")

    def upload_asset(self, path: Path, name: str | None = None) -> str:
        name = (name or Path(path).stem)[:50]
        meta = json.dumps({"name_base64": base64.b64encode(name.encode()).decode()})
        job = self._request("POST", "/asset-uploads", data=Path(path).read_bytes(),
                            headers={"Content-Type": "application/octet-stream", "Asset-Upload-Metadata": meta})
        return self._wait(f"/asset-uploads/{job['job']['id']}")["asset"]["id"]

    def create_design(self, title: str, width: int = 1080, height: int = 1080, asset_id: str | None = None) -> dict:
        body = {"type": "type_and_asset", "title": title[:255],
                "design_type": {"type": "custom", "width": width, "height": height}}
        if asset_id:
            body["asset_id"] = asset_id
        return self._request("POST", "/designs", json=body)["design"]

    def export_png(self, design_id: str) -> list[str]:
        job = self._request("POST", "/exports", json={"design_id": design_id, "format": {"type": "png"}})
        return self._wait(f"/exports/{job['job']['id']}")["urls"]

    def list_brand_templates(self, query: str | None = None, limit: int = 25) -> list[dict]:
        params = {"limit": limit, **({"query": query} if query else {})}
        return self._request("GET", "/brand-templates", params=params).get("items", [])

    def designs(self, limit: int = 10) -> list[dict]:
        return self._request("GET", "/designs", params={"limit": limit}).get("items", [])


def send_image(uid: int, image: Path, title: str) -> dict:
    """Put a graphic into Canva as a new editable design. Returns {id, edit_url}."""
    c = CanvaClient(uid)
    asset = c.upload_asset(image, title)
    design = c.create_design(title, asset_id=asset)
    return {"id": design["id"], "edit_url": design.get("urls", {}).get("edit_url")}


def bring_back(uid: int, design_id: str, dest: Path) -> Path:
    """Export the (edited) Canva design as PNG and save it locally."""
    url = CanvaClient(uid).export_png(design_id)[0]
    resp = requests.get(url, timeout=60)
    resp.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(resp.content)
    return dest
