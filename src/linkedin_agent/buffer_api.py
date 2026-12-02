"""Buffer GraphQL API client (https://developers.buffer.com).

Auth: each person's own API key from publish.buffer.com > Settings > API, saved (encrypted) on the
Connections page. Only LinkedIn channels are used.

Notes from Buffer's docs:
- GraphQL errors come back with HTTP 200; check the body. Rate limits are HTTP 429 with Retry-After.
- No file uploads: images are passed as a public, permanent HTTPS URL (we use Cloudinary).
- Post metrics are refreshed about once a day.
"""
import time
from datetime import datetime, timezone

import pandas as pd
import requests

from .schema import to_standard

API = "https://api.buffer.com"

# Buffer metric type -> our standard column (first match wins for each column)
METRIC_MAP = {
    "impressions": ["impressions", "views", "reach"],
    "reach": ["reach"],
    "likes": ["reactions", "likes"],
    "comments": ["comments"],
    "shares": ["shares", "reposts"],
    "clicks": ["clicks"],
    "saves": ["saves"],
}


class BufferError(Exception):
    pass


def post_metadata(platform: str | None) -> dict | None:
    """Per-network settings for createPost: a regular feed post (not a story or reel)."""
    platform = (platform or "").lower()
    if platform == "instagram":
        return {"instagram": {"type": "post", "shouldShareToFeed": True}}
    if platform == "facebook":
        return {"facebook": {"type": "post"}}
    return None


