#!/usr/bin/env python3
"""Layout builder for the INVISTA gas plant model.

Reads  data/invista/graph.json and data/invista/plot_measures.json (pixel measurements read by hand
on the Uhde plot plan), fits the pixel to world affine map, converts everything to metres in the
contract frame, routes the pipes along the pipe rack, runs the checks and writes
data/invista/layout.json. Also writes two review images in out/ (plan overlay and top view).

Deterministic: no randomness, fixed iteration orders. Usage: python3 scripts/layout.py
"""
import json
import math
import os
import re
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GRAPH = os.path.join(ROOT, "data/invista/graph.json")
SCENARIO_DEFAULT = os.path.join(ROOT, "data/invista/scenario.json")
MEAS = os.path.join(ROOT, "data/invista/plot_measures.json")
OUT_LAYOUT = os.path.join(ROOT, "data/invista/layout.json")
PLAN = os.path.join(ROOT, "data/invista/drawings/plot_plan_p24.png")
OUT_DIR = os.path.join(ROOT, "out")
FONT = os.path.join(ROOT, "assets/fonts/Inter-Medium.ttf")

FT = 0.3048
ID_RE = re.compile(r"^[A-Z0-9_]+$")
LOCAL_STREAMS = {"air_to_asu", "air_to_iapa", "river_water"}   # short runs inside one area, no rack
SKIP_STREAMS = {"power_in"}
ANCHOR_GAP = 1.2          # m between an object face and its pipe attachment
LANE_STEP = 0.5           # candidate lane spacing across the rack width, m
CLEARANCE = 0.3           # minimal free gap between two pipes (lane spacing >= diameter + 0.3 m), m
OBJ_MARGIN = 0.25         # minimal free gap between a pipe and an equipment, m
Z_LOCAL = 4.0             # level of the short local runs, m
LEVELS_PREF_COST = 0.4    # small cost per rack level index (prefers low levels)

# pipe sizing (contract 4b): d = sqrt(4 Q / (pi v)), Q = design mass flow / density,
# v = 20 m/s gas, 30 m/s steam, 2 m/s liquid; clamped to [0.1, 1.2] m, then rounded to the nearest usual DN
VELOCITY = {"gas": 20.0, "steam": 30.0, "liquid": 2.0}
D_MIN, D_MAX = 0.1, 1.2
DN_MM = [100, 125, 150, 200, 250, 300, 350, 400, 450, 500, 600, 700, 800, 900, 1000, 1200]
NETWORKS = {"h2": ["h2_export", "h2_to_syngas_comp", "h2_spillback", "h2_to_flare"],
            "n2": ["n2_to_syngas_comp", "n2_backup"]}


def pipe_diameter(stream, sc):
    """Returns (raw diameter, rounded DN diameter) in metres."""
    v = VELOCITY["steam"] if stream["fluid"] == "steam" else VELOCITY[sc["phase"]]
    q = sc["design_mass_flow_t_h"] / 3.6 / sc["density_kg_m3"]
    raw = math.sqrt(4 * q / (math.pi * v))
    raw = min(max(raw, D_MIN), D_MAX)
    dn = min(DN_MM, key=lambda x: abs(x - raw * 1000))
    return raw, dn / 1000.0


# fluid colours of spec/art_direction.md (used for the review images)
FLUID_COLOR = {"air": "#9CCBEA", "o2": "#4DB6B0", "n2": "#2F6BD8", "natural_gas": "#D4A12A", "fuel_gas": "#B9783A",
               "syngas": "#D9967A", "h2": "#D8382E", "nh3_syngas": "#C25FB3", "nh3": "#8A4FD0",
               "steam": "#9AA0A6", "water": "#4FA36A"}

# face of the primary object where pipes attach, when it is not the face looking at the rack
FACE_OVERRIDE = {"IA_PA": "north", "COOLING_WATER": "west"}
ATTACH_Z = {"ASU": 8.0, "SUBSTATION": 3.0, "COOLING_WATER": Z_LOCAL}

REPORT = []


def log(msg):
    print(msg)
    REPORT.append(msg)


# ----------------------------------------------------------------------------------------- affine
class Affine:
    """x = a*u + b*v + c ; y = d*u + e*v + f"""

    def __init__(self, m):
        self.m = np.asarray(m, float)             # 2 x 3
        lin = self.m[:, :2]
        self.inv_lin = np.linalg.inv(lin)

    def px_to_world(self, p):
        return self.m @ np.array([p[0], p[1], 1.0])

    def world_to_px(self, q):
        return self.inv_lin @ (np.asarray(q[:2], float) - self.m[:, 2])

    def lin(self, vec):
        return self.m[:, :2] @ np.asarray(vec, float)

    @property
    def scale(self):
        sx = float(np.hypot(self.m[0, 0], self.m[1, 0]))
        sy = float(np.hypot(self.m[0, 1], self.m[1, 1]))
        return sx, sy

    @property
    def mean_scale(self):
        return math.sqrt(abs(np.linalg.det(self.m[:, :2])))


def fit_affine(pix, world):
    a = np.array([[u, v, 1.0] for u, v in pix])
    w = np.array(world)
    sol = np.linalg.lstsq(a, w, rcond=None)[0]       # 3 x 2
    return Affine(sol.T), np.hypot(*(a @ sol - w).T)


