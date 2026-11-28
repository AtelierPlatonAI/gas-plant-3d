"""DWSIM model of the INVISTA combined hydrogen / ammonia unit (headless, through pythonnet).

One DWSIM flowsheet with three connected trains (all sizes are ASSUMED, the public file only gives
the burner power, see ASSUMPTIONS below):

  H2 plant   natural gas + steam -> pre-reformer (ethane) -> reformer (equilibrium, 850 C, 28 bar)
             -> HT shift (350 C) -> LT shift (210 C) -> knock-out drum -> PSA (component separator)
             -> H2 header splitter (export | synthesis)
  ASU        air -> N2 / O2 / vent (two component separators) -> N2 compressor
  NH3 loop   H2 + N2 (ratio 3) -> compressor -> loop mixer -> converter (27 % N2 per pass)
             -> waste heat cooler -> chiller (-25 C) -> separator -> purge splitter -> recycle

`Plant.run(ng_kmol_h, n2_fraction)` sets the inputs, solves the flowsheet and returns a plain dict.
The scenario script uses it to build steady-state maps (see run_scenario.py).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dwsim_env import load_dwsim  # noqa: E402

COMPS = ["Methane", "Ethane", "Nitrogen", "Carbon dioxide", "Carbon monoxide", "Hydrogen",
         "Water", "Ammonia", "Oxygen"]
MW = {"Methane": 16.043, "Ethane": 30.07, "Nitrogen": 28.0134, "Carbon dioxide": 44.01,
      "Carbon monoxide": 28.01, "Hydrogen": 2.01588, "Water": 18.01528, "Ammonia": 17.0305,
      "Oxygen": 31.9988}
# Lower heating values (MJ/kmol), standard values
LHV_MJ_KMOL = {"Methane": 802.3, "Ethane": 1428.6, "Hydrogen": 241.8, "Carbon monoxide": 283.0,
               "Ammonia": 316.3}
MMBTU_J = 1.055056e9
NM3_PER_KMOL = 22.414

NG_COMPOSITION = {"Methane": 0.95, "Ethane": 0.03, "Nitrogen": 0.01, "Carbon dioxide": 0.01}
AIR_COMPOSITION = {"Nitrogen": 0.79, "Oxygen": 0.21}

# ---- nominal sizing (assumed) ----
NG_NOMINAL_KMOL_H = 1850.0      # natural gas to the reformer at 100 % load
STEAM_TO_CARBON = 3.0
REFORMER_T_C = 850.0
REFORMER_P_BAR = 28.0
HT_SHIFT_T_C = 350.0
LT_SHIFT_T_C = 210.0
PSA_H2_RECOVERY = 0.88
PSA_H2_PURITY = 0.999
H2_EXPORT_KMOL_H = 1460.0       # export to the site, fixed demand
N2_NOMINAL_KMOL_H = 1235.0      # N2 to the synthesis at 100 % (about 34.6 t/h)
H2_N2_RATIO = 3.0
N2_HEADER_P_BAR = 24.0          # N2 network set pressure
H2_HEADER_P_BAR = 26.0          # H2 network set pressure (PSA product pressure)
LOOP_P_BAR = 150.0
PASS_CONVERSION = 0.27          # N2 conversion per pass
CHILLER_T_C = -25.0
PURGE_FRACTION = 0.005          # of the separator vapour
ASU_N2_RECOVERY_PCT = 95.0
REFORMER_FIRED_NOMINAL_MMBTU_H = 1300.0
FIRING_PERMIT_MAX_MMBTU_H = 1560.0


def _dic(d):
    from System import Double, String
    from System.Collections.Generic import Dictionary

    r = Dictionary[String, Double]()
    for k, v in d.items():
        r[k] = float(v)
    return r


class Plant:
    def __init__(self):
        self.interf = load_dwsim()
        from DWSIM.Interfaces.Enums.GraphicObjects import ObjectType

        self.OT = ObjectType
        self.fs = self.interf.CreateFlowsheet()
        for c in COMPS:
            self.fs.AddCompound(c)
        self.fs.CreateAndAddPropertyPackage("Peng-Robinson (PR)")
        self.obj = {}
        self._reactions()
        self._build()

    # ------------------------------------------------------------------ helpers
    def _add(self, kind, tag):
        o = self.fs.AddObject(getattr(self.OT, kind), 50 + 40 * len(self.obj), 50, tag).__implementation__
        self.obj[tag] = o
        return o

    def _conn(self, a, b, i=0, j=0):
        self.fs.ConnectObjects(self.obj[a].GraphicObject, self.obj[b].GraphicObject, i, j)

    def _ms(self, tag):
        return self._add("MaterialStream", tag)

    def _chain(self, kind, tag, src, dst, in_port=0, out_port=0, extra_out=None):
        """Add a unit, connect src -> unit -> dst (created as material streams)."""
        u = self._add(kind, tag)
        self._conn(src, tag, 0, in_port)
        if dst is not None:
            self._ms(dst)
            self._conn(tag, dst, out_port, 0)
        return u

    def _set_stream(self, tag, t_c, p_bar, kmol_h, comp):
        from System import Array, Double

        ms = self.obj[tag]
        ms.SetTemperature(t_c + 273.15)
        ms.SetPressure(p_bar * 1e5)
        ms.SetMolarFlow(kmol_h / 3.6)
        ms.SetOverallComposition(Array[Double]([comp.get(k, 0.0) for k in COMPS]))

    def _reactions(self):
        fs = self.fs
        smr = fs.CreateEquilibriumReaction(
            "SMR", "CH4 + H2O <-> CO + 3H2",
            _dic({"Methane": -1, "Water": -1, "Carbon monoxide": 1, "Hydrogen": 3}),
            "Methane", "Vapor", "Fugacity", "", 0.0, "")
        wgs = fs.CreateEquilibriumReaction(
            "WGS", "CO + H2O <-> CO2 + H2",
            _dic({"Carbon monoxide": -1, "Water": -1, "Carbon dioxide": 1, "Hydrogen": 1}),
            "Carbon monoxide", "Vapor", "Fugacity", "", 0.0, "")
        eth = fs.CreateConversionReaction(
            "ETH", "C2H6 + 2H2O -> 2CO + 5H2", _dic({"Ethane": -1, "Water": -2, "Carbon monoxide": 2, "Hydrogen": 5}),
            "Ethane", "Vapor", "100.0")
        nh3 = fs.CreateConversionReaction(
            "NH3", "N2 + 3H2 -> 2NH3", _dic({"Nitrogen": -1, "Hydrogen": -3, "Ammonia": 2}),
            "Nitrogen", "Vapor", repr(PASS_CONVERSION * 100.0))
        for r in (smr, wgs, eth, nh3):
            fs.AddReaction(r)
        for name, members in (("RS_REF", ["SMR", "WGS"]), ("RS_SHIFT", ["WGS"]), ("RS_ETH", ["ETH"]),
                              ("RS_NH3", ["NH3"])):
            fs.AddReactionSet(fs.CreateReactionSet(name, name))
            for rank, rid in enumerate(members):
                fs.AddReactionToSet(rid, name, True, rank)

    # ------------------------------------------------------------------ flowsheet
    def _build(self):
        from DWSIM.UnitOperations.Reactors import OperationMode
        from DWSIM.UnitOperations.UnitOperations.Auxiliary import ComponentSeparationSpec, SeparationSpec

        self.OperationMode = OperationMode
        pct = SeparationSpec.PercentInletMolarFlow

        def heater(kind, tag, src, dst, t_c, dp_bar=0.0):
            u = self._chain(kind, tag, src, dst)
            u.CalcMode = type(u.CalcMode).OutletTemperature
            u.OutletTemperature = t_c + 273.15
            u.DeltaP = dp_bar * 1e5
            return u

        def reactor(kind, tag, src, dst, t_c, rset, dp_bar=0.0):
            u = self._chain(kind, tag, src, dst)
            self._ms(tag + "_LIQ")
            self._conn(tag, tag + "_LIQ", 1, 0)
            u.ReactorOperationMode = OperationMode.OutletTemperature
            u.OutletTemperature = t_c + 273.15
            u.ReactionSetID = rset
            u.DeltaP = dp_bar * 1e5
            if hasattr(u, "UseIPOPTSolver"):
                u.UseIPOPTSolver = False
            return u

        # ---------------- H2 plant
        self._ms("NG_FEED")
        self._ms("PROCESS_STEAM")
        self._add("Mixer", "FEED_MIX")
        self._conn("NG_FEED", "FEED_MIX", 0, 0)
        self._conn("PROCESS_STEAM", "FEED_MIX", 0, 1)
        self._ms("MIXED_FEED")
        self._conn("FEED_MIX", "MIXED_FEED", 0, 0)
        heater("Heater", "FEED_PREHEAT", "MIXED_FEED", "HOT_FEED", 500.0)
        r = reactor("RCT_Conversion", "PREREFORMER", "HOT_FEED", "PREREF_OUT", 500.0, "RS_ETH")
        r.ReactorOperationMode = OperationMode.Adiabatic
        reactor("RCT_Equilibrium", "REFORMER", "PREREF_OUT", "REFORMED_GAS", REFORMER_T_C, "RS_REF", dp_bar=2.0)
        heater("Cooler", "WHB_1", "REFORMED_GAS", "COOLED_1", HT_SHIFT_T_C, dp_bar=0.5)
        reactor("RCT_Equilibrium", "HT_SHIFT", "COOLED_1", "HT_OUT", HT_SHIFT_T_C, "RS_SHIFT")
        heater("Cooler", "WHB_2", "HT_OUT", "COOLED_2", LT_SHIFT_T_C, dp_bar=0.5)
        reactor("RCT_Equilibrium", "LT_SHIFT", "COOLED_2", "SHIFTED_GAS", LT_SHIFT_T_C, "RS_SHIFT")
        heater("Cooler", "GAS_COOLER", "SHIFTED_GAS", "COLD_GAS", 40.0, dp_bar=0.5)
        ko = self._chain("Vessel", "KO_DRUM", "COLD_GAS", "PSA_FEED", 0, 0)
        self._ms("PROCESS_CONDENSATE")
        self._conn("KO_DRUM", "PROCESS_CONDENSATE", 1, 0)
        psa = self._chain("ComponentSeparator", "PSA", "PSA_FEED", "H2_PRODUCT")
        self._ms("PSA_OFFGAS")
        self._conn("PSA", "PSA_OFFGAS", 1, 0)
        self.psa = psa
        # PSA specs: product stream (outlet 1) takes H2_RECOVERY of H2 and a small share of the rest
        psa.SpecifiedStreamIndex = 0
        self.psa_specs = {}
        for c in COMPS:
            spec = ComponentSeparationSpec(c, pct, 0.0, "")
            psa.ComponentSepSpecs[c] = spec
            self.psa_specs[c] = spec
        self.psa_specs["Hydrogen"].SpecValue = PSA_H2_RECOVERY * 100.0
        # H2 header
        sp = self._chain("Splitter", "H2_HEADER", "H2_PRODUCT", "H2_TO_SYNTHESIS", 0, 0)
        self._ms("H2_EXPORT")
        self._conn("H2_HEADER", "H2_EXPORT", 1, 0)
        sp.OperationMode = type(sp.OperationMode).StreamMoleFlowSpec

        # ---------------- ASU
        self._ms("AIR")
        asu1 = self._chain("ComponentSeparator", "ASU_N2_CUT", "AIR", "N2_COLD")
        self._ms("ASU_RESIDUE")
        self._conn("ASU_N2_CUT", "ASU_RESIDUE", 1, 0)
        asu1.SpecifiedStreamIndex = 0
        for c, v in (("Nitrogen", ASU_N2_RECOVERY_PCT), ("Oxygen", 0.0)):
            asu1.ComponentSepSpecs[c] = ComponentSeparationSpec(c, pct, v, "")
        asu2 = self._chain("ComponentSeparator", "ASU_O2_CUT", "ASU_RESIDUE", "O2_PRODUCT")
        self._ms("ASU_VENT")
        self._conn("ASU_O2_CUT", "ASU_VENT", 1, 0)
        asu2.SpecifiedStreamIndex = 0
        for c, v in (("Nitrogen", 10.0), ("Oxygen", 99.0)):
            asu2.ComponentSepSpecs[c] = ComponentSeparationSpec(c, pct, v, "")
        n2c = self._chain("Compressor", "N2_COMPRESSOR", "N2_COLD", "N2_HOT")
        n2c.CalcMode = type(n2c.CalcMode).OutletPressure
        n2c.POut = N2_HEADER_P_BAR * 1e5
        heater("Cooler", "N2_COOLER", "N2_HOT", "N2_HEADER", 40.0)

        # ---------------- NH3 synthesis loop
        self._add("Mixer", "FRESH_MIX")
        self._conn("H2_TO_SYNTHESIS", "FRESH_MIX", 0, 0)
        self._conn("N2_HEADER", "FRESH_MIX", 0, 1)
        self._ms("FRESH_GAS")
        self._conn("FRESH_MIX", "FRESH_GAS", 0, 0)
        fc = self._chain("Compressor", "SYNGAS_COMPRESSOR", "FRESH_GAS", "FRESH_HOT")
        fc.CalcMode = type(fc.CalcMode).OutletPressure
        fc.POut = (LOOP_P_BAR + 2.0) * 1e5
        heater("Cooler", "SYNGAS_COOLER", "FRESH_HOT", "FRESH_COLD", 40.0)
        self._add("Mixer", "LOOP_MIX")
        self._conn("FRESH_COLD", "LOOP_MIX", 0, 0)
        self._ms("CONVERTER_FEED_COLD")
        self._conn("LOOP_MIX", "CONVERTER_FEED_COLD", 0, 0)
        heater("Heater", "LOOP_PREHEAT", "CONVERTER_FEED_COLD", "CONVERTER_FEED", 380.0)
        reactor("RCT_Conversion", "CONVERTER", "CONVERTER_FEED", "CONVERTER_OUT", 450.0, "RS_NH3", dp_bar=2.0)
        heater("Cooler", "LOOP_WHB", "CONVERTER_OUT", "LOOP_COOLED", 120.0)
        heater("Cooler", "CHILLER", "LOOP_COOLED", "CHILLED", CHILLER_T_C, dp_bar=1.0)
        self._chain("Vessel", "NH3_SEPARATOR", "CHILLED", "LOOP_GAS", 0, 0)
        self._ms("NH3_PRODUCT")
        self._conn("NH3_SEPARATOR", "NH3_PRODUCT", 1, 0)
        sp2 = self._chain("Splitter", "PURGE_SPLIT", "LOOP_GAS", "PURGE_GAS")
        self._ms("RECYCLE_GAS")
        self._conn("PURGE_SPLIT", "RECYCLE_GAS", 1, 0)
        sp2.OperationMode = type(sp2.OperationMode).SplitRatios
        sp2.Ratios[0] = PURGE_FRACTION
        sp2.Ratios[1] = 1.0 - PURGE_FRACTION
        rc = self._chain("Compressor", "RECYCLE_COMPRESSOR", "RECYCLE_GAS", "RECYCLE_BOOSTED")
        rc.CalcMode = type(rc.CalcMode).OutletPressure
        rc.POut = (LOOP_P_BAR + 2.0) * 1e5
        rec = self._add("OT_Recycle", "LOOP_RECYCLE")
        self._conn("RECYCLE_BOOSTED", "LOOP_RECYCLE", 0, 0)
        self._ms("RECYCLE_RETURN")
        self._conn("LOOP_RECYCLE", "RECYCLE_RETURN", 0, 0)
        self._conn("RECYCLE_RETURN", "LOOP_MIX", 0, 1)
        rec.MaximumIterations = 150
        # seed values so that the first pass of the loop has something to chew on
        self._set_stream("RECYCLE_RETURN", -23.0, LOOP_P_BAR + 2.0, 13300.0,
                         {"Hydrogen": 0.72, "Nitrogen": 0.25, "Ammonia": 0.03})

        self._set_stream("AIR", 30.0, 6.5, 100.0, AIR_COMPOSITION)
        self._set_stream("NG_FEED", 25.0, 30.0, NG_NOMINAL_KMOL_H, NG_COMPOSITION)
        self._set_stream("PROCESS_STEAM", 450.0, 30.0, 1000.0, {"Water": 1.0})
        self.carbon_per_ng = NG_COMPOSITION["Methane"] + 2.0 * NG_COMPOSITION["Ethane"] + NG_COMPOSITION["Carbon dioxide"]

    # ------------------------------------------------------------------ run
    def set_loads(self, ng_kmol_h, n2_kmol_h):
        """Inputs: natural gas to the reformer, and N2 taken by the synthesis (kmol/h)."""
        self._set_stream("NG_FEED", 25.0, 30.0, ng_kmol_h, NG_COMPOSITION)
        steam = ng_kmol_h * self.carbon_per_ng * STEAM_TO_CARBON
        self._set_stream("PROCESS_STEAM", 450.0, 30.0, steam, {"Water": 1.0})
        air = n2_kmol_h / (ASU_N2_RECOVERY_PCT / 100.0) / AIR_COMPOSITION["Nitrogen"]
        self._set_stream("AIR", 30.0, 6.5, air, AIR_COMPOSITION)
        self.obj["H2_HEADER"].StreamFlowSpec = H2_N2_RATIO * n2_kmol_h / 3.6  # mol/s to the synthesis (outlet 1)

    def _set_psa_impurities(self, feed_comp_kmol_h):
        """Common impurity slip so that the H2 product purity is PSA_H2_PURITY."""
        h2_prod = PSA_H2_RECOVERY * feed_comp_kmol_h["Hydrogen"]
        impurity = h2_prod * (1.0 - PSA_H2_PURITY) / PSA_H2_PURITY
        # assumption: the impurity that slips through the PSA is nitrogen (no inert builds up in the NH3 loop)
        slip = min(1.0, impurity / feed_comp_kmol_h["Nitrogen"])
        for c, spec in self.psa_specs.items():
            if c != "Hydrogen":
                spec.SpecValue = 100.0 * slip if c == "Nitrogen" else 0.0

    def solve(self):
        errs = self.interf.CalculateFlowsheet4(self.fs)
        msgs = [e.Message for e in errs] if errs is not None else []
        if msgs:
            raise RuntimeError("; ".join(msgs[:3]))

    def stream(self, tag):
        ms = self.obj[tag]
        p = ms.Phases[0].Properties
        flows = {c.Name: float(c.MolarFlow or 0.0) * 3.6 for c in ms.Phases[0].Compounds.Values}  # kmol/h
        mass_kg_h = float(p.massflow or 0.0) * 3600.0
        total = sum(flows.values())
        rho = float(p.density or 0.0)
        return {"rho": rho, "T_c": float(p.temperature or 273.15) - 273.15, "P_bar": float(p.pressure or 0.0) / 1e5,
                "kmol_h": total, "t_h": mass_kg_h / 1000.0, "mol": flows,
                "x": {k: (v / total if total > 0 else 0.0) for k, v in flows.items()}}

    def duty_mw(self, tag):
        o = self.obj[tag]
        return abs(float(o.DeltaQ or 0.0)) / 1000.0

    def run(self, ng_kmol_h, n2_kmol_h, psa_iterations=2):
        """Solve at the given loads. The PSA impurity slip needs the PSA feed, so solve twice."""
        self.set_loads(ng_kmol_h, n2_kmol_h)
        for _ in range(psa_iterations):
            self.solve()
            self._set_psa_impurities(self.stream("PSA_FEED")["mol"])
        self.solve()
        return self.collect()

    @staticmethod
    def lhv_mw(stream):
        return sum(stream["mol"].get(k, 0.0) * v for k, v in LHV_MJ_KMOL.items()) / 3600.0  # kmol/h * MJ/kmol = MJ/h -> MW

    ELEMENTS = {"Methane": {"C": 1, "H": 4}, "Ethane": {"C": 2, "H": 6}, "Nitrogen": {"N": 2},
                "Carbon dioxide": {"C": 1, "O": 2}, "Carbon monoxide": {"C": 1, "O": 1}, "Hydrogen": {"H": 2},
                "Water": {"H": 2, "O": 1}, "Ammonia": {"N": 1, "H": 3}, "Oxygen": {"O": 2}}

    def balances(self, res):
        """Overall mass and element balances of the three trains: inlets vs outlets (kmol/h of atoms and t/h)."""
        ins = ["NG_FEED", "PROCESS_STEAM", "AIR"]
        outs = ["PROCESS_CONDENSATE", "PSA_OFFGAS", "H2_EXPORT", "O2_PRODUCT", "ASU_VENT", "NH3_PRODUCT", "PURGE_GAS"]
        s = res["streams"]
        out = {"mass_t_h": {"in": sum(s[t]["t_h"] for t in ins), "out": sum(s[t]["t_h"] for t in outs)}}
        for el in "CHNO":
            def atoms(tags):
                return sum(s[t]["mol"][c] * self.ELEMENTS[c].get(el, 0) for t in tags for c in COMPS)
            out[el] = {"in": atoms(ins), "out": atoms(outs)}
        for v in out.values():
            v["error_pct"] = 100.0 * (v["out"] - v["in"]) / v["in"]
        out["max_abs_error_pct"] = max(abs(v["error_pct"]) for v in out.values())
        return out

    def collect(self):
        tags = ["NG_FEED", "PROCESS_STEAM", "REFORMED_GAS", "SHIFTED_GAS", "PSA_FEED", "PROCESS_CONDENSATE",
                "H2_PRODUCT", "PSA_OFFGAS", "H2_TO_SYNTHESIS", "H2_EXPORT", "AIR", "N2_HEADER", "O2_PRODUCT",
                "ASU_VENT", "FRESH_GAS", "CONVERTER_FEED", "CONVERTER_OUT", "CHILLED", "NH3_PRODUCT", "PURGE_GAS",
                "RECYCLE_RETURN", "LOOP_GAS", "FRESH_COLD", "HOT_FEED", "PREREF_OUT", "COOLED_1", "COOLED_2", "COLD_GAS"]
        out = {"streams": {t: self.stream(t) for t in tags}}
        d = {t: self.duty_mw(t) for t in ["FEED_PREHEAT", "PREREFORMER", "REFORMER", "WHB_1", "HT_SHIFT", "WHB_2",
                                           "LT_SHIFT", "GAS_COOLER", "N2_COMPRESSOR", "N2_COOLER",
                                           "SYNGAS_COMPRESSOR", "SYNGAS_COOLER", "LOOP_PREHEAT", "CONVERTER",
                                           "LOOP_WHB", "CHILLER", "RECYCLE_COMPRESSOR"]}
        out["duty_mw"] = d
        s = out["streams"]
        # process heat that the furnace has to supply (tubes, pre-reformer, feed preheat)
        out["process_duty_mw"] = d["REFORMER"] + d["PREREFORMER"] + d["FEED_PREHEAT"]
        out["lhv_mw"] = {"psa_offgas": self.lhv_mw(s["PSA_OFFGAS"]), "nh3_purge": self.lhv_mw(s["PURGE_GAS"]),
                         "ng": self.lhv_mw(s["NG_FEED"])}
        ref = s["REFORMED_GAS"]["mol"]
        ch4_in = s["PREREF_OUT"]["mol"]["Methane"]
        out["ch4_conversion"] = 1.0 - ref["Methane"] / ch4_in if ch4_in > 0 else 0.0
        out["h2_purity"] = s["H2_PRODUCT"]["x"]["Hydrogen"]
        out["nh3_t_d"] = s["NH3_PRODUCT"]["mol"]["Ammonia"] * MW["Ammonia"] * 24.0 / 1000.0
        out["loop_converged"] = bool(self.obj["LOOP_RECYCLE"].Converged) if hasattr(self.obj["LOOP_RECYCLE"], "Converged") else None
        return out


if __name__ == "__main__":
    import json
    import time

    t0 = time.time()
    plant = Plant()
    res = plant.run(NG_NOMINAL_KMOL_H, N2_NOMINAL_KMOL_H)
    print(f"solved in {time.time() - t0:.1f}s")
    for k, v in res["streams"].items():
        print(f"{k:20s} T={v['T_c']:7.1f} C P={v['P_bar']:6.1f} bar {v['kmol_h']:9.1f} kmol/h {v['t_h']:8.2f} t/h")
    print(json.dumps({k: res[k] for k in ("duty_mw", "process_duty_mw", "lhv_mw", "ch4_conversion", "h2_purity", "nh3_t_d")}, indent=1))
    print(json.dumps(plant.balances(res), indent=1))
