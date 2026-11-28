"""Equipment shape builders (contract section 2, table of shapes).

Every builder fills an MB in the object's local frame: origin at the footprint centre, z = 0 at the
object base, sizes as defined by the contract. Details stay sober: bevels on edges, a few nozzles,
yellow rails and ladders only on columns and structures.
"""

import math

from common import CUT
from mesh_builder import MB, T, RZ, RX, RY, S, between, p_box, p_cyl, p_lathe, p_vessel, p_star, p_torus, p_tube


def clampf(x, lo, hi):
    return max(lo, min(hi, x))


def bev(*dims):
    """Bevel of a box: a few centimetres, scaled with the smallest dimension."""
    return clampf(0.012 * min(dims), 0.04, 0.14)


def ladder(b, x, y, z0, z1, mat="yellow", width=0.5):
    """Caged ladder: two rails and hoops, plus a few rungs."""
    for s in (-1, 1):
        b.rod((x, y + s * width / 2, z0), (x, y + s * width / 2, z1), 0.05, mat, seg=5)
    z = z0 + 2.2
    while z < z1 - 0.4:
        b.torus((x, y, z), 0.42, 0.03, mat, seg=14, rseg=4)
        z += 1.6
    z = z0 + 0.4
    while z < z1:
        b.rod((x - 0.05, y - width / 2, z), (x - 0.05, y + width / 2, z), 0.025, mat, seg=4)
        z += 0.9


def ring_platform(b, R, z, width=1.2, rail=True, n_posts=12):
    b.add(p_tube(R - 0.05, R + width, 0.08, 36), "steel", T(0, 0, z))
    if rail:
        b.torus((0, 0, z + 1.1), R + width - 0.05, 0.05, "yellow", seg=36, rseg=4)
        b.torus((0, 0, z + 0.55), R + width - 0.05, 0.03, "yellow", seg=36, rseg=4)
        for i in range(n_posts):
            a = 2 * math.pi * i / n_posts
            x, y = (R + width - 0.05) * math.cos(a), (R + width - 0.05) * math.sin(a)
            b.rod((x, y, z + 0.08), (x, y, z + 1.1), 0.04, "yellow", seg=4)


def nozzle(b, p, direction, length, r, mat="steel"):
    d = direction
    p1 = (p[0] + d[0] * length, p[1] + d[1] * length, p[2] + d[2] * length)
    b.rod(p, p1, r, mat, seg=10)
    q = (p[0] + d[0] * (length - 0.12), p[1] + d[1] * (length - 0.12), p[2] + d[2] * (length - 0.12))
    b.rod(q, p1, r * 1.45, mat, seg=12)


# ----------------------------------------------------------------------------


def shape_vessel_v(b, sx, sy, h, elev, params):
    R = min(sx, sy) / 2
    hs = clampf(0.12 * h, 0.8, 2.0)
    hh = R / 2
    b.add(p_tube(0.0 + 0.001, R * 1.08, 0.12), "steel", T(0, 0, 0)) if False else None
    b.cyl((0, 0, 0), R * 1.06, 0.12, "concrete", seg=32)
    b.add(p_tube(R * 0.84, R * 0.9, hs - 0.1, 32), "vessel", T(0, 0, 0.12))
    b.add(p_vessel(R, hs, h - hh, hh, 32), "vessel")
    # nozzles and manway
    nozzle(b, (0, 0, h + hh - 0.05), (0, 0, 1), 0.9, 0.16)
    nozzle(b, (R - 0.02, 0, hs + 0.45 * (h - hs)), (1, 0, 0), 0.55, 0.32)
    nozzle(b, (0, R - 0.02, hs + 0.7 * (h - hs)), (0, 1, 0), 0.5, 0.18)
    # two stiffening rings
    for f in (0.35, 0.7):
        b.torus((0, 0, hs + f * (h - hs - hh)), R + 0.01, 0.05, "steel", seg=32, rseg=4)
    if h > 12:
        ladder(b, -R - 0.35, 0, 1.0, h - hh, width=0.5)


