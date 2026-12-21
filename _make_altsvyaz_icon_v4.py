# -*- coding: utf-8 -*-
"""«АльтСвязь» — фирменная иконка уровня Truba / VK (numpy + Pillow).

Спецификация v2 (вариант B):
- Фон: ровный синий диагональный градиент #1D4ED8 -> #2563EB (без шума, без рамок).
- Центр: крупная, уверенная белая буква «А» высотой ~48% (после рендера), ширина ~42%
  ширины холста, с равномерным штрихом и широкой перекладиной — читается хорошо даже
  на малых размеров, не мельчит и не выглядит хрупкой.
- Большие чистые поля по бокам, как у Truba и VK.

Рендер каркаса на 2048x2048, затем LANCZOS -> 1024 (icon_1024.png) и 5 ic_launcher.png.
"""

import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.abspath(__file__))

# Куда писать иконки: папки mipmap для git-версии и build-версии.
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


def _font_letter_mask(size, target_h, y_shift=0):
    """Рендер чистой буквы «А» шрифтом (Arial Bold), приведённый к высоте target_h.

    Гарантирует профессиональный глиф без артефактов, «ушек» и «шариков»,
    в стиле логотипов VK / Truba.
    """
    font_path = r"C:/Windows/Fonts/arialbd.ttf"
    fsize = int(size * 2)
    font = ImageFont.truetype(font_path, fsize)
    tmp = Image.new("L", (4, 4), 0)
    td = ImageDraw.Draw(tmp)
    bbox = td.textbbox((0, 0), "А", font=font)
    gh = bbox[3] - bbox[1]
    scale = target_h / gh if gh > 0 else 1.0
    font2 = ImageFont.truetype(font_path, int(fsize * scale))
    m = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(m)
    bb2 = d.textbbox((0, 0), "А", font=font2)
    tw = bb2[2] - bb2[0]
    th = bb2[3] - bb2[1]
    x = (size - tw) / 2 - bb2[0]
    y = (size - th) / 2 - bb2[1] + y_shift
    d.text((x, y), "А", font=font2, fill=255)
    return m


def _rounded_mask(size, radius_frac):
    mask = Image.new("L", (size, size), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(size * radius_frac), fill=255)
    return mask


def make_canvas(S):
    bg = Image.fromarray(_gradient(S), "RGBA")

    # Крупная чистая буква «А» из шрифта (высота ~49% иконки, классические пропорции).
    amask = _font_letter_mask(S, S * 0.49)
    amask = amask.filter(ImageFilter.GaussianBlur(radius=S * 0.0012))

    # Белая буква поверх градиента.
    white = Image.new("RGBA", (S, S), (255, 255, 255, 255))
    white.putalpha(amask)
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

    # Самопроверка: вертикальный профиль по центру.
    arr = np.asarray(out1024.convert("RGB"), dtype=np.int32)
    col = arr[200:850, 512, :]
    white_y = np.where((col[:, 0] > 240) & (col[:, 1] > 240) & (col[:, 2] > 240))[0]
    if white_y.size:
        hpx = white_y[-1] - white_y[0]
        print(f"Check: белая «А» по центру ~{hpx}px из 1024 = {hpx/1024*100:.1f}%")
    else:
        print("Check: белый участок не найден в центре — проверьте маску.")


if __name__ == "__main__":
    main()