"""Storyboard: camera poses, captions, label windows, French node descriptions.

Shared by build_scene.py (camera), project_labels.py and compose.py (text). Pure Python.
"""

import math

from common import (CUT, FPS, N_FRAMES, SUN_ELEVATION_DEG, TIMELINE_VIDEO, TRIM_START_S, Scenario, clamp, interp, sim_of_video,
                    video_of_sim)

SENSOR_W = 36.0
ASPECT = 2700.0 / 2160.0  # height / width
SHIFT_Y = 0.0

# ----------------------------------------------------------------------------
# Texts (French)
# ----------------------------------------------------------------------------

CAPTION_INTRO = ("Un vrai plan d’usine : hydrogène et ammoniac, Texas",
                 "Plan Uhde 2013, dossier public de l’EPA")
CAPTION_NORMAL = "Marche normale : azote + hydrogène → ammoniac"
CAPTION_TRIP = "La séparation d’air s’arrête"
CAPTION_BACKUP = "Le secours azote prend le relais"
CAPTION_FLARE = "L’hydrogène en trop part à la torchère"
CAPTION_RAMP = "On baisse le reformeur : la torchère s’éteint"
END_LINE_1 = "Simulation DWSIM sur un plan public · valeurs plausibles, pas l’usine réelle"
END_LINE_2 = "atelier-platon.ai"

NODE_NAMES_FR = {
    "ASU": "S\u00e9paration d\u2019air", "N2_BACKUP": "Secours azote", "DESULF": "D\u00e9sulfuration",
    "REFORMER": "Reformeur", "CO_SHIFT": "Conversion du CO", "PSA": "PSA", "H2_FLARE": "Torch\u00e8re H\u2082",
    "SYNGAS_COMP": "Compression du gaz de synth\u00e8se", "NH3_SYNTH": "Synth\u00e8se d\u2019ammoniac",
    "NH3_STARTUP_HEATER": "R\u00e9chauffeur de d\u00e9marrage", "REFRIG": "R\u00e9frig\u00e9ration",
    "NH3_RECOV": "R\u00e9cup\u00e9ration NH\u2083", "NH3_FLARE": "Torch\u00e8re NH\u2083",
    "STEAM_TURB": "Turbines \u00e0 vapeur", "BFW": "Eau de chaudi\u00e8re", "POLISH": "Traitement de l\u2019eau",
    "COOLING_WATER": "Tour de refroidissement", "IA_PA": "Air instruments", "SUBSTATION": "Poste \u00e9lectrique",
}


def node_name_fr(node, fallback=""):
    return NODE_NAMES_FR.get(node, fallback)


NODE_DESCRIPTIONS = {
    "ASU": "Sépare l’air en azote et en oxygène à très basse température (boîte froide).",
    "N2_BACKUP": "Azote liquide stocké puis vaporisé à l’air ambiant quand la séparation d’air s’arrête.",
    "DESULF": "Retire le soufre du gaz naturel avant le reformage.",
    "REFORMER": "Four qui transforme gaz naturel et vapeur en gaz de synthèse riche en hydrogène.",
    "CO_SHIFT": "Convertit le monoxyde de carbone en hydrogène supplémentaire.",
    "PSA": "Purifie l’hydrogène par adsorption modulée en pression.",
    "H2_FLARE": "Brûle l’hydrogène en excès quand le réseau n’est pas équilibré.",
    "SYNGAS_COMP": "Comprime le mélange azote + hydrogène vers la boucle de synthèse.",
    "NH3_SYNTH": "Réacteur où l’azote et l’hydrogène forment l’ammoniac.",
    "NH3_STARTUP_HEATER": "Four d’appoint qui chauffe le convertisseur au démarrage.",
    "REFRIG": "Refroidit l’ammoniac pour le liquéfier.",
    "NH3_RECOV": "Récupère l’ammoniac des gaz de purge.",
    "NH3_FLARE": "Torchère de sécurité de l’ammoniac (veilleuse seule ici).",
    "STEAM_TURB": "Turbines à vapeur qui entraînent les compresseurs.",
    "BFW": "Eau d’alimentation des chaudières.",
    "POLISH": "Traite l’eau avant son entrée en chaudière.",
    "COOLING_WATER": "Tour de refroidissement : l’eau chaude est refroidie par des ventilateurs.",
    "IA_PA": "Air comprimé pour les instruments et l’usine.",
    "SUBSTATION": "Poste électrique du site.",
}

