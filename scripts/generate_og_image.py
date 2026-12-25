"""Generate the social preview image and the icons in the look of the page.

The portrait is drawn from the same tone map as on the page, with the same
colours and the same way of placing dots (see public/js/shapes.js). The fixed
seed makes every run give the same files.

    uv run python scripts/generate_og_image.py
"""

import random
from bisect import bisect_left
from io import BytesIO
from itertools import accumulate
from pathlib import Path

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from PIL import Image, ImageDraw, ImageFont

PUBLIC_DIR = Path(__file__).parents[1] / "public"
TONE_PATH = PUBLIC_DIR / "portrait-tone.png"
DISPLAY_FONT = PUBLIC_DIR / "fonts" / "portrait-display.woff2"
TEXT_FONT = PUBLIC_DIR / "fonts" / "nunito-sans.woff2"

STONE = "#9b9184"
CREAM = "#fbf6ea"
BROWN = "#231208"

WIDTH = 1200
HEIGHT = 627
SCALE = 4  # drawn this much larger, then scaled down for clean dots
SEED = 5

# The same numbers of dots as on the page (public/js/random.js).
LIGHT_DOTS = 17_000
DARK_DOTS = 21_000
DOT_SIZE = 1.7
PORTRAIT_HEIGHT = round(HEIGHT * 0.9)
PORTRAIT_CENTRE = 908

TEXT_LEFT = 76
NAME = ("Filip", "Jarmuła")
NAME_SIZE = 198
NAME_TRACKING = -0.022  # in ems, as on the page
NAME_LINE = 0.9
INTRO = (
    "Software Engineer Intern at Cisco.",
    "Studies Computer Physics",
    "at AGH in Kraków.",
)
INTRO_SIZE = 34
INTRO_LINE = 1.4
INTRO_GAP = 34

ICON_TEXT = "FJ"


def open_font(path: Path, weight: int | None = None) -> TTFont:
    font = TTFont(path, recalcTimestamp=False)
    if weight is not None:
        font = instantiateVariableFont(font, {"wght": weight})
    font.flavor = None  # Pillow cannot read woff2
    return font


def pillow_font(font: TTFont, size: int) -> ImageFont.FreeTypeFont:
    data = BytesIO()
    font.save(data)
    data.seek(0)
    return ImageFont.truetype(data, size)


