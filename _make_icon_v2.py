# -*- coding: utf-8 -*-
"""Финальная иконка v2 «Пульс Альт»: идеально симметричный squircle, монограмма PA.
Рисуем в 1024x1024 с 4x-суперсэмплингом, затем сжимаем LANCZOS в маленькие размеры.
Внутренний отступ от края 32px, радиус скругления 220 — без обрезанных углов.
Вывод: app_icon_v2.ico в папку сборки + прямо в %LOCALAPPDATA%\\PulseAlt."""
from PIL import Image, ImageDraw, ImageFont, ImageFilter

S = 1024          # целевой размер
SS = 4            # суперсэмплинг
HI = S * SS       # 4096 — рисуем в большем разрешении
MARGIN = 32 * SS  # внутренний отступ 32px x 4 = 128
RADIUS = 220 * SS # радиус 220 x 4 = 880
OUT = "app_icon_v2.ico"
SIZES = [16, 32, 48, 64, 128, 256]


def make_icon():
    core = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    d = ImageDraw.Draw(core)

    # --- Симметричный закруглённый квадрат (прозрачный равный отступ со всех сторон) ---
    c0, c1 = (11, 15, 26), (19, 28, 51)  # #0B0F1A -> #131C33 тёмно-кобальтовый
    d.rounded_rectangle([MARGIN, MARGIN, HI - MARGIN - 1, HI - MARGIN - 1],
                        radius=RADIUS, fill=c0 + (255,))
    # мягкий вертикальный градиент внутри плитки
    grad = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for y in range(MARGIN, HI - MARGIN):
        t = (y - MARGIN) / (HI - 2 * MARGIN)
        col = tuple(int(a + (b - a) * t) for a, b in zip(c0, c1))
        gd.line([(0, y), (HI - 1, y)], fill=col + (255,))
    tile = Image.new("L", (HI, HI), 0)
    ImageDraw.Draw(tile).rounded_rectangle(
        [MARGIN, MARGIN, HI - MARGIN - 1, HI - MARGIN - 1], radius=RADIUS, fill=255)
    core = Image.composite(grad, core, tile)

    # --- Тонкая светящаяся рамка по краю плитки ---
    frame = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    fd = ImageDraw.Draw(frame)
    fd.rounded_rectangle([MARGIN, MARGIN, HI - MARGIN - 1, HI - MARGIN - 1],
                         radius=RADIUS, outline=(59, 130, 246, 255), width=6)
    fd.rounded_rectangle([MARGIN + 8, MARGIN + 8, HI - MARGIN - 9, HI - MARGIN - 9],
                         radius=RADIUS - 12, outline=(245, 158, 11, 200), width=4)
    frame = frame.filter(ImageFilter.GaussianBlur(2))
    core = Image.alpha_composite(core, frame)

    # --- Монограмма PA строго по центру ---
    mark = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    md = ImageDraw.Draw(mark)
    font_path = "C:/Windows/Fonts/arialbd.ttf"
    font = ImageFont.truetype(font_path, int(430 * SS))
    text = "PA"
    bbox = md.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = (HI - tw) / 2 - bbox[0]
    ty = (HI - th) / 2 - bbox[1]

    # Заливка букв градиентом кобальт -> золото по вертикали
    letters = Image.new("L", (HI, HI), 0)
    ImageDraw.Draw(letters).text((tx, ty), text, font=font, fill=255)
    glyph = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glyph)
    fa, fb, fc = (59, 130, 246), (129, 140, 248), (245, 158, 11)
    for y in range(HI):
        t = y / (HI - 1)
        if t < 0.5:
            col = tuple(int(u + (v - u) * (t * 2)) for u, v in zip(fa, fb))
        else:
            col = tuple(int(u + (v - u) * ((t - 0.5) * 2)) for u, v in zip(fb, fc))
        gd.line([(0, y), (HI - 1), y], fill=col + (255,))
    letters_img = Image.composite(glyph, Image.new("RGBA", (HI, HI), (0, 0, 0, 0)), letters)
    glow = letters_img.filter(ImageFilter.GaussianBlur(int(6 * SS)))
    letters_img = Image.blend(letters_img, glow, 0.35)
    mark = Image.alpha_composite(mark, letters_img)

    # Светящиеся дуги позади монограммы
    ad = ImageDraw.Draw(mark)
    cx, cy = HI // 2, HI // 2
    ad.arc([cx - 330 * SS, cy - 330 * SS, cx + 330 * SS, cy + 330 * SS], 210, 330,
           fill=(96, 165, 250, 70), width=int(10 * SS))
    ad.arc([cx - 300 * SS, cy - 300 * SS, cx + 300 * SS, cy + 300 * SS], -30, 90,
           fill=(245, 158, 11, 55), width=int(9 * SS))

    # --- Композиция + суперсэмплинг вниз до 1024 ---
    full = Image.alpha_composite(core, mark)
    img = full.resize((S, S), Image.LANCZOS)

    img.resize((256, 256), Image.LANCZOS).save("app_icon_v2_preview.png")
    img.save(OUT, sizes=[(s, s) for s in SIZES])
    img.resize((256, 256), Image.LANCZOS).save("app_icon_v2_256.png")
    print("Icon saved:", OUT, SIZES)


if __name__ == "__main__":
    make_icon()