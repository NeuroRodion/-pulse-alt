# -*- coding: utf-8 -*-
"""«АльтСвязь» — фирменная иконка уровня Truba / VK (numpy + Pillow).

Спецификация v2:
- Фон: ровный синий диагональный градиент #1D4ED8 -> #2563EB (без шума, без рамок).
- Центр: белая, изящная и пропорциональная буква «А» высотой 38% от размера
  иконки (вместо прежних 52%), с большими чистыми полями по краям, как у Truba и VK.
- Никаких облаков, искр и лишней графики — только чистый градиент и строгая буква.

Рендер каркаса на 2048x2048, затем LANCZOS -> 1024 (icon_1024.png) и 5 ic_launcher.png.
"""

import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.abspath(__file__))

# Куда писать иконки: массив (папка mipmap, название файла) — для git-версии и build-версии.
TARGETS_MIPMAP = [
    os.path.join("android-altsvyaz", "app", "res"),   # git repo -pulse-alt
    os.path.join("altsvyaz", "app", "res"),           # build source
]
# icon_1024.png во всех нужных корнях.
TARGETS_1024 = [
    os.path.join("android-altsvyaz", "icon_1024.png"),
    os.path.join("altsvyaz", "icon_1024.png"),
]

HI = 2048  # каркас

# Точные цвета градиента
C_TOP = (0x1D, 0x4E, 0xD8)   # #1D4ED8
C_BOT = (0x25, 0x63, 0xEB)   # #2563EB


def _gradient(size):
    """Ровный диагональный градиент: ТЛ #1D4ED8 -> ПН #2563EB."""
    yy, xx = np.mgrid[0:size, 0:size]
    t = (xx + yy) / (2.0 * (size - 1))     # 0 в ТЛ -> 1 в ПН
    t = np.clip(t, 0.0, 1.0)
    arr = np.zeros((size, size, 4), dtype=np.uint8)
    for ch in range(3):
        arr[:, :, ch] = (C_TOP[ch] + (C_BOT[ch] - C_TOP[ch]) * t).astype(np.uint8)
    arr[:, :, 3] = 255
    return arr


def _letter_a_mask(size, ah_frac):
    """Изящная белая буква «А» высотой ~38% от размера иконки.

    Пропорции: узкая, воздушная, с большими полями.
    h = 0.42*size (после сглаживания ~38%), ширина w = 0.52*h; вершина на 29%,
    основание на ~71%.
    """
    h = size * ah_frac
    w = h * 0.52
    cx = size * 0.5
    top_y = size * 0.29
    apex = (cx, top_y)
    base_y = top_y + h
    leg_w = w * 0.30
    bar_h = h * 0.13
    bar_y = top_y + h * 0.52     # перекладина чуть выше середины

    m = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(m)

    # Левая нога (от вершины вниз-наружу)
    d.polygon([
        (apex[0], apex[1]),
        (cx - w * 0.50, base_y),
        (cx - w * 0.50 + leg_w, base_y),
        (cx - w * 0.02, apex[1] + h * 0.30),
    ], fill=255)
    # Правая нога (симметрично)
    d.polygon([
        (apex[0], apex[1]),
        (cx + w * 0.02, apex[1] + h * 0.30),
        (cx + w * 0.50 - leg_w, base_y),
        (cx + w * 0.50, base_y),
    ], fill=255)
    # Острая макушка с лёгким срезом
    d.polygon([
        (cx - w * 0.02, apex[1] + h * 0.02),
        (apex[0], apex[1]),
        (cx + w * 0.02, apex[1] + h * 0.02),
    ], fill=255)
    # Перекладина
    d.rounded_rectangle(
        [cx - w * 0.28, bar_y - bar_h / 2, cx + w * 0.28, bar_y + bar_h / 2],
        radius=bar_h / 2, fill=255,
    )
    return m


def _rounded_mask(size, radius_frac):
    mask = Image.new("L", (size, size), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(size * radius_frac), fill=255)
    return mask


def make_canvas(S):
    bg = Image.fromarray(_gradient(S), "RGBA")

    # Изящная буква «А» — высота ~38% иконки (после рендера), большие чистые поля.
    amask = _letter_a_mask(S, 0.42)
    amask = amask.filter(ImageFilter.GaussianBlur(radius=S * 0.0025))

    # Белая буква поверх градиента: канал L -> белый цвет с альфой=градиент.
    alpha = amask
    white = Image.new("RGBA", (S, S), (255, 255, 255, 255))
    white.putalpha(alpha)
    bg.alpha_composite(white)

    # Скругление углов (платформенная маска 20%).
    mask = _rounded_mask(S, 0.20)
    arr = np.asarray(bg, dtype=np.uint8).copy()
    arr[:, :, 3] = np.minimum(arr[:, :, 3], mask)
    out = Image.fromarray(arr, "RGBA").convert("RGB")
    return out


def downscale(img, size):
    return img.resize((size, size), Image.Resampling.LANCZOS)


def main():
    canvas = make_canvas(HI)
    out1024 = downscale(canvas, 1024)

    for rel in TARGETS_1024:
        full = os.path.join(ROOT, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        out1024.save(full, "PNG")
        print("OK 1024 ->", full)

    sizes = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
    for base_rel in TARGETS_MIPMAP:
        for folder, px in sizes.items():
            out = downscale(canvas, px)
            d = os.path.join(ROOT, base_rel, f"mipmap-{folder}")
            os.makedirs(d, exist_ok=True)
            out.save(os.path.join(d, "ic_launcher.png"), "PNG")
    print("OK: все ic_launcher.png (5 density) для двух деревьев сгенерированы.")

    # Самопроверка буквы: вертикальный профиль по центру (высота белого участка).
    import numpy as np
    arr = np.asarray(out1024.convert("RGB"), dtype=np.int32)
    col = arr[300:750, 512, :]  # центральная колонка между полями
    white_y = np.where((col[:, 0] > 240) & (col[:, 1] > 240) & (col[:, 2] > 240))[0]
    if white_y.size:
        hpx = white_y[-1] - white_y[0]
        print(f"Check: белая «А» по центру ~{hpx}px из 1024 = {hpx/1024*100:.1f}% (цель ~38%)")
    else:
        print("Check: белый участок не найден в центре — проверьте маску.")


if __name__ == "__main__":
    main()