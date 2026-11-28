"""Helpers for the v2 camera path. Pure Python (no bpy), used by story_v2.py and check_camera.py.

A camera key is (t, target(3), dist, az, pitch, focal, shift_y), as in story.camera_keys_v1.
`az` is the azimuth of the camera seen from its target (clockwise from plant north), `pitch` is the angle above
the horizon of the line target -> camera, so that a pose is always roll free.
"""

import math

from common import FPS
from story import ASPECT, SENSOR_W, cam_axes, cam_position

POSE_CHANNELS = 8  # tx, ty, tz, log(dist), az, pitch, focal, shift_y


# ----------------------------------------------------------------------------
# Pose vectors
# ----------------------------------------------------------------------------


def key_to_vec(key):
    """(t, target, dist, az, pitch, focal, shift) -> [tx, ty, tz, log d, az, pitch, focal, shift]."""
    _, tg, d, az, p, f, sh = key
    return [tg[0], tg[1], tg[2], math.log(d), az, p, f, sh]


def vec_to_key(t, v):
    return (t, (v[0], v[1], v[2]), math.exp(v[3]), v[4], v[5], v[6], v[7])


def lookat_vec(pos, target, focal, shift, az_ref=None):
    """Pose vector of a camera at `pos` looking at `target` (az unwrapped near az_ref when given)."""
    d = [pos[i] - target[i] for i in range(3)]
    dist = math.sqrt(sum(c * c for c in d))
    az = math.degrees(math.atan2(d[0], d[1]))
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, d[2] / dist))))
    if az_ref is not None:
        az = unwrap_near(az, az_ref)
    return [target[0], target[1], target[2], math.log(dist), az, pitch, focal, shift]


def unwrap_near(a, ref):
    while a - ref > 180.0:
        a -= 360.0
    while a - ref < -180.0:
        a += 360.0
    return a


def camera_position(v):
    return cam_position((v[0], v[1], v[2]), math.exp(v[3]), v[4], v[5])


# ----------------------------------------------------------------------------
# Smoothing and splines
# ----------------------------------------------------------------------------


def gaussian_smooth(values, sigma):
    """Gaussian smoothing of a list of floats (sigma in samples), end values replicated."""
    if sigma <= 1e-6:
        return list(values)
    r = int(math.ceil(3.0 * sigma))
    w = [math.exp(-0.5 * (k / sigma) ** 2) for k in range(-r, r + 1)]
    sw = sum(w)
    n = len(values)
    out = []
    for i in range(n):
        acc = 0.0
        for k in range(-r, r + 1):
            j = min(max(i + k, 0), n - 1)
            acc += w[k + r] * values[j]
        out.append(acc / sw)
    return out


def pchip_slopes(xs, ys):
    """Monotone (Fritsch-Carlson) interior slopes; end slopes are one sided differences."""
    n = len(xs)
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / h[i] if h[i] > 1e-12 else 0.0 for i in range(n - 1)]
    m = [0.0] * n
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, n - 1):
        if d[i - 1] * d[i] > 0:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    return m


def hermite_spline(xs, ys, m_start=None, m_end=None):
    """Cubic Hermite spline through (xs, ys) with pchip interior slopes and optional end slopes (per unit of x).
    Returns f(x), clamped outside the range. Gives C1 continuity with a neighbouring path."""
    n = len(xs)
    m = pchip_slopes(xs, ys) if n > 2 else [(ys[1] - ys[0]) / (xs[1] - xs[0])] * 2
    if m_start is not None:
        m[0] = m_start
    if m_end is not None:
        m[-1] = m_end

    def f(x):
        if x <= xs[0]:
            return ys[0] + m[0] * (x - xs[0]) if x < xs[0] else ys[0]
        if x >= xs[-1]:
            return ys[-1] + m[-1] * (x - xs[-1]) if x > xs[-1] else ys[-1]
        i = 0
        while xs[i + 1] < x:
            i += 1
        h = xs[i + 1] - xs[i]
        t = (x - xs[i]) / h
        return ((2 * t ** 3 - 3 * t ** 2 + 1) * ys[i] + (t ** 3 - 2 * t ** 2 + t) * h * m[i]
                + (-2 * t ** 3 + 3 * t ** 2) * ys[i + 1] + (t ** 3 - t ** 2) * h * m[i + 1])

    return f


