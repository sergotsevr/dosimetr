# -*- coding: utf-8 -*-
# Dosimeter enclosure generator for Blender 5.x (run inside Blender via bpy)
# Units: 1 Blender unit = 1 mm (scene.unit_settings.scale_length = 0.001)
# Coordinate system: X = width, Y = length (0 = bottom/charge end, L = top/USB end), Z = thickness (0 = back, T = front face)
import bpy, bmesh, math, os, json, time, traceback
from mathutils import Vector, Matrix

ROOT = "C:/Users/sergo/arduino/dosimeter/hardware/cad"
EXPORT_DIR = os.path.join(ROOT, "exports")
TEXTURES = os.path.join(ROOT, "textures")
BLEND_PATH = os.path.join(ROOT, "dosimeter_enclosure.blend")
os.makedirs(EXPORT_DIR, exist_ok=True)

# ----------------------------- PARAMETERS (mm) -----------------------------
W = 82.0                 # outer width
L = 206.0                # outer length
T = 35.0                 # outer thickness
R_OUT = 9.0              # outer corner radius (XY)
WALL = 2.4               # side wall thickness
BACK_T = 2.4             # back plate thickness
LID_T = 4.0              # front lid thickness
Z_RIM = T - LID_T        # 31.0 - mating plane (body rim, lid inner face)
CAV_W = W - 2 * WALL     # 77.2
CAV_L = L - 2 * WALL     # 201.2
CAV_R = R_OUT - WALL     # 6.6

# screw positions (M3 into printed bosses)
SCREWS = [(-32.5, 9.0), (32.5, 9.0), (-32.5, 197.0), (32.5, 197.0)]
BOSS_R = 3.5
PILOT_R = 1.25
SCREW_CLEAR_R = 1.7
CBORE_R = 3.0

# OLED module
OLED_W, OLED_H = 27.3, 27.8          # PCB
OLED_CY = 162.0                      # PCB centre Y
GLASS_W, GLASS_H = 26.0, 14.0        # glass panel
GLASS_CY = 168.0                     # glass / active area centre Y
ACTIVE_W, ACTIVE_H = 21.744, 10.864  # active area
WIN_W, WIN_H = 23.5, 12.0            # aperture in lid
POCKET_W, POCKET_H = 28.5, 29.0      # clearance pocket for PCB in lid (0.6 mm per side)
FRAME_W, FRAME_H = 32.1, 32.6        # frame ring outer
FRAME_Z0 = 27.2                      # frame ring goes down from lid inner face
GLASS_Z0 = 32.1; GLASS_Z1 = 33.4     # glass slab
PCB_Z0 = 30.9; PCB_Z1 = 32.1         # OLED PCB

# ESP32-WROOM-32 DevKit V1 (DOIT, 30 pins)
ESP_CX = 3.0
ESP_W = 28.3; ESP_L = 51.5; ESP_TOP_Y = 202.0; ESP_BOT_Y = ESP_TOP_Y - ESP_L  # 150.5
ESP_PCB_Z0 = 5.0; ESP_PCB_Z1 = 6.6
ESP_RAIL_X = (ESP_CX - 12.7, ESP_CX + 12.7)  # -9.7, 15.7

# TP4056 module with protection
TP_CX = 19.5; TP_Y0 = 3.5; TP_Y1 = 25.5; TP_W = 17.3; TP_Z0 = 2.4

# MT3608 module
MT_CX = 19.5; MT_Y0 = 28.0; MT_Y1 = 65.2; MT_W = 17.2; MT_Z0 = 2.4

# RadSensor board
RS_CX = -25.5; RS_W = 21.0; RS_Y0 = 100.0; RS_Y1 = 189.0; RS_Z0 = 2.4; RS_PCB_T = 1.6

# SBM-20 tube
TUBE_X = 28.0; TUBE_Z = 18.0
TUBE_R = 5.25; TUBE_LEN = 101.0; TUBE_CY = 125.5   # body 75.0 .. 176.0
TUBE_BORE_R = 5.8
TUBE_BLOCKS_Y = (82.0, 168.0)

# Detachable tube mount: U-shaped pedestals in the body + separate clamp caps (2 pcs) on M2.5 screws
CLAMP_X0 = 17.5; CLAMP_X1 = 38.0          # pedestal width 20.5 mm
CLAMP_Y_HALF = 4.0                        # pedestal thickness 8.0 mm along Y
CLAMP_TOP_Z = 24.0                        # top face of pedestal shoulders
CLAMP_SLOT_HALF = 5.8                     # open slot width 11.6 mm (same as groove radius)
CLAMP_SCREW_X = (20.4, 35.6)              # two M2.5 screws per clamp
CLAMP_PILOT_R = 1.05                      # pilot hole Ø2.1 for self-tapping M2.5
CLAMP_PILOT_DEPTH = 6.0                   # thread engagement depth in pedestal
CAP_X0 = 17.3; CAP_X1 = 38.2              # clamp cap width 20.9 mm
CAP_Y_HALF = 4.2                          # cap thickness 8.4 mm along Y
CAP_Z0 = 24.05; CAP_Z1 = 26.9             # cap 2.85 mm thick, 0.05 mm above pedestal
CAP_CORNER_R = 1.5
CAP_HOLE_R = 1.4                          # clearance Ø2.8 for M2.5
CAP_SCREW_HEAD_R = 2.2; CAP_SCREW_HEAD_H = 1.9; CAP_SCREW_LEN = 8.0

# ---------------- Removable board/battery retainers (all separate printable parts) ----------------
# M2 screws: self-tapping pilot in printed boss; foot hole for clearance
M2_SHANK_R = 1.0
M2_HEAD_R = 1.9; M2_HEAD_H = 1.6
M2_PILOT_R = 0.9               # pilot Ø1.8 for self-tapping M2
M2_PILOT_DEPTH = 4.2
FOOT_OVERLAP = 2.1             # overlap onto PCB top edge
FOOT_OUT = 5.4                 # length outward from PCB edge
FOOT_W = 5.0; FOOT_T = 1.6; FOOT_R = 1.2
FOOT_HOLE_R = 1.1              # clearance Ø2.2
FOOT_SCREW_OFF = 2.85          # screw/hole centre outward from PCB edge
BOSS_R_BOARD = 2.0
# board feet: (board, side, y_centre, pcb_edge_x, pcb_top_z, screw_len)
BOARD_FEET = [
    ("ESP32", "R", 160.0, 17.15, 8.65, 6.0),
    ("ESP32", "R", 188.0, 17.15, 8.65, 6.0),
    ("ESP32", "L", 191.5, -11.15, 8.65, 6.0),
    ("RadSensor", "R", 120.0, -15.0, 7.05, 6.0),
    ("RadSensor", "R", 145.0, -15.0, 7.05, 6.0),
    ("TP4056", "L", 8.0, 10.85, 6.45, 6.0),
    ("TP4056", "L", 19.5, 10.85, 6.45, 6.0),
    ("MT3608", "R", 34.5, 28.1, 8.45, 6.0),
    ("MT3608", "R", 60.5, 28.1, 8.45, 6.0),
]
# support posts under boards (boards are lifted on these; top = PCB bottom - 0.05)
BOARD_SUPPORTS = [
    ("RadSensor", -33.0, 112.0, 5.40), ("RadSensor", -33.0, 178.0, 5.40),
    ("RadSensor", -16.8, 120.0, 5.40), ("RadSensor", -16.8, 145.0, 5.40),
    ("TP4056", 12.5, 8.0, 5.40), ("TP4056", 12.5, 19.5, 5.40),
    ("TP4056", 26.5, 6.0, 5.40), ("TP4056", 26.5, 23.0, 5.40),
    ("MT3608", 13.5, 32.0, 7.40), ("MT3608", 13.5, 61.0, 7.40),
    ("MT3608", 26.3, 34.5, 7.40), ("MT3608", 26.3, 60.5, 7.40),
]
# battery holder end clamp bar (top end); M2x8 into two tall bosses
BATT_CLAMP_X0 = -38.3; BATT_CLAMP_X1 = -5.7
BATT_CLAMP_Y0 = 93.6; BATT_CLAMP_Y1 = 97.6
BATT_CLAMP_Z0 = 22.5; BATT_CLAMP_Z1 = 24.3
BATT_CLAMP_SCREW_X = (-36.0, -8.0); BATT_CLAMP_Y = 95.6
BATT_CLAMP_BOSS_TOP = 22.1; BATT_CLAMP_BOSS_R = 2.0
BATT_CLAMP_HOLE_R = 1.1; BATT_CLAMP_SCREW_LEN = 8.0;
BATT_CLAMP_PILOT_DEPTH = 6.2
BATT_STOP_ZTOP = 10.2

# 18650 holder + cell
BH_CX = -22.0; BH_Y0 = 20.0; BH_Y1 = 97.0; BH_W = 21.0; BH_Z0 = 2.4; BH_H = 20.0
BH_BASE = 2.0; BH_WALL = 0.9
BAT_R = 9.3; BAT_LEN = 68.5; BAT_CY = 58.5; BAT_CZ = BH_Z0 + BH_BASE + BAT_R

# panel-mount rocker switch on BOTTOM end wall, above the charging USB port
# (nominal panel cutout 14 x 9 mm, bezel 14.9 x 9.9 mm; outside face is -Y, body goes inward +Y)
SW_X = 19.5; SW_Z = 20.5
ROCKER_CUT_W = 9.2; ROCKER_CUT_H = 14.2; ROCKER_CUT_R = 1.0    # nominal 9 x 14 + 0.2 mm 3D-print clearance
ROCKER_BEZEL_W = 9.9; ROCKER_BEZEL_H = 14.9; ROCKER_BEZEL_R = 1.4
ROCKER_BEZEL_Y0 = -1.25; ROCKER_BEZEL_Y1 = -0.02
ROCKER_BTN_W = 6.9; ROCKER_BTN_H = 11.7; ROCKER_BTN_R = 0.9
ROCKER_BTN_Y0 = -1.6; ROCKER_BTN_Y1 = -0.35
ROCKER_BODY_W = 8.8; ROCKER_BODY_H = 13.8; ROCKER_BODY_R = 0.8
ROCKER_BODY_Y0 = 0.2; ROCKER_BODY_Y1 = 16.8
ROCKER_TERM_W = 3.0; ROCKER_TERM_T = 0.8; ROCKER_TERM_LEN = 4.0;
ROCKER_TERM_Y0 = 16.8; ROCKER_TERM_Z = (18.0, 23.0)

print("PARAMS OK")

# ----------------------------- SCENE RESET -----------------------------
scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = 0.001
scene.unit_settings.length_unit = 'MILLIMETERS'

for ob in list(bpy.data.objects):
    bpy.data.objects.remove(ob, do_unlink=True)
for c in list(bpy.data.collections):
    bpy.data.collections.remove(c)
for me in list(bpy.data.meshes):
    if me.users == 0:
        bpy.data.meshes.remove(me)
