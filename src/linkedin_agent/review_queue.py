"""The review queue: drafts wait here until a person approves them. Nothing is posted without approval.

    pending -> (edit caption, make/adjust graphic) -> approved -> scheduled (sent to Buffer)
                                                  \\-> rejected (with a note the AI can read and revise)

The AI can add drafts and revise rejected ones; only the app's buttons approve, schedule or reject.
"""
import json
from pathlib import Path

from . import brand, buffer_api, db, graphics, image_host
from .timeutil import parse_local

STATUSES = ["pending", "approved", "scheduled", "rejected", "failed"]


class QueueError(Exception):
    pass


def add(uid: int, text: str, graphic_spec: dict | None = None, suggested_time: str | None = None,
        predicted_engagement: float | None = None, agent_notes: str | None = None) -> int:
    media = "none"
    if graphic_spec:
        media = "carousel" if graphics.is_carousel(graphic_spec) else "image"
    return db.run("INSERT INTO drafts (user_id, text, media_type, graphic_spec, suggested_time, predicted_engagement,"
                  " agent_notes, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
                  (uid, text, media, json.dumps(graphic_spec) if graphic_spec else None, suggested_time,
                   predicted_engagement, agent_notes, db.now(), db.now()))


def get(uid: int, draft_id: int) -> dict | None:
    d = db.one("SELECT * FROM drafts WHERE id = ? AND user_id = ?", (draft_id, uid))
    if d:
        d["graphic_spec"] = json.loads(d["graphic_spec"]) if d["graphic_spec"] else None
        d["slide_paths"] = json.loads(d["slide_paths"]) if d["slide_paths"] else []
    return d


def list_(uid: int, status: str | list[str] | None = None, limit: int = 100) -> list[dict]:
    statuses = [status] if isinstance(status, str) else (status or STATUSES)
    marks = ",".join("?" * len(statuses))
    ids = db.rows(f"SELECT id FROM drafts WHERE user_id = ? AND status IN ({marks}) ORDER BY id DESC LIMIT ?",
                  (uid, *statuses, limit))
    return [get(uid, r["id"]) for r in ids]


def counts(uid: int) -> dict:
    out = {s: 0 for s in STATUSES}
    for r in db.rows("SELECT status, COUNT(*) AS n FROM drafts WHERE user_id = ? GROUP BY status", (uid,)):
        out[r["status"]] = r["n"]
    return out


def _update(uid: int, draft_id: int, **fields) -> None:
    fields["updated_at"] = db.now()
    sets = ", ".join(f"{k} = ?" for k in fields)
    db.run(f"UPDATE drafts SET {sets} WHERE id = ? AND user_id = ?", (*fields.values(), draft_id, uid))


def edit(uid: int, draft_id: int, text: str | None = None, suggested_time: str | None = None,
         graphic_spec: dict | None = None) -> None:
    fields = {}
    if text is not None:
        fields["text"] = text
    if suggested_time is not None:
        fields["suggested_time"] = suggested_time
    if graphic_spec is not None:
        fields["graphic_spec"] = json.dumps(graphic_spec)
        fields["media_type"] = "carousel" if graphics.is_carousel(graphic_spec) else "image"
    if fields:
        _update(uid, draft_id, **fields)


def remove_graphic(uid: int, draft_id: int) -> None:
    _update(uid, draft_id, graphic_spec=None, image_path=None, slide_paths=None, image_url=None, media_type="none",
            canva_design_id=None, canva_edit_url=None)


def revise(uid: int, draft_id: int, text: str, agent_notes: str | None = None) -> None:
    """The AI's new version of a rejected draft: back to pending."""
    d = get(uid, draft_id)
    if not d:
        raise QueueError(f"Draft {draft_id} not found.")
    if d["status"] not in ("pending", "rejected"):
        raise QueueError(f"Draft {draft_id} is {d['status']}; only pending or rejected drafts can be revised.")
    _update(uid, draft_id, text=text, status="pending", agent_notes=agent_notes or d["agent_notes"])


def reject(uid: int, draft_id: int, note: str = "") -> None:
    _update(uid, draft_id, status="rejected", reviewer_note=note or None)


def reopen(uid: int, draft_id: int) -> None:
    _update(uid, draft_id, status="pending")


