# -*- coding: utf-8 -*-
from PIL import Image, ImageDraw, ImageFont
import os

ROOT = r"C:\Users\sergo\arduino\dosimeter\hardware\cad"
base = Image.open(os.path.join(ROOT, "renders", "04_top_layout.png")).convert("RGBA")
W, H = base.size
overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
d = ImageDraw.Draw(overlay)
font_title = ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 34)
font_sub = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 22)
font_lbl = ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 24)
font_small = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 19)

# mapping world (x, y) mm -> pixels for top ortho render
S = W / 236.0
CX, CY = W / 2.0, H / 2.0
def px(x, y):
    return (CX + (y - 103.0) * S, CY + x * S)

CARD_BG = (18, 26, 36, 235)
CARD_BORDER = (92, 200, 255, 255)
TEXT = (238, 244, 250, 255)
ACCENT = (255, 138, 76, 255)
sub = (190, 205, 220, 255)

# title
d.rounded_rectangle((36, 24, 860, 112), radius=16, fill=CARD_BG, outline=(70, 90, 110, 255), width=2)
d.text((58, 38), "ДОЗИМЕТР — компоновка внутренностей", font=font_title, fill=TEXT)
d.text((58, 80), "вид сверху; крышка и прижимы трубки сняты; оранжевое — прижимы", font=font_small, fill=sub)

def card(box, title, desc=None, target=None, pts=None, anchor=None):
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, radius=13, fill=CARD_BG, outline=CARD_BORDER, width=2)
    d.text((x0 + 16, y0 + 10), title, font=font_lbl, fill=TEXT)
    if desc:
        d.text((x0 + 16, y0 + 42), desc, font=font_small, fill=sub)
    if pts is None:
        pts = []
        if target is not None:
            ax, ay = anchor if anchor else ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
            tx, ty = px(*target)
            pts = [(ax, ay), (tx, ty)]
        else:
            return
    # leader polyline
    d.line(pts, fill=ACCENT, width=4, joint="curve")
    # target dot
    tx, ty = pts[-1]
    d.ellipse((tx - 7, ty - 7, tx + 7, ty + 7), fill=ACCENT, outline=(20, 20, 25, 255), width=2)

# top margin cards
card((250, 150, 640, 234), "18650 Li-ion + держатель", "держатель 77×21×20 · планка 2× M2×8", target=(-22.0, 58.5), anchor=(400, 234))
card((820, 100, 1150, 184), "RadSensor (плата HV)", "89×21 · 2 лапки M2×6 + клеммы", target=(-25.5, 144.5), anchor=(1010, 184))
card((1220, 60, 1580, 144), "ESP32-WROOM-32 DevKit V1", "30-pin · 3 лапки M2×6", target=(3.0, 180.0), anchor=(1400, 144))
# bottom margin cards
card((110, 950, 430, 1034), "TP4056 с защитой", "зарядка · 2 лапки M2×6", target=(19.5, 14.5), anchor=(250, 950))
card((470, 950, 840, 1034), "MT3608 (повышающий)", "5,00 В заранее · 2 лапки M2×6", target=(19.5, 46.6), anchor=(630, 950))
card((790, 950, 1215, 1034), "СБМ-20 (счётчик Гейгера)", "Ø11×108 мм, 400 В · съёмные прижимы", target=(28.0, 125.5), anchor=(1010, 950))
card((1240, 1080, 1590, 1164), "SA1 — клавишный выключатель", "вырез 14×9 мм, верхний торец", pts=[(1350, 1080), (1545, 1020), (1545, 470), (1437, 437)])

# right-bottom note about OLED (no leader - it sits above ESP32 in the lid)
card((1240, 950, 1590, 1034), "OLED 0.96″ — в крышке", "в рамке крышки, не показан")
# small note at bottom-left
d.rounded_rectangle((36, 950, 100, 1034), radius=0, fill=(0, 0, 0, 0))
d.text((40, 1080), "Корпус: 82 × 206 × 35 мм · 4× M3 · трубка: 2 прижима, 4× M2.5×8 · платы: 9 лапок, M2×6 · АКБ: планка, 2× M2×8", font=font_small, fill=(40, 48, 60, 255))

out = Image.alpha_composite(base, overlay).convert("RGB")
path = os.path.join(ROOT, "renders", "04_top_layout_annotated.png")
out.save(path)
print("saved", path, out.size)
