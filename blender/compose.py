"""2D composition at master resolution (PIL): captions, label cards with leader lines, chart card, end card.

Text is never rendered in 3D. Typography: non-breaking space before a colon and before units, decimal comma.

Usage:
  python3 blender/compose.py --raw out/raw --out out/comp --layout L.json --scenario S.json --labels out/labels.json
         [--frames A B | --times 1,4,8] [--jobs 8]
"""

import argparse
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import story as ST  # noqa: E402
from common import (CUT, FPS, MASTER_H, MASTER_W, N_FRAMES, NBSP, FLUID_COLORS, Scenario, clamp, fr_number, hex_to_rgb,
                    interp, load_json, sim_of_video, smoothstep)  # noqa: E402

S = MASTER_W / 1080.0  # 2.0: sizes below are given in 1080 px units
INK = (30, 35, 40)
GREY = (96, 104, 112)
INCIDENT_RED = (216, 56, 46)  # #D8382E, the H2 red of the pipes
CARD_ALPHA = 0.92
FONT_DIR = HERE.parent / "assets" / "fonts"
F_SEMI = FONT_DIR / "Inter-SemiBold.ttf"
F_MED = FONT_DIR / "Inter-Medium.ttf"
F_MONO = FONT_DIR / "IBMPlexMono-Medium.ttf"
CHART_COLORS = {"n2_to_synthesis": FLUID_COLORS["n2"], "h2_to_flare": FLUID_COLORS["h2"],
                "nh3_production": FLUID_COLORS["nh3"]}
SS = 4  # supersampling of the small anti-aliased tiles


@lru_cache(maxsize=64)
def font(path, size_1080):
    return ImageFont.truetype(str(path), int(round(size_1080 * S)))


def text_w(txt, f):
    return f.getlength(txt)


# ----------------------------------------------------------------------------
# Anti-aliased primitives
# ----------------------------------------------------------------------------


def rgba(color, a=1.0):
    return (color[0], color[1], color[2], int(round(255 * a)))


@lru_cache(maxsize=64)
def card_tile(w, h, radius, shadow=True):
    """White card (alpha CARD_ALPHA) with a soft shadow, as an RGBA tile with a margin for the shadow."""
    pad = int(30 * S) if shadow else 0
    big = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), radius=radius * SS, fill=255)
    mask = big.resize((w, h), Image.LANCZOS)
    tile = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    if shadow:
        sh = Image.new("L", tile.size, 0)
        sh.paste(mask.point(lambda v: int(v * 0.22)), (pad, pad + int(5 * S)))
        sh = sh.filter(ImageFilter.GaussianBlur(10 * S))
        tile.paste((20, 28, 36, 255), (0, 0), sh)
    card = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    card.putalpha(mask.point(lambda v: int(v * CARD_ALPHA)))
    tile.alpha_composite(card, (pad, pad))
    return tile, pad


def paste_alpha(canvas, tile, xy, opacity):
    if opacity <= 0.003:
        return
    if opacity < 0.999:
        a = tile.getchannel("A").point(lambda v: int(v * opacity))
        tile = tile.copy()
        tile.putalpha(a)
    x, y = int(round(xy[0])), int(round(xy[1]))
    canvas.alpha_composite(tile, (x, y)) if (x >= 0 and y >= 0) else _paste_clipped(canvas, tile, x, y)


def _paste_clipped(canvas, tile, x, y):
    cx0, cy0 = max(0, x), max(0, y)
    sub = tile.crop((cx0 - x, cy0 - y, tile.width, tile.height))
    canvas.alpha_composite(sub, (cx0, cy0))


def draw_card(canvas, x, y, w, h, opacity=1.0, radius=14, shadow=True):
    tile, pad = card_tile(int(w), int(h), int(radius * S), shadow)
    paste_alpha(canvas, tile, (x - pad, y - pad), opacity)