for cu in list(bpy.data.curves):
    if cu.users == 0:
        bpy.data.curves.remove(cu)
for mat in list(bpy.data.materials):
    if mat.users == 0:
        bpy.data.materials.remove(mat)

def new_col(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent or scene.collection).children.link(c)
    return c

COL_CASE = new_col("Case")
COL_INT = new_col("Internals")
COL_GRP = {}
for gname in ["ESP32", "OLED", "RadSensor", "Tube", "Battery", "Holder", "TP4056", "MT3608", "Switch", "Wires"]:
    COL_GRP[gname] = new_col(gname, COL_INT)
COL_CLAMPS = new_col("Tube_Clamps")
COL_RET = new_col("Retainers")

# ----------------------------- MATERIALS -----------------------------
def srgb_to_lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def hexcol(h):
    h = h.lstrip('#')
    return tuple(srgb_to_lin(int(h[i:i+2], 16)) for i in (0, 2, 4)) + (1.0,)

_MATS = {}
def M(name, hexv, metallic=0.0, rough=0.45, emission=None, estr=0.0, alpha=1.0, transmission=0.0):
    if name in _MATS:
        return _MATS[name]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get('Principled BSDF')
    col = hexcol(hexv)
    bsdf.inputs['Base Color'].default_value = col
    bsdf.inputs['Metallic'].default_value = metallic
    bsdf.inputs['Roughness'].default_value = rough
    if emission is not None:
        bsdf.inputs['Emission Color'].default_value = hexcol(emission)
        bsdf.inputs['Emission Strength'].default_value = estr
    if alpha < 1.0:
        bsdf.inputs['Alpha'].default_value = alpha
        try:
            mat.surface_render_method = 'BLENDED'
        except Exception:
            pass
    if transmission > 0:
        bsdf.inputs['Transmission Weight'].default_value = transmission
    mat.diffuse_color = (col[0], col[1], col[2], alpha)
    _MATS[name] = mat
    return mat

M_body = M("Plastic_Body_Graphite", "#252B33", rough=0.48)
M_lid = M("Plastic_Lid_LightGrey", "#D8D4C8", rough=0.42)
M_clamp = M("Plastic_Clamp_Accent", "#D9773B", rough=0.45)
M_switch_btn = M("Rocker_Button_Dark", "#30343A", rough=0.35)
M_black = M("Plastic_Black", "#14161A", rough=0.5)
M_pcb_navy = M("PCB_Navy", "#0E3350", rough=0.42)
M_pcb_blue = M("PCB_Blue", "#124E8A", rough=0.42)
M_pcb_green = M("PCB_Green", "#1B5E3A", rough=0.45)
M_steel = M("Metal_Steel", "#C9D1D9", metallic=1.0, rough=0.28)
M_steel_dark = M("Metal_DarkSteel", "#5E6772", metallic=1.0, rough=0.4)
M_brass = M("Metal_Brass", "#D7A64A", metallic=1.0, rough=0.3)
M_copper = M("Metal_Copper", "#C8753A", metallic=1.0, rough=0.35)
M_green = M("Plastic_TerminalGreen", "#2F7D4F", rough=0.5)
M_white = M("Plastic_White", "#EDEAE2", rough=0.5)
M_yellow = M("Plastic_Yellow", "#D9A520", rough=0.5)
M_glass = M("Glass_Tube", "#C8DDE3", rough=0.12, alpha=0.32, transmission=0.0)
M_oled_glass = M("OLED_Glass", "#05070A", rough=0.08)
M_bat_wrap = M("Battery_Wrap_Teal", "#1F6F86", rough=0.38)
M_bat_label = M("Battery_Label", "#2D93AD", rough=0.42)
M_red = M("Wire_Red", "#B3362A", rough=0.5)
M_black_wire = M("Wire_Black", "#141414", rough=0.55)
M_yellow_wire = M("Wire_Yellow", "#D9B23A", rough=0.5)
M_green_wire = M("Wire_Green", "#2E9E5B", rough=0.5)
M_blue_wire = M("Wire_Blue", "#2D6FBF", rough=0.5)
M_orange_wire = M("Wire_Orange", "#D0742B", rough=0.5)
M_led_red = M("LED_Red", "#B01E1E", rough=0.3, emission="#FF2A2A", estr=0.6)
M_led_green = M("LED_Green", "#1F8A3C", rough=0.3, emission="#33FF66", estr=0.6)
M_gold = M("Metal_Gold", "#D9B24C", metallic=1.0, rough=0.3)
M_ferrite = M("Ferrite", "#2A2A2E", metallic=0.2, rough=0.65)
M_cap_blue = M("Capacitor_Blue", "#1A4C8C", rough=0.4)

# OLED emission material with UI texture
def make_oled_material():
    mat = bpy.data.materials.new("OLED_UI_Emission")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = nodes.get('Principled BSDF')
    bsdf.inputs['Base Color'].default_value = (0, 0, 0, 1)
    bsdf.inputs['Roughness'].default_value = 0.15
    bsdf.inputs['Emission Strength'].default_value = 5.0
    tex = nodes.new('ShaderNodeTexImage')
    img = bpy.data.images.load(os.path.join(TEXTURES, "oled_ui.png"), check_existing=True)
    try:
        img.colorspace_settings.name = 'sRGB'
    except Exception:
        pass
    tex.image = img
    tex.interpolation = 'Closest'
    links.new(tex.outputs['Color'], bsdf.inputs['Emission Color'])
    return mat

M_oled_ui = make_oled_material()

# ----------------------------- GEOMETRY HELPERS -----------------------------
def finish(name, bm, col, material=None, parent=None):
    me = bpy.data.meshes.new(name)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    col.objects.link(obj)
    if material is not None:
        me.materials.append(material)
    if parent is not None:
        obj.parent = parent
    return obj

def empty(name, col, loc=(0, 0, 0)):
    e = bpy.data.objects.new(name, None)
    e.empty_display_size = 8.0
    e.location = loc
    col.objects.link(e)
    return e

def rounded_rect_points(w, h, r, segs=8):
    r = min(r, w / 2.0, h / 2.0)
    pts = []
    cx = w / 2.0 - r
    cy = h / 2.0 - r
    for sx, sy, start in [(1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)]:
        for i in range(segs + 1):
            a = math.radians(start + 90.0 * i / segs)
            pts.append((sx * cx + r * math.cos(a), sy * cy + r * math.sin(a)))
    return pts

def prism_axis(name, pts, axis, c0, c1, origin, col, material=None, parent=None):
    bm = bmesh.new()
    if axis == 'Z':
        vs = [bm.verts.new((origin[0] + u, origin[1] + v, c0)) for u, v in pts]
    else:  # Y axis: profile in XZ, origin=(cx, cz)
        vs = [bm.verts.new((origin[0] + u, c0, origin[1] + v)) for u, v in pts]
    face = bm.faces.new(vs)
    ret = bmesh.ops.extrude_face_region(bm, geom=[face])
    nv = [e for e in ret['geom'] if isinstance(e, bmesh.types.BMVert)]
    vec = (0, 0, c1 - c0) if axis == 'Z' else (0, c1 - c0, 0)
    bmesh.ops.translate(bm, verts=nv, vec=vec)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return finish(name, bm, col, material, parent)

def prism_z(name, w, h, r, z0, z1, cx, cy, col, material=None, parent=None, segs=8):
    pts = rounded_rect_points(w, h, r, segs)
    return prism_axis(name, pts, 'Z', z0, z1, (cx, cy), col, material, parent)

def prism_y(name, w, h, r, cx, cz, y0, y1, col, material=None, parent=None, segs=6):
    pts = rounded_rect_points(w, h, r, segs)
    return prism_axis(name, pts, 'Y', y0, y1, (cx, cz), col, material, parent)

def box(name, size, center, col, material=None, parent=None):
    bm = bmesh.new()
    sx, sy, sz = size
    for dx in (-0.5, 0.5):
        for dy in (-0.5, 0.5):
            for dz in (-0.5, 0.5):
                bm.verts.new((center[0] + dx * sx, center[1] + dy * sy, center[2] + dz * sz))
    bm.verts.ensure_lookup_table()
    # faces by index: (dx,dy,dz) order index = ix*4+iy*2+iz
    idx = lambda ix, iy, iz: ix * 4 + iy * 2 + iz
    faces = [
        (idx(0,0,0), idx(0,1,0), idx(0,1,1), idx(0,0,1)),  # -X
        (idx(1,0,0), idx(1,0,1), idx(1,1,1), idx(1,1,0)),  # +X
        (idx(0,0,0), idx(0,0,1), idx(1,0,1), idx(1,0,0)),  # -Y
        (idx(0,1,0), idx(1,1,0), idx(1,1,1), idx(0,1,1)),  # +Y
        (idx(0,0,0), idx(1,0,0), idx(1,1,0), idx(0,1,0)),  # -Z
        (idx(0,0,1), idx(0,1,1), idx(1,1,1), idx(1,0,1)),  # +Z
    ]
    for f in faces:
        bm.faces.new([bm.verts[i] for i in f])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return finish(name, bm, col, material, parent)

def cylinder_bm(radius, length, segs=32, radius2=None):
    bm = bmesh.new()
    r2 = radius if radius2 is None else radius2
    z0, z1 = -length / 2.0, length / 2.0
    ring0 = [bm.verts.new((radius * math.cos(2 * math.pi * i / segs), radius * math.sin(2 * math.pi * i / segs), z0)) for i in range(segs)]
    ring1 = [bm.verts.new((r2 * math.cos(2 * math.pi * i / segs), r2 * math.sin(2 * math.pi * i / segs), z1)) for i in range(segs)]
    for i in range(segs):
        j = (i + 1) % segs
        bm.faces.new((ring0[i], ring0[j], ring1[j], ring1[i]))
    bm.faces.new(list(reversed(ring0)))
    bm.faces.new(ring1)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm

def cylinder(name, radius, length, center, axis, col, material=None, parent=None, segs=32, radius2=None):
    bm = cylinder_bm(radius, length, segs, radius2)
    if axis == 'Y':
        mat = Matrix.Rotation(math.radians(90), 4, 'X')
    elif axis == 'X':
        mat = Matrix.Rotation(math.radians(90), 4, 'Y')
    else:
        mat = Matrix.Identity(4)
    bmesh.ops.transform(bm, matrix=Matrix.Translation(center) @ mat, verts=bm.verts)
    return finish(name, bm, col, material, parent)

def sphere(name, radius, center, col, material=None, parent=None, subdiv=2):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=radius)
    bmesh.ops.translate(bm, verts=bm.verts, vec=center)
    return finish(name, bm, col, material, parent)

def _eval_mesh(obj):
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    ev = obj.evaluated_get(dg)
    return bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=dg)

def _replace_mesh(obj, new_me):
    old = obj.data
    new_me.name = obj.name
    obj.data = new_me
    if old.users == 0:
        bpy.data.meshes.remove(old)

