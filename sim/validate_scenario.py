"""Checks of data/invista/scenario.json against spec/contracts.md (section 3) and the graph.

Usage: python sim/validate_scenario.py [path/to/scenario.json]
Exit code 0 when every check passes.
"""

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
GRAPH = ROOT / "data" / "invista" / "graph.json"
DEFAULT = ROOT / "data" / "invista" / "scenario.json"
MAPS = ROOT / "sim" / "out" / "maps.json"

SOURCES = {"dwsim", "scaled", "python"}
REQUIRED_EVENTS = ["asu_trip", "backup_start", "flare_open", "operator_ramp", "flare_closed"]
REQUIRED_GAUGES = {"n2_to_synthesis": "t/h", "h2_to_flare": "t/h", "nh3_production": "t/j",
                   "h2_header_pressure": "bar"}
UNITS = {"ASU": "running", "N2_BACKUP": "running", "H2_FLARE": "flame", "NH3_FLARE": "flame"}
SHARE_THRESHOLD = 0.01  # event rule: 1 % of the design flow (backup) or of the peak (flare)

errors = []


def check(cond, msg):
    if not cond:
        errors.append(msg)
    return cond


def all_text(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from all_text(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from all_text(v)


def finite_nonneg(values):
    a = np.asarray(values, dtype=float)
    return bool(np.all(np.isfinite(a)) and np.all(a >= 0.0))


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
    sc = json.loads(path.read_text())
    graph = json.loads(GRAPH.read_text())

    # ---- structure
    check(sc.get("version") == 1, "version must be 1")
    meta = sc.get("meta", {})
    for k in ("title_fr", "tool", "method", "basis", "assumptions_fr"):
        check(k in meta, f"meta.{k} missing")
    for k in ("ng_feed_t_h", "h2_total_nm3_h", "nh3_t_d", "reformer_fired_mmbtu_h"):
        check(isinstance(meta.get("basis", {}).get(k), (int, float)) and meta["basis"][k] > 0, f"meta.basis.{k} must be a positive number")
    check(isinstance(meta.get("assumptions_fr"), list) and len(meta["assumptions_fr"]) > 0
          and all(isinstance(x, str) for x in meta["assumptions_fr"]), "meta.assumptions_fr must be a list of strings")
    check(not any("\u2014" in s or "\u2013" in s for s in all_text(sc)), "no em dash or en dash allowed in any text")
    check(meta.get("tool", "").startswith("DWSIM"), "meta.tool must name DWSIM")

    # ---- time
    tm = sc["time"]
    t = np.array(tm["t"], dtype=float)
    n = len(t)
    check(tm["step_s"] == 10 and tm["duration_s"] == 2400, "time step must be 10 s and duration 2400 s")
    check(n == tm["duration_s"] // tm["step_s"] + 1, f"len(t) must be duration/step + 1, got {n}")
    check(bool(np.allclose(np.diff(t), tm["step_s"])) and t[0] == 0 and t[-1] == tm["duration_s"], "t must be uniform from 0 to duration")

    # ---- streams: every link of the graph except power_in, nothing else
    expected = {s["id"] for s in graph["streams"] if s["id"] != "power_in"}
    got = set(sc["streams"])
    check(got == expected, f"stream ids differ: missing {sorted(expected - got)}, extra {sorted(got - expected)}")
    check(len(expected) == 34, f"graph should give 34 streams without power_in, got {len(expected)}")
    for sid, s in sc["streams"].items():
        flow = s.get("mass_flow_t_h", [])
        check(len(flow) == n, f"{sid}: mass_flow_t_h length {len(flow)} != {n}")
        check(finite_nonneg(flow), f"{sid}: mass_flow_t_h must be finite and >= 0")
        check(isinstance(s.get("design_mass_flow_t_h"), (int, float)) and s["design_mass_flow_t_h"] > 0, f"{sid}: design_mass_flow_t_h must be > 0")
        check(s.get("source") in SOURCES, f"{sid}: source must be one of {sorted(SOURCES)}")
        check(s.get("phase") in ("gas", "liquid"), f"{sid}: phase must be gas or liquid")
        rho = s.get("density_kg_m3")
        if check(isinstance(rho, (int, float)) and np.isfinite(rho), f"{sid}: density_kg_m3 missing"):
            lo, hi = (0.05, 400.0) if s.get("phase") == "gas" else (500.0, 1100.0)
            check(lo <= rho <= hi, f"{sid}: density {rho} kg/m3 outside {lo} to {hi} for a {s.get('phase')}")
        if "temperature_c" in s:
            check(len(s["temperature_c"]) == n and bool(np.all(np.isfinite(s["temperature_c"]))), f"{sid}: temperature_c length or values")
        if "pressure_bar" in s:
            check(len(s["pressure_bar"]) == n and finite_nonneg(s["pressure_bar"]), f"{sid}: pressure_bar length or values (>= 0)")
        if flow and s.get("design_mass_flow_t_h"):
            check(max(flow) <= 1.5 * s["design_mass_flow_t_h"] + 1e-6, f"{sid}: flow exceeds 1.5 x design flow")

    # ---- units
    for u, key in UNITS.items():
        vals = sc["units"].get(u, {}).get(key)
        check(vals is not None and len(vals) == n, f"units.{u}.{key} missing or wrong length")
        if vals is not None:
            a = np.asarray(vals, float)
            check(bool(np.all((a >= 0) & (a <= 1))), f"units.{u}.{key} must stay within 0 and 1")

    # ---- gauges
    gauges = {g["id"]: g for g in sc["gauges"]}
    for gid, unit in REQUIRED_GAUGES.items():
        g = gauges.get(gid)
        if not check(g is not None, f"gauge {gid} missing"):
            continue
        check(len(g["values"]) == n and finite_nonneg(g["values"]), f"gauge {gid}: length or values (>= 0)")
        check(g.get("unit") == unit and g.get("label_fr"), f"gauge {gid}: unit must be {unit} and label_fr set")
    for gid, g in gauges.items():
        check(len(g["values"]) == n and finite_nonneg(g["values"]), f"gauge {gid}: length or values (>= 0)")

    # ---- events: mandatory ids, times recomputed from the simulated series
    events = {e["id"]: e for e in sc["events"]}
    check(set(events) >= set(REQUIRED_EVENTS), f"events missing: {sorted(set(REQUIRED_EVENTS) - set(events))}")
    on_grid = all(e["t"] % tm["step_s"] == 0 and 0 <= e["t"] <= tm["duration_s"] and e.get("label_fr") for e in events.values())
    check(on_grid, "event times must be on the time grid with a label_fr")
    if set(events) >= set(REQUIRED_EVENTS):
        back = np.array(sc["streams"]["n2_backup"]["mass_flow_t_h"])
        flare = np.array(sc["streams"]["h2_to_flare"]["mass_flow_t_h"])
        back_design = sc["streams"]["n2_backup"]["design_mass_flow_t_h"]
        check(back.max() > 0, "the N2 backup never starts")
        check(flare.max() > 0, "the H2 flare never opens")
        if back.max() > 0 and flare.max() > 0:
            t_backup = t[int(np.argmax(back > SHARE_THRESHOLD * back_design))]
            peak = flare.max()
            i_open = int(np.argmax(flare > SHARE_THRESHOLD * peak))
            below = np.where(flare[i_open:] < SHARE_THRESHOLD * peak)[0]
            check(len(below) > 0, "the H2 flare never closes")
            t_open = t[i_open]
            t_closed = t[i_open + below[0]] if len(below) else None
            check(events["backup_start"]["t"] == t_backup, f"backup_start {events['backup_start']['t']} != simulated {t_backup}")
            check(events["flare_open"]["t"] == t_open, f"flare_open {events['flare_open']['t']} != simulated {t_open}")
            check(t_closed is not None and events["flare_closed"]["t"] == t_closed, f"flare_closed {events['flare_closed']['t']} != simulated {t_closed}")
            check(events["asu_trip"]["t"] == 300 and events["operator_ramp"]["t"] == 480, "asu_trip must be at 300 s and operator_ramp at 480 s")
            if t_closed is not None:
                check(1200 <= t_closed <= 1800, f"the flare must close between 1200 and 1800 s, got {t_closed}")
                check(300 < t_backup < t_open < t_closed, "event order: trip < backup_start < flare_open < flare_closed")
            flame = np.array(sc["units"]["H2_FLARE"]["flame"])
            check(abs(flame.max() - 1.0) < 0.01, "H2_FLARE.flame must peak at 1")
            check(float(np.max(np.abs(flame - flare / peak))) < 0.01, "H2_FLARE.flame must equal flare flow / peak flow")
            check(abs(back.max() / back_design - 1.0) < 0.05, "the N2 backup should reach its design flow (60 % of nominal N2)")

    # ---- physics checks on the series
    g = {k: np.array(v["values"]) for k, v in gauges.items()}
    s = {k: np.array(v["mass_flow_t_h"]) for k, v in sc["streams"].items()}
    n2_nom = s["n2_to_syngas_comp"][0]
    check(bool(np.all(s["n2_to_syngas_comp"][t >= 400] < 1e-6)), "N2 from the ASU must be 0 after 400 s")
    check(abs(s["n2_backup"][-1] / n2_nom - 0.60) < 0.03, "final backup flow must be about 60 % of the nominal N2")
    check(abs(g["n2_to_synthesis"][-1] / n2_nom - 0.60) < 0.03, "final N2 to the synthesis must be about 60 % of nominal")
    ratio_end = s["h2_to_syngas_comp"][-1] / g["n2_to_synthesis"][-1]
    ratio_start = s["h2_to_syngas_comp"][0] / g["n2_to_synthesis"][0]
    check(abs(ratio_end / ratio_start - 1.0) < 0.03, "H2/N2 ratio at the end must stay equal to the nominal one (ratio control)")
    tail = t >= t[-1] - 300
    for gid in ("h2_header_pressure", "nh3_production", "n2_to_synthesis"):
        v = g[gid][tail]
        check(float(v.max() - v.min()) < 0.02 * float(v.mean()), f"gauge {gid} not stable over the last 300 s")
    check(float(np.max(s["h2_to_flare"][tail])) < 1e-6, "the flare must stay closed at the end")
    check(float(g["h2_header_pressure"].max()) < 1.15 * float(g["h2_header_pressure"][0]), "H2 network pressure rises by more than 15 %")
    check(g["nh3_production"][-1] < 0.8 * g["nh3_production"][0], "NH3 production must fall in the reduced mode")
    check(abs(g["nh3_production"][0] / sc["meta"]["basis"]["nh3_t_d"] - 1.0) < 0.02, "initial NH3 production must match meta.basis.nh3_t_d")
    check(abs(g["reformer_firing"][0] / sc["meta"]["basis"]["reformer_fired_mmbtu_h"] - 1.0) < 0.01 if "reformer_firing" in g else True,
          "initial reformer firing must match meta.basis")
    check(abs(sc["meta"]["basis"]["reformer_fired_mmbtu_h"] - 1300.0) < 20.0, "nominal reformer firing must be about 1300 MMBtu/h")
    check(float(g["reformer_firing"].max()) <= 1560.0 if "reformer_firing" in g else True, "firing above the permit maximum of 1560 MMBtu/h")

    # ---- design point mass balances (written by run_scenario.py)
    if MAPS.exists():
        bal = json.loads(MAPS.read_text())["nominal"]["balances"]
        check(bal["max_abs_error_pct"] < 2.0, f"design point balances must close within 2 %, got {bal['max_abs_error_pct']:.3f} %")
    else:
        errors.append("sim/out/maps.json missing: run sim/run_scenario.py first")

    # ---- the H2 header always has an outlet (export is a fixed demand)
    out_h2 = s["h2_export"] + s["h2_to_syngas_comp"] + s["h2_spillback"] + s["h2_to_flare"]
    check(bool(np.all(out_h2 > 0)), "H2 outflows must stay positive")

    if errors:
        print(f"FAIL: {len(errors)} problem(s)")
        for e in errors:
            print(" -", e)
        sys.exit(1)
    print(f"OK: {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
    print(f"  {len(sc['streams'])} streams, {n} time points, events: " +
          ", ".join(f"{e['id']}={e['t']}" for e in sorted(sc['events'], key=lambda e: e['t'])))


if __name__ == "__main__":
    main()
