# -*- coding: utf-8 -*-
# Studio setup + preview renders for the dosimeter enclosure (Blender 5.x EEVEE)
import bpy, math, os, time, traceback
from mathutils import Vector, Matrix

ROOT = "C:/Users/sergo/arduino/dosimeter/hardware/cad"
RENDERS = os.path.join(ROOT, "renders")
os.makedirs(RENDERS, exist_ok=True)
scene = bpy.context.scene
scene.render.engine = 'BLENDER_EEVEE'
scene.render.resolution_x = 1600
scene.render.resolution_y = 1200
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGB'
scene.render.film_transparent = False
scene.render.use_file_extension = True
try:
    scene.render.image_settings.color_depth = '8'
except Exception:
    pass
try:
    scene.eevee.taa_render_samples = 64
except Exception:
    pass
try:
    scene.eevee.use_raytracing = True
except Exception:
    pass
try:
    scene.eevee.use_shadows = True
except Exception:
    pass

# view transform
try:
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
except Exception:
    try:
        scene.view_settings.view_transform = 'Standard'
    except Exception:
        pass
try:
    scene.view_settings.exposure = 0.3
except Exception:
    pass

# --- collection management ---
def get_or_new_col(name):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
        scene.collection.children.link(c)
    return c

COL_ST = get_or_new_col("Studio")
# clear old studio objects
for ob in list(COL_ST.objects):
    me = ob.data
    bpy.data.objects.remove(ob, do_unlink=True)
    if me is not None and getattr(me, 'users', 1) == 0 and isinstance(me, bpy.types.Mesh):
        try: bpy.data.meshes.remove(me)
        except Exception: pass

def studio_mat(name, hexv, rough=0.6):
    mat = bpy.data.materials.get(name)
    if mat: 
        return mat
    mat = bpy.data.materials.new(name); mat.use_nodes = True
    b = mat.node_tree.nodes.get('Principled BSDF')
    h = hexv.lstrip('#')
    c = tuple(int(h[i:i+2],16)/255.0 for i in (0,2,4))
    lin = tuple((x/12.92 if x<=0.04045 else ((x+0.055)/1.055)**2.4) for x in c)
    b.inputs['Base Color'].default_value = (*lin, 1)
    b.inputs['Roughness'].default_value = rough
    return mat

# world backdrop (light neutral blue-grey studio)
world = bpy.data.worlds.get("DosimeterStudioWorld") or bpy.data.worlds.new("DosimeterStudioWorld")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes.get('Background')
bg.inputs['Color'].default_value = (0.62, 0.68, 0.76, 1.0)
bg.inputs['Strength'].default_value = 0.55

# ground plane
import bmesh
me = bpy.data.meshes.new("Studio_Ground")
bm = bmesh.new()
bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=3000.0)
bm.to_mesh(me); bm.free()
ground = bpy.data.objects.new("Studio_Ground", me); COL_ST.objects.link(ground)
ground.location = (0, 100, -1.0)
me.materials.append(studio_mat("Studio_GroundMat", "#C9CED6", rough=0.75))

# lights (sun lights for consistent exposure at mm-scale coordinates)
def make_sun(name, pos, target, strength, angle_deg=12.0, color=(1,1,1)):
    ld = bpy.data.lights.new(name, 'SUN')
    ld.energy = strength
    ld.angle = math.radians(angle_deg)
    ld.color = color
    ob = bpy.data.objects.new(name, ld); COL_ST.objects.link(ob)
    ob.location = pos
    direction = Vector(target) - Vector(pos)
    ob.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
    return ob

key = make_sun("Studio_Key", (-260, 380, 520), (0, 103, 15), 3.2, 14.0, (1.0, 0.98, 0.95))
fill = make_sun("Studio_Fill", (380, 40, 300), (0, 103, 15), 1.1, 25.0, (0.9, 0.95, 1.0))
rim = make_sun("Studio_Rim", (60, -260, 420), (0, 103, 15), 1.6, 18.0, (1.0, 1.0, 1.0))

# camera
camd = bpy.data.cameras.new("Studio_Camera")
camd.lens = 58.0
camd.sensor_width = 36.0
camd.clip_start = 1.0
camd.clip_end = 100000.0
cam = bpy.data.objects.new("Studio_Camera", camd); COL_ST.objects.link(cam)
scene.camera = cam

def set_camera(pos, target, lens=58.0, ortho=False, ortho_scale=260.0):
    cam.location = pos
    direction = Vector(target) - Vector(pos)
    cam.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
    camd.type = 'ORTHO' if ortho else 'PERSP'
    camd.lens = lens
    if ortho:
        camd.ortho_scale = ortho_scale

# --- visibility helpers ---
LID = bpy.data.objects.get("Case_Lid")
BODY = bpy.data.objects.get("Case_Body")
G_OLED = bpy.data.objects.get("GRP_OLED_SSD1306")

def set_hidden(colname_or_names, hidden=True):
    if isinstance(colname_or_names, str):
        colname_or_names = [colname_or_names]
    for cn in colname_or_names:
        col = bpy.data.collections.get(cn)
        if col is None:
            continue
        for ob in col.all_objects:
            ob.hide_render = hidden
            ob.hide_viewport = hidden

def all_visible():
    for ob in bpy.data.objects:
        if ob.type in ('MESH', 'CURVE', 'EMPTY'):
            ob.hide_render = False
            ob.hide_viewport = False
    if LID is not None:
        LID.location = (0, 0, 0)
    if G_OLED is not None:
        G_OLED.location = (0, 0, 0)
    for rn in ("GRP_Clamp_A", "GRP_Clamp_B", "GRP_Ret_ESP32", "GRP_Ret_RadSensor", "GRP_Ret_TP4056", "GRP_Ret_MT3608", "GRP_Ret_Battery"):
        rob = bpy.data.objects.get(rn)
        if rob is not None:
            rob.location = (0, 0, 0)

