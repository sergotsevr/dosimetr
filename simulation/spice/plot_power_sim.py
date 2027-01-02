# -*- coding: utf-8 -*-
import os, json, numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
import matplotlib.font_manager as fm

BASE = os.path.dirname(os.path.abspath(__file__))
PLOTS = os.path.join(BASE, "plots")
os.makedirs(PLOTS, exist_ok=True)

# ---- style ----
plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 11,
    "axes.edgecolor": "#5c6773",
    "axes.labelcolor": "#1f2933",
    "xtick.color": "#3e4c59",
    "ytick.color": "#3e4c59",
    "axes.grid": True,
    "grid.color": "#d9dee5",
    "grid.linewidth": 0.8,
    "figure.facecolor": "#f4f6f9",
    "axes.facecolor": "#ffffff",
})
BLUE = "#1f6fb2"; RED = "#d64541"; ORANGE = "#e67e22"; GREEN = "#2e8b57"; GREY = "#6b7280"

# ---- load data ----
report = json.load(open(os.path.join(BASE, "report.json"), encoding="utf-8"))
wave = np.loadtxt(os.path.join(BASE, "transient_wave.txt"), skiprows=1)
t = wave[:, 0] * 1e3          # ms
v5 = wave[:, 1]
ibat = -wave[:, 2]            # positive magnitude
vmtin = wave[:, 3]
ctrl = wave[:, 4]

# ================= 1. Transient =================
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 7.2), sharex=True, constrained_layout=True)
fig.suptitle("Дозиметр — импульс нагрузки ESP32 (ngspice, модель среднего уровня)", fontsize=15, fontweight="bold", color="#14213d")
ax1.fill_betweenx([4.7, 5.3], 10, 11, color="#fde2d0", zorder=0)
ax1.plot(t, v5, color=BLUE, lw=2.4, label="V(5V) на нагрузке")
ax1.axhline(4.75, color=RED, ls="--", lw=1.2, label="нижняя граница 4,75 В")
ax1.set_ylim(4.72, 5.08); ax1.set_ylabel("Напряжение 5-В шины, В")
ax1.annotate(f"база {v5[1]:.3f} В", xy=(2, v5[1]), xytext=(2.2, 5.035), color=BLUE, fontsize=10,
             arrowprops=dict(arrowstyle="->", color=BLUE, lw=1.2))
imin = int(np.argmin(v5))
ax1.annotate(f"минимум {v5[imin]:.3f} В\n(просадка {(v5[1]-v5[imin])*1000:.0f} мВ)", xy=(t[imin], v5[imin]), xytext=(17, 4.76),
             color=RED, fontsize=10, arrowprops=dict(arrowstyle="->", color=RED, lw=1.2))
ax1.legend(loc="upper right", frameon=False, fontsize=9)
ax1.set_title("Vbat = 3,7 В; нагрузка 0,12 А → 0,65 А на 1 мс каждые 50 мс (оранжевая полоса — импульс)", fontsize=10.5, color="#3e4c59", loc="left")

ax2.fill_betweenx([0, 1.35], 10, 11, color="#fde2d0", zorder=0)
ax2.plot(t, ibat, color=ORANGE, lw=2.4, label="|I батареи| = ток через SA1")
ax2.axhline(1.0, color=RED, ls="--", lw=1.2, label="предел 1 А DC (по ТЗ)")
ax2.axhline(2.0, color=GREEN, ls=":", lw=1.2, label="рекомендуемый запас 2 А")
ax2.set_xlim(0, 45); ax2.set_ylim(0, 1.35); ax2.set_xlabel("Время, мс"); ax2.set_ylabel("Ток батареи / SA1, А")
ibase = np.percentile(ibat, 10); ipeak = np.max(ibat)
ax2.annotate(f"база {ibase:.3f} А", xy=(2, ibase), xytext=(2.2, 0.30), color=ORANGE, fontsize=10,
             arrowprops=dict(arrowstyle="->", color=ORANGE, lw=1.2))
