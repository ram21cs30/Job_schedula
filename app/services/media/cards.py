"""Image cards for posts.

The text on a card comes only from saved job data, never from the AI.
Cards are drawn directly with Pillow: no headless browser, so this stays
light on memory even on a small host (Render's free tier is 512 MB).
"""

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import IO

from PIL import Image, ImageDraw, ImageFont

from app.models.job import JobData

SIZES = {"square": (1080, 1080), "landscape": (1200, 630)}  # both within Instagram's 4:5 to 1.91:1 range

FONT_PATH = Path(__file__).resolve().parent.parent.parent / "assets" / "fonts" / "Inter.ttf"


def _hex(value: str) -> tuple[int, int, int]:
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


@dataclass(frozen=True)
class Theme:
    bg_from: tuple[int, int, int]
    bg_to: tuple[int, int, int]
    panel: tuple[int, int, int, int]  # RGBA
    text: tuple[int, int, int]
    muted: tuple[int, int, int]
    accent: tuple[int, int, int]


# name -> colours, kept close to the project's original CSS palette
THEMES: dict[str, Theme] = {
    "midnight": Theme(_hex("0b1220"), _hex("16233f"), (255, 255, 255, 18), _hex("f5f7fb"), _hex("a9b6cf"), _hex("4cc9f0")),
    "indigo": Theme(_hex("3a1c71"), _hex("5b3fd1"), (255, 255, 255, 31), _hex("ffffff"), _hex("d9d2ff"), _hex("ffd166")),
    "emerald": Theme(_hex("052e2b"), _hex("0f6b5c"), (255, 255, 255, 23), _hex("f2fffb"), _hex("b4e3d8"), _hex("7cffb2")),
    "sunset": Theme(_hex("7f1d1d"), _hex("d9480f"), (255, 255, 255, 31), _hex("fff8f1"), _hex("ffd9bf"), _hex("ffe066")),
    "paper": Theme(_hex("f7f5ef"), _hex("e9e4d6"), (20, 30, 60, 15), _hex("14213d"), _hex("4a5568"), _hex("d9480f")),
}  # fmt: skip
THEME_NAMES = list(THEMES)


@dataclass
class Card:
    title: str
    company: str
    location: str | None = None
    work_mode: str | None = None
    experience: str | None = None
    skills: list[str] = field(default_factory=list)
    brand: str = ""
    # roundup cards: list of (title, company) shown instead of a single role
    roles: list[tuple[str, str]] = field(default_factory=list)


def card_from_job(job: JobData, brand: str = "") -> Card:
    return Card(
        title=job.title,
        company=job.company,
        location=job.location,
        work_mode=job.work_mode,
        experience=job.experience,
        skills=job.skills[:4],
        brand=brand,
    )


def card_for_roundup(jobs: list[JobData], brand: str = "") -> Card:
    return Card(
        title=f"{len(jobs)} new openings",
        company="",
        roles=[(j.title, j.company) for j in jobs[:5]],
        brand=brand,
    )


def alt_text(card: Card) -> str:
    if card.roles:
        return f"Hiring: {len(card.roles)} job openings. " + "; ".join(f"{t} at {c}" for t, c in card.roles)
    where = f" in {card.location}" if card.location else ""
    return f"Hiring: {card.title} at {card.company}{where}"


def pick_template(recent: list[str], rng=None) -> str:
    """Choose a theme that was not used in the latest posts."""
    import random

    rng = rng or random
    fresh = [t for t in THEME_NAMES if t not in recent[:2]]
    return rng.choice(fresh or THEME_NAMES)


def facts(card: Card) -> list[str]:
    """The small meta chips (location, work mode, experience), only what was supplied."""
    return [f for f in (card.location, card.work_mode and card.work_mode.title(), card.experience) if f]


def visible_texts(card: Card) -> list[str]:
    """Every literal string a rendered card shows, in order. Lets tests check content
    without opening the PNG."""
    out = ["WE'RE HIRING", card.title]
    if card.roles:
        for title, company in card.roles:
            out += [title, company]
    else:
        out.append(card.company)
        out += facts(card)
        out += card.skills
    out.append("Details in the post")
    if card.brand:
        out.append(card.brand)
    return out


def fonts_ready() -> bool:
    try:
        ImageFont.truetype(str(FONT_PATH), 10)
        return True
    except Exception:
        return False


