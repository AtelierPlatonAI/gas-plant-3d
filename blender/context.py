"""Site context around the process area: existing plant massing read on the plot plan, rail wagons,
tree lines and far industrial blocks. Low detail, deterministic."""

import math
import random

import bpy
from mathutils import Vector

from geom import offset_polyline
from mesh_builder import MB, T, RZ, RX, RY, p_cyl, p_prism
from plantsite import Z_BALLAST, add_obj

# Existing buildings read on the plot plan (pixel centre u, v, width px, depth px, height m, kind).
PLAN_BUILDINGS = [
    (390, 1810, 160, 90, 9.0, "shed"), (640, 1810, 180, 100, 8.0, "shed"), (1070, 1810, 280, 100, 11.0, "shed"),
    (1380, 1810, 200, 100, 8.0, "shed"), (1690, 1810, 200, 100, 9.0, "shed"), (1990, 1810, 200, 100, 8.0, "shed"),
    (2340, 1810, 220, 100, 10.0, "shed"), (2740, 1810, 300, 110, 12.0, "shed"),
    (3065, 925, 56, 130, 14.0, "block"), (3012, 990, 155, 14, 5.0, "shed"), (3042, 1020, 95, 30, 6.0, "shed"),
]
PLAN_TANKS = []  # (u, v, radius px, height m)


def pixel_to_world(layout, u, v):
    A = layout["ground"]["pixel_to_world"]
    return (A[0][0] * u + A[0][1] * v + A[0][2], A[1][0] * u + A[1][1] * v + A[1][2])


def building(b, c, sx, sy, h, rot, rnd):
    cx, cy = c
    b.box((cx, cy, h / 2), (sx, sy, h), "ctx_wall", 0.12, rot_z=rot)
    if rnd.random() < 0.6 and sy > 12:
        # gable roof along the long side
        rh = min(3.5, sy * 0.16)
        poly = [(-sy / 2 - 0.4, 0.0), (sy / 2 + 0.4, 0.0), (0.0, rh)]
        v, f = p_prism(poly, -sx / 2 - 0.4, sx / 2 + 0.4)
        # prism built in (x=across, y=height) and extruded along z: rotate so that z runs along x
        b.add((v, f), "ctx_roof", T(cx, cy, h) @ RZ(rot) @ _gable_basis())
    else:
        b.box((cx, cy, h + 0.2), (sx + 0.6, sy + 0.6, 0.4), "ctx_roof", 0.06, rot_z=rot)
    # a few roof units
    for k in range(max(1, int(sx / 25))):
        dx = (rnd.random() - 0.5) * sx * 0.7
        ca, sa = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        b.box((cx + dx * ca, cy + dx * sa, h + 1.1), (3.0, 2.4, 1.4), "machine", 0.08, rot_z=rot)


def tank(b, c, r, h):
    b.add(p_cyl(r, h, 28), "ctx_tank", T(c[0], c[1], 0.0))
    b.add(p_cyl(r * 1.01, 0.5, 28), "steel", T(c[0], c[1], h))


