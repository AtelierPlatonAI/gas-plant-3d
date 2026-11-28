"""Build the INVISTA daylight scene in Blender from layout.json, graph.json and scenario.json.

Usage:
  blender -b -P blender/build_scene.py -- --layout data/invista/layout.json --graph data/invista/graph.json \
      --scenario data/invista/scenario.json --plan data/invista/drawings/plot_plan_p24.png --out out/invista.blend

Paths are arguments: swap the stubs for the real files without changing the code.
"""

import argparse
import math
import os
import sys
import zlib
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import animutil as AU  # noqa: E402
import context as CTX  # noqa: E402
import effects as FX  # noqa: E402
import fronts as FR  # noqa: E402
import materials as M  # noqa: E402
import pipes as PP  # noqa: E402
import plantsite as SITE  # noqa: E402
import story as ST  # noqa: E402
from common import (BUILD, CUT, DURATION_S, FPS, MASTER_H, MASTER_W, N_FRAMES, OP_START_S, START_FILL, Scenario,
                    clamp, ease_out, hex_to_linear, interp, load_json, video_of_sim)  # noqa: E402
from shapes import build_shape  # noqa: E402


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    root = HERE.parent
    ap.add_argument("--layout", default=str(root / "data/invista/layout.json"))
    ap.add_argument("--graph", default=str(root / "data/invista/graph.json"))
    ap.add_argument("--scenario", default=str(root / "data/invista/scenario.json"))
    ap.add_argument("--plan", default=None, help="scanned plot plan image (default: from layout ground.image)")
    ap.add_argument("--out", default=str(root / "out/invista.blend"))
    return ap.parse_args(argv)


def new_collection(scene, name):
    c = bpy.data.collections.new(name)
    scene.collection.children.link(c)
    return c


# ----------------------------------------------------------------------------
# Scene setup
# ----------------------------------------------------------------------------


def setup_scene_defaults(scene):
    scene.render.fps = FPS
    scene.frame_start = 0
    scene.frame_end = N_FRAMES - 1
    scene.render.resolution_x = MASTER_W
    scene.render.resolution_y = MASTER_H
    scene.render.resolution_percentage = 100
    scene.render.engine = "BLENDER_EEVEE"
    e = scene.eevee
    e.taa_render_samples = 20
    e.use_shadows = True
    e.use_raytracing = True
    try:
        e.shadow_ray_count = 2
        e.shadow_step_count = 8
    except Exception:
        pass
    try:
        e.ray_tracing_method = "SCREEN"
        e.fast_gi_method = "GLOBAL_ILLUMINATION"
        e.fast_gi_distance = 30.0
        e.fast_gi_quality = 0.25
    except Exception as exc:  # noqa: BLE001
        print("[build_scene] eevee option skipped:", exc)
    scene.render.filter_size = 1.3
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.compression = 12
    vs = scene.view_settings
    vs.view_transform = "AgX"
    try:
        vs.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    vs.exposure = -0.45
    vs.gamma = 1.0
    try:
        bpy.context.preferences.system.anisotropic_filter = "FILTER_16"
    except Exception:
        pass


def add_sun(coll, to_sun, strength=4.6):
    ld = bpy.data.lights.new("sun", "SUN")
    ld.energy = strength
    ld.angle = math.radians(1.0)
    ld.color = (1.0, 0.92, 0.80)
    try:
        ld.use_shadow_jitter = True
        ld.shadow_filter_radius = 1.0
    except Exception:
        pass
    ob = bpy.data.objects.new("sun", ld)
    coll.objects.link(ob)
    d = Vector(to_sun).normalized()
    ob.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    return ob


# ----------------------------------------------------------------------------
# Equipment
# ----------------------------------------------------------------------------


def key_rise(ob, t_start, dur):
    """Rise from the footprint: scale z from 0 to 1 (ease out), hidden before the start."""
    f0 = int(t_start * FPS)
    f1 = int((t_start + dur) * FPS)
    ob.hide_render = True
    ob.keyframe_insert("hide_render", frame=0)
    ob.keyframe_insert("hide_viewport", frame=0) if False else None
    ob.scale = (1.0, 1.0, 0.001)
    ob.keyframe_insert("scale", frame=max(0, f0 - 1))
    ob.hide_render = False
    ob.keyframe_insert("hide_render", frame=max(1, f0 - 1) if f0 - 1 > 0 else 1)
    steps = max(2, f1 - f0)
    for k in range(steps + 1):
        f = f0 + k
        p = k / steps
        ob.scale = (1.0, 1.0, max(0.001, ease_out(p)))
        ob.keyframe_insert("scale", frame=f)


