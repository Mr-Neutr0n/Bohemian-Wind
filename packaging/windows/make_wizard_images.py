"""The setup program's pictures: the logo in the corner of every page, and the panel on the last page.

Run once when the logo changes; the pictures are kept in the repository beside installer.iss, so the build server
needs nothing more. 24-bit BMP, which every Inno Setup 6 reads (PNG needs 6.5 or later).

    python packaging/windows/make_wizard_images.py <bold font .ttf/.otf> <regular font .ttf/.otf>

Any sans-serif font will do; the committed pictures were drawn with Inter (SIL Open Font License).
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ICON = HERE.parents[1] / "icon.png"
PAGE = (255, 255, 255)
PANEL = (245, 245, 247)
INK = (29, 29, 31)
MUTED = (110, 110, 115)
TEAL = (0, 122, 116)


def logo(size: int, background) -> Image.Image:
    im = Image.new("RGB", (size, size), background)
    icon = Image.open(ICON).convert("RGBA").resize((size, size), Image.LANCZOS)
    im.paste(icon, (0, 0), icon)
    return im


def panel(scale: int, bold: str, regular: str) -> Image.Image:
    w, h = 202 * scale, 386 * scale
    im = Image.new("RGB", (w, h), PANEL)
    d = ImageDraw.Draw(im)
    s = 96 * scale
    icon = Image.open(ICON).convert("RGBA").resize((s, s), Image.LANCZOS)
    im.paste(icon, ((w - s) // 2, 72 * scale), icon)

    def centred(text, y, font, fill):
        box = d.textbbox((0, 0), text, font=font)
        d.text(((w - (box[2] - box[0])) // 2 - box[0], y), text, font=font, fill=fill)

    centred("Bohemian Wind", 186 * scale, ImageFont.truetype(bold, 20 * scale), INK)
    small = ImageFont.truetype(regular, 11 * scale)
    centred("From met mast data", 218 * scale, small, MUTED)
    centred("to a permitting pack", 233 * scale, small, MUTED)
    d.line([(w // 2 - 16 * scale, 344 * scale), (w // 2 + 16 * scale, 344 * scale)], fill=TEAL, width=2 * scale)
    centred("Bohemian Renewables", 352 * scale, ImageFont.truetype(regular, 10 * scale), MUTED)
    return im


def main(bold: str, regular: str) -> None:
    for pct, size in ((100, 58), (150, 87), (200, 116)):
        logo(size, PAGE).save(HERE / f"wizard-small-{pct}.bmp")
    for pct, scale in ((100, 1), (200, 2)):
        panel(scale, bold, regular).save(HERE / f"wizard-panel-{pct}.bmp")


if __name__ == "__main__":
    main(*sys.argv[1:3])