def shape_vessel_h(b, sx, sy, h, elev, params):
    L, d = sx, sy
    R = d / 2
    z0 = 0.5 + R
    hh = R / 2
    # body along +x
    prof = [(0.0, -L / 2 - hh)]
    pts = [(r, dz) for r, dz in zip([R * math.cos(math.pi / 2 * i / 7) for i in range(8)],
                                    [hh * math.sin(math.pi / 2 * i / 7) for i in range(8)])]
    for r, dz in reversed(pts[:-1]):
        prof.append((r, -L / 2 - dz))
    prof.append((R, -L / 2))
    prof.append((R, L / 2))
    for r, dz in pts[1:]:
        prof.append((r, L / 2 + dz))
    b.lathe((0, 0, z0), prof, "vessel", seg=32, axis="x")
    for sxs in (-0.3 * L, 0.3 * L):
        b.box((sxs, 0, (z0 - R * 0.55) / 2 + 0.0), (0.7, d * 0.78, z0 - R * 0.55 + 0.0), "concrete", bevel=0.06)
        b.box((sxs, 0, z0 - R * 0.55 + 0.05), (0.7, d * 0.55, 0.16), "steel", bevel=0.03)
    nozzle(b, (-0.38 * L, 0, z0 + R - 0.05), (0, 0, 1), 0.7, 0.18)
    nozzle(b, (0.0, 0, z0 + R - 0.05), (0, 0, 1), 0.55, 0.3)
    nozzle(b, (0.38 * L, 0, z0 + R - 0.05), (0, 0, 1), 0.7, 0.18)
    for f in (-0.15, 0.15):
        b.torus((f * L, 0, z0), R + 0.01, 0.04, "steel", seg=28, rseg=4)
    # offset the rod axes: torus default axis is z, so rotate to x
    # (rings above were created around z: replaced by rotated version)


def _rings_x(b, xs, z0, R):
    for x in xs:
        b.add(p_torus(R + 0.01, 0.04, 28, 4), "steel", T(x, 0, z0) @ RY(90))


def shape_column(b, sx, sy, h, elev, params):
    R = min(sx, sy) / 2
    hs = 2.0
    hh = R / 2
    b.cyl((0, 0, 0), R * 1.1, 0.15, "concrete", seg=32)
    b.add(p_tube(R * 0.86, R * 0.92, hs - 0.1, 32), "vessel", T(0, 0, 0.15))
    b.add(p_vessel(R, hs, h - hh, hh, 32), "vessel")
    nozzle(b, (0, 0, h + hh - 0.05), (0, 0, 1), 1.0, 0.25)
    z = hs + 5.0
    while z < h - 3.0:
        ring_platform(b, R, z, 1.2)
        nozzle(b, (R - 0.02, 0, z + 0.9) if False else (R - 0.02, 0, z - 1.4), (1, 0, 0), 0.6, 0.26)
        z += 6.0
    ladder(b, R + 0.45, 0.0, 0.3, h - 3.2, width=0.5)
    # overhead line down the opposite side
    xo = -R - 0.55
    b.rod((0, 0, h + hh + 0.5), (xo, 0, h + hh + 0.5), 0.28, "steel", seg=10)
    b.rod((xo, 0, h + hh + 0.5), (xo, 0, 2.5), 0.28, "steel", seg=10)
    # pipe guides
    zg = 3.0
    while zg < h:
        b.box((-R - 0.3, 0, zg), (0.7, 0.18, 0.12), "steel", 0.02)
        zg += 5.0


def shape_coldbox(b, sx, sy, h, elev, params):
    b.box((0, 0, 0.4), (sx + 0.8, sy + 0.8, 0.8), "concrete", 0.06)
    b.box((0, 0, 0.8 + (h - 0.8) / 2), (sx, sy, h - 0.8), "coldbox", bev(sx, sy))
    # vertical ribs on the four faces
    nrx = max(2, int(sx / 1.8))
    nry = max(2, int(sy / 1.8))
    for i in range(nrx):
        x = -sx / 2 + (i + 0.5) * sx / nrx
        for s in (-1, 1):
            b.box((x, s * (sy / 2 + 0.07), 0.8 + (h - 1.6) / 2), (0.5, 0.16, h - 1.6), "coldbox", 0.03)
    for j in range(nry):
        y = -sy / 2 + (j + 0.5) * sy / nry
        for s in (-1, 1):
            b.box((s * (sx / 2 + 0.07), y, 0.8 + (h - 1.6) / 2), (0.16, 0.5, h - 1.6), "coldbox", 0.03)
    for f in (0.22, 0.48, 0.74):
        b.box((0, 0, h * f), (sx + 0.34, sy + 0.34, 0.25), "steel", 0.04)
    # roof parapet and vent
    b.box((0, 0, h + 0.2), (sx + 0.3, sy + 0.3, 0.4), "steel", 0.05)
    nozzle(b, (sx * 0.2, 0, h + 0.3), (0, 0, 1), 1.8, 0.28)
    # pipe bundle on one face
    for k, dx in enumerate((-1.0, 0.0, 1.0)):
        b.rod((dx, -sy / 2 - 0.55, 1.2), (dx, -sy / 2 - 0.55, h * 0.78 - k * 2), 0.18, "steel", seg=8)
    b.box((0, -sy / 2 - 0.55, h * 0.78 + 0.4), (3.0, 0.5, 0.3), "steel", 0.03)


