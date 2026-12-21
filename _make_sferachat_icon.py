# -*- coding: utf-8 -*-
"""«СфераЧат» — новая флагманская иконка уровня Truba/Telegram.

Спецификация:
- Фон: насыщенный диагональный градиент deep royal blue #1E3A8A -> #2563EB -> #0284C7
  с тонким мягким верхним световым бликом (без тёмных рамок и мелкого шума).
- Центр: гладкая белая сфера-облако #FFFFFF с мягкой объёмной тенью;
  внутри — лаконичный минималистичный символ связи (две узловые точки, соединённые
  дугами/линиями, без звёздочек и лишних эффектов).
- Рендер каркаса на 2048x2048, затем LANCZOS-сглаживание: icon_1024.png и 5 ic_launcher.png.
"""

import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageChops

BASE  = os.path.join(os.path.dirname(os.path.abspath(__file__)), "altsvyaz", "app", "res")
BASE2 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "android-altsvyaz", "app", "res")
SITEBASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "altsvyaz")

HI = 2048


def _gradient(size):
    """Диагональный градиент: ТЛ #1E3A8A -> сапфир #2563EB -> ПН #0284C7."""
    top = np.array([0x1E, 0x3A, 0x8A], dtype=float)
    mid = np.array([0x25, 0x63, 0xEB], dtype=float)
    bot = np.array([0x02, 0x84, 0xC7], dtype=float)
    yy, xx = np.mgrid[0:size, 0:size]
    t = (xx + yy) / (2.0 * (size - 1))
    arr = np.zeros((size, size, 4), dtype=np.uint8)
    for ch in range(3):
        seg = np.where(
            t < 0.5,
            top[ch] + (mid[ch] - top[ch]) * (t / 0.5),
            mid[ch] + (bot[ch] - mid[ch]) * ((t - 0.5) / 0.5),
        )
        arr[:, :, ch] = np.clip(seg, 0, 255)
    arr[:, :, 3] = 255
    return arr


def _top_highlight(size):
    """Тонкий мягкий верхний световой блик поверх градиента."""
    gl = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(gl)
    gd.ellipse([-0.15 * size, -0.42 * size, 1.15 * size, 0.55 * size], fill=(255, 255, 255, 55))
    gl = gl.filter(ImageFilter.GaussianBlur(radius=size * 0.12))
    return gl


def _rounded_mask(size, frac):
    """Платформенная маска со скруглением углов."""
    r = int(size * frac)
    m = Image.new("L", (size, size), 0)
    md = ImageDraw.Draw(m)
    md.rounded_rectangle([0, 0, size - 1, size - 1], radius=r, fill=255)
    m = m.filter(ImageFilter.GaussianBlur(radius=size * 0.012))
    return m


def _sphere_cloud(size, cx, cy, w, h):
    """Гладкая белая сфера-облако с мягкой объёмной тенью."""
    width, height = w, h
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    dr = ImageDraw.Draw(layer)
    rx, ry = width / 2.0, height / 2.0

    # Тень под облаком (смещена вниз, мягко размыта)
    shadow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.ellipse([cx - rx * 1.04, cy - ry * 0.66 + height * 0.06,
                cx + rx * 1.04, cy + ry * 1.06 + height * 0.06], fill=(0, 0, 0, 90))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=size * 0.028))
    layer.alpha_composite(shadow)

    # Основное белое тело: эллипс + две мягкие "вершины" облака
    body = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bd = ImageDraw.Draw(body)
    bd.ellipse([cx - rx, cy - ry * 0.62, cx + rx, cy + ry * 1.02], fill=(255, 255, 255, 255))
    # левая вершина
    bd.ellipse([cx - rx * 1.10, cy - ry * 0.75, cx - rx * 0.18, cy + ry * 0.25], fill=(255, 255, 255, 255))
    # правая вершина
    bd.ellipse([cx + rx * 0.14, cy - ry * 0.80, cx + rx * 1.08, cy + ry * 0.28], fill=(255, 255, 255, 255))
    # центральный бугор вверх
    bd.ellipse([cx - rx * 0.55, cy - ry * 1.0, cx + rx * 0.55, cy + ry * 0.30], fill=(255, 255, 255, 255))
    body = body.filter(ImageFilter.GaussianBlur(radius=size * 0.008))
    layer.alpha_composite(body)

    # мягкая нижняя тень на самом облаке (объём)
    shade = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    sd2 = ImageDraw.Draw(shade)
    sd2.ellipse([cx - rx * 0.95, cy + ry * 0.42, cx + rx * 0.95, cy + ry * 1.02],
                fill=(70, 110, 180, 40))
    shade = shade.filter(ImageFilter.GaussianBlur(radius=size * 0.03))
    layer.alpha_composite(shade)
    return layer