def calibrate(graph, meas):
    ref = graph["plot_reference"]["points"]
    names, pix, world = ["PLANT DATUM POINT"], [meas["datum_px"]], [(0.0, 0.0)]
    for p in ref:
        names.append(p["tag"])
        pix.append(meas["reference_px"][p["tag"]])
        world.append((-FT * p["westing"], FT * p["northing"]))
    aff, res = fit_affine(pix, world)
    log("== Affine fit (6 points, least squares)")
    for n, r in zip(names, res):
        log(f"   residual {n:<18s} {r:5.2f} m")
    log(f"   largest residual: {res.max():.2f} m, rms {math.sqrt((res**2).mean()):.2f} m")
    # leave one out: a point whose removal makes its own error jump is an outlier
    outliers = []
    for i, n in enumerate(names):
        keep = [j for j in range(len(names)) if j != i]
        a2, _ = fit_affine([pix[j] for j in keep], [world[j] for j in keep])
        err = float(np.hypot(*(a2.px_to_world(pix[i]) - np.array(world[i]))))
        flag = err > 3.0
        if flag:
            outliers.append((n, err))
        log(f"   leave-one-out error {n:<18s} {err:5.2f} m{'   <-- OUTLIER' if flag else ''}")
    for n, err in outliers:
        log(f"   WARNING: {n} looks inconsistent with the other points ({err:.1f} m when left out): "
            f"check its coordinates in the table against the symbol on the drawing")
    sx, sy = aff.scale
    ang = math.degrees(math.atan2(aff.m[1, 0], aff.m[0, 0]))
    log(f"   scale {sx:.4f} / {sy:.4f} m per px (x / y), rotation of the map {ang:.2f} deg")
    bar = meas["scale_bar_px"]
    bar_scale = bar["length_m"] / math.hypot(bar["to_px"][0] - bar["from_px"][0], bar["to_px"][1] - bar["from_px"][1])
    log(f"   scale bar of the drawing: {bar_scale:.4f} m per px ({100 * (aff.mean_scale / bar_scale - 1):+.1f} % vs the fit)")
    return aff, float(res.max()), [o[0] for o in outliers]


def true_north_deg(meas):
    def clockwise_from_up(seg):
        (x0, y0), (x1, y1) = seg
        return math.degrees(math.atan2(x1 - x0, -(y1 - y0)))
    t = meas["true_north"]
    return clockwise_from_up(t["true_north_arrow_px"]) - clockwise_from_up(t["plant_north_arrow_px"])


# ----------------------------------------------------------------------------------- shapes to world
def rect_corners_px(c, s, rot):
    t = math.radians(rot)
    ex = np.array([math.cos(t), -math.sin(t)])
    ey = np.array([-math.sin(t), -math.cos(t)])
    c = np.array(c, float)
    return [c + sx * s[0] / 2 * ex + sy * s[1] / 2 * ey for sx, sy in [(-1, -1), (1, -1), (1, 1), (-1, 1)]], ex, ey


def convert_object(o, aff):
    fp = o["footprint_px"]
    shape = o["shape"]
    ms = aff.mean_scale
    if fp["type"] == "circle":
        cx, cy = aff.px_to_world(fp["center"])
        d = fp["diameter"] * ms
        size = [d, d, o["height_m"]]
        rot = 0.0
        outline = None
    else:
        _, ex, ey = rect_corners_px(fp["center"], fp["size"], fp["rotation_deg"])
        cx, cy = aff.px_to_world(fp["center"])
        vx = aff.lin(ex * fp["size"][0])
        vy = aff.lin(ey * fp["size"][1])
        length, width = float(np.hypot(*vx)), float(np.hypot(*vy))
        rot = math.degrees(math.atan2(vx[1], vx[0]))
        if shape == "pump":
            length, width = max(length, 1.4), max(width, 1.4)
        h = width if o["height_m"] == "from_width" else o["height_m"]
        size = [length, width, h]
    if o["height_m"] == "from_width" and fp["type"] == "circle":
        size[2] = size[0]
    rot = rot % 180.0 if fp["type"] == "rect" else 0.0
    return cx, cy, size, rot


def footprint_aabb(obj):
    """Axis aligned world bounding box of an object footprint, as (xmin, xmax, ymin, ymax)."""
    cx, cy = obj["center"]
    sx, sy = obj["size"][0], obj["size"][1]
    if obj["_circle"]:
        r = sx / 2
        return cx - r, cx + r, cy - r, cy + r
    t = math.radians(obj["rotation_deg"])
    hx = abs(math.cos(t)) * sx / 2 + abs(math.sin(t)) * sy / 2
    hy = abs(math.sin(t)) * sx / 2 + abs(math.cos(t)) * sy / 2
    return cx - hx, cx + hx, cy - hy, cy + hy


# ------------------------------------------------------------------------------------------- routing
def seg_axis(p, q):
    d = np.abs(np.asarray(q, float) - np.asarray(p, float))
    n = int((d > 1e-6).sum())
    return int(np.argmax(d)) if n == 1 else (-1 if n == 0 else -2)


def simplify(points):
    out = []
    for p in points:
        p = [round(float(v), 3) for v in p]
        if out and max(abs(p[i] - out[-1][i]) for i in range(3)) < 1e-6:
            continue
        out.append(p)
    changed = True
    while changed:
        changed = False
        for i in range(1, len(out) - 1):
            a, b, c = np.array(out[i - 1]), np.array(out[i]), np.array(out[i + 1])
            if np.linalg.norm(np.cross(b - a, c - b)) < 1e-9 and np.dot(b - a, c - b) > 0:
                del out[i]
                changed = True
                break
    return out


def seg_boxes(points, radius):
    pts = np.asarray(points, float)
    lo = np.minimum(pts[:-1], pts[1:])
    hi = np.maximum(pts[:-1], pts[1:])
    return lo, hi, np.full(len(lo), radius)