def draw_text(canvas, xy, txt, f, color, opacity=1.0, anchor="la"):
    """Text through an L mask (no dark fringes on transparent tiles)."""
    if opacity <= 0.003 or not txt:
        return
    bbox = f.getbbox(txt, anchor=anchor)
    x0, y0 = int(math.floor(xy[0] + bbox[0])) - 3, int(math.floor(xy[1] + bbox[1])) - 3
    w, h = int(bbox[2] - bbox[0]) + 7, int(bbox[3] - bbox[1]) + 7
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).text((xy[0] - x0, xy[1] - y0), txt, font=f, fill=255, anchor=anchor)
    if opacity < 0.999:
        mask = mask.point(lambda v: int(v * opacity))
    tile = Image.new("RGBA", (w, h), tuple(color) + (255,))
    tile.putalpha(mask)
    _paste_clipped(canvas, tile, x0, y0)


def draw_aa_polyline(canvas, pts, width, color, opacity=1.0, dots=()):
    """Anti-aliased polyline (and dots [(x, y, r)]) drawn on a supersampled tile around its bounding box."""
    if opacity <= 0.003:
        return
    xs = [p[0] for p in pts] + [d[0] for d in dots]
    ys = [p[1] for p in pts] + [d[1] for d in dots]
    pad = max([width] + [d[2] for d in dots]) + 4
    x0, y0 = int(min(xs) - pad), int(min(ys) - pad)
    x1, y1 = int(max(xs) + pad) + 1, int(max(ys) + pad) + 1
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0 or w > 6000 or h > 6000:
        return
    big = Image.new("L", (w * SS, h * SS), 0)
    d = ImageDraw.Draw(big)
    q = [((p[0] - x0) * SS, (p[1] - y0) * SS) for p in pts]
    if len(q) >= 2:
        d.line(q, fill=255, width=int(round(width * SS)), joint="curve")
        r = width * SS / 2
        for p in (q[0], q[-1]):
            d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=255)
    for (dx, dy, rr) in dots:
        cx, cy = (dx - x0) * SS, (dy - y0) * SS
        d.ellipse((cx - rr * SS, cy - rr * SS, cx + rr * SS, cy + rr * SS), fill=255)
    mask = big.resize((w, h), Image.LANCZOS).point(lambda v: int(v * opacity))
    tile = Image.new("RGBA", (w, h), color + (255,))
    tile.putalpha(mask)
    _paste_clipped(canvas, tile, x0, y0)


# ----------------------------------------------------------------------------
# Typography
# ----------------------------------------------------------------------------


def fmt_value(v, unit):
    if unit == "t/j" or abs(v) >= 100:
        n = int(round(v))
        s = f"{n:,}".replace(",", NBSP)
    else:
        s = fr_number(v, 1)
    return f"{s}{NBSP}{unit}"


def fmt_clock(sim_s):
    return f"t{NBSP}={NBSP}{int(sim_s // 60)}{NBSP}min{NBSP}{int(sim_s % 60):02d}{NBSP}s"


def fit_lines(txt, max_w, sizes=(40, 38, 36, 34, 32)):
    """Largest size that fits on one line, else two balanced lines at 36."""
    for s in sizes:
        if text_w(txt, font(F_SEMI, s)) <= max_w:
            return s, [txt]
    f = font(F_SEMI, 36)
    words = txt.split(" ")
    best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        m = max(text_w(a, f), text_w(b, f))
        if best is None or m < best[0]:
            best = (m, [a, b])
    return 36, best[1]


# ----------------------------------------------------------------------------
# Context
# ----------------------------------------------------------------------------


class Ctx:
    def __init__(self, layout_path, scenario_path, labels_path):
        self.layout = load_json(layout_path)
        self.scen = Scenario(load_json(scenario_path)) if scenario_path and Path(scenario_path).exists() else None
        self.labels = load_json(labels_path) if labels_path and Path(labels_path).exists() else None
        self.caps = ST.captions(self.scen)
        self.by_node = ST.object_by_node(self.layout)
        self.plan = None  # label plan, set by the parent
        self.chart_static = None


# ----------------------------------------------------------------------------
# Captions
# ----------------------------------------------------------------------------


def window_alpha(t, a, b, fade):
    return clamp(min((t - a) / fade, (b - t) / fade))


