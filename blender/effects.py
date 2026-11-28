"""Simulation driven effects: H2 flare flame, ambient vaporiser fog, cooling tower plume.

All effects are blended (soft) shaders on simple meshes; nothing stays visible when its driver is 0:
the amount and the alpha reach 0 and the objects are hidden from the render.
"""

import math
import random

import bpy
from mathutils import Vector

import materials as M
from animutil import key_series, key_socket, thin
from common import DURATION_S, FPS, N_FRAMES, clamp, hex_to_linear, interp, video_of_sim
from mesh_builder import p_lathe, mesh_from_arrays, p_ellipsoid

WIND = Vector((0.707, 0.707, 0.0))  # toward plant north east (art direction)
FLAME_MAX_LEN = 12.0


def set_blended(mat):
    try:
        mat.surface_render_method = "BLENDED"
    except Exception:
        pass
    mat.use_transparent_shadow = True if hasattr(mat, "use_transparent_shadow") else None


def no_shadow(ob):
    ob.visible_shadow = False
    ob.visible_glossy = False


# ----------------------------------------------------------------------------
# Flame
# ----------------------------------------------------------------------------


def make_flame_material(name="mat_flame"):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(mix.outputs[0], o.inputs["Surface"])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])
    # edge factor from the angle between normal and view (0 centre, 1 silhouette)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    nt.links.new(geo.outputs["Normal"], dot.inputs[0])
    nt.links.new(geo.outputs["Incoming"], dot.inputs[1])
    ab = nt.nodes.new("ShaderNodeMath")
    ab.operation = "ABSOLUTE"
    nt.links.new(dot.outputs["Value"], ab.inputs[0])
    edge = nt.nodes.new("ShaderNodeMath")
    edge.operation = "SUBTRACT"
    edge.inputs[0].default_value = 1.0
    nt.links.new(ab.outputs[0], edge.inputs[1])
    # animated noise (4D, W keyed linearly in time)
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.noise_dimensions = "4D"
    nz.inputs["Scale"].default_value = 1.6
    nz.inputs["Detail"].default_value = 3.0
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    key_socket(nz.inputs["W"], 0, 0.0)
    key_socket(nz.inputs["W"], N_FRAMES, 7.0)
    # colour: pale yellow white core, faint blue edges
    cm = nt.nodes.new("ShaderNodeMix")
    cm.data_type = "RGBA"
    cp = nt.nodes.new("ShaderNodeMath")
    cp.operation = "POWER"
    nt.links.new(edge.outputs[0], cp.inputs[0])
    cp.inputs[1].default_value = 1.6
    nt.links.new(cp.outputs[0], M.sock(cm, "Factor_Float"))
    M.sock(cm, "A_Color").default_value = hex_to_linear("#FFFDF2")
    M.sock(cm, "B_Color").default_value = hex_to_linear("#6F9BFF")
    nt.links.new(M.sock(cm, "Result_Color"), em.inputs["Color"])
    em.inputs["Strength"].default_value = 5.0
    # alpha: soft edge, fades toward the tip and the base, modulated by the noise
    a1 = nt.nodes.new("ShaderNodeMath")
    a1.operation = "SUBTRACT"
    a1.inputs[0].default_value = 1.0
    nt.links.new(edge.outputs[0], a1.inputs[1])
    a2 = nt.nodes.new("ShaderNodeMath")
    a2.operation = "POWER"
    nt.links.new(a1.outputs[0], a2.inputs[0])
    a2.inputs[1].default_value = 1.2
    # tip fade: 1 - z^2
    z2 = nt.nodes.new("ShaderNodeMath")
    z2.operation = "POWER"
    nt.links.new(sep.outputs["Z"], z2.inputs[0])
    z2.inputs[1].default_value = 2.2
    tf = nt.nodes.new("ShaderNodeMath")
    tf.operation = "SUBTRACT"
    tf.inputs[0].default_value = 1.0
    nt.links.new(z2.outputs[0], tf.inputs[1])
    tf.use_clamp = True
    nmap = nt.nodes.new("ShaderNodeMapRange")
    nmap.inputs["From Min"].default_value = 0.35
    nmap.inputs["From Max"].default_value = 0.65
    nmap.inputs["To Min"].default_value = 0.55
    nmap.inputs["To Max"].default_value = 1.0
    nmap.clamp = True
    nt.links.new(nz.outputs["Fac"], nmap.inputs["Value"])
    m1 = nt.nodes.new("ShaderNodeMath")
    m1.operation = "MULTIPLY"
    nt.links.new(a2.outputs[0], m1.inputs[0])
    nt.links.new(tf.outputs[0], m1.inputs[1])
    m2 = nt.nodes.new("ShaderNodeMath")
    m2.operation = "MULTIPLY"
    nt.links.new(m1.outputs[0], m2.inputs[0])
    nt.links.new(nmap.outputs["Result"], m2.inputs[1])
    m3 = nt.nodes.new("ShaderNodeMath")
    m3.operation = "MULTIPLY"
    nt.links.new(m2.outputs[0], m3.inputs[0])
    m3.inputs[1].default_value = 0.85
    # overall amount from the object alpha (keyed with the flame level)
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    m4 = nt.nodes.new("ShaderNodeMath")
    m4.operation = "MULTIPLY"
    nt.links.new(m3.outputs[0], m4.inputs[0])
    nt.links.new(oi.outputs["Alpha"], m4.inputs[1])
    nt.links.new(m4.outputs[0], mix.inputs[0])
    set_blended(mat)
    return mat


