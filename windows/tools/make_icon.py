"""Сгенерировать windows/assets/dosimeter.ico и PNG-превью без внешних ассетов."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw


def render_icon(size: int = 1024) -> Image.Image:
    scale = size / 1024

    def s(value: float) -> int:
        return int(round(value * scale))

    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((s(64), s(64), s(960), s(960)), radius=s(210), fill="#101A2C")
    draw.rounded_rectangle((s(84), s(84), s(940), s(940)), radius=s(190), outline="#2A3B57", width=s(8))

    cx = cy = size / 2
    outer = 410 * scale
    inner_circle = 168 * scale
    hub = 92 * scale
    for center in (270, 30, 150):
        start = center - 30
        end = center + 30
        draw.pieslice((cx - outer, cy - outer, cx + outer, cy + outer), start=start, end=end, fill="#FBBF24")
    draw.ellipse((cx - inner_circle, cy - inner_circle, cx + inner_circle, cy + inner_circle), fill="#101A2C")
    draw.ellipse((cx - hub, cy - hub, cx + hub, cy + hub), fill="#FBBF24")
    return image


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    assets = root / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    icon = render_icon(1024)
    icon.save(assets / "dosimeter.png")
    icon.save(
        assets / "dosimeter.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(assets / "dosimeter.ico")


if __name__ == "__main__":
    main()

