"""Shared helpers for the Blender pipeline: JSON loading, colours, timeline, easing.

Pure Python (no bpy import) so that compose.py can use it outside Blender.
"""

import json
import math
import os
from pathlib import Path

# Cut selection (read once): "v1" is the published 26 s video, "v2" follows the colour fronts (spec/video_v2.md),
# "v3" and "v4" are the v2 cut encoded from 1 s and 2 s later (less time on the paper plan): same scene, same
# rendered frames.
VARIANT = os.environ.get("GP3D_CUT", "v1")
TRIM_BY_VARIANT = {"v2": 0.0, "v3": 1.0, "v4": 2.0}  # video seconds cut at the start of the encoded video
if VARIANT not in ("v1", *TRIM_BY_VARIANT):
    raise ValueError(f"GP3D_CUT must be v1, v2, v3 or v4, got {VARIANT!r}")
CUT = "v2" if VARIANT in TRIM_BY_VARIANT else VARIANT

FPS = 30
MASTER_W, MASTER_H = 2160, 2700
FINAL_W, FINAL_H = 1080, 1350

# Sun (art direction): elevation 42 deg, true azimuth 135 deg (from the south east)
SUN_ELEVATION_DEG = 42.0
SUN_TRUE_AZIMUTH_DEG = 135.0

if CUT == "v2":
    DURATION_S = 39.5
    # Video time -> simulation time. Key 1 is the start of normal operation (boundary streams start at sim 4 s).
    # The follow shots run at about 10 to 13 simulated seconds per video second (spec/video_v2.md). Keys are set from
    # the front arrivals computed by fronts.py (python3 blender/check_camera.py prints them): gas front at the
    # synthesis loop at sim 102 s (12.5 s), then 5 s of wide view with everything flowing (sim 290 s at 17.5 s),
    # drain of the N2 line from the ASU trip (302.7 s) to the compressor (335 s), H2 front on h2_to_flare from
    # 360.9 to 398.9 s.
    TIMELINE_VIDEO = [0.0, 4.5, 12.5, 17.5, 18.3, 21.7, 23.5, 27.3, 28.5, 33.5, 37.5, 39.5]
    TIMELINE_SIM = [0.0, 4.0, 102.0, 290.0, 302.7, 335.0, 359.0, 399.0, 420.0, 800.0, 1600.0, 2400.0]
    START_FILL = "cascade"  # fronts.py: causal start-up fill
    TRIM_START_S = TRIM_BY_VARIANT[VARIANT]  # the encoded video starts here
    PIPE_BUILD_WINDOW, PIPE_BUILD_DUR = (3.4, 4.45), 0.8  # video seconds: pipes are drawn before the first fill
    # Build-up of the plant (video seconds): paper wipe (start, end), paper hidden at, equipment rise (first start,
    # spread of the starts, duration), context rise (start, duration), rack rise (start, duration)
    FRONT_GLOW, FRONT_GLOW_WIDTH = 3.5, 3.2  # emission peak and half width (m) of the band at the head front
    PIPE_MIN_D, FOLLOWED_MIN_D = 0.6, 0.9  # minimum rendered pipe diameter, and for the followed streams (m)
    FOLLOWED_STREAMS = ("ng_feed", "desulf_to_reformer", "reformed_gas", "shifted_gas", "h2_to_syngas_comp",
                        "nh3_syngas", "n2_to_syngas_comp", "h2_to_flare")
    BUILD = {"wipe": (2.5, 3.9), "paper_hide": 4.1, "equip": (2.7, 0.9, 0.9), "context": (3.0, 0.8), "rack": (3.1, 0.9)}
else:
    DURATION_S = 26.0
    # Contract section 5: video time -> simulation time
    TIMELINE_VIDEO = [0.0, 6.0, 10.0, 11.5, 16.0, 21.0, 24.0, 26.0]
    TIMELINE_SIM = [0.0, 0.0, 240.0, 300.0, 370.0, 1100.0, 1600.0, 2400.0]
    START_FILL = "order"  # fixed start per fluid, in process order
    TRIM_START_S = 0.0
    PIPE_BUILD_WINDOW, PIPE_BUILD_DUR = (4.3, 5.9), 1.0
    FRONT_GLOW, FRONT_GLOW_WIDTH = 0.0, 2.4  # v1: no highlight at the front
    PIPE_MIN_D, FOLLOWED_MIN_D, FOLLOWED_STREAMS = 0.5, 0.5, ()
    BUILD = {"wipe": (2.5, 4.4), "paper_hide": 4.6, "equip": (2.9, 2.0, 1.1), "context": (3.2, 1.0), "rack": (3.6, 1.2)}