def build_context(coll, layout, seed=7):
    """Return (near, far): `near` objects stand on the sheet and rise when the paper dissolves; `far` ones
    are outside the sheet and are visible from the first frame."""
    rnd = random.Random(seed)
    near_b, far_b = MB(), MB()
    ext = layout["ground"]["model_extent"]
    for (u, v, wpx, dpx, h, kind) in PLAN_BUILDINGS:
        c = pixel_to_world(layout, u, v)
        building(near_b, c, wpx * 0.2155, dpx * 0.2169, h, 0.0, rnd)
    for (u, v, rpx, h) in PLAN_TANKS:
        tank(near_b, pixel_to_world(layout, u, v), rpx * 0.2155, h)
    cx, cy = (ext["min"][0] + ext["max"][0]) / 2, (ext["min"][1] + ext["max"][1]) / 2
    sheet = layout["ground"]["image_corners_world"]
    sx0, sx1 = min(p[0] for p in sheet), max(p[0] for p in sheet)
    sy0, sy1 = min(p[1] for p in sheet), max(p[1] for p in sheet)
    for cluster in range(9):
        ang = rnd.uniform(0, 2 * math.pi)
        rad = rnd.uniform(700, 2200)
        ccx, ccy = cx + rad * math.cos(ang), cy + rad * math.sin(ang)
        if sx0 - 120 < ccx < sx1 + 120 and sy0 - 120 < ccy < sy1 + 120:
            continue
        for k in range(rnd.randint(4, 9)):
            px, py = ccx + rnd.uniform(-160, 160), ccy + rnd.uniform(-120, 120)
            if rnd.random() < 0.35:
                tank(far_b, (px, py), rnd.uniform(8, 20), rnd.uniform(10, 18))
            else:
                building(far_b, (px, py), rnd.uniform(30, 90), rnd.uniform(20, 45), rnd.uniform(8, 16),
                         rnd.choice((0, 0, 90, 12)), rnd)

    near_t, far_t = MB(), MB()
    from mesh_builder import p_ellipsoid
    blob = p_ellipsoid(1.0, 1.0, 0.85, seg=14, rings=8)

    def tree(tb, x, y, r):
        h = r * rnd.uniform(1.4, 1.9)
        tb.add(blob, "tree", T(x, y, h * 0.55) @ _scale(r, r * rnd.uniform(0.9, 1.15), h * 0.55))

    lines = [  # (points, near)
        ([(sx0 + 40, sy0 + 130), (sx1 - 30, sy0 + 120)], True), ([(sx0 + 20, sy1 - 90), (sx1 - 20, sy1 - 80)], True),
        ([(sx0 + 30, sy0 + 130), (sx0 + 40, sy1 - 90)], True), ([(sx1 - 30, sy0 + 120), (sx1 - 20, sy1 - 80)], True),
        ([(sx0 - 400, cy + 380), (sx1 + 700, cy + 420)], False), ([(sx0 - 500, cy - 520), (sx1 + 600, cy - 480)], False),
        ([(sx1 + 260, cy - 800), (sx1 + 300, cy + 900)], False), ([(sx0 - 300, cy - 800), (sx0 - 250, cy + 900)], False),
    ]
    for (ln, is_near) in lines:
        (xa, ya), (xb, yb) = ln
        n = int(math.hypot(xb - xa, yb - ya) / 8.5)
        for i in range(n + 1):
            f = i / max(1, n)
            x = xa + (xb - xa) * f + rnd.uniform(-2.5, 2.5)
            y = ya + (yb - ya) * f + rnd.uniform(-2.5, 2.5)
            if _inside_site(x, y, ext, 24):
                continue
            tree(near_t if is_near else far_t, x, y, rnd.uniform(3.8, 6.8))
    for g in range(26):
        gx, gy = cx + rnd.uniform(-1800, 1800), cy + rnd.uniform(-1600, 1600)
        if sx0 - 60 < gx < sx1 + 60 and sy0 - 60 < gy < sy1 + 60:
            continue
        for k in range(rnd.randint(10, 26)):
            tree(far_t, gx + rnd.gauss(0, 30), gy + rnd.gauss(0, 24), rnd.uniform(3.5, 6.5))
    near = [add_obj(coll, "context_buildings", near_b.to_mesh("context_buildings")),
            add_obj(coll, "context_trees", near_t.to_mesh("context_trees"))]
    far = [add_obj(coll, "context_far_buildings", far_b.to_mesh("context_far_buildings")),
           add_obj(coll, "context_far_trees", far_t.to_mesh("context_far_trees"))]
    for rail in layout["site"].get("rail", []):
        near.append(add_wagons(coll, rail, rnd))
    return near, far


def _scale(x, y, z):
    from mathutils import Matrix
    return Matrix.Diagonal((x, y, z, 1.0))


def _inside_site(x, y, ext, margin):
    return (ext["min"][0] - margin < x < ext["max"][0] + margin) and (ext["min"][1] - margin < y < ext["max"][1] + margin)


def add_wagons(coll, rail, rnd):
    tracks = int(rail.get("tracks", 1))
    spacing = 4.5
    b = MB()
    pl = rail["polyline"]
    (xa, ya), (xb, yb) = pl[0], pl[-1]
    length = math.hypot(xb - xa, yb - ya)
    ang = math.degrees(math.atan2(yb - ya, xb - xa))
    ux, uy = (xb - xa) / length, (yb - ya) / length
    nx, ny = -uy, ux
    mats = ["wagon_red", "wagon_grey", "wagon_black", "wagon_red", "wagon_grey"]
    for k in range(tracks):
        off = (k - (tracks - 1) / 2.0) * spacing
        if k == tracks - 1:
            continue  # keep one track empty
        s = rnd.uniform(0.04, 0.25) * length
        n_strings = 2
        for st in range(n_strings):
            count = rnd.randint(5, 12)
            for w in range(count):
                if s + 14.0 > length - 6:
                    break
                c = s + 7.0
                x = xa + ux * c + nx * off
                y = ya + uy * c + ny * off
                if rnd.random() < 0.45:
                    b.box((x, y, Z_BALLAST + 1.2), (13.2, 2.9, 0.4), rnd.choice(mats), 0.04, rot_z=ang)
                    b.box((x, y, Z_BALLAST + 2.0), (12.8, 2.8, 2.2), rnd.choice(mats), 0.08, rot_z=ang)
                else:
                    b.add(p_cyl(1.45, 12.0, 20), "wagon_black", T(x, y, Z_BALLAST + 2.0) @ RZ(ang) @ _ry90(), )
                    b.box((x, y, Z_BALLAST + 1.0), (13.0, 2.4, 0.5), "wagon_black", 0.04, rot_z=ang)
                s += 14.0
            s += rnd.uniform(40, 110)
    return add_obj(coll, "context_wagons", b.to_mesh("context_wagons"))


def _ry90():
    from mesh_builder import RY, T
    return T(-6.0, 0, 0) @ RY(90) if False else RY(90) @ T(0, 0, -6.0)


def _gable_basis():
    """Maps prism coordinates (x across, y height, z along) to (y across, z height, x along)."""
    from mathutils import Matrix
    return Matrix(((0, 0, 1, 0), (1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