def shape_building(b, sx, sy, h, elev, params):
    b.box((0, 0, h / 2), (sx, sy, h), "wall", bev(sx, sy, h) * 1.2)
    b.box((0, 0, h + 0.15), (sx + 0.6, sy + 0.6, 0.3), "roof", 0.05)
    b.box((0, 0, h + 0.55), (sx + 0.1, sy + 0.1, 0.5), "wall", 0.04) if False else None
    nwin = max(2, int(sx / 6.0))
    zc = min(h * 0.6, 3.2)
    for i in range(nwin):
        x = -sx / 2 + (i + 0.5) * sx / nwin
        for s in (-1, 1):
            b.box((x, s * (sy / 2 + 0.02), zc), (1.8, 0.1, 1.2), "glass", 0.02)
    nwy = max(1, int(sy / 8.0))
    for j in range(nwy):
        y = -sy / 2 + (j + 0.5) * sy / nwy
        for s in (-1, 1):
            b.box((s * (sx / 2 + 0.02), y, zc), (0.1, 1.8, 1.2), "glass", 0.02)
    b.box((-sx * 0.3, -sy / 2 - 0.02, 1.1), (1.4, 0.1, 2.2), "steel", 0.03)
    # roof units
    b.box((sx * 0.22, 0, h + 0.3 + 0.7), (3.0, 2.2, 1.4), "machine", 0.08)
    b.cyl((-sx * 0.2, sy * 0.15, h + 0.3), 0.4, 1.4, "steel", seg=12)


def shape_reformer(b, sx, sy, h, elev, params):
    hp = 1.2
    hb = 0.74 * h
    b.box((0, 0, hp / 2), (sx + 0.6, sy + 0.6, hp), "concrete", 0.08)
    b.box((0, 0, hp + (hb - hp) / 2), (sx, sy, hb - hp), "reformer", bev(sx, sy) * 1.3)
    b.box((0, 0, hb + (h - hb) / 2), (sx * 0.74, sy * 0.72, h - hb), "reformer", bev(sx, sy))
    b.box((0, 0, h + 0.1), (sx * 0.78, sy * 0.76, 0.2), "steel", 0.04)
    b.box((sx * 0.25, 0, h + 0.8), (2.2, 2.2, 1.4), "machine", 0.08)
    # buttresses
    nb = max(3, int(sx / 4.0))
    for i in range(nb):
        x = -sx / 2 + (i + 0.5) * sx / nb
        for s in (-1, 1):
            b.box((x, s * (sy / 2 + 0.16), hp + (hb - hp) / 2), (0.4, 0.34, hb - hp), "steel", 0.03)
    for f in (0.33, 0.66):
        z = hp + (hb - hp) * f
        b.box((0, 0, z), (sx + 0.18, sy + 0.18, 0.3), "steel", 0.04)
    # burner rows on the long wall (y-)
    nbu = max(3, int(sx / 3.2))
    for row in range(3):
        z = hp + (hb - hp) * (0.18 + 0.27 * row)
        for i in range(nbu):
            x = -sx / 2 + (i + 0.5) * sx / nbu + 0.0
            b.add(p_cyl(0.32, 0.42, 14), "burner", T(x, -sy / 2 - 0.05, z) @ RX(90))
            b.add(p_cyl(0.18, 0.5, 10), "steel", T(x, -sy / 2 - 0.05, z) @ RX(90) @ S(1, 1, 1))
    # outlet header on the roof side
    b.rod((-sx * 0.35, sy * 0.2, hb + 0.9), (sx * 0.35, sy * 0.2, hb + 0.9), 0.25, "steel", seg=8)
    # stairs landing
    b.box((sx / 2 + 0.7, 0, 3.0), (1.4, 2.4, 0.12), "steel", 0.02)
    ladder(b, sx / 2 + 0.3, sy * 0.2, 0.3, hb, width=0.5)


