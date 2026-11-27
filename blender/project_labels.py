"""Project the label_<node> empties into the master frame for every video frame.

Usage: blender -b out/invista.blend -P blender/project_labels.py -- --out out/labels.json [--range 0 779]
Output: {"width", "height", "fps", "frames": [{"<node>": [x, y, visible]}, ...]} with x, y in master pixels
(origin top left) and visible = 1 when the anchor is inside the frame and not hidden behind equipment.
"""

import argparse
import json
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--range", nargs=2, type=int, default=None)
    args = ap.parse_args(argv)
    scene = bpy.context.scene
    cam = scene.camera
    W, H = scene.render.resolution_x, scene.render.resolution_y
    a, b = args.range if args.range else (scene.frame_start, scene.frame_end)
    # only equipment and ground block the line of sight
    for name in ("Effects", "Pipes"):
        if name in bpy.data.collections:
            bpy.data.collections[name].hide_viewport = True
    for ob in scene.objects:
        if ob.name.startswith(("rack_", "fence_", "paper", "flame_")) and ob.type != "EMPTY":
            ob.hide_viewport = True
    labels = [o for o in scene.objects if o.name.startswith("label_")]
    frames = []
    for fr in range(a, b + 1):
        scene.frame_set(fr)
        dg = bpy.context.evaluated_depsgraph_get()
        cpos = cam.matrix_world.translation
        row = {}
        for e in labels:
            p = e.matrix_world.translation
            ndc = world_to_camera_view(scene, cam, p)
            inside = 0.0 <= ndc.x <= 1.0 and 0.0 <= ndc.y <= 1.0 and ndc.z > 0.0
            vis = 1 if inside else 0
            if inside:
                d = p - cpos
                dist = d.length
                hit, loc, nrm, idx, obj, mat = scene.ray_cast(dg, cpos, d / dist, distance=dist - 0.8)
                if hit and obj is not None and obj.name != e.get("object"):
                    vis = 0
            row[e.name[len("label_"):]] = [round(ndc.x * W, 1), round((1.0 - ndc.y) * H, 1), vis]
        frames.append(row)
    out = {"width": W, "height": H, "fps": scene.render.fps, "first_frame": a, "frames": frames}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out), encoding="utf-8")
    print(f"[project_labels] {len(frames)} frames, {len(labels)} labels -> {args.out}")


main()
