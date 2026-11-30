"""Draws the home screen icons into static/ (a sun rising over a horizon).

You only need this if you want to change the icon. It needs the Pillow package,
which the Mac's built-in Python already has:

    /usr/bin/python3 make_icons.py

The finished PNG files are committed, so GitHub Actions never runs this.
"""

from pathlib import Path

from PIL import Image, ImageDraw

STATIC_DIR = Path(__file__).parent / "static"
NIGHT = "#141b2d"
DAWN = "#f2b872"
HORIZON = "#5a668c"

# Drawn large then shrunk, which smooths the curved edges.
CANVAS = 2048
ICON_FILES = {"icon-512.png": 512, "icon-192.png": 192, "apple-touch-icon.png": 180}


def draw_icon() -> Image.Image:
    image = Image.new("RGB", (CANVAS, CANVAS), NIGHT)
    draw = ImageDraw.Draw(image)

    centre = CANVAS // 2
    horizon_y = int(CANVAS * 0.60)
    sun_radius = int(CANVAS * 0.23)
    line_half_width = int(CANVAS * 0.34)
    line_thickness = int(CANVAS * 0.035)

    # Top half of a circle sitting on the horizon.
    draw.pieslice(
        [centre - sun_radius, horizon_y - sun_radius, centre + sun_radius, horizon_y + sun_radius],
        start=180,
        end=360,
        fill=DAWN,
    )
    draw.rounded_rectangle(
        [centre - line_half_width, horizon_y, centre + line_half_width, horizon_y + line_thickness],
        radius=line_thickness // 2,
        fill=HORIZON,
    )
    return image


def main() -> None:
    STATIC_DIR.mkdir(exist_ok=True)
    icon = draw_icon()
    for filename, size in ICON_FILES.items():
        icon.resize((size, size), Image.LANCZOS).save(STATIC_DIR / filename, optimize=True)
        print(f"wrote static/{filename}")


if __name__ == "__main__":
    main()