def boolean(obj, cutter, op='DIFFERENCE'):
    mod = obj.modifiers.new('tmp_bool', 'BOOLEAN')
    mod.operation = op
    mod.object = cutter
    try:
        mod.solver = 'EXACT'
    except Exception:
        pass
    new_me = _eval_mesh(obj)
    obj.modifiers.remove(mod)
    _replace_mesh(obj, new_me)
    cme = cutter.data
    bpy.data.objects.remove(cutter, do_unlink=True)
    if cme is not None and cme.users == 0:
        bpy.data.meshes.remove(cme)
    return obj

def apply_bevel(obj, width=0.5, segments=2, angle=40.0):
    mod = obj.modifiers.new('tmp_bevel', 'BEVEL')
    mod.width = width
    mod.segments = segments
    mod.limit_method = 'ANGLE'
    mod.angle_limit = math.radians(angle)
    try:
        mod.use_clamp_overlap = True
    except Exception:
        pass
    try:
        mod.miter_outer = 'MITER_ARC'
    except Exception:
        pass
    new_me = _eval_mesh(obj)
    obj.modifiers.remove(mod)
    _replace_mesh(obj, new_me)
    return obj

def stats(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    nonman = sum(1 for e in bm.edges if len(e.link_faces) != 2)
    vol = bm.calc_volume(signed=True)
    bm.free()
    bb = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    mn = (min(v.x for v in bb), min(v.y for v in bb), min(v.z for v in bb))
    mx = (max(v.x for v in bb), max(v.y for v in bb), max(v.z for v in bb))
    return {"verts": len(obj.data.vertices), "polys": len(obj.data.polygons), "nonmanifold_edges": nonman, "volume_mm3": round(vol, 1),
            "min": [round(x, 2) for x in mn], "max": [round(x, 2) for x in mx]}


# ----------------------------- TEXT CUTTER (engraving) -----------------------------
def add_text_cutter(name, body, size, font_path, cx, cy, depth=0.45, extrude=0.5, font_key=None):
    cu = bpy.data.curves.new(name + "_font", 'FONT')
    cu.body = body
    cu.size = size
    cu.extrude = extrude
    cu.align_x = 'CENTER'
    cu.align_y = 'CENTER'
    fkey = font_key or ("Font_" + os.path.basename(font_path))
    font = bpy.data.fonts.get(fkey)
    if font is None:
        font = bpy.data.fonts.load(font_path)
        try: font.name = fkey
        except Exception: pass
    cu.font = font
    ob = bpy.data.objects.new(name + "_tmp", cu)
    COL_CASE.objects.link(ob)
    ob.location = (cx, cy, 0.0)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get(); dg.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), depsgraph=dg)
    zs = [v.co.z for v in me.vertices]
    zmin, zmax = min(zs), max(zs)
    mobj = bpy.data.objects.new(name, me)
    COL_CASE.objects.link(mobj)
    mobj.location = (cx, cy, T - depth - zmin)
    cudata = ob.data
    bpy.data.objects.remove(ob, do_unlink=True)
    if cudata.users == 0:
        bpy.data.curves.remove(cudata)
    return mobj

# ----------------------------- CASE: BODY -----------------------------
def build_body():
    print("Building body...")
    body = prism_z("Case_Body", W, L, R_OUT, 0.0, Z_RIM, 0.0, L / 2.0, COL_CASE, M_body)
    cav = prism_z("cav", CAV_W, CAV_L, CAV_R, BACK_T, Z_RIM + 1.0, 0.0, L / 2.0, COL_CASE)
    boolean(body, cav, 'DIFFERENCE')
    # fillet the simple outer shell FIRST (bevel on complex boolean mesh corrupts geometry)
    try:
        apply_bevel(body, 0.7, 2, 40.0)
    except Exception:
        print('Body shell bevel failed:', traceback.format_exc())

    # screw bosses (union) - start 0.2 mm inside backplate for good fusion
    for (sx, sy) in SCREWS:
        boss = cylinder("boss", BOSS_R, Z_RIM - 2.2, (sx, sy, (2.2 + Z_RIM) / 2.0), 'Z', COL_CASE, segs=32)
        boolean(body, boss, 'UNION')

    # ESP32 support rails under header rows
    for rx in ESP_RAIL_X:
        rail = box("rail", (3.0, 44.0, 4.8), (rx, 178.0, 2.2 + 2.4), COL_CASE)
        boolean(body, rail, 'UNION')

    # battery holder retaining ribs (0.4 mm clearance)
    left_rib = box("rib", (1.0, 77.4, 8.0), (BH_CX - BH_W / 2.0 - 0.4 - 0.5, (BH_Y0 + BH_Y1) / 2.0, 2.2 + 4.0), COL_CASE)
    right_rib = box("rib", (1.0, 77.4, 8.0), (BH_CX + BH_W / 2.0 + 0.4 + 0.5, (BH_Y0 + BH_Y1) / 2.0, 2.2 + 4.0), COL_CASE)
    top_rib = box("rib", (BH_W + 0.8, 1.0, 8.0), (BH_CX, BH_Y1 + 0.4 + 0.5, 2.2 + 4.0), COL_CASE)
    for rb in (left_rib, right_rib, top_rib):
        boolean(body, rb, 'UNION')

    # battery holder bottom stops (central 7 mm channel for the holder wires)
    for xs, xe in [(-32.9, -25.5), (-18.5, -11.1)]:
        stop = box("batt_stop", (xe - xs, 1.6, BATT_STOP_ZTOP - 2.2), ((xs + xe) / 2.0, 18.8, (2.2 + BATT_STOP_ZTOP) / 2.0), COL_CASE)
        boolean(body, stop, 'UNION')

    # support posts for lifted boards (PCB bottom sits 0.05 mm above post top)
    for name, px, py, ptop in BOARD_SUPPORTS:
        post = cylinder("board_post", 2.0, ptop - 2.2, (px, py, (2.2 + ptop) / 2.0), 'Z', COL_CASE, segs=24)
        boolean(body, post, 'UNION')

    # bosses for screw-down board retainer feet
    for name, side, yc, xe, ptop, slen in BOARD_FEET:
        bx = xe + (FOOT_SCREW_OFF if side == "R" else -FOOT_SCREW_OFF)
        btop = ptop - 0.35
        boss = cylinder("foot_boss", BOSS_R_BOARD, btop - 2.2, (bx, yc, (2.2 + btop) / 2.0), 'Z', COL_CASE, segs=24)
        boolean(body, boss, 'UNION')

    # tall bosses for the battery holder end-clamp bar (M2x8)
    for bx in BATT_CLAMP_SCREW_X:
        boss = cylinder("batt_clamp_boss", BATT_CLAMP_BOSS_R, BATT_CLAMP_BOSS_TOP - 2.2, (bx, BATT_CLAMP_Y, (2.2 + BATT_CLAMP_BOSS_TOP) / 2.0), 'Z', COL_CASE, segs=24)
        boolean(body, boss, 'UNION')

    # tube cradles: two open-top U-shaped pedestals; detachable clamp caps are separate printed parts
    for yc in TUBE_BLOCKS_Y:
        ped = box("tube_pedestal", (CLAMP_X1 - CLAMP_X0, 2 * CLAMP_Y_HALF, CLAMP_TOP_Z - 2.2), ((CLAMP_X0 + CLAMP_X1) / 2.0, yc, (2.2 + CLAMP_TOP_Z) / 2.0), COL_CASE)
        boolean(body, ped, 'UNION')

    # --- cutouts ---
    # U-shaped cradles: lower semicircular groove + open vertical slot to the top + M2.5 screw pilots
    for yc in TUBE_BLOCKS_Y:
        groove = cylinder("groove", TUBE_BORE_R, 2 * CLAMP_Y_HALF + 2.0, (TUBE_X, yc, TUBE_Z), 'Y', COL_CASE, segs=48)
        boolean(body, groove, 'DIFFERENCE')
        slot = box("slot", (2 * CLAMP_SLOT_HALF, 2 * CLAMP_Y_HALF + 2.0, CLAMP_TOP_Z + 2.0 - TUBE_Z), (TUBE_X, yc, (TUBE_Z + CLAMP_TOP_Z + 2.0) / 2.0), COL_CASE)
        boolean(body, slot, 'DIFFERENCE')
        for sx in CLAMP_SCREW_X:
            pilot = cylinder("clamp_pilot", CLAMP_PILOT_R, CLAMP_PILOT_DEPTH + 0.6, (sx, yc, CLAMP_TOP_Z - CLAMP_PILOT_DEPTH / 2.0 + 0.3), 'Z', COL_CASE, segs=20)
            boolean(body, pilot, 'DIFFERENCE')

    # pilot holes for board retainer feet (M2 self-tapping)
    for name, side, yc, xe, ptop, slen in BOARD_FEET:
        bx = xe + (FOOT_SCREW_OFF if side == "R" else -FOOT_SCREW_OFF)
        btop = ptop - 0.35
        pilot = cylinder("foot_pilot", M2_PILOT_R, M2_PILOT_DEPTH + 0.3, (bx, yc, btop - M2_PILOT_DEPTH / 2.0 + 0.14), 'Z', COL_CASE, segs=20)
        boolean(body, pilot, 'DIFFERENCE')

    # pilot holes for battery clamp bar (M2x8)
    for bx in BATT_CLAMP_SCREW_X:
        pilot = cylinder("batt_pilot", M2_PILOT_R, BATT_CLAMP_PILOT_DEPTH + 0.3, (bx, BATT_CLAMP_Y, BATT_CLAMP_BOSS_TOP - BATT_CLAMP_PILOT_DEPTH / 2.0 + 0.14), 'Z', COL_CASE, segs=20)
        boolean(body, pilot, 'DIFFERENCE')

    # M3 pilot holes in bosses
    for (sx, sy) in SCREWS:
        pilot = cylinder("pilot", PILOT_R, 9.0, (sx, sy, Z_RIM - 4.5 + 0.5), 'Z', COL_CASE, segs=24)
        boolean(body, pilot, 'DIFFERENCE')

    # ESP32 USB opening in top end wall (through wall, centered x=ESP_CX, z=8.6)
    usb_top = prism_y("usb_top", 10.0, 4.6, 1.2, ESP_CX, 10.5, L - WALL - 1.5, L + 1.0, COL_CASE)
    boolean(body, usb_top, 'DIFFERENCE')

    # TP4056 charging USB opening in bottom end wall
    usb_bot = prism_y("usb_bot", 10.0, 4.4, 1.0, TP_CX, 7.95, -1.0, WALL + 1.0, COL_CASE)
    boolean(body, usb_bot, 'DIFFERENCE')

    # rocker switch panel cutout in bottom end wall (above charging USB): nominal 14 x 9 mm rounded rectangle (9 wide x 14 high)
    sw_hole = prism_y("sw_hole", ROCKER_CUT_W, ROCKER_CUT_H, ROCKER_CUT_R, SW_X, SW_Z, -1.0, WALL + 1.5, COL_CASE)
    boolean(body, sw_hole, 'DIFFERENCE')

    return body