def make_glow_material(name="mat_flame_glow", alpha=0.11):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = hex_to_linear("#FFE9B8")
    em.inputs["Strength"].default_value = 1.6
    nt.links.new(mix.outputs[0], o.inputs["Surface"])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    nt.links.new(geo.outputs["Normal"], dot.inputs[0])
    nt.links.new(geo.outputs["Incoming"], dot.inputs[1])
    ab = nt.nodes.new("ShaderNodeMath")
    ab.operation = "ABSOLUTE"
    nt.links.new(dot.outputs["Value"], ab.inputs[0])
    pw = nt.nodes.new("ShaderNodeMath")
    pw.operation = "POWER"
    nt.links.new(ab.outputs[0], pw.inputs[0])
    pw.inputs[1].default_value = 4.5
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    m2 = nt.nodes.new("ShaderNodeMath")
    m2.operation = "MULTIPLY"
    nt.links.new(pw.outputs[0], m2.inputs[0])
    nt.links.new(oi.outputs["Alpha"], m2.inputs[1])
    m3 = nt.nodes.new("ShaderNodeMath")
    m3.operation = "MULTIPLY"
    nt.links.new(m2.outputs[0], m3.inputs[0])
    m3.inputs[1].default_value = alpha
    nt.links.new(m3.outputs[0], mix.inputs[0])
    set_blended(mat)
    return mat


def flame_mesh():
    prof = [(0.0, 0.0)]
    n = 16
    for i in range(1, n):
        z = i / n
        r = 0.5 * (math.sin(math.pi * z ** 0.62) ** 0.85) * (1.0 - 0.25 * z)
        prof.append((max(r, 0.01), z))
    prof.append((0.0, 1.0))
    v, f = p_lathe(prof, 18)
    return mesh_from_arrays("flame", v, f, mat_names=["mat_flame"], smooth=True)


def p_ellipsoid_mesh():
    v, f = p_ellipsoid(1.0, 1.0, 1.0, seg=16, rings=10)
    return mesh_from_arrays("flame_glow", v, f, smooth=True)


def flicker(t, seed):
    return (0.5 * math.sin(2.1 * t + seed) + 0.3 * math.sin(3.7 * t + 2 * seed) + 0.2 * math.sin(6.3 * t + 3 * seed))


def add_flame(coll, tip_empty, name, level_keys, pilot=0.0, seed=0.0):
    """level_keys: list of (video seconds, level 0..1). The flame grows from the tip empty."""
    mat = bpy.data.materials.get("mat_flame") or make_flame_material()
    ob = bpy.data.objects.new(name, flame_mesh())
    coll.objects.link(ob)
    ob.parent = tip_empty
    no_shadow(ob)
    ob.rotation_mode = "XYZ"
    ob.show_instancer_for_render = True
    glow = bpy.data.objects.new(name + "_glow", p_ellipsoid_mesh())
    coll.objects.link(glow)
    glow.parent = tip_empty
    no_shadow(glow)
    glow.data.materials.append(bpy.data.materials.get("mat_flame_glow") or make_glow_material())
    # light
    ld = bpy.data.lights.new(name + "_light", "POINT")
    ld.color = (1.0, 0.82, 0.55)
    ld.energy = 0.0
    ld.shadow_soft_size = 1.0
    ld.use_shadow = False
    lo = bpy.data.objects.new(name + "_light", ld)
    coll.objects.link(lo)
    lo.parent = tip_empty
    lo.location = (0, 0, 4.0)
    ts = [k[0] for k in level_keys]
    lv = [k[1] for k in level_keys]
    f_prev_on = False
    for fr in range(0, N_FRAMES + 1):
        t = fr / FPS
        lvl = max(pilot, interp(ts, lv, t))
        on = lvl > 0.012
        if not on and not f_prev_on and fr % 8 and fr != N_FRAMES:
            continue
        L = FLAME_MAX_LEN * (lvl ** 0.6) if lvl > pilot else 0.0
        if pilot and lvl <= pilot + 1e-6:
            L = 2.2
        fl = 1.0 + 0.07 * flicker(t, seed) if on else 1.0
        w = (1.0 + 1.5 * min(1.0, lvl)) * (1.0 + 0.04 * flicker(t * 1.7, seed + 1.0)) if on else 0.01
        if pilot and lvl <= pilot + 1e-6:
            w = 0.7
        ob.scale = (max(w, 0.001), max(w, 0.001), max(L * fl, 0.001))
        ob.keyframe_insert("scale", frame=fr)
        ob.color = (1, 1, 1, 1.0 if on else 0.0)
        ob.keyframe_insert("color", index=3, frame=fr)
        gw = max(w * 3.4, 0.001)
        glow.scale = (gw, gw, max(L * 0.55, 0.001))
        glow.keyframe_insert("scale", frame=fr)
        glow.location = (0, 0, L * 0.5)
        glow.keyframe_insert("location", index=2, frame=fr)
        glow.color = (1, 1, 1, 1.0 if on else 0.0)
        glow.keyframe_insert("color", index=3, frame=fr)
        ld.energy = 3500.0 * min(1.0, lvl) if on else 0.0
        ld.keyframe_insert("energy", frame=fr)
        lo.location = (0, 0, max(1.0, L * 0.4))
        lo.keyframe_insert("location", index=2, frame=fr)
        f_prev_on = on
    return ob


