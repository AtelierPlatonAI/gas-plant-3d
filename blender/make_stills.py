"""Poster (1200 x 628, crop of a raw frame, no text) and thumbnail (1080 x 1350, composed frame).
With --sheet, also frame_sheet.jpg: one composed frame per second."""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FPS = 30


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--comp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--poster-t", type=float, default=17.0)
    ap.add_argument("--poster-center-y", type=float, default=0.52, help="vertical centre of the crop (fraction)")
    ap.add_argument("--thumb-t", type=float, default=17.0)
    ap.add_argument("--sheet", action="store_true", help="write frame_sheet.jpg (one frame per second)")
    ap.add_argument("--poster-src", default=None, help="a 2400 x 1256 render to downscale as the poster (v2)")
    a = ap.parse_args()
    raw = Image.open(Path(a.raw) / f"raw_{int(round(a.poster_t * FPS)):04d}.png").convert("RGB")
    w, h = raw.size
    ch = int(round(w * 628 / 1200))
    cy = int(h * a.poster_center_y)
    top = max(0, min(h - ch, cy - ch // 2))
    if a.poster_src:
        Image.open(a.poster_src).convert("RGB").resize((1200, 628), Image.LANCZOS).save(Path(a.out) / "poster-1200x628.jpg", quality=92)
    else:
        raw.crop((0, top, w, top + ch)).resize((1200, 628), Image.LANCZOS).save(Path(a.out) / "poster-1200x628.jpg", quality=92)
    comp = Image.open(Path(a.comp) / f"comp_{int(round(a.thumb_t * FPS)):04d}.png").convert("RGB")
    comp.resize((1080, 1350), Image.LANCZOS).save(Path(a.out) / "thumbnail-1080x1350.jpg", quality=92)
    print("[make_stills] poster and thumbnail written")
    if a.sheet:
        frames = sorted(Path(a.comp).glob("comp_*.png"))
        last = int(frames[-1].stem.split("_")[1])
        secs = list(range(0, int(last / FPS) + 1))
        cols, tw = 7, 300
        th = int(round(tw * 1350 / 1080))
        rows = (len(secs) + cols - 1) // cols
        img = Image.new("RGB", (cols * tw, rows * th), (20, 20, 20))
        draw = ImageDraw.Draw(img)
        font = ImageFont.load_default(size=18)
        for i, sec in enumerate(secs):
            im = Image.open(Path(a.comp) / f"comp_{min(sec * FPS, last):04d}.png").convert("RGB").resize((tw, th), Image.LANCZOS)
            img.paste(im, ((i % cols) * tw, (i // cols) * th))
            draw.text(((i % cols) * tw + 8, (i // cols) * th + 6), f"{sec} s", fill=(255, 255, 0), font=font)
        img.save(Path(a.out) / "frame_sheet.jpg", quality=90)
        print("[make_stills] frame_sheet.jpg", img.size)


main()