def caption_alpha(cap, t):
    if CUT == "v2":
        # sequential: the old caption has faded out at the boundary, the new one fades in after it
        f = ST.CAPTION_FADE_V2
        return clamp(min((t - cap["start"]) / f, (cap["end"] - t) / f))
    # v1 cross fade: a caption fades out during the fade-in of the next one (no hole between captions)
    return clamp(min((t - cap["start"]) / ST.CAPTION_FADE, (cap["end"] + ST.CAPTION_FADE - t) / ST.CAPTION_FADE))


def draw_captions(canvas, ctx, t):
    for cap in ctx.caps:
        al = caption_alpha(cap, t)
        if al <= 0:
            continue
        max_w = (1080 - 2 * 44 - 2 * 28) * S
        incident = bool(cap.get("incident"))
        dot_r, dot_gap = 9 * S, 16 * S
        extra = 2 * dot_r + dot_gap if incident else 0.0  # room for the red dot of an incident caption
        size, lines = fit_distance_lines(cap["text"], max_w - extra)
        f = font(F_SEMI, size)
        lh = size * 1.22 * S
        small = cap.get("small")
        fs = font(F_MED, 25) if small else None
        w = max(text_w(l, f) for l in lines)
        if small:
            w = max(w, text_w(small, fs))
        pad_x, pad_y = 30 * S, 20 * S
        h = len(lines) * lh + (34 * S if small else 0) + 2 * pad_y - (size * 0.22 * S)
        cw = int(w + 2 * pad_x + extra)
        x = (canvas.width - cw) / 2
        y = 62 * S
        draw_card(canvas, x, y, cw, int(h), al)
        if incident:
            # calm red accent: a dot with a faint ring, left of the text, centred on the card
            cx, cy = x + pad_x + dot_r, y + h / 2
            draw_aa_polyline(canvas, [(cx, cy), (cx, cy)], 0.1, INCIDENT_RED, al * 0.18, dots=[(cx, cy, dot_r * 1.75)])
            draw_aa_polyline(canvas, [(cx, cy), (cx, cy)], 0.1, INCIDENT_RED, al, dots=[(cx, cy, dot_r)])
        xc = canvas.width / 2 + extra / 2
        yy = y + pad_y + size * 0.86 * S
        for l in lines:
            draw_text(canvas, (xc, yy), l, f, INK, al, anchor="ms")
            yy += lh
        if small:
            draw_text(canvas, (xc, yy + 4 * S - size * 0.22 * S), small, fs, GREY, al, anchor="ms")


def fit_distance_lines(txt, max_w):
    return fit_lines(txt, max_w)


# ----------------------------------------------------------------------------
# Labels
# ----------------------------------------------------------------------------


def label_status(ctx, node, sim_t):
    sc = ctx.scen
    if sc is None:
        return None
    if node == "ASU":
        r = sc.unit("ASU", "running")
        if r is None:
            return None
        on = sc.at(r, sim_t) > 0.95
        if CUT == "v2":  # the card turns red at the trip itself, with the incident caption
            on = sim_t < sc.events["asu_trip"]["t"] if "asu_trip" in sc.events else on
        return ((60, 170, 90), f"en{NBSP}marche") if on else ((214, 48, 40), f"à{NBSP}l’arrêt")
    if node == "N2_BACKUP":
        r = sc.unit("N2_BACKUP", "running")
        if r is None:
            return None
        on = sc.at(r, sim_t) > 0.05
        return ((47, 107, 216), f"en{NBSP}service") if on else ((150, 156, 162), f"en{NBSP}attente")
    if node == "H2_FLARE":
        r = sc.unit("H2_FLARE", "flame")
        if r is None:
            return None
        on = sc.at(r, sim_t) > 0.02
        return ((232, 150, 40), f"allumée") if on else ((150, 156, 162), f"éteinte")
    return None


def card_size(ctx, node, text, status):
    f = font(F_SEMI, 28)
    w = text_w(text, f)
    h = 28 * 1.2 * S
    if status:
        fs = font(F_MED, 22)
        w = max(w, text_w(status[1], fs) + 26 * S)
        h += 28 * S
    return int(w + 2 * 18 * S), int(h + 2 * 11 * S)


