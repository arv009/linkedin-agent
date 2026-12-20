"""Each person's brand kit: name, voice, colors, fonts, logos, an optional background template, sample designs and
brand guidelines. Graphics, the AI writer and the post previews all read it, so every business gets its own look.

Stored in data/users/<id>/brand/: brand.json plus the uploaded files. New accounts start from a neutral kit.
"""
import base64
import io
import json
import re
import zipfile
from pathlib import Path

from . import db

FONTS_DIR = db.ROOT / "assets" / "fonts"
# Used until someone uploads their own headline / body fonts (open-licensed, bundled in assets/fonts).
DEFAULT_FONTS = {"heavy": "Poppins-ExtraBold.ttf", "bold": "Poppins-Bold.ttf", "condensed": "BebasNeue-Regular.ttf",
                 "medium": "Poppins-Medium.ttf", "regular": "Poppins-Regular.ttf"}
IMAGE_TYPES = ["png", "jpg", "jpeg", "webp"]
FONT_TYPES = ["ttf", "otf"]
GUIDE_TYPES = ["pdf", "txt", "md", "docx"]
MAX_REFERENCES = 20

LAYOUT_NOTES = {
    "cover": "Dark carousel cover: the headline (3-8 words) in stacked pills, the highlighted words' line filled, an "
             "arrow at the end. tag: small pill like 'Swipe for 5 fixes \u2192'.",
    "question": "Dark statement or question; highlight = words shown on an accent pill; subtext = one short line "
                "(e.g. 'Swipe \u2192 it depends on one thing.'); tag: topic pill. Hooks and carousel covers.",
    "stat": "Dark big result: label = the number (e.g. '+390%'), headline = what it means, subtext = the source. "
            "Only real numbers.",
    "myth": "Dark myth vs fact: subtext = the myth (struck through), headline = the fact.",
    "quote": "Light quote: headline = the quote, label = who said it.",
    "step": "Light carousel step: number circle (automatic), headline = the step, subtext = 1-2 sentences, "
            "icon optional (phone, clock, cursor, star, chat, search, target, monitor, mobile, calendar, chart, mail).",
    "point": "Light carousel point: tag, headline, subtext. One idea per slide.",
    "checklist": "Light checklist: tag, headline, items = 3-5 checked rows, subtext = footnote.",
    "list": "Light numbered list: tag, headline, items = 3-5 rows.",
    "stats": "Light results: tag, headline, items = up to 3 'number | what it is' rows, subtext = source.",
    "grid": "Light cards: headline, items = up to 4 'Title | one short sentence' rows (services, options).",
    "cta": "Accent call to action: headline, subtext, cta = button text (e.g. 'Book a free 30-minute call'). "
           "Last slide of a carousel or a call-to-action post.",
    "photo": "A photo with a dark panel: photo = a file from the photo library, tag, headline, optional subtext "
             "and cta button.",
    "photo_split": "Text left, photo right: photo, tag, headline, items = up to 3 checked rows, cta button.",
    "photo_top": "Photo on top: photo, tag, headline, subtext or items (up to 3 numbered rows).",
    "carousel": "Several slides in one post: usually a cover (or question), step or point slides, and a cta slide "
                "last. LinkedIn shows it as a swipeable document.",
}

DEFAULT_COLORS = {"primary": "#0A0F2C", "accent": "#1F3BFF", "accent2": "#2BD9A0", "card": "#EFF1FD",
                  "text_on_primary": "#FFFFFF", "text_on_card": "#0A0F2C", "muted": "#94A3B8", "link": "#1F3BFF"}
COLOR_LABELS = {"primary": "Background", "accent": "Accent (highlights, shapes)",
                "accent2": "Second accent (dots, big numbers)", "text_on_primary": "Text on background",
                "card": "Light slides / panels", "text_on_card": "Text on light slides"}
MAX_PHOTOS = 40


class BrandError(Exception):
    pass


def _dir(uid: int) -> Path:
    d = db.user_dir(uid) / "brand"
    (d / "references").mkdir(parents=True, exist_ok=True)
    return d


def _raw(uid: int) -> dict:
    try:
        return json.loads((_dir(uid) / "brand.json").read_text())
    except (FileNotFoundError, ValueError):
        return {}


def save(uid: int, **fields) -> None:
    data = {**_raw(uid), **fields}
    (_dir(uid) / "brand.json").write_text(json.dumps(data, indent=2))