# Label windows (video seconds): node ids, shown while in frame, at most 4 at a time
LABEL_WINDOWS_V1 = [
    (6.8, 10.6, ["ASU", "REFORMER", "NH3_SYNTH", "PSA"]),
    (10.6, 16.3, ["ASU", "N2_BACKUP", "SYNGAS_COMP"]),
    (16.3, 24.0, ["H2_FLARE", "PSA", "REFORMER"]),
]
# v2: the follow shots label the units the front is about to reach (times follow the timeline keys of common.py);
# during the wide hold the four landmark units are labelled, the ASU label stays through the drain follow, where it
# shows its stopped state
LABEL_WINDOWS_V2 = [
    (5.3, 7.5, ["DESULF"]),
    (6.3, 8.7, ["REFORMER"]),
    (7.7, 10.0, ["CO_SHIFT"]),
    (8.9, 11.0, ["PSA"]),
    (10.8, 12.6, ["SYNGAS_COMP"]),
    (11.4, 12.9, ["NH3_SYNTH"]),
    (14.1, 17.9, ["ASU", "REFORMER", "PSA", "NH3_SYNTH"]),
    (17.9, 22.0, ["ASU"]),
    (18.4, 21.9, ["N2_BACKUP"]),
    (20.2, 23.3, ["SYNGAS_COMP"]),
    (23.5, 25.6, ["PSA"]),
    (24.4, 28.2, ["H2_FLARE"]),
    (33.9, 37.1, ["H2_FLARE", "REFORMER", "ASU"]),
]
LABEL_WINDOWS = LABEL_WINDOWS_V2 if CUT == "v2" else LABEL_WINDOWS_V1
LABEL_FADE = 0.35

# v2 shot boundaries (video seconds), straight from the timeline keys of common.py (see spec/video_v2.md)
_TL = TIMELINE_VIDEO
SHOT_V2 = {"f1": (_TL[1], _TL[2]), "wide_end": _TL[3], "f2": (_TL[4], _TL[5]), "f3": (_TL[6], _TL[7]),
           "close": (_TL[8], _TL[9]), "end": (_TL[10], _TL[11])} if CUT == "v2" else None

# v2 captions
CAPTION_V2_NG = "Le gaz naturel entre dans le reformeur"
CAPTION_V2_H2 = "Il en sort de l’hydrogène"
CAPTION_V2_SYN = "Hydrogène + azote → ammoniac"
CAPTION_V2_NORMAL = "Marche normale\u00a0: environ 1\u00a0000\u00a0t d’ammoniac par jour"
CAPTION_V2_INCIDENT = "Incident simul\u00e9\u00a0: la s\u00e9paration d\u2019air s\u2019arr\u00eate"
CAPTION_V2_BACKUP = "Plus d\u2019azote\u00a0: le secours prend le relais, \u00e0 60\u00a0%"
CAPTION_V2_TONS = "Jusqu\u2019\u00e0 4 tonnes d\u2019hydrog\u00e8ne par heure"
CAPTION_V2_RAMP = "On baisse le reformeur\u00a0: la torch\u00e8re s\u2019\u00e9teint au bout de 19 minutes"


def captions(scen):
    """List of dicts {start, end, text, small}. Times follow the events when the scenario has them."""
    if CUT == "v2":
        return captions_v2(scen)
    t_trip = scen.event_video_time("asu_trip", 11.5) if scen else 11.5
    caps = [
        {"start": 0.0, "end": 2.5, "text": CAPTION_INTRO[0], "small": CAPTION_INTRO[1]},
        {"start": 6.0, "end": t_trip - 0.2, "text": CAPTION_NORMAL},
        {"start": t_trip - 0.2, "end": t_trip + 1.7, "text": CAPTION_TRIP},
        {"start": t_trip + 1.7, "end": 16.0, "text": CAPTION_BACKUP},
        {"start": 16.0, "end": 21.0, "text": CAPTION_FLARE},
        {"start": 21.0, "end": 24.0, "text": CAPTION_RAMP},
    ]
    return caps


