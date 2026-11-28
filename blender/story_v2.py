"""Video v2 camera: follow the colour fronts along the pipes, then a close-up on the H2 flare. Pure Python.

The follow shots track the front computed by fronts.py (the one that is rendered), through the video timeline
of common.py. Between follow shots the camera runs on splines whose end slopes match the neighbouring shots, so
there is no jerk at a shot change. `camera_keys_v2` returns one key per frame (same format as camera_keys_v1).

Shot table (video seconds, see spec/video_v2.md):
  0 to 4.5     sheet seen from above, then the dive toward the natural gas inlet
  4.5 to 12.5  follow the gas front: ng_feed -> ... -> nh3_syngas
  12.5 to 15.3 rise to a wide view, then glide to the ASU
  15.3 to 18.7 follow the N2 drain tail along n2_to_syngas_comp
  18.7 to 20.3 glide to the PSA
  20.3 to 24.1 follow the H2 front along h2_to_flare
  24.1 to 25.3 crane up the derrick
  25.3 to 30.3 flare close-up, slow orbit
  30.3 to 34.3 pull back
  34.3 to 36.3 end card over the wide view
"""

import math

import camera_path as CP
import fronts as FR
from camera_path import gaussian_smooth, hermite_spline, smooth_curve
from common import FPS, N_FRAMES, sim_of_video
from story import SENSOR_W, bbox_points, fit_distance, object_by_node

# Shot boundaries (video seconds)
T_SHEET_END = 2.5
T_F1 = (4.5, 12.5)
T_WIDE = 13.9
T_F2 = (15.3, 18.7)
T_F3 = (20.3, 24.1)
T_CLOSE = (25.3, 30.3)
T_END = (34.3, 36.3)

# Tracked chains: (stream id, front kind)
CHAIN_GAS = [("ng_feed", "head"), ("desulf_to_reformer", "head"), ("reformed_gas", "head"), ("shifted_gas", "head"),
             ("h2_to_syngas_comp", "head"), ("nh3_syngas", "head")]
CHAIN_DRAIN = [("n2_to_syngas_comp", "tail")]
CHAIN_H2 = [("h2_to_flare", "head")]


class Chain:
    """Position of the tracked front along a list of consecutive streams, as a function of simulation time."""

    def __init__(self, fronts, items):
        self.fronts = fronts
        self.items = items

    def point(self, sim_s):
        cur = self.items[0]
        for it in self.items:
            f = self.fronts[it[0]]
            start = f.start if it[1] == "head" else f.tail[1][0]
            if start is not None and sim_s >= start:
                cur = it
        f = self.fronts[cur[0]]
        m = f.head_m(sim_s) if cur[1] == "head" else f.tail_m(sim_s)
        return f.route.point_at(max(m, 0.0))


