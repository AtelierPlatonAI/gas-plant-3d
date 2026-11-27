"""Pipes: one swept mesh per route, one material per route, colour fills driven by scenario.json.

The material shows a coloured section between `tail` and `head` (metres along the route, animated by
keyframes): the colour fills from the source to the destination when a stream starts and drains the
same way when it stops. Nothing runs along the pipe: no dots, no dashes.
"""

import math

import bpy

import materials as M
from animutil import key_series, key_socket, thin
from common import (visual_diameter, FILL_ORDER, FLUID_COLORS, FPS, NEUTRAL_PIPE, hex_to_linear, sim_of_video, video_of_sim, clamp)
from geom import circle_profile, fillet, sweep
from mesh_builder import mesh_from_arrays

EDGE = 0.9  # softness of a front, metres
FILL_MAX_S = 2.4  # a start-up fill never takes longer than this (video seconds)
EVENT_MAX_S = 3.0  # fill or drain after an event never takes longer than this
SPEED = 25.0  # m per video second when the route is short enough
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
    animate_pipe(mat, sid, fluid, length, scenario, order_index, n_routes, build_window)
    return ob


def start_offset(fluid):
    """Start time (video s) of the first fill of a fluid: process order, between 6.0 and 8.4 s."""
    order = {f: i for i, f in enumerate(FILL_ORDER)}
    i = order.get(fluid, len(FILL_ORDER) - 1)
    return 6.0 + 2.4 * i / max(1, len(FILL_ORDER) - 1)


def animate_pipe(mat, sid, fluid, length, scenario, order_index, n_routes, build_window):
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
    ivs = on_intervals(flow, times, ref)
    top = length + EDGE
    hk, tk = [(0, -EDGE)], [(0, -EDGE)]
    for k, (s_on, s_off) in enumerate(ivs):
        if s_on <= 0.0:
            t_on = start_offset(fluid)
            dur = clamp(length / SPEED, 0.5, FILL_MAX_S)
        else:
            t_on = video_of_sim(s_on)
            dur = clamp(length / SPEED, 0.5, EVENT_MAX_S)
        f_on = frame_of(t_on)
        # reset (the pipe is empty here)
        hk.append((f_on - 1, -EDGE))
        tk.append((f_on - 1, -EDGE))
        hk.append((f_on, -EDGE))
        hk.append((f_on + frame_of(dur), top))
        if s_off is not None:
            t_off = video_of_sim(s_off)
            f_off = max(frame_of(t_off), f_on + frame_of(dur) * 0.3)
            ddur = clamp(length / SPEED, 0.5, EVENT_MAX_S)
            tk.append((f_off, -EDGE))
            tk.append((f_off + frame_of(ddur), top))
            if f_off + frame_of(ddur) > hk[-1][0]:
                hk.append((f_off + frame_of(ddur), top))
    # keep keys strictly increasing and remove duplicates
    for keys in (hk, tk):
        keys.sort(key=lambda kv: kv[0])
    key_series(head, thin(_dedupe(hk)))
    key_series(tail, thin(_dedupe(tk)))
    # intensity: proportional to the flow, 0 to 0.5, mapped to video time
    ik = [(0, 0.0)]
    t_first = 6.0
    ik.append((frame_of(t_first) - 1, 0.0))
    for s, v in zip(times, flow):
        tv = video_of_sim(s) if s > 0 else t_first
        if s <= 0:
            ik.append((frame_of(t_first), 0.5 * clamp(v / ref)))
            continue
        ik.append((frame_of(tv), 0.5 * clamp(v / ref)))
    key_series(inten, thin(_dedupe(ik), 2e-3))


def _dedupe(keys):
    out = []
    for f, v in keys:
        if out and abs(out[-1][0] - f) < 1e-6:
            out[-1] = (f, v)
        else:
            out.append((f, v))
    return out