# ----------------------------------------------------------------------------
# Flame v2: seen from 20 to 35 m (cut v2). A clean gas flare flame in daylight: a full body that breaks into three
# flickering tongues at the top, a hotter core, a warm halo, three small pilot flames. The flame is made of flat
# cards that face the camera (a locked track around the flame axis), because the silhouette is drawn by the shader
# and has to read the same from every side. The rig leans downwind.
#
# Colour along the height (v = 0 at the burner, 1 at the longest tongue): pale yellow white near the exit, warm
# yellow in the body, pale orange toward the tongue tips (alpha falling), faint blue only over the first 14 %.
# ----------------------------------------------------------------------------

FLAME_RAMP = [(0.00, "#FFF1B0"), (0.14, "#FFDF62"), (0.34, "#FFCB30"), (0.58, "#FFB32C"), (0.80, "#FF9A28"),
              (1.00, "#F58724")]
FLAME_BLUE = "#7EA6FF"
BILLBOARDS = []  # pivots that face the camera; the target is set once the camera exists (set_billboard_target)


def set_billboard_target(cam):
    """Point the locked track of every flame card pivot at the camera (called after the camera is built)."""
    for ob in BILLBOARDS:
        for c in ob.constraints:
            if c.type == "LOCKED_TRACK":
                c.target = cam


class _Graph:
    """Small helper to write shader node graphs as expressions (floats or sockets as operands)."""

    def __init__(self, nt):
        self.nt = nt

    def _feed(self, node, idx, x):
        if x is None:
            return
        if isinstance(x, (int, float)):
            node.inputs[idx].default_value = x
        else:
            self.nt.links.new(x, node.inputs[idx])

    def math(self, op, a=None, b=None, c=None, clamp=False):
        n = self.nt.nodes.new("ShaderNodeMath")
        n.operation = op
        for i, x in enumerate((a, b, c)):
            self._feed(n, i, x)
        n.use_clamp = clamp
        return n.outputs[0]

    def add(self, a, b):
        return self.math("ADD", a, b)

    def sub(self, a, b):
        return self.math("SUBTRACT", a, b)

    def mul(self, a, b, clamp=False):
        return self.math("MULTIPLY", a, b, clamp=clamp)

    def div(self, a, b, clamp=False):
        return self.math("DIVIDE", a, b, clamp=clamp)

    def pw(self, a, b):
        return self.math("POWER", a, b)

    def mx(self, a, b):
        return self.math("MAXIMUM", a, b)

    def mn(self, a, b):
        return self.math("MINIMUM", a, b)

    def ab(self, a):
        return self.math("ABSOLUTE", a)

    def sin(self, a):
        return self.math("SINE", a)

    def sat(self, a):
        return self.math("ADD", a, 0.0, clamp=True)

    def smooth(self, x, lo, hi):
        """Smoothstep of x between lo and hi (floats or sockets), 0 to 1."""
        n = self.nt.nodes.new("ShaderNodeMapRange")
        n.interpolation_type = "SMOOTHSTEP"
        n.clamp = True
        self._feed(n, 0, x)
        self._feed(n, 1, lo)
        self._feed(n, 2, hi)
        n.inputs[3].default_value = 0.0
        n.inputs[4].default_value = 1.0
        return n.outputs["Result"]

    def lerp(self, a, b, f):
        return self.add(a, self.mul(self.sub(b, a), f))

    def noise(self, vec, scale, detail=3.0, rough=0.55):
        n = self.nt.nodes.new("ShaderNodeTexNoise")
        n.noise_dimensions = "3D"
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = rough
        self.nt.links.new(vec, n.inputs["Vector"])
        return n.outputs["Fac"]

    def xyz(self, x, y, z):
        n = self.nt.nodes.new("ShaderNodeCombineXYZ")
        for i, c in enumerate((x, y, z)):
            self._feed(n, i, c)
        return n.outputs["Vector"]

    def ramp(self, fac, stops):
        n = self.nt.nodes.new("ShaderNodeValToRGB")
        cr = n.color_ramp
        cr.interpolation = "LINEAR"
        while len(cr.elements) < len(stops):
            cr.elements.new(0.5)
        for el, (pos, hx) in zip(cr.elements, stops):
            el.position = pos
            el.color = hex_to_linear(hx)
        self.nt.links.new(fac, n.inputs["Fac"])
        return n.outputs["Color"]


