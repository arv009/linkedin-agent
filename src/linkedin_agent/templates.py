"""Layouts learned from each person's own sample designs.

Claude looks at a sample design and describes it as a reusable layout: the background, every shape, where the
headline, body text, list, button, logo and page number sit, their fonts, sizes and colors. graphics.py then draws
new posts in that layout with new text. Photos, illustrations and icons from the sample are cut out and reused.

A template is stored as JSON in data/users/<id>/brand/templates/templates.json:
    {"id", "name", "description", "source" (sample file name), "aspect" (width / height),
     "background": color, "elements": [element, ...] (drawn in order, back to front)}
Positions are fractions of the canvas (0-1). Colors are brand roles (background, accent, text, card, card_text,
muted, white) so the layout follows the Brand Kit's colors, or a hex code for a color outside the kit.
"""
import base64
import io
import json
import os
import secrets
from pathlib import Path

from PIL import Image

from . import brand

STUDY_MODEL = os.getenv("BRAND_STUDY_MODEL", "claude-opus-5-5")
FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2"}

COLOR_ROLES = {"background": "primary", "accent": "accent", "accent2": "accent2", "text": "text_on_primary", "card": "card",
               "card_text": "text_on_card", "muted": "muted"}
TEXT_ROLES = ["headline", "subtext", "label", "cta", "page", "brand_name", "handle", "website", "static"]
CONTENT_ROLES = ["headline", "subtext", "label", "cta"]  # filled with each post's own words
ROLE_HELP = {"headline": "main headline", "subtext": "body text", "label": "small tag or kicker",
             "cta": "button / call to action", "items": "list rows"}

_STR = {"type": "string"}
_NUM = {"type": "number"}
ELEMENT_SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": ["shape", "text", "list", "logo", "image"]},
        "role": {"type": "string", "enum": TEXT_ROLES + ["none"]},
        "x": _NUM, "y": _NUM, "w": _NUM, "h": _NUM,
        "shape": {"type": "string", "enum": ["none", "rect", "rounded", "pill", "circle"]},
        "fill": _STR, "outline": _STR, "text_color": _STR, "highlight_color": _STR,
        "font": {"type": "string", "enum": ["heading", "condensed", "body"]},
        "weight": {"type": "string", "enum": ["regular", "medium", "bold", "heavy"]},
        "align": {"type": "string", "enum": ["left", "center", "right"]},
        "valign": {"type": "string", "enum": ["top", "middle", "bottom"]},
        "size": _NUM, "uppercase": {"type": "boolean"}, "text": _STR,
        "marker": {"type": "string", "enum": ["none", "number", "bullet", "check"]},
        "items": {"type": "array", "items": _STR},
    },
    "required": ["kind", "role", "x", "y", "w", "h", "shape", "fill", "outline", "text_color", "highlight_color",
                 "font", "weight", "align", "valign", "size", "uppercase", "text", "marker", "items"],
    "additionalProperties": False,
}
TEMPLATE_SCHEMA = {
    "type": "object",
    "properties": {
        "name": _STR, "description": _STR, "aspect": _NUM, "background": _STR,
        "elements": {"type": "array", "items": ELEMENT_SCHEMA},
    },
    "required": ["name", "description", "aspect", "background", "elements"],
    "additionalProperties": False,
}

STUDY_PROMPT = """You are a graphic designer rebuilding this social media post design as a reusable template, so new \
posts can be made in exactly this layout with different words.

Describe every visible element, back to front (backgrounds and decorative shapes first, text last). Use fractions of \
the image size for positions: x and y are the top-left corner, w and h the size (0 to 1). Measure carefully; the \
template is drawn from these numbers.

Element kinds:
- "shape": a filled or outlined rectangle, rounded card, pill, circle or line (a line is a thin rect). Include \
decorative shapes, cards, badges, dividers and accent blocks.
- "text": one text block. role: "headline" (the main message), "subtext" (supporting body text), "label" (small tag, \
kicker or category), "cta" (button or call-to-action text), "page" (slide number like 01 or 3/7), "brand_name", \
"handle" (@name), "website", or "static" (text that should stay the same on every post, like "Swipe"). If the text \
sits on its own pill or box, set shape and fill on the same element instead of adding a separate shape.
- "list": a numbered, bulleted or checked list. Put its rows in items and the marker style in marker.
- "logo": where the brand logo sits.
- "image": a photo, mockup, illustration or icon that has no words in it. It is cut out of this design and reused.

Colors: use these names when a color matches the brand kit, otherwise a #RRGGBB hex code. Use "none" for no fill or \
no outline.
{colors}

For text: size is the font height as a fraction of the image width (e.g. 0.06), font is "heading" (bold display \
sans), "condensed" (tall narrow display) or "body" (plain sans), weight and alignment as seen, uppercase if it is in \
capitals. highlight_color is the color of emphasized words inside a headline ("none" if there are none). text is the \
exact text in the design. Fill every field; use "none", "", 0, false or [] where a field does not apply.

aspect is width divided by height. name is a short name for this layout (e.g. "Numbered tip card"), description says \
in one sentence what kind of post it suits."""