ax2.annotate(f"пик {ipeak:.3f} А", xy=(t[np.argmax(ibat)], ipeak), xytext=(17, 1.07), color=RED, fontsize=10,
             arrowprops=dict(arrowstyle="->", color=RED, lw=1.2))
ax2.legend(loc="upper right", frameon=False, fontsize=9, ncol=2)
fig.savefig(os.path.join(PLOTS, "power_transient.png"), dpi=150)
plt.close(fig)

# ================= 2. DC sweep =================
rows = report["06_dc_sweep_peak"]
vb = np.array([r[0] for r in rows]); v5dc = np.array([r[1] for r in rows]); ibdc = np.array([-r[2] for r in rows])
fig, (a1, a2) = plt.subplots(2, 1, figsize=(10.5, 7.0), sharex=True, constrained_layout=True)
fig.suptitle("Дозиметр — пик нагрузки 0,65 А: зависимость от напряжения батареи", fontsize=15, fontweight="bold", color="#14213d")
a1.plot(vb, v5dc, color=BLUE, lw=2.6, marker="o", ms=5)
a1.axhline(4.75, color=RED, ls="--", lw=1.2, label="нижняя граница 4,75 В")
a1.set_ylim(4.70, 5.05); a1.set_ylabel("5-В шина, В")
for x, y in zip(vb, v5dc):
    a1.annotate(f"{y:.3f}", (x, y), textcoords="offset points", xytext=(0, 9), ha="center", fontsize=8.5, color=BLUE)
a1.legend(loc="lower right", frameon=False, fontsize=9)
a1.set_title("Выход MT3608 держится около 4,90 В во всей области 3,0–4,2 В (средняя модель)", fontsize=10.5, color="#3e4c59", loc="left")

a2.plot(vb, ibdc, color=ORANGE, lw=2.6, marker="o", ms=5, label="ток батареи = ток через SA1")
a2.axhline(1.0, color=RED, ls="--", lw=1.4, label="ТЗ: SA1 ≥ 1 А DC")
a2.axhline(2.0, color=GREEN, ls=":", lw=1.4, label="рекомендуемый запас 2 А")
a2.fill_between(vb, 1.0, 1.35, where=(ibdc > 1.0), color=RED, alpha=0.12)
a2.set_ylim(0.8, 1.4); a2.set_xlim(2.95, 4.25); a2.set_xlabel("Напряжение батареи Vbat, В"); a2.set_ylabel("Ток батареи / SA1, А")
for x, y in zip(vb, ibdc):
    a2.annotate(f"{y:.2f}", (x, y), textcoords="offset points", xytext=(0, 9), ha="center", fontsize=8.5, color="#b9581a")
# crossing 1 A
cross = np.interp(1.0, ibdc[::-1], vb[::-1])
a2.annotate(f"1 А достигается при Vbat ≈ {cross:.2f} В", xy=(cross, 1.0), xytext=(3.45, 1.32), color=RED, fontsize=10,
            arrowprops=dict(arrowstyle="->", color=RED, lw=1.2))
a2.annotate("Затенено: ток через SA1 > 1 А", xy=(3.25, 1.0), xytext=(3.04, 0.86), color=RED, fontsize=9.3, arrowprops=dict(arrowstyle="->", color=RED, lw=1.0))
a2.legend(loc="upper right", frameon=False, fontsize=9)
fig.savefig(os.path.join(PLOTS, "power_dc_sweep.png"), dpi=150)
plt.close(fig)

# ================= 3. Block diagram with results =================
fig, ax = plt.subplots(figsize=(12, 6.2))
ax.set_xlim(0, 12); ax.set_ylim(0, 6.2); ax.axis("off")
fig.patch.set_facecolor("#f4f6f9")
ax.set_title("Дозиметр — силовая цепь и результаты ngspice", fontsize=16, fontweight="bold", color="#14213d", pad=14)
def box(x, y, w, h, title, sub, fc, ec):
    p = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.03,rounding_size=0.15", fc=fc, ec=ec, lw=2.0)
    ax.add_patch(p)
    ax.text(x + w/2, y + h*0.62, title, ha="center", va="center", fontsize=11.2, fontweight="bold", color="#14213d")
    ax.text(x + w/2, y + h*0.25, sub, ha="center", va="center", fontsize=8.6, color="#3e4c59")
