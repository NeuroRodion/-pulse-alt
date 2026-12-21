# -*- coding: utf-8 -*-
"""Генерация 5 промо-карточек (1080x1920) для витрины RuStore «АльтСвязь».
Глубокий космически-сапфировый стиль, золотые акценты, объёмный 3D-макет смартфона.
Без упоминаний PRO/подписок/оплат."""
import os
from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = r"C:\Users\Admin\Documents\altsvyaz\rustore-promo"
os.makedirs(OUT, exist_ok=True)

W, H = 1080, 1920

FONT_DIR = r"C:\Windows\Fonts"
def font(base, size):
    return ImageFont.truetype(os.path.join(FONT_DIR, base), size)

SANS = lambda s: font("arial.ttf", s)
SANS_B = lambda s: font("arialbd.ttf", s)
BOLD = lambda s: font("segoeuib.ttf", s)

# Фирменные цвета
BG_TOP = (9, 13, 26)        # #090D1A
BG_MID = (11, 18, 32)       # #0B1220
BG_BOT = (17, 34, 64)       # глубже сапфир
SAPPHIRE = (30, 64, 175)    # #1E40AF
SAPPHIRE_L = (59, 130, 246) # #3B82F6
CYAN = (6, 182, 212)        # #06B6D4
GOLD = (251, 191, 36)       # #FBBF24
GOLD_D = (245, 158, 11)     # #F59E0B
WHITE = (255, 255, 255)
TEXT2 = (148, 163, 184)     # #94A3B8
TEXT3 = (100, 116, 139)     # #64748B

def v_gradient(w, h, top, bottom):
    """Вертикальный градиент."""
    base = Image.new("RGB", (w, h), top)
    top_img = Image.new("RGB", (w, h), top)
    bot_img = Image.new("RGB", (w, h), bottom)
    mask = Image.new("L", (w, h))
    mdraw = ImageDraw.Draw(mask)
    for y in range(h):
        mdraw.line([(0, y), (w, y)], fill=int(255 * y / h))
    return Image.composite(top_img, bot_img, mask)

def radial_glow(w, h, cx, cy, radius, color):
    """Радиальное свечение."""
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(glow)
    steps = int(radius / 4)
    for i in range(steps, 0, -1):
        r = radius * i / steps
        alpha = int(60 * (1 - i / steps))
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color + (alpha,))
    return glow

def add_stars(base):
    """Мелкие звёзды."""
    import random
    random.seed(42)
    d = ImageDraw.Draw(base, "RGBA")
    for _ in range(140):
        x = random.randint(0, W - 1)
        y = random.randint(0, H - 1)
        r = random.choice([1, 1, 1, 2])
        a = random.randint(60, 160)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, a))
    return base

def soft_shadow(w, h, corners, color=(0, 0, 0, 180), blur=30, dx=0, dy=18):
    """Отбрасываемая тень под телефоном."""
    sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    sd.rounded_rectangle([dx, dy, dx + w, dy + h], corners, fill=color)
    sh = sh.filter(ImageFilter.GaussianBlur(blur))
    return sh

def rounded_mask(size, radius):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size[0], size[1]], radius, fill=255)
    return m

def draw_mic(d, cx, cy, r, fill):
    """Мини-микрофон: корпус + ножка."""
    w = r * 0.5
    d.rounded_rectangle([cx - w, cy - r * 0.7, cx + w, cy + r * 0.4], int(w / 2), fill=fill)
    d.line([cx - r * 0.3, cy + r * 0.5, cx + r * 0.3, cy + r * 0.5], fill=fill, width=2)
    d.line([cx, cy + r * 0.5, cx, cy + r * 0.9], fill=fill, width=2)
    d.arc([cx - r * 0.5, cy + r * 0.25, cx + r * 0.5, cy + r * 1.0],
          start=0, end=180, fill=fill, width=2)

def draw_spark(d, cx, cy, r, fill):
    """Искра ИИ."""
    d.polygon([(cx, cy - r), (cx + r * 0.3, cy - r * 0.25), (cx + r, cy),
               (cx + r * 0.3, cy + r * 0.25), (cx, cy + r),
               (cx - r * 0.3, cy + r * 0.25), (cx - r, cy),
               (cx - r * 0.3, cy - r * 0.25)], fill=fill)

def draw_send(d, cx, cy, r, fill):
    """Бумажный самолётик (отправить)."""
    d.polygon([(cx - r, cy - r * 0.6), (cx + r, cy), (cx - r, cy + r * 0.6),
               (cx - r * 0.2, cy), (cx - r, cy - r * 0.2)], fill=fill)

