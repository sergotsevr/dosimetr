# -*- coding: utf-8 -*-
"""System-level ngspice check of dosimeter power chain.
Behavioral average model:
  battery (Rbat=0.08) -> TP4056 protected load path (Rprot=0.04) -> SA1 (Rsw=0.05 ON / 1e12 OFF)
  -> MT3608 average boost (5.0 V, eta=0.85, Rout=0.15, enabled when input > ~1.5 V)
  -> load conductance: 0.12A/5V base + 0.55A/5V extra when ctrl=1 (peak ~0.65A at 5V).
TP4056 charger, DW01A protection trip, MT3608 switching ripple are NOT modeled in detail.
"""
import os, re, subprocess, json, textwrap
NG = r"C:\Users\sergo\AppData\Local\Programs\ngspice\ngspice\win\Spice\bin\ngspice_con.exe"
OUT = os.path.dirname(os.path.abspath(__file__))

def netlist(vbat, rsw, ctrl, analysis, title):
    return textwrap.dedent(f"""\
    * {title}
    .param VBAT={vbat}
    Vbat bint 0 DC {{VBAT}}
    Rbat bint bplus 0.08
    Rprot bplus outplus 0.04
    Rsw outplus mtin {rsw}
    Rbleed mtin 0 100k
    V5raw v5raw 0 DC 5.0
    Sout v5raw v5 mtin 0 SWOUT
    .model SWOUT SW(Ron=0.001 Roff=1e9 Vt=1.5 Vh=0.3)
    Rout v5 v5n 0.15
    {ctrl}
    Bload v5n 0 I = V(v5n)*(0.024 + V(ctrl)*0.11)
    Bin mtin 0 I = (V(v5n)*V(v5n)*(0.024 + V(ctrl)*0.11))/(0.85*(V(mtin)+0.2))
    .control
    set noaskquit
    {analysis}
    quit
    .endc
    .end
    """)

def run(name, text):
    path = os.path.join(OUT, name + ".cir")
    open(path, "w", encoding="ascii").write(text)
    p = subprocess.run([NG, "-b", path], capture_output=True, text=True, timeout=120)
    out = p.stdout + p.stderr
    open(os.path.join(OUT, name + ".log"), "w", encoding="utf-8").write(out)
    return out

def parse_kv(out):
    res = {}
    for line in out.splitlines():
        m = re.match(r"\s*([\w\.\-\(\)]+)\s*=\s*([-+0-9.eE]+)", line)
        if m:
            try: res[m.group(1)] = float(m.group(2))
            except: pass
    return res

def parse_table(out):
    rows = []
    for line in out.splitlines():
        m = re.match(r"\s*\d+\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)", line)
        if m:
            rows.append([float(m.group(i)) for i in (1, 2, 3)])
    return rows

OUTOPS = "op\nprint v(bplus) v(outplus) v(mtin) v(v5n) i(vbat) i(v5raw)"
report = {}
cases = [
    ("01_power_on_nominal", netlist(3.7, "0.05", "Vctrl ctrl 0 DC 0.0", OUTOPS, "Power ON nominal: Vbat=3.7V, load~0.12A")),
    ("02_power_on_peak_lowbat", netlist(3.0, "0.05", "Vctrl ctrl 0 DC 1.0", OUTOPS, "Power ON peak: Vbat=3.0V, load~0.65A")),
    ("03_power_on_peak_highbat", netlist(4.2, "0.05", "Vctrl ctrl 0 DC 1.0", OUTOPS, "Power ON peak: Vbat=4.2V, load~0.65A")),
    ("04_sa1_off_peak", netlist(3.7, "1e12", "Vctrl ctrl 0 DC 1.0", "op\nprint v(outplus) v(mtin) v(v5n) i(vbat)", "SA1 OFF: load must be isolated")),
    ("05_load_pulse_transient", netlist(3.7, "0.05", "Vctrl ctrl 0 PULSE(0 1 10m 0.05m 0.05m 1m 50m)", "tran 0.02m 45m\nmeas tran v5_min MIN v(v5n) from=10m to=45m\nmeas tran v5_max MAX v(v5n) from=10m to=45m\nmeas tran ibat_min MIN i(vbat) from=10m to=45m\nmeas tran ibat_max MAX i(vbat) from=10m to=45m", "Transient load pulse at Vbat=3.7V: 0.12A base -> 0.65A 1ms/50ms")),
    ("06_dc_sweep_peak", netlist(3.7, "0.05", "Vctrl ctrl 0 DC 1.0", "dc Vbat 3.0 4.2 0.2\nprint v(v5n) i(vbat)", "DC sweep Vbat at peak load ~0.65A")),
]
for name, text in cases:
    out = run(name, text)
    report[name] = parse_kv(out) if "dc" not in name else parse_table(out)
open(os.path.join(OUT, "report.json"), "w", encoding="utf-8").write(json.dumps(report, indent=2, ensure_ascii=False))
print(json.dumps(report, indent=2, ensure_ascii=False))
