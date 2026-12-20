"""Make on-brand LinkedIn graphics locally with Pillow (1080 x 1080).

The built-in layouts follow one design system (dark "night" slides with an accent corner circle and a dot, light
"ground" slides, round pills, sentence-case headlines, logo and handle on every post), drawn in each person's Brand
Kit colors, fonts and logo:
  cover        night carousel cover: headline in stacked pills, one filled, arrow at the end
  question     night statement or question, highlighted words on an accent pill, short line under it
  stat         night big result: giant number (label), what it means (headline), source (subtext)
  myth         night myth vs fact: the myth struck through (subtext), the fact (headline)
  quote        ground quote with a quote circle and the author (label)
  step         ground carousel step: number circle, headline, body, line icon
  point        ground point: tag, headline, body
  checklist    ground checklist card: tag, headline, checked rows (items), footnote
  list         ground numbered list: tag, headline, numbered rows (items)
  stats        ground results: tag, headline, up to 3 stat cards (items "1,460 | clicks from ads")
  grid         ground cards: headline, up to 4 cards with icons (items "Title | text")
  cta          accent call to action: headline, line of text, button (cta)
  photo        a photo with a dark text panel at the bottom (tag, headline, subtext, button)
  photo_split  text and checked rows on the left, the photo in a tall card on the right
  photo_top    the photo across the top, headline and body or a numbered list below
Layouts learned from a person's own designs (templates.py) are drawn by render_template.
"""
import json
import re
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
BRAND_PATH = ROOT / "brand.json"
EXPORT_DIR = ROOT / "data" / "exports"

SIZE = (1080, 1080)  # the brand's Canva designs are square
SIZES = {"instagram": SIZE, "facebook": SIZE, "linkedin": SIZE}
LAYOUTS = ["cover", "question", "stat", "myth", "quote", "step", "point", "checklist", "list", "stats", "grid", "cta",
           "photo", "photo_split", "photo_top"]
_OLD_STYLES = {"bold": "question", "light": "point", "accent": "cover"}  # earlier style names


def load_brand() -> dict:
    return json.loads(BRAND_PATH.read_text())


def _font(brand: dict, kind: str, size: int) -> ImageFont.FreeTypeFont:
    path = brand["fonts"].get(kind)
    try:
        return ImageFont.truetype(str(ROOT / path), size) if path else ImageFont.load_default(size)
    except OSError:
        return ImageFont.load_default(size)


def _wrap(d: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if d.textlength(trial, font=font) <= max_w or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    return lines + ([line] if line else [])


def _fit(d, brand, kind, text, max_w, max_h, start, minimum, spacing=1.05, max_lines=None):
    """Largest font size at which the wrapped text fits the box (and no word overflows)."""
    for size in range(start, minimum - 1, -2):
        font = _font(brand, kind, size)
        lines = _wrap(d, text, font, max_w)
        too_wide = any(d.textlength(line, font=font) > max_w for line in lines)
        if not too_wide and len(lines) * size * spacing <= max_h and (not max_lines or len(lines) <= max_lines):
            return font, lines, size
    font = _font(brand, kind, minimum)
    return font, _wrap(d, text, font, max_w), minimum


def _norm(word: str) -> str:
    return re.sub(r"[^\w']", "", word).lower()


def highlight_mask(text: str, highlight: str | None) -> list[bool]:
    """Which words of `text` belong to a highlighted phrase. `highlight` can hold several phrases separated by
    commas or new lines; matching ignores case and punctuation ("check first" matches "CHECK FIRST.")."""
    words = [_norm(w) for w in text.split()]
    mask = [False] * len(words)
    for phrase in re.split(r"[,\n]", highlight or ""):
        target = [t for t in (_norm(w) for w in phrase.split()) if t]
        if not target:
            continue
        for i in range(len(words) - len(target) + 1):
            if words[i:i + len(target)] == target:
                mask[i:i + len(target)] = [True] * len(target)
    return mask


ARROW = "\u2192"


def _dtext(d, xy, text, font, fill) -> None:
    """d.text that draws '→' as a small arrow shape (works with fonts that have no arrow glyph)."""
    if ARROW not in text:
        d.text(xy, text, font=font, fill=fill)
        return
    x, y = xy
    size = getattr(font, "size", 20)
    aw = d.textlength("\u2014", font=font)
    for i, part in enumerate(text.split(ARROW)):
        if part:
            d.text((x, y), part, font=font, fill=fill)
            x += d.textlength(part, font=font)
        if i < text.count(ARROW):
            cy = y + size * 0.62
            w = max(2, int(size * 0.09))
            d.line([(x + aw * 0.12, cy), (x + aw * 0.88, cy)], fill=fill, width=w)
            d.line([(x + aw * 0.6, cy - size * 0.2), (x + aw * 0.88, cy), (x + aw * 0.6, cy + size * 0.2)],
                   fill=fill, width=w)
            x += aw


def _draw_lines(d, lines, font, size, x, y, fill, spacing=1.05, align="left", width=None, mask=None, hl_fill=None):
    """Draw wrapped lines. With `mask` (one flag per word, see highlight_mask) flagged words use `hl_fill`."""
    k = 0  # index of the first word of the current line
    for line in lines:
        lx = x
        if align == "center":
            lx = x + (width - d.textlength(line, font=font)) / 2
        words = line.split()
        flags = (mask or [])[k:k + len(words)]
        if not any(flags):
            _dtext(d, (lx, y), line, font, fill)
        else:
            for j, word in enumerate(words):
                before = " ".join(words[:j]) + (" " if j else "")
                _dtext(d, (lx + d.textlength(before, font=font), y), word, font,
                       hl_fill if flags[j] else fill)
        k += len(words)
        y += int(size * spacing)
    return y


# ---------- brand pieces ----------
# The design system (from the Arvin Marketing Pro post library): a dark "night" background with an accent circle in
# the top-right corner and a small second-accent dot; light "ground" slides; round pills and circles; sentence-case
# headlines; logo bottom-left and handle / website / page number bottom-right on every post. Every color comes from
# the person's Brand Kit, so other brands get the same layouts in their own colors.

M = 96            # page margin
FOOT_Y = 1000     # vertical center of the footer row


def _rgb_t(hex_color: str) -> tuple[int, int, int]:
    h = (hex_color or "#000000").lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) if len(h) == 6 else (0, 0, 0)


def _mix(a: str, b: str, t: float) -> str:
    """Blend color a toward b by t (0 = a, 1 = b)."""
    ra, rb = _rgb_t(a), _rgb_t(b)
    return "#%02X%02X%02X" % tuple(round(x + (y - x) * t) for x, y in zip(ra, rb))


def _is_dark(hex_color: str) -> bool:
    r, g, b = _rgb_t(hex_color)
    return (0.299 * r + 0.587 * g + 0.114 * b) < 140


def _palette(brand: dict, surface: str) -> dict:
    """Colors for one kind of slide: 'night' (brand background), 'ground' (light panels) or 'accent' (cta)."""
    c = brand["colors"]
    accent, accent2 = c["accent"], c.get("accent2") or c["accent"]
    if surface == "ground":
        bg, text = c["card"], c["text_on_card"]
    elif surface == "accent":
        bg, text = accent, _readable(accent)
    else:
        bg, text = c["primary"], c["text_on_primary"]
    dark = _is_dark(bg)
    return {
        "bg": bg, "text": text, "body": _mix(text, bg, 0.30), "faint": _mix(text, bg, 0.5),
        "accent": accent if surface != "accent" else text, "accent2": accent2,
        "tag_bg": _mix(bg, "#FFFFFF", 0.10) if dark else _mix(accent, bg, 0.88),
        "tag_text": text if dark else accent,
        "panel": "#FFFFFF" if not dark else _mix(bg, "#FFFFFF", 0.06),
        "tint": _mix(accent, bg, 0.86) if not dark else _mix(bg, "#FFFFFF", 0.12),
        "dark": dark,
    }


