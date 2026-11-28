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
from common import FPS, N_FRAMES, clamp, hex_to_linear, interp, video_of_sim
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


def make_glow_material():
    mat = bpy.data.materials.new("mat_flame_glow")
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
    m3.inputs[1].default_value = 0.11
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
              center=(0.0, 0.0, 0.0), duration_s=26.0, stretch=(1.0, 1.0, 1.0), rot_z=0.0):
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