def box_dist(lo1, hi1, lo2, hi2):
    """Distance between axis aligned boxes, broadcast on the leading dimensions (..., 3)."""
    gap = np.maximum(0.0, np.maximum(lo1 - hi2, lo2 - hi1))
    return np.sqrt((gap ** 2).sum(-1))


class Router:
    def __init__(self, objects, levels, rack_y, lane_halfwidth, bl_halfwidth):
        self.levels = levels
        self.lane_half = lane_halfwidth
        self.rack_y = rack_y
        self.lane_offsets = [round(o, 3) for o in np.arange(-lane_halfwidth, lane_halfwidth + 1e-9, LANE_STEP)]
        self.bl_halfwidth = bl_halfwidth
        # obstacle boxes
        self.obj_ids = [o["id"] for o in objects]
        self.obj_nodes = [o["node"] for o in objects]
        lo, hi = [], []
        for o in objects:
            x0, x1, y0, y1 = footprint_aabb(o)
            z0 = o["elevation"]
            lo.append([x0, y0, z0])
            hi.append([x1, y1, z0 + o["size"][2]])
        self.obj_lo, self.obj_hi = np.array(lo), np.array(hi)
        self.routes = {}                 # stream id -> dict(points, diameter, src, dst)

    def exclusion_mask(self, ignore_objects, ignore_nodes):
        return np.array([(i in ignore_objects) or (n in ignore_nodes and n is not None)
                         for i, n in zip(self.obj_ids, self.obj_nodes)])

    def evaluate(self, points, diameter, excl, skip_stream):
        lo, hi, r = seg_boxes(points, diameter / 2)
        # equipment hits
        d = box_dist(lo[None, :, :], hi[None, :, :], self.obj_lo[:, None, :], self.obj_hi[:, None, :])
        hit_obj = ((d < (r[None, :] + OBJ_MARGIN)) & (~excl)[:, None]).sum()
        # pipe hits
        hit_pipe = 0
        for sid, rt in self.routes.items():
            if sid == skip_stream:
                continue
            plo, phi, pr = rt["boxes"]
            dd = box_dist(lo[:, None, :], hi[:, None, :], plo[None, :, :], phi[None, :, :])
            hit_pipe += int((dd < (r[:, None] + pr[None, :] + CLEARANCE)).sum())
        length = float(np.abs(np.diff(np.asarray(points, float), axis=0)).sum())
        return int(hit_obj), hit_pipe, length

    def feeder_levels(self):
        lv = list(self.levels)
        mids = [(a + b) / 2 for a, b in zip(lv[:-1], lv[1:])]
        return sorted(set(lv + mids + [lv[0] - 1.5, lv[-1] + 1.5]))

    def build(self, pa, pb, z_lane, lane_y, zfa, zfb):
        """Riser, feeder along y at its own level, jog to the lane level, run along the rack, and back."""
        pts = [pa,
               [pa[0], pa[1], zfa],
               [pa[0], lane_y, zfa],
               [pa[0], lane_y, z_lane],
               [pb[0], lane_y, z_lane],
               [pb[0], lane_y, zfb],
               [pb[0], pb[1], zfb],
               pb]
        return simplify(pts)

    def route_rack(self, sid, pa, pb, diameter, excl, via_bl):
        """Best (lane level, lane offset, feeder levels) candidate for one stream; returns points."""
        best = None
        fz = self.feeder_levels()
        for stage in (0, 1):
            for li, z in enumerate(self.levels):
                for off in self.lane_offsets:
                    if abs(off) + diameter / 2 > self.lane_half - 0.1:      # the pipe must stay inside the rack width
                        continue
                    lane_y = self.rack_y + off
                    if stage == 0:
                        combos = [(f, f) for f in fz]
                    else:
                        combos = [(f, g) for f in fz for g in fz if f != g]
                    for zfa, zfb in combos:
                        pts = self.build(pa, pb, z, lane_y, zfa, zfb)
                        ho, hp, length = self.evaluate(pts, diameter, excl, sid)
                        jogs = (zfa != z) + (zfb != z) + (zfa != zfb)
                        cost = (1e6 * ho + 1e4 * hp + length + LEVELS_PREF_COST * li + 0.05 * abs(off)
                                + 3.0 * jogs)
                        if best is None or cost < best[0] - 1e-9:
                            best = (cost, pts, ho, hp)
            if best[2] == 0 and best[3] == 0:
                break
        return best

    def route_local(self, sid, pa, pb, diameter, excl):
        best = None
        pb = list(pb)
        if abs(pb[1] - pa[1]) < 0.6:      # avoid a useless jog between nearly aligned ends
            pb[1] = pa[1]
        if abs(pb[0] - pa[0]) < 0.6:
            pb[0] = pa[0]
        for first in ("x", "y"):
            if first == "x":
                mid = [pb[0], pa[1], Z_LOCAL]
            else:
                mid = [pa[0], pb[1], Z_LOCAL]
            pts = simplify([pa, [pa[0], pa[1], Z_LOCAL], mid, [pb[0], pb[1], Z_LOCAL], pb])
            ho, hp, length = self.evaluate(pts, diameter, excl, sid)
            cost = 1e6 * ho + 1e4 * hp + length
            if best is None or cost < best[0] - 1e-9:
                best = (cost, pts, ho, hp)
        return best

    def commit(self, sid, pts, diameter):
        self.routes[sid] = {"points": pts, "diameter": diameter, "boxes": seg_boxes(pts, diameter / 2)}


