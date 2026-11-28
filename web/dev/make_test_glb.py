"""Build a throwaway test GLB + viewer.json that follow spec/contracts.md section 4.

Usage: ~/opt/blender-5.2.5-linux-x64/blender -b -P web/dev/make_test_glb.py [-- --layout PATH --out DIR]

Simple boxes and cylinders only: this is NOT the real scene, it only lets the web viewer be tested
before the Blender worker exports the real one. Reads data/invista/layout.json by default (layout.stub.json with --stub).
"""
import json
import math
import os
import sys

import bpy
import bmesh
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def arg(name, default):
    return argv[argv.index(name) + 1] if name in argv else default


_real = os.path.join(ROOT, "data/invista/layout.json")
LAYOUT = arg("--layout", _real if os.path.exists(_real) and "--stub" not in argv else os.path.join(ROOT, "data/invista/layout.stub.json"))
OUT = arg("--out", os.path.join(ROOT, "out/web"))
os.makedirs(OUT, exist_ok=True)
layout = json.load(open(LAYOUT))
graph = json.load(open(os.path.join(ROOT, "data/invista/graph.json")))

FLUID = {
    "air": "#9CCBEA", "o2": "#4DB6B0", "n2": "#2F6BD8", "natural_gas": "#D4A12A", "fuel_gas": "#B9783A",
    "syngas": "#D9967A", "h2": "#D8382E", "nh3_syngas": "#C25FB3", "nh3": "#8A4FD0", "steam": "#C9CDD2",
    "water": "#4FA36A",
}
COLORS = {
    "vessel": "#ECE8E1", "steel": "#8E9399", "yellow": "#E8B931", "coldbox": "#C9D3DC", "reformer": "#BFC2C4",
    "burner": "#6E7276", "stack": "#A9A9A6", "red": "#C8352E", "white": "#F2F0EC", "cooling": "#9FA8A3",
    "fan": "#3A3F44", "wall": "#E2DED6", "roof": "#8C8F92", "machine": "#6F767D", "motor": "#2F5D8A",
    "pad": "#CFCBC3", "asphalt": "#4A4C50", "gravel": "#B5AC9C", "grass": "#7E9A55", "ballast": "#8A8378",
}


def named(prefix, ident):
    """Site node name: prefix + id, without a double prefix (rack_main, not rack_rack_main)."""
    return ident if ident.startswith(prefix) else prefix + ident


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_rgba(h):
    h = h.lstrip("#")
    return tuple(srgb_to_linear(int(h[i:i + 2], 16) / 255) for i in (0, 2, 4)) + (1.0,)


_mats = {}