class FollowShot:
    """Camera that tracks a moving point. The camera position rides a heavily smoothed copy of the front path (no
    jerk at the corners of the pipe route), while the aim point is a lightly smoothed copy plus a lead along the
    heading, so that the front stays near the centre of the frame with more room ahead than behind. az, dist
    and pitch (the offset of the camera from its smoothed base point) vary slowly with control curves."""

    def __init__(self, front_fn, ta, tb, ctrl, pad=1.6, sig_pos=0.5, sig_aim=0.15, sig_z_pos=0.8, sig_z_aim=0.4,
                 sig_head=0.7, z_off=1.5):
        self.ta, self.tb = ta, tb
        self.t0 = ta - pad
        n = int(round((tb - ta + 2 * pad) * FPS)) + 1
        times = [self.t0 + i / FPS for i in range(n)]
        pts = [front_fn(t) for t in times]
        self.front = pts
        xs, ys, zs = [p[0] for p in pts], [p[1] for p in pts], [p[2] for p in pts]
        self.pos = list(zip(gaussian_smooth(xs, sig_pos * FPS), gaussian_smooth(ys, sig_pos * FPS),
                            gaussian_smooth(zs, sig_z_pos * FPS)))
        self.aim = list(zip(gaussian_smooth(xs, sig_aim * FPS), gaussian_smooth(ys, sig_aim * FPS),
                            gaussian_smooth(zs, sig_z_aim * FPS)))
        xh, yh = gaussian_smooth(xs, sig_head * FPS), gaussian_smooth(ys, sig_head * FPS)
        head = []
        for i in range(n):
            a, b = max(i - 1, 0), min(i + 1, n - 1)
            vx, vy = xh[b] - xh[a], yh[b] - yh[a]
            nr = math.hypot(vx, vy)
            head.append((vx / nr, vy / nr) if nr > 1e-3 * (b - a) else None)
        last = None
        for i in range(n):
            if head[i] is None:
                head[i] = last
            else:
                last = head[i]
        nxt = None
        for i in range(n - 1, -1, -1):
            if head[i] is None:
                head[i] = nxt if nxt is not None else (-1.0, 0.0)
            else:
                nxt = head[i]
        self.head = head
        self.z_off = z_off
        self.ctrl = {k: smooth_curve(v) for k, v in ctrl.items()}
        self.prev_az = None

    def _at(self, arr, t):
        u = min(max((t - self.t0) * FPS, 0.0), len(arr) - 1.0)
        i = int(math.floor(u))
        j = min(i + 1, len(arr) - 1)
        f = u - i
        a, b = arr[i], arr[j]
        return tuple(a[k] + (b[k] - a[k]) * f for k in range(len(a)))

    def front_point(self, t):
        return self._at(self.front, t)

    def vec(self, t):
        hx, hy = self._at(self.head, t)
        c = self.ctrl
        lead = c["lead"](t)
        px, py, pz = self._at(self.pos, t)
        ax, ay, az_ = self._at(self.aim, t)
        base = (px + hx * lead, py + hy * lead, pz + self.z_off)
        aim = (ax + hx * lead, ay + hy * lead, az_ + self.z_off)
        cp = CP.cam_position(base, c["dist"](t), c["az"](t), c["pitch"](t))
        return CP.lookat_vec(cp, aim, c["focal"](t), c["shift"](t), az_ref=c["az"](t))


class KeySpan:
    """Pose vector from a list of keys (t, vec) with optional end slopes (per second), Hermite per channel."""

    def __init__(self, keys, m_start=None, m_end=None):
        ts = [k[0] for k in keys]
        self.t0, self.t1 = ts[0], ts[-1]
        self.fns = []
        for c in range(CP.POSE_CHANNELS):
            ys = [k[1][c] for k in keys]
            ms = m_start[c] if m_start is not None else None
            me = m_end[c] if m_end is not None else None
            self.fns.append(hermite_spline(ts, ys, ms, me))

    def vec(self, t):
        return [f(t) for f in self.fns]


def slopes(vec_fn, t):
    return [CP.numeric_slope(lambda tt, c=c: vec_fn(tt)[c], t) for c in range(CP.POSE_CHANNELS)]


def unwrap_az(keys):
    """Make the az channel of a key list continuous."""
    out = [keys[0]]
    for t, v in keys[1:]:
        v = list(v)
        v[4] = CP.unwrap_near(v[4], out[-1][1][4])
        out.append((t, v))
    return out


def ctrl_set(az, dist, pitch, focal=35.0, shift=0.0, lead=6.0):
    """Control curves of a follow shot: lists of (t, value), or a constant for the others."""
    def as_keys(x):
        return x if isinstance(x, list) else [(0.0, x)]
    return {"az": as_keys(az), "dist": as_keys(dist), "pitch": as_keys(pitch), "focal": as_keys(focal),
            "shift": as_keys(shift), "lead": as_keys(lead)}


