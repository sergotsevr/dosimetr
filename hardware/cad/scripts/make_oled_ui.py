from PIL import Image, ImageDraw, ImageFont
import os
W, H, S = 128, 64, 6
img = Image.new('RGB', (W*S, H*S), (0, 0, 0))
d = ImageDraw.Draw(img)
YELLOW = (255, 214, 70)
BLUE = (92, 200, 255)
font_path = r'C:\Windows\Fonts\consola.ttf'
font_bold = r'C:\Windows\Fonts\consolab.ttf'
def f(size, bold=False):
    return ImageFont.truetype(font_bold if bold else font_path, size)
f_small = f(33)
f_big = f(82, True)
def text(x, y, s, color, font=f_small, invert=False):
    px = int(x*S); py = int(y*S)
    if invert:
        bbox = d.textbbox((px, py), s, font=font)
        d.rectangle((bbox[0]-3, bbox[1]-1, bbox[2]+3, bbox[3]+1), fill=color)
        d.text((px, py), s, font=font, fill=(0,0,0))
    else:
        d.text((px, py), s, font=font, fill=color)
# header (yellow zone)
text(0, 1, 'ДОЗИМЕТР', YELLOW)
text(53, 1, 'НЕ КАЛИБР', YELLOW, invert=True)
d.ellipse((121*S-4*S, 5*S-4*S, 121*S+4*S, 5*S+4*S), fill=YELLOW)
d.rectangle((0, 15*S, W*S, 15*S+2), fill=YELLOW)
# big dynamic value + unit
text(4, 18, '0.14', BLUE, font=f_big)
text(4 + 4*12 + 6, 27, 'мкР/ч', BLUE)
# detail rows (blue zone)
text(0, 32, 'Дин', BLUE);  text(30, 32, '0.14', BLUE);  text(78, 32, 'мкР/ч', BLUE)
text(0, 40, 'Стат', BLUE); text(30, 40, '0.12', BLUE); text(78, 40, 'мкР/ч', BLUE)
text(0, 48, 'Имп', BLUE);  text(30, 48, '0004821', BLUE)
text(0, 56, 'Кал 67 имп/мкР', BLUE)
outdir = r'C:\Users\sergo\arduino\dosimeter\hardware\cad\textures'
os.makedirs(outdir, exist_ok=True)
out = os.path.join(outdir, 'oled_ui.png')
img.save(out)
print('saved', out, img.size)