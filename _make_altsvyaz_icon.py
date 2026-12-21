# -*- coding: utf-8 -*-
"""Премиальная иконка «АльтСвязь» (финальная, numpy):
- диагональный градиент #090D1A -> #1E40AF через линейную интерполяцию numpy
- тонкая светящаяся золотая окантовка
- бело-синее диалоговое облако с залитым хвостиком (всё по центру)
- золотая волна связи (3 дуги) + четырёхлучевая диагональная искра ИИ
Генерирует icon_1024.png + mipmap-mdpi..xxxhdpi.
"""
import math
import os
import random
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "altsvyaz", "app", "res")
OUT_LOGO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "altsvyaz", "icon_1024.png")

C1 = np.array([9, 13, 26], dtype=float)      # глубокий космос
C2 = np.array([30, 64, 175], dtype=float)    # электрический сапфир #1E40AF
GOLD = (251, 191, 36)
GOLD_D = (245, 158, 11)


def _diag_gradient_arr(size, angle_deg=30):
    """RGBA-массив (size,size,4) с плавным диагональным градиентом.
    t растёт от верхнего-левого (космос) к нижнему-правому (сапфир)."""
    yy, xx = np.mgrid[0:size, 0:size]
    # проекция на диагональное направление
    t = (xx + yy) / (2.0 * (size - 1))
    # слабый излом, чтобы верхний-левый угол был тёмным дольше
    t = np.clip(t * 1.18 - 0.06, 0.0, 1.0)
    arr = np.zeros((size, size, 4), dtype=np.uint8)
    for ch in range(3):
        arr[:, :, ch] = np.uint8(C1[ch] + (C2[ch] - C1[ch]) * t)
    arr[:, :, 3] = 255
    return arr


def _rounded_mask(size, radius_frac):
    mask = Image.new("L", (size, size), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(size * radius_frac), fill=255)
    return np.asarray(mask, dtype=np.uint8)