def smooth_curve(keys):
    """Smooth monotone interpolation of [(t, value), ...] (one key: constant)."""
    if len(keys) == 1:
        return lambda t: keys[0][1]
    return hermite_spline([k[0] for k in keys], [k[1] for k in keys])


def numeric_slope(fn, t, h=0.05):
    return (fn(t + h) - fn(t - h)) / (2 * h)


# ----------------------------------------------------------------------------
# Projection and clearance
# ----------------------------------------------------------------------------


def project(v, point):
    """NDC (x right, y up, both in [-1, 1] inside the frame) and depth of a world point for pose vector v."""
    target = (v[0], v[1], v[2])
    dist, az, pitch, focal, shift = math.exp(v[3]), v[4], v[5], v[6], v[7]
    pos = cam_position(target, dist, az, pitch)
    fwd, right, up = cam_axes(az, pitch)
    r = [point[i] - pos[i] for i in range(3)]
    dep = sum(r[i] * fwd[i] for i in range(3))
    if dep <= 0.1:
        return None
    th = (SENSOR_W / 2) / focal
    tv = th * ASPECT
    x = sum(r[i] * right[i] for i in range(3)) / dep / th
    y = sum(r[i] * up[i] for i in range(3)) / dep / tv - shift * 2.0 / ASPECT
    return x, y, dep


class Box:
    """Oriented footprint (rotation about z) with a vertical extent."""

    def __init__(self, name, cx, cy, sx, sy, rot_deg, z0, z1):
        self.name = name
        self.c = (cx, cy)
        self.half = (sx / 2.0, sy / 2.0)
        self.rot = math.radians(rot_deg)
        self.z0, self.z1 = z0, z1

    def distance(self, p):
        """Distance from point p to the box (0 inside)."""
        dx, dy = p[0] - self.c[0], p[1] - self.c[1]
        c, s = math.cos(-self.rot), math.sin(-self.rot)
        lx, ly = dx * c - dy * s, dx * s + dy * c
        ex = max(abs(lx) - self.half[0], 0.0)
        ey = max(abs(ly) - self.half[1], 0.0)
        ez = max(self.z0 - p[2], p[2] - self.z1, 0.0)
        return math.sqrt(ex * ex + ey * ey + ez * ez)

    def blocks(self, a, b, samples=40):
        """True when the segment a -> b passes through the box (sampled)."""
        for k in range(1, samples):
            t = k / samples
            p = tuple(a[i] + (b[i] - a[i]) * t for i in range(3))
            if self.distance(p) <= 0.0:
                return True
        return False


def obstacle_boxes(layout):
    """Boxes of every layout object and rack level (the things a camera must stay away from)."""
    boxes = []
    for o in layout["objects"]:
        z0 = o.get("elevation", 0.0)
        boxes.append(Box(o["id"], o["center"][0], o["center"][1], o["size"][0], o["size"][1],
                         o.get("rotation_deg", 0.0), z0, z0 + o["size"][2]))
    for rk in layout["site"].get("pipe_rack", []):
        top = max(rk.get("levels", [6.0])) + 1.0
        pl = rk["polyline"]
        for i in range(len(pl) - 1):
            (x0, y0), (x1, y1) = pl[i], pl[i + 1]
            ln = math.hypot(x1 - x0, y1 - y0)
            ang = math.degrees(math.atan2(y1 - y0, x1 - x0))
            boxes.append(Box(rk["id"], (x0 + x1) / 2, (y0 + y1) / 2, ln, rk["width"], ang, 0.0, top))
    return boxes


def min_clearance(boxes, p):
    best, who = 1e9, None
    for b in boxes:
        d = b.distance(p)
        if d < best:
            best, who = d, b.name
    return best, who


# ----------------------------------------------------------------------------
# Sampling
# ----------------------------------------------------------------------------


def frame_times(t0, t1):
    f0, f1 = int(math.ceil(t0 * FPS - 1e-9)), int(math.floor(t1 * FPS + 1e-9))
    return [f / FPS for f in range(f0, f1 + 1)]
