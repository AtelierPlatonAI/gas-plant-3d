"""Pipes: one swept mesh per route, one material per route, colour fills driven by scenario.json.

The material shows a coloured section between `tail` and `head` (metres along the route, animated by
keyframes): the colour fills from the source to the destination when a stream starts and drains the
same way when it stops. Nothing runs along the pipe: no dots, no dashes.
"""

import math

import bpy

import materials as M
from animutil import key_series, key_socket, thin
from common import (DEFAULT_DENSITY, DEFAULT_PHASE, FRONT_K, UTILITY_FLUIDS, UTILITY_STREAMS, visual_diameter, FILL_ORDER, FLUID_COLORS, FPS, NEUTRAL_PIPE, hex_to_linear, sim_of_video, video_of_sim, clamp)
from geom import circle_profile, fillet, sweep
from mesh_builder import mesh_from_arrays

EDGE = 0.9  # softness of a front, metres
ON_THRESHOLD = 0.03


def frame_of(t):
    return t * FPS


def make_pipe_material(name, fluid, length):
    mat, nt, bsdf = M.new_mat(name)
    M.set_in(bsdf, "Roughness", 0.38)
    M.set_in(bsdf, "Metallic", 0.12)
    uv = nt.nodes.new("ShaderNodeUVMap")
    uv.uv_map = "UVMap"
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs["UV"], sep.inputs["Vector"])
    pos = nt.nodes.new("ShaderNodeMath")
    pos.operation = "MULTIPLY"
    nt.links.new(sep.outputs["X"], pos.inputs[0])
    pos.inputs[1].default_value = length

    def value(label, v):
        n = nt.nodes.new("ShaderNodeValue")
        n.name = label
        n.label = label
        n.outputs[0].default_value = v
        return n

    head = value("head", -EDGE)
    tail = value("tail", -EDGE)
    draw = value("draw", 0.0)
    inten = value("intensity", 0.0)
    # fill mask
    h1 = nt.nodes.new("ShaderNodeMath")
    h1.operation = "SUBTRACT"
    nt.links.new(head.outputs[0], h1.inputs[0])
    nt.links.new(pos.outputs[0], h1.inputs[1])
    h2 = nt.nodes.new("ShaderNodeMath")
    h2.operation = "DIVIDE"
    nt.links.new(h1.outputs[0], h2.inputs[0])
    h2.inputs[1].default_value = EDGE
    h2.use_clamp = True
    t1 = nt.nodes.new("ShaderNodeMath")
    t1.operation = "SUBTRACT"
    nt.links.new(pos.outputs[0], t1.inputs[0])
    nt.links.new(tail.outputs[0], t1.inputs[1])
    t2 = nt.nodes.new("ShaderNodeMath")
    t2.operation = "DIVIDE"
    nt.links.new(t1.outputs[0], t2.inputs[0])
    t2.inputs[1].default_value = EDGE
    t2.use_clamp = True
    mask = nt.nodes.new("ShaderNodeMath")
    mask.operation = "MULTIPLY"
    nt.links.new(h2.outputs[0], mask.inputs[0])
    nt.links.new(t2.outputs[0], mask.inputs[1])
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    nt.links.new(mask.outputs[0], M.sock(mx, "Factor_Float"))
    M.sock(mx, "A_Color").default_value = hex_to_linear(NEUTRAL_PIPE)
    M.sock(mx, "B_Color").default_value = hex_to_linear(FLUID_COLORS[fluid])
    nt.links.new(M.sock(mx, "Result_Color"), bsdf.inputs["Base Color"])
    # emission = fluid colour * mask * intensity
    em = nt.nodes.new("ShaderNodeMath")
    em.operation = "MULTIPLY"
    nt.links.new(mask.outputs[0], em.inputs[0])
    nt.links.new(inten.outputs[0], em.inputs[1])
    bsdf.inputs["Emission Color"].default_value = hex_to_linear(FLUID_COLORS[fluid])
    nt.links.new(em.outputs[0], bsdf.inputs["Emission Strength"])
    # build-up: the pipe is drawn from the source up to `draw`
    vis = nt.nodes.new("ShaderNodeMath")
    vis.operation = "LESS_THAN"
    nt.links.new(pos.outputs[0], vis.inputs[0])
    nt.links.new(draw.outputs[0], vis.inputs[1])
    nt.links.new(vis.outputs[0], bsdf.inputs["Alpha"])
    mat["export"] = {"color": FLUID_COLORS[fluid], "roughness": 0.4, "metallic": 0.1, "pipe": True}
    return mat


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


def pipe_route(route, diameter):
    corner = max(0.6, 2.5 * diameter)
    pts = fillet(route["points"], corner, n=6)
    return pts


