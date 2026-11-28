"""Pipes: one swept mesh per route, one material per route, colour fills driven by scenario.json.

The material shows a coloured section between `tail` and `head` (metres along the route, animated by
keyframes): the colour fills from the source to the destination when a stream starts and drains the
same way when it stops. Nothing runs along the pipe: no dots, no dashes.
"""

import bpy

import materials as M
from animutil import key_series, key_socket, thin
from common import (FLUID_COLORS, FPS, FRONT_GLOW, FRONT_GLOW_WIDTH, NEUTRAL_PIPE, OP_START_S, PIPE_BUILD_DUR, PIPE_BUILD_WINDOW, clamp,
                    hex_to_linear, video_of_sim, visual_diameter)
from fronts import EDGE
from geom import circle_profile, fillet, sweep
from mesh_builder import mesh_from_arrays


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
    if FRONT_GLOW > 0.0:
        # v2: a soft bright band at the visible edge of the head, so that the front reads from 40 m
        def mnode(op, a, b, clamp=False):
            n = nt.nodes.new("ShaderNodeMath")
            n.operation = op
            for i, v in enumerate((a, b)):
                if isinstance(v, (int, float)):
                    n.inputs[i].default_value = v
                else:
                    nt.links.new(v, n.inputs[i])
            n.use_clamp = clamp
            return n.outputs[0]

        d_edge = mnode("ABSOLUTE", mnode("SUBTRACT", pos.outputs[0], mnode("SUBTRACT", head.outputs[0], 0.5 * EDGE)), 0.0)
        band = mnode("SUBTRACT", 1.0, mnode("DIVIDE", d_edge, FRONT_GLOW_WIDTH), clamp=True)
        band = mnode("MULTIPLY", band, band)
        gate = mnode("MULTIPLY", mnode("GREATER_THAN", head.outputs[0], 0.0), mnode("LESS_THAN", head.outputs[0], length - 0.3))
        glow = mnode("MULTIPLY", mnode("MULTIPLY", band, gate), FRONT_GLOW)
        nt.links.new(mnode("ADD", em.outputs[0], glow), bsdf.inputs["Emission Strength"])
    else:
        nt.links.new(em.outputs[0], bsdf.inputs["Emission Strength"])
    # build-up: the pipe is drawn from the source up to `draw`
    vis = nt.nodes.new("ShaderNodeMath")
    vis.operation = "LESS_THAN"
    nt.links.new(pos.outputs[0], vis.inputs[0])
    nt.links.new(draw.outputs[0], vis.inputs[1])
    nt.links.new(vis.outputs[0], bsdf.inputs["Alpha"])
    mat["export"] = {"color": FLUID_COLORS[fluid], "roughness": 0.4, "metallic": 0.1, "pipe": True}
    return mat


def pipe_route(route, diameter):
    corner = max(0.6, 2.5 * diameter)
    pts = fillet(route["points"], corner, n=6)
    return pts


def build_pipe(coll, route, scenario, order_index, n_routes, front=None, build_window=None, build_dur=None):
    sid = route["stream"]
    fluid = route["fluid"]
    diameter = visual_diameter(route["diameter"], sid)
    pts = pipe_route(route, diameter)
    verts, faces, fuvs, length = sweep(pts, circle_profile(diameter / 2.0, 14))
    me = mesh_from_arrays("pipe_" + sid, verts, faces, mat_names=[], face_uvs=fuvs, smooth=True)
    mat = make_pipe_material(f"fluid_{fluid}_{sid}", fluid, length)
    me.materials.append(mat)
    ob = bpy.data.objects.new("pipe_" + sid, me)
    coll.objects.link(ob)
    ob["stream"] = sid
    ob["route_length"] = length
    animate_pipe(mat, sid, length, scenario, order_index, n_routes, front,
                 build_window or PIPE_BUILD_WINDOW, build_dur or PIPE_BUILD_DUR)
    return ob


def sim_frame(s):
    """Video frame of a simulation time (0 maps to the start of normal operation)."""
    return frame_of(video_of_sim(s) if s > 0 else OP_START_S)


def _frame_keys(keys):
    """fronts.py keys (sim_s, metres, frame_offset) -> sorted, de-duplicated (frame, metres)."""
    res = [((0 if s is None else sim_frame(s) + df), v) for (s, v, df) in keys]
    res.sort(key=lambda kv: kv[0])
    return _dedupe(res)


def animate_pipe(mat, sid, length, scenario, order_index, n_routes, front, build_window, build_dur):
    nt = mat.node_tree
    draw = nt.nodes["draw"].outputs[0]
    head = nt.nodes["head"].outputs[0]
    tail = nt.nodes["tail"].outputs[0]
    inten = nt.nodes["intensity"].outputs[0]
    # build up along the rack
    t0 = build_window[0] + (build_window[1] - build_window[0] - build_dur) * order_index / max(1, n_routes - 1)
    t1 = t0 + build_dur
    key_series(draw, [(0, 0.0), (frame_of(t0), 0.0), (frame_of(t1), length + 0.5)])
    if scenario is None:
        key_series(head, [(0, -EDGE)])
        return
    flow = scenario.stream_flow(sid)
    if flow is None:
        return
    ref = scenario.stream_ref(sid)
    times = scenario.t
    # colour fronts: computed in simulation time by fronts.py (shared with the camera)
    key_series(head, thin(_frame_keys(front.head), 0.02))
    key_series(tail, thin(_frame_keys(front.tail), 0.02))
    # intensity: proportional to the flow, 0 to 0.5, mapped to video time
    ik = [(0, 0.0), (frame_of(OP_START_S) - 1, 0.0)]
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
