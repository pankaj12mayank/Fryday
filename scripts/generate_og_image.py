"""Generate the 1200x630 social preview image for Fryday.

Usage: python scripts/generate_og_image.py
Output: app/static/og-image.png
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "app" / "static" / "og-image.png"
ICON = ROOT / "app" / "static" / "icon-512.png"
FONT_DIR = Path(r"C:\Windows\Fonts")

W, H = 1200, 630
BG = (15, 17, 21)
TX = (244, 241, 236)
MU = (163, 158, 149)
ORANGE = (255, 107, 53)
AMBER = (255, 176, 32)
TEAL = (45, 212, 191)


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    path = FONT_DIR / name
    if not path.exists():
        return ImageFont.load_default(size)
    return ImageFont.truetype(str(path), size)


def glow(canvas: Image.Image, center: tuple[int, int], radius: int, color: tuple[int, int, int], alpha: int) -> None:
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    x, y = center
    for i in range(radius, 0, -6):
        a = int(alpha * (1 - i / radius) ** 1.6)
        draw.ellipse((x - i, y - i, x + i, y + i), fill=(*color, a))
    canvas.alpha_composite(layer)


def main() -> None:
    canvas = Image.new("RGBA", (W, H), (*BG, 255))
    glow(canvas, (1080, 90), 420, ORANGE, 120)
    glow(canvas, (980, 560), 360, AMBER, 70)
    glow(canvas, (120, 600), 300, TEAL, 28)

    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((54, 54, W - 54, H - 54), radius=30, outline=(255, 255, 255, 34), width=2)
    draw.rounded_rectangle((78, 78, 140, 140), radius=18, fill=(255, 255, 255, 10), outline=(255, 255, 255, 28), width=2)

    if ICON.exists():
        icon = Image.open(ICON).convert("RGBA").resize((48, 48))
        canvas.alpha_composite(icon, (85, 85))

    draw.text((160, 82), "Fryday", font=font("segoeuib.ttf", 40), fill=TX)

    draw.text((80, 214), "Fryday", font=font("segoeuib.ttf", 104), fill=TX)
    draw.text((84, 334), "HR & PMO Operations Platform", font=font("segoeuib.ttf", 44), fill=ORANGE)
    draw.text(
        (84, 410),
        "Attendance · Delivery · Evaluations · Audited sign-off",
        font=font("segoeui.ttf", 27),
        fill=MU,
    )

    pills = ["Exception-first review", "Evidence-linked scores", "Three-gate sign-off"]
    y = 492
    for i, label in enumerate(pills):
        x = 84 + i * 268
        draw.rounded_rectangle((x, y, x + 246, y + 52), radius=26, fill=(255, 255, 255, 12), outline=(255, 255, 255, 30), width=1)
        draw.ellipse((x + 18, y + 21, x + 28, y + 31), fill=(ORANGE, AMBER, TEAL)[i])
        draw.text((x + 40, y + 13), label, font=font("segoeui.ttf", 19), fill=TX)

    draw.text((84, H - 96), "Installable on desktop and mobile · Powered by SSP", font=font("segoeui.ttf", 20), fill=MU)

    # Decorative layered cards on the right.
    for i, (label, value, color) in enumerate(
        [("Daily cockpit", "One review queue", ORANGE), ("Evaluation", "Traceable evidence", AMBER), ("Sign-off", "Locked sequence", TEAL)]
    ):
        x0 = 760 + i * 18
        y0 = 196 + i * 96
        draw.rounded_rectangle((x0, y0, x0 + 330, y0 + 76), radius=18, fill=(255, 255, 255, 10), outline=(255, 255, 255, 26), width=1)
        draw.ellipse((x0 + 20, y0 + 28, x0 + 40, y0 + 48), fill=color)
        draw.text((x0 + 54, y0 + 14), label, font=font("segoeui.ttf", 17), fill=MU)
        draw.text((x0 + 54, y0 + 36), value, font=font("segoeuib.ttf", 22), fill=TX)

    canvas.convert("RGB").save(OUT, "PNG", optimize=True)
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