def _background(img: Image.Image, brand: dict) -> None:
    """Optional background template (the person's own branded backdrop), cropped to fill the square."""
    path = brand.get("background_path")
    if not path or not Path(path).is_file():
        return
    try:
        bg = Image.open(path).convert("RGB")
    except OSError:
        return
    _paste_cover(img, bg, (0, 0, img.width, img.height))


def _paste_cover(img: Image.Image, src: Image.Image, box: tuple, radius: int = 0) -> None:
    """Fill box with src (cropped to cover), with rounded corners when radius > 0."""
    x0, y0, x1, y1 = box
    bw, bh = max(1, x1 - x0), max(1, y1 - y0)
    src = src.convert("RGB")
    scale = max(bw / src.width, bh / src.height)
    src = src.resize((max(1, int(src.width * scale + 0.5)), max(1, int(src.height * scale + 0.5))), Image.LANCZOS)
    left, top = (src.width - bw) // 2, (src.height - bh) // 2
    src = src.crop((left, top, left + bw, top + bh))
    mask = None
    if radius:
        mask = Image.new("L", (bw, bh), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, bw - 1, bh - 1), radius=radius, fill=255)
    img.paste(src, (x0, y0), mask)


def _logo_file(brand: dict, on_dark: bool) -> str:
    for key in (("logo_on_dark", "logo_path") if on_dark else ("logo_on_light", "logo_path")):
        p = brand.get(key)
        if p and (ROOT / p).is_file():
            return str(ROOT / p)
    return ""


def _logo(img: Image.Image, brand: dict, x: int, cy: int, on_dark: bool, height: int = 64) -> None:
    """The brand logo with its left edge at x, centered on cy; the brand name in bold when there's no logo."""
    f = _logo_file(brand, on_dark)
    if f:
        logo = Image.open(f).convert("RGBA")
        logo.thumbnail((260, height))
        img.paste(logo, (x, int(cy - logo.height / 2)), logo)
        return
    d = ImageDraw.Draw(img)
    color = "#FFFFFF" if on_dark else brand["colors"]["text_on_card"]
    name = brand.get("name", "")
    font = _font(brand, "heavy", 30)
    if d.textlength(name, font=font) > 330:
        font = _font(brand, "heavy", 24)
    d.text((x, cy - 18), name, font=font, fill=color)


def _footer(img, brand, pal, right: str = "", page: str = "") -> None:
    """Logo bottom-left; page number (2 / 7), handle or website bottom-right."""
    d = ImageDraw.Draw(img)
    _logo(img, brand, M, FOOT_Y, pal["dark"])
    w = img.width
    if page and "/" in page:
        a, b = page.split("/", 1)
        txt, font, color = f"{int(a)} / {int(b)}" if a.isdigit() and b.isdigit() else page, \
            _font(brand, "bold", 24), pal["accent"] if not pal["dark"] else pal["text"]
    else:
        txt, font, color = right, _font(brand, "medium", 26), pal["body"]
    if txt:
        d.text((w - M - d.textlength(txt, font=font), FOOT_Y - 15), txt, font=font, fill=color)


def _handle(brand: dict) -> str:
    h = (brand.get("handle") or "").strip()
    return ("@" + h.lstrip("@").lower()) if h else _site(brand)


def _site(brand: dict) -> str:
    s = (brand.get("website") or "").strip()
    return re.sub(r"^https?://", "", s).removeprefix("www.").rstrip("/")


def _corner(d, pal, w) -> None:
    """Accent circle in the top-right corner and the small second-accent dot."""
    d.ellipse((w - 310, -190, w + 150, 270), fill=pal["accent"])
    d.ellipse((702, 98, 778, 174), fill=pal["accent2"])