def shape_stack(b, sx, sy, h, elev, params):
    D = min(sx, sy)
    r0, r1 = D / 2, D * 0.3
    b.cyl((0, 0, 0), r0 * 1.35, 0.7, "concrete", seg=40)
    b.add(p_lathe([(0, 0.7), (r0, 0.7), (r1, h), (0, h)], 40), "stack")
    # red and white bands near the top (sleeves a little thicker than the shaft)
    band = 0.055 * h
    z = h - 6 * band
    cols = ["red", "white", "red", "white", "red", "white"]

    def rad(zz):
        return r0 + (r1 - r0) * (zz - 0.7) / (h - 0.7)

    for c in cols:
        b.add(p_lathe([(0, z), (rad(z) + 0.03, z), (rad(z + band) + 0.03, z + band), (0, z + band)], 40), c)
        z += band
    b.add(p_tube(r1 * 0.78, r1 * 1.06, 0.3, 40), "steel", T(0, 0, h))
    ring_platform(b, rad(0.62 * h), 0.62 * h, 0.9, n_posts=10)
    b.rod((0, 0, h), (0, 0, h + 3.0), 0.05, "steel", seg=5)
    ladder(b, rad(0.3 * h) + 0.4 + 0.05, 0, 0.8, 0.62 * h, width=0.5) if False else None


def shape_duct(b, sx, sy, h, elev, params):
    b.box((0, 0, h / 2), (sx, sy, h), "reformer", bev(sx, sy, h))
    nfl = max(2, int(sx / 6.0))
    for i in range(nfl + 1):
        x = -sx / 2 + i * sx / nfl
        b.box((x, 0, h / 2), (0.18, sy + 0.3, h + 0.3), "steel", 0.03)
    # legs down to the ground (the object base is at `elevation`)
    nleg = max(2, int(sx / 8.0) + 1)
    for i in range(nleg):
        x = -sx / 2 + 0.6 + i * (sx - 1.2) / (nleg - 1)
        for s in (-1, 1):
            b.box((x, s * (sy / 2 - 0.3), -elev / 2), (0.35, 0.35, max(elev, 0.01)), "steel", 0.03)
        b.box((x, 0, -0.1), (0.3, sy, 0.3), "steel", 0.03)
    # access hatch
    b.box((sx * 0.2, 0, h + 0.1), (1.2, 1.2, 0.2), "steel", 0.03)


def flare_tip_layout(sx, sy, h):
    """Geometry of the v2 flare tip shared by the shape and the flame effect (local frame, z = 0 at the base):
    stack radius, platform height, pilot burners (x, y, z of the nozzle tip)."""
    d = min(sx, sy)
    rs = clampf(d * 0.28, 0.45, 1.1)
    hd = h - 6.0
    pilots = []
    for a in (30.0, 150.0, 270.0):
        r = 1.5 * rs
        pilots.append((r * math.cos(math.radians(a)), r * math.sin(math.radians(a)), h + 0.2))
    return {"rs": rs, "hd": hd, "pilots": pilots}