def _link_symbol(size, cx, cy, r):
    """Минималистичный символ связи: три узла, соединённые в замкнутую сеть.

    Два нижних узла и один верхний, связанные тремя линиями, — без лишних
    деталей и «хвостов», читается в любом размере.
    """
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    dr = ImageDraw.Draw(layer)
    blue = (37, 99, 235, 255)        # #2563EB
    deep = (29, 78, 216, 255)        # #1D4ED8

    lw = max(6, int(size * 0.013))
    # узлы
    left = (cx - r * 0.62, cy + r * 0.48)
    right = (cx + r * 0.62, cy + r * 0.48)
    top = (cx, cy - r * 0.58)

    # рёбра замкнутой сети (треугольник)
    dr.line([left, right], fill=deep, width=lw)
    dr.line([left, top], fill=deep, width=lw)
    dr.line([right, top], fill=deep, width=lw)

    # узлы-точки
    for (x, y), rad in [((left[0], left[1]), r * 0.17), ((right[0], right[1]), r * 0.17),
                        ((top[0], top[1]), r * 0.17)]:
        dr.ellipse([x - rad, y - rad, x + rad, y + rad], fill=blue)
        hr = rad * 0.4
        dr.ellipse([x - hr + rad * 0.12, y - hr + rad * 0.12,
                    x + hr + rad * 0.12, y + hr + rad * 0.12], fill=(255, 255, 255, 230))
    return layer


def make_canvas(size):
    bg_arr = _gradient(size)
    bg = Image.fromarray(bg_arr, "RGBA")
    bg.alpha_composite(_top_highlight(size))

    cx, cy = size / 2.0, size / 2.0
    bw, bh = size * 0.88, size * 0.72

    cloud = _sphere_cloud(size, cx, cy - size * 0.02, bw, bh)
    bg.alpha_composite(cloud)

    # Символ связи внутри облака
    r = size * 0.29
    link = _link_symbol(size, cx, cy - size * 0.04, r)
    bg.alpha_composite(link)

    mask = _rounded_mask(size, 0.20)
    arr = np.asarray(bg, dtype=np.uint8).copy()
    arr[:, :, 3] = np.minimum(arr[:, :, 3], mask)
    out = Image.fromarray(arr, "RGBA").convert("RGB")
    return out


def downscale(img, size):
    return img.resize((size, size), Image.Resampling.LANCZOS)


def main():
    canvas = make_canvas(HI)

    out1024 = downscale(canvas, 1024)
    os.makedirs(BASE2, exist_ok=True)
    out1024.save(os.path.join(BASE2, "icon_1024.png"), "PNG")
    os.makedirs(SITEBASE, exist_ok=True)
    out1024.save(os.path.join(SITEBASE, "icon_1024.png"), "PNG")

    sizes = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
    for folder, px in sizes.items():
        out = downscale(canvas, px)
        for base in (BASE, BASE2):
            d = os.path.join(base, f"mipmap-{folder}")
            os.makedirs(d, exist_ok=True)
            out.save(os.path.join(d, "ic_launcher.png"), "PNG")
    print("OK: icon_1024.png + 5 ic_launcher.png (BASE, BASE2) сгенерированы.")


if __name__ == "__main__":
    main()