def node_intervals():
    """Merge the label windows per node into [start, end] intervals."""
    per = {}
    for (a, b, nodes) in ST.LABEL_WINDOWS:
        for n in nodes:
            iv = per.setdefault(n, [])
            if iv and abs(iv[-1][1] - a) < 1e-6:
                iv[-1][1] = b
            else:
                iv.append([a, b])
    return per


def plan_labels(ctx, frames):
    """Pre-pass: card centre and opacity per label and frame, smoothed over time. Returns {frame: [dict]}."""
    lj = ctx.labels
    if not lj:
        return {}
    W, H = MASTER_W, MASTER_H
    intervals = node_intervals()
    margin = 40 * S
    raw = {}  # frame -> list of dict
    for fr in frames:
        t = fr / FPS
        row = lj["frames"][fr - lj["first_frame"]] if 0 <= fr - lj["first_frame"] < len(lj["frames"]) else {}
        sim_t = sim_of_video(t)
        chart_on = ctx.scen is not None and t >= ST.CHART_START
        y_top = 190 * S
        y_bot = (1048 if chart_on else 1250) * S
        items = []
        for node, ivs in intervals.items():
            if node not in row or node not in ctx.by_node:
                continue
            al = max((window_alpha(t, a, b, ST.LABEL_FADE) for a, b in ivs), default=0.0)
            if al <= 0:
                continue
            x, y, vis = row[node]
            ob = ctx.by_node[node]
            status = label_status(ctx, node, sim_t)
            w, h = card_size(ctx, node, ST.node_name_fr(node, ob["label_fr"]), status)
            items.append({"node": node, "ax": x, "ay": y, "vis": vis, "al": al, "w": w, "h": h, "status": status,
                          "text": ST.node_name_fr(node, ob["label_fr"]), "shape": ob["shape"]})
        items = items[:4]
        # desired positions
        for it in items:
            if it["shape"] == "flare":
                right = it["ax"] + 70 * S + it["w"] < W - margin
                it["cx"] = it["ax"] + (60 * S + it["w"] / 2 if right else -(60 * S + it["w"] / 2))
                it["cy"] = it["ay"] - 30 * S
            else:
                it["cx"] = it["ax"]
                it["cy"] = it["ay"] - 60 * S - it["h"] / 2
        # relax overlaps horizontally, then vertically for the remaining ones
        for _ in range(30):
            moved = False
            for i in range(len(items)):
                for j in range(i + 1, len(items)):
                    a, b = items[i], items[j]
                    dx = abs(a["cx"] - b["cx"]) - (a["w"] + b["w"]) / 2 - 16 * S
                    dy = abs(a["cy"] - b["cy"]) - (a["h"] + b["h"]) / 2 - 10 * S
                    if dx < 0 and dy < 0:
                        sgn = 1.0 if a["cx"] <= b["cx"] else -1.0
                        if -dx < -dy * 2.2 or True:
                            push = -dx / 2 + 1
                            a["cx"] -= sgn * push
                            b["cx"] += sgn * push
                            moved = True
            if not moved:
                break
        for it in items:
            it["cx"] = clamp(it["cx"], margin + it["w"] / 2, W - margin - it["w"] / 2)
            it["cy"] = clamp(it["cy"], y_top + it["h"] / 2, y_bot - it["h"] / 2)
        raw[fr] = items
    # temporal smoothing of the centres (gaussian, sigma 4 frames), per node
    nodes = {n for items in raw.values() for n in [i["node"] for i in items]}
    fr_sorted = sorted(raw)
    for n in nodes:
        series = [(fr, next((i for i in raw[fr] if i["node"] == n), None)) for fr in fr_sorted]
        for k, (fr, it) in enumerate(series):
            if it is None:
                continue
            acc_x = acc_y = acc_w = 0.0
            for dk in range(-8, 9):
                kk = k + dk
                if 0 <= kk < len(series) and series[kk][1] is not None:
                    wgt = math.exp(-0.5 * (dk / 4.0) ** 2)
                    acc_x += wgt * series[kk][1]["cx"]
                    acc_y += wgt * series[kk][1]["cy"]
                    acc_w += wgt
            it["scx"], it["scy"] = acc_x / acc_w, acc_y / acc_w
        # visibility ramp: average of the vis flag over +-6 frames
        for k, (fr, it) in enumerate(series):
            if it is None:
                continue
            vs = [series[kk][1]["vis"] for kk in range(max(0, k - 6), min(len(series), k + 7))
                  if series[kk][1] is not None]
            it["vis_s"] = sum(vs) / len(vs)
        if CUT == "v2":
            set_label_visibility(series)
    return raw