# ----------------------------- CASE: LID -----------------------------
def build_lid():
    print("Building lid...")
    lid = prism_z("Case_Lid", W, L, R_OUT, Z_RIM, T, 0.0, L / 2.0, COL_CASE, M_lid)
    try:
        apply_bevel(lid, 0.6, 2, 40.0)
    except Exception:
        print('Lid shell bevel failed:', traceback.format_exc())

    # registration lip ring fitting into body cavity (0.25 mm clearance)
    lip_z0 = Z_RIM - 1.6
    lip_z1 = Z_RIM + 0.3
    lip_out = prism_z("lipout", CAV_W - 0.5, CAV_L - 0.5, CAV_R - 0.25, lip_z0, lip_z1, 0.0, L / 2.0, COL_CASE)
    lip_in = prism_z("lipin", CAV_W - 0.5 - 2.8, CAV_L - 0.5 - 2.8, CAV_R - 0.25 - 1.4, lip_z0 - 0.2, lip_z1 + 0.2, 0.0, L / 2.0, COL_CASE)
    boolean(lip_out, lip_in, 'DIFFERENCE')
    boolean(lid, lip_out, 'UNION')

    # OLED retaining frame ring on inner side of lid
    fr_out = prism_z("frout", FRAME_W, FRAME_H, 1.2, FRAME_Z0, Z_RIM + 0.3, 0.0, OLED_CY, COL_CASE)
    fr_in = prism_z("frin", POCKET_W, POCKET_H, 0.8, FRAME_Z0 - 0.2, Z_RIM + 0.5, 0.0, OLED_CY, COL_CASE)
    boolean(fr_out, fr_in, 'DIFFERENCE')
    boolean(lid, fr_out, 'UNION')

    # pocket for OLED PCB/glass on the inner side of the lid (leaves 1.6 mm front skin)
    pocket = prism_z("pocket", POCKET_W, POCKET_H, 0.8, Z_RIM - 0.1, GLASS_Z1 + 0.1, 0.0, OLED_CY, COL_CASE)
    boolean(lid, pocket, 'DIFFERENCE')

    # viewing aperture through the front skin, centered on active area
    window = prism_z("window", WIN_W, WIN_H, 1.2, GLASS_Z1 - 0.2, T + 1.0, 0.0, GLASS_CY, COL_CASE)
    boolean(lid, window, 'DIFFERENCE')

    # screw clearance holes + counterbores
    for (sx, sy) in SCREWS:
        hole = cylinder("scr_hole", SCREW_CLEAR_R, LID_T + 2.0, (sx, sy, Z_RIM + LID_T / 2.0), 'Z', COL_CASE, segs=24)
        boolean(lid, hole, 'DIFFERENCE')
        cb = cylinder("cbore", CBORE_R, 2.4, (sx, sy, T - 1.0), 'Z', COL_CASE, segs=32)
        boolean(lid, cb, 'DIFFERENCE')

    # engraved branding on the front face (part of the lid mesh / STL)
    try:
        main_lbl = add_text_cutter("Label_Main", "ДОЗИМЕТР", 7.4, "C:/Windows/Fonts/arialbd.ttf", 0.0, 131.0, depth=0.5, extrude=0.6, font_key="Font_ArialBold")
        boolean(lid, main_lbl, 'DIFFERENCE')
        # only the word "ДОЗИМЕТР" is engraved on the lid (subtitle removed)
    except Exception:
        print("Label engraving failed:", traceback.format_exc())

    return lid

# ----------------------------- CASE: DETACHABLE TUBE CLAMP CAPS -----------------------------
def build_clamps():
    """Two identical removable clamp caps (print separately x2) + M2.5x8 screws for visualization."""
    roots = {}
    caps = []; screws = []
    for tag, yc in [("A", TUBE_BLOCKS_Y[0]), ("B", TUBE_BLOCKS_Y[1])]:
        root = empty("GRP_Clamp_" + tag, COL_CLAMPS)
        roots[tag] = root
        cap = prism_z("Tube_Clamp_" + tag, CAP_X1 - CAP_X0, 2 * CAP_Y_HALF, CAP_CORNER_R, CAP_Z0, CAP_Z1, (CAP_X0 + CAP_X1) / 2.0, yc, COL_CLAMPS, M_clamp)
        try:
            apply_bevel(cap, 0.35, 2, 40.0)
        except Exception:
            print("Clamp bevel failed:", traceback.format_exc())
        for sx in CLAMP_SCREW_X:
            hole = cylinder("cap_hole", CAP_HOLE_R, (CAP_Z1 - CAP_Z0) + 2.0, (sx, yc, (CAP_Z0 + CAP_Z1) / 2.0), 'Z', COL_CLAMPS, segs=20)
            boolean(cap, hole, 'DIFFERENCE')
        cap.parent = root
        caps.append(cap)
        for i, sx in enumerate(CLAMP_SCREW_X):
            num = i + 1
            cylinder("Clamp_Screw_%s%d_Shank" % (tag, num), 1.2, CAP_SCREW_LEN, (sx, yc, CAP_Z1 - CAP_SCREW_LEN / 2.0), 'Z', COL_CLAMPS, M_steel, root, segs=20)
            screws.append(bpy.data.objects["Clamp_Screw_%s%d_Shank" % (tag, num)])
            head = cylinder("Clamp_Screw_%s%d_Head" % (tag, num), CAP_SCREW_HEAD_R, CAP_SCREW_HEAD_H, (sx, yc, CAP_Z1 + 0.05 + CAP_SCREW_HEAD_H / 2.0), 'Z', COL_CLAMPS, M_steel, root, segs=24)
            screws.append(head)
            socket = cylinder("Clamp_Screw_%s%d_Socket" % (tag, num), 0.9, 0.2, (sx, yc, CAP_Z1 + 0.05 + CAP_SCREW_HEAD_H + 0.02), 'Z', COL_CLAMPS, M_black, root, segs=16)
            screws.append(socket)
    return {"caps": caps, "roots": roots, "screws": screws}

# ----------------------------- CASE: BOARD / BATTERY RETAINERS -----------------------------
def build_retainers():
    """Separate printable board feet (M2x6) and battery holder clamp bar (M2x8) + screw visuals."""
    print("Building board/battery retainers...")
    roots = {}
    for bn in ("ESP32", "RadSensor", "TP4056", "MT3608", "Battery"):
        roots[bn] = empty("GRP_Ret_" + bn, COL_RET)
    feet = []; bar = None; screws = []
    counters = {}
    for (bn, side, yc, xe, ptop, slen) in BOARD_FEET:
        counters[bn] = counters.get(bn, 0) + 1
        num = counters[bn]
        root = roots[bn]
        fz0 = ptop + 0.05; fz1 = fz0 + FOOT_T
        w = FOOT_OVERLAP + FOOT_OUT
        if side == "R":
            cx = xe + (FOOT_OUT - FOOT_OVERLAP) / 2.0
            hx = xe + FOOT_SCREW_OFF
        else:
            cx = xe - (FOOT_OUT - FOOT_OVERLAP) / 2.0
            hx = xe - FOOT_SCREW_OFF
        ft = prism_z("Board_Clamp_%s_%d" % (bn, num), w, FOOT_W, FOOT_R, fz0, fz1, cx, yc, COL_RET, M_clamp)
        try:
            apply_bevel(ft, 0.25, 2, 40.0)
        except Exception:
            print("Foot bevel failed:", traceback.format_exc())
        hole = cylinder("foot_hole", FOOT_HOLE_R, FOOT_T + 2.0, (hx, yc, (fz0 + fz1) / 2.0), 'Z', COL_RET, segs=20)
        boolean(ft, hole, 'DIFFERENCE')
        ft.parent = root
        feet.append(ft)
        hb = fz1 + 0.03
        shank = cylinder("Ret_Screw_%s_%d_Shank" % (bn, num), M2_SHANK_R, slen, (hx, yc, hb - slen / 2.0), 'Z', COL_RET, M_steel, root, segs=16)
        head = cylinder("Ret_Screw_%s_%d_Head" % (bn, num), M2_HEAD_R, M2_HEAD_H, (hx, yc, hb + M2_HEAD_H / 2.0), 'Z', COL_RET, M_steel, root, segs=20)
        sock = cylinder("Ret_Screw_%s_%d_Socket" % (bn, num), 0.75, 0.2, (hx, yc, hb + M2_HEAD_H + 0.02), 'Z', COL_RET, M_black, root, segs=12)
        screws += [shank, head, sock]
    # battery holder end clamp bar (top end, no wires there)
    broot = roots["Battery"]
    bar = prism_z("Battery_Clamp_Bar", BATT_CLAMP_X1 - BATT_CLAMP_X0, BATT_CLAMP_Y1 - BATT_CLAMP_Y0, 1.2, BATT_CLAMP_Z0, BATT_CLAMP_Z1, (BATT_CLAMP_X0 + BATT_CLAMP_X1) / 2.0, (BATT_CLAMP_Y0 + BATT_CLAMP_Y1) / 2.0, COL_RET, M_clamp)
    try:
        apply_bevel(bar, 0.3, 2, 40.0)
    except Exception:
        print("Battery bar bevel failed:", traceback.format_exc())
    for hx in BATT_CLAMP_SCREW_X:
        hole = cylinder("batt_bar_hole", BATT_CLAMP_HOLE_R, (BATT_CLAMP_Z1 - BATT_CLAMP_Z0) + 2.0, (hx, BATT_CLAMP_Y, (BATT_CLAMP_Z0 + BATT_CLAMP_Z1) / 2.0), 'Z', COL_RET, segs=20)
        boolean(bar, hole, 'DIFFERENCE')
    bar.parent = broot
    for i, hx in enumerate(BATT_CLAMP_SCREW_X):
        n = i + 1
        hb = BATT_CLAMP_Z1 + 0.03
        shank = cylinder("Battery_Clamp_Screw_%d_Shank" % n, M2_SHANK_R, BATT_CLAMP_SCREW_LEN, (hx, BATT_CLAMP_Y, hb - BATT_CLAMP_SCREW_LEN / 2.0), 'Z', COL_RET, M_steel, broot, segs=16)
        head = cylinder("Battery_Clamp_Screw_%d_Head" % n, M2_HEAD_R, M2_HEAD_H, (hx, BATT_CLAMP_Y, hb + M2_HEAD_H / 2.0), 'Z', COL_RET, M_steel, broot, segs=20)
        sock = cylinder("Battery_Clamp_Screw_%d_Socket" % n, 0.75, 0.2, (hx, BATT_CLAMP_Y, hb + M2_HEAD_H + 0.02), 'Z', COL_RET, M_black, broot, segs=12)
        screws += [shank, head, sock]
    return {"feet": feet, "bar": bar, "roots": roots, "screws": screws}

t0 = time.time()
BODY = build_body()
LID = build_lid()
CLAMPS = build_clamps()
RETAINERS = build_retainers()
print("Case + clamp caps + retainers built in %.1fs" % (time.time() - t0))

