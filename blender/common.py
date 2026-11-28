"""Shared helpers for the Blender pipeline: JSON loading, colours, timeline, easing.

Pure Python (no bpy import) so that compose.py can use it outside Blender.
"""

import json
import math
from pathlib import Path

FPS = 30
DURATION_S = 26.0
N_FRAMES = int(round(FPS * DURATION_S))  # frames 0 .. N_FRAMES - 1
MASTER_W, MASTER_H = 2160, 2700
FINAL_W, FINAL_H = 1080, 1350

# Sun (art direction): elevation 42 deg, true azimuth 135 deg (from the south east)
SUN_ELEVATION_DEG = 42.0
SUN_TRUE_AZIMUTH_DEG = 135.0

# Contract section 5: video time -> simulation time
TIMELINE_VIDEO = [0.0, 6.0, 10.0, 11.5, 16.0, 21.0, 24.0, 26.0]
TIMELINE_SIM = [0.0, 0.0, 240.0, 300.0, 400.0, 1100.0, 1600.0, 2400.0]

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
    """Simulation seconds at video time t (contract section 5)."""
    return interp(TIMELINE_VIDEO, TIMELINE_SIM, t)


def video_of_sim(s):
    """Video seconds at simulation time s (the last video time when the key is flat, except at 0)."""
    if s <= 0.0:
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


def visual_diameter(d):
    """Rendered pipe diameter: a bit above the sized diameter, with a minimum so that pipes read in wide shots."""
    return max(1.15 * float(d), 0.5)


# Contract 4b: densities used when scenario.json carries none (kg/m3 at the design point)
DEFAULT_DENSITY = {"h2": 2.0, "n2": 25.0, "syngas": 8.0, "nh3_syngas": 25.0, "natural_gas": 20.0, "fuel_gas": 20.0,
                   "steam": 15.0, "air": 12.0, "o2": 20.0, "nh3": 640.0, "water": 990.0}
DEFAULT_PHASE = {"nh3": "liquid", "water": "liquid"}
FRONT_K = 4.0  # fronts travel at real velocity / K (contract 4b)
UTILITY_FLUIDS = ("water", "steam")
UTILITY_STREAMS = ("air_to_iapa",)