def _flame_material_base(name):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    return mat, nt, _Graph(nt)


def _time_value(nt, name="time"):
    """Value node equal to the video time in seconds (two keys, linear)."""
    tv = nt.nodes.new("ShaderNodeValue")
    tv.name = name
    key_socket(tv.outputs[0], 0, 0.0)
    key_socket(tv.outputs[0], N_FRAMES, N_FRAMES / FPS)
    return tv.outputs[0]


def _flame_colour(g, v, edge, strength_hot, strength_cool, blue_mix=0.8, warm_edge=0.12, dq=None):
    """Emission colour and strength from the height v and the distance to the axis `edge` (0 to 1): the heat
    coordinate q = v + warm_edge * edge (+ dq, a turbulence offset) goes along FLAME_RAMP; faint blue only at the
    very base (v < 0.14)."""
    q = g.add(v, g.mul(g.pw(edge, 1.2), warm_edge))
    if dq is not None:
        q = g.add(q, dq)
    col = g.ramp(g.sat(g.div(q, 1.35)), FLAME_RAMP)
    blue_w = g.mul(g.pw(g.sat(g.sub(1.0, g.div(v, 0.15))), 1.2), g.mul(g.add(0.6, g.mul(edge, 0.4)), blue_mix))
    mixn = g.nt.nodes.new("ShaderNodeMix")
    mixn.data_type = "RGBA"
    g.nt.links.new(blue_w, M.sock(mixn, "Factor_Float"))
    g.nt.links.new(col, M.sock(mixn, "A_Color"))
    M.sock(mixn, "B_Color").default_value = hex_to_linear(FLAME_BLUE)
    strength = g.lerp(strength_hot, strength_cool, g.smooth(q, 0.0, 1.0))
    return M.sock(mixn, "Result_Color"), strength


def _emission_output(nt, g, colour, strength, alpha):
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(colour, em.inputs["Color"])
    g._feed(em, 1, strength)
    nt.links.new(mix.outputs[0], o.inputs["Surface"])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(alpha, mix.inputs[0])


def make_flame_body_material(name, seed=0.0, tongues=True, width=0.58, body_top=0.66, soft=0.016, noise_amp=0.62,
                             strength=(2.6, 1.3), gain=1.0, heat_noise=0.7, height_scale=1.0):
    """Blended emission material of a flame card (UV: u across, v along the flame, 0 at the burner).
    Silhouette: a full bulb up to `body_top` (fraction of the length) and, when `tongues`, three tongues (long,
    medium, short) that start inside the body and end in a point at v = 0.7 to 1.0, flickering in height and
    swaying. A noise scrolling upward displaces the silhouette sideways and mottles the alpha. Object Info alpha
    is the on/off amount."""
    mat, nt, g = _flame_material_base(name)
    uv = nt.nodes.new("ShaderNodeUVMap")
    uv.uv_map = "UVMap"
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs["UV"], sep.inputs["Vector"])
    x = g.mul(g.sub(sep.outputs["X"], 0.5), 2.0)
    v = sep.outputs["Y"]
    tm = _time_value(nt)
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    # sideways turbulence, scrolling upward, larger toward the top
    vec = g.xyz(g.add(g.mul(x, 1.3), seed * 3.1), g.sub(g.mul(v, 1.7), g.mul(tm, 1.25)), g.add(g.mul(tm, 0.22), seed))
    fac = g.noise(vec, 1.0)
    wob = g.mul(g.mul(g.sub(fac, 0.5), noise_amp), g.add(0.25, g.mul(v, 0.9)))
    vec_f = g.xyz(g.add(g.mul(x, 3.2), seed * 2.3 + 5.0), g.sub(g.mul(v, 5.5), g.mul(tm, 2.6)), g.mul(tm, 0.4))
    wob_f = g.mul(g.mul(g.sub(g.noise(vec_f, 1.0, detail=2.0), 0.5), 0.22), g.add(0.3, g.mul(v, 0.9)))
    xd = g.add(g.add(x, wob), wob_f)
    axd = g.ab(xd)
    # body: bulb sin(pi (v / top)^0.7) ^ 0.8, widest near 0.37 * top
    vb = g.mn(g.div(v, body_top), 1.0)
    bulb = g.pw(g.mx(g.sin(g.mul(g.pw(g.mx(vb, 1e-4), 0.7), math.pi)), 0.0), 0.8)
    # (centre, start v, height, half width, flicker rate, phase) of the long, medium and short tongues
    tongue_set = ((0.02, 0.30, 0.90, 0.28, 1.7, 0.0), (-0.28, 0.30, 0.74, 0.23, 2.3, 2.1), (0.29, 0.30, 0.62, 0.22, 2.9, 4.0))

    def silhouette(soft_):
        """Union of the body and the tongues, 0 outside and 1 inside; `soft_` is the width of the border."""
        half = g.mx(g.mul(bulb, width), g.mul(g.sub(1.0, g.smooth(v, 0.0, 0.3)), 0.2))  # a floor: the burner exit
        m = g.mul(g.sat(g.div(g.sub(half, axd), soft_)), g.smooth(v, 0.0, 0.025))
        if not tongues:
            return m
        for (xc0, vs, hh, tw0, rate, ph) in tongue_set:
            ph += seed
            hk = g.mul(hh, g.add(1.0, g.mul(g.sin(g.add(g.mul(tm, rate), ph)), 0.10)))
            sk = g.sat(g.div(g.sub(v, vs), g.sub(hk, vs)))
            twk = g.mul(g.mul(g.pw(g.sub(1.0, sk), 0.8), tw0), g.smooth(v, vs - 0.12, vs))
            xk = g.add(g.mul(g.add(1.0, g.mul(sk, 0.35)), xc0),
                       g.mul(g.mul(g.sin(g.add(g.mul(tm, rate * 0.8), ph + 1.3)), 0.07), sk))
            mk = g.sat(g.div(g.sub(twk, g.ab(g.sub(xd, xk))), soft_))
            mk = g.mul(mk, g.sub(1.0, g.mul(sk, 0.5)))  # alpha falls toward the tip
            m = g.mx(m, mk)
        return m

    mask = silhouette(soft)
    inner = silhouette(0.30)  # wide border: 1 minus it is the distance to the silhouette, for the colour
    # mottling of the alpha, stronger toward the top
    vec2 = g.xyz(g.add(g.mul(x, 3.6), seed * 1.7 + 11.0), g.sub(g.mul(v, 2.2), g.mul(tm, 1.8)), g.mul(tm, 0.3))
    tex = g.noise(vec2, 1.0, detail=2.0)
    mott = g.sat(g.add(1.0, g.mul(g.sub(tex, 0.55), g.mul(g.add(0.2, g.mul(v, 1.0)), 1.6))))
    top_fade = g.sub(1.0, g.mul(g.smooth(v, 0.55, 1.0), 0.25))
    alpha = g.mul(g.mul(g.mul(g.mul(mask, mott), top_fade), gain), oi.outputs["Alpha"], clamp=True)
    edge = g.sat(g.sub(1.0, inner))
    colour, strg = _flame_colour(g, g.mul(v, height_scale), edge, strength[0], strength[1],
                                 dq=g.mul(g.sub(tex, 0.5), heat_noise))
    _emission_output(nt, g, colour, strg, alpha)
    set_blended(mat)
    return mat