def build_equipment(coll_eq, layout, graph, node_rank):
    objs = layout["objects"]
    xs = [o["center"][0] for o in objs]
    xmin, xmax = min(xs), max(xs)
    made = {}
    for o in objs:
        mb = build_shape(o["shape"], o["size"], o.get("elevation", 0.0), o.get("params"))
        me = mb.to_mesh("eq_" + o["id"])
        ob = bpy.data.objects.new("eq_" + o["id"], me)
        ob.location = (o["center"][0], o["center"][1], o.get("elevation", 0.0))
        ob.rotation_euler = (0, 0, math.radians(o.get("rotation_deg", 0.0)))
        ob["layout_id"] = o["id"]
        if o.get("node"):
            ob["node"] = o["node"]
        coll_eq.objects.link(ob)
        made[o["id"]] = ob
        if o.get("node") in node_rank:
            r = node_rank[o["node"]] / max(1, len(node_rank) - 1)
        else:
            r = (o["center"][0] - xmin) / max(1.0, xmax - xmin)
        key_rise(ob, BUILD["equip"][0] + BUILD["equip"][1] * r, BUILD["equip"][2])
    return made


# v2: anchors that stay in frame / out of the shadow of the vessels (height in m): the PSA structure is lower than
# its vessels, the cold box is taller than the frame of the drain follow
LABEL_ANCHOR_Z_V2 = {"PSA_06U100": 11.0, "ASU_COLDBOX": 26.0}


def label_anchor(o):
    """World position of the label empty of an object: above the top, or mid height for flares."""
    top = o.get("elevation", 0.0) + o["size"][2]
    if CUT == "v2" and o["id"] in LABEL_ANCHOR_Z_V2:
        return (o["center"][0], o["center"][1], LABEL_ANCHOR_Z_V2[o["id"]])
    if o["shape"] == "flare":
        return (o["center"][0], o["center"][1], 0.5 * top)
    if o["shape"] == "stack":
        return (o["center"][0], o["center"][1], top + 1.5)
    return (o["center"][0], o["center"][1], top + 1.0)


def make_empty(coll, name, loc, kind="PLAIN_AXES", size=1.0):
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = kind
    e.empty_display_size = size
    e.location = loc
    coll.objects.link(e)
    return e


# ----------------------------------------------------------------------------
# Camera
# ----------------------------------------------------------------------------


def build_camera(scene, coll, layout, graph=None, scen=None):
    cam_data = bpy.data.cameras.new("camera")
    cam_data.sensor_fit = "HORIZONTAL"
    cam_data.sensor_width = ST.SENSOR_W
    cam_data.clip_start = 4.0
    cam_data.clip_end = 40000.0
    cam_data.shift_y = ST.SHIFT_Y
    cam_data.dof.use_dof = False
    cam = bpy.data.objects.new("camera", cam_data)
    coll.objects.link(cam)
    scene.camera = cam
    keys = ST.camera_keys(layout, graph, scen)
    pose = ST.camera_curve(keys)
    prev = None
    for fr in range(N_FRAMES):
        t = fr / FPS
        target, dist, az, pitch, focal, shift = pose(t)
        pos = ST.cam_position(target, dist, az, pitch)
        fwd, right, up = ST.cam_axes(az, pitch)
        m = Matrix(((right[0], up[0], -fwd[0], pos[0]), (right[1], up[1], -fwd[1], pos[1]),
                    (right[2], up[2], -fwd[2], pos[2]), (0, 0, 0, 1)))
        eul = m.to_euler("XYZ", prev) if prev is not None else m.to_euler("XYZ")
        prev = eul
        cam.location = pos
        cam.rotation_euler = eul
        cam_data.lens = focal
        cam_data.shift_y = shift
        cam.keyframe_insert("location", frame=fr)
        cam.keyframe_insert("rotation_euler", frame=fr)
        cam_data.keyframe_insert("lens", frame=fr)
        cam_data.keyframe_insert("shift_y", frame=fr)
    return cam, keys


# ----------------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------------