# ----------------------------- INTERNALS: ESP32-WROOM-32 DevKit V1 -----------------------------
def build_esp32():
    col = COL_GRP["ESP32"]; g = empty("GRP_ESP32_DevKitV1", col)
    pcb = box("ESP32_PCB", (ESP_W, ESP_L, ESP_PCB_Z1 - ESP_PCB_Z0), (ESP_CX, (ESP_BOT_Y + ESP_TOP_Y) / 2.0, (ESP_PCB_Z0 + ESP_PCB_Z1) / 2.0), col, M_pcb_navy, g)
    # ESP32-WROOM-32 module (metal shield + antenna end)
    box("ESP32_WROOM_PCB", (18.0, 25.5, 0.8), (ESP_CX, 163.5, ESP_PCB_Z1 + 0.4), col, M_black, g)
    box("ESP32_WROOM_Shield", (16.0, 21.0, 2.4), (ESP_CX, 164.5, ESP_PCB_Z1 + 0.8 + 1.2), col, M_steel, g)
    box("ESP32_Antenna_Keepout", (14.5, 3.6, 0.25), (ESP_CX, 152.4, ESP_PCB_Z1 + 0.3), col, M_black, g)
    # micro-USB connector at top end
    box("ESP32_USB_Shell", (8.0, 5.5, 3.1), (ESP_CX, 199.0, ESP_PCB_Z1 + 1.55), col, M_steel, g)
    box("ESP32_USB_Mouth", (6.6, 0.25, 2.0), (ESP_CX, 201.8, ESP_PCB_Z1 + 1.55), col, M_black, g)
    # tactile buttons EN / BOOT
    box("ESP32_BTN_EN", (3.2, 4.2, 2.0), (ESP_CX - 10.0, 194.5, ESP_PCB_Z1 + 1.0), col, M_steel, g)
    box("ESP32_BTN_BOOT", (3.2, 4.2, 2.0), (ESP_CX + 10.0, 194.5, ESP_PCB_Z1 + 1.0), col, M_steel, g)
    # CP2102, regulator, small passives
    box("ESP32_CP2102", (5.0, 5.0, 1.2), (ESP_CX - 5.5, 187.0, ESP_PCB_Z1 + 0.6), col, M_black, g)
    box("ESP32_AMS1117", (6.5, 3.5, 1.7), (ESP_CX + 7.0, 187.5, ESP_PCB_Z1 + 0.85), col, M_black, g)
    for i, (px, py) in enumerate([(-8.5, 180.5), (-6.5, 183.0), (11.0, 181.0), (12.5, 184.5), (5.0, 184.0)]):
        box("ESP32_Passive_%d" % i, (1.6, 0.8, 0.6), (ESP_CX + px, py, ESP_PCB_Z1 + 0.3), col, M_ferrite, g)
    # gold header pin stubs for the wiring used in the model (real pin positions: 15 pins/row, 2.54 mm pitch)
    for i, (px, py) in enumerate([(-9.7, 197.5), (-9.7, 194.96), (-9.7, 172.1), (-9.7, 164.48), (15.7, 197.5)]):
        cylinder("ESP32_PinStub_%d" % i, 0.35, 4.8, (px, py, ESP_PCB_Z1 + 2.4), 'Z', col, M_gold, g, segs=10)
    return g

# ----------------------------- INTERNALS: OLED SSD1306 0.96" -----------------------------
def build_oled():
    col = COL_GRP["OLED"]; g = empty("GRP_OLED_SSD1306", col)
    box("OLED_PCB", (OLED_W, OLED_H, PCB_Z1 - PCB_Z0), (0.0, OLED_CY, (PCB_Z0 + PCB_Z1) / 2.0), col, M_pcb_blue, g)
    box("OLED_Glass", (GLASS_W, GLASS_H, GLASS_Z1 - GLASS_Z0), (0.0, GLASS_CY, (GLASS_Z0 + GLASS_Z1) / 2.0), col, M_oled_glass, g)
    # emissive UI plane just in front of the glass
    textured_plane("OLED_ActiveArea_UI", ACTIVE_W, ACTIVE_H, (0.0, GLASS_CY), GLASS_Z1 + 0.02, col, M_oled_ui, g)
    # 4-pin header at bottom edge of PCB (pins pointing back into case)
    box("OLED_Header_Plastic", (10.2, 2.5, 2.0), (0.0, 151.8, PCB_Z0 - 1.0), col, M_black, g)
    for i, px in enumerate([-3.81, -1.27, 1.27, 3.81]):
        cylinder("OLED_Pin_%d" % i, 0.32, 5.2, (px, 151.8, PCB_Z0 - 2.0 - 2.6), 'Z', col, M_gold, g, segs=12)
    # glass "chin" border hint (thin dark frame border not needed)
    return g

def textured_plane(name, w, h, center, z, col, material, parent=None):
    me = bpy.data.meshes.new(name)
    x0, x1 = center[0] - w / 2.0, center[0] + w / 2.0
    y0, y1 = center[1] - h / 2.0, center[1] + h / 2.0
    me.from_pydata([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)], [], [(0, 1, 2, 3)])
    uv = me.uv_layers.new(name="UVMap")
    for i, uvco in enumerate([(0, 0), (1, 0), (1, 1), (0, 1)]):
        uv.data[i].uv = uvco
    me.materials.append(material)
    obj = bpy.data.objects.new(name, me)
    col.objects.link(obj)
    if parent is not None:
        obj.parent = parent
    return obj

# ----------------------------- INTERNALS: RadSensor board -----------------------------
def build_radsensor():
    col = COL_GRP["RadSensor"]; g = empty("GRP_RadSensor", col)
    pcb = box("RadSensor_PCB", (RS_W, RS_Y1 - RS_Y0, RS_PCB_T), (RS_CX, (RS_Y0 + RS_Y1) / 2.0, RS_Z0 + RS_PCB_T / 2.0), col, M_pcb_blue, g)
    # 2-pin screw terminal for tube (bottom end)
    box("RadSensor_HV_Terminal", (10.2, 6.2, 9.5), (RS_CX, 104.0, RS_Z0 + RS_PCB_T + 4.75), col, M_green, g)
    for i, tx in enumerate([-2.5, 2.5]):
        cylinder("RadSensor_TermScrew_%d" % i, 1.7, 0.8, (RS_CX + tx, 104.0, RS_Z0 + RS_PCB_T + 9.5 + 0.4), 'Z', col, M_brass, g, segs=20)
    # 5-pin XH connector for I2C/power at the top end
    box("RadSensor_XH_5pin", (12.5, 5.5, 7.0), (RS_CX, 185.5, RS_Z0 + RS_PCB_T + 3.5), col, M_white, g)
    for i in range(5):
        box("RadSensor_XH_Pin_%d" % i, (1.2, 0.4, 1.8), (RS_CX - 4.2 + i * 2.1, 182.65, RS_Z0 + RS_PCB_T + 3.0), col, M_steel_dark, g)
    # HV transformer/coil
    box("RadSensor_HV_Transformer", (11.0, 10.0, 9.0), (RS_CX - 1.5, 148.0, RS_Z0 + RS_PCB_T + 4.5), col, M_black, g)
    box("RadSensor_HV_Transformer_Top", (9.0, 8.0, 1.0), (RS_CX - 1.5, 148.0, RS_Z0 + RS_PCB_T + 9.0 + 0.5), col, M_ferrite, g)
    # HV capacitors
    for i, cy in enumerate([128.0, 138.0]):
        cylinder("RadSensor_HV_Cap_%d" % i, 3.0, 9.0, (RS_CX + 5.0, cy, RS_Z0 + RS_PCB_T + 4.5), 'Z', col, M_cap_blue, g, segs=24)
        cylinder("RadSensor_HV_CapTop_%d" % i, 2.2, 0.4, (RS_CX + 5.0, cy, RS_Z0 + RS_PCB_T + 9.0 + 0.2), 'Z', col, M_steel, g, segs=24)
    # ICs and passives
    box("RadSensor_IC1", (4.8, 4.0, 1.4), (RS_CX + 3.0, 116.0, RS_Z0 + RS_PCB_T + 0.7), col, M_black, g)
    box("RadSensor_IC2", (4.8, 4.0, 1.4), (RS_CX - 3.0, 163.0, RS_Z0 + RS_PCB_T + 0.7), col, M_black, g)
    for i, (px, py) in enumerate([(-7.0, 160.0), (4.0, 170.0), (-4.0, 175.0), (6.5, 112.0), (-7.0, 128.0), (3.0, 155.0)]):
        box("RadSensor_SMD_%d" % i, (1.8, 1.0, 0.7), (RS_CX + px, py, RS_Z0 + RS_PCB_T + 0.35), col, M_ferrite, g)
    # I2C/control pins/holes at top side near connector (visual)
    return g

# ----------------------------- INTERNALS: SBM-20 Geiger tube -----------------------------
def build_tube():
    col = COL_GRP["Tube"]; g = empty("GRP_SBM20_Tube", col)
    cylinder("SBM20_Glass_Body", TUBE_R, TUBE_LEN, (TUBE_X, TUBE_CY, TUBE_Z), 'Y', col, M_glass, g, segs=48)
    # metal end caps
    cylinder("SBM20_Cap_Bottom", 5.35, 3.4, (TUBE_X, TUBE_CY - TUBE_LEN / 2.0 + 1.7, TUBE_Z), 'Y', col, M_steel, g, segs=40)
    cylinder("SBM20_Cap_Top", 5.35, 3.4, (TUBE_X, TUBE_CY + TUBE_LEN / 2.0 - 1.7, TUBE_Z), 'Y', col, M_steel, g, segs=40)
    # axial leads
    cylinder("SBM20_Lead_Bottom", 0.5, 7.0, (TUBE_X, TUBE_CY - TUBE_LEN / 2.0 - 3.5, TUBE_Z), 'Y', col, M_steel, g, segs=12)
    cylinder("SBM20_Lead_Top", 0.5, 7.0, (TUBE_X, TUBE_CY + TUBE_LEN / 2.0 + 3.5, TUBE_Z), 'Y', col, M_steel, g, segs=12)
    # internal cathode sleeve and anode wire
    cylinder("SBM20_Cathode_Sleeve", 4.2, 70.0, (TUBE_X, TUBE_CY, TUBE_Z), 'Y', col, M_steel_dark, g, segs=32)
    cylinder("SBM20_Anode_Wire", 0.28, 99.0, (TUBE_X, TUBE_CY, TUBE_Z), 'Y', col, M_copper, g, segs=10)
    return g