def shape_flare_v2(b, sx, sy, h, elev, params):
    """Derrick and stack seen from 20 to 35 m: lattice up to 6 m under the tip, caged ladder along one leg, top
    platform with handrail, windshield ring around a short tip cylinder, three pilot tubes."""
    lay = flare_tip_layout(sx, sy, h)
    rs, hd = lay["rs"], lay["hd"]
    r0 = clampf(0.8 * h * 0.1, 2.5, 7.0)
    r1 = 0.9
    ang = [math.radians(90), math.radians(210), math.radians(330)]
    nb = max(3, int(round(hd / 6.0)))
    zs = [hd * i / nb for i in range(nb + 1)]

    def rad(z):
        return r0 + (r1 - r0) * z / hd

    def pt(k, z):
        r = rad(z)
        return (r * math.cos(ang[k]), r * math.sin(ang[k]), z)

    for i in range(nb):
        mat = "red" if i % 2 == 0 else "white"
        for k in range(3):
            b.rod(pt(k, zs[i]), pt(k, zs[i + 1]), 0.2, mat, seg=8)
            k2 = (k + 1) % 3
            b.rod(pt(k, zs[i + 1]), pt(k2, zs[i + 1]), 0.12, mat, seg=6)
            b.rod(pt(k, zs[i]), pt(k2, zs[i + 1]), 0.1, mat, seg=6)
    for k in range(3):
        x, y, _ = pt(k, 0)
        b.box((x, y, 0.4), (1.6, 1.6, 0.8), "concrete", 0.06)
    # caged ladder along the leg k = 1: rails and rungs parallel to the leg, hoops every few metres
    k = 1
    out = (math.cos(ang[k]), math.sin(ang[k]))
    tang = (-math.sin(ang[k]), math.cos(ang[k]))

    def lad(z, s):
        r = rad(z) + 0.45
        return (r * out[0] + s * 0.26 * tang[0], r * out[1] + s * 0.26 * tang[1], z)

    z_top = hd - 0.1
    for s_ in (-1, 1):
        b.rod(lad(0.8, s_), lad(z_top, s_), 0.04, "yellow", seg=5)
    z = 1.2
    while z < z_top:
        b.rod(lad(z, -1), lad(z, 1), 0.022, "yellow", seg=4)
        z += 0.5
    z = 3.0
    while z < z_top - 1.0:
        c = lad(z, 0)
        b.add(p_torus(0.5, 0.025, 14, 4), "yellow", T(c[0], c[1], c[2]))
        z += 2.4
    # stack: tapered shaft, short tip cylinder with a rim, windshield ring, pilot tubes
    b.add(p_lathe([(0, 0.8), (rs, 0.8), (rs * 0.9, h - 2.0), (0, h - 2.0)], 24), "steel")
    b.add(p_lathe([(rs * 0.9, h - 2.0), (rs * 1.2, h - 1.5), (rs * 1.2, h - 0.35), (rs * 1.0, h - 0.35)], 24), "burner")
    b.add(p_tube(rs * 0.92, rs * 1.22, 0.3, 24), "burner", T(0, 0, h - 0.3))
    b.add(p_lathe([(rs * 1.2, h - 1.6), (rs * 1.85, h - 1.15), (rs * 1.85, h - 0.55), (rs * 2.15, h - 0.25),
                   (rs * 2.15, h - 0.2), (rs * 1.78, h - 0.5), (rs * 1.78, h - 1.1)], 28), "steel")
    for (px, py, pz) in lay["pilots"]:
        b.rod((px, py, hd + 0.9), (px, py, pz - 0.25), 0.05, "steel", seg=6)
        b.rod((px, py, pz - 0.3), (px, py, pz), 0.09, "burner", seg=8)
    # top platform with handrail, spokes from the derrick top to the stack
    ring_platform(b, rs + 0.1, hd - 0.1, 1.4, n_posts=12)
    for k in range(3):
        x, y, z = pt(k, hd)
        b.rod((x, y, z), (rs * 0.9 * math.cos(ang[k]), rs * 0.9 * math.sin(ang[k]), z + 0.6), 0.1, "steel", seg=6)
    # an intermediate service platform, two thirds up
    ring_platform(b, rs + 0.1, hd * 0.66, 0.9, n_posts=8)


def shape_flare(b, sx, sy, h, elev, params):
    if CUT == "v2":
        return shape_flare_v2(b, sx, sy, h, elev, params)
    d = min(sx, sy)
    hd = 0.8 * h
    r0 = clampf(hd * 0.1, 2.5, 7.0)
    r1 = 0.9
    ang = [math.radians(90), math.radians(210), math.radians(330)]
    bay = 6.0
    nb = max(3, int(round(hd / bay)))
    zs = [hd * i / nb for i in range(nb + 1)]

    def pt(k, z):
        r = r0 + (r1 - r0) * z / hd
        return (r * math.cos(ang[k]), r * math.sin(ang[k]), z)

    for i in range(nb):
        mat = "red" if i % 2 == 0 else "white"
        for k in range(3):
            b.rod(pt(k, zs[i]), pt(k, zs[i + 1]), 0.2, mat, seg=6)
            k2 = (k + 1) % 3
            b.rod(pt(k, zs[i + 1]), pt(k2, zs[i + 1]), 0.12, mat, seg=5)
            b.rod(pt(k, zs[i]), pt(k2, zs[i + 1]), 0.1, mat, seg=5)
    for k in range(3):
        x, y, _ = pt(k, 0)
        b.box((x, y, 0.4), (1.6, 1.6, 0.8), "concrete", 0.06)
    # stack inside
    rs = clampf(d * 0.28, 0.45, 1.1)
    b.add(p_lathe([(0, 0.8), (rs, 0.8), (rs * 0.9, h - 0.8), (0, h - 0.8)], 20), "steel")
    b.add(p_lathe([(rs * 0.7, h - 0.8), (rs * 1.18, h - 0.8), (rs * 1.18, h), (rs * 0.7, h)], 20), "burner")
    # top platform of the derrick
    ring_platform(b, rs + 0.1, hd - 0.1, 0.9, n_posts=8)
    # support spokes from derrick top to the stack
    for k in range(3):
        x, y, z = pt(k, hd)
        b.rod((x, y, z), (rs * 0.9 * math.cos(ang[k]), rs * 0.9 * math.sin(ang[k]), z + 0.6), 0.1, "steel", seg=5)