def captions_v2(scen):
    """v2 captions, one at a time. The times of the follow shots come from the front arrivals of the timeline
    (common.py): the gas front enters the reformer at sim 38 s (7.3 s), leaves the PSA at 70 s (9.9 s), reaches the
    synthesis loop at 102 s (12.5 s). The incident caption starts just before the trip (during the approach to the
    ASU) and lasts until the backup starts (sim 330 s), the next one until the flare follow starts. Neighbouring
    captions share their boundary: the old one has faded out when the new one starts to fade in (compose.py)."""
    t_trip = scen.event_video_time("asu_trip", 18.1) if scen else 18.1
    t_backup = scen.event_video_time("backup_start", 21.2) if scen else 21.2
    t0_incident = min(t_trip - 0.2, t_backup - CAPTION_MIN_S)
    return [
        # the encoded video starts at TRIM_START_S: the intro caption starts there and keeps its minimum time
        {"start": TRIM_START_S, "end": max(2.5, TRIM_START_S + CAPTION_MIN_S), "text": CAPTION_INTRO[0],
         "small": CAPTION_INTRO[1]},
        {"start": 4.7, "end": 7.3, "text": CAPTION_V2_NG},
        {"start": 7.3, "end": 9.9, "text": CAPTION_V2_H2},
        {"start": 9.9, "end": SHOT_V2["f1"][1], "text": CAPTION_V2_SYN},
        {"start": SHOT_V2["f1"][1], "end": t0_incident, "text": CAPTION_V2_NORMAL},
        {"start": t0_incident, "end": t_backup, "text": CAPTION_V2_INCIDENT, "incident": True},
        {"start": t_backup, "end": SHOT_V2["f3"][0], "text": CAPTION_V2_BACKUP, "incident": True},
        {"start": SHOT_V2["f3"][0], "end": SHOT_V2["close"][0], "text": CAPTION_FLARE, "incident": True},
        {"start": SHOT_V2["close"][0], "end": SHOT_V2["close"][1], "text": CAPTION_V2_TONS, "incident": True},
        {"start": SHOT_V2["close"][1], "end": SHOT_V2["end"][0], "text": CAPTION_V2_RAMP, "incident": True},
    ]


CAPTION_FADE = 0.3  # v1: cross fade
CAPTION_FADE_V2 = 0.18  # v2: sequential, the old caption fades out, then the new one fades in
CAPTION_MIN_S = 2.2  # v2: minimum time on screen of a caption
if CUT == "v2":
    CHART_START = TIMELINE_VIDEO[2]
    CHART_FADE_OUT = (TIMELINE_VIDEO[10] - 0.3, TIMELINE_VIDEO[10] + 0.3)
    END_CARD = (TIMELINE_VIDEO[10], TIMELINE_VIDEO[11])
else:
    CHART_START = 10.0
    CHART_FADE_OUT = (23.6, 24.2)
    END_CARD = (24.0, 26.0)

# ----------------------------------------------------------------------------
# Camera
# ----------------------------------------------------------------------------


def pchip(xs, ys):
    """Monotone cubic Hermite interpolator (no overshoot), returns f(x)."""
    n = len(xs)
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / h[i] if h[i] > 1e-9 else 0.0 for i in range(n - 1)]
    m = [0.0] * n
    if n == 2:
        m = [d[0], d[0]]
    else:
        for i in range(1, n - 1):
            if d[i - 1] * d[i] > 0:
                w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
                m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
        m[0] = d[0] if d[0] * (d[0] if n == 2 else d[0]) >= 0 else 0.0
        m[-1] = d[-1]
        # end slopes: three point, limited
        m[0] = ((2 * h[0] + h[1]) * d[0] - h[0] * d[1]) / (h[0] + h[1])
        if m[0] * d[0] <= 0:
            m[0] = 0.0
        elif d[0] * d[1] <= 0 and abs(m[0]) > 3 * abs(d[0]):
            m[0] = 3 * d[0]
        m[-1] = ((2 * h[-1] + h[-2]) * d[-1] - h[-1] * d[-2]) / (h[-1] + h[-2])
        if m[-1] * d[-1] <= 0:
            m[-1] = 0.0
        elif d[-1] * d[-2] <= 0 and abs(m[-1]) > 3 * abs(d[-1]):
            m[-1] = 3 * d[-1]

    def f(x):
        if x <= xs[0]:
            return ys[0]
        if x >= xs[-1]:
            return ys[-1]
        i = 0
        while xs[i + 1] < x:
            i += 1
        t = (x - xs[i]) / h[i]
        h00 = 2 * t ** 3 - 3 * t ** 2 + 1
        h10 = t ** 3 - 2 * t ** 2 + t
        h01 = -2 * t ** 3 + 3 * t ** 2
        h11 = t ** 3 - t ** 2
        return h00 * ys[i] + h10 * h[i] * m[i] + h01 * ys[i + 1] + h11 * h[i] * m[i + 1]

    return f


