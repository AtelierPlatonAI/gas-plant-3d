"""Procedural materials (Eevee friendly) and the world (physical sky)."""

import math

import bpy

from common import hex_to_linear

# name -> (hex, roughness, metallic, noise amount)
SPECS = {
    "vessel": ("#ECE8E1", 0.45, 0.0, 0.05),
    "steel": ("#8E9399", 0.5, 0.6, 0.05),
    "yellow": ("#E8B931", 0.5, 0.0, 0.0),
    "coldbox": ("#C9D3DC", 0.55, 0.0, 0.05),
    "reformer": ("#BFC2C4", 0.6, 0.0, 0.06),
    "burner": ("#6E7276", 0.5, 0.4, 0.0),
    "stack": ("#A9A9A6", 0.85, 0.0, 0.07),
    "red": ("#C8352E", 0.5, 0.0, 0.0),
    "white": ("#EEEAE3", 0.5, 0.0, 0.0),
    "tower": ("#9FA8A3", 0.8, 0.0, 0.07),
    "fan": ("#3A3F44", 0.6, 0.0, 0.0),
    "wall": ("#E2DED6", 0.8, 0.0, 0.05),
    "roof": ("#8C8F92", 0.7, 0.0, 0.05),
    "machine": ("#6F767D", 0.5, 0.3, 0.04),
    "motor": ("#2F5D8A", 0.45, 0.0, 0.0),
    "shelter": ("#D9DBDC", 0.6, 0.0, 0.04),
    "glass": ("#3C4A57", 0.12, 0.0, 0.0),
    "grating": ("#7C8186", 0.6, 0.4, 0.0),
    "alu": ("#C7CBCF", 0.4, 0.7, 0.04),
    "concrete": ("#D2CBBE", 0.9, 0.0, 0.07),
    "paper": ("#EFECE4", 0.9, 0.0, 0.0),
    "fog": ("#F4F6F8", 1.0, 0.0, 0.0),
    "wagon_red": ("#8A3B2E", 0.6, 0.1, 0.05),
    "wagon_grey": ("#6B7075", 0.6, 0.1, 0.05),
    "wagon_black": ("#30343A", 0.5, 0.1, 0.03),
    "tree": ("#4D6B33", 0.95, 0.0, 0.18),
    "ctx_wall": ("#CFCBC2", 0.85, 0.0, 0.06),
    "ctx_roof": ("#9A9C9E", 0.7, 0.0, 0.05),
    "ctx_tank": ("#D9D8D2", 0.5, 0.1, 0.05),
}


def sock(node, identifier):
    for s in list(node.inputs) + list(node.outputs):
        if s.identifier == identifier:
            return s
    raise KeyError(f"{node.name}: no socket {identifier}")


def out(node, identifier):
    for s in node.outputs:
        if s.identifier == identifier:
            return s
    raise KeyError(identifier)


def set_in(node, name, value):
    if name in node.inputs:
        node.inputs[name].default_value = value
        return True
    return False


def new_mat(name):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], o.inputs["Surface"])
    return mat, nt, bsdf


def mix_color(nt, a, b, fac, blend="MIX"):
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type = "RGBA"
    n.blend_type = blend
    return n


def noise_tex(nt, scale, detail=4.0, rough=0.55, coords=None, w=None):
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.noise_dimensions = "3D"
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = detail
    n.inputs["Roughness"].default_value = rough
    if coords is None:
        g = nt.nodes.new("ShaderNodeNewGeometry")
        coords = g.outputs["Position"]
    nt.links.new(coords, n.inputs["Vector"])
    return n