def shape_cooling_tower(b, sx, sy, h, elev, params):
    n = int(params.get("cells", 4)) if params else 4
    n = max(1, n)
    cw = sx / n
    b.box((0, 0, 0.5), (sx + 0.6, sy + 0.6, 1.0), "concrete", 0.06)
    for i in range(n):
        xc = -sx / 2 + (i + 0.5) * cw
        b.box((xc, 0, 1.0 + (h - 1.0) / 2), (cw - 0.35, sy, h - 1.0), "tower", bev(cw, sy) * 1.2)
        # louvres on the two long faces
        z = 2.0
        while z < h - 3.0:
            for s in (-1, 1):
                b.box((xc, s * (sy / 2 + 0.05), z), (cw - 1.6, 0.14, 0.32), "fan", 0.03)
            z += 1.1
        # fan stack
        rs = cw * 0.34
        b.add(p_lathe([(rs * 0.9, h), (rs * 1.0, h), (rs * 0.88, h + 0.35 + 3.0), (rs * 0.86, h + 3.35)], 32)
              if False else p_lathe([(0, h), (rs, h), (rs * 0.9, h + 3.0), (rs * 0.9 - 0.15, h + 3.0), (rs * 0.9 - 0.15, h)], 32), "fan")
        b.add(p_tube(rs * 0.9 - 0.15, rs * 1.0, 0.25, 32), "steel", T(xc, 0, h + 3.0)) if False else None
    b.box((0, 0, h + 0.1), (sx - 0.2, sy - 0.2, 0.2), "steel", 0.03) if False else None
    # deck edge rail
    b.box((0, sy / 2 - 0.05, h + 0.55), (sx, 0.1, 0.06), "yellow", 0.01)
    b.box((0, -sy / 2 + 0.05, h + 0.55), (sx, 0.1, 0.06), "yellow", 0.01)


def shape_compressor(b, sx, sy, h, elev, params):
    b.box((0, 0, 0.25), (sx, sy, 0.5), "machine", 0.05)
    # machines under the shelter
    zc = 1.6
    b.cyl((-sx * 0.28, 0, zc), min(sy * 0.34, 1.4), sx * 0.26, "machine", seg=24, axis="x") if False else None
    b.add(p_cyl(min(sy * 0.34, 1.4), sx * 0.26, 28), "machine", T(-sx * 0.40, 0, zc) @ RY(90))
    b.add(p_cyl(min(sy * 0.3, 1.2), sx * 0.24, 28), "motor", T(sx * 0.12, 0, zc) @ RY(90))
    b.box((-sx * 0.05, 0, zc), (sx * 0.1, sy * 0.45, sy * 0.45), "steel", 0.06)
    b.rod((-sx * 0.14, 0, zc), (sx * 0.12, 0, zc), 0.12, "steel", seg=8)
    b.box((sx * 0.38, 0, 0.9), (sx * 0.1, sy * 0.4, 0.8), "machine", 0.05)
    # shelter columns and roof
    nc = max(2, int(sx / 8.0) + 1)
    for i in range(nc):
        x = -sx / 2 + 0.3 + i * (sx - 0.6) / (nc - 1)
        for s in (-1, 1):
            b.box((x, s * (sy / 2 - 0.3), 0.5 + (h - 0.8) / 2), (0.3, 0.3, h - 0.8), "steel", 0.03)
    b.box((0, 0, h - 0.15), (sx + 1.2, sy + 1.2, 0.3), "shelter", 0.04)
    b.box((0, 0, h - 0.35), (sx + 0.4, 0.3, 0.3), "steel", 0.02) if False else None
    # exhaust and inlet stubs through the roof
    b.rod((-sx * 0.4, 0, zc + 0.8), (-sx * 0.4, 0, h + 1.5), 0.25, "steel", seg=10)
    b.rod((sx * 0.38, 0, 1.2), (sx * 0.38, 0, h + 0.8), 0.18, "steel", seg=8)


