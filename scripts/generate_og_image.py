"""Generate the social preview image used by Open Graph metadata."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


WIDTH = 1200
HEIGHT = 627
OUTPUT_PATH = Path(__file__).parents[1] / "public" / "static" / "og_image.png"

BACKGROUND = "#111512"
SURFACE = "#1A201C"
PRIMARY = "#F7F8F5"
SECONDARY = "#AAB8AE"
ACCENT = "#87A992"

FONT_CANDIDATES = {
    "regular": (
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ),
    "bold": (
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ),
}


def load_font(style: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for font_path in FONT_CANDIDATES[style]:
        if Path(font_path).is_file():
            return ImageFont.truetype(font_path, size)
    return ImageFont.load_default(size=size)


def draw_centered_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    y: int,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: str,
) -> None:
    box = draw.textbbox((0, 0), text, font=font)
    x = (WIDTH - (box[2] - box[0])) / 2
    draw.text((x, y), text, font=font, fill=fill)


def generate_image(output_path: Path = OUTPUT_PATH) -> Path:
    image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
    draw = ImageDraw.Draw(image)

    # Minimal framing and a subtle accent keep the card legible at small sizes.
    draw.rounded_rectangle((42, 42, WIDTH - 42, HEIGHT - 42), 28, fill=SURFACE)
    draw.rounded_rectangle((82, 83, 126, 127), 11, fill=PRIMARY)
    draw.text((94, 94), "FJ", font=load_font("bold", 14), fill=BACKGROUND)

    draw_centered_text(draw, "Filip Jarmuła", 208, load_font("bold", 78), PRIMARY)
    draw_centered_text(
        draw,
        "Interactive AI Portfolio",
        314,
        load_font("regular", 35),
        SECONDARY,
    )

    draw.line((430, 417, 770, 417), fill=ACCENT, width=3)
    draw_centered_text(
        draw,
        "FastAPI • Qdrant • RAG • MCP",
        505,
        load_font("regular", 24),
        SECONDARY,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path, "PNG", optimize=True)
    return output_path


if __name__ == "__main__":
    print(f"Generated {generate_image()}")