def camera_keys_v2(layout, graph, scen):
    """One key per frame: (t, target(3), dist, az, pitch, focal, shift_y)."""
    fronts = FR.compute_fronts(layout, graph, scen, "cascade")
    objs = layout["objects"]
    by_node = object_by_node(layout)
    g = layout["ground"]
    ext = g["model_extent"]
    ox0, ox1 = min(o["center"][0] for o in objs), max(o["center"][0] for o in objs)
    oy0, oy1 = min(o["center"][1] for o in objs), max(o["center"][1] for o in objs)
    lo, hi = (ox0 - 15, oy0 - 15), (ox1 + 15, oy1 + 15)
    cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    zmax = max([o["size"][2] + o.get("elevation", 0.0) for o in objs] + [30.0])
    corners = g["image_corners_world"]
    sx = sum(c[0] for c in corners) / 4
    sy = sum(c[1] for c in corners) / 4
    sheet_w = max(c[0] for c in corners) - min(c[0] for c in corners)
    f35 = 35.0
    th = (SENSOR_W / 2) / f35
    mx = (ext["min"][0] + ext["max"][0]) / 2
    my = (ext["min"][1] + ext["max"][1]) / 2
    d_sheet = (sheet_w / 2) / (th * 0.97)
    d_model_top = max((ext["max"][0] - ext["min"][0] + 60) / 2 / (th * 0.94), 120.0)
    model_pts = bbox_points(lo, hi, zmax * 0.7)
    fw = 32.0
    tgt_w = (cx, cy, 6.0)
    az_w, p_w = 214.0, 25.0
    d_wide = fit_distance(model_pts, tgt_w, az_w, p_w, fw, 0.9, 0.5)
    az_w2, p_w2 = 203.0, 24.0
    d_wide2 = fit_distance(model_pts, tgt_w, az_w2, p_w2, fw, 0.9, 0.5) * 0.96

    flare = by_node["H2_FLARE"]
    fx, fy = flare["center"][0], flare["center"][1]
    tip_z = flare.get("elevation", 0.0) + flare["size"][2]

    def vec(target, dist, az, pitch, focal=35.0, shift=0.0):
        return [target[0], target[1], target[2], math.log(dist), az, pitch, focal, shift]

    gas = Chain(fronts, CHAIN_GAS)
    drain = Chain(fronts, CHAIN_DRAIN)
    h2 = Chain(fronts, CHAIN_H2)

    def front_fn(chain):
        return lambda t: chain.point(sim_of_video(t))

    # ---- follow shots ------------------------------------------------------------------------------
    f1 = FollowShot(front_fn(gas), *T_F1, ctrl_set(
        az=[(4.5, 200.0), (7.5, 194.0), (10.0, 190.0), (11.4, 196.0), (12.5, 205.0)],
        dist=[(4.5, 52.0), (9.4, 54.0), (10.4, 70.0), (11.4, 54.0), (12.5, 56.0)],
        pitch=[(4.5, 25.0), (6.9, 25.0), (7.8, 42.0), (8.7, 42.0), (9.6, 25.0), (12.5, 25.0)],
        focal=[(4.5, 52.0), (12.5, 52.0)], shift=0.0, lead=[(4.5, 3.0), (12.5, 3.0)]))
    f2 = FollowShot(front_fn(drain), *T_F2, ctrl_set(
        az=[(15.3, 140.0), (16.6, 165.0), (18.7, 182.0)],
        dist=[(15.3, 52.0), (16.9, 56.0), (17.5, 80.0), (18.2, 60.0), (18.7, 52.0)],
        pitch=[(15.3, 29.0), (16.8, 28.0), (18.7, 25.0)], focal=35.0, shift=0.0, lead=[(15.3, 4.0), (18.7, 4.0)]))
    f3 = FollowShot(front_fn(h2), *T_F3, ctrl_set(
        az=[(20.3, 138.0), (22.2, 135.0), (24.1, 126.0)],
        dist=[(20.3, 56.0), (24.1, 50.0)],
        pitch=[(20.3, 30.0), (24.1, 20.0)], focal=35.0, shift=0.0, lead=[(20.3, 4.0), (24.1, 4.0)]))

    # ---- close-up on the flare tip -------------------------------------------------------------------
    tip = (fx, fy, tip_z)
    close = KeySpan([
        (T_CLOSE[0], vec((fx, fy, tip_z + 3.0), 22.0, 130.0, -1.0, 65.0, 0.0)),
        (T_CLOSE[1], vec((fx, fy, tip_z + 3.0), 20.0, 156.0, 0.0, 65.0, 0.0)),
    ])

    # ---- wide views -----------------------------------------------------------------------------------
    wide_a = vec((-205.0, 34.0, 8.0), 235.0, 202.0, 20.0, 30.0, 0.04)  # west half of the plant, everything flowing
    wide_b = vec((cx, cy, 10.0), d_wide * 0.95, 200.0, 29.0, fw, -0.04)
    az_e = 208.0
    d_end = d_wide * 1.12
    shift = 0.1 * d_end
    wide_end = vec((cx + math.sin(math.radians(az_e)) * shift, cy + math.cos(math.radians(az_e)) * shift, 6.0),
                   d_end, az_e, 32.0, fw, -0.03)

    # ---- spans between the follow shots ---------------------------------------------------------------
    sheet = vec((sx, sy, 0.0), d_sheet, 180.0, 90.0, f35, 0.0)
    top = vec((mx, my, 0.0), d_model_top, 180.0, 90.0, f35, 0.0)
    f1_start = f1.vec(T_F1[0])
    mid_dive = vec(((mx + f1_start[0]) / 2, (my + f1_start[1]) / 2, 5.0), 170.0, 190.0, 45.0, 35.0, 0.0)
    span1 = KeySpan(unwrap_az([(0.0, sheet), (T_SHEET_END, top), (3.5, mid_dive), (T_F1[0], f1_start)]),
                    m_end=slopes(f1.vec, T_F1[0]))

    span2 = KeySpan(unwrap_az([(T_F1[1], f1.vec(T_F1[1])), (T_WIDE, wide_a), (T_F2[0], f2.vec(T_F2[0]))]),
                    m_start=slopes(f1.vec, T_F1[1]), m_end=slopes(f2.vec, T_F2[0]))

    via3 = vec((-135.0, 38.0, 8.0), 66.0, 170.0, 26.0, 35.0, 0.0)  # keeps the camera away from the H2 derrick
    span3 = KeySpan(unwrap_az([(T_F2[1], f2.vec(T_F2[1])), (19.5, via3), (T_F3[0], f3.vec(T_F3[0]))]),
                    m_start=slopes(f2.vec, T_F2[1]), m_end=slopes(f3.vec, T_F3[0]))

    crane_mid = vec((fx, fy, 0.5 * (tip_z + 10.0)), 52.0, 125.0, -4.0, 38.0, 0.0)
    span4 = KeySpan(unwrap_az([(T_F3[1], f3.vec(T_F3[1])), (24.7, crane_mid), (T_CLOSE[0], close.vec(T_CLOSE[0]))]),
                    m_start=slopes(f3.vec, T_F3[1]), m_end=slopes(close.vec, T_CLOSE[0]))

    zero = [0.0] * CP.POSE_CHANNELS
    # pull back with the flame kept in frame until it goes out (1490 s = 33.75 s), then the wide view of the end card
    pull_a = vec((fx, fy, tip_z + 3.0), 30.0, 163.0, 2.0, 55.0, 0.0)
    pull_b = vec((fx, fy, tip_z + 1.5), 60.0, 172.0, 8.0, 44.0, 0.0)
    pull_c = vec((fx + 4.0, fy + 8.0, tip_z - 3.0), 125.0, 184.0, 14.0, 38.0, 0.02)
    span5 = KeySpan(unwrap_az([(T_CLOSE[1], close.vec(T_CLOSE[1])), (31.4, pull_a), (32.5, pull_b), (33.6, pull_c),
                               (T_END[0] + 0.3, wide_b), (T_END[1], wide_end)]),
                    m_start=slopes(close.vec, T_CLOSE[1]), m_end=zero)

    spans = [(0.0, T_F1[0], span1), (T_F1[0], T_F1[1], f1), (T_F1[1], T_F2[0], span2), (T_F2[0], T_F2[1], f2),
             (T_F2[1], T_F3[0], span3), (T_F3[0], T_F3[1], f3), (T_F3[1], T_CLOSE[0], span4),
             (T_CLOSE[0], T_CLOSE[1], close), (T_CLOSE[1], T_END[1] + 1.0, span5)]

    keys = []
    prev_az = None
    for fr in range(N_FRAMES):
        t = fr / FPS
        for (a, b, sp) in spans:
            if a <= t < b or (fr == N_FRAMES - 1 and b >= t):
                v = sp.vec(t)
                break
        if prev_az is not None:
            v[4] = CP.unwrap_near(v[4], prev_az)
        prev_az = v[4]
        keys.append(CP.vec_to_key(t, v))
    return keys
