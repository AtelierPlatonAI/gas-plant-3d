"""Keyframe helpers (linear interpolation by default)."""

import bpy


def use_linear_keys():
    try:
        bpy.context.preferences.edit.keyframe_new_interpolation_type = "LINEAR"
    except Exception:
        pass


def key_prop(idb, owner, prop, frame, value, index=-1):
    """Set owner.prop[index] = value and keyframe it. owner is the struct that holds `prop`
    (an object, a socket...), idb is unused but kept for readability."""
    if index >= 0:
        getattr(owner, prop)[index] = value
        owner.keyframe_insert(prop, index=index, frame=frame)
    else:
        setattr(owner, prop, value)
        owner.keyframe_insert(prop, frame=frame)


def key_socket(sock, frame, value):
    sock.default_value = value
    sock.keyframe_insert("default_value", frame=frame)


def key_series(sock, keys):
    """keys: list of (frame, value) with strictly increasing frames."""
    last = None
    for f, v in keys:
        if last is not None and f <= last:
            f = last + 1e-3
        key_socket(sock, f, v)
        last = f


def thin(keys, tol=1e-4):
    """Drop interior keys that are on the straight line between their neighbours."""
    if len(keys) <= 2:
        return keys
    out = [keys[0]]
    for i in range(1, len(keys) - 1):
        f0, v0 = out[-1]
        f1, v1 = keys[i]
        f2, v2 = keys[i + 1]
        t = (f1 - f0) / (f2 - f0) if f2 != f0 else 0
        if abs(v0 + (v2 - v0) * t - v1) > tol:
            out.append(keys[i])
    out.append(keys[-1])
    return out


def fcurves_of(idb):
    ad = getattr(idb, "animation_data", None)
    if not ad or not ad.action:
        return []
    act = ad.action
    try:
        return list(act.fcurves)
    except AttributeError:
        pass
    res = []
    for layer in act.layers:
        for strip in layer.strips:
            for cb in strip.channelbags:
                res.extend(cb.fcurves)
    return res