def cam_axes(az_deg, pitch_deg):
    """Forward, right, up unit vectors of a camera at azimuth az (clockwise from plant north, seen from
    the target) and pitch (0 horizontal, 90 looking straight down)."""
    az, p = math.radians(az_deg), math.radians(pitch_deg)
    fwd = (-math.sin(az) * math.cos(p), -math.cos(az) * math.cos(p), -math.sin(p))
    right = (-math.cos(az), math.sin(az), 0.0)
    up = (right[1] * fwd[2] - right[2] * fwd[1], right[2] * fwd[0] - right[0] * fwd[2],
          right[0] * fwd[1] - right[1] * fwd[0])
    return fwd, right, up


def cam_position(target, dist, az_deg, pitch_deg):
    az, p = math.radians(az_deg), math.radians(pitch_deg)
    return (target[0] + dist * math.sin(az) * math.cos(p), target[1] + dist * math.cos(az) * math.cos(p),
            target[2] + dist * math.sin(p))


def fit_distance(points, target, az, pitch, focal, use_w=0.9, use_h=0.62):
    """Smallest distance at which all points fit in the usable part of the frame."""
    fwd, right, up = cam_axes(az, pitch)
    th = (SENSOR_W / 2) / focal
    tv = th * ASPECT
    best = 10.0
    for p in points:
        r = [p[i] - target[i] for i in range(3)]
        x = sum(r[i] * right[i] for i in range(3))
        y = sum(r[i] * up[i] for i in range(3))
        dep = sum(r[i] * fwd[i] for i in range(3))
        best = max(best, abs(x) / (th * use_w) - dep, abs(y) / (tv * use_h) - dep)
    return best


def object_by_node(layout):
    """Priority 1 object of each node."""
    res = {}
    for ob in layout["objects"]:
        n = ob.get("node")
        if n and ob.get("label_priority") == 1:
            res[n] = ob
    return res


def bbox_points(lo, hi, zmax):
    return [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (0.0, zmax)]


def route_point(points, frac):
    """Point at normalised arc length frac along a 3D polyline."""
    seg = [math.dist(points[i], points[i + 1]) for i in range(len(points) - 1)]
    total = sum(seg) or 1.0
    s = frac * total
    for i, l in enumerate(seg):
        if s <= l or i == len(seg) - 1:
            f = s / l if l else 0.0
            return tuple(points[i][k] + (points[i + 1][k] - points[i][k]) * f for k in range(3))
        s -= l
    return tuple(points[-1])


def camera_keys(layout, graph=None, scen=None):
    """Camera keys of the selected cut (GP3D_CUT). v2 needs the graph and the scenario (colour fronts)."""
    if CUT == "v2":
        import story_v2
        return story_v2.camera_keys_v2(layout, graph, scen)
    return camera_keys_v1(layout)