def make_flame_halo_material(name, color="#FFC070", strength=1.0, gain=0.45):
    """Additive warm halo (a soft radial glow), so that the flame reads as a light source against the sky. It adds
    light instead of covering the background, and has no effect where the card is transparent."""
    mat, nt, g = _flame_material_base(name)
    uv = nt.nodes.new("ShaderNodeUVMap")
    uv.uv_map = "UVMap"
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs["UV"], sep.inputs["Vector"])
    ux = g.mul(g.sub(sep.outputs["X"], 0.5), 2.0)
    vy = g.mul(g.sub(sep.outputs["Y"], 0.5), 2.0)
    r2 = g.add(g.mul(ux, ux), g.mul(vy, vy))
    fall = g.pw(g.sat(g.sub(1.0, g.pw(r2, 0.5))), 2.4)
    low = g.smooth(sep.outputs["Y"], 0.27, 0.45)  # nothing below the burner
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    amount = g.mul(g.mul(g.mul(fall, low), gain), oi.outputs["Alpha"])
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    add = nt.nodes.new("ShaderNodeAddShader")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = hex_to_linear(color)
    nt.links.new(g.mul(amount, strength), em.inputs["Strength"])
    nt.links.new(tr.outputs[0], add.inputs[0])
    nt.links.new(em.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], o.inputs["Surface"])
    set_blended(mat)
    return mat


def flame_sheet_mesh(name, rows=1, bend=0.0):
    """Vertical plane in the xz plane: x from -0.5 to 0.5, z from 0 to 1, UV (u across, v along). `bend` shifts
    the axis toward +x as bend * z^2 (mesh units)."""
    verts, faces, fuvs = [], [], []
    for j in range(rows + 1):
        z = j / rows
        dx = bend * z * z
        verts.append((-0.5 + dx, 0.0, z))
        verts.append((0.5 + dx, 0.0, z))
    for j in range(rows):
        a, b, c, d = 2 * j, 2 * j + 1, 2 * j + 3, 2 * j + 2
        faces.append((a, b, c, d))
        v0, v1 = j / rows, (j + 1) / rows
        fuvs.append([(0.0, v0), (1.0, v0), (1.0, v1), (0.0, v1)])
    return mesh_from_arrays(name, verts, faces, mat_names=[], face_uvs=fuvs, smooth=True)