def slot_offsets(diameters, gap=0.4):
    """Offsets of side by side pipes (largest in the middle, then alternately right and left)."""
    order = sorted(range(len(diameters)), key=lambda i: (-diameters[i], i))
    offs = [0.0] * len(diameters)
    edge = {1: None, -1: None}           # (position, diameter) of the outermost pipe of each side
    for rank, i in enumerate(order):
        if rank == 0:
            offs[i] = 0.0
            edge = {1: (0.0, diameters[i]), -1: (0.0, diameters[i])}
            continue
        side = 1 if rank % 2 == 1 else -1
        pos, dia = edge[side]
        pos = pos + side * ((dia + diameters[i]) / 2 + gap)
        offs[i] = pos
        edge[side] = (pos, diameters[i])
    return offs


# ------------------------------------------------------------------------------------------- main
def main():
    scenario_path = sys.argv[1] if len(sys.argv) > 1 else SCENARIO_DEFAULT
    graph = json.load(open(GRAPH))
    meas = json.load(open(MEAS))
    scenario = json.load(open(scenario_path))
    diameters = {}
    log(f"== Pipe sizing from {os.path.relpath(scenario_path, ROOT)}")
    for st in graph["streams"]:
        if st["id"] in SKIP_STREAMS:
            continue
        raw, dn = pipe_diameter(st, scenario["streams"][st["id"]])
        diameters[st["id"]] = dn
        log(f"   {st['id']:<22s} raw {raw:5.3f} m -> DN{int(dn * 1000)}")
    aff, residual, outliers = calibrate(graph, meas)
    tn = true_north_deg(meas)
    log(f"== True north: {tn:.1f} deg clockwise from plant north (arrows of the drawing)")

    # --------------------------------------------------------------------------- objects
    objects = []
    for o in meas["objects"]:
        cx, cy, size, rot = convert_object(o, aff)
        objects.append({
            "id": o["id"], "node": o["node"], "tag": o["tag"], "label_fr": o["label_fr"], "shape": o["shape"],
            "center": [round(cx, 2), round(cy, 2)], "size": [round(v, 2) for v in size],
            "rotation_deg": round(rot, 1), "elevation": float(o["elevation_m"]),
            "evidence": o["evidence"], "label_priority": o["label_priority"], "params": o["params"],
            "_circle": o["footprint_px"]["type"] == "circle",
        })
    by_id = {o["id"]: o for o in objects}

    # --------------------------------------------------------------------------- site
    ms = aff.mean_scale

    def wpoly(pl):
        return [[round(float(v), 2) for v in aff.px_to_world(p)] for p in pl]

    roads = [{"id": r["id"], "polyline": wpoly(r["polyline_px"]), "width": round(r["width_px"] * ms, 1), "name": r["name"]}
             for r in meas["roads"]]
    rail = [{"id": r["id"], "polyline": wpoly(r["polyline_px"]), "tracks": r["tracks"]} for r in meas["rail"]]
    pads = [{"id": p["id"], "polygon": wpoly(p["polygon_px"]), "kind": p["kind"]} for p in meas["pads"]]
    racks = [{"id": r["id"], "polyline": wpoly(r["axis_px"]), "width": round(r["width_px"] * ms, 1), "levels": r["levels"]}
             for r in meas["pipe_racks"]]
    fences = [{"id": f["id"], "polyline": wpoly(f["polyline_px"])} for f in meas["fences"]]
    bl_pt = [round(float(v), 2) for v in aff.px_to_world(meas["battery_limit"]["center_px"])]
    site = {"roads": roads, "rail": rail, "pads": pads, "pipe_rack": racks, "fences": fences,
            "battery_limit": {"point": bl_pt, "label": meas["battery_limit"]["label"]}}

    rack_by_id = {r["id"]: r for r in racks}
    main = rack_by_id["rack_main"]
    ext = rack_by_id["rack_west_ext"]
    bl_rack = rack_by_id["rack_bl"]
    rack_y = main["polyline"][0][1]
    lane_half = min(main["width"], ext["width"]) / 2
    bl_half = bl_rack["width"] / 2 - 0.4
    levels = main["levels"]

    # ground block
    h, w = meas["image_size_px"][1], meas["image_size_px"][0]
    corners = [[round(float(v), 2) for v in aff.px_to_world(p)] for p in [(0, 0), (w, 0), (w, h), (0, h)]]
    xs = [v for o in objects for v in footprint_aabb(o)[:2]] + [p[0] for f in fences for p in f["polyline"]]
    ys = [v for o in objects for v in footprint_aabb(o)[2:]] + [p[1] for f in fences for p in f["polyline"]]
    margin = 30.0
    extent = {"min": [round(min(xs) - margin, 1), round(min(ys) - margin, 1)],
              "max": [round(max(xs) + margin, 1), round(max(ys) + margin, 1)]}
    ground = {"image": meas["image"], "pixel_to_world": [[round(float(v), 6) for v in row] for row in aff.m],
              "residual_m": round(residual, 2), "image_corners_world": corners, "model_extent": extent}

    # --------------------------------------------------------------------------- anchors
    nodes = {n["id"]: n for n in graph["nodes"]}
    streams = graph["streams"]
    linked = set()
    for s in streams:
        linked.add(s["from"])
        linked.add(s["to"])
    primary = {}
    for o in objects:
        if o["label_priority"] == 1 and o["node"]:
            primary.setdefault(o["node"], []).append(o["id"])

    boundary_obj = {"IN_AIR_ASU": "ASU_AIR_INTAKE", "IN_AIR_IAPA": "IAP_AIR_INTAKE", "IN_RIVER_WATER": "SITE_RIVER_INLET"}

    def attach_z(node, obj):
        if node in ATTACH_Z:
            return ATTACH_Z[node]
        if obj["elevation"] > 0:
            return obj["elevation"] + obj["size"][2] / 2
        return float(min(max(0.3 * obj["size"][2], 2.5), 6.5))

    def anchor_point(node, obj):
        x0, x1, y0, y1 = footprint_aabb(obj)
        cx, cy = obj["center"]
        face = FACE_OVERRIDE.get(node)
        if face is None:
            if abs(cy - rack_y) < main["width"] / 2:
                face = "west"
            else:
                face = "south" if cy > rack_y else "north"      # face looking at the rack
        if face == "south":      # object north of the rack, pipes leave by its south face
            pt = (cx, y0 - ANCHOR_GAP)
        elif face == "north":
            pt = (cx, y1 + ANCHOR_GAP)
        elif face == "west":
            pt = (x0 - ANCHOR_GAP, cy)
        else:
            pt = (x1 + ANCHOR_GAP, cy)
        return [round(pt[0], 2), round(pt[1], 2), round(attach_z(node, obj), 2)]

    anchors = {}
    for nid, n in nodes.items():
        if nid not in linked:
            continue
        if n["kind"] == "boundary":
            if nid in boundary_obj:
                obj = by_id[boundary_obj[nid]]
                z = 1.0 if nid == "IN_RIVER_WATER" else (obj["size"][2] * 0.4 if nid == "IN_AIR_ASU" else 2.0)
                if nid == "IN_AIR_ASU":
                    # air leaves the intake by its north face, like the cold box attachment
                    p = anchor_point("ASU", obj)
                    p[2] = Z_LOCAL
                    anchors[nid] = {"object": obj["id"], "point": p}
                else:
                    anchors[nid] = {"object": obj["id"], "point": [obj["center"][0], obj["center"][1], round(z, 2)]}
            else:
                anchors[nid] = {"object": "SITE_BL", "point": [bl_pt[0], bl_pt[1], 1.0]}
        else:
            if nid not in primary:
                continue
            obj = by_id[primary[nid][0]]
            anchors[nid] = {"object": obj["id"], "point": anchor_point(nid, obj)}

    # --------------------------------------------------------------------------- routes
    streams_by_node = {}
    for s in streams:
        if s["id"] in SKIP_STREAMS:
            continue
        streams_by_node.setdefault(s["from"], []).append(s["id"])
        streams_by_node.setdefault(s["to"], []).append(s["id"])
    stream_by_id = {s["id"]: s for s in streams}

    def stream_diameter(s):
        return diameters[s["id"]]

    # x offset of every pipe leaving or entering an anchor, so that risers never overlap.
    # Grouped by anchor object (the battery limit is shared by all the boundary nodes).
    slot = {}                                   # (node, stream) -> x offset
    groups = {}
    for nid, sids in streams_by_node.items():
        for sid in sids:
            groups.setdefault(anchors[nid]["object"], []).append((nid, sid))
    for obj_id, members in groups.items():
        members = sorted(members, key=lambda m: (m[1], m[0]))
        is_bl = obj_id == "SITE_BL"
        offs = slot_offsets([stream_diameter(stream_by_id[m[1]]) for m in members])
        for m, off in zip(members, offs):
            slot[m] = off

    router = Router(objects, levels, rack_y, lane_half, bl_half)

    def endpoints(s):
        a, b = anchors[s["from"]], anchors[s["to"]]
        pa = [a["point"][0] + slot[(s["from"], s["id"])], a["point"][1], a["point"][2]]
        pb = [b["point"][0] + slot[(s["to"], s["id"])], b["point"][1], b["point"][2]]
        return pa, pb

    def excl_for(s):
        ig_obj = {anchors[s["from"]]["object"], anchors[s["to"]]["object"]}
        return router.exclusion_mask(ig_obj, {s["from"], s["to"]})

    todo = [s for s in streams if s["id"] not in SKIP_STREAMS]

    def span(s):
        pa, pb = endpoints(s)
        return abs(pa[0] - pb[0]) + abs(pa[1] - pb[1])

    order = sorted(todo, key=lambda s: (-span(s), s["id"]))

    def place(s):
        pa, pb = endpoints(s)
        d = stream_diameter(s)
        ex = excl_for(s)
        if s["id"] in LOCAL_STREAMS:
            return router.route_local(s["id"], pa, pb, d, ex)
        return router.route_rack(s["id"], pa, pb, d, ex, None)

    for s in order:
        cost, pts, ho, hp = place(s)
        router.commit(s["id"], pts, stream_diameter(s))
    # improvement passes: re-route each stream against all the others
    for _ in range(3):
        moved = 0
        for s in order:
            old = router.routes[s["id"]]["points"]
            cost, pts, ho, hp = place(s)
            if pts != old:
                moved += 1
                router.commit(s["id"], pts, stream_diameter(s))
        if not moved:
            break

    routes = []
    for s in streams:
        if s["id"] in SKIP_STREAMS:
            continue
        rt = router.routes[s["id"]]
        length = float(np.abs(np.diff(np.asarray(rt["points"], float), axis=0)).sum())
        routes.append({"stream": s["id"], "fluid": s["fluid"],
                       "points": [[round(v, 2) for v in p] for p in rt["points"]], "diameter": rt["diameter"],
                       "length_m": round(length, 1)})
    networks = {}
    for name, sids in NETWORKS.items():
        rs = [r for r in routes if r["stream"] in sids]
        networks[name] = {"streams": sids, "length_m": round(sum(r["length_m"] for r in rs), 1),
                          "volume_m3": round(sum(r["length_m"] * math.pi * r["diameter"] ** 2 / 4 for r in rs), 2)}
        log(f"   network {name}: {networks[name]['length_m']} m, {networks[name]['volume_m3']} m3")

    # --------------------------------------------------------------------------- output
    ordered_objects = [{k: v for k, v in o.items() if not k.startswith("_")} for o in objects]
    layout = {
        "version": 1,
        "frame": {"units": "m", "origin": "PLANT DATUM POINT", "x": "plant east", "y": "plant north",
                  "true_north_deg": round(tn, 1)},
        "ground": ground,
        "site": site,
        "objects": ordered_objects,
        "anchors": anchors,
        "routes": routes,
        "networks": networks,
    }

    ok = run_checks(layout, graph, router, by_id)
    with open(OUT_LAYOUT, "w") as f:
        json.dump(layout, f, indent=1, ensure_ascii=False)
        f.write("\n")
    log(f"== wrote {os.path.relpath(OUT_LAYOUT, ROOT)}: {len(objects)} objects, {len(routes)} routes, "
        f"{len(anchors)} anchors, residual {residual:.2f} m")
    os.makedirs(OUT_DIR, exist_ok=True)
    draw_overlay(layout, aff, meas)
    draw_top(layout)
    return 0 if ok else 1