# ----------------------------- INTERNALS: 18650 cell + holder -----------------------------
def build_battery():
    colB = COL_GRP["Battery"]; colH = COL_GRP["Holder"]
    gb = empty("GRP_18650_Cell", colB); gh = empty("GRP_18650_Holder", colH)
    # holder shell (open-top tray)
    holder = box("Holder_Body", (BH_W, BH_Y1 - BH_Y0, BH_H), (BH_CX, (BH_Y0 + BH_Y1) / 2.0, BH_Z0 + BH_H / 2.0), colH, M_black, gh)
    inner = box("holder_inner", (BH_W - 2 * BH_WALL, (BH_Y1 - BH_Y0) - 2 * 2.5, BH_H + 2.0), (BH_CX, (BH_Y0 + BH_Y1) / 2.0, BH_Z0 + BH_BASE + (BH_H + 2.0) / 2.0), colH)
    boolean(holder, inner, 'DIFFERENCE')
    holder.parent = gh
    # contact plates
    box("Holder_Contact_Top", (14.0, 0.6, 8.0), (BH_CX, BH_Y1 - 2.5 - 0.35, BAT_CZ), colH, M_steel, gh)
    box("Holder_Contact_Bottom", (14.0, 0.8, 8.0), (BH_CX, BH_Y0 + 2.5 + 0.45, BAT_CZ), colH, M_steel, gh)
    # cell
    cylinder("18650_Wrap", BAT_R, BAT_LEN, (BH_CX, BAT_CY, BAT_CZ), 'Y', colB, M_bat_wrap, gb, segs=48)
    cylinder("18650_LabelBand", BAT_R + 0.03, 42.0, (BH_CX, 54.0, BAT_CZ), 'Y', colB, M_bat_label, gb, segs=48)
    # positive cap and insulator
    cylinder("18650_Positive_Cap", 3.5, 0.8, (BH_CX, BAT_CY + BAT_LEN / 2.0 + 0.3, BAT_CZ), 'Y', colB, M_steel, gb, segs=24)
    cylinder("18650_Positive_Ring", 4.6, 0.4, (BH_CX, BAT_CY + BAT_LEN / 2.0 + 0.05, BAT_CZ), 'Y', colB, M_black, gb, segs=24)
    cylinder("18650_Negative_End", 8.7, 0.5, (BH_CX, BAT_CY - BAT_LEN / 2.0 - 0.05, BAT_CZ), 'Y', colB, M_steel_dark, gb, segs=32)
    return gb, gh

# ----------------------------- INTERNALS: TP4056 charger -----------------------------
def build_tp4056():
    col = COL_GRP["TP4056"]; g = empty("GRP_TP4056", col)
    box("TP4056_PCB", (TP_W, TP_Y1 - TP_Y0, 1.0), (TP_CX, (TP_Y0 + TP_Y1) / 2.0, TP_Z0 + 0.5), col, M_pcb_blue, g)
    # micro-USB at bottom end (mouth at Y~2.0, through bottom wall opening)
    box("TP4056_USB_Shell", (8.0, 4.7, 3.0), (TP_CX, 4.15, TP_Z0 + 1.0 + 1.5), col, M_steel, g)
    box("TP4056_USB_Mouth", (6.6, 0.2, 2.0), (TP_CX, 1.85, TP_Z0 + 1.0 + 1.5), col, M_black, g)
    # ICs
    box("TP4056_IC", (4.9, 3.9, 1.6), (TP_CX + 2.7, 14.5, TP_Z0 + 1.0 + 0.8), col, M_black, g)
    box("TP4056_DW01A", (3.0, 2.0, 1.1), (TP_CX - 4.0, 9.0, TP_Z0 + 1.0 + 0.55), col, M_black, g)
    box("TP4056_FS8205", (3.2, 2.8, 1.1), (TP_CX - 4.0, 14.0, TP_Z0 + 1.0 + 0.55), col, M_black, g)
    box("TP4056_Rprog", (2.0, 1.2, 0.6), (TP_CX + 4.0, 8.0, TP_Z0 + 1.0 + 0.3), col, M_ferrite, g)
    box("TP4056_LED_Red", (1.4, 0.8, 0.5), (TP_CX + 4.5, 6.0, TP_Z0 + 1.0 + 0.25), col, M_led_red, g)
    box("TP4056_LED_Green", (1.4, 0.8, 0.5), (TP_CX + 2.4, 6.0, TP_Z0 + 1.0 + 0.25), col, M_led_green, g)
    # solder pads at top end (B+/B-/OUT+/OUT-)
    for i, px in enumerate([-6.0, -3.5, 3.5, 6.0]):
        box("TP4056_Pad_%d" % i, (2.0, 1.8, 0.15), (TP_CX + px, TP_Y1 - 1.5, TP_Z0 + 1.0 + 0.08), col, M_gold, g)
    return g

# ----------------------------- INTERNALS: MT3608 boost converter -----------------------------
def build_mt3608():
    col = COL_GRP["MT3608"]; g = empty("GRP_MT3608", col)
    box("MT3608_PCB", (MT_W, MT_Y1 - MT_Y0, 1.0), (MT_CX, (MT_Y0 + MT_Y1) / 2.0, MT_Z0 + 0.5), col, M_pcb_blue, g)
    # inductor
    box("MT3608_Inductor", (7.2, 7.2, 5.0), (MT_CX - 2.5, 58.0, MT_Z0 + 1.0 + 2.5), col, M_ferrite, g)
    # trimpot with brass screw
    box("MT3608_Trimpot", (4.5, 4.5, 4.2), (MT_CX + 4.0, 56.0, MT_Z0 + 1.0 + 2.1), col, M_cap_blue, g)
    cylinder("MT3608_Trimpot_Screw", 1.6, 0.6, (MT_CX + 4.0, 56.0, MT_Z0 + 1.0 + 4.2 + 0.3), 'Z', col, M_brass, g, segs=12)
    # diode, IC, capacitors
    box("MT3608_Diode", (3.2, 4.5, 2.4), (MT_CX + 4.5, 48.5, MT_Z0 + 1.0 + 1.2), col, M_black, g)
    box("MT3608_IC", (3.2, 3.2, 1.2), (MT_CX + 3.0, 42.0, MT_Z0 + 1.0 + 0.6), col, M_black, g)
    for i, (px, py) in enumerate([(-5.0, 32.5), (-4.5, 45.0)]):
        cylinder("MT3608_Cap_%d" % i, 2.3, 5.0, (MT_CX + px, py, MT_Z0 + 1.0 + 2.5), 'Z', col, M_cap_blue, g, segs=24)
        cylinder("MT3608_CapTop_%d" % i, 1.8, 0.3, (MT_CX + px, py, MT_Z0 + 1.0 + 5.15), 'Z', col, M_steel, g, segs=20)
    # pin headers at both ends
    for yh in [MT_Y0 + 1.5, MT_Y1 - 1.5]:
        box("MT3608_Header", (10.0, 2.4, 2.4), (MT_CX, yh, MT_Z0 + 1.0 + 1.2), col, M_black, g)
        for px in (-3.8, -1.3, 1.3, 3.8):
            cylinder("MT3608_Pin", 0.3, 3.2, (MT_CX + px, yh, MT_Z0 + 1.0 + 2.4 + 0.4), 'Z', col, M_gold, g, segs=10)
    return g

# ----------------------------- INTERNALS: panel-mount rocker switch SA1 (14 x 9 cutout) -----------------------------
def build_switch():
    """Panel-mount rocker switch (snap-in): bezel 14.9 x 9.9 mm, body through 14 x 9 mm cutout, 2 pins."""
    col = COL_GRP["Switch"]; g = empty("GRP_Switch_Rocker", col)
    # behind-panel body passing through the panel cutout (8.8 x 13.8 mm, 0.2 mm clearance per side)
    prism_y("Rocker_Body", ROCKER_BODY_W, ROCKER_BODY_H, ROCKER_BODY_R, SW_X, SW_Z, ROCKER_BODY_Y0, ROCKER_BODY_Y1, col, M_black, g)
    # front bezel frame on the outside of the end wall
    bezel = prism_y("Rocker_Bezel", ROCKER_BEZEL_W, ROCKER_BEZEL_H, ROCKER_BEZEL_R, SW_X, SW_Z, ROCKER_BEZEL_Y0, ROCKER_BEZEL_Y1, col, M_black, g)
    btn_cut = prism_y("Rocker_Bezel_Opening", ROCKER_BTN_W + 0.2, ROCKER_BTN_H + 0.2, ROCKER_BTN_R, SW_X, SW_Z, ROCKER_BEZEL_Y0 - 0.6, ROCKER_BTN_Y1 + 0.2, col, None, None)
    boolean(bezel, btn_cut, 'DIFFERENCE')
    bezel.parent = g
    # rocker button
    prism_y("Rocker_Button", ROCKER_BTN_W, ROCKER_BTN_H, ROCKER_BTN_R, SW_X, SW_Z, ROCKER_BTN_Y0, ROCKER_BTN_Y1, col, M_switch_btn, g)
    # "I" and "O" markings on the button face (outside face at +Y)
    box("Rocker_Mark_I", (0.7, 0.12, 3.0), (SW_X, ROCKER_BTN_Y0 - 0.02, SW_Z + 3.2), col, M_white, g)
    cylinder("Rocker_Mark_O_White", 1.35, 0.12, (SW_X, ROCKER_BTN_Y0 - 0.02, SW_Z - 3.2), 'Y', col, M_white, g, segs=24)
    cylinder("Rocker_Mark_O_Inner", 0.88, 0.12, (SW_X, ROCKER_BTN_Y0 - 0.035, SW_Z - 3.2), 'Y', col, M_switch_btn, g, segs=24)
    # two solder terminals at the back (inside the case)
    for i, tz in enumerate(ROCKER_TERM_Z):
        box("Rocker_Terminal_%d" % i, (ROCKER_TERM_W, ROCKER_TERM_LEN, ROCKER_TERM_T), (SW_X, ROCKER_TERM_Y0 + ROCKER_TERM_LEN / 2.0, tz), col, M_brass, g)
    return g

# ----------------------------- INTERNALS: wires -----------------------------
def wire(name, points, radius, col, material, parent=None):
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = radius
    cu.bevel_resolution = 2
    cu.resolution_u = 12
    sp = cu.splines.new('BEZIER')
    sp.bezier_points.add(len(points) - 1)
    for bp, co in zip(sp.bezier_points, points):
        bp.co = co
        bp.handle_left_type = 'AUTO'
        bp.handle_right_type = 'AUTO'
    obj = bpy.data.objects.new(name, cu)
    col.objects.link(obj)
    cu.materials.append(material)
    if parent is not None:
        obj.parent = parent
    return obj