def main():
    args = parse_args()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    AU.use_linear_keys()
    scene = bpy.context.scene
    layout = load_json(args.layout)
    graph = load_json(args.graph)
    scen = Scenario(load_json(args.scenario)) if args.scenario and Path(args.scenario).exists() else None
    root = Path(args.layout).resolve().parent
    plan = Path(args.plan) if args.plan else root / layout["ground"]["image"]
    setup_scene_defaults(scene)

    c_site = new_collection(scene, "Site")
    c_eq = new_collection(scene, "Equipment")
    c_pipes = new_collection(scene, "Pipes")
    c_fx = new_collection(scene, "Effects")
    c_empties = new_collection(scene, "Empties")
    c_misc = new_collection(scene, "Misc")

    M.build_standard_materials()
    to_sun, az_plant = ST.sun_direction(layout["frame"]["true_north_deg"])
    M.build_world(scene, to_sun)
    add_sun(c_misc, to_sun)

    # ground and site
    ext = layout["ground"]["model_extent"]
    SITE.make_ground(c_site, ext)
    ctx_near, ctx_far = CTX.build_context(c_site, layout)
    for ob in ctx_near:
        key_rise(ob, *BUILD["context"])
    M.make_pad_material()
    M.make_road_material()
    M.make_rail_material()
    for pad in layout["site"].get("pads", []):
        SITE.make_pad(c_site, pad, True)
    for road in layout["site"].get("roads", []):
        SITE.make_road(c_site, road)
    for rail in layout["site"].get("rail", []):
        SITE.make_rail(c_site, rail)
    for fence in layout["site"].get("fences", []):
        SITE.make_fence(c_site, fence)
    racks = layout["site"].get("pipe_rack", [])
    rack_objs = [SITE.make_rack(c_site, r) for r in racks]
    sup = SITE.make_pipe_supports(c_site, layout["routes"], racks)
    for ob in rack_objs + ([sup] if sup else []):
        key_rise(ob, *BUILD["rack"])
    paper, paper_mat = SITE.make_paper(c_site, layout, plan)
    wipe = paper_mat.node_tree.nodes["wipe"].outputs[0]
    AU.key_series(wipe, [(0, 0.0), (BUILD["wipe"][0] * FPS, 0.0), (BUILD["wipe"][1] * FPS, 1.0)])
    paper.hide_render = False
    paper.keyframe_insert("hide_render", frame=0)
    paper.hide_render = True
    paper.keyframe_insert("hide_render", frame=int(BUILD["paper_hide"] * FPS))

    # equipment
    node_rank = {n["id"]: i for i, n in enumerate(graph["nodes"])}
    eq = build_equipment(c_eq, layout, graph, node_rank)

    # pipes
    routes = layout["routes"]
    order = sorted(range(len(routes)), key=lambda i: node_rank.get(
        next((s["from"] for s in graph["streams"] if s["id"] == routes[i]["stream"]), ""), 99))
    rank_of = {routes[i]["stream"]: k for k, i in enumerate(order)}
    fronts = FR.compute_fronts(layout, graph, scen, START_FILL) if scen is not None else {}
    for rt in routes:
        PP.build_pipe(c_pipes, rt, scen, rank_of[rt["stream"]], len(routes), fronts.get(rt["stream"]))

    # empties: labels, flames, fog, plume
    by_node = ST.object_by_node(layout)
    for node, o in by_node.items():
        e = make_empty(c_empties, "label_" + node, label_anchor(o), "SPHERE", 0.5)
        e["object"] = "eq_" + o["id"]
    for o in layout["objects"]:
        top = o.get("elevation", 0.0) + o["size"][2]
        if o["shape"] == "flare":
            e = make_empty(c_empties, "flame_" + (o["node"] or o["id"]), (o["center"][0], o["center"][1], top), "CONE", 1.0)
            add_flare_effect(c_fx, e, o, scen)
        elif o["shape"] == "vaporiser":
            e = make_empty(c_empties, "fog_" + o["id"], (o["center"][0], o["center"][1], 1.2), "SPHERE", 1.0)
            add_fog_effect(c_fx, e, o, scen)
        elif o["shape"] == "cooling_tower":
            e = make_empty(c_empties, "plume_" + o["id"], (o["center"][0], o["center"][1], top + 3.0), "SPHERE", 1.0)
            add_plume_effect(c_fx, e, o)

    build_camera(scene, c_misc, layout, graph, scen)
    FX.set_billboard_target(scene.camera)  # v2 flame cards face the camera
    scene["layout_path"] = str(args.layout)
    scene["az_plant_sun"] = az_plant
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(args.out))
    print(f"[build_scene] saved {args.out}: {len(layout['objects'])} objects, {len(routes)} pipes")


