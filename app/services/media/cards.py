"""Image cards for posts.

The text on a card comes only from saved job data, never from the AI.
Cards are drawn from local HTML with Chromium. JavaScript and network access are switched off.
"""

import base64
import html
import mimetypes
import random
from dataclasses import dataclass, field
from pathlib import Path

from app.models.job import JobData

SIZES = {"square": (1080, 1080), "landscape": (1200, 630)}  # both within Instagram's 4:5 to 1.91:1 range

# name -> (background, panel, text, muted text, accent)
THEMES: dict[str, tuple[str, str, str, str, str]] = {
    "midnight": ("linear-gradient(135deg,#0b1220,#16233f)", "rgba(255,255,255,.07)", "#f5f7fb", "#a9b6cf", "#4cc9f0"),
    "indigo": ("linear-gradient(135deg,#3a1c71,#5b3fd1)", "rgba(255,255,255,.12)", "#ffffff", "#d9d2ff", "#ffd166"),
    "emerald": ("linear-gradient(135deg,#052e2b,#0f6b5c)", "rgba(255,255,255,.09)", "#f2fffb", "#b4e3d8", "#7CFFB2"),
    "sunset": ("linear-gradient(135deg,#7f1d1d,#d9480f)", "rgba(255,255,255,.12)", "#fff8f1", "#ffd9bf", "#ffe066"),
    "paper": ("linear-gradient(135deg,#f7f5ef,#e9e4d6)", "rgba(20,30,60,.06)", "#14213d", "#4a5568", "#d9480f"),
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


def pick_template(recent: list[str], rng: random.Random | None = None) -> str:
    """Choose a theme that was not used in the latest posts."""
    rng = rng or random
    fresh = [t for t in THEME_NAMES if t not in recent[:2]]
    return rng.choice(fresh or THEME_NAMES)


def _e(text: str | None) -> str:
    return html.escape(text or "", quote=True)


def _title_class(text: str) -> str:
    return "long" if len(text) > 48 else "mid" if len(text) > 28 else ""


def _image_data_uri(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def build_html(card: Card, template: str, size: str = "square", background: Path | None = None) -> str:
    if template not in THEMES:
        raise ValueError(f"Unknown template '{template}'. Use one of {THEME_NAMES}")
    width, height = SIZES[size]
    bg, panel, text, muted, accent = THEMES[template]
    scale = 1.0 if size == "square" else 0.62
    decoration = f'body:before{{content:"";position:absolute;right:-{int(160*scale)}px;top:-{int(160*scale)}px;width:{int(520*scale)}px;height:{int(520*scale)}px;border-radius:50%;background:{panel}}}'
    if background is not None:
        # A real photo, darkened at the bottom so the overlaid text stays readable.
        bg = f"linear-gradient(180deg, rgba(0,0,0,.12), rgba(0,0,0,.8)), url('{_image_data_uri(background)}') center/cover no-repeat"
        panel, text, muted = "rgba(255,255,255,.18)", "#ffffff", "#e4e8f0"
        decoration = ""

    if card.roles:
        rows = "".join(
            f'<li><b>{_e(t)}</b><span>{_e(c)}</span></li>' for t, c in card.roles
        )
        body = f'<ul class="roles">{rows}</ul>'
    else:
        chips = "".join(f'<span class="chip">{_e(s)}</span>' for s in card.skills)
        facts = [f for f in (card.location, card.work_mode and card.work_mode.title(), card.experience) if f]
        meta = "".join(f"<li>{_e(f)}</li>" for f in facts)
        body = f'<div class="company">{_e(card.company)}</div><ul class="meta">{meta}</ul><div class="chips">{chips}</div>'

    brand = f'<div class="brand">{_e(card.brand)}</div>' if card.brand else ""
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<style>
*{{box-sizing:border-box;margin:0}}
html,body{{width:{width}px;height:{height}px}}
body{{font-family:'Segoe UI',Arial,sans-serif;background:{bg};color:{text};
  padding:{int(84*scale)}px;display:flex;flex-direction:column;justify-content:space-between;
  position:relative;overflow:hidden}}
{decoration}
.tag{{display:inline-block;align-self:flex-start;background:{accent};color:#111;
  font-weight:700;letter-spacing:.08em;text-transform:uppercase;
  padding:{int(12*scale)}px {int(26*scale)}px;border-radius:999px;font-size:{int(30*scale)}px;position:relative}}
h1{{font-size:{int(92*scale)}px;line-height:1.08;font-weight:800;margin:{int(34*scale)}px 0 {int(22*scale)}px;
  overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden}}
h1.mid{{font-size:{int(76*scale)}px}} h1.long{{font-size:{int(60*scale)}px}}
.company{{font-size:{int(46*scale)}px;font-weight:600;color:{accent};overflow-wrap:anywhere}}
.meta{{list-style:none;padding:0;display:flex;flex-wrap:wrap;gap:{int(14*scale)}px;margin-top:{int(26*scale)}px}}
.meta li{{background:{panel};padding:{int(10*scale)}px {int(22*scale)}px;border-radius:12px;
  font-size:{int(34*scale)}px;color:{muted}}}
.chips{{display:flex;flex-wrap:wrap;gap:{int(12*scale)}px;margin-top:{int(30*scale)}px}}
.chip{{border:2px solid {accent};color:{text};padding:{int(8*scale)}px {int(20*scale)}px;
  border-radius:999px;font-size:{int(30*scale)}px}}
.roles{{list-style:none;padding:0;display:flex;flex-direction:column;gap:{int(18*scale)}px}}
.roles li{{background:{panel};padding:{int(18*scale)}px {int(28*scale)}px;border-radius:16px;
  display:flex;flex-direction:column;overflow:hidden}}
.roles b{{font-size:{int(40*scale)}px;overflow-wrap:anywhere}} .roles span{{font-size:{int(30*scale)}px;color:{muted}}}
.foot{{display:flex;justify-content:space-between;align-items:center;font-size:{int(32*scale)}px;
  color:{muted};position:relative}}
.brand{{font-weight:700;color:{text}}}
</style></head><body>
<div><div class="tag">We're hiring</div>
<h1 class="{_title_class(card.title)}">{_e(card.title)}</h1>{body}</div>
<div class="foot"><span>Details in the post</span>{brand}</div>
</body></html>"""


def chromium_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            return Path(p.chromium.executable_path).exists()
    except Exception:
        return False


def render_card(
    card: Card, out_path: Path, template: str, size: str = "square", background: Path | None = None
) -> Path:
    """Draw the card to a PNG file and return its path."""
    from playwright.sync_api import sync_playwright

    width, height = SIZES[size]
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    page_html = build_html(card, template, size, background)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(
                viewport={"width": width, "height": height}, java_script_enabled=False
            )
            page = context.new_page()
            page.route("**/*", lambda route: route.abort())  # no network at all
            page.set_content(page_html)
            page.screenshot(path=str(out_path), type="png")
        finally:
            browser.close()
    return out_path
