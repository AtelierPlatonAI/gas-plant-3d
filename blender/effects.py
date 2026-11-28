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
# Flame v2: seen from 20 to 35 m (cut v2). Crossed flame sheets with a turbulent, upward scrolling silhouette
# (envelope and core), three pilot flames, a halo and a warm light. The rig leans downwind.
# ----------------------------------------------------------------------------


def make_flame_sheet_material(name, core_hex, edge_hex, strength, gain, width=0.62, taper=0.30, amp=1.0, soft=0.38,
                              noise_x=1.7, noise_y=2.3, speed=1.6, edge_pow=1.3, tip_pow=1.7, base_blue=0.55):
    """Blended emission material of a flame sheet (plane with UV: u across, v along the flame, 0 at the burner).
    The silhouette is a teardrop (half width `width` in -1..1 units) displaced by a noise that scrolls upward
    with time (keyed `scroll` value, `speed` noise units per second), larger toward the tip. Colour: pale
    yellow white core to a faint blue edge, blue at the root. Alpha fades toward the tip; Object Info alpha is the
    on/off amount and Object Info random decorrelates the sheets."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    N = nt.nodes.new
    L = nt.links.new

    def math_node(op, a=None, b=None, clamp=False):
        n = N("ShaderNodeMath")
        n.operation = op
        if a is not None and not isinstance(a, (int, float)):
            L(a, n.inputs[0])
        elif a is not None:
            n.inputs[0].default_value = a
        if b is not None and not isinstance(b, (int, float)):
            L(b, n.inputs[1])
        elif b is not None:
            n.inputs[1].default_value = b
        n.use_clamp = clamp
        return n.outputs[0]

    o = N("ShaderNodeOutputMaterial")
    mix = N("ShaderNodeMixShader")
    tr = N("ShaderNodeBsdfTransparent")
    em = N("ShaderNodeEmission")
    L(mix.outputs[0], o.inputs["Surface"])
    L(tr.outputs[0], mix.inputs[1])
    L(em.outputs[0], mix.inputs[2])
    uv = N("ShaderNodeUVMap")
    uv.uv_map = "UVMap"
    sep = N("ShaderNodeSeparateXYZ")
    L(uv.outputs["UV"], sep.inputs["Vector"])
    u, v = sep.outputs["X"], sep.outputs["Y"]
    x = math_node("MULTIPLY", math_node("SUBTRACT", u, 0.5), 2.0)
    oi = N("ShaderNodeObjectInfo")
    rnd = oi.outputs["Random"]
    scroll = N("ShaderNodeValue")
    scroll.name = "scroll"
    key_socket(scroll.outputs[0], 0, 0.0)
    key_socket(scroll.outputs[0], N_FRAMES, speed * N_FRAMES / FPS)
    # noise coordinates: across, along (scrolling upward), slow morph
    cx = N("ShaderNodeCombineXYZ")
    L(math_node("ADD", math_node("MULTIPLY", x, noise_x), math_node("MULTIPLY", rnd, 17.0)), cx.inputs["X"])
    L(math_node("SUBTRACT", math_node("MULTIPLY", v, noise_y), scroll.outputs[0]), cx.inputs["Y"])
    L(math_node("ADD", math_node("MULTIPLY", scroll.outputs[0], 0.18), math_node("MULTIPLY", rnd, 9.0)), cx.inputs["Z"])
    nz = N("ShaderNodeTexNoise")
    nz.noise_dimensions = "3D"
    nz.inputs["Scale"].default_value = 1.0
    nz.inputs["Detail"].default_value = 3.0
    nz.inputs["Roughness"].default_value = 0.55
    L(cx.outputs["Vector"], nz.inputs["Vector"])
    fac = nz.outputs["Fac"]
    # teardrop profile: width * sin(pi v^0.55)^0.9 * (1 - taper v)
    vp = math_node("POWER", math_node("MAXIMUM", v, 0.0001), 0.55)
    sn = math_node("SINE", math_node("MULTIPLY", vp, math.pi))
    prof = math_node("MULTIPLY", math_node("MULTIPLY", math_node("POWER", math_node("MAXIMUM", sn, 0.0), 0.9), width),
                     math_node("SUBTRACT", 1.0, math_node("MULTIPLY", v, taper)))
    # displaced across coordinate
    disp = math_node("MULTIPLY", math_node("MULTIPLY", math_node("SUBTRACT", fac, 0.5), amp),
                     math_node("ADD", 0.25, v))
    xd = math_node("ADD", x, disp)
    ax = math_node("ABSOLUTE", xd)
    mask = math_node("SUBTRACT", prof, ax)
    a_raw = math_node("MULTIPLY", mask, 1.0 / soft, clamp=True)
    tip = math_node("SUBTRACT", 1.0, math_node("POWER", math_node("MAXIMUM", v, 0.0), tip_pow), clamp=True)
    a_all = math_node("MULTIPLY", math_node("MULTIPLY", a_raw, tip), gain)
    a_fin = math_node("MULTIPLY", a_all, oi.outputs["Alpha"], clamp=True)
    L(a_fin, mix.inputs[0])
    # colour
    t_edge = math_node("POWER", math_node("DIVIDE", ax, math_node("MAXIMUM", prof, 0.05), clamp=True), edge_pow)
    cm = N("ShaderNodeMix")
    cm.data_type = "RGBA"
    L(t_edge, M.sock(cm, "Factor_Float"))
    M.sock(cm, "A_Color").default_value = hex_to_linear(core_hex)
    M.sock(cm, "B_Color").default_value = hex_to_linear(edge_hex)
    cb = N("ShaderNodeMix")
    cb.data_type = "RGBA"
    root = math_node("MULTIPLY", math_node("SUBTRACT", 1.0, math_node("MULTIPLY", v, 6.0), clamp=True), base_blue)
    L(root, M.sock(cb, "Factor_Float"))
    L(M.sock(cm, "Result_Color"), M.sock(cb, "A_Color"))
    M.sock(cb, "B_Color").default_value = hex_to_linear("#5C8BFF")
    L(M.sock(cb, "Result_Color"), em.inputs["Color"])
    em.inputs["Strength"].default_value = strength
    set_blended(mat)
    return mat


def flame_sheet_mesh(name, rows=18, bend=0.0):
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
    return make_flame_layer_material(name, "#FFEBB8", "#7FA6FF", 2.2, 0.7, edge_pow=1.2, alpha_pow=1.0,
                                     noise_scale=3.0, floor=0.6, tip_pow=1.4, seed=seed, noise_rate=0.8)


def make_flame_layer_material(name, core_hex, edge_hex, strength, alpha_gain, edge_pow=1.6, alpha_pow=1.2,
                              noise_scale=1.6, noise_lo=0.35, noise_hi=0.65, floor=0.55, tip_pow=2.2, seed=0.0,
                              noise_rate=0.32):
    """Blended emission material of a lathe flame (used for the pilot flames). Object coordinates z in 0..1."""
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
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.noise_dimensions = "4D"
    nz.inputs["Scale"].default_value = noise_scale
    nz.inputs["Detail"].default_value = 3.0
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    key_socket(nz.inputs["W"], 0, seed)
    key_socket(nz.inputs["W"], N_FRAMES, seed + noise_rate * N_FRAMES / FPS)
    cm = nt.nodes.new("ShaderNodeMix")
    cm.data_type = "RGBA"
    cp = nt.nodes.new("ShaderNodeMath")
    cp.operation = "POWER"
    nt.links.new(edge.outputs[0], cp.inputs[0])
    cp.inputs[1].default_value = edge_pow
    nt.links.new(cp.outputs[0], M.sock(cm, "Factor_Float"))
    M.sock(cm, "A_Color").default_value = hex_to_linear(core_hex)
    M.sock(cm, "B_Color").default_value = hex_to_linear(edge_hex)
    nt.links.new(M.sock(cm, "Result_Color"), em.inputs["Color"])
    em.inputs["Strength"].default_value = strength
    a1 = nt.nodes.new("ShaderNodeMath")
    a1.operation = "SUBTRACT"
    a1.inputs[0].default_value = 1.0
    nt.links.new(edge.outputs[0], a1.inputs[1])
    a2 = nt.nodes.new("ShaderNodeMath")
    a2.operation = "POWER"
    nt.links.new(a1.outputs[0], a2.inputs[0])
    a2.inputs[1].default_value = alpha_pow
    z2 = nt.nodes.new("ShaderNodeMath")
    z2.operation = "POWER"
    nt.links.new(sep.outputs["Z"], z2.inputs[0])
    z2.inputs[1].default_value = tip_pow
    tf = nt.nodes.new("ShaderNodeMath")
    tf.operation = "SUBTRACT"
    tf.inputs[0].default_value = 1.0
    nt.links.new(z2.outputs[0], tf.inputs[1])
    tf.use_clamp = True
    nmap = nt.nodes.new("ShaderNodeMapRange")
    nmap.inputs["From Min"].default_value = noise_lo
    nmap.inputs["From Max"].default_value = noise_hi
    nmap.inputs["To Min"].default_value = floor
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
    m3.inputs[1].default_value = alpha_gain
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    m4 = nt.nodes.new("ShaderNodeMath")
    m4.operation = "MULTIPLY"
    nt.links.new(m3.outputs[0], m4.inputs[0])
    nt.links.new(oi.outputs["Alpha"], m4.inputs[1])
    m4.use_clamp = True
    nt.links.new(m4.outputs[0], mix.inputs[0])
    set_blended(mat)
    return mat


def add_flame_v2(coll, tip_empty, name, level_keys, pilots, seed=0.0, wind=WIND):
    """Hydrogen flame of the close-up: pale yellow white core, faint blue edges, semi transparent, no smoke.
    Two layers (a wide envelope and a short bright core), each made of three crossed sheets with a turbulent
    silhouette, three pilot flames on the burner, a small warm halo and a warm point light. The whole rig leans
    10 to 18 degrees toward the wind (plant north east). level_keys: list of (video seconds, level 0..1);
    length = FLAME_MAX_LEN * level ** 0.6 (12 m at level 1)."""
    mat_env = make_flame_sheet_material("mat_flame_env", "#FFEFC2", "#6F9BFF", 2.6, 0.80, width=0.70, taper=0.28,
                                        amp=1.15, soft=0.45, noise_x=1.5, noise_y=2.0, speed=1.5, edge_pow=1.1,
                                        tip_pow=1.6)
    mat_core = make_flame_sheet_material("mat_flame_core", "#FFF9E0", "#FFE18C", 7.0, 1.0, width=0.60, taper=0.45,
                                         amp=0.8, soft=0.5, noise_x=2.1, noise_y=2.8, speed=2.2, edge_pow=1.0,
                                         tip_pow=1.4, base_blue=0.35)
    mat_pilot = make_pilot_material("mat_flame_pilot", seed + 7.0)
    rig = bpy.data.objects.new(name + "_rig", None)
    coll.objects.link(rig)
    rig.parent = tip_empty
    rig.rotation_mode = "AXIS_ANGLE"
    axis = (-wind.y, wind.x, 0.0)
    mesh_env = flame_sheet_mesh(name + "_env", bend=0.5)
    mesh_core = flame_sheet_mesh(name + "_core", bend=0.3)

    def mk(nm, mesh, mat, parent):
        ob = bpy.data.objects.new(nm, mesh)
        coll.objects.link(ob)
        ob.parent = parent
        no_shadow(ob)
        ob.data.materials.append(mat)
        return ob

    sheets_env = []
    sheets_core = []
    for i in range(3):
        e = mk(f"{name}_env{i}", mesh_env, mat_env, rig)
        e.rotation_euler = (0.0, 0.0, math.radians(60.0 * i + 12.0))
        sheets_env.append(e)
        c = mk(f"{name}_core{i}", mesh_core, mat_core, rig)
        c.rotation_euler = (0.0, 0.0, math.radians(60.0 * i + 40.0))
        sheets_core.append(c)
    glow = bpy.data.objects.new(name + "_glow", p_ellipsoid_mesh())
    coll.objects.link(glow)
    glow.parent = rig
    no_shadow(glow)
    glow.data.materials.append(bpy.data.materials.get("mat_flame_glow_v2") or make_glow_material("mat_flame_glow_v2", 0.045))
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
    ld.color = (1.0, 0.82, 0.55)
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
        fl = 1.0 + 0.07 * flicker(t, seed) + 0.03 * math.sin(7.3 * t + seed * 2.0) if on else 1.0
        w = (1.2 + 1.6 * min(1.0, lvl)) * (1.0 + 0.045 * flicker(t * 1.7, seed + 1.0)) if on else 0.01
        lean = math.radians(8.5 + 3.0 * min(1.0, lvl) + 2.0 * flicker(t * 0.6, seed + 2.0)) if on else 0.0
        rig.rotation_axis_angle = (lean, axis[0], axis[1], axis[2])
        rig.keyframe_insert("rotation_axis_angle", frame=fr)
        alpha = 1.0 if on else 0.0
        Le = max(L * fl, 0.001)
        for i, e in enumerate(sheets_env):
            sw = max(w * 1.7 * (1.0 + 0.04 * math.sin(2.2 * t + 2.1 * i + seed)), 0.001)
            e.scale = (sw, 1.0, Le)
            e.keyframe_insert("scale", frame=fr)
            e.color = (1, 1, 1, alpha)
            e.keyframe_insert("color", index=3, frame=fr)
        Lc = max(Le * 0.68 * (1.0 + 0.05 * flicker(t * 1.3, seed + 4.0)), 0.001)
        for i, c in enumerate(sheets_core):
            cw = max(w * 0.95 * (1.0 + 0.05 * math.sin(2.9 * t + 1.7 * i + seed)), 0.001)
            c.scale = (cw, 1.0, Lc)
            c.keyframe_insert("scale", frame=fr)
            c.color = (1, 1, 1, alpha)
            c.keyframe_insert("color", index=3, frame=fr)
        gw = max(w * 3.0, 0.001)
        glow.scale = (gw, gw, max(Le * 0.5, 0.001))
        glow.keyframe_insert("scale", frame=fr)
        glow.location = (0, 0, Le * 0.45)
        glow.keyframe_insert("location", index=2, frame=fr)
        glow.color = (1, 1, 1, alpha)
        glow.keyframe_insert("color", index=3, frame=fr)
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