def shape_heat_exchanger(b, sx, sy, h, elev, params):
    L, d = sx, sy
    R = d / 2
    z0 = 0.55 + R
    b.cyl((-L * 0.0, 0, z0), R * 0.86, L * 0.78, "vessel", seg=28, axis="x") if False else None
    b.add(p_cyl(R * 0.86, L * 0.74, 28), "vessel", T(-L * 0.24, 0, z0) @ RY(90))
    b.add(p_lathe([(0, 0), (R, 0), (R, L * 0.2), (R * 0.9, L * 0.26), (0, L * 0.26 + R * 0.25)], 28), "vessel",
          T(-L * 0.5, 0, z0) @ RY(-90) @ T(0, 0, -L * 0.0) if False else T(L * 0.5, 0, z0) @ RY(-90) @ T(0, 0, 0))
    # flanges
    for x in (L * 0.25, -L * 0.25):
        b.add(p_cyl(R * 1.0, 0.18, 28), "steel", T(x, 0, z0) @ RY(90))
    for x in (-0.3 * L, 0.2 * L):
        b.box((x, 0, (z0 - R * 0.55) / 2), (0.55, d * 0.7, z0 - R * 0.55), "concrete", 0.05)
    nozzle(b, (-0.38 * L, 0, z0 + R * 0.8), (0, 0, 1), 0.5, 0.14)
    nozzle(b, (0.05 * L, 0, z0 + R * 0.8), (0, 0, 1), 0.45, 0.14)
    nozzle(b, (0.4 * L, 0, z0 + R * 0.8), (0, 0, 1), 0.4, 0.14)


def shape_pump(b, sx, sy, h, elev, params):
    b.box((0, 0, 0.08), (sx, sy, 0.16), "steel", 0.02)
    rm = sy * 0.26
    b.add(p_cyl(rm, sx * 0.4, 18), "motor", T(sx * 0.0, 0, 0.16 + rm) @ RY(90))
    rp = sy * 0.3
    b.add(p_cyl(rp, sy * 0.4, 18), "machine", T(-sx * 0.38, -sy * 0.2, 0.16 + rp) @ RX(-90))
    b.rod((-sx * 0.38, 0, 0.16 + rp), (-sx * 0.38, 0, 1.3), 0.06, "steel", seg=6)
    b.rod((-sx * 0.38, sy * 0.15, 0.16 + rp), (-sx * 0.2, sy * 0.4, 0.16 + rp), 0.05, "steel", seg=6)


def shape_fired_heater(b, sx, sy, h, elev, params):
    R = min(sx, sy) / 2
    hl = 1.6
    hb = 0.76 * h
    for k in range(4):
        a = math.pi / 2 * k + math.pi / 4
        b.box((R * 0.85 * math.cos(a), R * 0.85 * math.sin(a), hl / 2), (0.3, 0.3, hl), "steel", 0.03)
    b.add(p_lathe([(0, hl), (R, hl), (R, hb), (R * 0.4, hb + R * 0.9), (0, hb + R * 0.9)], 32), "reformer")
    rs = R * 0.38
    b.add(p_lathe([(0, hb + R * 0.7), (rs, hb + R * 0.7), (rs * 0.9, h), (0, h)], 24), "stack")
    b.add(p_tube(rs * 0.8, rs * 1.05, 0.2, 24), "steel", T(0, 0, h))
    for k in range(6):
        a = 2 * math.pi * k / 6
        b.add(p_cyl(0.22, 0.4, 10), "burner", T(R * math.cos(a), R * math.sin(a), hl + 0.7) @ RZ(math.degrees(a)) @ RY(90))
    for f in (0.35, 0.6):
        b.torus((0, 0, hl + (hb - hl) * f), R + 0.02, 0.06, "steel", seg=32, rseg=4)
    ring_platform(b, R, hl + (hb - hl) * 0.55, 0.9, n_posts=10)
    ladder(b, R + 0.4, 0, 0.3, hl + (hb - hl) * 0.55 + 1.1, width=0.5)


def shape_vaporiser(b, sx, sy, h, elev, params):
    b.box((0, 0, 0.15), (sx + 0.8, sy + 0.8, 0.3), "concrete", 0.05)
    nx = max(2, int(sx / 1.5))
    ny = max(1, int(sy / 2.0))
    ro = min(0.62, 0.42 * sx / nx)
    for j in range(ny):
        y = -sy / 2 + (j + 0.5) * sy / ny
        for i in range(nx):
            x = -sx / 2 + (i + 0.5) * sx / nx
            b.add(p_star(8, ro, ro * 0.42, h - 0.9), "alu", T(x, y, 0.5))
        b.rod((-sx / 2 + 0.2, y, 0.55), (sx / 2 - 0.2, y, 0.55), 0.14, "steel", seg=8)
        b.rod((-sx / 2 + 0.2, y, h - 0.35), (sx / 2 - 0.2, y, h - 0.35), 0.12, "steel", seg=8)
    b.rod((-sx / 2 + 0.2, -sy / 2, 0.55), (-sx / 2 + 0.2, sy / 2, 0.55), 0.18, "steel", seg=8) if ny > 1 else None
    # steel frame
    for x in (-sx / 2 - 0.1, sx / 2 + 0.1):
        for y in (-sy / 2 - 0.1, sy / 2 + 0.1):
            b.box((x, y, h / 2), (0.16, 0.16, h), "steel", 0.02)