def add_flare_effect(coll, tip, o, scen):
    seed = (zlib.crc32(o["id"].encode("utf-8")) % 100) / 10.0  # deterministic (hash() is salted per process)
    node = o["node"] or o["id"]
    keys = [(0.0, 0.0), (DURATION_S, 0.0)]
    pilot = 0.0
    if scen is not None:
        series = scen.unit(node, "flame")
        if series is not None:
            keys = [(0.0, 0.0), (OP_START_S, 0.0)]
            for s, v in zip(scen.t, series):
                keys.append((video_of_sim(s) if s > 0 else OP_START_S, float(v)))
            keys.append((DURATION_S, series[-1]))
            keys.sort(key=lambda kv: kv[0])
    if node == "NH3_FLARE":
        pilot = 0.02
    if os.environ.get("GP3D_FLAME_LEVEL") and node == "H2_FLARE":  # DEV-ONLY: constant flame level
        lv = float(os.environ["GP3D_FLAME_LEVEL"])
        keys = [(0.0, 0.0), (OP_START_S, 0.0), (OP_START_S + 0.01, lv), (DURATION_S, lv)]
    if CUT == "v2" and node == "H2_FLARE":
        from shapes import flare_tip_layout
        lay = flare_tip_layout(o["size"][0], o["size"][1], o["size"][2])
        pilots = [(x, y, z - o["size"][2]) for (x, y, z) in lay["pilots"]]
        FX.add_flame_v2(coll, tip, "fx_flame_" + node, keys, pilots, seed=seed)
        return
    FX.add_flame(coll, tip, "fx_flame_" + node, keys, pilot=pilot, seed=seed)


def add_fog_effect(coll, empty, o, scen):
    """Low fog of the ambient vaporisers: flat, wide and slow, spreading along the ground."""
    amount = [(0, 0.0)]
    if scen is not None:
        flow = scen.stream_flow("n2_backup")
        if flow is not None:
            ref = scen.stream_ref("n2_backup")
            amount = [(0, 0.0), (OP_START_S * FPS - 1, 0.0)]
            for s, v in zip(scen.t, flow):
                tv = video_of_sim(s) if s > 0 else OP_START_S
                amount.append((tv * FPS, clamp(v / ref)))
    mat = FX.make_puff_material("mat_fog_" + o["id"], amount, "#F7F9FB", base_alpha=0.5, soft=0.9)
    sx, sy = o["size"][0], o["size"][1]
    wind = FX.WIND
    FX.add_puffs(coll, empty, mat, 34, (sx / 2 + 3.0, sy / 2 + 3.0, 0.8), 7.0, Vector((wind.x, wind.y, 0)) * 0.9,
                 0.03, 3.5, 9.0, 0.4, seed=11, center=(0.0, 0.0, -0.6), stretch=(1.7, 1.2, 0.26), rot_z=45.0)


def add_plume_effect(coll, empty, o):
    """Continuous translucent plume: many soft, stretched streaks along the wind."""
    mat = FX.make_puff_material("mat_plume_" + o["id"], None, "#F4F6F8", base_alpha=0.42, soft=0.8)
    n = max(1, int((o.get("params") or {}).get("cells", 4)))
    sx = o["size"][0]
    cw = sx / n
    rot = math.radians(o.get("rotation_deg", 0.0))
    for i in range(n):
        xl = -sx / 2 + (i + 0.5) * cw
        off = Vector((xl * math.cos(rot), xl * math.sin(rot), 0.0))
        wind = FX.WIND
        FX.add_puffs(coll, empty, mat, 16, (cw * 0.1, cw * 0.1, 0.4), 9.0, Vector((wind.x, wind.y, 0)) * 2.0,
                     1.6, 2.2, 8.5, 0.30, seed=100 + i, center=(off.x, off.y, -2.5), stretch=(2.8, 1.0, 0.8),
                     rot_z=45.0)


main()