def render_to(name):
    path = os.path.join(RENDERS, name)
    scene.render.filepath = path
    t = time.time()
    bpy.ops.render.render(write_still=True)
    print("RENDERED", path, "in %.1fs" % (time.time() - t))
    return path

# ---------- 01 hero closed ----------
all_visible()
set_camera((195, -215, 410), (0, 104, 14), lens=62.0)
p1 = render_to("01_hero_closed.png")

# ---------- 02 open internals (lid + OLED hidden) ----------
all_visible()
if LID: LID.hide_render = True
set_hidden(["OLED"], True)
set_camera((235, 410, 560), (0, 104, 10), lens=60.0)
p2 = render_to("02_open_internals.png")

# ---------- 03 exploded: lid + OLED lifted ----------
all_visible()
if LID: LID.location = (-112.0, 0, 68.0)
if G_OLED: G_OLED.location = (-112.0, 0, 68.0)
for ob in bpy.data.objects:
    if ob.name.startswith("Wire_OLED_"):
        ob.hide_render = True
# lift the detachable tube clamp caps + their screws off the tube
for rn in ("GRP_Clamp_A", "GRP_Clamp_B"):
    rob = bpy.data.objects.get(rn)
    if rob is not None:
        rob.location = (0, 0, 22.0)
for rn, dz in [("GRP_Ret_ESP32", 14.0), ("GRP_Ret_RadSensor", 14.0), ("GRP_Ret_TP4056", 14.0), ("GRP_Ret_MT3608", 14.0), ("GRP_Ret_Battery", 18.0)]:
    rob = bpy.data.objects.get(rn)
    if rob is not None:
        rob.location = (0, 0, dz)
set_camera((300, -330, 430), (0, 104, 48), lens=58.0)
p3 = render_to("03_exploded.png")

# ---------- 04 top layout ortho (lid hidden, OLED hidden) ----------
all_visible()
if LID: LID.hide_render = True
set_hidden(["OLED"], True)
for ob in bpy.data.objects:
    if ob.name.startswith("Tube_Clamp_") or ob.name.startswith("Clamp_Screw_"):
        ob.hide_render = True
cam.location = (0, 103, 800)
cam.rotation_euler = (0.0, 0.0, math.radians(90.0))
camd.type = 'ORTHO'
camd.ortho_scale = 236.0
p4 = render_to("04_top_layout.png")

# ---------- 05 close-up: detachable tube clamp, cap B lifted ----------
all_visible()
if LID: LID.hide_render = True
set_hidden(["OLED"], True)
for ob in bpy.data.objects:
    if ob.name.startswith("Wire_OLED_"):
        ob.hide_render = True
gb = bpy.data.objects.get("GRP_Clamp_B")
if gb is not None:
    gb.location = (0, 0, 24.0)
set_camera((112, 232, 196), (27, 163, 24), lens=62.0)
p5 = render_to("05_tube_clamp_open.png")

# ---------- 06 single printable clamp part ----------
all_visible()
for ob in bpy.data.objects:
    if ob.type in ('MESH', 'CURVE') and ob.name != "Studio_Ground":
        ob.hide_render = True
cap_src = bpy.data.objects.get("Tube_Clamp_A")
if cap_src is not None:
    me2 = cap_src.data.copy()
    me2.transform(cap_src.matrix_world.copy())
    xs = [v.co.x for v in me2.vertices]; ys = [v.co.y for v in me2.vertices]; zs = [v.co.z for v in me2.vertices]
    cx = (min(xs) + max(xs)) / 2.0; cy = (min(ys) + max(ys)) / 2.0; zmin = min(zs)
    me2.transform(Matrix.Translation((-cx, -cy, -zmin - 0.99)))
    tmp = bpy.data.objects.new("_Clamp_Display", me2)
    COL_ST.objects.link(tmp)
    set_camera((46, -56, 44), (0, 0, 1.2), lens=85.0)
    p6 = render_to("06_tube_clamp_part.png")
    bpy.data.objects.remove(tmp, do_unlink=True)
    if me2.users == 0:
        bpy.data.meshes.remove(me2)

# ---------- 07 close-up: board feet + battery holder clamp installed ----------
all_visible()
if LID: LID.hide_render = True
set_hidden(["OLED"], True)
for ob in bpy.data.objects:
    if ob.name.startswith("Wire_OLED_"):
        ob.hide_render = True
set_camera((175, -105, 250), (-6, 52, 14), lens=72.0)
p7 = render_to("07_board_and_battery_clamps.png")

# ---------- 08 rocker switch installed (close-up of charging end, switch above USB) ----------
all_visible()
set_camera((58, -84, 54), (16, 6, 16), lens=64.0)
p8 = render_to("08_rocker_switch.png")

# ---------- 09 switch cutout (switch removed) ----------
all_visible()
set_hidden(["Switch"], True)
set_camera((58, -84, 54), (16, 6, 16), lens=64.0)
p9 = render_to("09_switch_cutout.png")

# restore state for saved file
all_visible()
set_camera((195, -215, 410), (0, 104, 14), lens=62.0)

# save blend with studio
try:
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(ROOT, "dosimeter_enclosure.blend"))
    print("BLEND SAVED with studio")
except Exception:
    print("save failed", traceback.format_exc())
print("RENDERS DONE:", [p1, p2, p3, p4, p5, p6, p7, p8, p9])
__result__ = [p1, p2, p3, p4, p5, p6, p7, p8, p9]
