"""Site: ground, gravel, pads, roads, rail, fences, pipe racks and pipe supports, scanned paper."""

import math

import bpy
from mathutils import Vector

import materials as M
from common import hex_to_linear, visual_diameter
from geom import offset_polyline, ribbon
from mesh_builder import MB, T, RZ, p_box, p_prism, mesh_from_arrays, between

Z_GRAVEL, Z_ROAD, Z_BALLAST, Z_PAD = 0.02, 0.05, 0.09, 0.15
BEAM_DROP = 0.5  # cross beam centre below the rack level
BEAM_H = 0.4
BENT_SPACING = 8.0


def add_obj(coll, name, me, loc=(0, 0, 0)):
    ob = bpy.data.objects.new(name, me)
    ob.location = loc
    coll.objects.link(ob)
    return ob


def make_ground(coll, radius=15000.0, haze_hex="#BFD3E6"):
    mat = M.make_ground_material(radius, haze_hex)
    verts = [(0.0, 0.0, 0.0)]
    seg = 96
    for i in range(seg):
        a = 2 * math.pi * i / seg
        verts.append((radius * math.cos(a), radius * math.sin(a), 0.0))
        verts.append((radius * 0.25 * math.cos(a), radius * 0.25 * math.sin(a), 0.0))
    # fan: centre, inner ring, outer ring
    verts = [(0.0, 0.0, 0.0)]
    inner, outer = [], []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        verts.append((radius * 0.06 * math.cos(a), radius * 0.06 * math.sin(a), 0.0))
        inner.append(len(verts) - 1)
    for i in range(seg):
        a = 2 * math.pi * i / seg
        verts.append((radius * math.cos(a), radius * math.sin(a), 0.0))
        outer.append(len(verts) - 1)
    faces = []
    for i in range(seg):
        j = (i + 1) % seg
        faces.append((0, inner[i], inner[j]))
        faces.append((inner[i], outer[i], outer[j], inner[j]))
    me = mesh_from_arrays("ground", verts, faces, mat_names=["mat_grass"], smooth=False)
    ob = add_obj(coll, "ground", me)
    return ob


def make_gravel(coll, extent, margin=18.0):
    M.make_gravel_material()
    (x0, y0), (x1, y1) = extent["min"], extent["max"]
    x0, y0, x1, y1 = x0 - margin, y0 - margin, x1 + margin, y1 + margin
    verts = [(x0, y0, Z_GRAVEL), (x1, y0, Z_GRAVEL), (x1, y1, Z_GRAVEL), (x0, y1, Z_GRAVEL)]
    me = mesh_from_arrays("gravel", verts, [(0, 1, 2, 3)], mat_names=["mat_gravel"], smooth=False)
    return add_obj(coll, "ground_gravel", me)


def _ccw(poly):
    a = 0.0
    for i in range(len(poly)):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % len(poly)]
        a += x0 * y1 - x1 * y0
    return poly if a > 0 else poly[::-1]


def make_pad(coll, pad, mat_ready):
    poly = _ccw([tuple(p) for p in pad["polygon"]])
    v, f = p_prism(poly, Z_PAD - 0.35, Z_PAD)
    me = mesh_from_arrays("pad_" + pad["id"], v, f, mat_names=["mat_pad"], smooth=False)
    return add_obj(coll, "pad_" + pad["id"], me)


def make_road(coll, road):
    v, f, uv = ribbon(road["polyline"], float(road.get("width", 7.0)), Z_ROAD)
    me = mesh_from_arrays("road_" + road["id"], v, f, mat_names=["mat_road"], face_uvs=uv, smooth=False)
    return add_obj(coll, "road_" + road["id"], me)