def standard_material(name, color_hex, rough, metallic, noise, export=True):
    """Principled material with a subtle darkening noise on the base colour (world space)."""
    mat, nt, bsdf = new_mat("mat_" + name)
    base = hex_to_linear(color_hex)
    set_in(bsdf, "Roughness", rough)
    set_in(bsdf, "Metallic", metallic)
    if noise > 0:
        nz = noise_tex(nt, 1.3, 5.0)
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.35
        ramp.color_ramp.elements[0].color = (1.0 - noise * 2, 1.0 - noise * 2, 1.0 - noise * 2, 1.0)
        ramp.color_ramp.elements[1].position = 0.65
        ramp.color_ramp.elements[1].color = (1, 1, 1, 1)
        nt.links.new(nz.outputs["Fac"], ramp.inputs["Fac"])
        mx = nt.nodes.new("ShaderNodeMix")
        mx.data_type = "RGBA"
        mx.blend_type = "MULTIPLY"
        sock(mx, "Factor_Float").default_value = 1.0
        sock(mx, "A_Color").default_value = base
        nt.links.new(ramp.outputs["Color"], sock(mx, "B_Color"))
        nt.links.new(sock(mx, "Result_Color"), bsdf.inputs["Base Color"])
    else:
        bsdf.inputs["Base Color"].default_value = base
    mat["export"] = {"color": color_hex, "roughness": rough, "metallic": metallic}
    return mat


def build_standard_materials():
    for name, (hx, r, m, nz) in SPECS.items():
        if name in ("paper", "fog"):
            continue
        standard_material(name, hx, r, m, nz)