def make_icon(size: int, out_path: str):
    s = size / 512.0
    # ---- фон: numpy-градиент ----
    bg = _diag_gradient_arr(size, angle_deg=30)

    # ---- звёздная пыль (точечные светлые вкрапления, numpy) ----
    # ---- звёздная пыль (точечные светлые вкрапления, numpy) ----
    n_stars = int(size * size / 2600)
    xs = np.random.RandomState(5).randint(0, size - 1, n_stars)
    ys = np.random.RandomState(7).randint(0, size - 1, n_stars)
    for idx in range(n_stars):
        a = int(np.random.RandomState(idx + 1).randint(5, 22))
        x, y = int(xs[idx]), int(ys[idx])
        bg[y, x, 0] = min(255, bg[y, x, 0] + a)
        bg[y, x, 1] = min(255, bg[y, x, 1] + a)
        bg[y, x, 2] = min(255, bg[y, x, 2] + a)

    # ---- золотая светящаяся окантовка ----
    ring = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    inset = int(size * 0.055)
    for w in range(max(4, int(13 * s)), 0, -1):
        alpha = int(230 * (1 - w / max(4, int(13 * s))))
        rd.rounded_rectangle([inset, inset, size - 1 - inset, size - 1 - inset],
                             radius=int(size * 0.21), outline=GOLD + (alpha,), width=w)
    ring = ring.filter(ImageFilter.GaussianBlur(radius=max(1.5, 3.5 * s)))
    ring_arr = np.asarray(ring, dtype=np.uint8)

    # ---- диалоговое облако (векторное, по центру) ----
    cloud = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    cd = ImageDraw.Draw(cloud)
    cx, cy = size * 0.5, size * 0.46
    bw, bh = size * 0.60, size * 0.42
    left, top = cx - bw / 2, cy - bh / 2
    right, bottom = cx + bw / 2, cy + bh / 2
    cd.rounded_rectangle([left, top, right, bottom], radius=int(bh / 2), fill=(255, 255, 255, 255))
    # залитый хвостик
    cd.polygon([(cx - bw * 0.16, bottom), (cx, bottom + bh * 0.5), (cx + bw * 0.16, bottom)],
               fill=(255, 255, 255, 255))
    cloud_mask = cloud.split()[3]

    # холодный градиент облака
    grad = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    c_t = (219, 234, 254)
    c_b = (66, 133, 244)
    span = int(bottom + bh * 0.6) - int(top)
    for y in range(int(top), int(bottom + bh * 0.6)):
        tt = (y - top) / max(1.0, span)
        r = int(c_t[0] + (c_b[0] - c_t[0]) * tt)
        g = int(c_t[1] + (c_b[1] - c_t[1]) * tt)
        b = int(c_t[2] + (c_b[2] - c_t[2]) * tt)
        gd.line([(0, y), (size, y)], fill=(r, g, b, 255))
    grad.putalpha(cloud_mask)

    # --- svязь: собираем compleтную RGBA иконку ----
    # Композиция: bg -> ring -> облако(halo+grad) -> волна -> искра -> маска
    img = Image.fromarray(bg, "RGBA")
    img.alpha_composite(ring)

    halo = grad.filter(ImageFilter.GaussianBlur(radius=max(8, 16 * s)))
    halo.putalpha(halo.split()[3].point(lambda p: int(p * 0.6)))
    img.alpha_composite(halo)
    img.alpha_composite(grad)

    # ---- золотая волна (3 дуги) ----
    d = ImageDraw.Draw(img)
    wx, wy = cx, cy
    for rr in [0.14, 0.22, 0.30]:
        rad = rr * size
        d.arc([wx - rad, wy - rad * 0.85, wx + rad, wy + rad * 0.85],
              start=-28, end=28, fill=GOLD + (255,), width=max(2, int(7 * s)))

    # ---- четырёхлучевая диагональная искра ----
    sx, sy = cx, cy
    arm = 0.20 * size
    spark = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    spd = ImageDraw.Draw(spark)
    for ang in [45, 135, 225, 315]:
        rad = math.radians(ang)
        x1 = sx + math.cos(rad) * arm
        y1 = sy + math.sin(rad) * arm
        steps = 14
        for k in range(steps):
            t0, t1 = k / steps, (k + 1) / steps
            xa = sx + (x1 - sx) * t0
            ya = sy + (y1 - sy) * t0
            xb = sx + (x1 - sx) * t1
            yb = sy + (y1 - sy) * t1
            alpha = int(255 * (0.45 + 0.55 * (1 - k / steps)))
            spd.line([xa, ya, xb, yb], fill=GOLD + (alpha,), width=max(2, int(9 * s)))
    core_r = max(4, int(0.045 * size))
    spd.ellipse([sx - core_r, sy - core_r, sx + core_r, sy + core_r], fill=(255, 236, 160, 255))
    shimmer = spark.filter(ImageFilter.GaussianBlur(radius=max(2, 4.5 * s)))
    shimmer.putalpha(shimmer.split()[3].point(lambda p: int(p * 0.6)))
    img.alpha_composite(shimmer)
    img.alpha_composite(spark)

    # ---- скругление углов ----
    mask = _rounded_mask(size, 0.21)
    arr = np.asarray(img, dtype=np.uint8).copy()
    arr[:, :, 3] = np.minimum(arr[:, :, 3], mask)

    final = Image.fromarray(arr, "RGBA")
    out = Image.new("RGBA", (size, size), (9, 13, 26, 255))
    out.alpha_composite(final)
    out.convert("RGB").save(out_path, "PNG")


def main():
    make_icon(1024, OUT_LOGO)
    sizes = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
    for folder, px in sizes.items():
        out = os.path.join(BASE, f"mipmap-{folder}", "ic_launcher.png")
        make_icon(px, out)
    print("Иконка АльтСвязь (финальная) сгенерирована.")


if __name__ == "__main__":
    main()