"""Colour fronts along the pipes, in simulation seconds and metres. Pure Python (no bpy, no mathutils).

Used by pipes.py (shader keys of every pipe) and by story.py (v2 camera), so that the camera tracks exactly
the front that is rendered.

A stream is filled from its source end to its destination end by a front (head) that travels at the real
velocity / FRONT_K (contract 4b), and it drains the same way (tail). Lengths are those of the rendered pipe:
the route polyline rounded at its corners (`fillet_py` mirrors `geom.fillet`).

Start of a first fill (streams that already flow at t = 0):
  - "order" (cut v1): a fixed start per fluid, in process order (`fill_order_start_sim`).
  - "cascade" (cut v2): causal. Utilities (water, steam, air_to_iapa) are full from the start. A stream leaving a
    boundary node (`IN_*`) starts at `BOUNDARY_START_S`. Any other stream starts when its source unit is
    ready: the unit is ready when every process feed that enters it has been filled up to the end of its route.
    Two refinements of the plain "earliest arrival" rule, both needed to keep the story causal:
      * fuel and start-up streams (`role` fuel or startup) do not trigger anything: burner gas arriving in the
        reformer does not make reformed gas;
      * a unit that mixes feeds (the syngas compressor receives N2 and H2) waits for all of them, except for
        feeds that come from its own recycle loop (strongly connected component), which would deadlock.
    A stream whose source unit never becomes ready, or that carries no flow, is never filled.

Drain (the colour leaves from the source end, tail at the design velocity / FRONT_K):
  - v1: when the flow falls under ON_THRESHOLD of its reference.
  - v2: when the unit at one end of the stream stops (`units.<unit>.running` falls under UNIT_STOP_LEVEL), so that
    the drain of the nitrogen line starts at the air separation trip (300 s) and not 55 s later, when the
    flow has already vanished.

Key convention: a key is (sim_s, metres, frame_offset). sim_s is None for "frame 0". The frame of a key is
`sim_frame(sim_s) + frame_offset` (see pipes.py).
"""

import math

from common import (DEFAULT_DENSITY, DEFAULT_PHASE, FILL_ORDER, FRONT_K, UTILITY_FLUIDS, UTILITY_STREAMS, interp,
                    visual_diameter)

EDGE = 0.9  # softness of a front, metres
ON_THRESHOLD = 0.03
STEP_S = 2.0  # simulation seconds per sub-step of the front integration
BOUNDARY_START_S = 4.0  # v2: streams that leave a boundary node start here
MIN_FLOW_FRACTION = 0.15  # a front never travels slower than at 15 % of the design flow
NON_TRIGGER_ROLES = ("fuel", "startup")
UNIT_STOP_LEVEL = 0.98  # a unit counts as stopped when its `running` series falls under this level