def camera_keys_v1(layout):
    """Return a list of (t, target(3), dist, az, pitch, focal, shift_y) following the storyboard.
    Low shots (pitch 24 to 30 degrees) show the horizon and the sky in the upper part of the frame."""
    g = layout["ground"]
    objs = layout["objects"]
    ox0, ox1 = min(o["center"][0] for o in objs), max(o["center"][0] for o in objs)
    oy0, oy1 = min(o["center"][1] for o in objs), max(o["center"][1] for o in objs)
    ext = g["model_extent"]
    lo, hi = (ox0 - 15, oy0 - 15), (ox1 + 15, oy1 + 15)
    cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    zmax = max([o["size"][2] + o.get("elevation", 0.0) for o in objs] + [30.0])
    by_node = object_by_node(layout)
    corners = g["image_corners_world"]
    sx = sum(c[0] for c in corners) / 4
    sy = sum(c[1] for c in corners) / 4
    sheet_w = max(c[0] for c in corners) - min(c[0] for c in corners)
    f = 35.0
    th = (SENSOR_W / 2) / f
    model_pts = bbox_points(lo, hi, zmax * 0.7)
    mx = (ext["min"][0] + ext["max"][0]) / 2
    my = (ext["min"][1] + ext["max"][1]) / 2

    def top_dist_for_width(w, use_w=0.96):
        return (w / 2) / (th * use_w)

    d_sheet = top_dist_for_width(sheet_w, 0.97)
    d_model_top = max(top_dist_for_width(ext["max"][0] - ext["min"][0] + 60, 0.94), 120.0)
    fw = 32.0
    az_w, p_w, sh_w = 214.0, 25.0, -0.05
    tgt_w = (cx, cy, 6.0)
    d_wide = fit_distance(model_pts, tgt_w, az_w, p_w, fw, 0.9, 0.5)
    az_w2, p_w2 = 203.0, 24.0
    d_wide2 = fit_distance(model_pts, tgt_w, az_w2, p_w2, fw, 0.9, 0.5) * 0.96

    def pos_of(node, default):
        o = by_node.get(node)
        return (o["center"][0], o["center"][1]) if o else default

    asu = pos_of("ASU", (lo[0] + 20, cy))
    vap = pos_of("N2_BACKUP", asu)
    flare = pos_of("H2_FLARE", (cx, cy))
    refo = pos_of("REFORMER", (hi[0] - 30, cy))
    asu_mid = ((asu[0] + vap[0]) / 2, (asu[1] + vap[1]) / 2, 10.0)

    keys = [
        (0.0, (sx, sy, 0.0), d_sheet, 180.0, 90.0, f, 0.0),
        (2.5, (mx, my, 0.0), d_model_top, 180.0, 90.0, f, 0.0),
        (6.0, tgt_w, d_wide, az_w, p_w, fw, sh_w),
        (10.0, tgt_w, d_wide2, az_w2, p_w2, fw, sh_w),
        (11.5, asu_mid, 150.0, 236.0, 25.0, 35.0, -0.06),
    ]
    route = None
    for rt in layout["routes"]:
        if rt["stream"] == "n2_to_syngas_comp":
            route = rt["points"]
    if route is None:
        route = [(asu[0], asu[1], 8.0), (cx, cy, 8.0)]
    follow = [(12.6, 0.28, 215.0, 26.0), (13.9, 0.55, 205.0, 27.0), (15.1, 0.85, 198.0, 28.0)]
    for t_, frac, az, pit in follow:
        p = route_point(route, frac)
        keys.append((t_, (p[0], p[1], 9.0), 135.0, az, pit, 35.0, -0.06))
    fl_h = by_node.get("H2_FLARE", {"size": [0, 0, 55]})["size"][2]
    pts = [(flare[0], flare[1], 0.0), (flare[0], flare[1], fl_h + 14.0), (flare[0] + 75, flare[1] + 35, 12.0),
           (flare[0] - 35, flare[1] + 35, 8.0)]
    tgt_f = (flare[0] + 18.0, flare[1] + 12.0, 30.0)
    az_f, p_f = 196.0, 28.0
    d_f = fit_distance(pts, tgt_f, az_f, p_f, 40.0, 0.8, 0.55)
    keys.append((16.0, tgt_f, d_f, az_f, p_f, 40.0, -0.04))
    keys.append((21.0, (tgt_f[0] + 14, tgt_f[1], 28.0), d_f * 0.97, 190.0, 27.0, 40.0, -0.04))
    keys.append((24.0, (cx, cy, 10.0), d_wide * 0.95, 200.0, 29.0, fw, -0.04))
    az_e = 208.0
    d_end = d_wide * 1.12
    shift = 0.1 * d_end
    keys.append((26.0, (cx + math.sin(math.radians(az_e)) * shift, cy + math.cos(math.radians(az_e)) * shift, 6.0),
                 d_end, az_e, 32.0, fw, -0.03))
    return keys


def camera_curve(keys):
    """Return pose(t) -> (target, dist, az, pitch, focal, shift_y) using monotone cubic interpolation."""
    ts = [k[0] for k in keys]
    ch = {
        "x": pchip(ts, [k[1][0] for k in keys]), "y": pchip(ts, [k[1][1] for k in keys]),
        "z": pchip(ts, [k[1][2] for k in keys]), "d": pchip(ts, [math.log(k[2]) for k in keys]),
        "az": pchip(ts, [k[3] for k in keys]), "p": pchip(ts, [k[4] for k in keys]),
        "f": pchip(ts, [k[5] for k in keys]), "s": pchip(ts, [k[6] for k in keys]),
    }

    def pose(t):
        return ((ch["x"](t), ch["y"](t), ch["z"](t)), math.exp(ch["d"](t)), ch["az"](t), ch["p"](t), ch["f"](t),
                ch["s"](t))

    return pose


def sun_direction(true_north_deg):
    """Unit vector toward the sun in the plant frame (x east, y north, z up)."""
    az_plant = SUN_TRUE_AZIMUTH + true_north_deg
    a = math.radians(az_plant)
    el = math.radians(SUN_ELEVATION_DEG)
    return (math.sin(a) * math.cos(el), math.cos(a) * math.cos(el), math.sin(el)), az_plant


SUN_TRUE_AZIMUTH = 135.0