# ------------------------------------------------------------------------------------------- checks
def run_checks(layout, graph, router, by_id):
    log("== Checks")
    failures = []

    def check(name, cond, detail=""):
        log(f"   [{'OK' if cond else 'FAIL'}] {name}{(': ' + detail) if detail and not cond else ''}")
        if not cond:
            failures.append(name)

    nodes = {n["id"]: n for n in graph["nodes"]}
    objs = layout["objects"]
    obj_ids = [o["id"] for o in objs]
    check("object ids conform ([A-Z0-9_]+) and are unique",
          all(ID_RE.match(i) for i in obj_ids) and len(set(obj_ids)) == len(obj_ids))
    check("ids of roads, rails, pads, racks, fences are unique",
          len({x["id"] for k in ("roads", "rail", "pads", "pipe_rack", "fences") for x in layout["site"][k]})
          == sum(len(layout["site"][k]) for k in ("roads", "rail", "pads", "pipe_rack", "fences")))
    check("every object node exists in the graph", all(o["node"] is None or o["node"] in nodes for o in objs))
    check("shapes belong to the contract vocabulary", all(o["shape"] in {
        "vessel_v", "vessel_h", "column", "coldbox", "building", "reformer", "stack", "duct", "flare", "cooling_tower",
        "compressor", "heat_exchanger", "pump", "fired_heater", "vaporiser", "structure", "generic"} for o in objs))
    check("label_priority in {1,2,3}", all(o["label_priority"] in (1, 2, 3) for o in objs))

    linked = set()
    for s in graph["streams"]:
        linked.add(s["from"])
        linked.add(s["to"])
    missing = sorted(n for n in linked if n not in layout["anchors"])
    check("every graph node with links has an anchor", not missing, str(missing))
    bad_anchor = [n for n, a in layout["anchors"].items() if a["object"] not in by_id]
    check("anchors point to existing objects", not bad_anchor, str(bad_anchor))

    non_boundary = [n["id"] for n in graph["nodes"] if n["kind"] != "boundary"]
    prio1 = {}
    for o in objs:
        if o["label_priority"] == 1:
            prio1.setdefault(o["node"], []).append(o["id"])
    wrong = {n: prio1.get(n, []) for n in non_boundary if len(prio1.get(n, [])) != 1}
    extra = [n for n in prio1 if n not in non_boundary]
    check("exactly one priority 1 object per non-boundary node", not wrong and not extra, f"{wrong} {extra}")

    expected = [s["id"] for s in graph["streams"] if s["id"] not in SKIP_STREAMS]
    got = [r["stream"] for r in layout["routes"]]
    check("one route per stream except power_in", sorted(got) == sorted(expected) and len(set(got)) == len(got),
          f"missing {sorted(set(expected) - set(got))}")
    check("no route for power_in", "power_in" not in got)

    stream_ends = {s["id"]: (s["from"], s["to"]) for s in graph["streams"]}
    ortho_bad, endpoint_bad, diam_bad = [], [], []
    for r in layout["routes"]:
        pts = np.array(r["points"], float)
        for p, q in zip(pts[:-1], pts[1:]):
            if seg_axis(p, q) < 0:
                ortho_bad.append(r["stream"])
                break
        a_from, a_to = (layout["anchors"][n]["point"] for n in stream_ends[r["stream"]])
        if np.hypot(*(pts[0][:2] - np.array(a_from[:2]))) > 6.0 or np.hypot(*(pts[-1][:2] - np.array(a_to[:2]))) > 6.0:
            endpoint_bad.append(r["stream"])
        if not D_MIN - 1e-9 <= r["diameter"] <= D_MAX + 1e-9:
            diam_bad.append(r["stream"])
    rack = {r["id"]: r for r in layout["site"]["pipe_rack"]}
    half = min(rack["rack_main"]["width"], rack["rack_west_ext"]["width"]) / 2
    ry = rack["rack_main"]["polyline"][0][1]
    wide_bad = []
    for r in layout["routes"]:
        pts = np.array(r["points"], float)
        runs = [(abs(q[0] - p[0]), p[1]) for p, q in zip(pts[:-1], pts[1:]) if seg_axis(p, q) == 0]
        if runs and r["stream"] not in LOCAL_STREAMS and abs(max(runs)[1] - ry) + r["diameter"] / 2 > half:
            wide_bad.append(r["stream"])
    check("rack lanes fit in the rack width (spacing between pipes >= 0.3 m is tested below)", not wide_bad, str(wide_bad))
    check("route segments are orthogonal (parallel to x, y or z)", not ortho_bad, str(ortho_bad))
    check("route ends sit at the anchors of their nodes", not endpoint_bad, str(endpoint_bad))
    check("diameters within 0.1 to 1.2 m", not diam_bad, str(diam_bad))

    # shared lanes and pipe collisions
    segs = []
    for r in layout["routes"]:
        pts = np.array(r["points"], float)
        for p, q in zip(pts[:-1], pts[1:]):
            segs.append((r["stream"], np.minimum(p, q), np.maximum(p, q), r["diameter"] / 2, seg_axis(p, q)))
    shared, crossing = set(), set()
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            a, b = segs[i], segs[j]
            if a[0] == b[0]:
                continue
            if box_dist(a[1], a[2], b[1], b[2]) < a[3] + b[3] + CLEARANCE - 1e-9:
                if a[4] == b[4] and a[4] >= 0:
                    ov = min(a[2][a[4]], b[2][b[4]]) - max(a[1][a[4]], b[1][b[4]])
                    if ov > 0.3:
                        shared.add((a[0], b[0]))
                        continue
                crossing.add((a[0], b[0]))
    check("no lane shared by two routes (no parallel overlap closer than the pipe diameters)", not shared,
          f"{len(shared)} pairs, e.g. {sorted(shared)[:4]}")
    lanes = set()
    for r in layout["routes"]:
        pts = np.array(r["points"], float)
        runs = [(abs(q[0] - p[0]), round(p[1], 2), round(p[2], 2)) for p, q in zip(pts[:-1], pts[1:]) if seg_axis(p, q) == 0]
        if runs:
            lanes.add(max(runs)[1:])
    rack_lanes = len(lanes)
    log(f"   info: {len(crossing)} route pairs touch where they cross (pipe against pipe), {rack_lanes} distinct rack lanes")
    # pipes through equipment
    through = {}
    for r in layout["routes"]:
        s = stream_ends[r["stream"]]
        ig_obj = {layout["anchors"][s[0]]["object"], layout["anchors"][s[1]]["object"]}
        excl = router.exclusion_mask(ig_obj, set(s))
        ho, _, _ = router.evaluate(np.array(r["points"], float), r["diameter"], excl, r["stream"])
        if ho:
            through[r["stream"]] = ho
    log(f"   info: {len(through)} routes touch equipment of another node {through if through else ''}")
    log("   ALL CHECKS OK" if not failures else f"   FAILED: {failures}")
    return not failures


