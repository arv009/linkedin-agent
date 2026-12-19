"""Make on-brand post images locally with Pillow, in the style of the brand's Canva designs.

Four layouts (see "layouts" in brand.json):
  cover     carousel cover: huge accent-color headline, page number, half-circle with an arrow
  list      numbered list: label tag, headline, 3-5 numbered rows, chevrons
  question  condensed uppercase headline with an underline
  card      email-style white card with headline, body and a notification pill
  stat      headline over a giant gold number/word with a small spaced-out word across it
  banner    big uppercase headline; highlighted words sit on a gold bar; gold triangle stacks
  quote     quote in an open gold frame, author underneath
  tip       carousel inner slide: gold background, navy body text, page circle, checker pattern
  cta       closing slide: gold uppercase call to action on navy, page circle, checker pattern

Headline words can be highlighted (all layouts except card and tip). Colors, fonts, logo, handle and website come from brand.json. Fonts are bundled in assets/fonts
so images look the same on Streamlit Cloud. assets/logo.png is the white logo used on the navy
background (assets/logo_dark.png is the navy version, for light backgrounds).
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
LAYOUTS = ["cover", "list", "question", "card", "stat", "banner", "quote", "tip", "cta"]
_OLD_STYLES = {"bold": "question", "light": "card", "accent": "cover"}  # earlier style names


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
            d.text((lx, y), line, font=font, fill=fill)
        else:
            for j, word in enumerate(words):
                before = " ".join(words[:j]) + (" " if j else "")
                d.text((lx + d.textlength(before, font=font), y), word, font=font,
                       fill=hl_fill if flags[j] else fill)
        k += len(words)
        y += int(size * spacing)
    return y


# ---------- brand pieces ----------

def _background(img: Image.Image, brand: dict) -> None:
    """Optional background template (the person's own branded backdrop), cropped to fill the square."""
    path = brand.get("background_path")
    if not path or not Path(path).is_file():
        return
    try:
        bg = Image.open(path).convert("RGB")
    except OSError:
        return
    w, h = img.size
    scale = max(w / bg.width, h / bg.height)
    bg = bg.resize((int(bg.width * scale + 0.5), int(bg.height * scale + 0.5)))
    left, top = (bg.width - w) // 2, (bg.height - h) // 2
    img.paste(bg.crop((left, top, left + w, top + h)))


def _logo(img: Image.Image, brand: dict, cx: int | None, x: int, y: int, scale: float = 1.0) -> None:
    """Brand logo at (x, y), or centered on cx. Uses assets/logo.png when it exists."""
    d = ImageDraw.Draw(img)
    logo_file = ROOT / brand.get("logo_path", "") if brand.get("logo_path") else None
    if logo_file and logo_file.is_file():
        logo = Image.open(logo_file).convert("RGBA")
        logo.thumbnail((int(300 * scale), int(110 * scale)))  # ~28% of the width, like the Canva designs
        lx = cx - logo.width // 2 if cx is not None else x
        img.paste(logo, (lx, y), logo)
        return
    c = brand["colors"]
    top, bottom = (list(brand.get("logo_text") or []) + [brand["name"].upper(), ""])[:2]
    f = _font(brand, "heavy", int(30 * scale))
    sf = _font(brand, "medium", int(18 * scale))
    tw = max(d.textlength(top, font=f), d.textlength(bottom, font=sf) if bottom else 0)
    cursor = brand.get("logo_icon") == "cursor"  # the Arvin Marketing Pro mark; other brands get text only
    icon_w = int(44 * scale) if cursor else 0
    total = icon_w + tw
    lx = int(cx - total / 2) if cx is not None else x
    if cursor:
        s = scale
        ax, ay = lx + 6 * s, y + 18 * s
        d.polygon([(ax, ay), (ax + 30 * s, ay + 12 * s), (ax + 17 * s, ay + 17 * s), (ax + 25 * s, ay + 34 * s),
                   (ax + 18 * s, ay + 37 * s), (ax + 10 * s, ay + 20 * s), (ax + 2 * s, ay + 30 * s)],
                  fill=c["text_on_primary"])
        for dx, dy, ex, ey in [(-2, -6, -2, -14), (6, -6, 10, -13), (-8, 0, -15, -3)]:
            d.line([(ax + dx * s, ay + dy * s), (ax + ex * s, ay + ey * s)], fill=c["text_on_primary"],
                   width=max(2, int(3 * s)))
    d.text((lx + icon_w, y), top, font=f, fill=c["text_on_primary"])
    if bottom:
        d.text((lx + icon_w, y + int(36 * scale)), bottom, font=sf, fill=c["text_on_primary"])


def _footer(img: Image.Image, brand: dict) -> None:
    """Social icons + handle and website, bottom right (as on the brand's designs)."""
    d = ImageDraw.Draw(img)
    c = brand["colors"]
    w, h = img.size
    f = _font(brand, "medium", 30)
    small = _font(brand, "regular", 24)
    handle, site = brand.get("handle", ""), brand.get("website", "")
    right = w - 60
    hx = right - d.textlength(handle, font=f)
    y = h - 112
    d.text((hx, y), handle, font=f, fill=c["text_on_primary"])
    for i, letter in enumerate(["in", "ig", "f"]):  # three small round icons left of the handle
        r = 17
        cxp = hx - 26 - i * 42
        d.ellipse([cxp - r, y + 21 - r, cxp + r, y + 21 + r], fill=c["text_on_primary"])
        lf = _font(brand, "bold", 16)
        d.text((cxp - d.textlength(letter, font=lf) / 2, y + 11), letter, font=lf, fill=c["primary"])
    d.text((right - d.textlength(site, font=small), y + 44), site, font=small, fill=c["text_on_primary"])


# ---------- layouts ----------

def _cover(img, brand, headline, page, highlight="", **_):
    d = ImageDraw.Draw(img)
    c = brand["colors"]
    w, h = img.size
    # gold half-circle on the right with a navy arrow
    r = w
    cx = w + r - int(w * 0.17)  # left edge of the circle at ~83% of the width
    d.ellipse([cx - r, h // 2 - r, cx + r, h // 2 + r], fill=c["accent"])
    ax, ay = w - 92, h // 2
    d.line([(ax - 18, ay - 34), (ax + 14, ay), (ax - 18, ay + 34)], fill=c["primary"], width=20, joint="curve")
    _logo(img, brand, None, 100, 100)
    pf = _font(brand, "bold", 30)
    d.text((w - 230, 100), page, font=pf, fill=c["text_on_primary"])
    font, lines, size = _fit(d, brand, "heavy", headline.upper(), int(w * 0.70), int(h * 0.56), 150, 60, 1.0)
    block_h = len(lines) * size
    _draw_lines(d, lines, font, size, 100, max(250, (h - block_h) // 2 + 30), c["accent"], 1.0,
               mask=highlight_mask(headline, highlight), hl_fill=c["text_on_primary"])  # gold headline: highlight in white


def _list(img, brand, headline, label, items, highlight="", **_):
    d = ImageDraw.Draw(img)
    c = brand["colors"]
    w, h = img.size
    pad = 82
    # chevrons, bottom right
    for off in (0, 150):
        d.line([(w - 380 + off, h + 20), (w - 130 + off, h - 230), (w + 120 + off, h + 20)],
               fill=c["accent"], width=48)
    _logo(img, brand, w // 2, 0, 52, 0.9)
    y = 190
    if label:
        lf = _font(brand, "bold", 34)
        tw = d.textlength(label.upper(), font=lf)
        d.rectangle([pad, y, pad + tw + 28, y + 52], fill=c["accent"])
        d.text((pad + 14, y + 4), label.upper(), font=lf, fill=c["primary"])
        y += 70
    font, lines, size = _fit(d, brand, "heavy", headline, w - 2 * pad, 250, 100, 52, 1.08, max_lines=2)
    y = _draw_lines(d, lines, font, size, pad, y, c["text_on_primary"], 1.08,
                   mask=highlight_mask(headline, highlight), hl_fill=c["accent"]) + 26
    items = (items or [])[:5]
    if not items:
        return
    row_h = min(110, int((h - y - 40) / len(items)) - 16)
    tile_w = int(row_h * 1.25)
    box_right = int(w * 0.86)
    nf = _font(brand, "heavy", int(row_h * 0.62))
    for i, item in enumerate(items):
        top = y + i * (row_h + 16)
        d.rounded_rectangle([pad, top, box_right, top + row_h], radius=8, outline="#C9CED8", width=2,
                            fill=c["primary"])
        d.rounded_rectangle([pad, top, pad + tile_w, top + row_h], radius=8, fill=c["accent"])
        num = f"{i + 1:02d}"
        d.text((pad + (tile_w - d.textlength(num, font=nf)) / 2, top + row_h * 0.12), num, font=nf, fill=c["primary"])
        tf, tl, ts = _fit(d, brand, "medium", item, box_right - pad - tile_w - 44, row_h - 16, 42, 24, 1.15, 2)
        ty = top + (row_h - len(tl) * ts * 1.15) / 2
        _draw_lines(d, tl, tf, ts, pad + tile_w + 24, ty, c["text_on_primary"], 1.15)


def _question(img, brand, headline, highlight="", **_):
    d = ImageDraw.Draw(img)
    c = brand["colors"]
    w, h = img.size
    pad = 70
    _logo(img, brand, w // 2, 0, 60, 1.0)
    font, lines, size = _fit(d, brand, "condensed", headline.upper(), w - 2 * pad, int(h * 0.58), 190, 80, 0.98)
    block_h = len(lines) * size * 0.98
    y = (h - block_h) / 2 + 40
    end = _draw_lines(d, lines, font, size, pad, y, c["text_on_primary"], 0.98, "center", w - 2 * pad,
                     mask=highlight_mask(headline, highlight), hl_fill=c["accent"])
    last_top = end - int(size * 0.98)
    bottom = d.textbbox((0, last_top), lines[-1], font=font)[3]  # real bottom of the last line's letters
    d.line([(w / 2 - 130, bottom + 28), (w / 2 + 130, bottom + 28)], fill=c["text_on_primary"], width=7)


def _card(img, brand, headline, subtext, label, **_):
    d = ImageDraw.Draw(img)
    c = brand["colors"]
    w, h = img.size
    _logo(img, brand, w // 2, 0, 46, 1.0)
    footer = brand.get("show_footer", False)
    x0, y0, x1, y1 = 108, 185, w - 108, (h - 165 if footer else h - 105)  # more room when there's no footer
    d.rounded_rectangle([x0, y0, x1, y1], radius=34, fill=c["card"])
    lf = _font(brand, "regular", 34)
    d.text((x0 + 70, y0 + 70), "To:", font=lf, fill=c["muted"])
    d.line([(x0 + 70, y0 + 135), (x1 - 70, y0 + 135)], fill="#C5CAD3", width=2)
    d.text((x0 + 70, y0 + 160), f"Subject: {label}" if label else "Subject:", font=lf, fill=c["muted"])
    d.line([(x0 + 70, y0 + 225), (x1 - 70, y0 + 225)], fill="#C5CAD3", width=2)
    inner = x1 - x0 - 140
    font, lines, size = _fit(d, brand, "bold", headline, inner, 200, 64, 36, 1.12, max_lines=3)
    y = _draw_lines(d, lines, font, size, x0 + 70, y0 + 265, c["text_on_card"], 1.12) + 14
    if subtext:
        bf, bl, bs = _fit(d, brand, "regular", subtext, inner, y1 - y - 210, 36, 24, 1.3)
        y = _draw_lines(d, bl, bf, bs, x0 + 70, y, c["text_on_card"], 1.3) + 26
    rf = _font(brand, "medium", 28)
    d.text((x0 + 70, y), "Read more >>>", font=rf, fill=c["link"])
    d.line([(x0 + 70, y + 36), (x0 + 70 + d.textlength("Read more >>>", font=rf), y + 36)], fill=c["link"], width=2)
    d.text((x0 + 70, y1 - 150), "Regards,", font=_font(brand, "regular", 32), fill=c["text_on_card"])
    d.text((x0 + 70, y1 - 105), brand["name"], font=_font(brand, "bold", 38), fill=c["text_on_card"])
    # notification pill, overlapping the card's top-right corner
    pf = _font(brand, "medium", 34)
    text = "New Email Received"
    pw = int(d.textlength(text, font=pf)) + 140
    px1, py0 = w - 40, y0 + 60
    d.rounded_rectangle([px1 - pw, py0, px1, py0 + 92], radius=46, fill=c["accent"])
    bx, by = px1 - pw + 58, py0 + 46
    d.pieslice([bx - 20, by - 24, bx + 20, by + 16], 180, 360, fill=c["text_on_primary"])
    d.rectangle([bx - 20, by - 4, bx + 20, by + 12], fill=c["text_on_primary"])
    d.ellipse([bx - 7, by + 12, bx + 7, by + 24], fill=c["text_on_primary"])
    d.ellipse([bx + 8, by - 30, bx + 22, by - 16], fill="#E53935")
    d.text((px1 - pw + 100, py0 + 20), text, font=pf, fill=c["text_on_primary"])
    if footer:  # social icons, handle and website, bottom right (off by default: brand.json show_footer)
        _footer(img, brand)


# ---------- layouts from the second reference set (canva.link/cxxf44ubfj0sbki) ----------

def _checker(d, x, y, cell, color, rows=6, flip=False):
    """Diagonal checkerboard band, like the brand's carousel slides."""
    for r in range(rows):
        for k in range(4):  # a 4-cell-wide diagonal band, every other cell filled
            col = r + k if not flip else rows - 1 - r + k
            if (r + col) % 2 == 0:
                d.rectangle([x + col * cell, y + r * cell, x + (col + 1) * cell - 1, y + (r + 1) * cell - 1],
                            fill=color)


def _page_circle(d, brand, cx, cy, ring, inner, text_fill, page):
    d.ellipse([cx - 62, cy - 62, cx + 62, cy + 62], fill=ring)
    d.ellipse([cx - 46, cy - 46, cx + 46, cy + 46], fill=inner)
    f = _font(brand, "bold", 34)
    box = d.textbbox((0, 0), page, font=f)
    d.text((cx - (box[2] - box[0]) / 2 - box[0], cy - (box[3] - box[1]) / 2 - box[1]), page, font=f, fill=text_fill)


def _triangles(d, x, y, color, n=5, size=26):
    for i in range(n):
        top = y + i * (size + 8)
        d.polygon([(x + size / 2, top), (x + size, top + size), (x, top + size)], fill=color)


def _spaced(d, text, font, cx, y, fill, tracking):
    widths = [d.textlength(ch, font=font) for ch in text]
    total = sum(widths) + tracking * (len(text) - 1)
    x = cx - total / 2
    for ch, cw in zip(text, widths):
        d.text((x, y), ch, font=font, fill=fill)
        x += cw + tracking
    return total


def _stat(img, brand, headline, label, subtext, highlight="", **_):
    """Headline, then a giant gold number or word (label) with a spaced word (subtext) across it."""
    d = ImageDraw.Draw(img)
    c = brand["colors"]
    w, h = img.size
    _logo(img, brand, w // 2, 0, 60, 1.0)
    font, lines, size = _fit(d, brand, "heavy", headline, w - 180, 250, 92, 48, 1.1, max_lines=3)
    y = _draw_lines(d, lines, font, size, 90, 210, c["text_on_primary"], 1.1, "center", w - 180,
                    mask=highlight_mask(headline, highlight), hl_fill=c["accent"])
    big = (label or "").upper() or "?"
    top = max(y + 40, 520)
    bf, _, bs = _fit(d, brand, "heavy", big, w - 200, h - top - 90, 460, 120, 1.0, max_lines=1)
    box = d.textbbox((0, 0), big, font=bf)
    bx = (w - (box[2] - box[0])) / 2 - box[0]
    d.text((bx, top - box[1]), big, font=bf, fill=c["accent"])
    bottom = top + box[3] - box[1]
    if subtext:
        sf = _font(brand, "regular", 58)
        mid = top + (bottom - top) * 0.42
        word = subtext.upper()
        total = sum(d.textlength(ch, font=sf) for ch in word) + 14 * (len(word) - 1)
        d.rectangle([w / 2 - total / 2 - 26, mid - 12, w / 2 + total / 2 + 26, mid + 78], fill=c["primary"])
        _spaced(d, word, sf, w / 2, mid, c["text_on_primary"], 14)
    d.line([(110, bottom + 30), (w - 110, bottom + 30)], fill=c["text_on_primary"], width=6)


def _banner(img, brand, headline, highlight="", **_):
    """Big uppercase headline; the highlighted words (or the middle line) sit on a gold bar in navy."""
    d = ImageDraw.Draw(img)
    c = brand["colors"]
    w, h = img.size
    pad = 110
    _triangles(d, 46, 36, c["accent"])
    _triangles(d, w - 76, h - 196, c["accent"])
    _logo(img, brand, w // 2, 0, 60, 1.0)
    text = headline.upper()
    font, lines, size = _fit(d, brand, "heavy", text, w - 2 * pad - 30, int(h * 0.6), 150, 60, 1.25, max_lines=4)
    mask = highlight_mask(headline, highlight)
    if not any(mask) and len(lines) >= 2:  # no highlight chosen: bar the middle line, like the reference
        mid = len(lines) // 2 if len(lines) > 2 else 1
        start = sum(len(l.split()) for l in lines[:mid])
        mask = [start <= i < start + len(lines[mid].split()) for i in range(len(text.split()))]
    step = int(size * 1.25)
    y = (h - len(lines) * step) / 2 + 60
    k = 0
    for line in lines:
        words = line.split()
        flags = mask[k:k + len(words)]
        xs = [pad + d.textlength(" ".join(words[:j]) + (" " if j else ""), font=font) for j in range(len(words))]
        if any(flags):
            first = flags.index(True)
            last = len(flags) - 1 - flags[::-1].index(True)
            x0 = xs[first] - 18
            x1 = xs[last] + d.textlength(words[last], font=font) + 18
            box = d.textbbox((0, y), "H", font=font)
            d.rectangle([x0, box[1] - size * 0.16, x1, box[3] + size * 0.16], fill=c["accent"])
        for j, word in enumerate(words):
            d.text((xs[j], y), word, font=font, fill=c["primary"] if flags[j] else c["text_on_primary"])
        k += len(words)
        y += step


def _quote(img, brand, headline, label, highlight="", **_):
    """The quote (headline) inside an open gold frame, with the author (label) below it."""
    d = ImageDraw.Draw(img)
    c = brand["colors"]
    w, h = img.size
    _logo(img, brand, w // 2, 0, 70, 1.0)
    x0, y0, x1, y1 = 40, 330, w - 110, 760
    d.rounded_rectangle([x0, y0, x1, y1], radius=34, outline=c["accent"], width=14)
    d.rectangle([x0 - 10, y0 + 40, x0 + 20, y1 + 10], fill=c["primary"])  # open on the left...
    d.rectangle([x0 - 10, y1 - 20, int(w * 0.52), y1 + 20], fill=c["primary"])  # ...and bottom-left
    quote = headline.strip().strip('"\u201c\u201d')
    quote = f"\u201c{quote}\u201d"
    inner = x1 - x0 - 140
    font, lines, size = _fit(d, brand, "medium", quote, inner, y1 - y0 - 190, 52, 28, 1.35)
    block = len(lines) * size * 1.35
    y = y0 + (y1 - y0 - block - (70 if label else 0)) / 2
    y = _draw_lines(d, lines, font, size, x0 + 70, y, c["text_on_primary"], 1.35, "center", inner,
                    mask=highlight_mask(quote, highlight), hl_fill=c["accent"])
    if label:
        af = _font(brand, "bold", 40)
        d.text((x0 + 70 + (inner - d.textlength(label, font=af)) / 2, y + 30), label, font=af,
               fill=c["text_on_primary"])


def _tip(img, brand, headline, label, page, **_):
    """Carousel inner slide: gold background, navy body text, page circle and a checker pattern."""
    d = ImageDraw.Draw(img)
    c = brand["colors"]
    w, h = img.size
    d.rectangle([0, 0, w, h], fill=c["accent"])
    _page_circle(d, brand, w - 120, 120, c["primary"], c["accent"], c["primary"], page)
    flip = int(re.sub(r"\D", "", page) or 0) % 2 == 0
    if flip:
        _checker(d, 70, 90, 34, c["primary"])
    else:
        _checker(d, 0, h - 220, 34, c["primary"], flip=True)
    pad, max_w = 110, int(w * 0.68)
    y_top, y_bot = 300, h - 260
    if label:
        lf, ll, ls = _fit(d, brand, "heavy", label.upper(), max_w, 200, 72, 40, 1.05, max_lines=2)
    font, lines, size = _fit(d, brand, "medium", headline, max_w, y_bot - y_top - (220 if label else 0), 64, 34, 1.3)
    block = len(lines) * size * 1.3 + ((len(ll) * ls * 1.05 + 30) if label else 0)
    y = y_top + (y_bot - y_top - block) / 2
    if label:
        y = _draw_lines(d, ll, lf, ls, pad, y, c["primary"], 1.05) + 30
    _draw_lines(d, lines, font, size, pad, y, c["primary"], 1.3)


def _cta(img, brand, headline, page, highlight="", **_):
    """Closing slide: big gold uppercase call to action on navy, page circle, checker pattern."""
    d = ImageDraw.Draw(img)
    c = brand["colors"]
    w, h = img.size
    _page_circle(d, brand, w - 120, 120, c["accent"], c["primary"], c["text_on_primary"], page)
    _checker(d, w - 250, h - 230, 34, c["accent"])
    text = headline.upper()
    font, lines, size = _fit(d, brand, "heavy", text, int(w * 0.76), int(h * 0.5), 120, 56, 1.05, max_lines=4)
    y = (h - len(lines) * size * 1.05) / 2
    _draw_lines(d, lines, font, size, 110, y, c["accent"], 1.05, mask=highlight_mask(headline, highlight),
                hl_fill=c["text_on_primary"])


_RENDER = {"cover": _cover, "list": _list, "question": _question, "card": _card,
           "stat": _stat, "banner": _banner, "quote": _quote, "tip": _tip, "cta": _cta}


# ---------- layouts learned from the person's own designs (templates.py) ----------

MY_PREFIX = "my:"
_ROLE_COLORS = {"background": "primary", "accent": "accent", "text": "text_on_primary", "card": "card",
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


def layout_label(brand: dict | None, layout: str) -> str:
    t = my_layouts(brand or {}).get(layout)
    return f"★ {t['name']}" if t else layout.capitalize()


def make_post_graphic(headline: str, subtext: str = "", platform: str = "linkedin", style: str | None = None,
                      filename: str | None = None, layout: str | None = None, label: str = "",
                      items: list[str] | None = None, page: str = "01", highlight: str = "",
                      out_dir: Path | None = None, brand: dict | None = None, cta: str = "") -> Path:
    """Render a post image in one of the brand layouts and return its path (in data/exports/).
    `highlight`: words of the headline to draw in the highlight color (gold; white on the gold cover headline)."""
    brand = brand or load_brand()
    layout = layout or _OLD_STYLES.get(style or "", None) or ("list" if items else "question")
    mine = my_layouts(brand)
    if layout in mine:
        img = render_template(mine[layout], {"headline": headline, "highlight": highlight, "subtext": subtext,
                                             "label": label, "cta": cta, "items": items or [], "page": page},
                              brand, brand.get("templates_dir"))
    elif layout in _RENDER:
        img = Image.new("RGB", SIZES.get(platform, SIZE), brand["colors"]["primary"])
        _background(img, brand)
        _RENDER[layout](img, brand, headline=headline, subtext=subtext, label=label, items=items, page=page,
                        highlight=highlight)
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
_SLIDE_KEYS = ("layout", "headline", "subtext", "label", "items", "highlight", "cta")


def is_carousel(spec: dict | None) -> bool:
    return bool(spec) and spec.get("layout") == "carousel"


def clean_slides(slides: list[dict], brand: dict | None = None) -> list[dict]:
    """Keep only known keys and valid layouts; raise ValueError when the carousel can't be drawn."""
    out = []
    valid = all_layouts(brand)
    for i, s in enumerate(slides or [], start=1):
        s = {k: s.get(k) for k in _SLIDE_KEYS if s.get(k) not in (None, "", [])}
        if s.get("layout") not in valid:
            raise ValueError(f"Slide {i}: layout must be one of {', '.join(valid)}.")
        if not str(s.get("headline", "")).strip():
            raise ValueError(f"Slide {i} needs a headline.")
        if s["layout"] == "list" and not s.get("items"):
            raise ValueError(f"Slide {i} uses the list layout and needs items.")
        if s["layout"] == "stat" and not s.get("label"):
            raise ValueError(f"Slide {i} uses the stat layout and needs a label (the big number).")
        out.append(s)
    if not CAROUSEL_MIN <= len(out) <= CAROUSEL_MAX:
        raise ValueError(f"A carousel needs {CAROUSEL_MIN} to {CAROUSEL_MAX} slides.")
    return out


def make_carousel(slides: list[dict], platform: str = "linkedin", out_dir: Path | None = None,
                  brand: dict | None = None) -> list[Path]:
    """Render every slide (pages 01, 02, ...) and return the image paths in order."""
    slides = clean_slides(slides, brand)
    stamp = f"{datetime.now():%Y%m%d-%H%M%S-%f}"
    return [make_post_graphic(platform=platform, page=f"{i:02d}", filename=f"{stamp}-carousel-{i:02d}.png",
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
