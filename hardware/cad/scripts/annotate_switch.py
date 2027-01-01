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
         "Клавишный выключатель — вырез 14×9 мм",
         "рамка 14,9×9,9 мм скрывает край выреза · корпус 8,8×13,8 мм проходит стенку 2,4 мм с зазором 0,2 мм",
         "Посадка snap-in (защёлки) · выключатель ≥1 А DC · посадочные размеры сверить с фактическим экземпляром")
annotate("09_switch_cutout.png", "09_switch_cutout_annotated.png",
         "Отверстие под выключатель в верхнем торце",
         "9,2×14,2 мм, R1,0 (номинал 14×9 + 0,2 мм на печать) · стенка 2,4 мм · центр X=−24, Z=19",
         "Рядом — окно USB ESP32 10×4,6 мм · при тугой посадке обработать надфилем · при свободной — защёлки/капля термоклея")
