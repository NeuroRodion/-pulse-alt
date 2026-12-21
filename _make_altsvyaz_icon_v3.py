# -*- coding: utf-8 -*-
"""«АльтСвязь» — оригинальная фирменная иконка уровня MAX (numpy + Pillow).

Спецификация:
- Фон: чистый диагональный градиент #1E3A8A -> #2563EB -> #06B6D4
  с тонким мягким верхним световым бликом (без тёмных рамок и мелкого шума).
- Центр: крупное идеально сбалансированное белое 3D-облако диалога #FFFFFF
  с мягкой объёмной тенью; внутри аккуратно прорезан силуэт буквы «А» /
  восходящего импульса связи.
- Правый верхний угол облака: объёмная золотая четырёхлучевая искра ИИ
  #FDE047 -> #F59E0B с мягкой тенью.

Рендер каркаса выполняется на 2048x2048, затем LANCZOS-сглаживанием
получаются 1024x1024 (icon_1024.png) и все 5 ic_launcher.png.
"""

import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "altsvyaz", "app", "res")
BASE2 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "android-altsvyaz", "app", "res")
SITEBASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "altsvyaz")

HI = 2048  # каркас рендерится на 2048 откуда затем сглаживание LANCZOS


def _gradient(size):
    """Диагональный градиент: ТЛ #1E3A8A -> сапфир #2563EB -> ПН #06B6D4."""
    top = np.array([0x1E, 0x3A, 0x8A], dtype=float)
    mid = np.array([0x25, 0x63, 0xEB], dtype=float)
    bot = np.array([0x06, 0xB6, 0xD4], dtype=float)
    yy, xx = np.mgrid[0:size, 0:size]
    # t от 0 (верх-лево) до 1 (низ-право)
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
    """Тонкий мягкий блик сверху поверх градиента."""
    gl = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(gl)
    # эллиптическая дымка сверху
    gd.ellipse(
        [-0.15 * size, -0.42 * size, 1.15 * size, 0.55 * size],
        fill=(255, 255, 255, 60),
    )
    gl = gl.filter(ImageFilter.GaussianBlur(radius=size * 0.12))
    return gl


def _cloud_shadow(size, cx, cy, bw, bh, tail):
    """Мягкая объёмная тень под облаком."""
    sh = Image.new("L", (size, size), 0)
    sd = ImageDraw.Draw(sh)
    sd.rounded_rectangle(
        [cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2],
        radius=bh / 2.2, fill=140,
    )
    sd.polygon(
        [(cx - bw * 0.16, cy + bh / 2), (cx, cy + bh / 2 + tail),
         (cx + bw * 0.16, cy + bh / 2)], fill=140,
    )
    sh = sh.filter(ImageFilter.GaussianBlur(radius=size * 0.045))
    # смещаем тень чуть вниз-вправо
    shift = Image.new("L", (size, size), 0)
    shift.paste(sh, (int(size * 0.02), int(size * 0.03)))
    col = Image.new("RGBA", (size, size), (2, 8, 30, 255))
    col.putalpha(shift.point(lambda p: int(p * 0.55)))
    return col