def build_wires():
    """Complete stage-1 harness: power, GND, 3V3, I2C, battery, HV (18 wires).
    ESP32 pin mapping (DOIT DevKit V1, 30-pin, USB at +Y):
      left row x=-9.7, 15 pins from USB end: 1=3V3, 2=GND, 11=GPIO21/SDA, 14=GPIO22/SCL
      right row x=15.7: 1=VIN(5V), 2=GND;  INT (GPIO34) is not used at stage 1.
    RadSensor XH-5 pins (left to right): 1=VCC, 2=GND, 3=SCL, 4=SDA, 5=INT (not wired).
    OLED 4-pin header (left to right): VCC, GND, SCL, SDA.
    TP4056 pads (left to right at top edge): OUT+, OUT-, B+, B-.
    MT3608: bottom header pins IN+, IN- (x=15.7, 18.2 at Y=29.5); top header pins OUT+, OUT- (x=15.7, 18.2 at Y=63.7).
    SA1 rocker (bottom end wall above charging USB): terminals Z=23.0 (TP4056 OUT+ side) and
    Z=18.0 (MT3608 IN+ side), X=19.5, Y=16.8..20.8.
    """
    col = COL_GRP["Wires"]; g = empty("GRP_Wires", col)
    # ---- high-voltage tube wires (RadSensor terminal -> SBM-20 leads) ----
    wire("Wire_HV_Anode", [(-27.5, 104.0, 17.6), (-21.0, 101.0, 19.6), (-6.0, 92.0, 21.5), (12.0, 80.0, 21.5), (25.0, 70.5, 19.5), (28.0, 68.0, 18.0)], 0.55, col, M_red, g)
    wire("Wire_HV_Cathode", [(-23.5, 104.0, 17.6), (-17.0, 110.0, 21.8), (-7.0, 126.0, 23.5), (2.0, 148.0, 24.5), (10.0, 166.0, 25.2), (17.0, 177.0, 23.5), (25.0, 182.2, 20.5), (28.0, 183.0, 18.0)], 0.55, col, M_black_wire, g)

    # ---- RadSensor XH-5 harness -> ESP32 pins ----
    wire("Wire_RadSensor_VCC", [(-29.7, 186.0, 14.25), (-26.5, 190.5, 14.0), (-20.0, 195.0, 13.4), (-13.5, 197.3, 13.4), (-9.7, 197.5, 13.45)], 0.45, col, M_red, g)
    wire("Wire_RadSensor_GND", [(-27.6, 186.0, 14.25), (-24.5, 189.5, 13.8), (-18.0, 193.5, 13.4), (-12.5, 194.9, 13.4), (-9.7, 194.96, 13.45)], 0.45, col, M_black_wire, g)
    wire("Wire_RadSensor_SCL", [(-25.5, 186.0, 14.25), (-21.5, 184.5, 15.8), (-17.0, 176.5, 16.7), (-13.2, 168.5, 14.6), (-10.8, 165.0, 13.6), (-9.7, 164.48, 13.45)], 0.40, col, M_yellow_wire, g)
    wire("Wire_RadSensor_SDA", [(-23.4, 186.0, 14.25), (-20.3, 183.0, 16.0), (-17.0, 177.0, 16.8), (-13.6, 173.5, 14.6), (-10.8, 172.3, 13.6), (-9.7, 172.1, 13.45)], 0.40, col, M_green_wire, g)

    # ---- OLED 4-pin harness -> ESP32 pins ----
    wire("Wire_OLED_VCC", [(-3.81, 151.8, 23.7), (-4.5, 147.5, 22.0), (-9.5, 150.5, 17.5), (-13.0, 160.0, 14.5), (-13.0, 190.0, 13.3), (-11.2, 196.5, 13.4), (-9.7, 197.5, 13.45)], 0.45, col, M_red, g)
    wire("Wire_OLED_GND", [(-1.27, 151.8, 23.7), (-4.8, 147.8, 21.8), (-9.5, 154.0, 17.0), (-13.0, 165.0, 14.5), (-13.0, 190.0, 13.3), (-11.5, 194.2, 13.4), (-9.7, 194.96, 13.45)], 0.45, col, M_black_wire, g)
    wire("Wire_OLED_SCL", [(1.27, 151.8, 23.7), (-0.5, 147.5, 22.0), (-5.5, 149.5, 17.8), (-9.5, 154.0, 14.5), (-12.8, 158.5, 13.8), (-11.5, 163.0, 13.6), (-9.7, 164.48, 13.45)], 0.40, col, M_yellow_wire, g)
    wire("Wire_OLED_SDA", [(3.81, 151.8, 23.7), (0.5, 147.0, 22.0), (-4.8, 148.5, 17.8), (-8.8, 155.5, 14.5), (-12.8, 166.0, 13.8), (-11.5, 171.0, 13.6), (-9.7, 172.1, 13.45)], 0.40, col, M_green_wire, g)

    # ---- 18650 holder -> TP4056 B+/B- pads (B+ = holder top end contact, B- = holder bottom end contact) ----
    wire("Wire_Battery_Plus", [(-15.6, 94.15, 13.75), (-15.8, 94.8, 19.0), (-14.5, 96.0, 22.7), (-11.8, 96.3, 23.0), (-8.8, 93.5, 22.5), (-6.5, 86.0, 16.0), (-4.5, 75.0, 11.0), (-2.0, 58.0, 9.4), (2.5, 38.0, 9.0), (7.0, 28.6, 8.9), (14.0, 26.5, 8.0), (23.0, 24.0, 6.60)], 0.85, col, M_red, g)
    wire("Wire_Battery_Minus", [(-15.6, 22.95, 13.75), (-15.2, 23.4, 19.0), (-13.8, 24.6, 22.6), (-11.5, 25.2, 22.95), (-8.8, 27.0, 22.4), (-6.5, 34.0, 17.0), (-4.5, 45.0, 11.5), (-1.5, 56.0, 9.6), (4.0, 38.0, 9.2), (8.0, 28.6, 9.0), (16.5, 26.8, 8.0), (25.5, 24.0, 6.60)], 0.85, col, M_black_wire, g)

    # ---- power chain: TP4056 OUT+ -> SA1 -> MT3608 IN+ ----
    wire("Wire_Load_TP_OUT_to_SA1", [(13.5, 24.0, 6.60), (14.8, 26.4, 7.6), (17.0, 25.8, 12.0), (18.8, 23.6, 17.0), (19.5, 21.2, 20.2), (19.5, 20.7, 23.0)], 0.90, col, M_red, g)
    wire("Wire_Load_SA1_to_MT_IN", [(19.5, 20.7, 18.0), (20.5, 22.5, 16.5), (20.2, 26.0, 14.3), (17.5, 28.5, 13.2), (15.7, 29.5, 12.9)], 0.90, col, M_red, g)

    # ---- common GND: TP4056 OUT- -> MT IN- -> MT OUT- -> ESP32 GND (left row pin 2) ----
    wire("Wire_GND_TP_OUT_to_MT_IN", [(16.0, 24.0, 6.60), (16.5, 26.5, 8.0), (17.0, 28.0, 10.5), (18.2, 29.5, 12.9)], 0.80, col, M_black_wire, g)
    wire("Wire_GND_MT_IN_to_MT_OUT", [(18.2, 29.5, 12.9), (28.5, 29.6, 11.2), (30.2, 40.0, 10.6), (30.2, 54.0, 10.6), (28.5, 63.0, 11.5), (18.2, 63.7, 12.9)], 0.70, col, M_black_wire, g)
    wire("Wire_GND_MT_OUT_to_ESP32", [(18.2, 63.7, 12.9), (12.5, 67.0, 11.3), (7.0, 82.0, 9.6), (3.0, 104.0, 9.4), (-4.0, 122.0, 9.4), (-10.0, 140.0, 9.4), (-12.8, 152.0, 9.6), (-13.0, 175.0, 10.5), (-12.2, 190.0, 11.8), (-11.0, 194.0, 13.2), (-9.7, 194.96, 13.45)], 0.80, col, M_black_wire, g)

    # ---- 5 V: MT3608 OUT+ -> ESP32 VIN (right row pin 1) ----
    wire("Wire_5V_MT_OUT_to_ESP32_VIN", [(15.7, 63.7, 12.9), (12.0, 67.0, 11.2), (6.0, 82.0, 11.0), (-2.0, 112.0, 10.8), (-9.0, 140.0, 11.0), (-10.5, 149.0, 12.0), (-4.0, 154.0, 13.2), (4.0, 162.0, 13.4), (10.0, 178.0, 13.0), (13.5, 188.0, 11.5), (15.7, 197.5, 13.45)], 0.85, col, M_orange_wire, g)
    return g
print("Building internals...")
ti = time.time()
G_ESP = build_esp32()
G_OLED = build_oled()
G_RS = build_radsensor()
G_TUBE = build_tube()
G_BAT, G_HOLDER = build_battery()
G_TP = build_tp4056()
G_MT = build_mt3608()
G_SW = build_switch()
G_WIRES = build_wires()
# small assembly clearances so parts rest on supports / backplate without coplanar z-fighting
G_ESP.location.z = 2.05
G_RS.location.z = 3.05      # lifted 3 mm on support posts (HV/terminal clearance, screw bosses)
G_TP.location.z = 3.05      # lifted 3 mm on support posts (lowered 2 mm to free space for switch above charge port)
G_MT.location.z = 5.05      # lifted 5 mm on support posts
G_HOLDER.location.z = 0.05
G_BAT.location.z = 0.10
G_SW.location.y = 0.0
bpy.context.view_layer.update()
print("Internals built in %.1fs" % (time.time() - ti))

# ----------------------------- VERIFICATION -----------------------------
def group_bbox(col):
    mw_objs = [o for o in col.all_objects if o.type == 'MESH']
    if not mw_objs:
        return None
    mn = [1e9, 1e9, 1e9]; mx = [-1e9, -1e9, -1e9]
    for o in mw_objs:
        for c in o.bound_box:
            w = o.matrix_world @ Vector(c)
            for i in range(3):
                mn[i] = min(mn[i], w[i]); mx[i] = max(mx[i], w[i])
    return [round(v, 2) for v in mn], [round(v, 2) for v in mx]

def group_bvh(col):
    verts = []; polys = []
    for ob in col.all_objects:
        if ob.type != 'MESH':
            continue
        me = ob.data; me.calc_loop_triangles(); off = len(verts); mw = ob.matrix_world
        verts.extend([tuple(mw @ v.co) for v in me.vertices])
        polys.extend([[off + i for i in t.vertices] for t in me.loop_triangles])
    if not polys:
        return None, 0
    from mathutils.bvhtree import BVHTree
    return BVHTree.FromPolygons(verts, polys, all_triangles=True, epsilon=0.0), len(polys)

report = {"case": {}, "groups": {}, "collisions": {}, "checks": {}}
report["case"]["body"] = stats(BODY)
report["case"]["lid"] = stats(LID)
report["case"]["tube_clamp"] = stats(CLAMPS["caps"][0])
report["case"]["board_clamp_foot"] = stats(RETAINERS["feet"][0])
report["case"]["battery_clamp_bar"] = stats(RETAINERS["bar"])

groups = [("ESP32", COL_GRP["ESP32"]), ("OLED", COL_GRP["OLED"]), ("RadSensor", COL_GRP["RadSensor"]), ("Tube", COL_GRP["Tube"]),
          ("Battery", COL_GRP["Battery"]), ("Holder", COL_GRP["Holder"]), ("TP4056", COL_GRP["TP4056"]),
          ("MT3608", COL_GRP["MT3608"]), ("Switch", COL_GRP["Switch"])]