# ------------------------------------------------------------------------------------------- images
def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def object_outline_world(o, n=24):
    cx, cy = o["center"]
    sx, sy = o["size"][0], o["size"][1]
    if o["shape"] in ("vessel_v", "column", "stack", "flare", "fired_heater") and abs(sx - sy) < 1e-6:
        return [(cx + sx / 2 * math.cos(2 * math.pi * k / n), cy + sx / 2 * math.sin(2 * math.pi * k / n)) for k in range(n)]
    t = math.radians(o["rotation_deg"])
    ex, ey = (math.cos(t), math.sin(t)), (-math.sin(t), math.cos(t))
    return [(cx + a * sx / 2 * ex[0] + b * sy / 2 * ey[0], cy + a * sx / 2 * ex[1] + b * sy / 2 * ey[1])
            for a, b in [(-1, -1), (1, -1), (1, 1), (-1, 1)]]



def place_labels(d, items, font, bg=(255, 255, 255, 190)):
    """items: (bbox (x0,y0,x1,y1), text, colour). Tries right, left, above, below, and avoids overlaps."""
    placed = []

    def hit(r):
        return any(not (r[2] < q[0] or r[0] > q[2] or r[3] < q[1] or r[1] > q[3]) for q in placed)

    for (x0, y0, x1, y1), text, col in items:
        tw, th = d.textbbox((0, 0), text, font=font)[2:]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        cands = [(x1 + 3, cy - th / 2), (x0 - tw - 3, cy - th / 2), (cx - tw / 2, y0 - th - 2), (cx - tw / 2, y1 + 2),
                 (x1 + 3, y0 - th), (x0 - tw - 3, y1), (x1 + 3, y1), (x0 - tw - 3, y0 - th)]
        pos = next((c for c in cands if not hit((c[0], c[1], c[0] + tw, c[1] + th))), cands[0])
        rect = (pos[0], pos[1], pos[0] + tw, pos[1] + th)
        placed.append(rect)
        d.rectangle([rect[0] - 1, rect[1] - 1, rect[2] + 1, rect[3] + 1], fill=bg)
        d.text((pos[0], pos[1] - 1), text, fill=col, font=font)