def sample(
    width: int, density: list[float], count: int, chance: random.Random
) -> list[tuple[float, float]]:
    """One dot from each equal share of the density keeps the tones even."""
    running = list(accumulate(density))
    points = []
    for i in range(count):
        cell = bisect_left(running, (i + chance.random()) / count * running[-1])
        points.append((cell % width + chance.random(), cell // width + chance.random()))
    return points


def draw_portrait(draw: ImageDraw.ImageDraw) -> None:
    """In the tone map 128 is empty, brighter is shirt, darker is hair and face."""
    with Image.open(TONE_PATH) as image:
        tone_map = image.convert("L")
    width, height = tone_map.size
    light, dark = [], []
    for i, grey in enumerate(tone_map.tobytes()):
        x, y = i % width, i // width
        tone = (grey - 128) / 127
        # The face carries the likeness, so it gets more dots than its area.
        weight = 2.1 if y < 215 and 95 < x < 240 else 1
        light.append(tone**1.25 * weight if tone > 0.05 else 0)
        dark.append((-tone) ** 1.45 * weight if tone < -0.05 else 0)

    scale = PORTRAIT_HEIGHT / height
    left = PORTRAIT_CENTRE - width * scale / 2
    top = HEIGHT - PORTRAIT_HEIGHT
    half = DOT_SIZE / 2
    chance = random.Random(SEED)
    for density, count, colour in (
        (light, LIGHT_DOTS, CREAM),
        (dark, DARK_DOTS, BROWN),
    ):
        for px, py in sample(width, density, count, chance):
            x = left + px * scale
            y = top + py * scale
            draw.rectangle(
                (
                    round((x - half) * SCALE),
                    round((y - half) * SCALE),
                    round((x + half) * SCALE) - 1,
                    round((y + half) * SCALE) - 1,
                ),
                fill=colour,
            )


def draw_text(draw: ImageDraw.ImageDraw) -> None:
    name_font = pillow_font(open_font(DISPLAY_FONT), NAME_SIZE * SCALE)
    intro_font = pillow_font(open_font(TEXT_FONT, weight=600), INTRO_SIZE * SCALE)
    name_step = NAME_SIZE * NAME_LINE
    intro_step = INTRO_SIZE * INTRO_LINE
    cap_height = -name_font.getbbox("F", anchor="ls")[1] / SCALE
    block = (
        cap_height + name_step * (len(NAME) - 1) + INTRO_GAP + intro_step * len(INTRO)
    )

    # Baselines, with the whole block in the middle of the height.
    baseline = (HEIGHT - block) / 2 + cap_height
    for line in NAME:
        for i, letter in enumerate(line):
            x = TEXT_LEFT * SCALE + name_font.getlength(line[:i])
            x += i * NAME_TRACKING * NAME_SIZE * SCALE
            draw.text(
                (x, baseline * SCALE), letter, font=name_font, fill=BROWN, anchor="ls"
            )
        baseline += name_step

    baseline += INTRO_GAP - name_step + intro_step
    for line in INTRO:
        draw.text(
            (TEXT_LEFT * SCALE, baseline * SCALE),
            line,
            font=intro_font,
            fill=BROWN,
            anchor="ls",
        )
        baseline += intro_step


def preview_image() -> Image.Image:
    image = Image.new("RGB", (WIDTH * SCALE, HEIGHT * SCALE), STONE)
    draw = ImageDraw.Draw(image)
    draw_portrait(draw)
    draw_text(draw)
    return image.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)


def icon_path(size: int, share: float) -> str:
    """The mark as an SVG path, centred in a square, `share` of its width."""
    font = open_font(DISPLAY_FONT)
    glyphs = font.getGlyphSet()
    names = [font.getBestCmap()[ord(letter)] for letter in ICON_TEXT]

    bounds = BoundsPen(glyphs)
    advance = 0
    for name in names:
        glyphs[name].draw(TransformPen(bounds, (1, 0, 0, 1, advance, 0)))
        advance += glyphs[name].width
    x_min, y_min, x_max, y_max = bounds.bounds

    scale = size * share / max(x_max - x_min, y_max - y_min)
    x = (size - (x_min + x_max) * scale) / 2
    y = (size + (y_min + y_max) * scale) / 2
    path = SVGPathPen(glyphs, lambda number: f"{number:.1f}".removesuffix(".0"))
    for name in names:
        glyphs[name].draw(TransformPen(path, (scale, 0, 0, -scale, x, y)))
        x += glyphs[name].width * scale
    return path.getCommands()


def icon_image(size: int, share: float, radius: float) -> Image.Image:
    """The mark as pixels; `radius` rounds the corners, as a share of the size."""
    large = max(size * SCALE, 512)
    image = Image.new("RGBA", (large, large), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, large - 1, large - 1), radius * large, fill=STONE)

    font = pillow_font(open_font(DISPLAY_FONT), large)
    left, top, right, bottom = font.getbbox(ICON_TEXT, anchor="ls")
    font = font.font_variant(
        size=round(large * large * share / max(right - left, bottom - top))
    )
    left, top, right, bottom = font.getbbox(ICON_TEXT, anchor="ls")
    draw.text(
        ((large - left - right) / 2, (large - top - bottom) / 2),
        ICON_TEXT,
        font=font,
        fill=BROWN,
        anchor="ls",
    )
    return image.resize((size, size), Image.Resampling.LANCZOS)


def write_icons() -> list[Path]:
    svg = PUBLIC_DIR / "fj-favicon.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" '
        'role="img" aria-label="FJ">\n'
        f'  <rect width="256" height="256" rx="48" fill="{STONE}"/>\n'
        f'  <path fill="{BROWN}" d="{icon_path(256, 0.78)}"/>\n'
        "</svg>\n",
        encoding="utf-8",
    )
    written = [svg]

    # The plain names are what browsers ask for when a page names no icon.
    sizes = [16, 32, 48, 64, 128, 256]
    frames = [icon_image(size, 0.82, 0.19) for size in sizes]
    for name in ("fj-favicon.ico", "favicon.ico"):
        frames[-1].save(
            PUBLIC_DIR / name,
            sizes=[(size, size) for size in sizes],
            append_images=frames[:-1],
        )
        written.append(PUBLIC_DIR / name)

    # iOS rounds the corners itself and shows transparency as black.
    touch = icon_image(180, 0.66, 0).convert("RGB")
    for name in ("fj-apple-touch-icon.png", "apple-touch-icon.png"):
        touch.save(PUBLIC_DIR / name, "PNG", optimize=True)
        written.append(PUBLIC_DIR / name)
    return written


def generate(image_path: Path = PUBLIC_DIR / "static" / "og_image.png") -> list[Path]:
    preview_image().save(image_path, "PNG", optimize=True)
    return [image_path, *write_icons()]


if __name__ == "__main__":
    for path in generate():
        print(f"Generated {path}")