def is_set_up(uid: int) -> bool:
    r = _raw(uid)
    return bool(r.get("name") and (r.get("colors") or r.get("logo_dark_bg") or r.get("logo_light_bg")))


# ---------- colors ----------

def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) if len(h) == 6 else (0, 0, 0)


def luminance(hex_color: str) -> float:
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in _rgb(hex_color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = sorted([luminance(a), luminance(b)], reverse=True)
    return (la + 0.05) / (lb + 0.05)


def readable_on(bg: str) -> str:
    return "#FFFFFF" if contrast(bg, "#FFFFFF") >= contrast(bg, "#111111") else "#111111"


def palette_from_images(paths: list[Path], n: int = 6) -> list[str]:
    """Main colors in the given images (logos, sample designs), most common first, near-duplicates removed."""
    from PIL import Image

    counts: dict[tuple, int] = {}
    for p in paths:
        try:
            im = Image.open(p).convert("RGBA")
        except OSError:
            continue
        im.thumbnail((200, 200))
        px = [(r, g, b) for r, g, b, a in im.getdata() if a > 200]
        if not px:
            continue
        small = Image.new("RGB", (len(px), 1))
        small.putdata(px)
        q = small.quantize(colors=8, method=Image.Quantize.MEDIANCUT)
        # Quantizing averages shades together (a bright blue comes out duller), so use the most common
        # real color inside each group instead.
        groups: dict[int, dict[tuple, int]] = {}
        for i, c in zip(q.getdata(), px):
            g = groups.setdefault(i, {})
            g[c] = g.get(c, 0) + 1
        for idx, g in groups.items():
            c = max(g, key=g.get)
            counts[c] = counts.get(c, 0) + sum(g.values())
    out: list[tuple] = []
    for c, _ in sorted(counts.items(), key=lambda kv: -kv[1]):
        if all(sum((a - b) ** 2 for a, b in zip(c, o)) > 2500 for o in out):
            out.append(c)
        if len(out) >= n:
            break
    return ["#%02X%02X%02X" % c for c in out]


def background_color(paths: list[Path]) -> str | None:
    """The background color most sample designs share, read from the outer edge of each image."""
    from PIL import Image

    counts: dict[tuple, int] = {}
    for p in paths:
        try:
            im = Image.open(p).convert("RGB")
        except OSError:
            continue
        im.thumbnail((120, 120))
        w, h = im.size
        m = max(2, min(w, h) // 12)
        px = im.load()
        edge = [px[x, y] for x in range(w) for y in range(h) if x < m or y < m or x >= w - m or y >= h - m]
        # Round to buckets so slightly different shades of one background count together.
        for c in edge:
            key = tuple(v // 16 for v in c)
            counts[key] = counts.get(key, 0) + 1
    if not counts:
        return None
    best = max(counts, key=counts.get)
    # Average the real pixels in the winning bucket for an exact color.
    total, acc = 0, [0, 0, 0]
    for p in paths:
        try:
            im = Image.open(p).convert("RGB")
        except OSError:
            continue
        im.thumbnail((120, 120))
        for c in im.getdata():
            if tuple(v // 16 for v in c) == best:
                total += 1
                acc = [a + v for a, v in zip(acc, c)]
    return "#%02X%02X%02X" % tuple(round(a / total) for a in acc) if total else None


def is_light(hex_color: str) -> bool:
    return luminance(hex_color) > 0.45


def suggest_colors(palette: list[str], background: str | None = None) -> dict:
    """Pick background, accent and text colors from a palette.
    background: the designs' own background (from background_color); decides a light or dark style.
    Without it, the darkest color becomes the background (a dark style)."""
    if not palette and not background:
        return {}
    palette = list(palette)

    def chroma(c):
        r, g, b = _rgb(c)
        return max(r, g, b) - min(r, g, b)

    def far(a, b):
        return sum((x - y) ** 2 for x, y in zip(_rgb(a), _rgb(b))) > 2500

    bg = background or min(palette, key=luminance)
    others = [c for c in palette if far(c, bg)]
    # accent: the most colorful remaining color that stands out on the background
    accent = max(others, key=lambda c: (contrast(c, bg) > 2.2, chroma(c)), default=DEFAULT_COLORS["accent"])
    if is_light(bg):
        # Light style: dark text on the light background, white (or soft grey) cards.
        darkest = min(palette + [bg], key=luminance)
        text = darkest if contrast(darkest, bg) >= 4.5 else readable_on(bg)
        card = "#FFFFFF" if contrast("#FFFFFF", bg) > 1.04 else "#F1F3F9"
        return {"primary": bg, "accent": accent, "text_on_primary": text, "card": card,
                "text_on_card": text if contrast(text, card) >= 4.5 else readable_on(card)}
    light = max(palette + [bg], key=luminance)
    card = light if luminance(light) > 0.7 else "#F4F5F7"
    return {"primary": bg, "accent": accent, "text_on_primary": readable_on(bg), "card": card,
            "text_on_card": readable_on(card)}


def suggest_from_files(uid: int) -> dict:
    """Colors suggested from the person's logos and sample designs:
    {"palette": [...], "colors": {...}, "style": "light" | "dark"}, or {} when there is nothing to read."""
    logos = [p for p in (file_path(uid, "logo_light_bg"), file_path(uid, "logo_dark_bg")) if p]
    refs = references(uid)
    if not (logos or refs):
        return {}
    pal = palette_from_images(refs + logos)
    bg = background_color(refs) if refs else None
    colors = suggest_colors(pal, bg)
    if not colors:
        return {}
    return {"palette": pal, "colors": colors, "style": "light" if is_light(colors["primary"]) else "dark"}


# ---------- files ----------

def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name).name)[:80] or "file"


def save_file(uid: int, slot: str, name: str, data: bytes) -> Path:
    """slot: logo_dark_bg | logo_light_bg | font_heading | font_body | background | guidelines"""
    ext = Path(name).suffix.lower()
    allowed = {"logo_dark_bg": IMAGE_TYPES, "logo_light_bg": IMAGE_TYPES, "background": IMAGE_TYPES,
               "font_heading": FONT_TYPES, "font_body": FONT_TYPES, "guidelines": GUIDE_TYPES}[slot]
    if ext.lstrip(".") not in allowed:
        raise BrandError(f"{name}: please upload a {', '.join(allowed)} file.")
    if slot.startswith("font"):
        from PIL import ImageFont
        try:
            ImageFont.truetype(io.BytesIO(data), 40)
        except OSError as e:
            raise BrandError(f"{name} isn't a font file we can use.") from e
    if slot in ("logo_dark_bg", "logo_light_bg", "background"):
        _check_image(name, data)
    old = _raw(uid).get(slot)
    if old:
        (_dir(uid) / old).unlink(missing_ok=True)
    fname = f"{slot}{ext}"
    (_dir(uid) / fname).write_bytes(data)
    extra = {}
    if slot == "guidelines":
        extra["guidelines_name"] = Path(name).name
        extra["guidelines_text"] = extract_text(name, data)[:15000]
    if slot.startswith("font"):
        extra[f"{slot}_name"] = Path(name).stem
    save(uid, **{slot: fname}, **extra)
    return _dir(uid) / fname


def remove_file(uid: int, slot: str) -> None:
    old = _raw(uid).get(slot)
    if old:
        (_dir(uid) / old).unlink(missing_ok=True)
    save(uid, **{slot: None}, **({"guidelines_text": None, "guidelines_name": None} if slot == "guidelines" else {}))


def _check_image(name: str, data: bytes) -> None:
    from PIL import Image
    try:
        Image.open(io.BytesIO(data)).verify()
    except Exception as e:  # noqa: BLE001
        raise BrandError(f"{name} isn't an image we can read.") from e


def add_reference(uid: int, name: str, data: bytes) -> None:
    if Path(name).suffix.lower().lstrip(".") not in IMAGE_TYPES:
        raise BrandError(f"{name}: sample designs must be images ({', '.join(IMAGE_TYPES)}). Export PDFs as PNG.")
    _check_image(name, data)
    refs = references(uid)
    if len(refs) >= MAX_REFERENCES:
        raise BrandError(f"You can keep up to {MAX_REFERENCES} sample designs. Remove one first.")
    (_dir(uid) / "references" / _safe(name)).write_bytes(data)


def add_photo(uid: int, name: str, data: bytes) -> str:
    """Save a photo for photo layouts; returns its file name."""
    if Path(name).suffix.lower().lstrip(".") not in IMAGE_TYPES:
        raise BrandError(f"{name}: photos must be images ({', '.join(IMAGE_TYPES)}).")
    _check_image(name, data)
    d = _dir(uid) / "photos"
    d.mkdir(exist_ok=True)
    if len(photos(uid)) >= MAX_PHOTOS:
        raise BrandError(f"You can keep up to {MAX_PHOTOS} photos. Remove one first.")
    (d / _safe(name)).write_bytes(data)
    return _safe(name)


def photos_dir(uid: int) -> Path:
    return _dir(uid) / "photos"


def photos(uid: int) -> list[Path]:
    d = _dir(uid) / "photos"
    return sorted(p for p in d.iterdir() if p.is_file()) if d.exists() else []


def remove_photo(uid: int, name: str) -> None:
    (_dir(uid) / "photos" / _safe(name)).unlink(missing_ok=True)


def references(uid: int) -> list[Path]:
    return sorted(p for p in (_dir(uid) / "references").iterdir() if p.is_file())


def remove_reference(uid: int, name: str) -> None:
    (_dir(uid) / "references" / _safe(name)).unlink(missing_ok=True)


def extract_text(name: str, data: bytes) -> str:
    """Plain text from .txt/.md/.docx. PDFs are read by the AI directly, so only a note is kept here."""
    ext = Path(name).suffix.lower()
    if ext in (".txt", ".md"):
        return data.decode("utf-8", errors="replace")
    if ext == ".docx":
        try:
            xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8", errors="replace")
        except (zipfile.BadZipFile, KeyError) as e:
            raise BrandError(f"{name} isn't a Word file we can read.") from e
        xml = re.sub(r"</w:p>", "\n", xml)
        return re.sub(r"<[^>]+>", "", xml)
    return ""  # PDF: sent to Claude as a document during analysis


# ---------- the kit graphics and the AI use ----------

def load(uid: int, fallback_name: str = "My Brand") -> dict:
    """The full brand dict in the format graphics.py expects (absolute file paths, all colors filled in)."""
    r = _raw(uid)
    d = _dir(uid)
    colors = {**DEFAULT_COLORS, **(r.get("colors") or {})}
    fonts = {k: str(FONTS_DIR / f) for k, f in DEFAULT_FONTS.items()}
    if r.get("font_heading"):  # an uploaded headline font replaces every headline style
        fonts.update(heavy=str(d / r["font_heading"]), bold=str(d / r["font_heading"]),
                     condensed=str(d / r["font_heading"]))
    if r.get("font_body"):
        fonts.update(medium=str(d / r["font_body"]), regular=str(d / r["font_body"]))
    # the logo that's readable on the background color (dark and light slides each pick their own)
    dark_bg = luminance(colors["primary"]) < 0.4
    logo = r.get("logo_dark_bg") if dark_bg else r.get("logo_light_bg")
    logo = logo or r.get("logo_dark_bg") or r.get("logo_light_bg")
    on_dark = r.get("logo_dark_bg") or r.get("logo_light_bg")
    on_light = r.get("logo_light_bg") or r.get("logo_dark_bg")
    name = r.get("name") or fallback_name
    return {
        "name": name,
        "logo_text": [name.upper(), (r.get("tagline") or "").upper()],
        "handle": r.get("handle", ""), "website": r.get("website", ""), "tagline": r.get("tagline", ""),
        "voice": r.get("voice") or "Friendly, practical and clear. Short sentences. No jargon.",
        "audience": r.get("audience", ""),
        "design_notes": r.get("design_notes", ""),
        "colors": colors,
        "fonts": fonts,
        "logo_path": str(d / logo) if logo else "",
        "logo_on_dark": str(d / on_dark) if on_dark else "",
        "logo_on_light": str(d / on_light) if on_light else "",
        "photos_dir": str(d / "photos"),
        "background_path": str(d / r["background"]) if r.get("background") else "",
        "layouts": LAYOUT_NOTES,
        "preferred_layouts": r.get("preferred_layouts") or [],
        "guidelines_text": r.get("guidelines_text") or "",
        "templates": _templates(uid),
        "templates_dir": str(d / "templates"),
        "show_footer": False,
    }


def _templates(uid: int) -> list[dict]:
    from . import templates
    return templates.list_(uid)


def kit(uid: int) -> dict:
    """load() with the person's own name as the brand name until they set one."""
    u = db.one("SELECT name FROM users WHERE id = ?", (uid,))
    return load(uid, (u or {}).get("name") or "My Brand")


def raw(uid: int) -> dict:
    return _raw(uid)


def file_path(uid: int, slot: str) -> Path | None:
    f = _raw(uid).get(slot)
    p = _dir(uid) / f if f else None
    return p if p and p.exists() else None


def for_agent(uid: int, fallback_name: str) -> dict:
    """What the AI writer reads before writing and planning graphics."""
    b = load(uid, fallback_name)
    out = {k: b[k] for k in ("name", "handle", "website", "tagline", "voice", "audience", "design_notes",
                             "preferred_layouts", "layouts")}
    out["colors"] = {COLOR_LABELS.get(k, k): v for k, v in b["colors"].items() if k in COLOR_LABELS}
    if b["guidelines_text"]:
        out["brand_guidelines"] = b["guidelines_text"][:6000]
    pics = [p.name for p in photos(uid)]
    if pics:
        out["photos"] = pics
    from . import templates
    mine = [{"layout": templates.layout_id(t), "name": t["name"], "suits": t.get("description", ""),
             "fields": templates.fields(t)} for t in b["templates"]]
    if mine:
        out["my_layouts"] = mine
        out["my_layouts_note"] = ("Layouts learned from this person's own designs. Prefer these over the built-in "
                                  "layouts; fill only the listed fields (headline, subtext, label, cta, items).")
    return out


# ---------- AI analysis of sample designs and guidelines ----------

ANALYSIS_PROMPT = """You are a brand designer. Study these sample designs{guide} for the brand "{name}".
Reply with ONLY a JSON object, no other text, with these keys:
- "colors": {{"primary": background hex, "accent": highlight hex, "text_on_primary": text hex on the background,
  "card": light panel hex, "text_on_card": text hex on light panels}} (pick from what you see; good contrast)
- "voice": 1-2 sentences on the writing voice and tone
- "audience": who the brand talks to, if you can tell (else "")
- "design_notes": 2-4 sentences describing the visual style (typography, shapes, layout, imagery, mood) so a
  designer can match it
- "preferred_layouts": up to 4 of {layouts} that best fit this style
- "heading_font_style": a short description of the headline typeface (e.g. "bold geometric sans")"""


def analyze(uid: int, fallback_name: str) -> dict:
    """Ask Claude to read the sample designs and guidelines and suggest the kit. Returns the suggestion (not saved)."""
    import anthropic
    from PIL import Image

    from .agent import MODEL

    r = _raw(uid)
    content = []
    refs = references(uid)
    for p in refs[::max(1, -(-len(refs) // 6))][:6]:  # up to 6, spread across all samples
        im = Image.open(p).convert("RGB")
        im.thumbnail((1000, 1000))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                    "data": base64.b64encode(buf.getvalue()).decode()}})
    guide_note = ""
    gp = file_path(uid, "guidelines")
    if gp and gp.suffix.lower() == ".pdf":
        content.insert(0, {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                          "data": base64.b64encode(gp.read_bytes()).decode()}})
        guide_note = " and the brand guidelines document"
    elif r.get("guidelines_text"):
        content.append({"type": "text", "text": "Brand guidelines:\n" + r["guidelines_text"][:12000]})
        guide_note = " and the brand guidelines below"
    if not content:
        raise BrandError("Upload a few sample designs or your brand guidelines first.")
    content.append({"type": "text", "text": ANALYSIS_PROMPT.format(
        guide=guide_note, name=r.get("name") or fallback_name, layouts=", ".join(graphic_layouts()))})
    resp = anthropic.Anthropic().messages.create(model=MODEL, max_tokens=4000, output_config={"effort": "low"},
                                                 messages=[{"role": "user", "content": content}])
    if resp.stop_reason == "refusal":
        raise BrandError("The AI couldn't analyse these files. Try different samples.")
    text = "".join(b.text for b in resp.content if b.type == "text")
    m = re.search(r"\{.*\}", text, re.S)
    try:
        data = json.loads(m.group(0)) if m else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict) or not data:
        raise BrandError("The AI's answer couldn't be read. Try again.")
    colors = {k: v.upper() for k, v in (data.get("colors") or {}).items()
              if k in COLOR_LABELS and isinstance(v, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", v)}
    return {"colors": colors, "voice": str(data.get("voice", ""))[:500], "audience": str(data.get("audience", ""))[:300],
            "design_notes": str(data.get("design_notes", ""))[:800],
            "preferred_layouts": [x for x in data.get("preferred_layouts") or [] if x in graphic_layouts()][:4],
            "heading_font_style": str(data.get("heading_font_style", ""))[:100]}


def graphic_layouts() -> list[str]:
    return list(LAYOUT_NOTES)
