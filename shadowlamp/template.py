"""Plantilla en blanco con los 4 sectores (X por las esquinas de la caja) para colocar la silueta."""
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .geometry import INNER_HALF_X, INNER_HALF_Y, BOX_HALF, corner_angle_deg

COL = {"izquierda": (214, 69, 65), "derecha": (52, 120, 214), "superior": (60, 160, 90), "inferior": (235, 150, 40)}


def _font(sz, bold=False):
    p = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    try:
        return ImageFont.truetype(p, sz)
    except Exception:
        return ImageFont.load_default()


def make_template(path, a=INNER_HALF_X, b=INNER_HALF_Y, half=1000.0, size=900):
    phi = corner_angle_deg(a, b)
    mm = 2 * half / size
    px = lambda x, y: (size / 2 + x / mm, size / 2 - y / mm)
    tint = {k: tuple(int(255 - (255 - c) * 0.22) for c in v) for k, v in COL.items()}
    img = Image.new("RGB", (size, size), "white")
    d = ImageDraw.Draw(img)
    R = half * 1.6

    def corner(sx, sy):
        ang = np.arctan2(sy * b, sx * a)
        return np.cos(ang) * R, np.sin(ang) * R

    P = lambda pts: [px(*p) for p in pts]
    d.polygon(P([(0, 0), corner(1, 1), corner(-1, 1)]), fill=tint["superior"])
    d.polygon(P([(0, 0), corner(1, -1), corner(-1, -1)]), fill=tint["inferior"])
    d.polygon(P([(0, 0), corner(1, 1), corner(1, -1)]), fill=tint["derecha"])
    d.polygon(P([(0, 0), corner(-1, 1), corner(-1, -1)]), fill=tint["izquierda"])
    for r in range(100, int(half) + 1, 100):
        d.ellipse([px(-r, r), px(r, -r)], outline=(170, 170, 170))
        if r < half:
            d.text(px(r - 6, -6), f"{r // 10}", fill=(110, 110, 110), font=_font(13), anchor="rt")
    for sx in (-1, 1):
        for sy in (-1, 1):
            d.line([px(0, 0), px(*corner(sx, sy))], fill=(30, 30, 30), width=3)
    d.line([px(-half, 0), px(half, 0)], fill=(150, 150, 150))
    d.line([px(0, -half), px(0, half)], fill=(150, 150, 150))
    d.rectangle([px(-BOX_HALF[0], BOX_HALF[1]), px(BOX_HALF[0], -BOX_HALF[1])], outline=(0, 0, 0), width=2, fill="white")
    d.ellipse([px(-7, 7), px(7, -7)], fill=(255, 255, 0), outline=(0, 0, 0))
    wide, tall = f"sector de {180 - 2 * phi:.0f}°", f"sector de {2 * phi:.0f}°"
    lab = lambda x, y, t, s, c, dy: (d.text(px(x, y), t, fill=COL[c], font=_font(24, True), anchor="mm", align="center"),
                                     d.text(px(x, y - dy), s, fill=(40, 40, 40), font=_font(17), anchor="mm"))
    lab(0, 640, "PARED SUPERIOR", wide, "superior", 70)
    lab(0, -640, "PARED INFERIOR", wide, "inferior", 70)
    lab(-690, 190, "PARED\nIZQUIERDA", tall, "izquierda", 105)
    lab(690, 190, "PARED\nDERECHA", tall, "derecha", 105)
    d.text(px(-72, 28), "punto focal (LED) →", fill=(0, 0, 0), font=_font(15), anchor="rm")
    img.save(path)
    return path
