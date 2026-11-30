"""Scenario "the air separation unit (ASU) trips": steady-state DWSIM maps + Python dynamics.

Method (honest summary, also written in scenario.json meta.method):
  1. DWSIM solves the INVISTA flowsheet (invista_model.py) at the nominal point and at several
     natural gas loads (H2 plant map) and several N2 availabilities (NH3 loop map).
  2. A Python time loop (dt = 0.25 s, written every 10 s) models the two gas networks (H2 and N2
     buffer capacities, valves, PI controllers, split range, ratio control, N2 backup start) and the
     process lags (first order). The process blocks are read from the DWSIM maps by interpolation.
  The native DWSIM dynamic mode was tried first, see NATIVE_DYNAMIC_NOTE.

Usage: python sim/run_scenario.py [--use-cache]
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import invista_model as im  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "sim" / "out"
SCENARIO_PATH = ROOT / "data" / "invista" / "scenario.json"
MAPS_PATH = OUT_DIR / "maps.json"

# ------------------------------------------------------------------ scenario inputs
STEP_S = 10
DURATION_S = 2400
DT = 0.25                      # integration step (s)
T_TRIP = 300.0                 # ASU trip
ASU_RUNDOWN_S = 60.0           # N2 and O2 fall to 0 in about 60 s
T_RAMP_START = 480.0           # operators lower the reformer load
RAMP_RATE_PER_MIN = 0.0092     # fraction of nominal load per minute (tuned: flare closes between 1200 and 1800 s)
L_FINAL = 0.82                 # reduced reformer load at the end (fraction of nominal natural gas)

# ------------------------------------------------------------------ assumed network and plant constants
BACKUP_FRACTION = 0.60         # N2 backup capacity (fraction of nominal N2)
BACKUP_RAMP_S = 90.0
BACKUP_START_BAR = 23.6        # auto start below this N2 network pressure
N2_SUCTION_BAR = 22.0          # synthesis compressor suction pressure
H2_EQUIPMENT_M3 = 150.0        # assumed: PSA product drum and collectors, added to the piping volume
N2_EQUIPMENT_M3 = 100.0        # assumed: N2 buffer vessel and collectors, added to the piping volume
NETWORK_T_K = 313.15           # gas temperature used to turn a volume into kmol per bar
LAYOUT_PATH = ROOT / "data" / "invista" / "layout.json"
H2_PRESSURED_STREAMS = ("h2_export", "h2_to_syngas_comp", "h2_spillback")   # the flare line is downstream of the flare valve
N2_STREAMS = ("n2_to_syngas_comp", "n2_backup")
N2_VALVE_OPEN_NOMINAL = 0.7    # N2 flow valve opening at nominal flow
SPILLBACK_MAX_T_H = 0.8        # H2 return to the reformer burners, limited capacity
FLARE_MAX_T_H = 9.0            # H2 flare valve capacity
PIC_KC = 3.0                   # H2 network pressure controller (output per bar)
PIC_TI_S = 90.0
TAU_RATIO_S = 15.0             # H2 flow follows 3 x N2 flow (ratio control)
TAU_NG_S = 20.0                # natural gas valve
TAU_PROCESS_S = 90.0           # reformer, shift and PSA response
TAU_FIRING_S = 40.0            # furnace firing
TAU_LOOP_S = 300.0             # ammonia loop inventory
ETA_PROCESS = 0.55             # share of the fired heat absorbed by tubes and feed preheat (assumed)
ETA_FURNACE = 0.92
DH_HP_STEAM_KJ_KG = 3050.0
DH_LOOP_STEAM_KJ_KG = 2350.0
DH_LATENT_NH3_KJ_KG = 1330.0
DH_EVAP_WATER_KJ_KG = 2400.0
REFRIG_COP = 3.0
TURBINE_CONDENSING_KG_KWH = 4.0
NH3_RECOVERY_EFF = 0.98
COOLING_MAKEUP_FACTOR = 1.25
IAPA_AIR_T_H = 6.0

NATIVE_DYNAMIC_NOTE = (
    "le mode dynamique natif a été testé sans interface sur un ballon de gaz avec une vanne de régulation (il fonctionne : "
    "la pression suit le bilan matière), mais il n'a pas été retenu car un ballon DWSIM n'a qu'une seule sortie gaz et le "
    "diviseur n'a pas de mode piloté par des vannes, donc un réseau à quatre sorties régulées (export, synthèse, retour, "
    "torchère) ne peut pas être construit, et chaque résolution du schéma complet prend plusieurs secondes.")


def piping_volume_m3(streams):
    """Internal volume of the routes of the given streams, from layout.json (diameter and length_m)."""
    layout = json.loads(LAYOUT_PATH.read_text())
    routes = {r["stream"]: r for r in layout["routes"]}
    return sum(np.pi / 4.0 * routes[sid]["diameter"] ** 2 * routes[sid]["length_m"] for sid in streams)


def network_capacities():
    """kmol per bar of the H2 and N2 networks (piping from layout.json plus assumed equipment), ideal gas."""
    v_h2 = piping_volume_m3(H2_PRESSURED_STREAMS) + H2_EQUIPMENT_M3
    v_n2 = piping_volume_m3(N2_STREAMS) + N2_EQUIPMENT_M3
    per_bar = lambda v: v * 1e5 / (8.314 * NETWORK_T_K) / 1000.0   # noqa: E731
    return {"h2_m3": v_h2, "n2_m3": v_n2, "h2": per_bar(v_h2), "n2": per_bar(v_n2),
            "h2_pipe_m3": v_h2 - H2_EQUIPMENT_M3, "n2_pipe_m3": v_n2 - N2_EQUIPMENT_M3}


def lerp(x, xs, ys):
    """Linear interpolation with linear extrapolation at both ends."""
    xs = np.asarray(xs, float)
    ys = np.asarray(ys, float)
    if x <= xs[0]:
        return float(ys[0] + (x - xs[0]) * (ys[1] - ys[0]) / (xs[1] - xs[0]))
    if x >= xs[-1]:
        return float(ys[-1] + (x - xs[-1]) * (ys[-1] - ys[-2]) / (xs[-1] - xs[-2]))
    return float(np.interp(x, xs, ys))


# ------------------------------------------------------------------ DWSIM maps
def h2_scalars(res, plant):
    s = res["streams"]
    d = res["duty_mw"]
    return {
        "ng_t_h": s["NG_FEED"]["t_h"], "steam_t_h": s["PROCESS_STEAM"]["t_h"],
        "reformed_t_h": s["REFORMED_GAS"]["t_h"], "psa_feed_t_h": s["PSA_FEED"]["t_h"],
        "condensate_t_h": s["PROCESS_CONDENSATE"]["t_h"], "offgas_t_h": s["PSA_OFFGAS"]["t_h"],
        "h2_prod_kmol_h": s["H2_PRODUCT"]["kmol_h"], "h2_prod_t_h": s["H2_PRODUCT"]["t_h"],
        "offgas_lhv_mw": res["lhv_mw"]["psa_offgas"], "ng_lhv_mw": res["lhv_mw"]["ng"],
        "process_duty_mw": res["process_duty_mw"], "whb_mw": d["WHB_1"] + d["WHB_2"],
        "gas_cooler_mw": d["GAS_COOLER"],
    }


def syn_scalars(res, plant):
    s = res["streams"]
    d = res["duty_mw"]
    purge = s["PURGE_GAS"]["mol"]
    lhv_no_nh3 = (purge["Hydrogen"] * im.LHV_MJ_KMOL["Hydrogen"] + purge["Methane"] * im.LHV_MJ_KMOL["Methane"]) / 3600.0
    return {
        "fresh_t_h": s["FRESH_GAS"]["t_h"], "nh3_t_h": s["NH3_PRODUCT"]["t_h"], "nh3_t_d": res["nh3_t_d"],
        "purge_t_h": s["PURGE_GAS"]["t_h"], "purge_lhv_no_nh3_mw": lhv_no_nh3,
        "purge_nh3_kmol_h": purge["Ammonia"], "chiller_mw": d["CHILLER"],
        "loop_heat_mw": d["LOOP_WHB"] + d["CONVERTER"],
        "shaft_mw": d["SYNGAS_COMPRESSOR"] + d["RECYCLE_COMPRESSOR"] + d["N2_COMPRESSOR"],
        "cooling_mw": d["SYNGAS_COOLER"] + d["N2_COOLER"],
        "n2_t_h": s["N2_HEADER"]["t_h"], "air_t_h": s["AIR"]["t_h"], "o2_t_h": s["O2_PRODUCT"]["t_h"],
        "vent_t_h": s["ASU_VENT"]["t_h"],
    }


def build_maps():
    """Run DWSIM: calibrate the nominal natural gas load on the permit firing, then the two maps."""
    plant = im.Plant()
    n2_nom = im.N2_NOMINAL_KMOL_H
    # calibration: firing = process duty / ETA_PROCESS must be the nominal 1300 MMBtu/h (LHV)
    target_mw = im.REFORMER_FIRED_NOMINAL_MMBTU_H * im.MMBTU_J / 3.6e9
    ng = im.NG_NOMINAL_KMOL_H
    for _ in range(4):
        res = plant.run(ng, n2_nom)
        firing_mw = res["process_duty_mw"] / ETA_PROCESS
        print(f"calibration: NG {ng:8.1f} kmol/h -> firing {firing_mw:6.1f} MW (target {target_mw:.1f})", flush=True)
        if abs(firing_mw / target_mw - 1.0) < 0.003:
            break
        ng *= target_mw / firing_mw
    else:
        raise RuntimeError("firing calibration did not converge")
    nominal = {"ng_kmol_h": ng, "n2_kmol_h": n2_nom, "result": res, "balances": plant.balances(res)}

    h2_map = {"load": [], "values": []}
    for load in (0.60, 0.70, 0.80, 0.90, 1.00, 1.10):
        # N2 at 50 %: keeps the H2 header splitter feasible at low load (the H2 plant itself does not depend on it)
        r = plant.run(ng * load, 0.5 * n2_nom)
        h2_map["load"].append(load)
        h2_map["values"].append(h2_scalars(r, plant))
        print(f"H2 plant load {load:.2f}: H2 {r['streams']['H2_PRODUCT']['kmol_h']:.0f} kmol/h", flush=True)
    syn_map = {"n2_fraction": [], "values": []}
    for n in (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        r = plant.run(ng, n * n2_nom)
        syn_map["n2_fraction"].append(n)
        syn_map["values"].append(syn_scalars(r, plant))
        print(f"NH3 loop N2 {n:.1f}: NH3 {r['nh3_t_d']:.0f} t/d", flush=True)
    nominal["h2_scalars"] = h2_scalars(res, plant)
    nominal["syn_scalars"] = syn_scalars(res, plant)
    return {"nominal": nominal, "h2_map": h2_map, "syn_map": syn_map}


class Maps:
    """Interpolation over the DWSIM maps."""

    def __init__(self, data):
        self.d = data
        self.load = data["h2_map"]["load"]
        self.n = [0.0] + data["syn_map"]["n2_fraction"]
        self.syn_keys = list(data["syn_map"]["values"][0].keys())
        self.h2_keys = list(data["h2_map"]["values"][0].keys())

    def h2(self, key, load):
        return lerp(load, self.load, [v[key] for v in self.d["h2_map"]["values"]])

    def syn(self, key, n):
        ys = [0.0] + [v[key] for v in self.d["syn_map"]["values"]]  # everything goes to 0 with the feed
        return lerp(max(n, 0.0), self.n, ys)


# ------------------------------------------------------------------ dynamics
def simulate(maps, vol_scale=1.0, gain_scale=1.0, ramp_scale=1.0):
    cap = network_capacities()
    n2_cap, h2_cap = cap["n2"] * vol_scale, cap["h2"] * vol_scale
    kc = PIC_KC * gain_scale
    ramp_rate = RAMP_RATE_PER_MIN * ramp_scale
    nom = maps.d["nominal"]
    n2_nom = nom["n2_kmol_h"]
    mw_n2 = im.MW["Nitrogen"]
    h2_prod_nom = maps.h2("h2_prod_kmol_h", 1.0)
    mw_h2 = maps.h2("h2_prod_t_h", 1.0) / h2_prod_nom  # t per kmol
    syn_h2_nom = im.H2_N2_RATIO * n2_nom
    export_kmol_h = h2_prod_nom - syn_h2_nom            # fixed export demand
    sb_max = SPILLBACK_MAX_T_H / mw_h2
    fl_max = FLARE_MAX_T_H / mw_h2
    backup_max = BACKUP_FRACTION * n2_nom
    n2_full_flow = n2_nom / N2_VALVE_OPEN_NOMINAL        # N2 valve capacity at 2 bar drop
    dp_nominal = im.N2_HEADER_P_BAR - N2_SUCTION_BAR
    p_h_sp = im.H2_HEADER_P_BAR

    n_steps = int(DURATION_S / DT)
    every = int(STEP_S / DT)
    st = dict(pn=im.N2_HEADER_P_BAR, backup=0.0, backup_on=False, fn=n2_nom, s=syn_h2_nom, n_eff=1.0,
              l_ng=1.0, l_h2=1.0, l_fire=1.0, ph=p_h_sp, integ=0.0, x_sb=0.0, x_fl=0.0)
    rec = []
    for k in range(n_steps + 1):
        t = k * DT
        # ASU rundown
        r = min(max((t - T_TRIP) / ASU_RUNDOWN_S, 0.0), 1.0)
        asu = 1.0 - (3 * r * r - 2 * r ** 3)
        # operator load setpoint
        l_set = max(L_FINAL, 1.0 - ramp_rate / 60.0 * max(t - T_RAMP_START, 0.0)) if t >= T_RAMP_START else 1.0

        # --- N2 network
        supply = asu * n2_nom + st["backup"]
        f_max = n2_full_flow * np.sqrt(max(st["pn"] - N2_SUCTION_BAR, 0.0) / dp_nominal)
        fn_target = min(n2_nom, f_max)
        # --- H2 network
        p_prod = maps.h2("h2_prod_kmol_h", st["l_h2"])
        sb = st["x_sb"] * sb_max * st["ph"] / p_h_sp
        fl = st["x_fl"] * fl_max * st["ph"] / p_h_sp
        if k % every == 0:
            rec.append(dict(t=t, asu=asu, backup=st["backup"], pn=st["pn"], fn=st["fn"], s=st["s"], n_eff=st["n_eff"],
                            l_set=l_set, l_ng=st["l_ng"], l_h2=st["l_h2"], l_fire=st["l_fire"], ph=st["ph"],
                            p_prod=p_prod, sb=sb, fl=fl, u=st["x_sb"] * 0.5 + st["x_fl"] * 0.5))
        # --- derivatives (explicit Euler)
        st["pn"] += DT * (supply - st["fn"]) / (3600.0 * n2_cap)
        st["pn"] = max(st["pn"], N2_SUCTION_BAR)
        st["fn"] += DT * (fn_target - st["fn"]) / 5.0
        if st["pn"] < BACKUP_START_BAR:
            st["backup_on"] = True
        if st["backup_on"]:
            st["backup"] = min(backup_max, st["backup"] + DT * backup_max / BACKUP_RAMP_S)
        st["s"] += DT * (im.H2_N2_RATIO * st["fn"] - st["s"]) / TAU_RATIO_S
        st["n_eff"] += DT * (st["fn"] / n2_nom - st["n_eff"]) / TAU_LOOP_S
        st["l_ng"] += DT * (l_set - st["l_ng"]) / TAU_NG_S
        st["l_h2"] += DT * (st["l_ng"] - st["l_h2"]) / TAU_PROCESS_S
        st["l_fire"] += DT * (st["l_ng"] - st["l_fire"]) / TAU_FIRING_S
        # H2 pressure controller, split range: 0 to 0.5 return valve, 0.5 to 1 flare valve
        err = st["ph"] - p_h_sp
        u_unsat = kc * (err + st["integ"])
        if not ((u_unsat >= 1.0 and err > 0) or (u_unsat <= 0.0 and err < 0)):
            st["integ"] += DT * err / PIC_TI_S
        u = min(max(kc * (err + st["integ"]), 0.0), 1.0)
        st["x_sb"] += DT * (min(2 * u, 1.0) - st["x_sb"]) / 5.0
        st["x_fl"] += DT * (min(max(2 * u - 1.0, 0.0), 1.0) - st["x_fl"]) / 5.0
        st["ph"] += DT * (p_prod - export_kmol_h - st["s"] - sb - fl) / (3600.0 * h2_cap)
    sim = {key: np.array([r[key] for r in rec]) for key in rec[0]}
    sim["export_kmol_h"] = export_kmol_h
    sim["capacity"] = cap
    sim["consts"] = dict(mw_h2=mw_h2, mw_n2=mw_n2, backup_max=backup_max, sb_max=sb_max, fl_max=fl_max,
                         n2_nom=n2_nom, syn_h2_nom=syn_h2_nom, h2_prod_nom=h2_prod_nom)
    return sim


# ------------------------------------------------------------------ streams
def build_streams(maps, sim):
    c = sim["consts"]
    nom = maps.d["nominal"]
    s = nom["result"]["streams"]
    n = len(sim["t"])
    out = {}

    def add(sid, series, source, design=None, temp=None, pres=None):
        series = np.maximum(np.asarray(series, float), 0.0)
        if np.isscalar(series) or series.ndim == 0:
            series = np.full(n, float(series))
        entry = {"mass_flow_t_h": [round(float(v), 3) for v in series],
                 "design_mass_flow_t_h": round(float(design if design is not None else series[0]), 3),
                 "source": source}
        if temp is not None:
            entry["temperature_c"] = [round(float(v), 1) for v in (temp if hasattr(temp, "__len__") else np.full(n, temp))]
        if pres is not None:
            entry["pressure_bar"] = [round(float(v), 2) for v in (pres if hasattr(pres, "__len__") else np.full(n, pres))]
        out[sid] = entry

    l_ng, l_h2, l_fire, n_eff = sim["l_ng"], sim["l_h2"], sim["l_fire"], sim["n_eff"]
    h2 = lambda key, load: np.array([maps.h2(key, x) for x in load])           # noqa: E731
    syn = lambda key: np.array([maps.syn(key, x) for x in n_eff])             # noqa: E731

    # ---- ASU and N2
    air_nom, o2_nom, n2_nom_t_h = nom["syn_scalars"]["air_t_h"], nom["syn_scalars"]["o2_t_h"], c["n2_nom"] * c["mw_n2"] / 1000.0
    add("air_to_asu", sim["asu"] * air_nom, "scaled", air_nom, 30.0, 1.0)
    add("o2_export", sim["asu"] * o2_nom, "scaled", o2_nom, 30.0, s["O2_PRODUCT"]["P_bar"])
    add("n2_to_syngas_comp", sim["asu"] * n2_nom_t_h, "scaled", n2_nom_t_h, 40.0, sim["pn"])
    add("n2_backup", sim["backup"] * c["mw_n2"] / 1000.0, "python", c["backup_max"] * c["mw_n2"] / 1000.0, 15.0, sim["pn"])

    # ---- reformer side
    ng_t_h = h2("ng_t_h", l_ng)
    add("ng_feed", ng_t_h, "dwsim", None, 25.0, 30.0)
    add("desulf_to_reformer", ng_t_h, "dwsim", None, 380.0, 29.0)
    add("reformed_gas", h2("reformed_t_h", l_h2), "dwsim", None, s["REFORMED_GAS"]["T_c"], s["REFORMED_GAS"]["P_bar"])
    add("shifted_gas", h2("psa_feed_t_h", l_h2), "dwsim", None, s["PSA_FEED"]["T_c"], s["PSA_FEED"]["P_bar"])
    offgas_t_h = h2("offgas_t_h", l_h2)
    add("psa_offgas", offgas_t_h, "dwsim", None, 40.0, 1.5)

    # fuel balance: firing demand = process duty / ETA_PROCESS, fuels = PSA off-gas + loop purge + returned H2 + natural gas
    proc_nom = maps.h2("process_duty_mw", 1.0)
    firing_mw = h2("process_duty_mw", l_fire) / ETA_PROCESS
    offgas_mw = h2("offgas_lhv_mw", l_h2)
    purge_mw_no_nh3 = syn("purge_lhv_no_nh3_mw")
    purge_nh3 = syn("purge_nh3_kmol_h")
    purge_mw = purge_mw_no_nh3 + (1.0 - NH3_RECOVERY_EFF) * purge_nh3 * im.LHV_MJ_KMOL["Ammonia"] / 3600.0
    sb_mw = sim["sb"] * im.LHV_MJ_KMOL["Hydrogen"] / 3600.0
    ng_fuel_mw = np.maximum(firing_mw - offgas_mw - purge_mw - sb_mw, 0.0)
    ng_lhv_per_t_h = maps.h2("ng_lhv_mw", 1.0) / maps.h2("ng_t_h", 1.0)           # MW per t/h
    ng_fuel_t_h = ng_fuel_mw / ng_lhv_per_t_h
    add("ng_fuel", ng_fuel_t_h, "scaled", None, 25.0, 4.0)
    add("high_btu_offgas", np.zeros(n), "python", 3.0)

    # ---- H2 network
    mw = c["mw_h2"]
    add("h2_export", np.full(n, sim["export_kmol_h"] * mw), "python", None, 40.0, sim["ph"])
    add("h2_to_syngas_comp", sim["s"] * mw, "python", c["syn_h2_nom"] * mw, 40.0, sim["ph"])
    add("h2_spillback", sim["sb"] * mw, "python", c["sb_max"] * mw, 40.0, sim["ph"])
    add("h2_to_flare", sim["fl"] * mw, "python", c["fl_max"] * mw, 40.0, 2.0)

    # ---- ammonia loop
    add("nh3_syngas", sim["s"] * mw + sim["fn"] * c["mw_n2"] / 1000.0, "scaled", None, 40.0, s["FRESH_COLD"]["P_bar"])
    add("startup_heat", np.zeros(n), "python", 5.0)
    nh3_t_h = syn("nh3_t_h")
    refrig_t_h = syn("chiller_mw") * 1000.0 / DH_LATENT_NH3_KJ_KG * 3.6
    add("nh3_to_refrig", nh3_t_h + refrig_t_h, "scaled", None, -25.0, s["NH3_PRODUCT"]["P_bar"])
    add("refrig_to_nh3", refrig_t_h, "scaled", None, -33.0, 1.2)
    add("nh3_export", nh3_t_h, "dwsim", None, -33.0, 1.1)
    add("nh3_to_recovery", syn("purge_t_h"), "dwsim", None, s["PURGE_GAS"]["T_c"], s["PURGE_GAS"]["P_bar"])
    recovered_t_h = NH3_RECOVERY_EFF * purge_nh3 * im.MW["Ammonia"] / 1000.0
    add("recovery_to_nh3", recovered_t_h, "scaled", None)
    add("nh3_fuel_gas", syn("purge_t_h") - recovered_t_h, "scaled", None, 40.0, 4.0)
    loop_steam = syn("loop_heat_mw") * 1000.0 / DH_LOOP_STEAM_KJ_KG * 3.6
    add("nh3_synth_to_reformer", loop_steam, "scaled")
    add("nh3_to_flare", np.zeros(n), "python", 1.0)

    # ---- steam and water (scaled with duties computed by DWSIM)
    steam_raised_mw = ETA_FURNACE * firing_mw + h2("whb_mw", l_h2) - h2("process_duty_mw", l_fire)
    steam_raised = np.maximum(steam_raised_mw, 0.0) * 1000.0 / DH_HP_STEAM_KJ_KG * 3.6
    process_steam = h2("steam_t_h", l_ng)
    reformer_steam = steam_raised + loop_steam - process_steam
    shaft_refrig_mw = syn("chiller_mw") / REFRIG_COP
    turbine_condensing = shaft_refrig_mw * 1000.0 * TURBINE_CONDENSING_KG_KWH / 1000.0   # t/h
    add("reformer_steam", reformer_steam, "scaled")
    add("steam_export", reformer_steam - turbine_condensing, "scaled")
    add("bfw_to_reformer", steam_raised, "scaled")
    add("bfw_to_nh3_synth", loop_steam, "scaled")
    polish = steam_raised + loop_steam
    condensate = h2("condensate_t_h", l_h2) + turbine_condensing
    add("polish_to_bfw", polish, "scaled")
    add("condensate", condensate, "scaled")
    add("ro_water", polish - condensate, "scaled")
    cooling_mw = h2("gas_cooler_mw", l_h2) + syn("cooling_mw") + syn("chiller_mw") + shaft_refrig_mw
    add("river_water", cooling_mw * 1000.0 / DH_EVAP_WATER_KJ_KG * 3.6 * COOLING_MAKEUP_FACTOR, "scaled")
    add("air_to_iapa", np.full(n, IAPA_AIR_T_H), "python")
    add_phase_density(out, s)
    derived = dict(firing_mw=firing_mw, offgas_mw=offgas_mw, purge_mw=purge_mw, sb_mw=sb_mw, ng_fuel_mw=ng_fuel_mw,
                   nh3_t_d=nh3_t_h * 24.0, steam_raised=steam_raised, ng_t_h=ng_t_h, cooling_mw=cooling_mw,
                   proc_nom=proc_nom)
    return out, derived


# ------------------------------------------------------------------ phase and density (contract 4b)
def add_phase_density(out, s):
    """phase (gas or liquid, steam counts as gas) and density_kg_m3 at the design point and at the link T and P.

    Links computed from a DWSIM stream use its density (rescaled to the link T and P with the same compressibility
    when the link conditions differ). Other links use a reasonable physical value (ideal gas, steam tables, liquids)."""
    def dw(tag, t_c=None, p_bar=None):
        v = s[tag]
        rho = v["rho"]
        if t_c is not None and p_bar is not None:
            rho *= (p_bar / v["P_bar"]) * (v["T_c"] + 273.15) / (t_c + 273.15)
        return rho

    table = {
        "air_to_asu": ("gas", dw("AIR", 30.0, 1.0)),
        "o2_export": ("gas", dw("O2_PRODUCT")),
        "n2_to_syngas_comp": ("gas", dw("N2_HEADER")),
        "n2_backup": ("gas", dw("N2_HEADER", 15.0, 24.0)),
        "ng_feed": ("gas", dw("NG_FEED")),
        "desulf_to_reformer": ("gas", dw("NG_FEED", 380.0, 29.0)),
        "ng_fuel": ("gas", dw("NG_FEED", 25.0, 4.0)),
        "high_btu_offgas": ("gas", dw("NG_FEED", 25.0, 4.0)),
        "reformed_gas": ("gas", dw("REFORMED_GAS")),
        "shifted_gas": ("gas", dw("PSA_FEED")),
        "h2_export": ("gas", dw("H2_PRODUCT", 40.0, 26.0)),
        "psa_offgas": ("gas", dw("PSA_OFFGAS", 40.0, 1.5)),
        "h2_spillback": ("gas", dw("H2_PRODUCT", 40.0, 26.0)),
        "h2_to_syngas_comp": ("gas", dw("H2_PRODUCT", 40.0, 26.0)),
        "h2_to_flare": ("gas", dw("H2_PRODUCT", 40.0, 2.0)),
        "nh3_syngas": ("gas", dw("FRESH_COLD")),
        "startup_heat": ("gas", dw("FRESH_COLD", 400.0, s["FRESH_COLD"]["P_bar"])),
        "nh3_to_refrig": ("liquid", dw("NH3_PRODUCT")),
        "refrig_to_nh3": ("liquid", 682.0),            # saturated liquid ammonia at -33 C
        "nh3_export": ("liquid", 682.0),
        "nh3_to_recovery": ("gas", dw("PURGE_GAS")),
        "recovery_to_nh3": ("liquid", 610.0),          # liquid ammonia at 20 C
        "nh3_fuel_gas": ("gas", dw("PURGE_GAS", 40.0, 4.0)),
        "nh3_synth_to_reformer": ("gas", 20.1),        # saturated steam, 40 bar
        "nh3_to_flare": ("gas", 0.9),                  # ammonia vapour, 1.3 bar, 20 C
        "reformer_steam": ("gas", 10.9),               # superheated steam, 40 bar, 540 C
        "steam_export": ("gas", 10.9),
        "bfw_to_reformer": ("liquid", 951.0),          # boiler feed water, 110 C
        "bfw_to_nh3_synth": ("liquid", 951.0),
        "polish_to_bfw": ("liquid", 985.0),
        "ro_water": ("liquid", 997.0),
        "condensate": ("liquid", 980.0),
        "river_water": ("liquid", 997.0),
        "air_to_iapa": ("gas", 1.15),                  # ambient air, 1 bar, 30 C
    }
    assert set(table) == set(out), f"phase table mismatch: {set(out) ^ set(table)}"
    for sid, (phase, rho) in table.items():
        out[sid]["phase"] = phase
        out[sid]["density_kg_m3"] = round(float(rho), 3)


# ------------------------------------------------------------------ events
def detect_events(t, streams):
    """Event times come from the simulated series (rules fixed in spec/contracts.md and sim/validate_scenario.py)."""
    back = np.array(streams["n2_backup"]["mass_flow_t_h"])
    flare = np.array(streams["h2_to_flare"]["mass_flow_t_h"])
    ev = {"asu_trip": T_TRIP, "operator_ramp": T_RAMP_START}
    ev["backup_start"] = float(t[np.argmax(back > 0.01 * streams["n2_backup"]["design_mass_flow_t_h"])])
    peak = flare.max()
    i_open = int(np.argmax(flare > 0.01 * peak))
    ev["flare_open"] = float(t[i_open])
    after = np.where(flare[i_open:] < 0.01 * peak)[0]
    ev["flare_closed"] = float(t[i_open + after[0]]) if len(after) else None
    return ev


LABELS_FR = {
    "asu_trip": "La séparation d'air s'arrête",
    "backup_start": "Le secours azote démarre",
    "flare_open": "L'hydrogène en trop part à la torchère",
    "operator_ramp": "On baisse la charge du reformeur",
    "flare_closed": "La torchère s'éteint",
}


def assumptions_fr(maps, derived, sim):
    nom = maps.d["nominal"]
    ng_t_h = maps.h2("ng_t_h", 1.0)
    return [
        "Le dossier public ne donne que la puissance des brûleurs du reformeur (1 560 MMBtu/h au maximum). "
        "Toutes les autres valeurs de dimensionnement sont supposées.",
        f"Le gaz naturel est supposé à 95 % de méthane, 3 % d'éthane, 1 % d'azote, 1 % de CO₂. La désulfuration est un simple passage. "
        f"La charge nominale ({str(round(ng_t_h, 1)).replace('.', ',')} t/h) est calée pour que la puissance de combustion vaille 1 300 MMBtu/h (PCI).",
        "La puissance de combustion est la chaleur absorbée par le procédé divisée par 0,55 (supposé), "
        "le reste partant en production de vapeur et en pertes à la cheminée. Les combustibles sont le gaz de purge du PSA, "
        "le gaz de purge de la boucle NH₃, l'hydrogène renvoyé et du gaz naturel d'appoint.",
        f"Reformeur : équilibre à 850 °C et 28 bar, rapport vapeur sur carbone 3, {100 * nom['result']['ch4_conversion']:.0f} % du méthane converti (calcul DWSIM, équation d'état Peng-Robinson). "
        "Conversion du CO à 350 °C puis 210 °C. PSA : 88 % de rendement hydrogène, 99,9 % de pureté (impureté supposée azote).",
        "Le PSA et la séparation d'air sont des séparateurs idéaux : ce n'est pas le fonctionnement réel de ces unités. "
        "L'air contient seulement 79 % d'azote et 21 % d'oxygène, sans argon. L'oxygène est exporté vers le site (supposé).",
        "Synthèse d'ammoniac : H₂/N₂ = 3, 150 bar, 27 % de conversion de l'azote par passe, boucle de recyclage, séparation à -25 °C, "
        "0,5 % du gaz sortant du séparateur en purge. Le convertisseur est supposé à température constante (450 °C).",
        "Le secours azote (stockage liquide et vaporiseurs) fournit 60 % de l'azote nominal. Il démarre sous 23,6 bar sur le réseau azote et monte en 90 s. "
        "Les volumes des réseaux, les vannes et les réglages des régulateurs sont supposés.",
        "Le retour d'hydrogène au reformeur est brûlé dans les brûleurs (capacité limitée à 0,8 t/h). La torchère prend le reste (vanne de 9 t/h).",
        "Les débits de vapeur, d'eau et de refroidissement sont des ordres de grandeur calculés à partir des puissances thermiques de DWSIM, "
        "pas des données de l'usine. La vapeur exportée, la chaudière et les turbines ne sont pas modélisées en détail.",
        "Les températures et pressions des lignes hors DWSIM (désulfuration, gaz de queue du PSA, export d'ammoniac, retour du réfrigérant) sont supposées. "
        "Pour les lignes qui ne servent qu'en incident (torchères, secours azote, chauffage de démarrage), le débit de dimensionnement est la capacité de la ligne.",
        "Le gaz haut PCI du site, le chauffage de démarrage et la torchère ammoniac ne servent pas dans ce scénario : leurs débits sont nuls.",
        "Ce n'est pas l'usine réelle : la maquette montre un comportement plausible, pas un dimensionnement INVISTA.",
    ]


def method_text(maps):
    return (
        "DWSIM 9.0.5 (Peng-Robinson), piloté sans interface en Python, résout le schéma de l'usine en régime permanent : "
        "gaz naturel et vapeur, pré-reformeur d'éthane, reformeur à l'équilibre, deux conversions du CO, ballon de condensats, PSA, "
        "séparation d'air, compression et boucle de synthèse d'ammoniac avec recyclage. Le point nominal, six charges de gaz naturel "
        "et neuf disponibilités d'azote donnent des cartes. La dynamique est calculée en Python (pas de 0,25 s) : réseaux H2 et N2 "
        "(capacités, vannes, régulateur PI de pression avec partage de plage, régulation de rapport H2/N2, démarrage automatique du secours) "
        "et retards du premier ordre du procédé, qui interpole les cartes DWSIM. Ce n'est donc pas le mode dynamique natif de DWSIM, "
        "essayé d'abord : " + NATIVE_DYNAMIC_NOTE
    )


# ------------------------------------------------------------------ outputs
def build_scenario(maps, sim):
    t = sim["t"]
    streams, derived = build_streams(maps, sim)
    ev = detect_events(t, streams)
    flare = np.array(streams["h2_to_flare"]["mass_flow_t_h"])
    peak = flare.max()
    nh3_t_d = derived["nh3_t_d"]
    c = sim["consts"]
    firing_mmbtu = derived["firing_mw"] * 3.6e9 / im.MMBTU_J
    nom = maps.d["nominal"]
    basis = {
        "ng_feed_t_h": round(maps.h2("ng_t_h", 1.0), 2),
        "h2_total_nm3_h": round(c["h2_prod_nom"] * im.NM3_PER_KMOL, 0),
        "nh3_t_d": round(float(maps.syn("nh3_t_d", 1.0)), 1),
        "reformer_fired_mmbtu_h": round(float(firing_mmbtu[0]), 1),
    }
    scenario = {
        "version": 1,
        "meta": {"title_fr": "Incident simulé : la séparation d'air s'arrête", "tool": "DWSIM 9.0.5", "method": method_text(maps),
                 "basis": basis, "assumptions_fr": assumptions_fr(maps, derived, sim)},
        "time": {"step_s": STEP_S, "duration_s": DURATION_S, "t": [int(x) for x in t]},
        "events": sorted(
            [{"t": int(v), "id": k, "label_fr": LABELS_FR[k]} for k, v in ev.items() if v is not None],
            key=lambda e: e["t"]),
        "streams": streams,
        "units": {
            "ASU": {"running": [round(float(v), 3) for v in sim["asu"]]},
            "N2_BACKUP": {"running": [round(float(v), 3) for v in sim["backup"] / c["backup_max"]]},
            "H2_FLARE": {"flame": [round(float(v), 3) for v in (flare / peak if peak > 0 else flare * 0)]},
            "NH3_FLARE": {"flame": [0.0] * len(t)},
        },
        "gauges": [
            {"id": "n2_to_synthesis", "label_fr": "Azote vers la synthèse", "unit": "t/h",
             "values": [round(float(v), 3) for v in sim["fn"] * c["mw_n2"] / 1000.0]},
            {"id": "h2_to_flare", "label_fr": "Hydrogène vers la torchère", "unit": "t/h",
             "values": streams["h2_to_flare"]["mass_flow_t_h"]},
            {"id": "nh3_production", "label_fr": "Production d'ammoniac", "unit": "t/j",
             "values": [round(float(v), 1) for v in nh3_t_d]},
            {"id": "h2_header_pressure", "label_fr": "Pression du réseau H₂", "unit": "bar",
             "values": [round(float(v), 2) for v in sim["ph"]]},
            {"id": "n2_header_pressure", "label_fr": "Pression du réseau N₂", "unit": "bar",
             "values": [round(float(v), 2) for v in sim["pn"]]},
            {"id": "reformer_firing", "label_fr": "Puissance de combustion du reformeur", "unit": "MMBtu/h",
             "values": [round(float(v), 1) for v in firing_mmbtu]},
        ],
    }
    return scenario, derived, ev


def plot(scenario, derived, ev, path):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    t = np.array(scenario["time"]["t"])
    g = {x["id"]: np.array(x["values"]) for x in scenario["gauges"]}
    s = {k: np.array(v["mass_flow_t_h"]) for k, v in scenario["streams"].items()}
    fig, ax = plt.subplots(3, 2, figsize=(13, 10), sharex=True)
    colors = {"n2": "#2a6fdb", "h2": "#d2691e", "nh3": "#1b9e77", "gas": "#7a4fb5", "grey": "#666666"}

    def mark(a):
        for k, v in ev.items():
            if v is not None:
                a.axvline(v, color="#bbbbbb", lw=0.8, ls="--")

    a = ax[0, 0]
    a.plot(t, s["n2_to_syngas_comp"], color=colors["n2"], label="N2 de la séparation d'air")
    a.plot(t, s["n2_backup"], color="#e08a1e", label="N2 du secours")
    a.plot(t, g["n2_to_synthesis"], color="k", lw=1.8, label="N2 vers la synthèse")
    a.set_ylabel("t/h"); a.set_title("Azote"); a.legend(fontsize=8); mark(a)
    a = ax[0, 1]
    a.plot(t, g["n2_header_pressure"], color=colors["n2"], label="réseau N2")
    a.plot(t, g["h2_header_pressure"], color=colors["h2"], label="réseau H2")
    a.set_ylabel("bar"); a.set_title("Pressions des réseaux"); a.legend(fontsize=8); mark(a)
    a = ax[1, 0]
    a.plot(t, s["h2_to_syngas_comp"], color=colors["nh3"], label="vers la synthèse")
    a.plot(t, s["h2_export"], color=colors["grey"], label="export site")
    a.plot(t, s["h2_to_flare"], color="#c0392b", lw=1.8, label="vers la torchère")
    a.plot(t, s["h2_spillback"], color="#e08a1e", label="retour au reformeur")
    a.set_ylabel("t/h"); a.set_title("Hydrogène après le PSA"); a.legend(fontsize=8); mark(a)
    a = ax[1, 1]
    a.plot(t, g["nh3_production"], color=colors["nh3"])
    a.set_ylabel("t/j"); a.set_title("Production d'ammoniac"); mark(a)
    a = ax[2, 0]
    a.plot(t, s["ng_feed"], color=colors["gas"], label="gaz naturel (charge)")
    a.plot(t, s["ng_fuel"], color="#999933", label="gaz naturel (combustible)")
    a.plot(t, s["psa_offgas"] / 10.0, color=colors["grey"], label="gaz de purge PSA / 10")
    a.set_ylabel("t/h"); a.set_title("Reformeur"); a.legend(fontsize=8); a.set_xlabel("temps simulé (s)"); mark(a)
    a = ax[2, 1]
    a.plot(t, g["reformer_firing"], color="#c0392b")
    a.set_ylabel("MMBtu/h"); a.set_title("Puissance de combustion (PCI)"); a.set_xlabel("temps simulé (s)"); mark(a)
    for a in ax.flat:
        a.grid(alpha=0.25)
    names = {"asu_trip": "arrêt", "backup_start": "secours", "flare_open": "torchère ouvre",
             "operator_ramp": "rampe", "flare_closed": "torchère ferme"}
    fig.suptitle("Scénario : la séparation d'air s'arrête (lignes pointillées : " + ", ".join(
        f"{names[k]} {int(v)} s" for k, v in sorted(ev.items(), key=lambda kv: kv[1] or 0) if v is not None) + ")", fontsize=9)
    fig.tight_layout()
    fig.savefig(path, dpi=120)


def design_point_md(maps, scenario, derived):
    nom = maps.d["nominal"]
    res = nom["result"]
    s = res["streams"]
    bal = nom["balances"]
    d = res["duty_mw"]
    ng_fuel_nom = float(derived["ng_fuel_mw"][0])
    lines = ["# INVISTA model, design point (DWSIM 9.0.5, Peng-Robinson)", "",
             "All sizing values are assumed (see `meta.assumptions_fr` in `data/invista/scenario.json`).", "",
             "## Key figures", "",
             "| Item | Value |", "|---|---|",
             f"| Natural gas feed | {s['NG_FEED']['t_h']:.1f} t/h ({s['NG_FEED']['kmol_h']:.0f} kmol/h) |",
             f"| Process steam (S/C 3) | {s['PROCESS_STEAM']['t_h']:.1f} t/h |",
             f"| H2 from the PSA (99.9 %) | {s['H2_PRODUCT']['kmol_h']:.0f} kmol/h = {s['H2_PRODUCT']['kmol_h'] * im.NM3_PER_KMOL:,.0f} Nm3/h = {s['H2_PRODUCT']['t_h']:.2f} t/h |",
             f"| H2 export to the site | {s['H2_EXPORT']['kmol_h']:.0f} kmol/h = {s['H2_EXPORT']['t_h']:.2f} t/h |",
             f"| H2 to the synthesis | {s['H2_TO_SYNTHESIS']['kmol_h']:.0f} kmol/h = {s['H2_TO_SYNTHESIS']['t_h']:.2f} t/h |",
             f"| N2 from the ASU | {s['N2_HEADER']['t_h']:.2f} t/h ({s['N2_HEADER']['kmol_h']:.0f} kmol/h) |",
             f"| O2 export | {s['O2_PRODUCT']['t_h']:.2f} t/h |",
             f"| NH3 production | {res['nh3_t_d']:.0f} t/d ({s['NH3_PRODUCT']['t_h']:.2f} t/h) |",
             f"| CH4 conversion in the reformer | {100 * res['ch4_conversion']:.1f} % |",
             f"| Reformer firing (LHV) | {derived['firing_mw'][0]:.1f} MW = {derived['firing_mw'][0] * 3.6e9 / im.MMBTU_J:.0f} MMBtu/h (permit maximum {im.FIRING_PERMIT_MAX_MMBTU_H:.0f}) |",
             f"| of which PSA off-gas | {derived['offgas_mw'][0]:.1f} MW |",
             f"| of which NH3 loop purge | {derived['purge_mw'][0]:.1f} MW |",
             f"| of which natural gas fuel | {ng_fuel_nom:.1f} MW ({float(scenario['streams']['ng_fuel']['mass_flow_t_h'][0]):.1f} t/h) |",
             f"| Process heat (tubes and feed preheat) | {res['process_duty_mw']:.1f} MW |", "",
             "## Streams", "",
             "| Stream | T (C) | P (bar) | kmol/h | t/h | main mole fractions |", "|---|---|---|---|---|---|"]
    for tag, v in s.items():
        top = sorted(((k, x) for k, x in v["x"].items() if x > 0.005), key=lambda kx: -kx[1])[:4]
        comp = ", ".join(f"{k} {x:.3f}" for k, x in top)
        lines.append(f"| {tag} | {v['T_c']:.0f} | {v['P_bar']:.1f} | {v['kmol_h']:.0f} | {v['t_h']:.2f} | {comp} |")
    lines += ["", "## Duties (MW)", "", "| Unit | MW |", "|---|---|"]
    lines += [f"| {k} | {v:.1f} |" for k, v in d.items()]
    lines += ["", "## Balances (trains: natural gas + steam + air in; condensate, off-gas, H2 export, O2, vent, NH3, purge out)", "",
              "| Balance | in | out | error % |", "|---|---|---|---|",
              f"| mass (t/h) | {bal['mass_t_h']['in']:.2f} | {bal['mass_t_h']['out']:.2f} | {bal['mass_t_h']['error_pct']:+.3f} |"]
    for el in "CHNO":
        lines.append(f"| {el} atoms (kmol/h) | {bal[el]['in']:.0f} | {bal[el]['out']:.0f} | {bal[el]['error_pct']:+.3f} |")
    lines += ["", f"Largest error: {bal['max_abs_error_pct']:.3f} % (requirement: below 2 %).", ""]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--use-cache", action="store_true", help="reuse sim/out/maps.json instead of running DWSIM")
    args = ap.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if args.use_cache and MAPS_PATH.exists():
        data = json.loads(MAPS_PATH.read_text())
    else:
        data = build_maps()
        MAPS_PATH.write_text(json.dumps(data, indent=1, default=float))
    maps = Maps(data)
    sim = simulate(maps)
    scenario, derived, ev = build_scenario(maps, sim)
    SCENARIO_PATH.write_text(json.dumps(scenario, ensure_ascii=False, indent=1))
    plot(scenario, derived, ev, OUT_DIR / "scenario_plots.png")
    (OUT_DIR / "design_point.md").write_text(design_point_md(maps, scenario, derived))
    print("events:", ev)
    print("basis:", scenario["meta"]["basis"])
    print("wrote", SCENARIO_PATH)


if __name__ == "__main__":
    main()