class BufferClient:
    def __init__(self, api_key: str | None = None, session: requests.Session | None = None):
        self.key = api_key
        if not self.key:
            raise BufferError("Buffer isn't connected. Add your API key on the Connections page.")
        self.http = session or requests.Session()
        self._org_id: str | None = None

    def query(self, query: str, variables: dict | None = None) -> dict:
        for attempt in range(3):
            resp = self.http.post(API, json={"query": query, "variables": variables or {}}, timeout=60,
                                  headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"})
            if resp.status_code == 429 and attempt < 2:
                time.sleep(int(resp.headers.get("Retry-After", 30)))
                continue
            break
        if resp.status_code == 429:
            raise BufferError("Buffer rate limit reached. Try again in a few minutes.")
        if resp.status_code in (401, 403):  # the live API answers a bad key with 401 UNAUTHENTICATED
            raise BufferError("Buffer rejected the API key. Create a new one at publish.buffer.com > Settings > API.")
        if resp.status_code >= 400:
            raise BufferError(f"Buffer API HTTP {resp.status_code}: {resp.text[:300]}")
        body = resp.json()
        if body.get("errors"):
            err = body["errors"][0]
            code = (err.get("extensions") or {}).get("code")
            if code in ("UNAUTHORIZED", "UNAUTHENTICATED"):
                raise BufferError("Buffer rejected the API key. Create a new one at publish.buffer.com > Settings > API.")
            raise BufferError(f"Buffer API: {err.get('message')}" + (f" ({code})" if code else ""))
        return body["data"]

    # ---------- account ----------
    def organization_id(self) -> str:
        if not self._org_id:
            orgs = self.query("query { account { organizations { id name } } }")["account"]["organizations"]
            if not orgs:
                raise BufferError("No Buffer organization found on this account.")
            self._org_id = orgs[0]["id"]
        return self._org_id

    def channels(self) -> list[dict]:
        q = """query($org: OrganizationId!) { channels(input: {organizationId: $org}) {
                 id name displayName service type descriptor avatar isQueuePaused } }"""
        return self.query(q, {"org": self.organization_id()})["channels"]

    def channel_for(self, platform: str, preferred: str | None = None) -> dict:
        """The Buffer channel to post to for a platform (linkedin/facebook/instagram)."""
        chans = [c for c in self.channels() if c["service"].lower() == platform]
        if not chans:
            raise BufferError(f"No {platform} channel in Buffer. Connect it in Buffer first.")
        if preferred:
            for c in chans:
                if c["id"] == preferred:
                    return c
        return chans[0]

    # ---------- posting ----------
    def create_post(self, channel_id: str, text: str, image_url: str | None = None,
                    due_at: datetime | None = None, platform: str | None = None,
                    image_urls: list[str] | None = None, document: dict | None = None) -> dict:
        """Schedule at due_at (timezone-aware) or add to the channel's Buffer queue when due_at is None.
        `platform` adds the per-network settings Buffer requires (Instagram and Facebook need a post type).
        `image_urls` posts several images (a carousel); `document` ({url, title, thumbnailUrl}) posts a PDF,
        which LinkedIn shows as a swipeable document."""
        if document:
            assets = [{"document": {k: v for k, v in document.items() if v}}]
        else:
            assets = [{"image": {"url": u}} for u in (image_urls or ([image_url] if image_url else []))]
        inp = {"text": text, "channelId": channel_id, "schedulingType": "automatic",
               "mode": "customScheduled" if due_at else "addToQueue", "assets": assets}
        meta = post_metadata(platform)
        if meta:
            inp["metadata"] = meta
        if due_at:
            inp["dueAt"] = due_at.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        q = """mutation($input: CreatePostInput!) { createPost(input: $input) {
                 ... on PostActionSuccess { post { id status dueAt } }
                 ... on MutationError { message } } }"""
        result = self.query(q, {"input": inp})["createPost"]
        if "post" not in result:
            raise BufferError(f"Buffer didn't create the post: {result.get('message', result)}")
        return result["post"]

    # ---------- analytics ----------
    def sent_posts(self, limit: int = 100, channel_ids: list[str] | None = None) -> list[dict]:
        q = """query($org: OrganizationId!, $first: Int, $after: String, $channels: [ChannelId!]) {
                 posts(first: $first, after: $after, input: {organizationId: $org,
                       filter: {status: [sent], channelIds: $channels},
                       sort: [{field: dueAt, direction: desc}]}) {
                   edges { node { id text status sentAt dueAt channelId channelService externalLink
                                  assets { __typename } metrics { type value unit } metricsUpdatedAt } }
                   pageInfo { hasNextPage endCursor } } }"""
        out, after = [], None
        while len(out) < limit:
            data = self.query(q, {"org": self.organization_id(), "first": min(50, limit - len(out)),
                                  "after": after, "channels": channel_ids})["posts"]
            out += [e["node"] for e in data["edges"]]
            if not data["pageInfo"]["hasNextPage"]:
                break
            after = data["pageInfo"]["endCursor"]
        return out

    def sent_posts_frame(self, limit: int = 100) -> pd.DataFrame:
        """Sent posts with metrics, in the project's standard post table."""
        rows = []
        for p in self.sent_posts(limit):
            metrics = {m["type"]: m["value"] for m in (p.get("metrics") or []) if m.get("unit") != "percentage"}
            row = {"post_id": p["id"], "platform": str(p.get("channelService", "")).lower(),
                   "posted_at": p.get("sentAt") or p.get("dueAt"), "text": p.get("text", ""),
                   "media_type": _media_type(p.get("assets") or [])}
            for col, names in METRIC_MAP.items():
                row[col] = next((metrics[n] for n in names if n in metrics), None)
            rows.append(row)
        return to_standard(pd.DataFrame(rows), source="buffer") if rows else pd.DataFrame()


def _media_type(assets: list[dict]) -> str:
    kinds = [a.get("__typename", "").lower() for a in assets]
    if any("video" in k for k in kinds):
        return "video"
    images = sum("image" in k for k in kinds)
    return "carousel" if images > 1 else ("image" if images else "none")


def linkedin_channels(client: BufferClient) -> list[dict]:
    return [c for c in client.channels() if c["service"].lower() == "linkedin"]


# ---------- per-user helpers ----------

def client_for(uid: int) -> BufferClient:
    from . import vault

    data = vault.load(uid, "buffer")
    if not data:
        raise BufferError("Buffer isn't connected. Add your Buffer API key on the Connections page.")
    return BufferClient(data["api_key"])


def configured(uid: int) -> bool:
    from . import vault

    return vault.connected(uid, "buffer")


def connect(uid: int, api_key: str) -> list[dict]:
    """Check the key works, then save it (encrypted). Returns the LinkedIn channels found."""
    from . import vault

    client = BufferClient(api_key.strip())
    chans = linkedin_channels(client)
    vault.save(uid, "buffer", {"api_key": api_key.strip()},
               account=", ".join(c.get("displayName") or c.get("name") for c in chans) or "no LinkedIn channel yet")
    return chans


def channel_id(uid: int) -> str:
    from . import db

    client = client_for(uid)
    return client.channel_for("linkedin", db.get_setting(uid, "buffer_channel"))["id"]


def sync_posts(uid: int, limit: int = 300) -> int:
    """Pull sent LinkedIn posts and their metrics from Buffer into this person's dataset."""
    from . import dataset

    df = client_for(uid).sent_posts_frame(limit=limit)
    if df.empty:
        return 0
    df = df[df["platform"] == "linkedin"]
    if df.empty:
        return 0
    dataset.add_posts(uid, df)
    return len(df)