def make_rail(coll, rail):
    tracks = int(rail.get("tracks", 1))
    spacing = 4.5
    width = tracks * spacing
    mat = M.make_ballast_material(width, tracks)
    v, f, uv = ribbon(rail["polyline"], width, Z_BALLAST)
    me = mesh_from_arrays("rail_" + rail["id"], v, f, mat_names=["mat_ballast"], face_uvs=uv, smooth=False)
    ballast = add_obj(coll, "rail_" + rail["id"], me)
    # steel rails as a separate object parented to the ballast
    b = MB()
    gauge = 1.435
    for k in range(tracks):
        off = (k - (tracks - 1) / 2.0) * spacing
        for s in (-1, 1):
            line = offset_polyline(rail["polyline"], off + s * gauge / 2)
            for p, q in zip(line[:-1], line[1:]):
                seglen = math.hypot(q[0] - p[0], q[1] - p[1])
                if seglen < 0.01:
                    continue
                ang = math.degrees(math.atan2(q[1] - p[1], q[0] - p[0]))
                c = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2, Z_BALLAST + 0.1)
                b.box(c, (seglen, 0.2, 0.2), "rail", bevel=0.03, rot_z=ang)
    me = b.to_mesh("rail_" + rail["id"] + "_steel")
    steel = add_obj(coll, "rail_" + rail["id"] + "_steel", me)
    return ballast, steel


def make_fence(coll, fence):
    b = MB()
    pts = fence["polyline"]
    for p, q in zip(pts[:-1], pts[1:]):
        seglen = math.hypot(q[0] - p[0], q[1] - p[1])
        n = max(1, int(seglen / 4.0))
        for i in range(n + 1):
            f = i / n
            x, y = p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f
            b.box((x, y, 1.2), (0.16, 0.16, 2.4), "steel", 0.02)
        for z, r in ((2.35, 0.05), (1.2, 0.035), (0.35, 0.035)):
            b.rod((p[0], p[1], z), (q[0], q[1], z), r, "steel", seg=4)
    me = b.to_mesh("fence_" + fence["id"])
    return add_obj(coll, "fence_" + fence["id"], me)


# ----------------------------------------------------------------------------
# Pipe rack: real beams
# ----------------------------------------------------------------------------


def rack_geometry(rack):
    """Return the list of bents [(centre (x, y), lateral unit (nx, ny))] and the segments."""
    poly = [tuple(p) for p in rack["polyline"]]
    bents, segs = [], []
    for i in range(len(poly) - 1):
        p, q = Vector(poly[i]), Vector(poly[i + 1])
        d = q - p
        length = d.length
        if length < 0.1:
            continue
        t = d / length
        nrm = (-t.y, t.x)
        segs.append((p, q, t, nrm, length))
        n = max(1, int(round(length / BENT_SPACING)))
        for k in range(n + 1):
            if k == 0 and i > 0:
                continue  # shared with the previous segment end
            c = p + t * (length * k / n)
            bents.append(((c.x, c.y), nrm, (t.x, t.y)))
    return bents, segs


def make_rack(coll, rack):
    w = float(rack.get("width", 8.0))
    levels = sorted(float(z) for z in rack.get("levels", [6.0]))
    top = levels[-1]
    b = MB()
    bents, segs = rack_geometry(rack)
    for (c, nrm, tdir) in bents:
        ang = math.degrees(math.atan2(tdir[1], tdir[0]))
        for s in (-1, 1):
            cx, cy = c[0] + nrm[0] * s * w / 2, c[1] + nrm[1] * s * w / 2
            b.box((cx, cy, 0.25), (0.9, 0.9, 0.5), "concrete", 0.05, rot_z=ang)
            b.box((cx, cy, 0.5 + (top - BEAM_DROP + BEAM_H / 2 - 0.5) / 2),
                  (0.4, 0.4, top - BEAM_DROP + BEAM_H / 2 - 0.5), "steel", 0.03, rot_z=ang)
        for L in levels:
            b.box((c[0], c[1], L - BEAM_DROP), (0.32, w + 0.5, BEAM_H), "steel", 0.03, rot_z=ang)
    for (p, q, t, nrm, length) in segs:
        ang = math.degrees(math.atan2(t.y, t.x))
        mid = (p + q) / 2
        for L in levels:
            for s in (-1, 1):
                c = mid + Vector(nrm) * s * w / 2
                b.box((c.x, c.y, L - BEAM_DROP - 0.1), (length, 0.3, BEAM_H - 0.2), "steel", 0.03, rot_z=ang)
        # vertical X bracing on the side faces every third bay
        n = max(1, int(round(length / BENT_SPACING)))
        for k in range(0, n, 3):
            a0 = p + t * (length * k / n)
            a1 = p + t * (length * (k + 1) / n)
            for s in (-1, 1):
                off = Vector(nrm) * s * w / 2
                b.rod((a0.x + off.x, a0.y + off.y, 0.5), (a1.x + off.x, a1.y + off.y, top - BEAM_DROP), 0.07, "steel", seg=5)
                b.rod((a1.x + off.x, a1.y + off.y, 0.5), (a0.x + off.x, a0.y + off.y, top - BEAM_DROP), 0.07, "steel", seg=5)
    # transverse knee braces every other bent
    for idx, (c, nrm, tdir) in enumerate(bents):
        if idx % 2:
            continue
        for s in (-1, 1):
            x0, y0 = c[0] + nrm[0] * s * w / 2, c[1] + nrm[1] * s * w / 2
            x1, y1 = c[0] + nrm[0] * s * (w / 2 - 1.6), c[1] + nrm[1] * s * (w / 2 - 1.6)
            b.rod((x0, y0, top - BEAM_DROP - 1.8), (x1, y1, top - BEAM_DROP - BEAM_H / 2), 0.06, "steel", seg=5)
    me = b.to_mesh("rack_" + rack["id"])
    return add_obj(coll, "rack_" + rack["id"], me)


