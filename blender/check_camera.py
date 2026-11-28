"""Numerical checks of the v2 camera (pure Python): GP3D_CUT=v2 python3 blender/check_camera.py

Prints the front arrivals, then for the follow shots the position of the tracked front in the frame (NDC, the
central third is |x| < 1/3), whether a box of the layout hides it, and the clearance of the camera against the
layout boxes along the whole path (minimum 4 m). Also reports the camera speed and turn rate.
"""

import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import camera_path as CP  # noqa: E402
import common as C  # noqa: E402
import fronts as FR  # noqa: E402
import story as ST  # noqa: E402
import story_v2 as V2  # noqa: E402

ROOT = HERE.parent
MIN_CLEARANCE = 4.0


def main():
    layout = C.load_json(ROOT / "data/invista/layout.json")
    graph = C.load_json(ROOT / "data/invista/graph.json")
    scen = C.Scenario(C.load_json(ROOT / "data/invista/scenario.json"))
    fronts = FR.compute_fronts(layout, graph, scen, "cascade")
    print(FR.summary(fronts))
    keys = ST.camera_keys(layout, graph, scen)
    boxes = CP.obstacle_boxes(layout)
    chains = {"F1": (V2.T_F1, V2.Chain(fronts, V2.CHAIN_GAS)), "F2": (V2.T_F2, V2.Chain(fronts, V2.CHAIN_DRAIN)),
              "F3": (V2.T_F3, V2.Chain(fronts, V2.CHAIN_H2))}
    vecs = [CP.key_to_vec(k) for k in keys]
    bad_clear = 0
    worst = (1e9, None, None)
    for k, v in zip(keys, vecs):
        pos = CP.camera_position(v)
        d, who = CP.min_clearance(boxes, pos)
        if pos[2] < 4.0:
            d = min(d, pos[2])
            who = who or "ground"
        if d < worst[0]:
            worst = (d, k[0], who)
        if d < MIN_CLEARANCE and k[0] > 4.4:
            bad_clear += 1
            if bad_clear < 15:
                print(f"  clearance {d:5.1f} m to {who} at t={k[0]:.2f} (camera z={pos[2]:.1f})")
    print(f"camera clearance: worst {worst[0]:.1f} m to {worst[2]} at t={worst[1]:.2f}; {bad_clear} frames under {MIN_CLEARANCE} m")
    # follow shots
    for name, ((ta, tb), chain) in chains.items():
        print(f"--- {name} {ta} to {tb} s")
        out_c = occl = 0
        rows = []
        n = 0
        for fr in range(int(ta * C.FPS), int(tb * C.FPS) + 1):
            t = fr / C.FPS
            v = vecs[fr]
            pt = chain.point(C.sim_of_video(t))
            pr = CP.project(v, pt)
            if pr is None:
                continue
            x, y, dep = pr
            n += 1
            central = abs(x) <= 1 / 3 and abs(y) <= 0.5
            out_c += 0 if central else 1
            cpos = CP.camera_position(v)
            hidden = [b.name for b in boxes if b.distance(pt) > 2.5 and b.blocks(cpos, pt)]
            occl += 1 if hidden else 0
            if fr % 8 == 0 or not central or hidden:
                rows.append((t, x, y, dep, hidden))
        for (t, x, y, dep, hidden) in rows[:60]:
            flag = "" if (abs(x) <= 1 / 3 and abs(y) <= 0.5) else "  OUT"
            print(f"  t={t:5.2f} ndc=({x:+.2f},{y:+.2f}) dist={dep:5.1f}{flag}{'  HIDDEN by ' + ','.join(hidden[:3]) if hidden else ''}")
        print(f"  frames outside the central region: {out_c}/{n}; frames with the front hidden: {occl}/{n}")
    # speeds
    pos = [CP.camera_position(v) for v in vecs]
    sp = [math.dist(pos[i + 1], pos[i]) * C.FPS for i in range(len(pos) - 1)]
    az = [(vecs[i + 1][4] - vecs[i][4]) * C.FPS for i in range(len(vecs) - 1)]
    print(f"camera speed max {max(sp):.0f} m/s (t={sp.index(max(sp)) / C.FPS:.2f}); az rate max {max(abs(a) for a in az):.0f} deg/s")
    acc = [abs(sp[i + 1] - sp[i]) * C.FPS for i in range(len(sp) - 1)]
    print(f"camera acceleration max {max(acc):.0f} m/s2 (t={acc.index(max(acc)) / C.FPS:.2f})")


main()