def set_label_visibility(series):
    """v2: a card is either shown or hidden. The occlusion flag is cleaned (visible blips under 10 frames are
    dropped, occlusions under 6 frames are ignored), then smoothed into a short fade, so that a card never sits
    faintly on screen over an anchor that is hidden."""
    flags = [1 if (it is not None and it["vis"]) else 0 for (_, it) in series]
    n = len(flags)

    def runs(value):
        k = 0
        while k < n:
            if flags[k] == value:
                j = k
                while j < n and flags[j] == value:
                    j += 1
                yield k, j
                k = j
            else:
                k += 1

    for (a, b) in list(runs(1)):
        if b - a < 10:
            for k in range(a, b):
                flags[k] = 0
    for (a, b) in list(runs(0)):
        if a > 0 and b < n and b - a < 6:
            for k in range(a, b):
                flags[k] = 1
    for k, (_, it) in enumerate(series):
        if it is None:
            continue
        acc = wsum = 0.0
        for dk in range(-7, 8):
            kk = k + dk
            if 0 <= kk < n:
                w = math.exp(-0.5 * (dk / 2.5) ** 2)
                acc += w * flags[kk]
                wsum += w
        it["vis_a"] = acc / wsum


def draw_labels(canvas, ctx, fr):
    items = ctx.plan.get(fr, []) if ctx.plan else []
    for it in items:
        if "vis_a" in it:  # v2: shown or hidden, with a short fade
            al = it["al"] * smoothstep(it["vis_a"])
        else:
            al = it["al"] * smoothstep((it.get("vis_s", it["vis"]) - 0.6) / 0.35)
        if al <= 0.01:
            continue
        w, h = it["w"], it["h"]
        cx, cy = it.get("scx", it["cx"]), it.get("scy", it["cy"])
        x, y = cx - w / 2, cy - h / 2
        # leader from the nearest point of the card edge to the anchor
        ax, ay = it["ax"], it["ay"]
        if it["shape"] == "flare":
            sx = x if ax < cx else x + w
            sy = cy
        else:
            sx = clamp(ax, x + 18 * S, x + w - 18 * S)
            sy = y + h
        draw_aa_polyline(canvas, [(sx, sy), (ax, ay)], 1.6 * S, INK, al * 0.9, dots=[(ax, ay, 5.5 * S)])
        draw_card(canvas, x, y, w, h, al)
        tx = x + 18 * S
        f = font(F_SEMI, 28)
        ty = y + 11 * S + 28 * 0.98 * S
        draw_text(canvas, (tx, ty), it["text"], f, INK, al, anchor="ls")
        if it["status"]:
            col, txt = it["status"]
            r = 7 * S
            yc = ty + 21 * S
            draw_aa_polyline(canvas, [(tx + r, yc), (tx + r, yc)], 0.1, col, al, dots=[(tx + r, yc, r)])
            draw_text(canvas, (tx + 2 * r + 8 * S, yc + 8 * S), txt, font(F_MED, 22), GREY, al, anchor="ls")


# ----------------------------------------------------------------------------
# Chart card
# ----------------------------------------------------------------------------

CARD_X, CARD_W = 40, 1000
ROW_H = 58
HEAD_H = 52
CARD_H = HEAD_H + 3 * ROW_H + 22
CARD_Y = 1350 - 46 - CARD_H
SPARK_X0, SPARK_X1 = 372, 815


def chart_geometry():
    return {"x": CARD_X * S, "y": CARD_Y * S, "w": CARD_W * S, "h": CARD_H * S}