REFINE_PROMPT = """The first image is the original design. The second image was drawn from the template below. \
Compare them closely (positions, sizes, colors, fonts, missing or extra elements) and return the corrected template, \
complete, in the same format. Keep what already matches.

Template:
{template}"""


class TemplateError(Exception):
    pass


def _dir(uid: int) -> Path:
    d = brand._dir(uid) / "templates"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _index(uid: int) -> Path:
    return _dir(uid) / "templates.json"


def list_(uid: int) -> list[dict]:
    p = _index(uid)
    try:
        return json.loads(p.read_text()) if p.exists() else []
    except ValueError:
        return []


def _write(uid: int, items: list[dict]) -> None:
    _index(uid).write_text(json.dumps(items, indent=2))


def get(uid: int, tid: str) -> dict | None:
    return next((t for t in list_(uid) if t["id"] == tid), None)


def remove(uid: int, tid: str) -> None:
    items = list_(uid)
    for f in _dir(uid).glob(f"{tid}-*.png"):
        f.unlink(missing_ok=True)
    _write(uid, [t for t in items if t["id"] != tid])


def rename(uid: int, tid: str, name: str) -> None:
    items = list_(uid)
    for t in items:
        if t["id"] == tid and name.strip():
            t["name"] = name.strip()[:60]
    _write(uid, items)


def unstudied(uid: int) -> list[Path]:
    done = {t.get("source") for t in list_(uid)}
    return [p for p in brand.references(uid) if p.name not in done]


def fields(tpl: dict) -> list[str]:
    """The post fields a template uses (headline, subtext, label, cta, items), in order of appearance."""
    out = []
    for e in tpl.get("elements", []):
        f = "items" if e.get("kind") == "list" else (e.get("role") if e.get("kind") == "text" else None)
        if f in CONTENT_ROLES + ["items"] and f not in out:
            out.append(f)
    return out


def layout_id(tpl: dict) -> str:
    return f"my:{tpl['id']}"


# ---------- cleaning what the AI returns ----------

def _clamp(v, lo=0.0, hi=1.0) -> float:
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return lo


def _color(v: str) -> str:
    v = str(v or "none").strip()
    if v in COLOR_ROLES or v in ("white", "none"):
        return v
    if len(v) == 7 and v.startswith("#"):
        try:
            int(v[1:], 16)
            return v.upper()
        except ValueError:
            pass
    return "none"


def clean(data: dict) -> dict:
    elements = []
    for e in data.get("elements") or []:
        if not isinstance(e, dict) or e.get("kind") not in ELEMENT_SCHEMA["properties"]["kind"]["enum"]:
            continue
        x, y = _clamp(e.get("x")), _clamp(e.get("y"))
        w, h = _clamp(e.get("w"), 0.005, 1 - x if x < 1 else 0.005), _clamp(e.get("h"), 0.003, 1 - y if y < 1 else 0.003)
        el = {k: e.get(k) for k in ELEMENT_SCHEMA["properties"]}
        el.update(x=x, y=y, w=w, h=h, size=_clamp(e.get("size"), 0, 0.3),
                  fill=_color(e.get("fill")), outline=_color(e.get("outline")),
                  text_color=_color(e.get("text_color")), highlight_color=_color(e.get("highlight_color")),
                  text=str(e.get("text") or "")[:400], items=[str(i)[:200] for i in (e.get("items") or [])][:8],
                  uppercase=bool(e.get("uppercase")))
        for k, allowed in (("role", TEXT_ROLES + ["none"]), ("shape", ["none", "rect", "rounded", "pill", "circle"]),
                           ("font", ["heading", "condensed", "body"]), ("weight", ["regular", "medium", "bold", "heavy"]),
                           ("align", ["left", "center", "right"]), ("valign", ["top", "middle", "bottom"]),
                           ("marker", ["none", "number", "bullet", "check"])):
            if el.get(k) not in allowed:
                el[k] = allowed[0]
        if el["kind"] == "text" and el["role"] == "none":
            el["role"] = "static"
        elements.append(el)
    if not elements:
        raise TemplateError("The AI didn't find any elements in this design.")
    return {"name": str(data.get("name") or "My layout")[:60], "description": str(data.get("description") or "")[:240],
            "aspect": _clamp(data.get("aspect") or 1, 0.5, 2.0), "background": _color(data.get("background")),
            "elements": elements}


