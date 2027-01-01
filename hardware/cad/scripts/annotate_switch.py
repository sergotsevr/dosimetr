# -*- coding: utf-8 -*-
from PIL import Image, ImageDraw, ImageFont
import os
ROOT = r"C:\Users\sergo\arduino\dosimeter\hardware\cad"
TITLE = r"C:\Windows\Fonts\segoeuib.ttf"
UI = r"C:\Windows\Fonts\segoeui.ttf"
CARD = (18, 26, 36, 236)
TEXT = (240, 246, 252, 255)
SUB = (190, 205, 220, 255)
BORDER = (92, 200, 255, 255)

def annotate(src, dst, title, subtitle, footer):
    img = Image.open(os.path.join(ROOT, "renders", src)).convert("RGBA")
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    f_title = ImageFont.truetype(TITLE, 34)
    f_sub = ImageFont.truetype(UI, 21)
    f_foot = ImageFont.truetype(UI, 20)
    d.rounded_rectangle((36, 26, 1180, 122), radius=16, fill=CARD, outline=BORDER, width=2)
    d.text((58, 38), title, font=f_title, fill=TEXT)
    d.text((58, 84), subtitle, font=f_sub, fill=SUB)
    d.rounded_rectangle((36, 1100, 1564, 1174), radius=14, fill=CARD, outline=(70, 90, 110, 255), width=2)
    d.text((56, 1126), footer, font=f_foot, fill=TEXT)
    out = Image.alpha_composite(img, ov).convert("RGB")
    path = os.path.join(ROOT, "renders", dst)
    out.save(path)
    print("saved", path, out.size)

annotate("08_rocker_switch.png", "08_rocker_switch_annotated.png",
         "Клавишный выключатель над портом зарядки",
         "рамка 14,9×9,9 мм · корпус 8,8×13,8 мм проходит стенку 2,4 мм с зазором 0,2 мм",
         "SA1 над USB зарядки · TP4056 опущена на 2 мм · рекомендуется выключатель ≥2 А DC (пик до 1,27 А)")
annotate("09_switch_cutout.png", "09_switch_cutout_annotated.png",
         "Отверстие под выключатель в торце зарядки",
         "9,2×14,2 мм, R1,0 (номинал 14×9 + 0,2 мм на печать) · стенка 2,4 мм · центр X=19,5, Z=20,5",
         "Над окном USB зарядки 10×4,4 мм (центр Z=7,95) · перемычка 3,25 мм · до крышки 1,8 мм")