def spark_points(values, n_t, x0, x1, y0, y1, vmax):
    pts = []
    for i, v in enumerate(values):
        x = x0 + (x1 - x0) * i / (len(values) - 1)
        y = y1 - (y1 - y0) * clamp(v / vmax)
        pts.append((x, y))
    return pts


def build_chart_static(ctx):
    sc = ctx.scen
    g = chart_geometry()
    w, h = int(g["w"]), int(g["h"])
    tile = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    rows = []
    for k, gid in enumerate(("n2_to_synthesis", "h2_to_flare", "nh3_production")):
        gg = sc.gauges.get(gid)
        if not gg:
            continue
        vals = gg["values"]
        vmax = max(max(vals), 1e-9) * 1.08
        y0 = (HEAD_H + k * ROW_H + 10) * S
        y1 = (HEAD_H + k * ROW_H + ROW_H - 12) * S
        pts = spark_points(vals, len(vals), (SPARK_X0 - CARD_X) * S, (SPARK_X1 - CARD_X) * S, y0, y1, vmax)
        col = hex_to_rgb(CHART_COLORS[gid])
        col = tuple(int(c * 255) for c in col)
        rows.append({"id": gid, "pts": pts, "color": col, "unit": gg["unit"], "label": gg["label_fr"],
                     "values": vals, "y0": y0, "y1": y1, "vmax": vmax})
        draw_text(tile, (22 * S, (HEAD_H + k * ROW_H + ROW_H / 2 + 1) * S + 8 * S), gg["label_fr"], font(F_MED, 21),
                  INK, 1.0, anchor="ls")
        # faint full line
        draw_aa_polyline(tile, pts, 2.6 * S, col, 0.30)
        # baseline
        draw_aa_polyline(tile, [((SPARK_X0 - CARD_X) * S, y1 + 2 * S), ((SPARK_X1 - CARD_X) * S, y1 + 2 * S)], 0.8 * S,
                         (190, 196, 202), 0.9)
    draw_text(tile, (22 * S, 33 * S), "Simulation DWSIM", font(F_MED, 19), GREY, 1.0, anchor="ls")
    return {"tile": tile, "rows": rows}


def draw_chart(canvas, ctx, t):
    if ctx.scen is None:
        return
    al = window_alpha(t, ST.CHART_START, 1e9, 0.5) * (1.0 - smoothstep((t - ST.CHART_FADE_OUT[0]) /
                                                                       (ST.CHART_FADE_OUT[1] - ST.CHART_FADE_OUT[0])))
    if al <= 0.01:
        return
    if ctx.chart_static is None:
        ctx.chart_static = build_chart_static(ctx)
    st = ctx.chart_static
    g = chart_geometry()
    w, h = int(g["w"]), int(g["h"])
    # compose card + static layer + dynamic layer into one tile, then paste with the fade
    card, pad = card_tile(w, h, int(14 * S), True)
    tile = card.copy()
    dyn = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dyn.alpha_composite(st["tile"])
    sim_t = sim_of_video(t)
    dur = ctx.scen.duration
    frac = clamp(sim_t / dur)
    sc = ctx.scen
    for r in st["rows"]:
        pts = r["pts"]
        xe = pts[0][0] + (pts[-1][0] - pts[0][0]) * frac
        part = [p for p in pts if p[0] <= xe]
        v = interp(sc.t, r["values"], sim_t)
        ye = r["y1"] - (r["y1"] - r["y0"]) * clamp(v / r["vmax"])
        if len(part) >= 1:
            part = part + [(xe, ye)]
            draw_aa_polyline(dyn, part, 3.4 * S, r["color"], 1.0)
        draw_aa_polyline(dyn, [(xe, r["y0"] - 4 * S), (xe, r["y1"] + 3 * S)], 1.4 * S, INK, 0.55,
                         dots=[(xe, ye, 5.5 * S)])
        k = st["rows"].index(r)
        yb = (HEAD_H + k * ROW_H + ROW_H / 2) * S + 11 * S
        draw_text(dyn, (w - 22 * S, yb), fmt_value(v, r["unit"]), font(F_MONO, 26), INK, 1.0, anchor="rs")
    draw_text(dyn, (w - 22 * S, 36 * S), fmt_clock(sim_t), font(F_MONO, 24), INK, 1.0, anchor="rs")
    tile.alpha_composite(dyn, (pad, pad))
    paste_alpha(canvas, tile, (g["x"] - pad, g["y"] - pad), al)