def flame_pilot_mesh(name):
    return flame_layer_mesh(name, 0.5, 0.55, 0.3, rings=12, seg=10)


def flame_layer_mesh(name, r_max, power, taper, rings=22, seg=20, wobble=0.0, bend=0.0):
    """Teardrop (lathe) along z in 0..1: r(z) = r_max sin(pi z^power)^0.9 (1 - taper z). `bend` shifts the axis
    toward +x as bend * z^2 (mesh units)."""
    prof = [(0.0, 0.0)]
    for i in range(1, rings):
        z = i / rings
        r = r_max * (math.sin(math.pi * z ** power) ** 0.9) * (1.0 - taper * z)
        r *= 1.0 + wobble * math.sin(9.0 * z)
        prof.append((max(r, 0.01), z))
    prof.append((0.0, 1.0))
    v, f = p_lathe(prof, seg)
    if bend:
        v = [(x + bend * z * z, y, z) for (x, y, z) in v]
    return mesh_from_arrays(name, v, f, mat_names=[], smooth=True)


def make_pilot_material(name, seed=0.0):
    """Pilot flame (lathe teardrop, object z in 0 to 1): the same warm gradient as the main flame, soft edges."""
    mat, nt, g = _flame_material_base(name)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])
    z = g.sat(sep.outputs["Z"])
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    nt.links.new(geo.outputs["Normal"], dot.inputs[0])
    nt.links.new(geo.outputs["Incoming"], dot.inputs[1])
    facing = g.ab(dot.outputs["Value"])
    edge = g.sub(1.0, facing)
    tm = _time_value(nt)
    vec = g.xyz(g.mul(sep.outputs["X"], 3.0), g.mul(sep.outputs["Y"], 3.0), g.sub(g.mul(z, 3.0), g.mul(tm, 1.6)))
    fac = g.noise(vec, 1.0, detail=2.0)
    flick = g.sat(g.add(0.8, g.mul(g.sub(fac, 0.5), 0.9)))
    soft = g.pw(g.sat(g.sub(1.0, edge)), 1.0)
    tip = g.sub(1.0, g.mul(g.smooth(z, 0.45, 1.0), 0.55))
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    alpha = g.mul(g.mul(g.mul(g.mul(soft, tip), flick), 0.9), oi.outputs["Alpha"], clamp=True)
    colour, strg = _flame_colour(g, g.mul(z, 0.85), g.mul(edge, 0.8), 4.5, 2.4, blue_mix=0.5, warm_edge=0.2)
    _emission_output(nt, g, colour, strg, alpha)
    set_blended(mat)
    return mat


