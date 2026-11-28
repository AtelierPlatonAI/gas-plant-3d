"""Render frames of the saved scene with Eevee (raw, no text).

Usage:
  blender -b out/invista.blend -P blender/render_frames.py -- --out out/raw --times 1,4,8      (stills by time)
  blender -b out/invista.blend -P blender/render_frames.py -- --out out/raw --range 0 779      (frame range)
  --step 3 renders every 3rd frame of the range (low resolution flipbook: --percent 25 --samples 4).
Files are named raw_<frame:04d>.png (frame = round(time * 30)). Existing files are skipped with --skip-existing.
"""

import argparse
import sys
import time
from pathlib import Path

import bpy

FPS = 30


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--times", default="")
    ap.add_argument("--range", nargs=2, type=int, default=None)
    ap.add_argument("--samples", type=int, default=20)
    ap.add_argument("--percent", type=int, default=100)
    ap.add_argument("--step", type=int, default=1, help="render every n-th frame of --range (flipbook)")
    ap.add_argument("--skip-existing", action="store_true")
    ap.add_argument("--exec", default="", help="python snippet run before rendering (development)")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    if args.exec:
        exec(args.exec, globals())
    scene.eevee.taa_render_samples = args.samples
    scene.render.resolution_percentage = args.percent
    if args.times:
        frames = [int(round(float(t) * FPS)) for t in args.times.split(",")]
    else:
        a, b = args.range
        frames = list(range(a, b + 1, args.step))
    t_all = time.time()
    n = 0
    for fr in frames:
        path = out / f"raw_{fr:04d}.png"
        if args.skip_existing and path.exists():
            continue
        scene.frame_set(fr)
        scene.render.filepath = str(path)
        t0 = time.time()
        bpy.ops.render.render(write_still=True)
        n += 1
        print(f"[render_frames] frame {fr} ({fr / FPS:.2f}s) {time.time() - t0:.1f}s", flush=True)
    if n:
        print(f"[render_frames] {n} frames, {(time.time() - t_all) / n:.2f}s per frame", flush=True)


main()