def draw_overlay(layout, aff, meas):
    im = Image.open(PLAN).convert("RGB")
    d = ImageDraw.Draw(im, "RGBA")
    font = ImageFont.truetype(FONT, 10)
    P = lambda q: tuple(aff.world_to_px(q))
    for p in layout["site"]["pads"]:
        d.polygon([P(q) for q in p["polygon"]], outline=(200, 120, 0, 200))
    for r in layout["site"]["pipe_rack"]:
        pl = [P(q) for q in r["polyline"]]
        w = r["width"] / aff.mean_scale
        (x0, y0), (x1, y1) = pl[0], pl[-1]
        if abs(y1 - y0) < abs(x1 - x0):
            d.rectangle([min(x0, x1), y0 - w / 2, max(x0, x1), y0 + w / 2], outline=(0, 0, 255, 220), width=2)
        else:
            d.rectangle([x0 - w / 2, min(y0, y1), x0 + w / 2, max(y0, y1)], outline=(0, 0, 255, 220), width=2)
    for r in layout["site"]["roads"]:
        d.line([P(q) for q in r["polyline"]], fill=(255, 0, 255, 160), width=3)
    for r in layout["site"]["rail"]:
        d.line([P(q) for q in r["polyline"]], fill=(0, 160, 160, 160), width=3)
    for f in layout["site"]["fences"]:
        d.line([P(q) for q in f["polyline"]], fill=(120, 80, 0, 200), width=2)
    labels = []
    for o in layout["objects"]:
        col = (230, 0, 0, 255) if o["label_priority"] == 1 else (0, 140, 0, 255)
        pts = [P(q) for q in object_outline_world(o)]
        d.polygon(pts, outline=col)
        xs_, ys_ = [q[0] for q in pts], [q[1] for q in pts]
        labels.append(((min(xs_), min(ys_), max(xs_), max(ys_)), o["id"], col))
    for r in layout["routes"]:
        col = hex_rgb(FLUID_COLOR.get(r["fluid"], "#888888"))
        pl = [P(p[:2]) for p in r["points"]]
        d.line(pl, fill=col + (255,), width=3)
        d.line(pl, fill=(0, 0, 0, 90), width=1)
    for n, a in layout["anchors"].items():
        u, v = P(a["point"][:2])
        d.ellipse([u - 3, v - 3, u + 3, v + 3], fill=(0, 0, 0, 255))
    place_labels(d, labels, font)
    im.save(os.path.join(OUT_DIR, "layout_overlay.png"))
    im.crop((850, 700, 3150, 1800)).save(os.path.join(OUT_DIR, "layout_overlay_crop.png"))


