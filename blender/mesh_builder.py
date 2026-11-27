"""Procedural mesh primitives and a small mesh accumulator (bpy, bmesh, mathutils).

Primitives return (verts, faces) in a local frame; MB.add places them with a matrix and a material name.
Normals: all faces smooth, edges sharper than SMOOTH_ANGLE are marked sharp (see MB.to_mesh).
"""

import math
from functools import lru_cache

import bmesh
import bpy
from mathutils import Matrix, Vector

SMOOTH_ANGLE = math.radians(38.0)


# ----------------------------------------------------------------------------
# Matrices
# ----------------------------------------------------------------------------


def T(x=0.0, y=0.0, z=0.0):
    return Matrix.Translation((x, y, z))


def RZ(deg):
    return Matrix.Rotation(math.radians(deg), 4, "Z")


def RX(deg):
    return Matrix.Rotation(math.radians(deg), 4, "X")


def RY(deg):
    return Matrix.Rotation(math.radians(deg), 4, "Y")


def S(x=1.0, y=None, z=None):
    y = x if y is None else y
    z = x if z is None else z
    return Matrix.Diagonal((x, y, z, 1.0))


def between(p0, p1):
    """Matrix that maps local +Z (length 1 at z = 1) onto the segment p0 -> p1 (translation at p0)."""
    a, b = Vector(p0), Vector(p1)
    d = b - a
    length = d.length
    if length < 1e-9:
        return T(*a) @ S(1, 1, 1e-6)
    q = Vector((0.0, 0.0, 1.0)).rotation_difference(d.normalized())
    return T(*a) @ q.to_matrix().to_4x4() @ S(1.0, 1.0, length)


# ----------------------------------------------------------------------------
# Primitives (pure geometry)
# ----------------------------------------------------------------------------


@lru_cache(maxsize=512)
def p_box(sx, sy, sz, bevel=0.0):
    """Box centred at the origin; bevel > 0 rounds the edges with 2 segments."""
    hx, hy, hz = sx / 2, sy / 2, sz / 2
    if bevel <= 1e-6:
        verts = [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
                 (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]
        faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        return verts, faces
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= sx
        v.co.y *= sy
        v.co.z *= sz
    b = min(bevel, 0.45 * min(sx, sy, sz))
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=b, segments=2, profile=0.5, affect="EDGES")
    verts = [tuple(v.co) for v in bm.verts]
    idx = {v: i for i, v in enumerate(bm.verts)}
    faces = [tuple(idx[v] for v in f.verts) for f in bm.faces]
    bm.free()
    return verts, faces


def p_lathe(profile, seg=32):
    """Revolve a list of (r, z) points around Z. Traverse counter clockwise around the solid
    (bottom axis outwards, up the wall, inwards at the top) so that normals face outwards."""
    verts, faces, rings = [], [], []
    for r, z in profile:
        if r < 1e-6:
            verts.append((0.0, 0.0, z))
            rings.append(len(verts) - 1)
        else:
            ring = []
            for i in range(seg):
                a = 2 * math.pi * i / seg
                verts.append((r * math.cos(a), r * math.sin(a), z))
                ring.append(len(verts) - 1)
            rings.append(ring)
    for k in range(len(profile) - 1):
        a, b = rings[k], rings[k + 1]
        a_pt, b_pt = isinstance(a, int), isinstance(b, int)
        if a_pt and b_pt:
            continue
        for i in range(seg):
            j = (i + 1) % seg
            if a_pt:
                faces.append((a, b[j], b[i]))
            elif b_pt:
                faces.append((a[i], a[j], b))
            else:
                faces.append((a[i], a[j], b[j], b[i]))
    return verts, faces


def p_cyl(r, h, seg=24, r2=None):
    """Closed cylinder or frustum from z = 0 to z = h (r at the bottom, r2 at the top)."""
    r2 = r if r2 is None else r2
    return p_lathe([(0.0, 0.0), (r, 0.0), (r2, h), (0.0, h)], seg)


def p_tube(r_in, r_out, h, seg=24):
    """Open ring (washer extruded), z from 0 to h."""
    return p_lathe([(r_in, 0.0), (r_out, 0.0), (r_out, h), (r_in, h)], seg)


def head_points(R, hh, n=7, top=True):
    """Points of an elliptical head (semi axes R, hh) from the shell edge to the apex, as (r, dz)."""
    pts = []
    for i in range(n + 1):
        a = (math.pi / 2) * i / n
        pts.append((R * math.cos(a), hh * math.sin(a)))
    return pts


def p_vessel(R, z0, z1, hh, seg=32, n=7):
    """Vertical vessel body: bottom head, shell z0..z1, top head (elliptical, depth hh)."""
    prof = [(0.0, z0 - hh)]
    bottom = head_points(R, hh, n)
    for r, dz in reversed(bottom[:-1]):
        prof.append((r, z0 - dz))
    prof.append((R, z0))
    prof.append((R, z1))
    for r, dz in bottom[1:]:
        prof.append((r, z1 + dz))
    return p_lathe(prof, seg)


def p_torus(R, r, seg=24, rseg=6):
    verts, faces = [], []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        for j in range(rseg):
            b = 2 * math.pi * j / rseg
            rr = R + r * math.cos(b)
            verts.append((rr * math.cos(a), rr * math.sin(a), r * math.sin(b)))
    for i in range(seg):
        i2 = (i + 1) % seg
        for j in range(rseg):
            j2 = (j + 1) % rseg
            faces.append((i * rseg + j, i2 * rseg + j, i2 * rseg + j2, i * rseg + j2))
    return verts, faces


