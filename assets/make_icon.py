"""生成窗口与托盘共用的应用图标：紫色圆角底 + 白色钥匙。"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
HI = 1024


def _lerp(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _squircle(size: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    inset = max(1, int(size * 0.015))
    radius = int(size * 0.28)
    draw.rounded_rectangle((inset, inset, size - 1 - inset, size - 1 - inset), radius=radius, fill=255)

    top = (125, 111, 255)
    bottom = (79, 58, 214)
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    pix = image.load()
    alpha = mask.load()
    for y in range(size):
        color = _lerp(top, bottom, y / (size - 1))
        for x in range(size):
            a = alpha[x, y]
            if a:
                pix[x, y] = (*color, a)
    return image


def _key_layer(size: int) -> Image.Image:
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    white = (255, 255, 255, 255)
    cy = int(size * 0.50)
    bow_cx = int(size * 0.40)
    bow_r = int(size * 0.155)
    hole_r = int(size * 0.072)
    shaft_h = int(size * 0.072)
    shaft_right = int(size * 0.78)
    tooth_w = int(size * 0.07)
    tooth_drop = int(size * 0.115)

    shaft_top = cy - shaft_h // 2
    shaft_bottom = cy + shaft_h // 2
    draw.rounded_rectangle(
        (bow_cx, shaft_top, shaft_right, shaft_bottom),
        radius=shaft_h // 2,
        fill=white,
    )
    draw.ellipse((bow_cx - bow_r, cy - bow_r, bow_cx + bow_r, cy + bow_r), fill=white)

    tooth_top = shaft_bottom - int(size * 0.012)
    gap = int(size * 0.02)
    second_left = shaft_right - tooth_w
    first_left = second_left - gap - tooth_w
    for left in (first_left, second_left):
        draw.rounded_rectangle(
            (left, tooth_top, left + tooth_w, tooth_top + tooth_drop),
            radius=max(2, tooth_w // 4),
            fill=white,
        )

    hole = Image.new("L", (size, size), 0)
    ImageDraw.Draw(hole).ellipse(
        (bow_cx - hole_r, cy - hole_r, bow_cx + hole_r, cy + hole_r),
        fill=255,
    )
    # 钥匙孔透出底色，不挖穿成透明。
    cleared = layer.copy()
    pix = cleared.load()
    hole_px = hole.load()
    for y in range(size):
        for x in range(size):
            if hole_px[x, y]:
                pix[x, y] = (0, 0, 0, 0)
    return cleared


def render(size: int = HI) -> Image.Image:
    base = _squircle(size)
    key = _key_layer(size)
    base.alpha_composite(key)
    return base


def main() -> None:
    master = render(HI)
    png = master.resize((256, 256), Image.Resampling.LANCZOS)
    png_path = ROOT / "app.png"
    png.save(png_path, format="PNG")

    sizes = [16, 24, 32, 48, 64, 128, 256]
    icons = [master.resize((size, size), Image.Resampling.LANCZOS) for size in sizes]
    ico_path = ROOT / "app.ico"
    icons[-1].save(ico_path, format="ICO", sizes=[(size, size) for size in sizes], append_images=icons[:-1])

    public = ROOT.parent / "frontend" / "public"
    public.mkdir(parents=True, exist_ok=True)
    png.save(public / "brand-mark.png", format="PNG")
    print(png_path)
    print(ico_path)


if __name__ == "__main__":
    main()