# ----------------------------------------------------------------------------
# End card
# ----------------------------------------------------------------------------


def draw_end(canvas, ctx, t):
    a, b = ST.END_CARD
    al = smoothstep((t - a) / 0.6)
    if al <= 0.01:
        return
    f1 = font(F_SEMI, 33)
    max_w = (1080 - 2 * 70 - 2 * 34) * S
    words = ST.END_LINE_1.split(" ")
    lines, cur = [], ""
    for wd in words:
        trial = (cur + " " + wd).strip()
        if text_w(trial, f1) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = wd
    lines.append(cur)
    f2 = font(F_SEMI, 46)
    lh = 33 * 1.3 * S
    w = max(max(text_w(l, f1) for l in lines), text_w(ST.END_LINE_2, f2)) + 2 * 40 * S
    h = len(lines) * lh + 46 * S * 1.6 + 2 * 34 * S
    x = (canvas.width - w) / 2
    y = 930 * S - h / 2
    draw_card(canvas, x, y, int(w), int(h), al, radius=18)
    yy = y + 34 * S + 33 * 0.9 * S
    for l in lines:
        draw_text(canvas, (canvas.width / 2, yy), l, f1, INK, al, anchor="ms")
        yy += lh
    draw_text(canvas, (canvas.width / 2, yy + 22 * S + 46 * 0.6 * S), ST.END_LINE_2, f2, (47, 107, 216), al, anchor="ms")


# ----------------------------------------------------------------------------
# Frame
# ----------------------------------------------------------------------------

_CTX = None


def init_worker(ctx):
    global _CTX
    _CTX = ctx


def compose_frame(fr, raw_dir, out_dir):
    ctx = _CTX
    t = fr / FPS
    img = Image.open(Path(raw_dir) / f"raw_{fr:04d}.png").convert("RGBA")
    if img.size != (MASTER_W, MASTER_H):
        img = img.resize((MASTER_W, MASTER_H), Image.LANCZOS)
    draw_labels(img, ctx, fr)
    draw_captions(img, ctx, t)
    draw_chart(img, ctx, t)
    draw_end(img, ctx, t)
    out = Path(out_dir) / f"comp_{fr:04d}.png"
    img.convert("RGB").save(out, compress_level=1)
    return fr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--layout", required=True)
    ap.add_argument("--scenario", default=None)
    ap.add_argument("--labels", default=None)
    ap.add_argument("--frames", nargs=2, type=int, default=None)
    ap.add_argument("--times", default="")
    ap.add_argument("--jobs", type=int, default=6)
    args = ap.parse_args()
    ctx = Ctx(args.layout, args.scenario, args.labels)
    if args.times:
        frames = [int(round(float(x) * FPS)) for x in args.times.split(",")]
    else:
        a, b = args.frames if args.frames else (0, N_FRAMES - 1)
        frames = list(range(a, b + 1))
    Path(args.out).mkdir(parents=True, exist_ok=True)
    # the label plan needs neighbouring frames for the temporal smoothing
    plan_frames = list(range(max(0, min(frames) - 12), min(N_FRAMES - 1, max(frames) + 12) + 1)) if len(frames) < 40 \
        else frames
    if len(frames) < 40 and ctx.labels:
        plan_frames = list(range(0, N_FRAMES))
    ctx.plan = plan_labels(ctx, plan_frames)
    if args.jobs <= 1 or len(frames) == 1:
        init_worker(ctx)
        for fr in frames:
            compose_frame(fr, args.raw, args.out)
    else:
        with ProcessPoolExecutor(max_workers=args.jobs, initializer=init_worker, initargs=(ctx,)) as ex:
            list(ex.map(compose_frame, frames, [args.raw] * len(frames), [args.out] * len(frames), chunksize=4))
    print(f"[compose] {len(frames)} frames -> {args.out}")


if __name__ == "__main__":
    main()
