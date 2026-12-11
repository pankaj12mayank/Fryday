"""Generate the Fryday end-to-end operation flow diagram used in README.md."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "assets" / "fryday-operation-flow.png"
W, H = 2400, 1420

BG = "#F7F4EF"
INK = "#16181D"
MUTED = "#5D6470"
CARD = "#FFFFFF"
BORDER = "#E4DED5"
ORANGE = "#F25B27"
TEAL = "#0F8F84"
AMBER = "#B7791F"
SOFT_ORANGE = "#FDE9DF"
SOFT_TEAL = "#DFF3F0"
SOFT_AMBER = "#FBF0D9"
SOFT_GREY = "#EFEAE2"

FONT_DIR = Path("C:/Windows/Fonts")
FONT_REGULAR = FONT_DIR / "segoeui.ttf"
FONT_SEMIBOLD = FONT_DIR / "seguisb.ttf"
FONT_BOLD = FONT_DIR / "segoeuib.ttf"


def font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), size)


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt: ImageFont.FreeTypeFont, width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if draw.textlength(candidate, font=fnt) <= width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def rounded(draw: ImageDraw.ImageDraw, box, radius: int, fill: str, outline: str | None = None, width: int = 1) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def text_block(draw, xy, text, fnt, fill, width, line_gap=6) -> int:
    x, y = xy
    for line in wrap(draw, text, fnt, width):
        draw.text((x, y), line, font=fnt, fill=fill)
        y += fnt.size + line_gap
    return y


def arrow(draw, x1, y1, x2, y2, color=MUTED, width=4) -> None:
    draw.line((x1, y1, x2, y2), fill=color, width=width)
    head = 13
    draw.polygon([(x2, y2), (x2 - head, y2 - head // 2), (x2 - head, y2 + head // 2)], fill=color)


def badge(draw, xy, text, fnt, fill, color) -> None:
    x, y = xy
    pad_x, pad_y = 18, 10
    w = draw.textlength(text, font=fnt) + pad_x * 2
    h = fnt.size + pad_y * 2
    rounded(draw, (x, y, x + w, y + h), h // 2, fill=fill)
    draw.text((x + pad_x, y + pad_y - 2), text, font=fnt, fill=color)


image = Image.new("RGB", (W, H), BG)
draw = ImageDraw.Draw(image)

f_eyebrow = font(FONT_SEMIBOLD, 24)
f_title = font(FONT_BOLD, 64)
f_sub = font(FONT_REGULAR, 27)
f_stage = font(FONT_BOLD, 34)
f_step = font(FONT_BOLD, 20)
f_body = font(FONT_REGULAR, 24)
f_body_sm = font(FONT_REGULAR, 21)
f_chip = font(FONT_SEMIBOLD, 18)
f_footer_h = font(FONT_BOLD, 24)
f_footer = font(FONT_REGULAR, 20)

# Header
draw.text((88, 66), "FRYDAY  /  OPERATING MODEL", font=f_eyebrow, fill=ORANGE)
draw.text((88, 108), "End-to-end HR + PMO flow", font=f_title, fill=INK)
text_block(
    draw,
    (88, 198),
    "Role-scoped ingestion to audited sign-off. Every score is traceable to measured data, and every terminal action is locked and logged.",
    f_sub,
    MUTED,
    1580,
    line_gap=8,
)
badge(draw, (1900, 108), "Verified flow", f_chip, SOFT_TEAL, TEAL)
badge(draw, (1900, 156), "Role-safe by default", f_chip, SOFT_ORANGE, ORANGE)

# Stages
stages = [
    {
        "n": "01",
        "title": "Ingest",
        "tint": SOFT_ORANGE,
        "accent": ORANGE,
        "body": "Scrum PDF / Excel / CSV, HRMS attendance, bulk EOD text, tasks and blockers.",
        "items": ["Magic-byte validation", "Column mapping + review", "Duplicate protection"],
    },
    {
        "n": "02",
        "title": "Review exceptions",
        "tint": SOFT_AMBER,
        "accent": AMBER,
        "body": "Today and Daily Cockpit surface only the records that need a human decision.",
        "items": ["HR + PMO queues", "Evidence drawer", "Unsigned-batch correction"],
    },
    {
        "n": "03",
        "title": "Evaluate",
        "tint": SOFT_TEAL,
        "accent": TEAL,
        "body": "HR uses 6 parameters; PMO uses 8. Both stay linked to the measured evidence.",
        "items": ["1–5 scoring", "Overrides audited", "Rejection needs a reason"],
    },
    {
        "n": "04",
        "title": "Monthly sign-off",
        "tint": SOFT_ORANGE,
        "accent": ORANGE,
        "body": "A strict sequence: HR gate → PMO gate → management gate. Terminal states cannot reopen silently.",
        "items": ["Gate order enforced", "Duplicate decisions blocked", "Self-approval flagged"],
    },
    {
        "n": "05",
        "title": "Report & operate",
        "tint": SOFT_TEAL,
        "accent": TEAL,
        "body": "Dossiers, management summaries, unified activity logs, backups and offline sync.",
        "items": ["PDF / XLSX dossiers", "Activity & Logs center", "PWA offline queue"],
    },
]

margin = 88
gap = 42
card_w = (W - margin * 2 - gap * 4) // 5
card_top = 330
card_h = 510
for idx, stage in enumerate(stages):
    x = margin + idx * (card_w + gap)
    rounded(draw, (x, card_top, x + card_w, card_top + card_h), 26, CARD, BORDER, 2)
    rounded(draw, (x, card_top, x + card_w, card_top + 90), 26, stage["tint"])
    draw.rectangle((x, card_top + 62, x + card_w, card_top + 90), fill=stage["tint"])
    draw.text((x + 24, card_top + 23), stage["n"], font=f_step, fill=stage["accent"])
    draw.text((x + 74, card_top + 15), stage["title"], font=f_stage, fill=INK)

    y = card_top + 120
    y = text_block(draw, (x + 24, y), stage["body"], f_body, MUTED, card_w - 48, line_gap=7)
    y += 18
    for item in stage["items"]:
        draw.ellipse((x + 26, y + 8, x + 38, y + 20), fill=stage["accent"])
        draw.text((x + 52, y), item, font=f_body_sm, fill=INK)
        y += 45

    # Stage footer marker
    rounded(draw, (x + 24, card_top + card_h - 64, x + card_w - 24, card_top + card_h - 24), 12, SOFT_GREY)
    marker = "Capture" if idx == 0 else "Decide" if idx < 4 else "Publish"
    draw.text((x + 42, card_top + card_h - 58), marker.upper(), font=f_chip, fill=MUTED)

    if idx < len(stages) - 1:
        arrow(draw, x + card_w + 6, card_top + card_h // 2, x + card_w + gap - 8, card_top + card_h // 2, ORANGE, 5)

# Flow caption strip
strip_y = 900
rounded(draw, (margin, strip_y, W - margin, strip_y + 120), 22, "#1D2129")
draw.text((margin + 34, strip_y + 24), "One shared record", font=f_footer_h, fill="#FFFFFF")
text_block(
    draw,
    (margin + 34, strip_y + 60),
    "Attendance, delivery, evidence, decisions and audit history stay connected — no re-keying between HR, PMO and management.",
    f_footer,
    "#C9D0DB",
    W - margin * 2 - 68,
    line_gap=4,
)

# Lanes
lane_y = 1080
lane_cards = [
    ("Super Admin", "Full visibility · terminal management gate · backups & logs", SOFT_ORANGE, ORANGE),
    ("PMO / Project Manager", "Project-scoped delivery · PMO scores · first three flow stages", SOFT_TEAL, TEAL),
    ("HR", "Attendance & compliance · HR scores · HR gate · people data", SOFT_AMBER, AMBER),
    ("Employee", "Own tasks and EOD · finalized reports only · no cross-team data", SOFT_GREY, MUTED),
]
lane_w = (W - margin * 2 - 18 * 3) // 4
for idx, (title, body, tint, accent) in enumerate(lane_cards):
    x = margin + idx * (lane_w + 18)
    rounded(draw, (x, lane_y, x + lane_w, lane_y + 178), 20, CARD, BORDER, 2)
    rounded(draw, (x + 20, lane_y + 20, x + lane_w - 20, lane_y + 62), 12, tint)
    draw.text((x + 34, lane_y + 31), title, font=f_chip, fill=accent)
    text_block(draw, (x + 22, lane_y + 84), body, f_body_sm, MUTED, lane_w - 44, line_gap=6)

# Footer guarantees
fy = 1320
draw.line((margin, fy, W - margin, fy), fill=BORDER, width=2)
draw.text((margin, fy + 22), "Controls verified in the current build", font=f_footer_h, fill=INK)
controls = [
    "CSRF + session revocation",
    "Append-only audit trail",
    "Signed-off imports locked",
    "Fatal errors persisted",
    "Backup delete + restore",
    "Offline queue with sync",
]
x = margin
for control in controls:
    badge(draw, (x, fy + 62), control, f_chip, SOFT_GREY, MUTED)
    x += draw.textlength(control, font=f_chip) + 36 + 16

OUT.parent.mkdir(parents=True, exist_ok=True)
image.save(OUT, "PNG", optimize=True)
print(f"Wrote {OUT} ({OUT.stat().st_size / 1024:.1f} KB)")