def p_prism(poly, z0, z1):
    """Extrude a simple polygon [(x, y), ...] (counter clockwise) between z0 and z1."""
    n = len(poly)
    verts = [(x, y, z0) for x, y in poly] + [(x, y, z1) for x, y in poly]
    faces = [tuple(range(n - 1, -1, -1)), tuple(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    return verts, faces


def p_star(n, r_out, r_in, h):
    pts = []
    for i in range(2 * n):
        a = math.pi * i / n
        r = r_out if i % 2 == 0 else r_in
        pts.append((r * math.cos(a), r * math.sin(a)))
    return p_prism(pts, 0.0, h)


def p_ellipsoid(rx, ry, rz, seg=16, rings=8):
    prof = []
    for i in range(rings + 1):
        a = -math.pi / 2 + math.pi * i / rings
        prof.append((max(0.0, math.cos(a)), math.sin(a)))
    prof[0] = (0.0, -1.0)
    prof[-1] = (0.0, 1.0)
    v, f = p_lathe([(r, z) for r, z in prof], seg)
    return [(x * rx, y * ry, z * rz) for x, y, z in v], f


# ----------------------------------------------------------------------------
# Accumulator
# ----------------------------------------------------------------------------


class MB:
    """Collects geometry from several primitives and creates one mesh with material slots."""

    def __init__(self):
        self.verts, self.faces, self.fmat, self.mats = [], [], [], []

    def _mi(self, name):
        if name not in self.mats:
            self.mats.append(name)
        return self.mats.index(name)

    def add(self, vf, mat, xf=None):
        verts, faces = vf
        base = len(self.verts)
        if xf is not None:
            self.verts.extend(tuple(xf @ Vector(v)) for v in verts)
        else:
            self.verts.extend(verts)
        mi = self._mi(mat)
        self.faces.extend(tuple(base + i for i in f) for f in faces)
        self.fmat.extend([mi] * len(faces))

    # conveniences ---------------------------------------------------------
    def box(self, c, size, mat, bevel=0.05, rot_z=0.0):
        xf = T(*c) @ (RZ(rot_z) if rot_z else Matrix.Identity(4))
        self.add(p_box(round(size[0], 4), round(size[1], 4), round(size[2], 4), round(bevel, 4)), mat, xf)

    def box_min(self, lo, hi, mat, bevel=0.05):
        c = [(lo[i] + hi[i]) / 2 for i in range(3)]
        s = [abs(hi[i] - lo[i]) for i in range(3)]
        self.box(c, s, mat, bevel)

    def cyl(self, c, r, h, mat, seg=24, r2=None, axis="z"):
        vf = p_cyl(r, h, seg, r2)
        if axis == "z":
            xf = T(*c)
        elif axis == "x":
            xf = T(*c) @ RY(90)
        else:
            xf = T(*c) @ RX(-90)
        self.add(vf, mat, xf)

    def rod(self, p0, p1, r, mat, seg=6):
        self.add(p_cyl(1.0, 1.0, seg), mat, between(p0, p1) @ S(r, r, 1.0))

    def torus(self, c, R, r, mat, seg=24, rseg=5):
        self.add(p_torus(R, r, seg, rseg), mat, T(*c))

    def lathe(self, c, profile, mat, seg=32, axis="z"):
        xf = T(*c)
        if axis == "x":
            xf = xf @ RY(90)
        elif axis == "y":
            xf = xf @ RX(-90)
        self.add(p_lathe(profile, seg), mat, xf)

    def empty(self):
        return not self.faces

    # mesh creation --------------------------------------------------------
    def to_mesh(self, name, smooth=True):
        me = bpy.data.meshes.new(name)
        me.from_pydata(self.verts, [], self.faces)
        me.update()
        for i, mname in enumerate(self.mats):
            me.materials.append(bpy.data.materials["mat_" + mname])
        if self.fmat:
            me.polygons.foreach_set("material_index", self.fmat)
        bm = bmesh.new()
        bm.from_mesh(me)
        for f in bm.faces:
            f.smooth = smooth
        if smooth:
            for e in bm.edges:
                if len(e.link_faces) == 2:
                    try:
                        ang = e.calc_face_angle(0.0)
                    except ValueError:
                        ang = 0.0
                    e.smooth = ang < SMOOTH_ANGLE
        bm.to_mesh(me)
        bm.free()
        me.update()
        return me


def mesh_from_arrays(name, verts, faces, face_mats=None, mat_names=(), face_uvs=None, uv_name="UVMap",
                     smooth=True):
    """Create a mesh from raw lists. face_uvs: per face, a list of (u, v) per corner."""
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    for mname in mat_names:
        me.materials.append(bpy.data.materials["mat_" + mname] if ("mat_" + mname) in bpy.data.materials
                            else bpy.data.materials[mname])
    if face_mats is not None and len(face_mats) == len(me.polygons):
        me.polygons.foreach_set("material_index", face_mats)
    if face_uvs is not None:
        uvl = me.uv_layers.new(name=uv_name)
        k = 0
        for poly, fuv in zip(me.polygons, face_uvs):
            for li, uv in zip(poly.loop_indices, fuv):
                uvl.data[li].uv = uv
                k += 1
    apply_auto_smooth(me, smooth)
    return me


def apply_auto_smooth(me, smooth=True):
    bm = bmesh.new()
    bm.from_mesh(me)
    for f in bm.faces:
        f.smooth = smooth
    if smooth:
        for e in bm.edges:
            if len(e.link_faces) == 2:
                try:
                    ang = e.calc_face_angle(0.0)
                except ValueError:
                    ang = 0.0
                e.smooth = ang < SMOOTH_ANGLE
    bm.to_mesh(me)
    bm.free()
    me.update()