N_FRAMES = int(round(FPS * DURATION_S))  # frames 0 .. N_FRAMES - 1
TRIM_FRAMES = int(round(FPS * TRIM_START_S))  # frames rendered but cut from the encoded videos
OP_START_S = TIMELINE_VIDEO[1]  # video time at which normal operation starts (v1: 6.0 s)

FLUID_COLORS = {
    "air": "#9CCBEA", "o2": "#4DB6B0", "n2": "#2F6BD8", "natural_gas": "#D4A12A",
    "fuel_gas": "#B9783A", "syngas": "#D9967A", "h2": "#D8382E", "nh3_syngas": "#C25FB3",
    "nh3": "#8A4FD0", "steam": "#C9CDD2", "water": "#4FA36A",
}
NEUTRAL_PIPE = "#B9BCBF"

# Order in which fluids fill their pipes during normal start (storyboard 6 to 10 s)
FILL_ORDER = ["air", "n2", "o2", "natural_gas", "fuel_gas", "syngas", "h2", "nh3_syngas", "nh3",
              "steam", "water"]


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_to_linear(h, alpha=1.0):
    r, g, b = hex_to_rgb(h)
    return (srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b), alpha)


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def lerp(a, b, t):
    return a + (b - a) * t


def smoothstep(x):
    x = clamp(x)
    return x * x * (3.0 - 2.0 * x)


def ease_io(x):
    return smoothstep(x)


def ease_out(x):
    x = clamp(x)
    return 1.0 - (1.0 - x) ** 3


def interp(xs, ys, x):
    """Piecewise linear interpolation, clamped at both ends."""
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    lo, hi = 0, len(xs) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if xs[mid] <= x:
            lo = mid
        else:
            hi = mid
    t = (x - xs[lo]) / (xs[hi] - xs[lo]) if xs[hi] != xs[lo] else 0.0
    return ys[lo] + (ys[hi] - ys[lo]) * t


def sim_of_video(t):
    """Simulation seconds at video time t (timeline of the selected cut)."""
    return interp(TIMELINE_VIDEO, TIMELINE_SIM, t)


def video_of_sim(s):
    """Video seconds at simulation time s (the last video time when the key is flat, except at the start)."""
    if s <= TIMELINE_SIM[1]:
        return TIMELINE_VIDEO[1]
    return interp(TIMELINE_SIM[1:], TIMELINE_VIDEO[1:], s)


class Scenario:
    """Thin wrapper around scenario.json with interpolated lookups."""

    def __init__(self, data):
        self.data = data
        self.t = data["time"]["t"]
        self.duration = data["time"]["duration_s"]
        self.events = {e["id"]: e for e in data.get("events", [])}
        self.gauges = {g["id"]: g for g in data.get("gauges", [])}

    def stream_flow(self, sid):
        st = self.data["streams"].get(sid)
        return st["mass_flow_t_h"] if st else None

    def stream_ref(self, sid):
        """Reference flow for normalisation: design flow, else the series peak."""
        st = self.data["streams"].get(sid)
        if not st:
            return 1.0
        ref = float(st.get("design_mass_flow_t_h") or 0.0)
        peak = max(st["mass_flow_t_h"]) if st["mass_flow_t_h"] else 0.0
        if ref <= 0.0:
            ref = peak
        return max(ref, 1e-9)

    def unit(self, uid, key):
        u = self.data.get("units", {}).get(uid)
        return u.get(key) if u else None

    def at(self, series, sim_t):
        return interp(self.t, series, sim_t)

    def event_video_time(self, eid, default=None):
        ev = self.events.get(eid)
        return video_of_sim(ev["t"]) if ev else default


def fr_number(x, digits=1):
    """French decimal formatting: comma as separator."""
    s = f"{x:.{digits}f}".replace(".", ",")
    return s


NBSP = " "


def visual_diameter(d, sid=None):
    """Rendered pipe diameter: a bit above the sized diameter, with a minimum so that pipes read in wide shots.
    v2: a higher minimum for the streams the camera follows (`sid` in FOLLOWED_STREAMS)."""
    v = max(1.15 * float(d), PIPE_MIN_D)
    if sid in FOLLOWED_STREAMS:
        v = max(v, FOLLOWED_MIN_D)
    return v


# Contract 4b: densities used when scenario.json carries none (kg/m3 at the design point)
DEFAULT_DENSITY = {"h2": 2.0, "n2": 25.0, "syngas": 8.0, "nh3_syngas": 25.0, "natural_gas": 20.0, "fuel_gas": 20.0,
                   "steam": 15.0, "air": 12.0, "o2": 20.0, "nh3": 640.0, "water": 990.0}
DEFAULT_PHASE = {"nh3": "liquid", "water": "liquid"}
FRONT_K = 4.0  # fronts travel at real velocity / K (contract 4b)
UTILITY_FLUIDS = ("water", "steam")
UTILITY_STREAMS = ("air_to_iapa",)
