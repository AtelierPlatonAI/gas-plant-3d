"""Sensitivity of the scenario to the assumed network volumes, PI gains and operator ramp (one factor at a time).

Uses the cached DWSIM maps (sim/out/maps.json), so it runs in a few seconds.
Usage: python sim/sensitivity.py   (writes sim/out/sensitivity.md)
"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_scenario as rs  # noqa: E402


def metrics(maps, **kw):
    sim = rs.simulate(maps, **kw)
    t = sim["t"]
    mw = sim["consts"]["mw_h2"]
    flare = sim["fl"] * mw                      # t/h
    peak = float(flare.max())
    i_open = int(np.argmax(flare > 0.01 * peak))
    below = np.where(flare[i_open:] < 0.01 * peak)[0]
    return {
        "open": float(t[i_open]),
        "closed": float(t[i_open + below[0]]) if len(below) else None,
        "peak": peak,
        "flared_t": float(np.trapezoid(flare, t) / 3600.0),
        "returned_t": float(np.trapezoid(sim["sb"] * mw, t) / 3600.0),
        "ph_max": float(sim["ph"].max()),
    }


def main():
    maps = rs.Maps(json.loads(rs.MAPS_PATH.read_text()))
    cases = [("Reference", {})]
    for f in (0.5, 1.5):
        cases.append((f"Network volumes x{f}", {"vol_scale": f}))
    for f in (0.5, 1.5):
        cases.append((f"PI gain x{f}", {"gain_scale": f}))
    for f in (0.5, 1.5):
        cases.append((f"Operator ramp x{f} ({rs.RAMP_RATE_PER_MIN * f * 100:.2f} %/min)", {"ramp_scale": f}))
    rows = [(name, metrics(maps, **kw)) for name, kw in cases]
    cap = rs.network_capacities()
    lines = ["# Sensitivity of the ASU trip scenario", "",
             f"One factor at a time. Reference: H2 network {cap['h2_m3']:.1f} m3 ({cap['h2_pipe_m3']:.1f} m3 of piping from "
             f"layout.json + {rs.H2_EQUIPMENT_M3:.0f} m3 assumed equipment), N2 network {cap['n2_m3']:.1f} m3 "
             f"({cap['n2_pipe_m3']:.1f} m3 + {rs.N2_EQUIPMENT_M3:.0f} m3 assumed), PI gain {rs.PIC_KC}, ramp "
             f"{rs.RAMP_RATE_PER_MIN * 100:.2f} %/min.", "",
             "| Case | flare_open (s) | flare_closed (s) | flare peak (t/h) | H2 flared (t) | H2 returned to burners (t) | max H2 pressure (bar) |",
             "|---|---|---|---|---|---|---|"]
    for name, m in rows:
        closed = f"{m['closed']:.0f}" if m["closed"] is not None else "not closed before 2400"
        lines.append(f"| {name} | {m['open']:.0f} | {closed} | {m['peak']:.2f} | {m['flared_t']:.2f} | "
                     f"{m['returned_t']:.2f} | {m['ph_max']:.2f} |")
    ref = rows[0][1]
    vol = [m for n, m in rows if n.startswith("Network")]
    gain = [m for n, m in rows if n.startswith("PI")]
    ramp = [m for n, m in rows if n.startswith("Operator")]
    d_open = max(abs(m["open"] - ref["open"]) for m in vol + gain)
    lines += ["", "Conclusion : " + conclusion(ref, vol, gain, ramp, d_open), ""]
    out = rs.OUT_DIR / "sensitivity.md"
    out.write_text("\n".join(lines))
    print("\n".join(lines))


def conclusion(ref, vol, gain, ramp, d_open):
    ramp_closed = [m["closed"] for m in ramp]
    ramp_txt = ("c'est la rampe des opérateurs qui décide du moment où la torchère s'éteint "
                f"({', '.join(str(int(c)) if c else 'jamais' for c in ramp_closed)} s pour une rampe 50 % plus lente puis 50 % plus rapide, contre {ref['closed']:.0f} s)")
    return (f"les volumes des réseaux et les gains des régulateurs changent surtout l'ouverture de la torchère (au plus {d_open:.0f} s d'écart) "
            f"et la taille du pic, alors que {ramp_txt}, et la quantité d'hydrogène brûlé suit la même rampe.")


if __name__ == "__main__":
    main()
