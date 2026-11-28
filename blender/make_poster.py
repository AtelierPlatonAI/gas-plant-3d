"""Poster (landscape, no text) rendered from the flare close-up.

Usage: blender -b out/v2/invista.blend -P blender/make_poster.py -- --frame 810 --out out/v2/poster_raw.png
The camera of the frame is kept (position and orientation) but the aspect is 1200 x 628 and the lens is shortened
so that the whole flame and the burner fit the wide frame.
"""

import argparse
import sys
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--frame", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--lens", type=float, default=35.0)
    ap.add_argument("--shift", type=float, default=0.05)
    ap.add_argument("--samples", type=int, default=48)
    args = ap.parse_args(argv)
    scene = bpy.context.scene
    scene.frame_set(args.frame)
    cam = scene.camera
    cam.data.animation_data_clear()  # freeze the lens and the shift
    cam.data.lens = args.lens
    cam.data.shift_y = args.shift
    scene.render.resolution_x, scene.render.resolution_y = 2400, 1256
    scene.render.resolution_percentage = 100
    scene.eevee.taa_render_samples = args.samples
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(args.out)
    bpy.ops.render.render(write_still=True)
    print(f"[make_poster] {args.out} (2400 x 1256, downscaled to 1200 x 628 by make_stills.py)")


main()