@lru_cache(maxsize=None)
def _font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    loaded = ImageFont.truetype(str(FONT_PATH), size)
    try:
        loaded.set_variation_by_name(weight)
    except Exception:
        pass  # a non-variable fallback font still draws, just at one weight
    return loaded


def _vertical_gradient(size: tuple[int, int], c1: tuple[int, int, int], c2: tuple[int, int, int]) -> Image.Image:
    width, height = size
    column = Image.new("RGB", (1, height))
    for y in range(height):
        t = y / max(height - 1, 1)
        column.putpixel((0, y), tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3)))
    return column.resize((width, height))


def _scrim(size: tuple[int, int], top_alpha: float = 0.12, bottom_alpha: float = 0.80) -> Image.Image:
    """A top-to-bottom dark gradient, so text stays readable over a photo."""
    width, height = size
    column = Image.new("L", (1, height))
    for y in range(height):
        t = y / max(height - 1, 1)
        column.putpixel((0, y), int((top_alpha + (bottom_alpha - top_alpha) * t) * 255))
    mask = column.resize((width, height))
    overlay = Image.new("RGBA", size, (0, 0, 0, 0))
    overlay.putalpha(mask)
    return overlay


def _cover_fit(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Resize and centre-crop a photo to fill size exactly, like CSS background-size:cover."""
    width, height = size
    img.draft("RGB", (width * 2, height * 2))  # lets a large JPEG decode straight to a smaller size
    img = img.convert("RGB")
    src_w, src_h = img.size
    scale = max(width / src_w, height / src_h)
    new_w, new_h = max(1, round(src_w * scale)), max(1, round(src_h * scale))
    img = img.resize((new_w, new_h), Image.LANCZOS)
    left, top = (new_w - width) // 2, (new_h - height) // 2
    return img.crop((left, top, left + width, top + height))


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: float, max_lines: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width or not current:
            current = trial
        else:
            lines.append(current)
            current = word
        if len(lines) == max_lines:
            break
    if current and len(lines) < max_lines:
        lines.append(current)
    used_words = sum(len(ln.split()) for ln in lines)
    if len(lines) == max_lines and used_words < len(words):
        last = lines[-1]
        while draw.textlength(last + "…", font=font) > max_width and len(last) > 1:
            last = last[:-1].rstrip()
        lines[-1] = last + "…"
    return lines


def _translucent_fill(base: Image.Image, shape) -> None:
    """Draw a semi-transparent shape onto base. ImageDraw ignores alpha when painting
    straight onto an opaque image, so this paints on its own layer and composites that in."""
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    shape(ImageDraw.Draw(overlay))
    base.alpha_composite(overlay)


def _rounded_rect(base: Image.Image, draw: ImageDraw.ImageDraw, box, radius: float, fill=None, outline=None) -> None:
    if fill is not None:
        if len(fill) == 4 and fill[3] < 255:
            _translucent_fill(base, lambda d: d.rounded_rectangle(box, radius=radius, fill=fill))
        else:
            draw.rounded_rectangle(box, radius=radius, fill=fill)
    if outline is not None:
        draw.rounded_rectangle(box, radius=radius, outline=outline, width=2)


def _chip(
    base: Image.Image, draw: ImageDraw.ImageDraw, xy: tuple[float, float], text: str, font: ImageFont.FreeTypeFont,
    *, fill=None, outline=None, text_color, pad_x: float, pad_y: float,
) -> tuple[float, float, float, float]:
    x, y = xy
    w = draw.textlength(text, font=font)
    ascent, descent = font.getmetrics()
    h = ascent + descent
    box = (x, y, x + w + pad_x * 2, y + h + pad_y * 2)
    _rounded_rect(base, draw, box, radius=(box[3] - box[1]) / 2, fill=fill, outline=outline)
    draw.text((x + pad_x, y + pad_y), text, font=font, fill=text_color)
    return box


def render_card(
    card: Card, out_path: Path, template: str, size: str = "square", background: Path | IO[bytes] | None = None
) -> Path:
    """Draw the card to a PNG file and return its path."""
    if template not in THEMES:
        raise ValueError(f"Unknown template '{template}'. Use one of {THEME_NAMES}")
    theme = THEMES[template]
    width, height = SIZES[size]
    scale = 1.0 if size == "square" else 0.62
    pad = round(84 * scale)

    if background is not None:
        base = _cover_fit(Image.open(background), (width, height)).convert("RGBA")
        base = Image.alpha_composite(base, _scrim((width, height)))
        panel, text_color, muted_color, accent = (255, 255, 255, 46), (255, 255, 255), (228, 232, 240), theme.accent
        decorate = False
    else:
        base = _vertical_gradient((width, height), theme.bg_from, theme.bg_to).convert("RGBA")
        panel, text_color, muted_color, accent = theme.panel, theme.text, theme.muted, theme.accent
        decorate = True

    draw = ImageDraw.Draw(base, "RGBA")

    title_max_width = width - 2 * pad
    if decorate:
        d, off = round(520 * scale), round(160 * scale)
        circle_left = width + off - d
        _translucent_fill(base, lambda dr: dr.ellipse((circle_left, -off, width + off, -off + d), fill=panel))
        title_max_width = min(title_max_width, circle_left - pad)  # keep title text off the circle

    tag_font = _font("Bold", round(30 * scale))
    tag_box = _chip(
        base, draw, (pad, pad), "WE'RE HIRING", tag_font,
        fill=accent, text_color=(17, 17, 17), pad_x=round(26 * scale), pad_y=round(12 * scale),
    )
    y = tag_box[3] + round(34 * scale)

    title_size = round(92 * scale) if len(card.title) <= 28 else round(76 * scale) if len(card.title) <= 48 else round(60 * scale)
    title_font = _font("ExtraBold", title_size)
    for line in _wrap(draw, card.title, title_font, title_max_width, max_lines=4):
        draw.text((pad, y), line, font=title_font, fill=text_color)
        y += round(title_size * 1.1)
    y += round(22 * scale)

    if card.roles:
        row_title_font, row_sub_font = _font("Bold", round(40 * scale)), _font("Regular", round(30 * scale))
        row_pad_y, row_pad_x = round(18 * scale), round(28 * scale)
        row_h = round(40 * scale * 1.15) + round(30 * scale * 1.3) + row_pad_y * 2
        for title, company in card.roles:
            _rounded_rect(base, draw, (pad, y, width - pad, y + row_h), radius=16, fill=panel)
            draw.text((pad + row_pad_x, y + row_pad_y), title[:70], font=row_title_font, fill=text_color)
            draw.text(
                (pad + row_pad_x, y + row_pad_y + round(40 * scale * 1.15)),
                company[:70], font=row_sub_font, fill=muted_color,
            )
            y += row_h + round(18 * scale)
    else:
        company_font = _font("SemiBold", round(46 * scale))
        draw.text((pad, y), card.company[:90], font=company_font, fill=accent)
        y += round(46 * scale * 1.4)

        meta_font = _font("Regular", round(34 * scale))
        x, row_start = pad, y
        chip_pad_x, chip_pad_y = round(22 * scale), round(10 * scale)
        for fact in facts(card):
            if draw.textlength(fact, font=meta_font) + x + chip_pad_x * 2 > width - pad:
                x, row_start = pad, row_start + round(34 * scale * 1.3) + round(14 * scale)
            box = _chip(base, draw, (x, row_start), fact, meta_font, fill=panel, text_color=muted_color, pad_x=chip_pad_x, pad_y=chip_pad_y)
            x = box[2] + round(14 * scale)
        if facts(card):
            y = row_start + round(34 * scale * 1.3) + round(30 * scale)

        if card.skills:
            chip_font = _font("Regular", round(30 * scale))
            x, row_start = pad, y
            chip_pad_x, chip_pad_y = round(20 * scale), round(8 * scale)
            for skill in card.skills:
                if draw.textlength(skill, font=chip_font) + x + chip_pad_x * 2 > width - pad:
                    x, row_start = pad, row_start + round(30 * scale * 1.3) + round(12 * scale)
                box = _chip(base, draw, (x, row_start), skill, chip_font, outline=accent, text_color=text_color, pad_x=chip_pad_x, pad_y=chip_pad_y)
                x = box[2] + round(12 * scale)

    footer_font = _font("Regular", round(32 * scale))
    foot_y = height - pad - round(32 * scale * 1.3)
    draw.text((pad, foot_y), "Details in the post", font=footer_font, fill=muted_color)
    if card.brand:
        brand_font = _font("Bold", round(32 * scale))
        brand_w = draw.textlength(card.brand, font=brand_font)
        draw.text((width - pad - brand_w, foot_y), card.brand, font=brand_font, fill=text_color)

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    base.convert("RGB").save(out_path, "PNG")
    return out_path