# ---------- studying a design ----------

def _image_block(im: Image.Image) -> dict:
    im = im.convert("RGB")
    im.thumbnail((1200, 1200))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                        "data": base64.b64encode(buf.getvalue()).decode()}}


def _ask(content: list) -> dict:
    import anthropic

    extra = ({"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
             if STUDY_MODEL in FALLBACK_MODELS else {})
    resp = anthropic.Anthropic().beta.messages.create(
        model=STUDY_MODEL, max_tokens=16000, messages=[{"role": "user", "content": content}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": TEMPLATE_SCHEMA}}, **extra)
    if resp.stop_reason == "refusal":
        raise TemplateError("The AI couldn't study this design.")
    if resp.stop_reason == "max_tokens":
        raise TemplateError("This design has too many elements to learn. Try a simpler one.")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        return json.loads(text)
    except ValueError:
        raise TemplateError("The AI's answer couldn't be read. Try again.")


def _colors_note(kit: dict) -> str:
    c = kit["colors"]
    return "\n".join(f"- {role}: {c[key]}" for role, key in COLOR_ROLES.items()) + "\n- white: #FFFFFF"


def _save_crops(uid: int, tid: str, tpl: dict, sample: Image.Image) -> None:
    """Cut each photo / illustration / icon out of the sample so the template can reuse it."""
    w, h = sample.size
    for i, e in enumerate(tpl["elements"]):
        if e["kind"] != "image":
            continue
        box = (int(e["x"] * w), int(e["y"] * h), int((e["x"] + e["w"]) * w), int((e["y"] + e["h"]) * h))
        if box[2] - box[0] < 4 or box[3] - box[1] < 4:
            e["src"] = ""
            continue
        name = f"{tid}-{i}.png"
        sample.crop(box).save(_dir(uid) / name)
        e["src"] = name


def study(uid: int, path: Path, kit: dict, refine: bool = True) -> dict:
    """Learn one sample design as a template and save it. Returns the template."""
    from . import graphics

    try:
        sample = Image.open(path).convert("RGBA")
    except OSError:
        raise TemplateError(f"{path.name} couldn't be opened as an image.")
    flat = Image.new("RGB", sample.size, "white")
    flat.paste(sample, mask=sample.split()[3])
    tpl = clean(_ask([_image_block(flat), {"type": "text", "text": STUDY_PROMPT.format(colors=_colors_note(kit))}]))
    tid = secrets.token_hex(4)
    tpl.update(id=tid, source=path.name)
    _save_crops(uid, tid, tpl, flat)
    if refine:
        # Draw it with the design's own words, show both to the AI and let it fix what's off.
        try:
            draft = graphics.render_template(tpl, {}, kit, _dir(uid), original_text=True)
            fixed = clean(_ask([_image_block(flat), _image_block(draft), {"type": "text", "text": REFINE_PROMPT.format(
                template=json.dumps({k: tpl[k] for k in TEMPLATE_SCHEMA["properties"]}))}]))
            for f in _dir(uid).glob(f"{tid}-*.png"):
                f.unlink(missing_ok=True)
            fixed.update(id=tid, source=path.name)
            _save_crops(uid, tid, fixed, flat)
            tpl = fixed
        except TemplateError:
            pass  # keep the first version
    items = list_(uid)
    for old in items:  # studying a design again replaces its earlier layout
        if old.get("source") == path.name and old["id"] != tid:
            for f in _dir(uid).glob(f"{old['id']}-*.png"):
                f.unlink(missing_ok=True)
    _write(uid, [t for t in items if t.get("source") != path.name] + [tpl])
    return tpl
