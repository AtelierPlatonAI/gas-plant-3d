"""Export the scene to out/web/scene.glb (Draco) and out/web/viewer.json (contract section 4).

Usage:
  blender -b out/invista.blend -P blender/export_glb.py -- --layout data/invista/layout.json \
      --graph data/invista/graph.json --out-dir out/web

The exported state is "everything built, nothing flowing" (video time 6 s). Materials are rebuilt as plain
Principled BSDF (base colour, roughness, metallic) so that the glTF exporter maps them one to one.
Axis conversion Blender (x, y, z up) -> three.js (x, z, -y) is done by the exporter (export_yup) and by
to_three() for viewer.json.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import story as ST  # noqa: E402
from common import FPS, load_json, hex_to_linear, FLUID_COLORS, visual_diameter  # noqa: E402

MAX_BYTES = 8 * 1024 * 1024
SNAPSHOT_T = 10.0  # every object has risen by then (the rise ends after 6 s for some areas)
PREFIXES = ("ctx_", "eq_", "pipe_", "rack_", "road_", "rail_", "pad_", "fence_", "flame_", "fog_", "plume_", "label_")


def r4(v):
    return round(float(v), 3)


def to_three(p):
    return [r4(p[0]), r4(p[2]), r4(-p[1])]


def simple_material(name, spec):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    c = hex_to_linear(spec["color"])
    bsdf.inputs["Base Color"].default_value = c
    bsdf.inputs["Roughness"].default_value = spec.get("roughness", 0.6)
    bsdf.inputs["Metallic"].default_value = spec.get("metallic", 0.0)
    return mat


def swap_materials():
    """Replace every exported material by a plain Principled one with the same name."""
    mapping = {}
    for mat in list(bpy.data.materials):
        spec = mat.get("export")
        if not spec:
            continue
        spec = spec.to_dict() if hasattr(spec, "to_dict") else dict(spec)
        old_name = mat.name
        mat.name = old_name + "__src"
        mapping[mat] = simple_material(old_name, spec)
    for ob in bpy.data.objects:
        if ob.type == "MESH":
            for slot in ob.material_slots:
                if slot.material in mapping:
                    slot.material = mapping[slot.material]


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    root = HERE.parent
    ap.add_argument("--layout", default=str(root / "data/invista/layout.json"))
    ap.add_argument("--graph", default=str(root / "data/invista/graph.json"))
    ap.add_argument("--out-dir", default=str(root / "out/web"))
    args = ap.parse_args(argv)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    layout, graph = load_json(args.layout), load_json(args.graph)
    scene = bpy.context.scene
    scene.frame_set(int(SNAPSHOT_T * FPS))
    # the exported ground is a smaller disc (the viewer has its own fog and background)
    ground = bpy.data.objects.get("ground")
    if ground:
        ground.scale = (0.1, 0.1, 1.0)
    # light site context for the viewer: existing buildings, wagons, tree lines (far context stays out)
    for old, new in (("context_buildings", "ctx_buildings"), ("context_wagons", "ctx_wagons"),
                     ("context_trees", "ctx_trees")):
        ob = bpy.data.objects.get(old)
        if ob:
            ob.name = new
    swap_materials()
    # gravel of the process area: a flat quad for the viewer (the Blender ground does it in its shader)
    ext = layout["ground"]["model_extent"]
    gx0, gy0 = ext["min"][0] - 14.0, ext["min"][1] - 14.0
    gx1, gy1 = ext["max"][0] + 14.0, ext["max"][1] + 14.0
    gme = bpy.data.meshes.new("pad_gravel")
    gme.from_pydata([(gx0, gy0, 0.01), (gx1, gy0, 0.01), (gx1, gy1, 0.01), (gx0, gy1, 0.01)], [], [(0, 1, 2, 3)])
    gme.materials.append(simple_material("mat_gravel", {"color": "#B5AC9C", "roughness": 0.95}))
    gob = bpy.data.objects.new("pad_gravel", gme)
    scene.collection.objects.link(gob)
    bpy.ops.object.select_all(action="DESELECT")
    exported = []
    for ob in scene.objects:
        if ob.name == "ground" or ob.name.startswith(PREFIXES):
            if ob.name.startswith(("flame_", "fog_", "plume_", "label_")) and ob.type != "EMPTY":
                continue
            if ob.type in ("MESH", "EMPTY"):
                ob.select_set(True)
                exported.append(ob)
    # lights, cameras and effect puffs stay out
    if exported:
        bpy.context.view_layer.objects.active = exported[0]
    glb = out_dir / "scene.glb"
    bpy.ops.export_scene.gltf(
        filepath=str(glb), export_format="GLB", use_selection=True, export_apply=True, export_yup=True,
        export_cameras=False, export_lights=False, export_animations=False, export_current_frame=True, export_materials="EXPORT",
        export_texcoords=True, export_normals=True, export_extras=False,
        export_draco_mesh_compression_enable=True, export_draco_mesh_compression_level=7,
        export_draco_position_quantization=14, export_draco_normal_quantization=10,
        export_draco_texcoord_quantization=12, export_draco_color_quantization=8,
        export_draco_generic_quantization=8)
    size = glb.stat().st_size
    print(f"[export_glb] {glb} {size / 1e6:.2f} MB ({len(exported)} nodes)")
    if size > MAX_BYTES:
        print("[export_glb] WARNING: over the 8 MB target", file=sys.stderr)

    # ---------------------------------------------------------------- viewer.json
    by_node = ST.object_by_node(layout)
    objs_of = {}
    for o in layout["objects"]:
        if o.get("node"):
            objs_of.setdefault(o["node"], []).append("eq_" + o["id"])
    nodes = {}
    for node in graph["nodes"]:
        nid = node["id"]
        if nid not in by_node:
            continue
        e = bpy.data.objects.get("label_" + nid)
        nodes[nid] = {
            "label_fr": ST.node_name_fr(nid, by_node[nid]["label_fr"]),
            "description_fr": ST.NODE_DESCRIPTIONS.get(nid, ""),
            "objects": objs_of.get(nid, []),
            "label_anchor": to_three(e.matrix_world.translation) if e else None,
            "tag": by_node[nid].get("tag", ""), "evidence": by_node[nid].get("evidence", ""),
            "label_priority": by_node[nid].get("label_priority", 1),
        }
    streams = {}
    for s in graph["streams"]:
        if s["fluid"] == "power" or not bpy.data.objects.get("pipe_" + s["id"]):
            continue
        pob = bpy.data.objects["pipe_" + s["id"]]
        route = next(r for r in layout["routes"] if r["stream"] == s["id"])
        streams[s["id"]] = {"node": "pipe_" + s["id"], "fluid": s["fluid"], "color": FLUID_COLORS[s["fluid"]].lower(),
                            "from": s["from"], "to": s["to"], "length_m": r4(pob.get("route_length", 0.0)),
                            "diameter_m": r4(visual_diameter(route["diameter"]))}
    flames = {}
    fogs, plumes = [], []
    for ob in scene.objects:
        if ob.type != "EMPTY":
            continue
        p = to_three(ob.matrix_world.translation)
        if ob.name.startswith("flame_"):
            flames[ob.name[6:]] = p
        elif ob.name.startswith("fog_"):
            fogs.append(p)
        elif ob.name.startswith("plume_"):
            plumes.append(p)
    keys = ST.camera_keys_v1(layout)
    k6 = next(k for k in keys if abs(k[0] - 6.0) < 1e-6)
    tgt, dist, az, pitch, focal = k6[1], k6[2], k6[3], k6[4], k6[5]
    pos_phone = ST.cam_position(tgt, dist, az, pitch)
    pos_home = ST.cam_position(tgt, dist * 0.8, az + 8.0, pitch - 4.0)
    # bounds of the plant (without the big ground)
    lo = [1e9] * 3
    hi = [-1e9] * 3
    for ob in exported:
        if ob.type != "MESH" or ob.name in ("ground", "pad_gravel"):
            continue
        for c in ob.bound_box:
            w = ob.matrix_world @ Vector(c)
            for i in range(3):
                lo[i] = min(lo[i], w[i])
                hi[i] = max(hi[i], w[i])
    to_sun, az_plant = ST.sun_direction(layout["frame"]["true_north_deg"])
    viewer = {
        "version": 1,
        "camera": {"home": {"position": to_three(pos_home), "target": to_three(tgt)},
                   "home_phone": {"position": to_three(pos_phone), "target": to_three(tgt)}},
        "sun": {"direction": [r4(x) for x in (to_sun[0], to_sun[2], -to_sun[1])], "elevation_deg": ST.SUN_ELEVATION_DEG,
                "azimuth_deg": round(az_plant % 360.0, 2), "true_azimuth_deg": ST.SUN_TRUE_AZIMUTH},
        "bounds": {"min": [r4(lo[0]), r4(lo[2]), r4(-hi[1])], "max": [r4(hi[0]), r4(hi[2]), r4(-lo[1])]},
        "nodes": nodes, "streams": streams, "flames": flames, "fogs": fogs, "plumes": plumes,
        "credits_fr": [
            "Maquette 3D construite à partir du plan d’implantation Uhde (2013) et du schéma procédé du dossier public INVISTA (EPA, région 6).",
            "Positions lues sur le plan, équipements modélisés de façon simplifiée : ce n’est pas l’usine réelle.",
            "Simulation réalisée avec DWSIM (GPL v3), valeurs plausibles.",
            "atelier-platon.ai"]
    }
    (out_dir / "viewer.json").write_text(json.dumps(viewer, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[export_glb] viewer.json written ({len(nodes)} nodes, {len(streams)} streams)")


main()