def shape_structure(b, sx, sy, h, elev, params):
    floors = max(1, int(params.get("floors", 3))) if params else 3
    nx = max(1, int(round(sx / 6.0)))
    ny = max(1, int(round(sy / 6.0)))
    xs = [-sx / 2 + i * sx / nx for i in range(nx + 1)]
    ys = [-sy / 2 + j * sy / ny for j in range(ny + 1)]
    fh = h / floors
    for x in xs:
        for y in ys:
            b.box((x, y, h / 2), (0.4, 0.4, h), "steel", 0.03)
    for f in range(1, floors + 1):
        z = f * fh
        for y in ys:
            b.box((0, y, z - 0.2), (sx, 0.25, 0.4), "steel", 0.02)
        for x in xs:
            b.box((x, 0, z - 0.2), (0.25, sy, 0.4), "steel", 0.02)
        n_sec = max(2, int(sx / 3.0))
        for i in range(n_sec):
            x = -sx / 2 + (i + 0.5) * sx / n_sec
            b.box((x, 0, z - 0.1), (0.2, sy, 0.3), "steel", 0.02)
        b.box((0, 0, z - 0.02), (sx, sy, 0.06), "grating", 0.0)
    for f in range(1, floors + 1):
        z0, z1 = (f - 1) * fh, f * fh
        # braces on the two long faces
        for j in (0, len(ys) - 1):
            for i in range(0, nx, 2):
                b.rod((xs[i], ys[j], z0), (xs[i + 1], ys[j], z1), 0.08, "steel", seg=5)
    # rails around the top floor and the middle floor
    for fz in {h, h - fh}:
        pts = [(-sx / 2, -sy / 2), (sx / 2, -sy / 2), (sx / 2, sy / 2), (-sx / 2, sy / 2), (-sx / 2, -sy / 2)]
        for p, q in zip(pts[:-1], pts[1:]):
            b.rod((p[0], p[1], fz + 1.1), (q[0], q[1], fz + 1.1), 0.045, "yellow", seg=4)
            b.rod((p[0], p[1], fz + 0.55), (q[0], q[1], fz + 0.55), 0.03, "yellow", seg=4)
            n = max(1, int(math.hypot(q[0] - p[0], q[1] - p[1]) / 2.0))
            for k in range(n):
                f = k / n
                b.rod((p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f, fz),
                      (p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f, fz + 1.1), 0.04, "yellow", seg=4)
    ladder(b, sx / 2 + 0.4, 0.0, 0.0, h, width=0.5)
    # a few vessels and boxes of the process on the upper floor
    b.box((-sx * 0.2, 0, h + 1.0), (sx * 0.28, sy * 0.4, 2.0), "machine", 0.1)


def shape_generic(b, sx, sy, h, elev, params):
    b.box((0, 0, h / 2), (sx, sy, h), "vessel", clampf(0.1 * min(sx, sy, h), 0.05, 0.4))


SHAPES = {
    "vessel_v": shape_vessel_v, "vessel_h": shape_vessel_h, "column": shape_column,
    "coldbox": shape_coldbox, "building": shape_building, "reformer": shape_reformer,
    "stack": shape_stack, "duct": shape_duct, "flare": shape_flare,
    "cooling_tower": shape_cooling_tower, "compressor": shape_compressor,
    "heat_exchanger": shape_heat_exchanger, "pump": shape_pump, "fired_heater": shape_fired_heater,
    "vaporiser": shape_vaporiser, "structure": shape_structure, "generic": shape_generic,
}


def build_shape(shape, size, elevation=0.0, params=None):
    """Return an MB with the geometry of `shape` for `size` = [sx, sy, h]."""
    b = MB()
    fn = SHAPES.get(shape, shape_generic)
    fn(b, float(size[0]), float(size[1]), float(size[2]), float(elevation), params or {})
    return b
