# -*- coding: utf-8 -*-
from PIL import Image, ImageDraw, ImageFont
import os
ROOT = r"C:\Users\sergo\arduino\dosimeter\hardware\cad"
src = os.path.join(ROOT, "renders", "07_board_and_battery_clamps.png")
img = Image.open(src).convert("RGBA")
W, H = img.size
ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
d = ImageDraw.Draw(ov)
TITLE = r"C:\Windows\Fonts\segoeuib.ttf"
UI = r"C:\Windows\Fonts\segoeui.ttf"
f_title = ImageFont.truetype(TITLE, 34)
f_sub = ImageFont.truetype(UI, 21)
f_foot = ImageFont.truetype(UI, 20)
CARD = (18, 26, 36, 236)
TEXT = (240, 246, 252, 255)
SUB = (190, 205, 220, 255)
BORDER = (92, 200, 255, 255)
d.rounded_rectangle((36, 26, 1120, 122), radius=16, fill=CARD, outline=BORDER, width=2)
d.text((58, 38), "Прижимы плат и аккумуляторного модуля", font=f_title, fill=TEXT)
d.text((58, 84), "9 лапок M2×6 (ESP32 — 3, RadSensor/TP4056/MT3608 — по 2) · планка АКБ — 2× M2×8", font=f_sub, fill=SUB)
foot = "Оранжевые детали печатаются отдельно · под лапками опоры, винты — в бобышки Ø4 мм · держатель 18650 снимается после 2 винтов планки"
d.rounded_rectangle((36, 1100, 1564, 1174), radius=14, fill=CARD, outline=(70, 90, 110, 255), width=2)
d.text((56, 1126), foot, font=f_foot, fill=TEXT)
out = Image.alpha_composite(img, ov).convert("RGB")
path = os.path.join(ROOT, "renders", "07_board_and_battery_clamps_annotated.png")
out.save(path)
print("saved", path, out.size)