def draw_phone(base, cx, top_y, ph_w, ph_h):
    """Пиксель-арт Android-смартфона с небольшим 3D-наклоном (тень+блик)."""
    d = ImageDraw.Draw(base, "RGBA")

    # Тень
    shadow = soft_shadow(ph_w + 40, ph_h + 40, 40)
    base.alpha_composite(shadow, (cx - ph_w // 2 - 20, top_y - 20 + 16))

    # Корпус с градиентом
    body_grad = Image.new("RGB", (ph_w, ph_h))
    bg = v_gradient(ph_w, ph_h, (14, 26, 48), (7, 12, 24))
    body_grad.paste(bg, (0, 0))

    # Скругление корпуса
    mask = rounded_mask((ph_w, ph_h), 44)
    body = Image.new("RGBA", (ph_w, ph_h))
    body.paste(body_grad, (0, 0), mask)

    # Золотая окантовка
    body_filtered = Image.new("RGBA", (ph_w, ph_h), (0, 0, 0, 0))
    ImageDraw.Draw(body_filtered).rounded_rectangle([0, 0, ph_w - 1, ph_h - 1], 44,
                                                    outline=(251, 191, 36, 180), width=3)
    base.alpha_composite(body, (cx - ph_w // 2, top_y))
    base.alpha_composite(body_filtered, (cx - ph_w // 2, top_y))

    # Экран (внутри корпуса) — тёмный сапфир с контентом-заглушкой
    pad = 8
    scr_w, scr_h = ph_w - pad * 2, ph_h - pad * 2
    scr_x = cx - ph_w // 2 + pad
    scr_y = top_y + pad
    scr = Image.new("RGB", (scr_w, scr_h), (9, 15, 32))
    scr = add_stars(scr)
    sm = rounded_mask((scr_w, scr_h), 36)
    scr_rgba = Image.new("RGBA", (scr_w, scr_h))
    scr_rgba.paste(scr, (0, 0), sm)
    base.alpha_composite(scr_rgba, (scr_x, scr_y))

    sd = ImageDraw.Draw(base)

    # Статус-бар
    sd.text((scr_x + 20, scr_y + 16), "9:41", font=SANS(18), fill=(230, 241, 255))
    sd.rectangle([scr_x + scr_w - 70, scr_y + 24, scr_x + scr_w - 20, scr_y + 30], fill=(148, 163, 184))

    # Строка заголовка чата
    sd.rounded_rectangle([scr_x + 16, scr_y + 56, scr_x + scr_w - 16, scr_y + 120], 22,
                         fill=(22, 35, 61))
    sd.text((scr_x + 34, scr_y + 76), "АльтСвязь", font=SANS_B(22), fill=(255, 255, 255))
    # живой индикатор ИИ (рисованный кружок)
    sd.ellipse([scr_x + 186, scr_y + 86, scr_x + 202, scr_y + 102], fill=GOLD)
    sd.text((scr_x + 208, scr_y + 78), "ИИ активен", font=SANS(16), fill=GOLD)

    # Пузыри сообщений
    bubbles = [
        (scr_x + 24, scr_y + 150, "Привет! Это АльтСвязь", (22, 35, 61), (230, 241, 255), 400, 46),
        (scr_x + scr_w - 420, scr_y + 206, "Общаемся по @username", (30, 64, 175), (255, 255, 255), 400, 46),
        (scr_x + scr_w - 370, scr_y + 262, "без номера телефона", (30, 64, 175), (255, 255, 255), 350, 46),
        (scr_x + 24, scr_y + 318, "ИИ-напарник поможет написать", (22, 35, 61), (230, 241, 255), 440, 46),
        (scr_x + 24, scr_y + 374, "Голосовой ввод в 1 касание", (22, 35, 61), (230, 241, 255), 440, 46),
    ]
    for bx, by, txt, bgc, fgc, bw, bh in bubbles:
        sd.rounded_rectangle([bx, by, bx + bw, by + bh], 22, fill=bgc)
        sd.text((bx + 18, by + 11), txt, font=SANS(19), fill=fgc)

    # Нижняя панель ввода
    sd.rounded_rectangle([scr_x + 16, scr_y + scr_h - 88, scr_x + scr_w - 16, scr_y + scr_h - 24], 26,
                         fill=(22, 35, 61))
    sd.rounded_rectangle([scr_x + 30, scr_y + scr_h - 74, scr_x + 130, scr_y + scr_h - 38], 18, fill=(14, 24, 45))
    # кнопки в пределах экрана
    b1x, b1y = scr_x + scr_w - 150, scr_y + scr_h - 53
    b2x, b2y = scr_x + scr_w - 82, scr_y + scr_h - 53
    b3x, b3y = scr_x + scr_w - 38, scr_y + scr_h - 53
    sd.ellipse([b1x - 21, b1y - 21, b1x + 21, b1y + 21], fill=(59, 130, 246, 230))
    sd.ellipse([b2x - 21, b2y - 21, b2x + 21, b2y + 21], fill=(6, 182, 212, 230))
    sd.ellipse([b3x - 21, b3y - 21, b3x + 21, b3y + 21], fill=(251, 191, 36, 230))
    draw_mic(sd, b1x, b1y, 14, (255, 255, 255))
    draw_spark(sd, b2x, b2y, 13, (255, 255, 255))
    draw_send(sd, b3x, b3y, 13, (11, 18, 32))

    return base

def draw_badge(base, cx, y, text, radius=60):
    """Золотой бейдж-капсула."""
    d = ImageDraw.Draw(base)
    w = 420
    d.rounded_rectangle([cx - w // 2, y, cx + w // 2, y + 120], radius,
                        fill=(18, 28, 50), outline=(251, 191, 36), width=2)
    d.text((cx, y + 60), text, font=SANS_B(26), fill=GOLD, anchor="mm")

def draw_title(base, cx, y, title, sub):
    """Заголовок и подзаголовок с центрированием."""
    d = ImageDraw.Draw(base)
    t = d.textbbox((0, 0), title, font=BOLD(52))
    tw = t[2] - t[0]
    x = (W - tw) / 2
    # лёгкая тень
    d.text((x + 2, y + 2), title, font=BOLD(52), fill=(0, 0, 0, 100))
    d.text((x, y), title, font=BOLD(52), fill=WHITE)

    # Подзаголовок — перенос на 2 строки
    ysub = y + 90
    lines = wrap_text(sub, SANS(30), 860)
    for i, ln in enumerate(lines):
        tb = d.textbbox((0, 0), ln, font=SANS(30))
        lw = tb[2] - tb[0]
        d.text(((W - lw) / 2, ysub + i * 44), ln, font=SANS(30), fill=TEXT2)
    return ysub + len(lines) * 44

def wrap_text(text, fnt, max_w):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        test = cur + (" " if cur else "") + w
        if ImageDraw.Draw(Image.new("RGB",(1,1))).textbbox((0,0), test, font=fnt)[2] > max_w:
            if cur: lines.append(cur)
            cur = w
        else:
            cur = test
    if cur: lines.append(cur)
    return lines

def build_promo(fname, title, subtitle, accent_color=(59,130,246), extra=None):
    """Сборка карточки."""
    base = v_gradient(W, H, BG_TOP, BG_BOT).convert("RGBA")

    # Свечения
    base = Image.alpha_composite(base, radial_glow(W, H, 200, 260, 420, (30, 64, 175)))
    base = Image.alpha_composite(base, radial_glow(W, H, 880, 350, 360, (59, 130, 246)))
    base = Image.alpha_composite(base, radial_glow(W, H, 540, 1300, 420, (251, 191, 36)))
    base = add_stars(base)

    # Верхний логотип
    d = ImageDraw.Draw(base)
    # искра ИИ (золотая звезда)
    d.polygon([(150, 120), (162, 158), (200, 168), (162, 180), (150, 218), (138, 180), (100, 168), (138, 158)],
              fill=GOLD)
    d.text((230, 146), "АльтСвязь", font=SANS_B(40), fill=WHITE)

    # Подпись 16+
    d.rounded_rectangle([930, 140, 1010, 196], 28, fill=(18, 28, 50),
                        outline=(251, 191, 36), width=2)
    d.text((970, 168), "16+", font=SANS_B(26), fill=GOLD, anchor="mm")

    # Заголовок
    y_end = draw_title(base, W // 2, 240, title, subtitle)

    # Телефон
    phone_y = max(560, y_end + 40)
    ph_w, ph_h = 480, 950
    if phone_y + ph_h > H - 80:
        ph_h = H - 80 - phone_y
        ph_w = int(480 * ph_h / 950)
    draw_phone(base, W // 2, phone_y, ph_w, ph_h)

    # Нижний фирменный бейдж (без PRO)
    d.text((W // 2, H - 60), "Нативный Android · 60 FPS · скорость 0,1 c",
           font=SANS(26), fill=TEXT2, anchor="mm")

    base.convert("RGB").save(os.path.join(OUT, fname), "PNG")
    print("saved", fname)

specs = [
    ("01_chats.png",
     "Общайтесь по @username",
     "Личные переписки и общий чат без привязки к номеру", (59, 130, 246)),
    ("02_ai_in_chat.png",
     "Умный ИИ в каждом чате",
     "Поможет сформулировать ответ, перевести текст и найти идею", (251, 191, 36)),
    ("03_voice.png",
     "Голосовой ввод в 1 касание",
     "Диктуйте мысли голосом — ИИ поймёт и ответит мгновенно", (6, 182, 212)),
    ("04_privacy.png",
     "Защита входа и рейтинг 16+",
     "Безопасная авторизация через MAX и быстрая модерация", (139, 92, 246)),
    ("05_speed.png",
     "Нативный Android · 60 FPS",
     "Молниеносный запуск за 0,1 секунды без лишнего веса", (59, 130, 246)),
]

for f, t, s, c in specs:
    build_promo(f, t, s, c)

print("ALL DONE")