"""Contact sheets of frames.

  make_contact.py out/stills t1,t2,...          composed stills (comp_<frame>.png), 4 columns of 540 px -> contact.jpg
  make_contact.py --flipbook out/v2/flipbook    all flipbook frames (raw_<frame>.png, every 3rd frame) in sheets of
                                                24 small thumbnails with their time -> sheet_XX.jpg
  make_contact.py --raw DIR --times 1,2,3 --out file.jpg [--cols 4] [--width 400]   any raw or comp frames
"""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FPS = 30


def frame_path(d, t, prefix):
    return Path(d) / f"{prefix}_{int(round(t * FPS)):04d}.png"


def sheet(paths_times, out, cols, width, label=True):
    ims = []
    for p, t in paths_times:
        if not Path(p).exists():
            continue
        im = Image.open(p).convert("RGB")
        h = int(round(width * im.height / im.width))
        im = im.resize((width, h), Image.LANCZOS)
        if label:
            ImageDraw.Draw(im).text((8, 6), f"{t:.2f} s", fill=(255, 255, 0), font=ImageFont.load_default(size=18))
        ims.append(im)
    if not ims:
        return
    h = ims[0].height
    rows = (len(ims) + cols - 1) // cols
    img = Image.new("RGB", (width * cols, h * rows), (20, 20, 20))
    for i, im in enumerate(ims):
        img.paste(im, (width * (i % cols), h * (i // cols)))
    img.save(out, quality=88)
    print(out, img.size)


def main():
    import sys
    if len(sys.argv) >= 3 and not sys.argv[1].startswith("--"):
        d = Path(sys.argv[1])
        times = [float(x) for x in sys.argv[2].split(",")]
        sheet([(frame_path(d, t, "comp"), t) for t in times], d / "contact.jpg", 4, 540, label=False)
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("--flipbook", default=None)
    ap.add_argument("--raw", default=None)
    ap.add_argument("--prefix", default="raw")
    ap.add_argument("--times", default="")
    ap.add_argument("--out", default=None)
    ap.add_argument("--cols", type=int, default=4)
    ap.add_argument("--width", type=int, default=400)
    a = ap.parse_args()
    if a.flipbook:
        d = Path(a.flipbook)
        files = sorted(d.glob("raw_*.png"))
        times = [int(f.stem.split("_")[1]) / FPS for f in files]
        per = 24
        for k in range(0, len(files), per):
            sheet(list(zip(files[k:k + per], times[k:k + per])), d / f"sheet_{k // per:02d}.jpg", 6, 270)
    else:
        times = [float(x) for x in a.times.split(",")]
        sheet([(frame_path(a.raw, t, a.prefix), t) for t in times], a.out, a.cols, a.width)


main()