def add_flame_v2(coll, tip_empty, name, level_keys, pilots, seed=0.0, wind=WIND):
    """Hydrogen flame of the close-up: a camera facing envelope card (full body, three tongues), a smaller hotter
    core card, an additive warm halo card, three pilot flames on the burner and a warm point light. The whole rig
    leans 8 to 14 degrees toward the wind (plant north east). level_keys: list of (video seconds, level 0..1);
    length = FLAME_MAX_LEN * level ** 0.6 (12 m at level 1)."""
    s1 = seed % 7.0
    mat_env = make_flame_body_material("mat_flame_env", seed=s1, tongues=True, width=0.58, noise_amp=0.62,
                                       strength=(1.8, 1.05), gain=0.92)
    mat_core = make_flame_body_material("mat_flame_core", seed=s1 + 3.0, tongues=False, width=0.60, body_top=0.95,
                                        soft=0.06, noise_amp=0.25, strength=(3.4, 2.0), gain=0.7, heat_noise=0.25,
                                        height_scale=0.4)
    mat_halo = make_flame_halo_material("mat_flame_halo_v2")
    mat_pilot = make_pilot_material("mat_flame_pilot", seed + 7.0)
    rig = bpy.data.objects.new(name + "_rig", None)
    coll.objects.link(rig)
    rig.parent = tip_empty
    rig.rotation_mode = "AXIS_ANGLE"
    axis = (-wind.y, wind.x, 0.0)
    # pivot: turns about the flame axis to face the camera (locked track on the local z axis)
    pivot = bpy.data.objects.new(name + "_pivot", None)
    coll.objects.link(pivot)
    pivot.parent = rig
    con = pivot.constraints.new("LOCKED_TRACK")
    con.track_axis = "TRACK_Y"
    con.lock_axis = "LOCK_Z"
    BILLBOARDS.append(pivot)

    def mk(nm, mesh, mat, parent):
        ob = bpy.data.objects.new(nm, mesh)
        coll.objects.link(ob)
        ob.parent = parent
        no_shadow(ob)
        ob.data.materials.append(mat)
        return ob

    env = mk(name + "_env", flame_sheet_mesh(name + "_env"), mat_env, pivot)
    core = mk(name + "_core", flame_sheet_mesh(name + "_core"), mat_core, pivot)
    halo = mk(name + "_halo", flame_sheet_mesh(name + "_halo"), mat_halo, pivot)
    halo.location = (0.0, -0.6, 0.0)  # behind the flame, seen from the camera
    core.location = (0.0, 0.4, 0.0)
    pilot_obs = []
    for i, (px, py, pz) in enumerate(pilots):
        po = mk(f"{name}_pilot{i}", flame_pilot_mesh(f"{name}_pilot{i}"), mat_pilot, tip_empty)
        po.location = (px, py, pz)
        po.rotation_mode = "XYZ"
        r_p = max(1e-6, math.hypot(px, py))
        # lean 14 degrees toward the axis (pilots are angled inward to light the main flame)
        po.rotation_euler = (math.radians(14.0) * py / r_p, -math.radians(14.0) * px / r_p, 0.0)
        pilot_obs.append(po)
    ld = bpy.data.lights.new(name + "_light", "POINT")
    ld.color = (1.0, 0.80, 0.50)
    ld.energy = 0.0
    ld.shadow_soft_size = 1.0
    ld.use_shadow = False
    lo = bpy.data.objects.new(name + "_light", ld)
    coll.objects.link(lo)
    lo.parent = rig
    ts = [k[0] for k in level_keys]
    lv = [k[1] for k in level_keys]
    t_pilot = ts[1] if len(ts) > 1 else 0.0  # the pilots burn as soon as the plant runs
    prev_on = False
    for fr in range(0, N_FRAMES + 1):
        t = fr / FPS
        lvl = interp(ts, lv, t)
        on = lvl > 0.012
        pil_on = t >= t_pilot - 1e-6
        if not on and not prev_on and fr % 8 and fr != N_FRAMES:
            continue
        L = FLAME_MAX_LEN * (lvl ** 0.6) if on else 0.0
        fl = 1.0 + 0.06 * flicker(t, seed) + 0.03 * math.sin(7.3 * t + seed * 2.0) if on else 1.0
        w = (1.1 + 1.7 * min(1.0, lvl)) * (1.0 + 0.04 * flicker(t * 1.7, seed + 1.0)) if on else 0.01
        lean = math.radians(8.5 + 3.0 * min(1.0, lvl) + 2.0 * flicker(t * 0.6, seed + 2.0)) if on else 0.0
        rig.rotation_axis_angle = (lean, axis[0], axis[1], axis[2])
        rig.keyframe_insert("rotation_axis_angle", frame=fr)
        alpha = 1.0 if on else 0.0
        Le = max(L * fl * 1.1, 0.001)  # the longest tongue ends at 0.9 of the card (it flickers by 10 %)
        sw = max(w * 2.3, 0.001)  # card width: the body is 0.62 of half of it, about a third of the length
        env.scale = (sw, 1.0, Le)
        env.keyframe_insert("scale", frame=fr)
        env.color = (1, 1, 1, alpha)
        env.keyframe_insert("color", index=3, frame=fr)
        Lc = max(Le * 0.36 * (1.0 + 0.06 * flicker(t * 1.3, seed + 4.0)), 0.001)
        cw = max(sw * 0.34 * (1.0 + 0.04 * math.sin(2.9 * t + seed)), 0.001)
        core.scale = (cw, 1.0, Lc)
        core.keyframe_insert("scale", frame=fr)
        core.color = (1, 1, 1, alpha)
        core.keyframe_insert("color", index=3, frame=fr)
        hw, hh = max(sw * 1.7, 0.001), max(Le * 1.5, 0.001)
        halo.scale = (hw, 1.0, hh)
        halo.keyframe_insert("scale", frame=fr)
        halo.location = (0.0, -0.6, Le * 0.40 - hh * 0.5)
        halo.keyframe_insert("location", frame=fr)
        halo.color = (1, 1, 1, alpha)
        halo.keyframe_insert("color", index=3, frame=fr)
        ld.energy = 3500.0 * min(1.0, lvl) if on else 0.0
        ld.keyframe_insert("energy", frame=fr)
        lo.location = (0, 0, max(1.0, Le * 0.4))
        lo.keyframe_insert("location", index=2, frame=fr)
        for i, po in enumerate(pilot_obs):
            fp = 0.85 + 0.15 * math.sin(5.0 * t + 1.9 * i + seed)
            po.scale = (0.26 * fp, 0.26 * fp, 0.8 * fp) if pil_on else (0.001, 0.001, 0.001)
            po.keyframe_insert("scale", frame=fr)
            po.color = (1, 1, 1, 1.0 if pil_on else 0.0)
            po.keyframe_insert("color", index=3, frame=fr)
        prev_on = on
    return rig


# ----------------------------------------------------------------------------
# Fog and plume (puffs)
# ----------------------------------------------------------------------------