def _tag(d, brand, pal, x, y, text, filled=False, size=26) -> int:
    """A rounded tag pill; returns its right edge."""
    if not text:
        return x
    font = _font(brand, "bold", size)
    tw = d.textlength(text, font=font)
    h = int(size * 2.05)
    bg = pal["accent"] if filled else pal["tag_bg"]
    fg = _readable(pal["accent"]) if filled else pal["tag_text"]
    d.rounded_rectangle((x, y, x + tw + 48, y + h), radius=h // 2, fill=bg)
    _dtext(d, (x + 24, y + (h - size * 1.25) / 2), text, font, fg)
    return int(x + tw + 48)


def _tags(d, brand, pal, x, y, tag: str, size=26) -> None:
    """One or two tags ("Social media, Swipe →"): the second one is filled with the accent color."""
    parts = [p.strip() for p in (tag or "").split(",") if p.strip()][:2]
    for i, p in enumerate(parts):
        x = _tag(d, brand, pal, x, y, p, filled=i == 1, size=size) + 12


def _text(d, brand, text, x, y, max_w, max_h, start, minimum, fill, kind="heavy", spacing=1.12,
          mask=None, hl_fill=None, max_lines=None) -> int:
    """Fit and draw text in a box; returns the y below it."""
    if not text:
        return y
    font, lines, size = _fit(d, brand, kind, text, max_w, max_h, start, minimum, spacing, max_lines)
    return _draw_lines(d, lines, font, size, x, y, fill, spacing, mask=mask, hl_fill=hl_fill)


def _pill_words(d, brand, pal, text, highlight, x, y, max_w, start=72, minimum=40) -> int:
    """Headline where the highlighted words sit on a filled accent pill (like 'Google Ads or [Facebook] Ads first?')."""
    words = text.split()
    mask = highlight_mask(text, highlight)
    spacing = 1.18
    for size in range(start, minimum - 1, -2):
        font = _font(brand, "bold", size)
        lines = _wrap(d, text, font, max_w - 30)
        if len(lines) * size * spacing <= 330:
            break
    k = 0
    for line in lines:
        lw = line.split()
        cx = x
        for j, word in enumerate(lw):
            on = mask[k + j] if k + j < len(mask) else False
            ww = d.textlength(word, font=font)
            if on:
                d.rounded_rectangle((cx - 12, y + size * 0.02, cx + ww + 12, y + size * 1.2), radius=int(size * 0.6),
                                    fill=pal["accent"])
            d.text((cx, y), word, font=font, fill=_readable(pal["accent"]) if on else pal["text"])
            cx += ww + d.textlength(" ", font=font) + (14 if on else 0)
        k += len(lw)
        y += int(size * spacing)
    return y


# ---------- icons (line icons in a tinted circle) ----------

ICONS = ["phone", "clock", "cursor", "star", "chat", "search", "target", "monitor", "mobile", "calendar", "chart",
         "mail", "check", "heart", "pin", "money", "users", "megaphone"]
_ICON_WORDS = {"phone": "call phone ring number", "clock": "fast speed time slow minute hour",
               "cursor": "click button step next action", "star": "review proof trust rating",
               "chat": "message customer write copy comment dm", "search": "seo google search find keyword",
               "target": "ads ad campaign target facebook", "monitor": "website web site design page",
               "mobile": "social media instagram app mobile", "calendar": "plan month week calendar schedule",
               "chart": "report results growth data numbers analytics", "mail": "email newsletter inbox",
               "check": "check done list", "heart": "love like loyal", "pin": "local map location city suburb",
               "money": "price budget spend sales cost dollar", "users": "team people audience followers",
               "megaphone": "announce launch promote brand"}


def pick_icon(text: str, i: int = 0) -> str:
    words = set(re.findall(r"[a-z]+", (text or "").lower()))
    best = max(ICONS, key=lambda n: len(words & set(_ICON_WORDS[n].split())))
    return best if words & set(_ICON_WORDS[best].split()) else ICONS[i % len(ICONS)]


def _icon(d, name, cx, cy, r, pal, circle=True) -> None:
    if circle:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=pal["tint"])
    c = pal["accent"]
    s = r * 0.5
    w = max(3, int(r * 0.09))
    if name == "clock":
        d.ellipse((cx - s, cy - s, cx + s, cy + s), outline=c, width=w)
        d.line([(cx, cy - s * 0.55), (cx, cy), (cx + s * 0.45, cy + s * 0.3)], fill=c, width=w)
    elif name == "cursor":
        d.polygon([(cx - s * 0.7, cy - s * 0.7), (cx + s * 0.8, cy - s * 0.1), (cx + s * 0.05, cy + s * 0.1),
                   (cx - s * 0.15, cy + s * 0.85)], outline=c, width=w)
    elif name == "star":
        import math
        pts = []
        for k in range(10):
            rr = s if k % 2 == 0 else s * 0.45
            a = -math.pi / 2 + k * math.pi / 5
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        d.polygon(pts, outline=c, width=w)
    elif name == "chat":
        d.rounded_rectangle((cx - s, cy - s * 0.75, cx + s, cy + s * 0.5), radius=int(s * 0.3), outline=c, width=w)
        d.line([(cx - s * 0.5, cy + s * 0.5), (cx - s * 0.55, cy + s * 0.95), (cx - s * 0.05, cy + s * 0.5)],
               fill=c, width=w)
    elif name == "search":
        d.ellipse((cx - s * 0.8, cy - s * 0.8, cx + s * 0.3, cy + s * 0.3), outline=c, width=w)
        d.line([(cx + s * 0.2, cy + s * 0.2), (cx + s * 0.85, cy + s * 0.85)], fill=c, width=w + 1)
    elif name == "target":
        for f in (1, 0.6, 0.22):
            d.ellipse((cx - s * f, cy - s * f, cx + s * f, cy + s * f), outline=c, width=w)
    elif name == "monitor":
        d.rounded_rectangle((cx - s, cy - s * 0.7, cx + s, cy + s * 0.4), radius=int(s * 0.12), outline=c, width=w)
        d.line([(cx, cy + s * 0.4), (cx, cy + s * 0.75)], fill=c, width=w)
        d.line([(cx - s * 0.45, cy + s * 0.8), (cx + s * 0.45, cy + s * 0.8)], fill=c, width=w)
    elif name == "mobile":
        d.rounded_rectangle((cx - s * 0.5, cy - s * 0.9, cx + s * 0.5, cy + s * 0.9), radius=int(s * 0.2), outline=c,
                            width=w)
        d.line([(cx - s * 0.12, cy + s * 0.6), (cx + s * 0.12, cy + s * 0.6)], fill=c, width=w)
    elif name == "calendar":
        d.rounded_rectangle((cx - s, cy - s * 0.7, cx + s, cy + s * 0.85), radius=int(s * 0.15), outline=c, width=w)
        d.line([(cx - s, cy - s * 0.25), (cx + s, cy - s * 0.25)], fill=c, width=w)
        for dx in (-0.5, 0.5):
            d.line([(cx + s * dx, cy - s * 0.95), (cx + s * dx, cy - s * 0.5)], fill=c, width=w)
    elif name == "chart":
        for k, hgt in enumerate((0.5, 1.0, 0.75)):
            x0 = cx - s * 0.9 + k * s * 0.65
            d.rectangle((x0, cy + s * 0.8 - s * 1.5 * hgt, x0 + s * 0.4, cy + s * 0.8), outline=c, width=w)
    elif name == "mail":
        d.rounded_rectangle((cx - s, cy - s * 0.65, cx + s, cy + s * 0.65), radius=int(s * 0.12), outline=c, width=w)
        d.line([(cx - s, cy - s * 0.6), (cx, cy + s * 0.1), (cx + s, cy - s * 0.6)], fill=c, width=w)
    elif name == "check":
        d.line([(cx - s * 0.7, cy), (cx - s * 0.15, cy + s * 0.55), (cx + s * 0.8, cy - s * 0.5)], fill=c,
               width=w + 1)
    elif name == "heart":
        d.ellipse((cx - s, cy - s * 0.7, cx, cy + s * 0.2), outline=c, width=w)
        d.ellipse((cx, cy - s * 0.7, cx + s, cy + s * 0.2), outline=c, width=w)
        d.line([(cx - s * 0.93, cy - s * 0.05), (cx, cy + s * 0.9), (cx + s * 0.93, cy - s * 0.05)], fill=c, width=w)
    elif name == "pin":
        d.ellipse((cx - s * 0.65, cy - s, cx + s * 0.65, cy + s * 0.3), outline=c, width=w)
        d.line([(cx - s * 0.5, cy), (cx, cy + s), (cx + s * 0.5, cy)], fill=c, width=w)
        d.ellipse((cx - s * 0.2, cy - s * 0.55, cx + s * 0.2, cy - s * 0.15), outline=c, width=w)
    elif name == "money":
        d.ellipse((cx - s, cy - s, cx + s, cy + s), outline=c, width=w)
        f = ImageFont.load_default(int(s * 1.2))
        d.text((cx - d.textlength("$", font=f) / 2, cy - s * 0.7), "$", font=f, fill=c)
    elif name == "users":
        d.ellipse((cx - s * 0.35, cy - s * 0.9, cx + s * 0.35, cy - s * 0.2), outline=c, width=w)
        d.arc((cx - s * 0.8, cy - s * 0.05, cx + s * 0.8, cy + s * 1.4), 180, 360, fill=c, width=w)
    elif name == "megaphone":
        d.polygon([(cx - s * 0.8, cy - s * 0.3), (cx + s * 0.6, cy - s * 0.85), (cx + s * 0.6, cy + s * 0.85),
                   (cx - s * 0.8, cy + s * 0.3)], outline=c, width=w)
    else:  # phone handset
        pts = [(-0.82, -0.5), (-0.5, -0.86), (-0.12, -0.5), (-0.34, -0.2), (0.2, 0.34), (0.5, 0.12), (0.86, 0.5),
               (0.5, 0.84), (0.18, 0.84), (-0.82, -0.16)]
        d.polygon([(cx + px * s, cy + py * s) for px, py in pts], outline=c, width=w)


def _number(d, brand, pal, n, cx, cy, r) -> None:
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=pal["accent"])
    f = _font(brand, "bold", int(r * 0.95))
    t = str(n)
    d.text((cx - d.textlength(t, font=f) / 2, cy - r * 0.6), t, font=f, fill=_readable(pal["accent"]))


def _check_dot(d, pal, cx, cy, r) -> None:
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=pal["accent"])
    w = max(3, int(r * 0.2))
    fg = _readable(pal["accent"])
    d.line([(cx - r * 0.42, cy + r * 0.02), (cx - r * 0.1, cy + r * 0.34), (cx + r * 0.45, cy - r * 0.3)], fill=fg,
           width=w)


def _split(item: str) -> tuple[str, str]:
    """'1,460 | clicks from Google Ads' -> ('1,460', 'clicks from Google Ads')."""
    for sep in ("|", " - ", ": "):
        if sep in item:
            a, b = item.split(sep, 1)
            return a.strip(), b.strip()
    return item.strip(), ""


def _page_parts(page: str) -> tuple[int, int]:
    try:
        a, b = (page or "").split("/", 1)
        return int(a), int(b)
    except ValueError:
        return 0, 0


# ---------- layouts ----------
# Each takes (img, brand, **content). Content fields: headline, highlight, subtext, label, tag, items, cta, photo,
# icon, page ("2/7" inside a carousel, "" for a single post).