def _cloud(size, cx, cy, bw, bh, tail):
    """Белое «3D»-облако диалога с лёгкой собственной тонировкой и тайлом."""
    cloud = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    mask = Image.new("L", (size, size), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle(
        [cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2],
        radius=bh / 2.2, fill=255,
    )
    md.polygon(
        [(cx - bw * 0.16, cy + bh / 2), (cx, cy + bh / 2 + tail),
         (cx + bw * 0.16, cy + bh / 2)], fill=255,
    )
    # собственный вертикальный градиент белого (почти белый сверху -> мягкий голубоватый снизу)
    body = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bd = ImageDraw.Draw(body)
    c_top = (255, 255, 255)
    c_bot = (222, 239, 252)
    top_y, bot_y = cy - bh / 2, cy + bh / 2 + tail
    span = max(1, bot_y - top_y)
    for y in range(int(top_y), int(bot_y) + 1):
        tt = (y - top_y) / float(span)
        bd.line(
            [(0, y), (size, y)],
            fill=tuple(int(c_top[i] + (c_bot[i] - c_top[i]) * tt) for i in range(3)) + (255,),
        )
    body.putalpha(mask)
    # тонкая светлая окантовка (правый-нижний край) для объёма
    edge = mask.filter(ImageFilter.GaussianBlur(radius=size * 0.008))
    dark = Image.new("RGBA", (size, size), (180, 212, 245, 120))
    dark.putalpha(edge.point(lambda p: min(255, int(p * 0.0))))  # без тёмного борта
    cloud.alpha_composite(body)
    # лёгкая внутренняя тень у нижнего края для объёмности
    inner = mask.filter(ImageFilter.MaxFilter(9)).filter(
        ImageFilter.GaussianBlur(radius=size * 0.03)
    )
    sh = Image.new("RGBA", (size, size), (90, 140, 210, 90))
    sh.putalpha(inner.point(lambda p: int((p / 255.0) * 60)))
    cloud.alpha_composite(sh, (0, int(size * 0.01)))
    return cloud, mask


def _letter_a(size, cx, cy, h):
    """Прорезанный в облаке силуэт буквы «А» / восходящего импульса связи.

    Возвращает L-маску (255 = область выреза, показывает фон).
    """
    w = h * 0.74
    apex = (cx, cy - h / 2)
    bar_y = cy + h * 0.18
    return _a_path(size, apex, cx, w, h, bar_y, cy)


def _a_path(size, apex, cx, w, h, bar_y, cy):
    m = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(m)
    leg_w = w * 0.34
    bar_h = h * 0.11
    # Левая нога
    d.polygon(
        [apex, (cx - w * 0.42, cy + h / 2), (cx - w * 0.42 + leg_w, cy + h / 2),
         (cx + w * 0.02, cy - h * 0.18)], fill=255,
    )
    # Правая нога (симметрия)
    d.polygon(
        [apex, (cx - w * 0.02, cy - h * 0.18), (cx + w * 0.42 - leg_w, cy + h / 2),
         (cx + w * 0.42, cy + h / 2)], fill=255,
    )
    # Макушка («А» с плоской/острой вершиной)
    d.polygon([(cx - w * 0.12, cy - h * 0.22), apex, (cx + w * 0.12, cy - h * 0.22)], fill=255)
    # Перекладина
    d.rounded_rectangle(
        [cx - w * 0.30, bar_y - bar_h / 2, cx + w * 0.30, bar_y + bar_h / 2],
        radius=bar_h / 2, fill=255,
    )
    return m


def _spark(size, sx, sy, arm, core_r):
    """Объёмная золотая четырёхлучевая искра ИИ с мягкой тенью."""
    spark = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    sd = ImageDraw.Draw(spark)
    gold = (253, 224, 71)
    gold_d = (245, 158, 11)
    for ang in [45, 135, 225, 315]:
        rad = np.radians(ang)
        ex = sx + np.cos(rad) * arm
        ey = sy + np.sin(rad) * arm
        steps = 20
        for k in range(steps):
            t0, t1 = k / steps, (k + 1) / steps
            xa = sx + (ex - sx) * t0
            ya = sy + (ey - sy) * t0
            xb = sx + (ex - sx) * t1
            yb = sy + (ey - sy) * t1
            f = k / steps  # 0 у центра -> ближе к концу
            grad = [int(gold[i] + (gold_d[i] - gold[i]) * f) for i in range(3)]
            alpha = int(255 * (1.0 - 0.55 * f))
            w = int((6.5 - 3.5 * f) * size / 512.0) + 1
            sd.line([xa, ya, xb, yb], fill=tuple(grad) + (alpha,), width=w)
    # яркое ядро
    sd.ellipse([sx - core_r, sy - core_r, sx + core_r, sy + core_r], fill=(255, 245, 190, 255))
    # тень искры + свечение
    return spark


def _rounded_mask(size, radius_frac):
    mask = Image.new("L", (size, size), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(size * radius_frac), fill=255)
    return mask


def make_canvas(S):
    size = S
    bg = Image.fromarray(_gradient(size), "RGBA")
    bg.alpha_composite(_top_highlight(size))

    # Пропорции композиции
    cx, cy = size * 0.5, size * 0.47
    bw, bh = size * 0.63, size * 0.40
    tail = size * 0.12

    # тень под облаком
    bg.alpha_composite(_cloud_shadow(size, cx, cy + size * 0.01, bw, bh, tail))

    cloud, cmask = _cloud(size, cx, cy, bw, bh, tail)

    # ---- Буква «А» / импульс связи (прорезь показывает фон) ----
    ah = bh * 0.60
    amask = _letter_a(size, cx, cy + bh * 0.04, ah)
    # скругляем края выреза мягко
    amask = amask.filter(ImageFilter.GaussianBlur(radius=size * 0.004))
    # вырез: удаляем облако, оставляем фон
    inv = Image.eval(amask, lambda p: 255 - p)
    from PIL import ImageChops
    newalpha = ImageChops.multiply(cloud.split()[3], inv)
    cloud.putalpha(newalpha)

    bg.alpha_composite(cloud)

    # ---- Искра ИИ в правом верхнем углу облака ----
    sx, sy = cx + bw * 0.30, cy - bh * 0.26
    arm = bh * 0.30
    spk = _spark(size, sx, sy, arm, max(4, int(size * 0.018)))
    # мягкая тень искры
    spk_shadow = spk.split()[3].filter(ImageFilter.GaussianBlur(radius=size * 0.02))
    shcol = Image.new("RGBA", (size, size), (90, 40, 0, 0))
    shcol.putalpha(spk_shadow.point(lambda p: int((p / 255.0) * 70)))
    bg.alpha_composite(shcol, (int(size * 0.006), int(size * 0.010)))
    # мягкое свечение
    glow = spk.filter(ImageFilter.GaussianBlur(radius=size * 0.015))
    glow.putalpha(glow.split()[3].point(lambda p: int(p * 0.5)))
    bg.alpha_composite(glow)
    bg.alpha_composite(spk)

    # ---- скругление углов (платформенная маска) ----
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
    out1024.save(os.path.join(BASE2, "icon_1024.png"), "PNG")
    out1024.save(SITEBASE + os.sep + "icon_1024.png", "PNG")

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