def make_puff_material(name, amount_keys=None, tint="#F6F8FA", base_alpha=0.5, soft=1.6):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    df = nt.nodes.new("ShaderNodeBsdfDiffuse")
    df.inputs["Color"].default_value = hex_to_linear(tint)
    nt.links.new(mix.outputs[0], o.inputs["Surface"])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(df.outputs[0], mix.inputs[2])
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    nt.links.new(geo.outputs["Normal"], dot.inputs[0])
    nt.links.new(geo.outputs["Incoming"], dot.inputs[1])
    ab = nt.nodes.new("ShaderNodeMath")
    ab.operation = "ABSOLUTE"
    nt.links.new(dot.outputs["Value"], ab.inputs[0])
    pw = nt.nodes.new("ShaderNodeMath")
    pw.operation = "POWER"
    nt.links.new(ab.outputs[0], pw.inputs[0])
    pw.inputs[1].default_value = soft
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 2.2
    nz.inputs["Detail"].default_value = 3.0
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    nm = nt.nodes.new("ShaderNodeMapRange")
    nm.inputs["From Min"].default_value = 0.25
    nm.inputs["From Max"].default_value = 0.8
    nm.inputs["To Min"].default_value = 0.3
    nm.inputs["To Max"].default_value = 1.0
    nm.clamp = True
    nt.links.new(nz.outputs["Fac"], nm.inputs["Value"])
    m1 = nt.nodes.new("ShaderNodeMath")
    m1.operation = "MULTIPLY"
    nt.links.new(pw.outputs[0], m1.inputs[0])
    nt.links.new(nm.outputs["Result"], m1.inputs[1])
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    m2 = nt.nodes.new("ShaderNodeMath")
    m2.operation = "MULTIPLY"
    nt.links.new(m1.outputs[0], m2.inputs[0])
    nt.links.new(oi.outputs["Alpha"], m2.inputs[1])
    amt = nt.nodes.new("ShaderNodeValue")
    amt.name = "amount"
    amt.outputs[0].default_value = 1.0
    m3 = nt.nodes.new("ShaderNodeMath")
    m3.operation = "MULTIPLY"
    nt.links.new(m2.outputs[0], m3.inputs[0])
    nt.links.new(amt.outputs[0], m3.inputs[1])
    m4 = nt.nodes.new("ShaderNodeMath")
    m4.operation = "MULTIPLY"
    nt.links.new(m3.outputs[0], m4.inputs[0])
    m4.inputs[1].default_value = base_alpha
    nt.links.new(m4.outputs[0], mix.inputs[0])
    if amount_keys:
        key_series(amt.outputs[0], thin(amount_keys, 1e-3))
    set_blended(mat)
    return mat


def puff_mesh():
    v, f = p_ellipsoid(1.0, 1.0, 0.8, seg=14, rings=8)
    return mesh_from_arrays("puff", v, f, smooth=True)


def add_puffs(coll, parent, mat, count, region, life_s, drift, rise, s0, s1, peak_alpha, seed,
              center=(0.0, 0.0, 0.0), duration_s=DURATION_S, stretch=(1.0, 1.0, 1.0), rot_z=0.0):
    """Looping puffs: each puff lives `life_s`, drifting by `drift` (Vector, m/s) and rising at `rise` m/s,
    growing from s0 to s1 and fading in and out. amount_at(t) in 0..1 skips puffs when the effect is off."""
    rnd = random.Random(seed)
    mesh = puff_mesh()
    objs = []
    for i in range(count):
        ob = bpy.data.objects.new(f"puff_{parent.name}_{i:02d}", mesh)
        ob.data.materials.clear()
        ob.data.materials.append(mat)
        coll.objects.link(ob)
        ob.parent = parent
        no_shadow(ob)
        ob.rotation_euler = (0.0, 0.0, math.radians(rot_z))
        phase = rnd.random() * life_s
        x = center[0] + rnd.uniform(-region[0], region[0])
        y = center[1] + rnd.uniform(-region[1], region[1])
        z = center[2] + rnd.uniform(0.0, region[2])
        t0 = -phase
        cycle = 0
        while t0 < duration_s + 0.1:
            t1 = t0 + life_s
            # start, fade in, fade out, end
            for (tt, ff, alpha) in ((t0, 0.0, 0.0), (t0 + 0.22 * life_s, 0.22, peak_alpha),
                                    (t0 + 0.7 * life_s, 0.7, peak_alpha * 0.55), (t1 - 1.0 / FPS, 1.0, 0.0)):
                fr = tt * FPS
                if fr < -life_s * FPS or fr > N_FRAMES + life_s * FPS:
                    continue
                p = Vector((x, y, z)) + drift * (ff * life_s) + Vector((0, 0, rise * ff * life_s))
                ob.location = p
                ob.keyframe_insert("location", frame=fr)
                sc = s0 + (s1 - s0) * ff
                ob.scale = (sc * stretch[0], sc * stretch[1], sc * stretch[2])
                ob.keyframe_insert("scale", frame=fr)
                ob.color = (1, 1, 1, alpha)
                ob.keyframe_insert("color", index=3, frame=fr)
            t0 = t1
            cycle += 1
            # new random start for the next cycle
            x = center[0] + rnd.uniform(-region[0], region[0])
            y = center[1] + rnd.uniform(-region[1], region[1])
            z = center[2] + rnd.uniform(0.0, region[2])
        objs.append(ob)
    return objs