def arrow(x1, y1, x2, y2, color="#1f2933", lw=2.2, style="-|>"):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle=style, mutation_scale=16, lw=lw, color=color, shrinkA=0, shrinkB=0))
y = 4.0; h = 1.25
box(0.2, y, 1.9, h, "18650 Li-ion", "3,0–4,2 В · 0,08 Ом", "#fff4e6", "#e67e22")
box(2.55, y, 2.45, h, "TP4056 + защита", "0,04 Ом (путь нагрузки)\nзаряд не моделируется", "#e8f1fb", "#1f6fb2")
box(5.45, y, 1.45, h, "SA1", "0,05 Ом / разрыв", "#eaf7ee", "#2e8b57")
box(7.35, y, 1.95, h, "MT3608", "5,00 В · КПД 0,85\nRout 0,15 Ом", "#e8f1fb", "#1f6fb2")
box(9.75, y, 2.05, h, "ESP32", "5V/VIN → 3,3 В\nRadSensor + OLED", "#f3e8fb", "#7e57c2")
arrow(2.1, y+h/2, 2.55, y+h/2); arrow(5.0, y+h/2, 5.45, y+h/2); arrow(6.9, y+h/2, 7.35, y+h/2); arrow(9.3, y+h/2, 9.75, y+h/2)
ax.text(6.0, 5.55, "Силовая цепь: 18650 → TP4056 → SA1 → MT3608 → ESP32 5V/VIN", ha="center", fontsize=11, color="#3e4c59")
# lower info cards
def card(x, y, w, h, title, lines, ec):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.03,rounding_size=0.15", fc="#ffffff", ec=ec, lw=1.6))
    ax.text(x + w/2, y + h - 0.28, title, ha="center", va="center", fontsize=11, fontweight="bold", color="#14213d")
    for i, ln in enumerate(lines):
        ax.text(x + 0.12, y + h - 0.62 - i*0.32, ln, ha="left", va="center", fontsize=9.3, color="#3e4c59")
card(0.3, 0.35, 3.7, 2.55, "Номинал: нагрузка 0,12 А", ["Vbat = 3,7 В", "5-В шина: 4,982 В (норма ≥4,75)", "Ток батареи / SA1: 0,181 А", "SA1 ВЫКЛ: выход ≈0 В, ток ≈0"], "#2e8b57")
card(4.2, 0.35, 3.7, 2.55, "Пик: нагрузка ~0,65 А", ["Vbat = 3,0…4,2 В", "5-В шина: 4,901 В (средняя модель)", "Ток батареи / SA1: 1,27…0,89 А", "≈3,76 В — граница тока 1 А"], "#e67e22")
card(8.1, 0.35, 3.65, 2.55, "Импульс 1 мс (Vbat = 3,7 В)", ["0,12 А → 0,65 А каждые 50 мс", "5 В: 4,982 → 4,901 В (−81 мВ)", "Ток батареи: 0,181 → 1,016 А", "Вывод: для пиков нужен SA1 ≥2 А DC"], "#d64541")
ax.text(6.0, 3.15, "Модель среднего уровня (ngspice): не проверяет заряд TP4056, защиту DW01A/FS8205A, пульсации MT3608 и HV-цепь СБМ-20", ha="center", fontsize=9.2, color="#6b7280", style="italic")
fig.savefig(os.path.join(PLOTS, "power_block_diagram.png"), dpi=150, bbox_inches="tight", facecolor=fig.get_facecolor())
plt.close(fig)
print("saved plots:", os.listdir(PLOTS))