for gname, col in groups:
    bb = group_bbox(col)
    report["groups"][gname] = {"bbox_min": bb[0] if bb else None, "bbox_max": bb[1] if bb else None}

bvh = {}
for gname, col in groups:
    t, n = group_bvh(col)
    if t is not None:
        bvh[gname] = t

# collisions between internal groups
coll = []
names = [g[0] for g in groups]
for i in range(len(names)):
    for j in range(i + 1, len(names)):
        a, b = names[i], names[j]
        if a in bvh and b in bvh:
            ov = bvh[a].overlap(bvh[b])
            if ov:
                coll.append([a, b, len(ov)])
report["collisions"]["between_internals"] = coll

# collisions of each group with body and lid
body_tree, _ = group_bvh(COL_CASE) if False else (None, None)
def obj_bvh(obj):
    me = obj.data; me.calc_loop_triangles(); mw = obj.matrix_world
    verts = [tuple(mw @ v.co) for v in me.vertices]
    polys = [tuple(t.vertices) for t in me.loop_triangles]
    from mathutils.bvhtree import BVHTree
    return BVHTree.FromPolygons(verts, polys, all_triangles=True, epsilon=0.0)
tb = obj_bvh(BODY); tl = obj_bvh(LID)
coll_body = []; coll_lid = []
for gname in bvh:
    ov = tb.overlap(bvh[gname])
    if ov:
        coll_body.append([gname, len(ov)])
    ov2 = tl.overlap(bvh[gname])
    if ov2:
        coll_lid.append([gname, len(ov2)])
report["collisions"]["with_body"] = coll_body
report["collisions"]["with_lid"] = coll_lid

# detachable clamp caps: must be clear of body, lid, and all internals (screws intentionally engage pilot holes)
def objects_bvh(objs):
    verts = []; polys = []
    for ob in objs:
        me = ob.data; me.calc_loop_triangles(); mw = ob.matrix_world; off = len(verts)
        verts.extend([tuple(mw @ v.co) for v in me.vertices])
        polys.extend([[off + i for i in t.vertices] for t in me.loop_triangles])
    from mathutils.bvhtree import BVHTree
    return BVHTree.FromPolygons(verts, polys, all_triangles=True, epsilon=0.0)
caps_tree = objects_bvh(CLAMPS["caps"])
cap_coll = {"caps_vs_body": len(caps_tree.overlap(tb)), "caps_vs_lid": len(caps_tree.overlap(tl)), "caps_vs_internals": {}}
for gname in bvh:
    ov = caps_tree.overlap(bvh[gname])
    if ov:
        cap_coll["caps_vs_internals"][gname] = len(ov)
report["collisions"]["clamp_caps"] = cap_coll

# board feet and battery clamp bar: must be clear of body, lid, internals and tube caps
feet_tree = objects_bvh(RETAINERS["feet"])
bar_tree = objects_bvh([RETAINERS["bar"]])
ret_coll = {"feet_vs_body": len(feet_tree.overlap(tb)), "feet_vs_lid": len(feet_tree.overlap(tl)),
            "bar_vs_body": len(bar_tree.overlap(tb)), "bar_vs_lid": len(bar_tree.overlap(tl)),
            "feet_vs_internals": {}, "bar_vs_internals": {}}
for gname in bvh:
    ov = feet_tree.overlap(bvh[gname])
    if ov:
        ret_coll["feet_vs_internals"][gname] = len(ov)
    ov2 = bar_tree.overlap(bvh[gname])
    if ov2:
        ret_coll["bar_vs_internals"][gname] = len(ov2)
for nm, tr in [("feet", feet_tree), ("bar", bar_tree)]:
    ov = tr.overlap(caps_tree)
    if ov:
        ret_coll[nm + "_vs_tube_caps"] = len(ov)
report["collisions"]["retainers"] = ret_coll

# key clearances
report["checks"]["enclosure_outer_mm"] = [W, L, T]
report["checks"]["cavity_inner_mm"] = [CAV_W, CAV_L, round(Z_RIM - BACK_T, 1)]
report["checks"]["z_rim"] = Z_RIM
report["checks"]["tube_clamp"] = {
    "pedestal_mm": [round(CLAMP_X1 - CLAMP_X0, 1), round(2 * CLAMP_Y_HALF, 1), round(CLAMP_TOP_Z - BACK_T, 1)],
    "cap_size_mm": [round(CAP_X1 - CAP_X0, 1), round(2 * CAP_Y_HALF, 1), round(CAP_Z1 - CAP_Z0, 2)],
    "slot_width_mm": round(2 * CLAMP_SLOT_HALF, 1),
    "screws": "2 x M2.5x8 per cap (4 total); pilot hole 2.1 mm x 6 mm in pedestal; clearance 2.8 mm in cap",
    "screw_head_top_z": round(CAP_Z1 + 0.05 + CAP_SCREW_HEAD_H, 2),
    "clearance_to_lid_lip_mm": round((Z_RIM - 1.6) - (CAP_Z1 + 0.05 + CAP_SCREW_HEAD_H), 2),
}

report["checks"]["retainers"] = {
    "board_feet_count": len(RETAINERS["feet"]),
    "foot_size_mm": [round(FOOT_OVERLAP + FOOT_OUT, 1), FOOT_W, FOOT_T],
    "foot_screw": "M2x6; clearance Ø2.2 in foot; pilot Ø1.8 x 4.2 mm in printed boss",
    "feet_by_board": {bn: sum(1 for f in BOARD_FEET if f[0] == bn) for bn in ("ESP32", "RadSensor", "TP4056", "MT3608")},
    "battery_bar_size_mm": [round(BATT_CLAMP_X1 - BATT_CLAMP_X0, 1), round(BATT_CLAMP_Y1 - BATT_CLAMP_Y0, 1), round(BATT_CLAMP_Z1 - BATT_CLAMP_Z0, 2)],
    "battery_bar_screws": "2 x M2x8; clearance Ø2.2 in bar; pilot Ø1.8 x 6.2 mm in tall bosses",
    "battery_bar_head_top_z": round(BATT_CLAMP_Z1 + 0.03 + M2_HEAD_H, 2),
    "battery_bottom_stops": "2 fixed lugs with 7 mm central wire channel, top z=10.2",
    "board_heights_z": {"ESP32_top": 8.65, "RadSensor_top": 7.05, "TP4056_top": 6.45, "MT3608_top": 8.45},
}

report["checks"]["rocker_switch"] = {
    "nominal_cutout_mm": [9.0, 14.0],
    "modeled_cutout_mm": [ROCKER_CUT_W, ROCKER_CUT_H],
    "cutout_radius_mm": ROCKER_CUT_R,
    "panel_wall_mm": WALL,
    "bezel_mm": [ROCKER_BEZEL_W, ROCKER_BEZEL_H],
    "bezel_protrusion_mm": round(-ROCKER_BEZEL_Y0, 2),
    "body_mm": [ROCKER_BODY_W, ROCKER_BODY_H, round(ROCKER_BODY_Y1 - ROCKER_BODY_Y0, 1)],
    "body_in_cutout_clearance_per_side_mm": round((ROCKER_CUT_W - ROCKER_BODY_W) / 2.0, 2),
    "center_xz": [SW_X, SW_Z],
    "terminals": "2 pins, back Y=%.1f..%.1f mm, Z=%.1f/%.1f mm" % (ROCKER_TERM_Y0, ROCKER_TERM_Y0 + ROCKER_TERM_LEN, ROCKER_TERM_Z[0], ROCKER_TERM_Z[1]),
    "wall": "charging end wall Y=0, switch above USB port"
}

# ----------------------------- SAVE + EXPORT -----------------------------
scene["dosimeter_case_params"] = json.dumps({
    "outer_mm": [W, L, T], "wall": WALL, "back": BACK_T, "lid": LID_T,
    "oled_window_mm": [WIN_W, WIN_H], "screw_positions": SCREWS, "tube_clamp": "2 pcs separate caps, 4 x M2.5x8, pilot 2.1 mm",
    "retainers": "9 board feet M2x6 + 1 battery clamp bar M2x8, separate printable parts", "notes": "1 BU = 1 mm; Z=0 back, Z=T front; Y=0 charging end, Y=L ESP32 USB end; tube clamp caps and board/battery retainers are separate printable parts"
})

def export_stl(obj, path):
    print("Exporting", path)
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    try:
        bpy.ops.wm.stl_export(filepath=path, export_selected_objects=True, global_scale=1.0, use_scene_unit=False, apply_modifiers=True)
    except Exception:
        print("wm.stl_export failed, trying export_mesh.stl:", traceback.format_exc())
        bpy.ops.export_mesh.stl(filepath=path, use_selection=True, global_scale=1.0)
    bpy.ops.object.select_all(action='DESELECT')

def export_clamp_centered(cap_obj, path):
    me2 = cap_obj.data.copy()
    me2.transform(cap_obj.matrix_world.copy())
    xs = [v.co.x for v in me2.vertices]; ys = [v.co.y for v in me2.vertices]; zs = [v.co.z for v in me2.vertices]
    cx = (min(xs) + max(xs)) / 2.0; cy = (min(ys) + max(ys)) / 2.0; z0 = min(zs)
    me2.transform(Matrix.Translation((-cx, -cy, -z0)))
    temp = bpy.data.objects.new("_tmp_clamp_export", me2)
    COL_CLAMPS.objects.link(temp)
    try:
        export_stl(temp, path)
    finally:
        bpy.data.objects.remove(temp, do_unlink=True)
        if me2.users == 0:
            bpy.data.meshes.remove(me2)

try:
    export_stl(BODY, os.path.join(EXPORT_DIR, "dosimeter_case_body.stl"))
    export_stl(LID, os.path.join(EXPORT_DIR, "dosimeter_case_lid.stl"))
    export_clamp_centered(CLAMPS["caps"][0], os.path.join(EXPORT_DIR, "dosimeter_tube_clamp.stl"))
    export_clamp_centered(RETAINERS["feet"][0], os.path.join(EXPORT_DIR, "dosimeter_board_clamp_foot.stl"))
    export_clamp_centered(RETAINERS["bar"], os.path.join(EXPORT_DIR, "dosimeter_battery_clamp_bar.stl"))
    report["exports"] = ["dosimeter_case_body.stl", "dosimeter_case_lid.stl", "dosimeter_tube_clamp.stl (2 pcs)",
                         "dosimeter_board_clamp_foot.stl (9 pcs)", "dosimeter_battery_clamp_bar.stl (1 pc)"]
except Exception:
    report["exports_error"] = traceback.format_exc()

try:
    report["blend_saved"] = list(bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH))
except Exception:
    report["blend_save_error"] = traceback.format_exc()

print("REPORT:", json.dumps(report, ensure_ascii=False, indent=1))
__result__ = report