# ----------------------------------------------------------------------------
# Geometry (pure Python mirror of geom.fillet)
# ----------------------------------------------------------------------------


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _len(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def fillet_py(points, radius, n=6):
    """Round the corners of a 3D polyline with quadratic Beziers (same algorithm as geom.fillet)."""
    pts = [tuple(float(c) for c in p) for p in points]
    clean = [pts[0]]
    for p in pts[1:]:
        if _len(_sub(p, clean[-1])) > 1e-4:
            clean.append(p)
    pts = clean
    if len(pts) < 3:
        return pts
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        a, b, c = pts[i - 1], pts[i], pts[i + 1]
        d1, d2 = _sub(a, b), _sub(c, b)
        l1, l2 = _len(d1), _len(d2)
        d1n = tuple(x / l1 for x in d1)
        d2n = tuple(x / l2 for x in d2)
        if abs(sum(d1n[k] * d2n[k] for k in range(3))) > 0.999:
            out.append(b)
            continue
        rr = min(radius, 0.45 * l1, 0.45 * l2)
        p0 = tuple(b[k] + d1n[k] * rr for k in range(3))
        p2 = tuple(b[k] + d2n[k] * rr for k in range(3))
        for k in range(n + 1):
            t = k / n
            out.append(tuple((1 - t) ** 2 * p0[j] + 2 * t * (1 - t) * b[j] + t * t * p2[j] for j in range(3)))
    out.append(pts[-1])
    res = [out[0]]
    for p in out[1:]:
        if _len(_sub(p, res[-1])) > 1e-5:
            res.append(p)
    return res


class Route:
    """Filleted polyline of a route with arc length lookups (the rendered pipe, u * length = metres)."""

    def __init__(self, route):
        self.sid = route["stream"]
        self.fluid = route["fluid"]
        self.nominal_d = float(route["diameter"])
        vd = visual_diameter(self.nominal_d, self.sid)
        corner = max(0.6, 2.5 * vd)
        self.pts = fillet_py(route["points"], corner, n=6)
        self.cum = [0.0]
        for i in range(1, len(self.pts)):
            self.cum.append(self.cum[-1] + _len(_sub(self.pts[i], self.pts[i - 1])))
        self.length = self.cum[-1] or 1.0

    def point_at(self, m):
        """3D point at `m` metres along the route (clamped to the ends)."""
        m = min(max(m, 0.0), self.length)
        lo, hi = 0, len(self.cum) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if self.cum[mid] <= m:
                lo = mid
            else:
                hi = mid
        seg = self.cum[hi] - self.cum[lo]
        f = (m - self.cum[lo]) / seg if seg > 0 else 0.0
        a, b = self.pts[lo], self.pts[hi]
        return tuple(a[k] + (b[k] - a[k]) * f for k in range(3))


# ----------------------------------------------------------------------------
# Flow helpers
# ----------------------------------------------------------------------------


def on_intervals(flow, times, ref):
    """List of [t_on, t_off or None] in simulation seconds where flow / ref exceeds ON_THRESHOLD."""
    thr = ON_THRESHOLD * ref
    res = []
    on = flow[0] > thr
    cur = [times[0], None] if on else None
    for i in range(1, len(flow)):
        a, b = flow[i - 1], flow[i]
        if not on and b > thr:
            frac = (thr - a) / (b - a) if b != a else 0.0
            cur = [times[i - 1] + frac * (times[i] - times[i - 1]), None]
            on = True
        elif on and b <= thr:
            frac = (a - thr) / (a - b) if b != a else 0.0
            cur[1] = times[i - 1] + frac * (times[i] - times[i - 1])
            res.append(cur)
            cur = None
            on = False
    if on:
        res.append(cur)
    return res


def physics(sid, fluid, scenario):
    """(density kg/m3, phase) of a stream: scenario.json when present, else defaults by fluid."""
    st = scenario.data["streams"].get(sid, {}) if scenario is not None else {}
    rho = st.get("density_kg_m3") or DEFAULT_DENSITY.get(fluid, 10.0)
    phase = st.get("phase") or DEFAULT_PHASE.get(fluid, "gas")
    return float(rho), phase


def fill_order_start_sim(fluid):
    """v1: start of the first fill (simulation seconds, inside the 0 to 240 s of the start-up window)."""
    order = {f: i for i, f in enumerate(FILL_ORDER)}
    i = order.get(fluid, len(FILL_ORDER) - 1)
    return 8.0 + 14.0 * i


def _dedupe(keys):
    out = []
    for k in keys:
        if out and out[-1][0] == k[0] and out[-1][2] == k[2]:
            out[-1] = k
        else:
            out.append(k)
    return out


# ----------------------------------------------------------------------------
# One stream
# ----------------------------------------------------------------------------


class StreamFront:
    def __init__(self, route, scenario, fluid):
        self.route = route
        self.sid = route.sid
        self.fluid = fluid
        self.length = route.length
        self.top = route.length + EDGE
        self.scenario = scenario
        self.flow = scenario.stream_flow(self.sid) if scenario is not None else None
        self.has_flow = self.flow is not None
        self.utility = fluid in UTILITY_FLUIDS or self.sid in UTILITY_STREAMS
        if self.has_flow:
            self.times = scenario.t
            self.ref = scenario.stream_ref(self.sid)
            self.rho, self.phase = physics(self.sid, fluid, scenario)
            area = math.pi * route.nominal_d ** 2 / 4.0
            self.area = area
            self.v_design = self.ref * 1000.0 / 3600.0 / (self.rho * area)  # m/s, design point
            self.ivs = on_intervals(self.flow, self.times, self.ref)
        else:
            self.ivs = []
        self.head = [(None, -EDGE, 0)]
        self.tail = [(None, -EDGE, 0)]
        self.start = None  # sim seconds of the first fill (None: never filled, or full from the start)
        self.arrival = None  # sim seconds when the head first reaches the end of the route

    @property
    def initial_on(self):
        return bool(self.ivs) and self.ivs[0][0] <= 0.0

    def fill(self, s_start, s_end, record=None):
        """Integrate the head from the source at `s_start`. Returns (pos_head, s_cur). `record` receives keys."""
        pos_head, s_cur = 0.0, s_start
        while pos_head < self.top and s_cur < self.times[-1]:
            q = self.scenario.at(self.flow, s_cur) if s_cur <= s_end else 0.0
            v = max(q, MIN_FLOW_FRACTION * self.ref) if s_cur <= s_end else 0.0
            vel = v * 1000.0 / 3600.0 / (self.rho * self.area) / FRONT_K
            if vel <= 0.0:
                break
            pos_head = min(self.top, pos_head + vel * STEP_S)
            s_cur += STEP_S
            if record is not None:
                record.append((s_cur, pos_head, 0))
        return pos_head, s_cur

    def arrival_if_started(self, s_start):
        """Simulation time at which the head reaches the end when the first fill starts at s_start."""
        if not self.ivs:
            return None
        s_end = self.ivs[0][1] if self.ivs[0][1] is not None else self.times[-1]
        pos, s_cur = self.fill(s_start, s_end)
        return s_cur if pos >= self.top else None

    def build(self, s_start_initial, drain_start=None):
        """Compute head and tail keys. `s_start_initial`: start of the first fill when the stream flows at t = 0
        (None when it never starts). `drain_start`: simulation time at which the first drain starts (default:
        the end of the on interval)."""
        if not self.has_flow:
            return
        hk, tk = self.head, self.tail
        for (s_on, s_off) in self.ivs:
            initial = s_on <= 0.0
            if initial and self.utility:
                hk.append((None, self.top, 0))
                pos_head, s_cur = self.top, None
            else:
                if initial:
                    if s_start_initial is None:
                        continue
                    s_start = s_start_initial
                else:
                    s_start = s_on
                if self.start is None:
                    self.start = s_start
                hk.append((s_start, -EDGE, -1))
                tk.append((s_start, -EDGE, -1))
                hk.append((s_start, -EDGE, 0))
                s_end = s_off if s_off is not None else self.times[-1]
                pos_head, s_cur = self.fill(s_start, s_end, hk)
                if pos_head >= self.top and self.arrival is None:
                    self.arrival = s_cur
            if s_off is not None:
                # drain: the colour leaves from the source at the design velocity / K
                s_drain = s_off if drain_start is None else max(s_on, min(s_off, drain_start))
                s_cur, pos_tail = s_drain, -EDGE
                tk.append((s_drain, -EDGE, 0))
                vel = self.v_design / FRONT_K
                while pos_tail < self.top and s_cur < self.times[-1] + 600:
                    pos_tail = min(self.top, pos_tail + vel * STEP_S)
                    s_cur += STEP_S
                    tk.append((s_cur, pos_tail, 0))
                    if s_cur > self.times[-1]:
                        break
        self.head = _dedupe(sorted(hk, key=_key_order))
        self.tail = _dedupe(sorted(tk, key=_key_order))

    # Interpolated positions, in sim seconds (camera use). The visible edge of the head is EDGE / 2 behind `head`.
    def _series(self, keys):
        pts = [(k[0], k[1]) for k in keys if k[0] is not None and k[2] == 0]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return xs, ys

    def head_m(self, sim_s):
        xs, ys = self._series(self.head)
        return interp(xs, ys, sim_s) - EDGE / 2 if xs else -EDGE

    def tail_m(self, sim_s):
        xs, ys = self._series(self.tail)
        return interp(xs, ys, sim_s) + EDGE / 2 if xs else -EDGE


def _key_order(k):
    """Sort by time (frame 0 keys first), then by frame offset."""
    return (-1e18 if k[0] is None else k[0], k[2])


# ----------------------------------------------------------------------------
# The whole plant
# ----------------------------------------------------------------------------


def _scc(nodes, edges):
    """Tarjan strongly connected components. edges: list of (a, b). Returns {node: component id}."""
    adj = {n: [] for n in nodes}
    for a, b in edges:
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, [])
    index, low, on, stack, comp, cnt = {}, {}, set(), [], {}, [0]

    def strong(v):
        index[v] = low[v] = cnt[0]
        cnt[0] += 1
        stack.append(v)
        on.add(v)
        for w in adj[v]:
            if w not in index:
                strong(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            while True:
                w = stack.pop()
                on.discard(w)
                comp[w] = v
                if w == v:
                    break

    for v in list(adj):
        if v not in index:
            strong(v)
    return comp


def cascade_starts(fronts, graph_streams, boundary_start=BOUNDARY_START_S):
    """Causal start of the first fill of every stream that flows at t = 0 (see the module docstring).

    Returns ({stream id: start sim s or None}, {unit: ready sim s})."""
    info = {s["id"]: s for s in graph_streams}
    process = {sid for sid, f in fronts.items() if f.has_flow and f.initial_on and not f.utility}
    trigger = {sid for sid in process if info[sid].get("role") not in NON_TRIGGER_ROLES}
    comp = _scc({info[sid]["from"] for sid in trigger} | {info[sid]["to"] for sid in trigger},
                [(info[sid]["from"], info[sid]["to"]) for sid in trigger])
    feeds = {}
    for sid in trigger:
        feeds.setdefault(info[sid]["to"], []).append(sid)
    required = {}
    for unit, fl in feeds.items():
        outside = [sid for sid in fl if comp.get(info[sid]["from"]) != comp.get(unit)]
        required[unit] = outside or fl
    ready = {s["from"]: boundary_start for s in graph_streams if s["from"].startswith("IN_")}
    starts, arrival = {}, {}
    pending = set(process)
    progress = True
    while progress:
        progress = False
        for sid in sorted(pending):
            src = info[sid]["from"]
            if src in ready:
                starts[sid] = ready[src]
                arrival[sid] = fronts[sid].arrival_if_started(ready[src])
                pending.discard(sid)
                progress = True
        for unit, req in required.items():
            if unit in ready:
                continue
            if all(arrival.get(sid) is not None for sid in req):
                ready[unit] = max(arrival[sid] for sid in req)
                progress = True
    return {sid: starts.get(sid) for sid in process}, ready


def compute_fronts(layout, graph, scenario, start_fill="order"):
    """{stream id: StreamFront} for every route of the layout, keys in simulation seconds."""
    fronts = {}
    for rt in layout["routes"]:
        fronts[rt["stream"]] = StreamFront(Route(rt), scenario, rt["fluid"])
    starts, drain = {}, {}
    if start_fill == "cascade":
        starts, _ = cascade_starts(fronts, graph["streams"])
        stops = unit_stop_times(scenario)
        for st in graph["streams"]:
            stop = [stops[u] for u in (st["from"], st["to"]) if u in stops]
            if stop:
                drain[st["id"]] = min(stop)
    for sid, f in fronts.items():
        if start_fill == "cascade":
            f.build(starts.get(sid), drain.get(sid))
        else:
            f.build(fill_order_start_sim(f.fluid))
    return fronts


def unit_stop_times(scenario):
    """{unit: simulation time at which its `running` series first falls under UNIT_STOP_LEVEL} (units that stop)."""
    res = {}
    if scenario is None:
        return res
    for uid, u in scenario.data.get("units", {}).items():
        run = u.get("running")
        if not run:
            continue
        for i in range(1, len(run)):
            if run[i - 1] >= UNIT_STOP_LEVEL > run[i]:
                frac = (run[i - 1] - UNIT_STOP_LEVEL) / (run[i - 1] - run[i])
                res[uid] = scenario.t[i - 1] + frac * (scenario.t[i] - scenario.t[i - 1])
                break
    return res


def summary(fronts):
    """Text table of the fills (debug)."""
    rows = []
    for sid, f in sorted(fronts.items(), key=lambda kv: (kv[1].start is None, kv[1].start or 0.0)):
        rows.append(f"{sid:24s} L={f.length:6.1f} m  start={f.start}  arrival={f.arrival}")
    return "\n".join(rows)