def material(name, color, rough=0.6, metal=0.0):
    if name in _mats:
        return _mats[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = hex_rgba(color)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    _mats[name] = m
    return m


def mat(key, rough=0.55, metal=0.0):
    return material("mat_" + key, COLORS[key], rough, metal)


bpy.ops.wm.read_factory_settings(use_empty=True)
coll = bpy.context.scene.collection


def link(obj, parent=None):
    coll.objects.link(obj)
    if parent is not None:
        obj.parent = parent
    return obj


def mesh_obj(name, bm, material_, parent=None):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(material_)
    for p in me.polygons:
        p.use_smooth = True
    o = bpy.data.objects.new(name, me)
    return link(o, parent)


def box(name, size, loc, material_, parent=None, rot_z=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= size[0]
        v.co.y *= size[1]
        v.co.z *= size[2]
    o = mesh_obj(name, bm, material_, parent)
    o.location = loc
    o.rotation_euler[2] = rot_z
    for p in o.data.polygons:
        p.use_smooth = False
    return o


def cyl(name, r1, r2, h, loc, material_, parent=None, seg=24, axis="z"):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r1, radius2=r2, depth=h)
    o = mesh_obj(name, bm, material_, parent)
    o.location = loc
    if axis == "x":
        o.rotation_euler[1] = math.pi / 2
    return o


# ---------------------------------------------------------------- site

ext = layout["ground"]["model_extent"]
x0, y0 = ext["min"]
x1, y1 = ext["max"]
margin = 40
gw, gh = x1 - x0 + 2 * margin, y1 - y0 + 2 * margin
box("ground", (gw, gh, 0.2), ((x0 + x1) / 2, (y0 + y1) / 2, -0.1), mat("grass", 1.0))

for pad in layout["site"]["pads"]:
    xs = [p[0] for p in pad["polygon"]]
    ys = [p[1] for p in pad["polygon"]]
    box(named("pad_", pad["id"]), (max(xs) - min(xs), max(ys) - min(ys), 0.2),
        ((max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2, 0.05), mat("pad", 0.9))
def segments(polyline):
    for a, b in zip(polyline, polyline[1:]):
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        if length > 0.01:
            yield a, b, length, math.atan2(b[1] - a[1], b[0] - a[0])


def strip(name, polyline, width, thickness, z, material_, parent=None):
    for k, (a, b, length, ang) in enumerate(segments(polyline)):
        box(f"{name}_{k}" if k else name, (length, width, thickness), ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, z),
            material_, parent, rot_z=ang)


for road in layout["site"]["roads"]:
    strip(named("road_", road["id"]), road["polyline"], road["width"], 0.2, 0.08, mat("asphalt", 0.95))
for rail in layout["site"]["rail"]:
    strip(named("rail_", rail["id"]), rail["polyline"], 3.5 * rail.get("tracks", 1), 0.2, 0.08, mat("ballast", 1.0))
for rack in layout["site"]["pipe_rack"]:
    rname = named("rack_", rack["id"])
    holder = bpy.data.objects.new(rname, None)
    link(holder)
    for k, (a, b, length, ang) in enumerate(segments(rack["polyline"])):
        cx, cy = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        for i, lv in enumerate(rack["levels"]):
            box(f"{rname}_beam{k}_{i}", (length, rack["width"], 0.35), (cx, cy, lv - 0.5), mat("steel", 0.5, 0.6), holder, rot_z=ang)
        n = max(1, int(length // 15))
        for c in range(n + 1):
            f = c / n
            px, py = a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
            for side in (-1, 1):
                off = side * (rack["width"] / 2 - 0.4)
                box(f"{rname}_col{k}_{c}_{side}", (0.5, 0.5, rack["levels"][-1]),
                    (px - math.sin(ang) * off, py + math.cos(ang) * off, rack["levels"][-1] / 2), mat("steel", 0.5, 0.6), holder)

# ---------------------------------------------------------------- equipment


def build_object(o):
    holder = bpy.data.objects.new("eq_" + o["id"], None)
    link(holder)
    holder.location = (o["center"][0], o["center"][1], o["elevation"])
    holder.rotation_euler[2] = math.radians(o["rotation_deg"])
    sx, sy, h = o["size"]
    sh = o["shape"]
    P = holder
    if sh == "vessel_v":
        cyl("v_body", sx / 2, sx / 2, h, (0, 0, h / 2 + 0.6), mat("vessel", 0.45), P)
        cyl("v_skirt", sx / 2 * 0.9, sx / 2 * 0.9, 0.6, (0, 0, 0.3), mat("steel", 0.5, 0.6), P)
    elif sh == "vessel_h":
        d = sy
        cyl("h_body", d / 2, d / 2, sx, (0, 0, d / 2 + 0.8), mat("vessel", 0.45), P, axis="x")
        for dx in (-sx * 0.3, sx * 0.3):
            box("h_saddle", (0.8, d * 0.8, 0.8), (dx, 0, 0.4), mat("steel", 0.5, 0.6), P)
    elif sh == "column":
        cyl("c_body", sx / 2, sx / 2, h, (0, 0, h / 2), mat("vessel", 0.45), P)
    elif sh == "coldbox":
        box("cb_body", (sx, sy, h), (0, 0, h / 2), mat("coldbox", 0.6), P)
        for k in range(-3, 4):
            box("cb_rib", (0.3, sy + 0.4, h * 0.95), (k * sx / 7, 0, h / 2), mat("coldbox", 0.7), P)
    elif sh == "building":
        box("b_body", (sx, sy, h), (0, 0, h / 2), mat("wall", 0.8), P)
        box("b_roof", (sx + 0.4, sy + 0.4, 0.4), (0, 0, h + 0.2), mat("roof", 0.8), P)
    elif sh == "reformer":
        box("r_body", (sx, sy, h), (0, 0, h / 2), mat("reformer", 0.7), P)
        box("r_pent", (sx * 0.6, sy * 0.5, 3), (0, 0, h + 1.5), mat("reformer", 0.7), P)
        for k in range(3):
            box("r_burner", (sx * 0.8, 0.3, 0.6), (0, sy / 2 + 0.15, 3 + k * 4), mat("burner", 0.6), P)
    elif sh == "stack":
        cyl("s_body", sx / 2, sx / 3.2, h, (0, 0, h / 2), mat("stack", 0.85), P)
        cyl("s_band", sx / 3.2 * 1.02, sx / 3.2 * 1.02, 3, (0, 0, h - 5), mat("red", 0.7), P)
    elif sh == "flare":
        cyl("f_pipe", 0.6, 0.6, h, (0, 0, h / 2), mat("white", 0.6), P)
        for k in range(3):
            a = k * 2 * math.pi / 3
            leg = cyl("f_leg", 0.18, 0.18, h * 0.55, (math.cos(a) * 2.2, math.sin(a) * 2.2, h * 0.275), mat("red", 0.6), P)
    elif sh == "cooling_tower":
        box("ct_body", (sx, sy, h), (0, 0, h / 2), mat("cooling", 0.8), P)
        cells = o["params"].get("cells", 4)
        for k in range(cells):
            cyl("ct_fan", sy * 0.34, sy * 0.3, 2.4, (-sx / 2 + sx / cells * (k + 0.5), 0, h + 1.2), mat("fan", 0.7), P)
    elif sh == "fired_heater":
        cyl("fh_body", sx / 2, sx / 2, h, (0, 0, h / 2), mat("reformer", 0.7), P)
        cyl("fh_stack", sx / 5, sx / 5, 6, (0, 0, h + 3), mat("stack", 0.85), P)
    elif sh == "vaporiser":
        nx = 6
        for ix in range(nx):
            for iy in range(2):
                cyl("vap_tube", 0.5, 0.5, h, (-sx / 2 + sx / nx * (ix + 0.5), -sy / 4 + iy * sy / 2, h / 2), mat("steel", 0.5, 0.6), P, seg=12)
    elif sh == "compressor":
        box("k_skid", (sx, sy, 1.0), (0, 0, 0.5), mat("machine", 0.6), P)
        box("k_roof", (sx, sy, 0.3), (0, 0, h), mat("wall", 0.8), P)
    elif sh == "heat_exchanger":
        cyl("he_body", sy / 2, sy / 2, sx, (0, 0, sy / 2 + 0.6), mat("machine", 0.6), P, axis="x")
    else:
        box("g_body", (sx, sy, h), (0, 0, h / 2), mat("machine", 0.7), P)
    return holder


for o in layout["objects"]:
    build_object(o)

# ---------------------------------------------------------------- pipes (u along the route)


def build_pipe(route):
    pts = [Vector(p) for p in route["points"]]
    r = route["diameter"] / 2
    seg_len = [(pts[i + 1] - pts[i]).length for i in range(len(pts) - 1)]
    total = sum(seg_len)
    n_side = 10
    verts, faces, uvs = [], [], []
    cum = 0.0
    for i, L in enumerate(seg_len):
        d = (pts[i + 1] - pts[i]).normalized()
        a = d.cross(Vector((0, 0, 1)))
        if a.length < 1e-6:
            a = Vector((1, 0, 0))
        a.normalize()
        b = d.cross(a).normalized()
        s_start = -r if i > 0 else 0.0
        s_end = L + r if i < len(seg_len) - 1 else L
        base = len(verts)
        for s in (s_start, s_end):
            u = min(1.0, max(0.0, (cum + s) / total))
            for j in range(n_side + 1):
                ang = 2 * math.pi * j / n_side
                verts.append(pts[i] + d * s + a * math.cos(ang) * r + b * math.sin(ang) * r)
                uvs.append((u, j / n_side))
        for j in range(n_side):
            i0 = base + j
            i1 = base + j + 1
            faces.append((i0, i1, i1 + n_side + 1, i0 + n_side + 1))
        cum += L
    me = bpy.data.meshes.new("pipe_" + route["stream"])
    # duplicate seam vertices so the UV seam needs no split: (n_side + 1) verts per ring
    me.from_pydata([tuple(v) for v in verts], [], faces)
    uv_layer = me.uv_layers.new(name="UVMap")
    for poly in me.polygons:
        for li in poly.loop_indices:
            uv_layer.data[li].uv = uvs[me.loops[li].vertex_index]
    m = material(f"fluid_{route['fluid']}_{route['stream']}", FLUID[route["fluid"]], 0.45)
    me.materials.append(m)
    for p in me.polygons:
        p.use_smooth = True
    link(bpy.data.objects.new("pipe_" + route["stream"], me))


for route in layout["routes"]:
    build_pipe(route)

# ---------------------------------------------------------------- empties and viewer.json

obj_by_id = {o["id"]: o for o in layout["objects"]}
main_obj = {}
for o in layout["objects"]:
    if o["node"] and o["label_priority"] == 1:
        main_obj[o["node"]] = o


def empty(name, loc):
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = "PLAIN_AXES"
    e.location = loc
    link(e)


def top(o):
    return (o["center"][0], o["center"][1], o["elevation"] + o["size"][2])


flames, fogs, plumes = {}, [], []
nodes_json = {}
DESC = {
    "ASU": "Sépare l'air en azote et en oxygène. L'azote part vers la synthèse d'ammoniac.",
    "REFORMER": "",
}
for node, o in main_obj.items():
    t = top(o)
    empty("label_" + node, (t[0], t[1], t[2] + 3))
    objs = ["eq_" + x["id"] for x in layout["objects"] if x["node"] == node]
    nodes_json[node] = {"label_fr": o["label_fr"], "description_fr": DESC.get(node, ""), "objects": objs,
                        "label_anchor": [t[0], t[2] + 3, -t[1]], "tag": o["tag"], "evidence": o["evidence"],
                        "label_priority": o["label_priority"]}
for o in layout["objects"]:
    if o["shape"] == "flare":
        empty("flame_" + o["node"], top(o))
        flames[o["node"]] = [o["center"][0], o["size"][2] + o["elevation"], -o["center"][1]]
    elif o["shape"] == "vaporiser":
        empty("fog_" + o["id"], (o["center"][0], o["center"][1], 1.5))
        fogs.append([o["center"][0], 1.5, -o["center"][1]])
    elif o["shape"] == "cooling_tower":
        empty("plume_" + o["id"], (o["center"][0], o["center"][1], o["elevation"] + o["size"][2] + 3))
        plumes.append([o["center"][0], o["elevation"] + o["size"][2] + 3, -o["center"][1]])

streams_json = {}
for r in layout["routes"]:
    s = next(s for s in graph["streams"] if s["id"] == r["stream"])
    streams_json[r["stream"]] = {"node": "pipe_" + r["stream"], "fluid": r["fluid"], "color": FLUID[r["fluid"]],
                                 "from": s["from"], "to": s["to"],
                                 "length_m": round(sum((Vector(r["points"][i + 1]) - Vector(r["points"][i])).length
                                                       for i in range(len(r["points"]) - 1)), 2),
                                 "diameter_m": r["diameter"]}

# sun: elevation 42, true azimuth 135 (south east), plant frame rotated by true_north_deg
el, az_true = 42.0, 135.0
bearing = math.radians(az_true + layout["frame"]["true_north_deg"])
sx_, sy_, sz_ = math.sin(bearing) * math.cos(math.radians(el)), math.cos(bearing) * math.cos(math.radians(el)), math.sin(math.radians(el))
cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
width = max(x1 - x0, y1 - y0)
viewer = {
    "version": 1,
    "camera": {
        # oblique aerial view from the south west (plant frame), looking at the middle of the site
        "home": {"position": [cx - width * 0.35, width * 0.5, -(cy - width * 0.55)], "target": [cx, 5, -cy]},
        # phone portrait: look along the long axis from the west end so the plant fills the height
        "home_phone": {"position": [x0 - 150, 260, -(cy - 170)], "target": [cx - (x1 - x0) * 0.2, 5, -cy]},
    },
    "sun": {"direction": [sx_, sz_, -sy_], "elevation_deg": el, "azimuth_deg": az_true},
    "bounds": {"min": [x0, 0, -y1], "max": [x1, 60, -y0]},
    "nodes": nodes_json,
    "streams": streams_json,
    "flames": flames,
    "fogs": fogs,
    "plumes": plumes,
    "credits_fr": ["Maquette de test générée par web/dev/make_test_glb.py (formes simples)."],
}
json.dump(viewer, open(os.path.join(OUT, "viewer.json"), "w"), indent=1, ensure_ascii=False)

bpy.ops.export_scene.gltf(
    filepath=os.path.join(OUT, "scene.glb"), export_format="GLB", export_yup=True, export_apply=True,
    export_cameras=False, export_lights=False, export_draco_mesh_compression_enable=True,
    export_draco_mesh_compression_level=6,
)
print("wrote", OUT, os.path.getsize(os.path.join(OUT, "scene.glb")), "bytes")
