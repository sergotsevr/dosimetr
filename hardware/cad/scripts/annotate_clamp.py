# -*- coding: utf-8 -*-
from PIL import Image, ImageDraw, ImageFont
import os
ROOT = r"C:\Users\sergo\arduino\dosimeter\hardware\cad"
src = os.path.join(ROOT, "renders", "05_tube_clamp_open.png")
img = Image.open(src).convert("RGBA")
W, H = img.size
ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
d = ImageDraw.Draw(ov)
TITLE = r"C:\Windows\Fonts\segoeuib.ttf"
UI = r"C:\Windows\Fonts\segoeui.ttf"
f_title = ImageFont.truetype(TITLE, 34)
f_sub = ImageFont.truetype(UI, 22)
f_foot = ImageFont.truetype(UI, 21)
CARD = (18, 26, 36, 236)
TEXT = (240, 246, 252, 255)
SUB = (190, 205, 220, 255)
BORDER = (92, 200, 255, 255)
# title card
d.rounded_rectangle((36, 26, 1010, 118), radius=16, fill=CARD, outline=BORDER, width=2)
d.text((58, 38), "Разборное крепление трубки СБМ-20", font=f_title, fill=TEXT)
d.text((58, 82), "прижим снят: 2× M2.5×8; трубка вынимается вверх, без выпайки проводов", font=f_sub, fill=SUB)
# footer card
foot = "Оранжевые детали — 2 одинаковых прижима (печатаются отдельно)  ·  винты входят в гнёзда Ø2,1×6 мм  ·  под прижим — силиконовая полоска 0,5–1 мм"
d.rounded_rectangle((36, 1100, 1564, 1174), radius=14, fill=CARD, outline=(70, 90, 110, 255), width=2)
d.text((56, 1126), foot, font=f_foot, fill=TEXT)
out = Image.alpha_composite(img, ov).convert("RGB")
path = os.path.join(ROOT, "renders", "05_tube_clamp_open_annotated.png")
out.save(path)
print("saved", path, out.size)
