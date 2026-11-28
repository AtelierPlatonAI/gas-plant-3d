"""Poster (1200 x 628, crop of a raw frame, no text) and thumbnail (1080 x 1350, composed frame)."""

import argparse
from pathlib import Path

from PIL import Image

FPS = 30


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--comp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--poster-t", type=float, default=17.0)
    ap.add_argument("--poster-center-y", type=float, default=0.52, help="vertical centre of the crop (fraction)")
    ap.add_argument("--thumb-t", type=float, default=17.0)
    a = ap.parse_args()
    raw = Image.open(Path(a.raw) / f"raw_{int(round(a.poster_t * FPS)):04d}.png").convert("RGB")
    w, h = raw.size
    ch = int(round(w * 628 / 1200))
    cy = int(h * a.poster_center_y)
    top = max(0, min(h - ch, cy - ch // 2))
    raw.crop((0, top, w, top + ch)).resize((1200, 628), Image.LANCZOS).save(Path(a.out) / "poster-1200x628.jpg", quality=92)
    comp = Image.open(Path(a.comp) / f"comp_{int(round(a.thumb_t * FPS)):04d}.png").convert("RGB")
    comp.resize((1080, 1350), Image.LANCZOS).save(Path(a.out) / "thumbnail-1080x1350.jpg", quality=92)
    print("[make_stills] poster and thumbnail written")


main()
