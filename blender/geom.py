"""Geometry helpers: polylines, ribbons and sweeps (pipes, rails)."""

import math

from mathutils import Vector

from mesh_builder import mesh_from_arrays


def fillet(points, radius, n=6):
    """Round the corners of a 3D polyline with quadratic Beziers (radius limited by segment length)."""
    pts = [Vector(p) for p in points]
    clean = [pts[0]]
    for p in pts[1:]:
        if (p - clean[-1]).length > 1e-4:
            clean.append(p)
    pts = clean
    if len(pts) < 3:
        return pts
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        a, b, c = pts[i - 1], pts[i], pts[i + 1]
        d1, d2 = a - b, c - b
        l1, l2 = d1.length, d2.length
        d1n, d2n = d1 / l1, d2 / l2
        if abs(d1n.dot(d2n)) > 0.999:
            out.append(b)
            continue
        rr = min(radius, 0.45 * l1, 0.45 * l2)
        p0, p2 = b + d1n * rr, b + d2n * rr
        for k in range(n + 1):
            t = k / n
            out.append((1 - t) ** 2 * p0 + 2 * t * (1 - t) * b + t * t * p2)
    out.append(pts[-1])
    # drop duplicates
    res = [out[0]]
    for p in out[1:]:
        if (p - res[-1]).length > 1e-5:
            res.append(p)
    return res


def cumulative(points):
    s = [0.0]
    for i in range(1, len(points)):
        s.append(s[-1] + (points[i] - points[i - 1]).length)
    return s


def sweep(points, profile, up=None):
    """Sweep a closed 2D profile [(x, y), ...] along a polyline.

    Returns (verts, faces, face_uvs, total_length). The profile is placed in the plane normal to the
    path; x along the 'right' vector, y along 'up'. u = normalised distance along the path, v = index
    around the profile (0..1).
    """
    pts = [Vector(p) for p in points]
    n = len(pts)
    s = cumulative(pts)
    total = s[-1] or 1.0
    tangents = []
    for i in range(n):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == n - 1:
            t = pts[-1] - pts[-2]
        else:
            t = (pts[i] - pts[i - 1]).normalized() + (pts[i + 1] - pts[i]).normalized()
        tangents.append(t.normalized())
    # frames
    frames = []
    prev_right = None
    for i in range(n):
        t = tangents[i]
        if up is not None:
            right = t.cross(Vector(up))
            if right.length < 1e-6:
                right = prev_right if prev_right is not None else Vector((1, 0, 0))
            right.normalize()
        else:
            if prev_right is None:
                ref = Vector((0, 0, 1)) if abs(t.z) < 0.9 else Vector((1, 0, 0))
                right = t.cross(ref).normalized()
            else:
                right = prev_right - t * prev_right.dot(t)
                if right.length < 1e-6:
                    right = t.cross(Vector((0, 0, 1))).normalized()
                right.normalize()
        prev_right = right
        upv = right.cross(t).normalized() if up is None else Vector(up)
        if up is not None:
            upv = right.cross(t).normalized()
        frames.append((right, upv))
    m = len(profile)
    verts, faces, fuvs = [], [], []
    for i in range(n):
        right, upv = frames[i]
        for (px, py) in profile:
            verts.append(tuple(pts[i] + right * px + upv * py))
    for i in range(n - 1):
        u0, u1 = s[i] / total, s[i + 1] / total
        for j in range(m):
            j2 = (j + 1) % m
            faces.append((i * m + j, (i + 1) * m + j, (i + 1) * m + j2, i * m + j2))
            fuvs.append([(u0, j / m), (u1, j / m), (u1, (j + 1) / m), (u0, (j + 1) / m)])
    # end caps (own vertices so that edges stay sharp)
    for idx, u in ((0, 0.0), (n - 1, 1.0)):
        base = len(verts)
        right, upv = frames[idx]
        for (px, py) in profile:
            verts.append(tuple(pts[idx] + right * px + upv * py))
        ring = list(range(base, base + m))
        if idx == 0:
            ring = ring[::-1]
        faces.append(tuple(ring))
        fuvs.append([(u, (k + 0.5) / m) for k in range(m)])
    return verts, faces, fuvs, total


def circle_profile(r, n=14):
    return [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def ribbon(points2d, width, z, offset=0.0):
    """Flat ribbon along a 2D polyline. Returns verts, faces, face_uvs (u = metres, v = 0..1 across)."""
    pts = [Vector((p[0], p[1])) for p in points2d]
    n = len(pts)
    verts, faces, fuvs = [], [], []
    s = [0.0]
    for i in range(1, n):
        s.append(s[-1] + (pts[i] - pts[i - 1]).length)
    for i in range(n):
        if i == 0:
            t = pts[1] - pts[0]
            miter = 1.0
        elif i == n - 1:
            t = pts[-1] - pts[-2]
            miter = 1.0
        else:
            t1 = (pts[i] - pts[i - 1]).normalized()
            t2 = (pts[i + 1] - pts[i]).normalized()
            t = t1 + t2
            miter = 1.0 / max(0.5, (t.normalized().dot(t1)))
        t = t.normalized()
        nrm = Vector((-t.y, t.x))
        left = pts[i] + nrm * (width / 2 * miter + offset)
        right = pts[i] - nrm * (width / 2 * miter - offset)
        verts.append((right.x, right.y, z))
        verts.append((left.x, left.y, z))
    for i in range(n - 1):
        a, b = 2 * i, 2 * i + 1
        c, d = 2 * i + 2, 2 * i + 3
        faces.append((a, c, d, b))
        fuvs.append([(s[i], 0.0), (s[i + 1], 0.0), (s[i + 1], 1.0), (s[i], 1.0)])
    return verts, faces, fuvs


def offset_polyline(points2d, offset):
    """Offset a 2D polyline to its left by `offset` metres (miter joins)."""
    pts = [Vector((p[0], p[1])) for p in points2d]
    n = len(pts)
    out = []
    for i in range(n):
        if i == 0:
            t = (pts[1] - pts[0]).normalized()
            m = 1.0
        elif i == n - 1:
            t = (pts[-1] - pts[-2]).normalized()
            m = 1.0
        else:
            t1 = (pts[i] - pts[i - 1]).normalized()
            t2 = (pts[i + 1] - pts[i]).normalized()
            t = (t1 + t2).normalized()
            m = 1.0 / max(0.5, t.dot(t1))
        nrm = Vector((-t.y, t.x))
        out.append(pts[i] + nrm * offset * m)
    return [(p.x, p.y) for p in out]