def _over_rack(p, racks):
    """Return (rack, levels) when the 2D point p lies over the rack footprint."""
    best = None
    for rack in racks:
        w = float(rack.get("width", 8.0))
        poly = rack["polyline"]
        for a, bb in zip(poly[:-1], poly[1:]):
            ax, ay, bx, by = a[0], a[1], bb[0], bb[1]
            dx, dy = bx - ax, by - ay
            L2 = dx * dx + dy * dy
            if L2 < 1e-9:
                continue
            t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2))
            d = math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))
            if d < w / 2 + 0.2:
                return rack
    return best


def make_pipe_supports(coll, routes, racks, spacing=9.0, max_count=1500):
    """Shoes and posts under horizontal pipe runs so nothing floats: a shoe on the rack cross beam when the
    pipe runs over a rack, otherwise a steel post down to the ground."""
    b = MB()
    count = 0
    for rt in routes:
        r = visual_diameter(rt["diameter"]) / 2.0
        pts = [Vector(p) for p in rt["points"]]
        for p, q in zip(pts[:-1], pts[1:]):
            d = q - p
            if abs(d.z) > 1e-6 or d.length < 3.0:
                continue
            n = max(1, int(d.length // spacing))
            for k in range(n):
                f = (k + 0.5) / n
                pos = p + d * f
                if (pos - p).length < 1.2 or (q - pos).length < 1.2:
                    continue
                bottom = pos.z - r
                rack = _over_rack((pos.x, pos.y), racks)
                base = 0.0
                if rack is not None:
                    lv = [float(z) - BEAM_DROP + BEAM_H / 2 for z in rack.get("levels", [])]
                    below = [z for z in lv if z <= bottom + 0.02]
                    if below:
                        base = max(below)
                if bottom - base < 0.04:
                    continue
                if count >= max_count:
                    break
                ang = math.degrees(math.atan2(d.y, d.x))
                hgt = bottom - base
                if rack is not None and base > 0:
                    b.box((pos.x, pos.y, base + hgt / 2), (0.3, 0.3, hgt), "steel", 0.02, rot_z=ang)
                    b.box((pos.x, pos.y, bottom + 0.0), (0.4, 0.4, 0.06), "steel", 0.01, rot_z=ang)
                else:
                    b.box((pos.x, pos.y, base + hgt / 2), (0.28, 0.28, hgt), "steel", 0.02, rot_z=ang)
                    b.box((pos.x, pos.y, base + 0.1), (0.7, 0.7, 0.2), "concrete", 0.03, rot_z=ang)
                    b.box((pos.x, pos.y, bottom - 0.03), (0.5, 0.5, 0.08), "steel", 0.015, rot_z=ang)
                count += 1
    if b.empty():
        return None
    me = b.to_mesh("rack_pipe_supports")
    return add_obj(coll, "rack_pipe_supports", me)


# ----------------------------------------------------------------------------
# Scanned paper
# ----------------------------------------------------------------------------


def make_paper(coll, layout, image_path, z=0.35, thick=0.05):
    g = layout["ground"]
    A = g["pixel_to_world"]
    W, H = 3405.0, 2206.0
    img = bpy.data.images.load(str(image_path), check_existing=True)
    try:
        W, H = float(img.size[0]), float(img.size[1])
    except Exception:
        pass

    def world(u, v):
        return (A[0][0] * u + A[0][1] * v + A[0][2], A[1][0] * u + A[1][1] * v + A[1][2])

    c = [world(0, 0), world(W, 0), world(W, H), world(0, H)]
    uvs = [(0, 1), (1, 1), (1, 0), (0, 0)]
    mat = bpy.data.materials.new("mat_paper")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], o.inputs["Surface"])
    M.set_in(bsdf, "Roughness", 0.9)
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.interpolation = "Cubic"
    tex.extension = "CLIP"
    img.colorspace_settings.name = "sRGB"
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(tc.outputs["UV"], tex.inputs["Vector"])
    gain = nt.nodes.new("ShaderNodeMix")
    gain.data_type = "RGBA"
    gain.blend_type = "MULTIPLY"
    M.sock(gain, "Factor_Float").default_value = 1.0
    M.sock(gain, "B_Color").default_value = (1.22, 1.21, 1.18, 1.0)
    nt.links.new(tex.outputs["Color"], M.sock(gain, "A_Color"))
    nt.links.new(M.sock(gain, "Result_Color"), bsdf.inputs["Base Color"])
    # wipe: alpha = 1 where the paper remains
    wipe = nt.nodes.new("ShaderNodeValue")
    wipe.name = "wipe"
    wipe.label = "wipe"
    wipe.outputs[0].default_value = 0.0
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["UV"], sep.inputs["Vector"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 5.0
    nz.inputs["Detail"].default_value = 4.0
    nt.links.new(tc.outputs["UV"], nz.inputs["Vector"])
    fld = nt.nodes.new("ShaderNodeMath")
    fld.operation = "MULTIPLY_ADD"
    nt.links.new(nz.outputs["Fac"], fld.inputs[0])
    fld.inputs[1].default_value = 0.30
    xs = nt.nodes.new("ShaderNodeMath")
    xs.operation = "MULTIPLY"
    nt.links.new(sep.outputs["X"], xs.inputs[0])
    xs.inputs[1].default_value = 0.85
    nt.links.new(xs.outputs[0], fld.inputs[2])
    thr = nt.nodes.new("ShaderNodeMath")
    thr.operation = "MULTIPLY_ADD"
    nt.links.new(wipe.outputs[0], thr.inputs[0])
    thr.inputs[1].default_value = 1.45
    thr.inputs[2].default_value = -0.25
    df = nt.nodes.new("ShaderNodeMath")
    df.operation = "SUBTRACT"
    nt.links.new(fld.outputs[0], df.inputs[0])
    nt.links.new(thr.outputs[0], df.inputs[1])
    al = nt.nodes.new("ShaderNodeMapRange")
    al.clamp = True
    al.inputs["From Min"].default_value = 0.0
    al.inputs["From Max"].default_value = 0.10
    nt.links.new(df.outputs[0], al.inputs["Value"])
    nt.links.new(al.outputs["Result"], bsdf.inputs["Alpha"])
    try:
        mat.surface_render_method = "BLENDED"
    except Exception:
        pass
    mat.use_transparent_shadow = False if hasattr(mat, "use_transparent_shadow") else None
    edge = bpy.data.materials.get("mat_paper_edge")
    if edge is None:
        edge, _, bs2 = M.new_mat("mat_paper_edge")
        bs2.inputs["Base Color"].default_value = hex_to_linear("#D9D5CB")
        bs2.inputs["Roughness"].default_value = 0.9
    top = [(p[0], p[1], z) for p in c]
    bot = [(p[0], p[1], z - thick) for p in c]
    verts = top + bot
    # the corner ring is clockwise seen from above (v grows to the south): flip the faces
    faces = [(0, 3, 2, 1)]
    fm = [0]
    fuv = [[uvs[0], uvs[3], uvs[2], uvs[1]]]
    for i in range(4):
        j = (i + 1) % 4
        faces.append((i, j, 4 + j, 4 + i))
        fm.append(1)
        fuv.append([(0, 0)] * 4)
    # outward orientation of the top face: ensure counter clockwise seen from above
    me = mesh_from_arrays("paper", verts, faces, face_mats=fm, mat_names=["mat_paper", "mat_paper_edge"],
                          face_uvs=fuv, smooth=False)
    ob = add_obj(coll, "paper", me)
    ob["wipe_node"] = "wipe"
    return ob, mat