def make_ground_material(extent, haze_hex):
    """Fields as large parcels (darker natural greens, dry and ploughed patches, hedge lines), gravel inside
    the process area with a noisy border, haze that fades the far ground to the sky colour."""
    mat, nt, bsdf = new_mat("mat_grass")
    set_in(bsdf, "Roughness", 0.95)
    set_in(bsdf, "Specular IOR Level", 0.2)
    g = nt.nodes.new("ShaderNodeNewGeometry")
    # field parcels: rotated, slightly warped boxy cells
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Rotation"].default_value = (0.0, 0.0, 0.42)
    nt.links.new(g.outputs["Position"], mp.inputs["Vector"])
    warp = noise_tex(nt, 1 / 70.0, 2.0, 0.5, coords=mp.outputs["Vector"])
    wsc = nt.nodes.new("ShaderNodeVectorMath")
    wsc.operation = "SCALE"
    wsc.inputs["Scale"].default_value = 45.0
    nt.links.new(warp.outputs["Color"], wsc.inputs[0])
    wad = nt.nodes.new("ShaderNodeVectorMath")
    wad.operation = "ADD"
    nt.links.new(mp.outputs["Vector"], wad.inputs[0])
    nt.links.new(wsc.outputs[0], wad.inputs[1])
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.voronoi_dimensions = "3D"
    vor.distance = "CHEBYCHEV"
    vor.feature = "F1"
    vor.inputs["Scale"].default_value = 1 / 240.0
    vor.inputs["Randomness"].default_value = 0.9
    nt.links.new(wad.outputs[0], vor.inputs["Vector"])
    sepc = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(vor.outputs["Color"], sepc.inputs["Color"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ce = ramp.color_ramp
    ce.elements[0].position = 0.0
    ce.elements[0].color = hex_to_linear("#4F6630")
    ce.elements[1].position = 1.0
    ce.elements[1].color = hex_to_linear("#8E8856")
    for pos, hx in ((0.2, "#5E7536"), (0.4, "#6C8340"), (0.55, "#7C8E48"), (0.75, "#9A9558"), (0.88, "#7C6C4E")):
        el = ce.elements.new(pos)
        el.color = hex_to_linear(hx)
    nt.links.new(sepc.outputs["Red"], ramp.inputs["Fac"])
    # texture inside the fields: mid and fine noise darken or lighten
    n_mid = noise_tex(nt, 1 / 30.0, 4.0, 0.55)
    n_fine = noise_tex(nt, 1.4, 5.0, 0.6)
    n_big = noise_tex(nt, 1 / 110.0, 3.0, 0.5)
    mm = nt.nodes.new("ShaderNodeMath")
    mm.operation = "MULTIPLY_ADD"
    nt.links.new(n_fine.outputs["Fac"], mm.inputs[0])
    mm.inputs[1].default_value = 0.25
    nt.links.new(n_mid.outputs["Fac"], mm.inputs[2])
    mm2 = nt.nodes.new("ShaderNodeMath")
    mm2.operation = "MULTIPLY_ADD"
    nt.links.new(n_big.outputs["Fac"], mm2.inputs[0])
    mm2.inputs[1].default_value = 0.45
    nt.links.new(mm.outputs[0], mm2.inputs[2])
    shade = nt.nodes.new("ShaderNodeMapRange")
    shade.clamp = True
    shade.inputs["From Min"].default_value = 0.3
    shade.inputs["From Max"].default_value = 1.0
    shade.inputs["To Min"].default_value = 0.72
    shade.inputs["To Max"].default_value = 1.12
    nt.links.new(mm2.outputs[0], shade.inputs["Value"])
    mx_tex = nt.nodes.new("ShaderNodeMix")
    mx_tex.data_type = "RGBA"
    mx_tex.blend_type = "MULTIPLY"
    M_sock = sock
    M_sock(mx_tex, "Factor_Float").default_value = 1.0
    nt.links.new(ramp.outputs["Color"], M_sock(mx_tex, "A_Color"))
    gray = nt.nodes.new("ShaderNodeCombineColor")
    for ch in ("Red", "Green", "Blue"):
        nt.links.new(shade.outputs["Result"], gray.inputs[ch])
    nt.links.new(gray.outputs["Color"], M_sock(mx_tex, "B_Color"))
    # hedge lines between parcels
    vor2 = nt.nodes.new("ShaderNodeTexVoronoi")
    vor2.voronoi_dimensions = "3D"
    vor2.feature = "DISTANCE_TO_EDGE"
    vor2.inputs["Scale"].default_value = 1 / 240.0
    vor2.inputs["Randomness"].default_value = 0.9
    nt.links.new(wad.outputs[0], vor2.inputs["Vector"])
    hedge = nt.nodes.new("ShaderNodeMapRange")
    hedge.clamp = True
    hedge.inputs["From Min"].default_value = 0.0035
    hedge.inputs["From Max"].default_value = 0.0075
    hedge.inputs["To Min"].default_value = 0.8
    hedge.inputs["To Max"].default_value = 0.0
    nt.links.new(vor2.outputs["Distance"], hedge.inputs["Value"])
    mx_h = nt.nodes.new("ShaderNodeMix")
    mx_h.data_type = "RGBA"
    nt.links.new(hedge.outputs["Result"], M_sock(mx_h, "Factor_Float"))
    nt.links.new(M_sock(mx_tex, "Result_Color"), M_sock(mx_h, "A_Color"))
    M_sock(mx_h, "B_Color").default_value = hex_to_linear("#33481F")
    # gravel inside the process area: signed distance to the rectangle + noise
    (x0, y0), (x1, y1) = extent["min"], extent["max"]
    cxr, cyr = (x0 + x1) / 2, (y0 + y1) / 2
    hx, hy = (x1 - x0) / 2 + 14.0, (y1 - y0) / 2 + 14.0
    sub = nt.nodes.new("ShaderNodeVectorMath")
    sub.operation = "SUBTRACT"
    sub.inputs[1].default_value = (cxr, cyr, 0.0)
    nt.links.new(g.outputs["Position"], sub.inputs[0])
    ab = nt.nodes.new("ShaderNodeVectorMath")
    ab.operation = "ABSOLUTE"
    nt.links.new(sub.outputs[0], ab.inputs[0])
    sub2 = nt.nodes.new("ShaderNodeVectorMath")
    sub2.operation = "SUBTRACT"
    sub2.inputs[1].default_value = (hx, hy, 0.0)
    nt.links.new(ab.outputs[0], sub2.inputs[0])
    mxv = nt.nodes.new("ShaderNodeVectorMath")
    mxv.operation = "MAXIMUM"
    mxv.inputs[1].default_value = (0.0, 0.0, 0.0)
    nt.links.new(sub2.outputs[0], mxv.inputs[0])
    ln = nt.nodes.new("ShaderNodeVectorMath")
    ln.operation = "LENGTH"
    nt.links.new(mxv.outputs[0], ln.inputs[0])
    n_edge = noise_tex(nt, 1 / 14.0, 3.0, 0.5)
    ed = nt.nodes.new("ShaderNodeMath")
    ed.operation = "MULTIPLY_ADD"
    nt.links.new(n_edge.outputs["Fac"], ed.inputs[0])
    ed.inputs[1].default_value = 16.0
    nt.links.new(ln.outputs["Value"], ed.inputs[2])
    gm = nt.nodes.new("ShaderNodeMapRange")
    gm.clamp = True
    gm.inputs["From Min"].default_value = 3.0
    gm.inputs["From Max"].default_value = 14.0
    gm.inputs["To Min"].default_value = 1.0
    gm.inputs["To Max"].default_value = 0.0
    nt.links.new(ed.outputs[0], gm.inputs["Value"])
    # gravel colour
    gn1 = noise_tex(nt, 0.35, 4.0, 0.5)
    gn2 = noise_tex(nt, 6.0, 3.0, 0.6)
    gr = nt.nodes.new("ShaderNodeValToRGB")
    gr.color_ramp.elements[0].position = 0.35
    gr.color_ramp.elements[0].color = hex_to_linear("#A39A8A")
    gr.color_ramp.elements[1].position = 0.65
    gr.color_ramp.elements[1].color = hex_to_linear("#BDB4A4")
    gmm = nt.nodes.new("ShaderNodeMath")
    gmm.operation = "MULTIPLY_ADD"
    nt.links.new(gn2.outputs["Fac"], gmm.inputs[0])
    gmm.inputs[1].default_value = 0.35
    nt.links.new(gn1.outputs["Fac"], gmm.inputs[2])
    gmm2 = nt.nodes.new("ShaderNodeMath")
    gmm2.operation = "MULTIPLY"
    nt.links.new(gmm.outputs[0], gmm2.inputs[0])
    gmm2.inputs[1].default_value = 0.74
    nt.links.new(gmm2.outputs[0], gr.inputs["Fac"])
    mx_g = nt.nodes.new("ShaderNodeMix")
    mx_g.data_type = "RGBA"
    nt.links.new(gm.outputs["Result"], M_sock(mx_g, "Factor_Float"))
    nt.links.new(M_sock(mx_h, "Result_Color"), M_sock(mx_g, "A_Color"))
    nt.links.new(gr.outputs["Color"], M_sock(mx_g, "B_Color"))
    # haze by camera distance
    cam = nt.nodes.new("ShaderNodeCameraData")
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = 500.0
    mr.inputs["From Max"].default_value = 6000.0
    mr.clamp = True
    nt.links.new(cam.outputs["View Distance"], mr.inputs["Value"])
    ss = nt.nodes.new("ShaderNodeMath")
    ss.operation = "POWER"
    nt.links.new(mr.outputs["Result"], ss.inputs[0])
    ss.inputs[1].default_value = 1.4
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    nt.links.new(ss.outputs[0], M_sock(mx, "Factor_Float"))
    nt.links.new(M_sock(mx_g, "Result_Color"), M_sock(mx, "A_Color"))
    M_sock(mx, "B_Color").default_value = hex_to_linear(haze_hex)
    nt.links.new(M_sock(mx, "Result_Color"), bsdf.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.2
    bump.inputs["Distance"].default_value = 0.05
    nt.links.new(n_fine.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    mat["export"] = {"color": "#6B8A3A", "roughness": 0.95, "metallic": 0.0}
    return mat


def make_gravel_material():
    mat, nt, bsdf = new_mat("mat_gravel")
    set_in(bsdf, "Roughness", 0.95)
    n1 = noise_tex(nt, 0.35, 4.0, 0.5)
    n2 = noise_tex(nt, 6.0, 3.0, 0.6)
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.35
    ramp.color_ramp.elements[0].color = hex_to_linear("#A39A8A")
    ramp.color_ramp.elements[1].position = 0.65
    ramp.color_ramp.elements[1].color = hex_to_linear("#BDB4A4")
    m = nt.nodes.new("ShaderNodeMath")
    m.operation = "MULTIPLY_ADD"
    nt.links.new(n2.outputs["Fac"], m.inputs[0])
    m.inputs[1].default_value = 0.35
    nt.links.new(n1.outputs["Fac"], m.inputs[2])
    m4 = nt.nodes.new("ShaderNodeMath")
    m4.operation = "MULTIPLY"
    nt.links.new(m.outputs[0], m4.inputs[0])
    m4.inputs[1].default_value = 0.74
    nt.links.new(m4.outputs[0], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.25
    bump.inputs["Distance"].default_value = 0.04
    nt.links.new(n2.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    mat["export"] = {"color": "#B5AC9C", "roughness": 0.95, "metallic": 0.0}
    return mat


def make_pad_material():
    """Light concrete with expansion joints every 6 m."""
    mat, nt, bsdf = new_mat("mat_pad")
    set_in(bsdf, "Roughness", 0.9)
    g = nt.nodes.new("ShaderNodeNewGeometry")
    br = nt.nodes.new("ShaderNodeTexBrick")
    br.offset = 0.0
    br.squash = 1.0
    br.inputs["Scale"].default_value = 1.0
    br.inputs["Mortar Size"].default_value = 0.012
    br.inputs["Mortar Smooth"].default_value = 0.2
    br.inputs["Bias"].default_value = 0.0
    br.inputs["Brick Width"].default_value = 6.0
    br.inputs["Row Height"].default_value = 6.0
    br.inputs["Color1"].default_value = hex_to_linear("#D2CBBE")
    br.inputs["Color2"].default_value = hex_to_linear("#CBC4B7")
    br.inputs["Mortar"].default_value = hex_to_linear("#9E9A93")
    nt.links.new(g.outputs["Position"], br.inputs["Vector"])
    nz = noise_tex(nt, 0.5, 5.0, 0.6)
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.3
    ramp.color_ramp.elements[0].color = (0.9, 0.9, 0.9, 1)
    ramp.color_ramp.elements[1].position = 0.7
    ramp.color_ramp.elements[1].color = (1, 1, 1, 1)
    nt.links.new(nz.outputs["Fac"], ramp.inputs["Fac"])
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    mx.blend_type = "MULTIPLY"
    sock(mx, "Factor_Float").default_value = 1.0
    nt.links.new(br.outputs["Color"], sock(mx, "A_Color"))
    nt.links.new(ramp.outputs["Color"], sock(mx, "B_Color"))
    nt.links.new(sock(mx, "Result_Color"), bsdf.inputs["Base Color"])
    mat["export"] = {"color": "#CFCBC3", "roughness": 0.9, "metallic": 0.0}
    return mat


def make_road_material():
    """Asphalt with faded edge lines. UV: u = metres along the road, v = 0..1 across."""
    mat, nt, bsdf = new_mat("mat_road")
    set_in(bsdf, "Roughness", 0.88)
    uv = nt.nodes.new("ShaderNodeUVMap")
    uv.uv_map = "UVMap"
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs["UV"], sep.inputs["Vector"])
    # distance to the nearest edge
    inv = nt.nodes.new("ShaderNodeMath")
    inv.operation = "SUBTRACT"
    inv.inputs[0].default_value = 1.0
    nt.links.new(sep.outputs["Y"], inv.inputs[1])
    dmin = nt.nodes.new("ShaderNodeMath")
    dmin.operation = "MINIMUM"
    nt.links.new(sep.outputs["Y"], dmin.inputs[0])
    nt.links.new(inv.outputs[0], dmin.inputs[1])
    line = nt.nodes.new("ShaderNodeMapRange")
    line.clamp = True
    # 1 where 0.04 < d < 0.065 (the line), soft edges
    a = nt.nodes.new("ShaderNodeMath")
    a.operation = "SUBTRACT"
    nt.links.new(dmin.outputs[0], a.inputs[0])
    a.inputs[1].default_value = 0.052
    ab = nt.nodes.new("ShaderNodeMath")
    ab.operation = "ABSOLUTE"
    nt.links.new(a.outputs[0], ab.inputs[0])
    lm = nt.nodes.new("ShaderNodeMapRange")
    lm.clamp = True
    lm.inputs["From Min"].default_value = 0.007
    lm.inputs["From Max"].default_value = 0.014
    lm.inputs["To Min"].default_value = 1.0
    lm.inputs["To Max"].default_value = 0.0
    nt.links.new(ab.outputs[0], lm.inputs["Value"])
    nz = noise_tex(nt, 0.35, 3.0, 0.5)
    brk = nt.nodes.new("ShaderNodeMapRange")
    brk.clamp = True
    brk.inputs["From Min"].default_value = 0.42
    brk.inputs["From Max"].default_value = 0.55
    nt.links.new(nz.outputs["Fac"], brk.inputs["Value"])
    lmul = nt.nodes.new("ShaderNodeMath")
    lmul.operation = "MULTIPLY"
    nt.links.new(lm.outputs["Result"], lmul.inputs[0])
    nt.links.new(brk.outputs["Result"], lmul.inputs[1])
    lmul2 = nt.nodes.new("ShaderNodeMath")
    lmul2.operation = "MULTIPLY"
    nt.links.new(lmul.outputs[0], lmul2.inputs[0])
    lmul2.inputs[1].default_value = 0.8
    # asphalt colour with mild variation
    nz2 = noise_tex(nt, 0.9, 5.0, 0.6)
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.35
    ramp.color_ramp.elements[0].color = hex_to_linear("#43454A")
    ramp.color_ramp.elements[1].position = 0.65
    ramp.color_ramp.elements[1].color = hex_to_linear("#4F5156")
    nt.links.new(nz2.outputs["Fac"], ramp.inputs["Fac"])
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    nt.links.new(lmul2.outputs[0], sock(mx, "Factor_Float"))
    nt.links.new(ramp.outputs["Color"], sock(mx, "A_Color"))
    sock(mx, "B_Color").default_value = hex_to_linear("#E8E4D8")
    nt.links.new(sock(mx, "Result_Color"), bsdf.inputs["Base Color"])
    mat["export"] = {"color": "#4A4C50", "roughness": 0.88, "metallic": 0.0}
    return mat


def make_ballast_material(width_m, tracks):
    """Ballast with sleepers every 0.62 m under each track. UV: u = metres, v = 0..1 across."""
    mat, nt, bsdf = new_mat("mat_ballast")
    set_in(bsdf, "Roughness", 0.95)
    uv = nt.nodes.new("ShaderNodeUVMap")
    uv.uv_map = "UVMap"
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs["UV"], sep.inputs["Vector"])
    pitch = nt.nodes.new("ShaderNodeMath")
    pitch.operation = "MULTIPLY"
    nt.links.new(sep.outputs["X"], pitch.inputs[0])
    pitch.inputs[1].default_value = 1.0 / 0.62
    fr = nt.nodes.new("ShaderNodeMath")
    fr.operation = "FRACT"
    nt.links.new(pitch.outputs[0], fr.inputs[0])
    tie = nt.nodes.new("ShaderNodeMapRange")
    tie.clamp = True
    tie.inputs["From Min"].default_value = 0.38
    tie.inputs["From Max"].default_value = 0.46
    tie.inputs["To Min"].default_value = 1.0
    tie.inputs["To Max"].default_value = 0.0
    nt.links.new(fr.outputs[0], tie.inputs["Value"])
    # only under the tracks: |((v*width) mod 4.5) - 2.25| < 1.45
    vm = nt.nodes.new("ShaderNodeMath")
    vm.operation = "MULTIPLY"
    nt.links.new(sep.outputs["Y"], vm.inputs[0])
    vm.inputs[1].default_value = width_m / 4.5 / 1.0
    vf = nt.nodes.new("ShaderNodeMath")
    vf.operation = "FRACT"
    nt.links.new(vm.outputs[0], vf.inputs[0])
    vs = nt.nodes.new("ShaderNodeMath")
    vs.operation = "SUBTRACT"
    nt.links.new(vf.outputs[0], vs.inputs[0])
    vs.inputs[1].default_value = 0.5
    va = nt.nodes.new("ShaderNodeMath")
    va.operation = "ABSOLUTE"
    nt.links.new(vs.outputs[0], va.inputs[0])
    vm2 = nt.nodes.new("ShaderNodeMapRange")
    vm2.clamp = True
    vm2.inputs["From Min"].default_value = 0.30
    vm2.inputs["From Max"].default_value = 0.34
    vm2.inputs["To Min"].default_value = 1.0
    vm2.inputs["To Max"].default_value = 0.0
    nt.links.new(va.outputs[0], vm2.inputs["Value"])
    both = nt.nodes.new("ShaderNodeMath")
    both.operation = "MULTIPLY"
    nt.links.new(tie.outputs["Result"], both.inputs[0])
    nt.links.new(vm2.outputs["Result"], both.inputs[1])
    # sleepers fade out with distance (they would alias): visible below about 90 m, gone beyond 220 m
    camd = nt.nodes.new("ShaderNodeCameraData")
    fade = nt.nodes.new("ShaderNodeMapRange")
    fade.clamp = True
    fade.inputs["From Min"].default_value = 90.0
    fade.inputs["From Max"].default_value = 220.0
    fade.inputs["To Min"].default_value = 0.55
    fade.inputs["To Max"].default_value = 0.0
    nt.links.new(camd.outputs["View Distance"], fade.inputs["Value"])
    both2 = nt.nodes.new("ShaderNodeMath")
    both2.operation = "MULTIPLY"
    nt.links.new(both.outputs[0], both2.inputs[0])
    nt.links.new(fade.outputs["Result"], both2.inputs[1])
    nz = noise_tex(nt, 3.0, 5.0, 0.6)
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.35
    ramp.color_ramp.elements[0].color = hex_to_linear("#7A7368")
    ramp.color_ramp.elements[1].position = 0.65
    ramp.color_ramp.elements[1].color = hex_to_linear("#968F83")
    nt.links.new(nz.outputs["Fac"], ramp.inputs["Fac"])
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    nt.links.new(both2.outputs[0], sock(mx, "Factor_Float"))
    nt.links.new(ramp.outputs["Color"], sock(mx, "A_Color"))
    sock(mx, "B_Color").default_value = hex_to_linear("#5A4F44")
    nt.links.new(sock(mx, "Result_Color"), bsdf.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.3
    bump.inputs["Distance"].default_value = 0.04
    nt.links.new(nz.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    mat["export"] = {"color": "#8A8378", "roughness": 0.95, "metallic": 0.0}
    return mat


def make_rail_material():
    return standard_material("rail", "#6B6E73", 0.4, 0.8, 0.0)


# ----------------------------------------------------------------------------
# World
# ----------------------------------------------------------------------------


def build_world(scene, sun_dir_to_sun, sky_strength=0.22):
    """Physical sky (Nishita) with the sun disc off (the sun lamp does the direct light)."""
    world = bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    o = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    sky = nt.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "SINGLE_SCATTERING"
    sky.sun_disc = False
    sky.air_density = 1.0
    sky.aerosol_density = 1.0
    sky.ozone_density = 1.0
    elev = math.asin(max(-1.0, min(1.0, sun_dir_to_sun[2])))
    sky.sun_elevation = elev
    # sun_rotation: azimuth of the sun measured so that 0 is +Y and counter clockwise positive
    sky.sun_rotation = math.atan2(-sun_dir_to_sun[0], sun_dir_to_sun[1])
    sky.altitude = 0.0
    bg.inputs["Strength"].default_value = sky_strength
    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], o.inputs["Surface"])
    return world