def _night(img, brand):
    pal = _palette(brand, "night")
    img.paste(pal["bg"], (0, 0, img.width, img.height))
    _background(img, brand)
    return pal, ImageDraw.Draw(img)


def _ground(img, brand):
    pal = _palette(brand, "ground")
    img.paste(pal["bg"], (0, 0, img.width, img.height))
    return pal, ImageDraw.Draw(img)


def _cover(img, brand, headline, highlight="", tag="", page="", **_):
    """Night cover: the headline in stacked outlined pills, the highlighted line filled, an arrow at the end."""
    pal, d = _night(img, brand)
    _corner(d, pal, img.width)
    _tags(d, brand, pal, M, 96, tag)
    words = headline.upper().split()
    for size in range(78, 40, -2):
        font = _font(brand, "heavy", size)
        lines = _wrap(d, " ".join(words), font, 640)
        if len(lines) <= 4:
            break
    mask = highlight_mask(" ".join(words), highlight)
    k, hl_line = 0, None
    for i, line in enumerate(lines):
        n = len(line.split())
        if any(mask[k:k + n]):
            hl_line = i
        k += n
    if hl_line is None:
        hl_line = 1 if len(lines) > 1 else 0
    ph = int(size * 1.32)
    gap = int(size * 0.28)
    y = int(540 - (len(lines) * (ph + gap)) / 2 + 30)
    for i, line in enumerate(lines):
        tw = d.textlength(line, font=font)
        last = i == len(lines) - 1
        extra = int(ph * 0.85) if last else 0
        box = (M, y, M + tw + 56 + extra, y + ph)
        if i == hl_line:
            d.rounded_rectangle(box, radius=ph // 2, fill=pal["accent"])
        else:
            d.rounded_rectangle(box, radius=ph // 2, outline=pal["text"], width=5)
        d.text((M + 28, y + (ph - size * 1.2) / 2), line, font=font,
               fill=_readable(pal["accent"]) if i == hl_line else pal["text"])
        if last:
            r = int(ph * 0.3)
            cx, cy = M + tw + 28 + extra // 2 + 14, y + ph // 2
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=pal["text"])
            d.line([(cx - r * 0.45, cy), (cx + r * 0.45, cy)], fill=pal["bg"], width=max(3, r // 5))
            d.line([(cx + r * 0.05, cy - r * 0.4), (cx + r * 0.45, cy), (cx + r * 0.05, cy + r * 0.4)],
                   fill=pal["bg"], width=max(3, r // 5))
        y += ph + gap
    _footer(img, brand, pal, _handle(brand))


def _question(img, brand, headline, highlight="", tag="", subtext="", page="", **_):
    """Night statement or question; highlighted words on an accent pill; a short line under it."""
    pal, d = _night(img, brand)
    _corner(d, pal, img.width)
    _tags(d, brand, pal, M, 96, tag)
    y = _pill_words(d, brand, pal, headline, highlight, M + 12, 330, 760)
    if subtext:
        _text(d, brand, subtext, M, y + 26, 760, 120, 30, 22, pal["body"], "regular", 1.3)
    _footer(img, brand, pal, _handle(brand), page if _page_parts(page)[0] > 1 else "")


def _stat(img, brand, headline, label="", tag="", subtext="", page="", **_):
    """Night big number: a giant second-accent number (label), what it means (headline), the source (subtext)."""
    pal, d = _night(img, brand)
    _corner(d, pal, img.width)
    _tags(d, brand, pal, M, 96, tag)
    big = label or headline
    font, lines, size = _fit(d, brand, "heavy", big, 880, 230, 230, 90, 1.0, max_lines=1)
    d.text((M - 6, 330), lines[0] if lines else big, font=font, fill=pal["accent2"])
    y = 330 + int(size * 1.08)
    if label:
        y = _text(d, brand, headline, M, y, 840, 130, 48, 30, pal["text"], "bold", 1.15)
    if subtext:
        _text(d, brand, subtext, M, y + 14, 840, 90, 28, 20, pal["body"], "regular", 1.3)
    _footer(img, brand, pal, _site(brand) or _handle(brand), page if _page_parts(page)[0] > 1 else "")


def _myth(img, brand, headline, subtext="", tag="", label="", page="", **_):
    """Night myth vs fact: the myth struck through (subtext), the fact underneath (headline)."""
    pal, d = _night(img, brand)
    _corner(d, pal, img.width)
    _tags(d, brand, pal, M, 96, tag or "Myth vs fact")
    y = 390
    myth = subtext or "Common belief"
    d.text((M, y), "Myth", font=_font(brand, "bold", 28), fill=pal["faint"])
    y += 50
    font, lines, size = _fit(d, brand, "bold", myth, 820, 150, 56, 32, 1.12)
    for line in lines:
        d.text((M, y), line, font=font, fill=pal["faint"])
        lw = d.textlength(line, font=font)
        d.line([(M, y + size * 0.62), (M + lw, y + size * 0.62)], fill=pal["faint"], width=max(3, size // 14))
        y += int(size * 1.12)
    y += 40
    d.text((M, y), label or "Fact", font=_font(brand, "bold", 28), fill=pal["accent2"])
    _text(d, brand, headline, M, y + 50, 820, 230, 64, 36, pal["text"], "bold", 1.1)
    _footer(img, brand, pal, _handle(brand), page if _page_parts(page)[0] > 1 else "")


def _quote(img, brand, headline, label="", page="", **_):
    """Ground quote: accent circle with a quote mark, the quote, a short accent line and the author."""
    pal, d = _ground(img, brand)
    d.ellipse((M, 96, M + 120, 216), fill=pal["accent"])
    qf = _font(brand, "heavy", 96)
    d.text((M + 60 - d.textlength("\u201c", font=qf) / 2, 112), "\u201c", font=qf, fill=_readable(pal["accent"]))
    font, lines, size = _fit(d, brand, "bold", headline, 860, 420, 70, 36, 1.12)
    y = int(560 - len(lines) * size * 1.12 / 2)
    _draw_lines(d, lines, font, size, M, y, pal["text"], 1.12)
    d.rectangle((M, 834, M + 90, 840), fill=pal["accent"])
    if label:
        d.text((M, 868), label, font=_font(brand, "regular", 28), fill=pal["body"])
    _footer(img, brand, pal, _handle(brand), page if _page_parts(page)[0] > 1 else "")


def _step(img, brand, headline, subtext="", label="", icon="", page="", **_):
    """Ground step slide: accent number circle, headline, body text, a line icon above the footer."""
    pal, d = _ground(img, brand)
    i, _n = _page_parts(page)
    num = label or (str(i - 1) if i > 1 else "1")
    _number(d, brand, pal, num, M + 32, 128, 32)
    y = _text(d, brand, headline, M, 196, 860, 220, 62, 38, pal["text"], "bold", 1.08)
    _text(d, brand, subtext, M, y + 22, 760, 260, 32, 24, pal["body"], "regular", 1.38)
    _icon(d, icon or pick_icon(headline + " " + subtext, i), M + 50, 850, 50, pal)
    _footer(img, brand, pal, _handle(brand), page)


def _point(img, brand, headline, subtext="", tag="", page="", **_):
    """Ground point slide: a tag, headline and body text."""
    pal, d = _ground(img, brand)
    _tags(d, brand, pal, M, 96, tag)
    y = _text(d, brand, headline, M, 300 if tag else 260, 860, 240, 64, 38, pal["text"], "bold", 1.08)
    _text(d, brand, subtext, M, y + 24, 780, 280, 32, 24, pal["body"], "regular", 1.38)
    _footer(img, brand, pal, _handle(brand), page)


def _checklist(img, brand, headline, items=None, tag="", subtext="", page="", **_):
    """Ground checklist: tag, headline, a white card with checked rows, a footnote."""
    pal, d = _ground(img, brand)
    _tags(d, brand, pal, M, 96, tag)
    y = _text(d, brand, headline, M, 216 if tag else 150, 860, 170, 60, 36, pal["text"], "bold", 1.1)
    rows = [i for i in (items or []) if str(i).strip()][:6] or [headline]
    row_h = min(86, int(470 / len(rows)))
    top = y + 34
    d.rounded_rectangle((M, top, 1080 - M, top + row_h * len(rows) + 56), radius=28, fill=pal["panel"])
    font = _font(brand, "regular", 32)
    for k, row in enumerate(rows):
        cy = top + 28 + row_h * k + row_h // 2
        _check_dot(d, pal, M + 68, cy, 26)
        f, lines, s = _fit(d, brand, "regular", row, 700, row_h - 10, 32, 22, 1.15, max_lines=2)
        ty = cy - len(lines) * s * 1.15 / 2
        _draw_lines(d, lines, f, s, M + 116, ty, pal["text"], 1.15)
    if subtext:
        _text(d, brand, subtext, M, top + row_h * len(rows) + 90, 860, 80, 28, 20, pal["body"], "regular", 1.3)
    _footer(img, brand, pal, _handle(brand), page)


def _list(img, brand, headline, items=None, tag="", subtext="", label="", page="", **_):
    """Ground numbered list: tag, headline, rows with accent number circles."""
    pal, d = _ground(img, brand)
    _tags(d, brand, pal, M, 96, tag or label)
    y = _text(d, brand, headline, M, 216 if (tag or label) else 150, 860, 200, 62, 36, pal["text"], "bold", 1.1)
    rows = [i for i in (items or []) if str(i).strip()][:6] or [headline]
    row_h = min(110, int(520 / len(rows)))
    for k, row in enumerate(rows):
        cy = y + 50 + row_h * k + row_h // 2
        _number(d, brand, pal, k + 1, M + 34, cy, 34)
        f, lines, s = _fit(d, brand, "regular", row, 760, row_h - 12, 34, 22, 1.15, max_lines=2)
        _draw_lines(d, lines, f, s, M + 96, cy - len(lines) * s * 1.15 / 2, pal["text"], 1.15)
    if subtext:
        _text(d, brand, subtext, M, min(880, y + 70 + row_h * len(rows)), 860, 60, 28, 20, pal["body"], "regular")
    _footer(img, brand, pal, _handle(brand), page)


def _stats(img, brand, headline, items=None, tag="", subtext="", page="", **_):
    """Ground results: tag, headline, up to three stat cards ("1,460 | clicks from Google Ads"), a footnote."""
    pal, d = _ground(img, brand)
    _tags(d, brand, pal, M, 96, tag)
    _text(d, brand, headline, M, 216 if tag else 150, 860, 170, 62, 36, pal["text"], "bold", 1.1)
    rows = [_split(i) for i in (items or []) if str(i).strip()][:3] or [(headline, "")]
    n = len(rows)
    gap = 22
    cw = (1080 - 2 * M - gap * (n - 1)) // n
    top, ch = 470, 236
    night = brand["colors"]["primary"]
    for k, (num, desc) in enumerate(rows):
        x0 = M + k * (cw + gap)
        fill = pal["accent"] if k == 1 else night
        fg = _readable(fill)
        d.rounded_rectangle((x0, top, x0 + cw, top + ch), radius=24, fill=fill)
        f, lines, s = _fit(d, brand, "heavy", num, cw - 50, 80, 66, 30, 1.0, max_lines=1)
        d.text((x0 + 26, top + 26), lines[0] if lines else num, font=f, fill=fg)
        _text(d, brand, desc, x0 + 26, top + 40 + int(s * 1.05), cw - 50, ch - 70 - s, 28, 18, fg, "medium", 1.15)
    if subtext:
        dy = top + ch + 46
        d.ellipse((M, dy + 8, M + 16, dy + 24), fill=pal["accent2"])
        _text(d, brand, subtext, M + 30, dy, 820, 70, 26, 18, pal["body"], "regular")
    _footer(img, brand, pal, _site(brand) or _handle(brand), page)


def _grid(img, brand, headline, items=None, tag="", page="", **_):
    """Ground grid: headline and up to four white cards ("Title | short text"), each with a line icon."""
    pal, d = _ground(img, brand)
    _tags(d, brand, pal, M, 80, tag)
    y = _text(d, brand, headline, M, 160 if tag else 110, 860, 150, 58, 34, pal["text"], "bold", 1.08)
    rows = [_split(i) for i in (items or []) if str(i).strip()][:4] or [(headline, "")]
    cols = 2 if len(rows) > 1 else 1
    nrows = (len(rows) + 1) // 2 if cols == 2 else 1
    gap = 24
    top = y + 34
    cw = (1080 - 2 * M - gap * (cols - 1)) // cols
    ch = min(360, (930 - top - gap * (nrows - 1)) // nrows)
    for k, (title, body) in enumerate(rows):
        x0 = M + (k % cols) * (cw + gap)
        y0 = top + (k // cols) * (ch + gap)
        d.rounded_rectangle((x0, y0, x0 + cw, y0 + ch), radius=26, fill=pal["panel"])
        _icon(d, pick_icon(title + " " + body, k), x0 + 66, y0 + 66, 32, pal)
        ty = _text(d, brand, title, x0 + 34, y0 + 120, cw - 68, 90, 36, 24, pal["text"], "bold", 1.08)
        _text(d, brand, body, x0 + 34, ty + 10, cw - 68, y0 + ch - ty - 26, 26, 18, pal["body"], "regular", 1.3)
    _footer(img, brand, pal, _site(brand) or _handle(brand), page)


def _cta(img, brand, headline, subtext="", cta="", page="", **_):
    """Accent call to action: big headline, a line of text and a white button."""
    pal = _palette(brand, "accent")
    img.paste(pal["bg"], (0, 0, img.width, img.height))
    d = ImageDraw.Draw(img)
    font, lines, size = _fit(d, brand, "bold", headline, 860, 230, 70, 40, 1.08)
    y = int(440 - len(lines) * size * 1.08 / 2)
    y = _draw_lines(d, lines, font, size, M, y, pal["text"], 1.08)
    if subtext:
        y = _text(d, brand, subtext, M, y + 18, 760, 130, 30, 22, _mix(pal["text"], pal["bg"], 0.15), "regular", 1.35)
    button = cta or "Book a free 30-minute call"
    bf = _font(brand, "bold", 30)
    bw = d.textlength(button, font=bf) + 70
    d.rounded_rectangle((M, y + 36, M + bw, y + 116), radius=40, fill=pal["text"])
    d.text((M + 35, y + 56), button, font=bf, fill=pal["bg"] if _is_dark(pal["bg"]) else brand["colors"]["primary"])
    pal_footer = {**pal, "dark": _is_dark(pal["bg"]), "body": _mix(pal["text"], pal["bg"], 0.15)}
    _footer(img, brand, pal_footer, _site(brand) or _handle(brand))


# ---------- photo layouts ----------

def _photo_img(brand: dict, photo: str) -> Image.Image | None:
    if not photo:
        return None
    p = Path(photo)
    if not p.is_absolute():
        p = Path(brand.get("photos_dir") or "") / photo
    try:
        return Image.open(p) if p.is_file() else None
    except OSError:
        return None


def _photo_or_placeholder(img, brand, box, photo, radius=0) -> None:
    pic = _photo_img(brand, photo)
    if pic:
        _paste_cover(img, pic, box, radius)
        return
    d = ImageDraw.Draw(img)
    c = brand["colors"]
    d.rounded_rectangle(box, radius=radius or 0, fill=_mix(c["primary"], c["accent"], 0.35))
    cx, cy = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
    d.rounded_rectangle((cx - 60, cy - 44, cx + 60, cy + 44), radius=12, outline="#FFFFFF", width=5)
    d.ellipse((cx - 22, cy - 22, cx + 22, cy + 22), outline="#FFFFFF", width=5)


def _photo(img, brand, headline, photo="", tag="", subtext="", cta="", page="", **_):
    """Full photo with a dark rounded panel at the bottom: tags, headline, optional line and button, footer."""
    _photo_or_placeholder(img, brand, (0, 0, img.width, img.height), photo)
    pal = _palette(brand, "night")
    d = ImageDraw.Draw(img)
    lines_h = 0
    font, lines, size = _fit(d, brand, "bold", headline, 820, 150, 60, 38, 1.08)
    lines_h = len(lines) * int(size * 1.08)
    h = 60 + (76 if tag else 0) + lines_h + (60 if subtext else 0) + (100 if cta else 0) + 150
    top = 1032 - h
    d.rounded_rectangle((48, top, 1032, 1032), radius=34, fill=pal["bg"])
    d.ellipse((892, top - 40, 972, top + 40), fill=pal["accent2"])
    y = top + 54
    if tag:
        _tags(d, brand, pal, M, y, tag)
        y += 80
    y = _draw_lines(d, lines, font, size, M, y, pal["text"], 1.08)
    if subtext:
        y = _text(d, brand, subtext, M, y + 14, 800, 60, 28, 20, pal["body"], "regular") + 4
    if cta:
        bf = _font(brand, "bold", 28)
        bw = d.textlength(cta, font=bf) + 64
        d.rounded_rectangle((M, y + 22, M + bw, y + 96), radius=37, fill=pal["accent"])
        d.text((M + 32, y + 40), cta, font=bf, fill=_readable(pal["accent"]))
    d2 = ImageDraw.Draw(img)
    _logo(img, brand, M, 1032 - 70, True, 58)
    right = _handle(brand)
    f = _font(brand, "medium", 26)
    d2.text((1032 - 48 - d2.textlength(right, font=f), 1032 - 84), right, font=f, fill=pal["body"])


def _photo_split(img, brand, headline, photo="", tag="", items=None, subtext="", cta="", page="", **_):
    """Light page: text on the left (tag, headline, checked rows, button), the photo in a tall card on the right."""
    pal = _palette(brand, "ground")
    img.paste(_mix(pal["bg"], "#FFFFFF", 0.6), (0, 0, img.width, img.height))
    d = ImageDraw.Draw(img)
    _photo_or_placeholder(img, brand, (584, 40, 1040, 1040), photo, 40)
    d.ellipse((654, 890, 734, 970), fill=pal["accent2"])
    _tags(d, brand, pal, M, 86, tag, size=24)
    y = _text(d, brand, headline, M, 176 if tag else 120, 460, 220, 58, 34, pal["text"], "bold", 1.06)
    rows = [i for i in (items or []) if str(i).strip()][:4]
    y += 28
    for row in rows:
        _check_dot(d, pal, M + 22, y + 22, 22)
        f, lines, s = _fit(d, brand, "regular", row, 390, 80, 28, 20, 1.2, max_lines=2)
        _draw_lines(d, lines, f, s, M + 66, y + 4, pal["text"], 1.2)
        y += max(64, int(len(lines) * s * 1.2) + 28)
    if subtext and not rows:
        _text(d, brand, subtext, M, y, 440, 200, 30, 22, pal["body"], "regular", 1.35)
    if cta:
        bf = _font(brand, "bold", 26)
        bw = d.textlength(cta, font=bf) + 60
        d.rounded_rectangle((M, 836, M + bw, 914), radius=39, fill=pal["accent"])
        d.text((M + 30, 857), cta, font=bf, fill=_readable(pal["accent"]))
    _logo(img, brand, M, 985, False, 58)


def _photo_top(img, brand, headline, photo="", tag="", subtext="", items=None, page="", **_):
    """Light page: the photo across the top, headline below, then body text or a numbered list."""
    pal = _palette(brand, "ground")
    img.paste("#FFFFFF", (0, 0, img.width, img.height))
    d = ImageDraw.Draw(img)
    _photo_or_placeholder(img, brand, (0, 0, img.width, 520), photo)
    d.ellipse((1080 - 196, 480, 1080 - 116, 560), fill=pal["accent2"])
    if tag:
        _tag(d, brand, {**pal, "tag_bg": "#FFFFFF"}, 76, 76, tag, size=26)
    y = _text(d, brand, headline, M, 600, 880, 150, 60, 36, pal["text"], "bold", 1.08)
    rows = [i for i in (items or []) if str(i).strip()][:3]
    if rows:
        row_h = min(90, (920 - y - 20) // len(rows))
        for k, row in enumerate(rows):
            cy = y + 20 + row_h * k + row_h // 2
            _number(d, brand, pal, k + 1, M + 30, cy, 30)
            f, lines, s = _fit(d, brand, "regular", row, 780, row_h - 10, 30, 20, 1.15, max_lines=2)
            _draw_lines(d, lines, f, s, M + 84, cy - len(lines) * s * 1.15 / 2, pal["text"], 1.15)
    elif subtext:
        _text(d, brand, subtext, M, y + 14, 860, 140, 30, 22, pal["body"], "regular", 1.35)
    _footer(img, brand, {**pal, "bg": "#FFFFFF"}, _site(brand) or _handle(brand), page)


_RENDER = {"cover": _cover, "question": _question, "stat": _stat, "myth": _myth, "quote": _quote,
           "step": _step, "point": _point, "checklist": _checklist, "list": _list, "stats": _stats, "grid": _grid,
           "cta": _cta, "photo": _photo, "photo_split": _photo_split, "photo_top": _photo_top}
PHOTO_LAYOUTS = ["photo", "photo_split", "photo_top"]
# which fields each layout uses, with the editor's label for each
LAYOUT_FIELDS = {
    "cover": {"tag": "Small tag (e.g. Swipe for 5 fixes \u2192)", "headline": "Headline", "highlight": "Line to fill"},
    "question": {"tag": "Tag", "headline": "Headline", "highlight": "Words on the pill", "subtext": "Line under it"},
    "stat": {"tag": "Tag (where the number is from)", "label": "Big number", "headline": "What it means",
             "subtext": "Source"},
    "myth": {"tag": "Tag", "subtext": "Myth (struck through)", "headline": "Fact"},
    "quote": {"headline": "Quote", "label": "Who said it"},
    "step": {"headline": "Step", "subtext": "Short explanation", "label": "Number (automatic in carousels)",
             "icon": "Icon"},
    "point": {"tag": "Tag", "headline": "Headline", "subtext": "Short explanation"},
    "checklist": {"tag": "Tag", "headline": "Headline", "items": "Checked rows", "subtext": "Footnote"},
    "list": {"tag": "Tag", "headline": "Headline", "items": "Numbered rows", "subtext": "Footnote"},
    "stats": {"tag": "Tag", "headline": "Headline", "items": "Stat cards (number | what it is)", "subtext": "Source"},
    "grid": {"tag": "Tag", "headline": "Headline", "items": "Cards (title | short text)"},
    "cta": {"headline": "Headline", "subtext": "Line of text", "cta": "Button text"},
    "photo": {"photo": "Photo", "tag": "Tags (two: separate with a comma)", "headline": "Headline",
              "subtext": "Line of text", "cta": "Button text"},
    "photo_split": {"photo": "Photo", "tag": "Tag", "headline": "Headline", "items": "Checked rows",
                    "cta": "Button text"},
    "photo_top": {"photo": "Photo", "tag": "Tag", "headline": "Headline", "subtext": "Line of text",
                  "items": "Numbered rows (instead of the line)"},
}
# names used before this design system (old drafts keep working)
_ALIASES = {"card": "point", "banner": "question", "tip": "step"}


# ---------- layouts learned from the person's own designs (templates.py) ----------

MY_PREFIX = "my:"
_ROLE_COLORS = {"background": "primary", "accent": "accent", "accent2": "accent2", "text": "text_on_primary", "card": "card",
                "card_text": "text_on_card", "muted": "muted"}


def _tcolor(brand: dict, value: str | None):
    """A template color (brand role, 'white', hex or 'none') as an RGB hex, or None for no color."""
    if not value or value == "none":
        return None
    if value == "white":
        return "#FFFFFF"
    if value in _ROLE_COLORS:
        return brand["colors"][_ROLE_COLORS[value]]
    return value if value.startswith("#") else None


def _tfont_kind(e: dict) -> str:
    if e.get("font") == "condensed":
        return "condensed"
    if e.get("font") == "heading":
        return "heavy" if e.get("weight") == "heavy" else "bold"
    return "medium" if e.get("weight") in ("medium", "bold", "heavy") else "regular"


def _tshape(d: ImageDraw.ImageDraw, e: dict, box: tuple, brand: dict) -> None:
    fill, outline = _tcolor(brand, e.get("fill")), _tcolor(brand, e.get("outline"))
    if not (fill or outline) or e.get("shape", "none") == "none":
        return
    x0, y0, x1, y1 = box
    width = max(2, int(min(x1 - x0, y1 - y0) * 0.06)) if outline else 0
    shape = e["shape"]
    if shape == "circle":
        d.ellipse(box, fill=fill, outline=outline, width=width)
    elif shape in ("rounded", "pill"):
        r = (y1 - y0) / 2 if shape == "pill" else min(x1 - x0, y1 - y0) * 0.14
        d.rounded_rectangle(box, radius=max(1, int(r)), fill=fill, outline=outline, width=width)
    else:
        d.rectangle(box, fill=fill, outline=outline, width=width)


def _tpaste(img: Image.Image, src: Image.Image, box: tuple, align: str = "center", cover: bool = False) -> None:
    x0, y0, x1, y1 = box
    bw, bh = max(1, x1 - x0), max(1, y1 - y0)
    src = src.convert("RGBA")
    if cover:
        scale = max(bw / src.width, bh / src.height)
        src = src.resize((max(1, int(src.width * scale + 0.5)), max(1, int(src.height * scale + 0.5))))
        left, top = (src.width - bw) // 2, (src.height - bh) // 2
        src = src.crop((left, top, left + bw, top + bh))
    else:
        src.thumbnail((bw, bh))
    px = x0 if align == "left" else (x1 - src.width if align == "right" else x0 + (bw - src.width) // 2)
    img.paste(src, (px, y0 + (bh - src.height) // 2), src)


def _ttext(d, brand, e, box, text, mask_highlight="", scale_w=1080):
    """Fit text into the element's box with its font, alignment and colors."""
    x0, y0, x1, y1 = box
    pad = int((x1 - x0) * 0.08) if e.get("shape", "none") != "none" and _tcolor(brand, e.get("fill")) else 0
    bw, bh = max(10, x1 - x0 - 2 * pad), max(10, y1 - y0 - (pad // 2) * 2)
    if e.get("uppercase"):
        text = text.upper()
    start = max(14, int((e.get("size") or 0.05) * scale_w))
    kind = _tfont_kind(e)
    spacing = 1.0 if kind == "condensed" else 1.12
    font, lines, size = _fit(d, brand, kind, text, bw, bh, start, min(14, start), spacing)
    color = _tcolor(brand, e.get("text_color")) or brand["colors"]["text_on_primary"]
    total = len(lines) * int(size * spacing)
    va = e.get("valign", "top")
    ty = y0 + (bh - total) // 2 + pad // 2 if va == "middle" else (y1 - total - pad // 2 if va == "bottom" else y0 + pad // 2)
    align = e.get("align", "left")
    hl = _tcolor(brand, e.get("highlight_color"))
    mask = highlight_mask(text, mask_highlight) if (mask_highlight and hl) else None
    for line_i, line in enumerate(lines):
        lw = d.textlength(line, font=font)
        lx = x0 + pad + ((bw - lw) / 2 if align == "center" else (bw - lw if align == "right" else 0))
        before = sum(len(ln.split()) for ln in lines[:line_i])
        _draw_lines(d, [line], font, size, lx, ty, color, spacing, mask=mask[before:] if mask else None, hl_fill=hl)
        ty += int(size * spacing)


def _tlist(d, brand, e, box, items, scale_w=1080):
    x0, y0, x1, y1 = box
    items = [i for i in items if str(i).strip()][:8]
    if not items:
        return
    row_h = (y1 - y0) / len(items)
    marker = e.get("marker", "number")
    accent = _tcolor(brand, e.get("highlight_color")) or brand["colors"]["accent"]
    color = _tcolor(brand, e.get("text_color")) or brand["colors"]["text_on_primary"]
    m = int(min(row_h * 0.62, (x1 - x0) * 0.12)) if marker != "none" else 0
    gap = int(m * 0.45)
    tx0 = x0 + m + gap
    kind = _tfont_kind(e)
    start = max(14, min(int((e.get("size") or 0.035) * scale_w), int(row_h * 0.55)))
    # one font size for every row: the size at which the longest row fits
    longest = max(items, key=len)
    font, _, size = _fit(d, brand, kind, longest, x1 - tx0, int(row_h * 0.9), start, 14, 1.1, max_lines=2)
    for i, item in enumerate(items):
        ry = y0 + i * row_h
        cy = ry + row_h / 2
        if marker != "none":
            mb = (x0, int(cy - m / 2), x0 + m, int(cy + m / 2))
            if marker == "bullet":
                r = m * 0.22
                d.ellipse((mb[0] + m / 2 - r, cy - r, mb[0] + m / 2 + r, cy + r), fill=accent)
            elif marker == "check":
                d.line([(mb[0] + m * 0.15, cy), (mb[0] + m * 0.42, cy + m * 0.28), (mb[0] + m * 0.9, cy - m * 0.32)],
                       fill=accent, width=max(3, int(m * 0.13)))
            else:
                d.rounded_rectangle(mb, radius=int(m * 0.22), fill=accent)
                nf = _font(brand, "heavy", int(m * 0.5))
                num = f"{i + 1:02d}"
                d.text((mb[0] + (m - d.textlength(num, font=nf)) / 2, cy - m * 0.3), num, font=nf,
                       fill=_readable(accent))
        lines = _wrap(d, item, font, x1 - tx0)[:2]
        lh = int(size * 1.1)
        ty = cy - len(lines) * lh / 2
        for line in lines:
            d.text((tx0, ty), line, font=font, fill=color)
            ty += lh


def _readable(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#0F172A" if (0.299 * r + 0.587 * g + 0.114 * b) > 160 else "#FFFFFF"


def template_size(tpl: dict) -> tuple[int, int]:
    aspect = max(0.5, min(2.0, float(tpl.get("aspect") or 1)))
    return (1080, int(round(1080 / aspect)))


def render_template(tpl: dict, content: dict, brand: dict, assets_dir: Path | None = None,
                    original_text: bool = False) -> Image.Image:
    """Draw a learned layout with new content: {headline, highlight, subtext, label, cta, items, page}.
    original_text=True draws the sample's own words instead (to compare the template with the original)."""
    w, h = template_size(tpl)
    img = Image.new("RGB", (w, h), _tcolor(brand, tpl.get("background")) or brand["colors"]["primary"])
    if tpl.get("background") == "background":
        _background(img, brand)
    d = ImageDraw.Draw(img)
    brand_text = {"brand_name": brand.get("name", ""), "handle": ("@" + brand["handle"].lstrip("@"))
                  if brand.get("handle") else "", "website": brand.get("website", "")}
    for e in tpl.get("elements", []):
        box = (int(e["x"] * w), int(e["y"] * h), int((e["x"] + e["w"]) * w), int((e["y"] + e["h"]) * h))
        kind = e.get("kind")
        if kind == "shape":
            _tshape(d, e, box, brand)
        elif kind == "image":
            src = Path(assets_dir or ".") / e.get("src", "")
            if e.get("src") and src.is_file():
                _tpaste(img, Image.open(src), box, cover=True)
        elif kind == "logo":
            logo = brand.get("logo_path")
            if logo and Path(logo).is_file():
                _tpaste(img, Image.open(logo), box, e.get("align", "left"))
            else:
                _ttext(d, brand, {**e, "font": "heading", "weight": "heavy", "shape": "none"}, box,
                       brand.get("name", ""), scale_w=w)
        elif kind == "list":
            items = e.get("items") if original_text else (content.get("items") or [])
            if items:
                _tshape(d, e, box, brand)
                _tlist(d, brand, e, box, items, w)
        elif kind == "text":
            role = e.get("role", "static")
            if original_text or role == "static":
                text = e.get("text", "")
            elif role in brand_text:
                text = brand_text[role] or (e.get("text", "") if role == "brand_name" else "")
            elif role == "page":
                text = content.get("page", "")
            else:
                text = content.get(role, "")
            if not str(text).strip():
                continue  # a field this post doesn't use: leave out its text and its pill/box
            _tshape(d, e, box, brand)
            _ttext(d, brand, e, box, str(text), "" if original_text else content.get("highlight", "")
                   if role == "headline" else "", w)
    return img


def my_layouts(brand: dict) -> dict:
    """{layout id: template} for the layouts learned from this person's designs."""
    return {MY_PREFIX + t["id"]: t for t in brand.get("templates") or []}


def all_layouts(brand: dict | None = None) -> list[str]:
    return list(my_layouts(brand or {})) + LAYOUTS


LAYOUT_NAMES = {"cover": "Cover (pill headline)", "question": "Statement / question", "stat": "Big number",
                "myth": "Myth vs fact", "quote": "Quote", "step": "Numbered step", "point": "Point",
                "checklist": "Checklist", "list": "Numbered list", "stats": "Three stats", "grid": "Four cards",
                "cta": "Call to action", "photo": "Photo with text panel", "photo_split": "Photo beside text",
                "photo_top": "Photo on top"}


def layout_label(brand: dict | None, layout: str) -> str:
    t = my_layouts(brand or {}).get(layout)
    return f"★ {t['name']}" if t else LAYOUT_NAMES.get(layout, layout.replace("_", " ").capitalize())


def make_post_graphic(headline: str, subtext: str = "", platform: str = "linkedin", style: str | None = None,
                      filename: str | None = None, layout: str | None = None, label: str = "",
                      items: list[str] | None = None, page: str = "", highlight: str = "",
                      out_dir: Path | None = None, brand: dict | None = None, cta: str = "", tag: str = "",
                      photo: str = "", icon: str = "") -> Path:
    """Render a post image in one of the brand layouts and return its path (in data/exports/).
    `highlight`: words of the headline to draw in the highlight color (gold; white on the gold cover headline)."""
    brand = brand or load_brand()
    layout = layout or _OLD_STYLES.get(style or "", None) or ("list" if items else "question")
    layout = _ALIASES.get(layout, layout)
    mine = my_layouts(brand)
    if layout in mine:
        img = render_template(mine[layout], {"headline": headline, "highlight": highlight, "subtext": subtext,
                                             "label": label, "cta": cta, "items": items or [], "page": page},
                              brand, brand.get("templates_dir"))
    elif layout in _RENDER:
        img = Image.new("RGB", SIZES.get(platform, SIZE), brand["colors"]["primary"])
        _RENDER[layout](img, brand, headline=headline, subtext=subtext, label=label, items=items, page=page,
                        highlight=highlight, cta=cta, tag=tag, photo=photo, icon=icon)
    else:
        raise ValueError(f"layout must be one of {all_layouts(brand)}")
    out_dir = Path(out_dir or EXPORT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not filename:
        slug = re.sub(r"[^a-z0-9]+", "-", headline.lower()).strip("-")[:40]
        filename = f"{datetime.now():%Y%m%d-%H%M%S-%f}-{layout.replace(':', '-')}-{slug}.png"
    out = out_dir / filename
    img.save(out)
    return out


# ---------- carousels ----------
# A carousel plan is {"layout": "carousel", "title": "...", "slides": [slide, ...]} where each slide is a normal
# single-image plan (layout, headline, label, items, subtext, highlight). Typical order: cover, 3-5 tip (or list,
# stat, quote...) slides, then a cta slide. Page numbers are added automatically.

CAROUSEL_MIN, CAROUSEL_MAX = 2, 10
_SLIDE_KEYS = ("layout", "headline", "subtext", "label", "items", "highlight", "cta", "tag", "photo", "icon")


def is_carousel(spec: dict | None) -> bool:
    return bool(spec) and spec.get("layout") == "carousel"


def clean_slides(slides: list[dict], brand: dict | None = None) -> list[dict]:
    """Keep only known keys and valid layouts; raise ValueError when the carousel can't be drawn."""
    out = []
    valid = all_layouts(brand)
    for i, s in enumerate(slides or [], start=1):
        s = {k: s.get(k) for k in _SLIDE_KEYS if s.get(k) not in (None, "", [])}
        if s.get("layout") in _ALIASES:
            s["layout"] = _ALIASES[s["layout"]]
        if s.get("layout") not in valid:
            raise ValueError(f"Slide {i}: layout must be one of {', '.join(valid)}.")
        if not str(s.get("headline", "")).strip():
            raise ValueError(f"Slide {i} needs a headline.")
        if s["layout"] in ("list", "checklist", "stats", "grid") and not s.get("items"):
            raise ValueError(f"Slide {i} uses the {s['layout']} layout and needs items.")
        out.append(s)
    if not CAROUSEL_MIN <= len(out) <= CAROUSEL_MAX:
        raise ValueError(f"A carousel needs {CAROUSEL_MIN} to {CAROUSEL_MAX} slides.")
    return out


def make_carousel(slides: list[dict], platform: str = "linkedin", out_dir: Path | None = None,
                  brand: dict | None = None) -> list[Path]:
    """Render every slide (pages 01, 02, ...) and return the image paths in order."""
    slides = clean_slides(slides, brand)
    stamp = f"{datetime.now():%Y%m%d-%H%M%S-%f}"
    return [make_post_graphic(platform=platform, page=f"{i}/{len(slides)}", filename=f"{stamp}-carousel-{i:02d}.png",
                              out_dir=out_dir, brand=brand, **s)
            for i, s in enumerate(slides, start=1)]


def make_pdf(images: list[Path], filename: str | None = None, out_dir: Path | None = None) -> Path:
    """Combine slide images into one PDF (LinkedIn shows it as a swipeable document post)."""
    pages = [Image.open(p).convert("RGB") for p in images]
    if not pages:
        raise ValueError("No slides to put in the PDF.")
    out_dir = Path(out_dir or EXPORT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / (filename or f"{datetime.now():%Y%m%d-%H%M%S}-carousel.pdf")
    pages[0].save(out, "PDF", save_all=True, append_images=pages[1:], resolution=150)
    return out