def build_pipe(coll, route, scenario, order_index, n_routes, build_window=(4.3, 5.9)):
    sid = route["stream"]
    fluid = route["fluid"]
    diameter = visual_diameter(route["diameter"])
    pts = pipe_route(route, diameter)
    verts, faces, fuvs, length = sweep(pts, circle_profile(diameter / 2.0, 14))
    me = mesh_from_arrays("pipe_" + sid, verts, faces, mat_names=[], face_uvs=fuvs, smooth=True)
    mat = make_pipe_material(f"fluid_{fluid}_{sid}", fluid, length)
    me.materials.append(mat)
    ob = bpy.data.objects.new("pipe_" + sid, me)
    coll.objects.link(ob)
    ob["stream"] = sid
    ob["route_length"] = length
    animate_pipe(mat, sid, fluid, length, scenario, order_index, n_routes, build_window, float(route["diameter"]))
    return ob


def physics(sid, fluid, scenario):
    """(density kg/m3, phase) of a stream: scenario.json when present, else defaults by fluid."""
    st = scenario.data["streams"].get(sid, {}) if scenario is not None else {}
    rho = st.get("density_kg_m3") or DEFAULT_DENSITY.get(fluid, 10.0)
    phase = st.get("phase") or DEFAULT_PHASE.get(fluid, "gas")
    return float(rho), phase


def fill_order_start_sim(fluid):
    """Start of the first fill (simulation seconds, inside the 0 to 240 s of the start-up window), process order."""
    order = {f: i for i, f in enumerate(FILL_ORDER)}
    i = order.get(fluid, len(FILL_ORDER) - 1)
    return 8.0 + 14.0 * i


def sim_frame(s):
    """Video frame of a simulation time (0 maps to the start of normal operation, 6 s)."""
    return frame_of(video_of_sim(s) if s > 0 else 6.0)


def animate_pipe(mat, sid, fluid, length, scenario, order_index, n_routes, build_window, nominal_d=0.3):
    nt = mat.node_tree
    draw = nt.nodes["draw"].outputs[0]
    head = nt.nodes["head"].outputs[0]
    tail = nt.nodes["tail"].outputs[0]
    inten = nt.nodes["intensity"].outputs[0]
    # build up along the rack
    t0 = build_window[0] + (build_window[1] - build_window[0] - 1.0) * order_index / max(1, n_routes - 1)
    t1 = t0 + 1.0
    key_series(draw, [(0, 0.0), (frame_of(t0), 0.0), (frame_of(t1), length + 0.5)])
    if scenario is None:
        key_series(head, [(0, -EDGE)])
        return
    flow = scenario.stream_flow(sid)
    if flow is None:
        return
    ref = scenario.stream_ref(sid)
    times = scenario.t
    rho, phase = physics(sid, fluid, scenario)
    area = math.pi * nominal_d ** 2 / 4.0
    v_design = ref * 1000.0 / 3600.0 / (rho * area)  # m/s, design point
    top = length + EDGE
    utility = fluid in UTILITY_FLUIDS or sid in UTILITY_STREAMS
    step = 2.0  # simulation seconds per sub-step of the front integration
    ivs = on_intervals(flow, times, ref)
    hk, tk = [(0, -EDGE)], [(0, -EDGE)]
    for (s_on, s_off) in ivs:
        initial = s_on <= 0.0
        if initial and utility:
            hk.append((0, top))  # utilities are already full when the plant appears
            pos_head, s_cur = top, None
        else:
            s_start = fill_order_start_sim(fluid) if initial else s_on
            f_s = sim_frame(s_start)
            hk.append((f_s - 1, -EDGE))
            tk.append((f_s - 1, -EDGE))
            hk.append((f_s, -EDGE))
            pos_head, s_cur = 0.0, s_start
        s_end = s_off if s_off is not None else times[-1]
        # fill: front at real velocity / K, in simulation time
        while s_cur is not None and pos_head < top and s_cur < times[-1]:
            q = scenario.at(flow, s_cur) if s_cur <= s_end else 0.0
            v = max(q, 0.15 * ref) if s_cur <= s_end else 0.0
            vel = v * 1000.0 / 3600.0 / (rho * area) / FRONT_K
            if vel <= 0.0:
                break
            pos_head = min(top, pos_head + vel * step)
            s_cur += step
            hk.append((sim_frame(s_cur), pos_head))
        if s_off is not None:
            # drain: the colour leaves from the source at the design velocity / K
            s_cur, pos_tail = s_off, -EDGE
            tk.append((sim_frame(s_off), -EDGE))
            vel = v_design / FRONT_K
            while pos_tail < top and s_cur < times[-1] + 600:
                pos_tail = min(top, pos_tail + vel * step)
                s_cur += step
                tk.append((sim_frame(s_cur), pos_tail))
                if s_cur > times[-1]:
                    break
    for keys in (hk, tk):
        keys.sort(key=lambda kv: kv[0])
    key_series(head, thin(_dedupe(hk), 0.02))
    key_series(tail, thin(_dedupe(tk), 0.02))
    # intensity: proportional to the flow, 0 to 0.5, mapped to video time
    ik = [(0, 0.0), (frame_of(6.0) - 1, 0.0)]
    for s, v in zip(times, flow):
        ik.append((sim_frame(s), 0.5 * clamp(v / ref)))
    key_series(inten, thin(_dedupe(ik), 2e-3))


def _dedupe(keys):
    out = []
    for f, v in keys:
        if out and abs(out[-1][0] - f) < 1e-6:
            out[-1] = (f, v)
        else:
            out.append((f, v))
    return out