def draw_top(layout, ppm=4.0):
    ext = layout["ground"]["model_extent"]
    x0, y0 = ext["min"][0] - 15, ext["min"][1] - 15
    x1, y1 = ext["max"][0] + 15, ext["max"][1] + 15
    W, H = int((x1 - x0) * ppm), int((y1 - y0) * ppm)
    im = Image.new("RGB", (W, H), (126, 154, 85))
    d = ImageDraw.Draw(im, "RGBA")
    font = ImageFont.truetype(FONT, 12)
    P = lambda q: ((q[0] - x0) * ppm, (y1 - q[1]) * ppm)
    d.rectangle([P(ext["min"])[0], P(ext["max"])[1], P(ext["max"])[0], P(ext["min"])[1]], fill=(181, 172, 156))
    for r in layout["site"]["roads"]:
        d.line([P(q) for q in r["polyline"]], fill=(74, 76, 80), width=max(2, int(r["width"] * ppm)))
    for r in layout["site"]["rail"]:
        d.line([P(q) for q in r["polyline"]], fill=(138, 131, 120), width=int(4 * 4.5 * ppm))
        d.line([P(q) for q in r["polyline"]], fill=(70, 70, 70), width=2)
    for p in layout["site"]["pads"]:
        d.polygon([P(q) for q in p["polygon"]], fill=(207, 203, 195))
    for r in layout["site"]["pipe_rack"]:
        pl = [P(q) for q in r["polyline"]]
        w = r["width"] * ppm
        (ax, ay), (bx, by) = pl[0], pl[-1]
        if abs(by - ay) < abs(bx - ax):
            d.rectangle([min(ax, bx), ay - w / 2, max(ax, bx), ay + w / 2], fill=(142, 147, 153, 150), outline=(80, 85, 90))
        else:
            d.rectangle([ax - w / 2, min(ay, by), ax + w / 2, max(ay, by)], fill=(142, 147, 153, 150), outline=(80, 85, 90))
    for f in layout["site"]["fences"]:
        d.line([P(q) for q in f["polyline"]], fill=(90, 60, 20), width=1)
    colors = {"coldbox": (201, 211, 220), "building": (226, 222, 214), "reformer": (191, 194, 196), "stack": (169, 169, 166),
              "flare": (200, 53, 46), "cooling_tower": (159, 168, 163), "compressor": (111, 118, 125),
              "structure": (160, 165, 170), "vaporiser": (230, 240, 245), "duct": (150, 150, 150)}
    for o in sorted(layout["objects"], key=lambda o: o["elevation"] + o["size"][2]):
        pts = [P(q) for q in object_outline_world(o)]
        d.polygon(pts, fill=colors.get(o["shape"], (236, 232, 225)), outline=(60, 60, 60))
    for r in layout["routes"]:
        col = hex_rgb(FLUID_COLOR.get(r["fluid"], "#888888"))
        pl = [P(p[:2]) for p in r["points"]]
        d.line(pl, fill=col, width=max(2, int(r["diameter"] * ppm * 1.5)))
    labels = []
    for o in layout["objects"]:
        if o["label_priority"] == 1:
            pts = [P(q) for q in object_outline_world(o)]
            xs_, ys_ = [q[0] for q in pts], [q[1] for q in pts]
            labels.append(((min(xs_), min(ys_), max(xs_), max(ys_)), o["label_fr"], (0, 0, 0)))
    place_labels(d, labels, font)
    for n, a in layout["anchors"].items():
        u, v = P(a["point"][:2])
        d.ellipse([u - 3, v - 3, u + 3, v + 3], fill=(0, 0, 0))
    # scale bar and north arrow
    d.rectangle([20, H - 30, 20 + 100 * ppm, H - 24], fill=(0, 0, 0))
    d.text((20, H - 50), "100 m", fill=(0, 0, 0), font=font)
    d.line([(W - 40, 70), (W - 40, 25)], fill=(0, 0, 0), width=3)
    d.text((W - 62, 74), "plant north", fill=(0, 0, 0), font=font)
    im.save(os.path.join(OUT_DIR, "layout_top.png"))


if __name__ == "__main__":
    sys.exit(main())