def approve(uid: int, draft_id: int) -> None:
    _update(uid, draft_id, status="approved")


def delete(uid: int, draft_id: int) -> None:
    db.run("DELETE FROM drafts WHERE id = ? AND user_id = ?", (draft_id, uid))


# ---------- graphics ----------

def exports_dir(uid: int) -> Path:
    return db.user_dir(uid) / "exports"


def make_graphic(uid: int, draft_id: int) -> Path:
    """Draw the draft's graphic in the brand style (all slides for a carousel)."""
    d = get(uid, draft_id)
    spec = d and d["graphic_spec"]
    if not spec:
        raise QueueError("This draft has no graphic plan.")
    out = exports_dir(uid)
    kit = brand.kit(uid)  # this person's colors, fonts, logo and background
    if graphics.is_carousel(spec):
        paths = graphics.make_carousel(spec.get("slides", []), out_dir=out, brand=kit)
        _update(uid, draft_id, image_path=str(paths[0]), slide_paths=json.dumps([str(p) for p in paths]),
                image_url=None, canva_design_id=None, canva_edit_url=None)
        return paths[0]
    keys = ("headline", "subtext", "label", "items", "highlight", "cta", "tag", "photo", "icon")
    path = graphics.make_post_graphic(layout=spec.get("layout"), out_dir=out, brand=kit,
                                      **{k: spec[k] for k in keys if spec.get(k)})
    _update(uid, draft_id, image_path=str(path), slide_paths=None, image_url=None,
            canva_design_id=None, canva_edit_url=None)
    return path


def set_image(uid: int, draft_id: int, path: Path, canva_design_id: str | None = None,
              canva_edit_url: str | None = None) -> None:
    fields = {"image_path": str(path), "image_url": None, "slide_paths": None, "media_type": "image"}
    if canva_design_id:
        fields.update(canva_design_id=canva_design_id, canva_edit_url=canva_edit_url)
    _update(uid, draft_id, **fields)


def set_canva(uid: int, draft_id: int, design_id: str, edit_url: str | None) -> None:
    _update(uid, draft_id, canva_design_id=design_id, canva_edit_url=edit_url)


# ---------- scheduling ----------

def schedule(uid: int, draft_id: int, when: str | None) -> dict:
    """Send an approved draft to Buffer: at `when` (ISO local time) or the next slot in the Buffer queue.
    Images are uploaded to Cloudinary first (Buffer needs a public link); carousels go as a PDF document."""
    d = get(uid, draft_id)
    if not d:
        raise QueueError("Draft not found.")
    if d["status"] not in ("approved", "failed"):
        raise QueueError("Approve the draft first.")
    if d["graphic_spec"] and not d["image_path"]:
        raise QueueError("Create the graphic first, or remove it to post text only.")
    client = buffer_api.client_for(uid)
    channel = buffer_api.channel_id(uid)
    kwargs = {}
    try:
        if d["slide_paths"]:
            pdf = graphics.make_pdf([Path(p) for p in d["slide_paths"]], out_dir=exports_dir(uid))
            url = image_host.upload(pdf, folder=f"linkedin-agent/{uid}")
            cover = image_host.upload(Path(d["slide_paths"][0]), folder=f"linkedin-agent/{uid}")
            title = (d["graphic_spec"] or {}).get("title") or d["text"].split("\n")[0][:60]
            kwargs["document"] = {"url": url, "title": title, "thumbnailUrl": cover}
            _update(uid, draft_id, image_url=url)
        elif d["image_path"]:
            url = d["image_url"] or image_host.upload(Path(d["image_path"]), folder=f"linkedin-agent/{uid}")
            kwargs["image_url"] = url
            _update(uid, draft_id, image_url=url)
        post = client.create_post(channel, d["text"], due_at=parse_local(when) if when else None,
                                  platform="linkedin", **kwargs)
    except (buffer_api.BufferError, image_host.ImageHostError, ValueError) as e:
        _update(uid, draft_id, status="failed", reviewer_note=str(e)[:500])
        raise QueueError(str(e)) from e
    _update(uid, draft_id, status="scheduled", buffer_post_id=post.get("id"),
            suggested_time=post.get("dueAt") or when)
    return post
