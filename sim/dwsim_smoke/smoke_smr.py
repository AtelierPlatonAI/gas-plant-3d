"""Smoke test: solve DWSIM's steam methane reforming sample headless and print the product gas.

Usage: .venv/bin/python dwsim_smoke/smoke_smr.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dwsim_env import DWSIM_DIR, load_dwsim  # noqa: E402

SAMPLE = DWSIM_DIR / "samples/Hydrogen production through Methane Catalytic Steam Reforming.dwxml"


def describe(ms):
    """Temperature, pressure, molar flow and mole fractions of a material stream (SI to readable units)."""
    p = ms.Phases[0].Properties
    comps = {c.Name: float(c.MoleFraction) for c in ms.Phases[0].Compounds.Values if c.MoleFraction and float(c.MoleFraction) > 1e-4}
    return (f"T={float(p.temperature) - 273.15:.0f} C, P={float(p.pressure) / 1e5:.1f} bar, "
            f"F={float(p.molarflow) * 3.6:.1f} kmol/h, " + ", ".join(f"{k} {v:.3f}" for k, v in sorted(comps.items(), key=lambda x: -x[1])))


def main():
    interf = load_dwsim()
    fs = interf.LoadFlowsheet(str(SAMPLE))
    t0 = time.time()
    errors = interf.CalculateFlowsheet4(fs)
    if errors is not None and errors.Count > 0:
        raise RuntimeError(errors[0].Message)
    print(f"solved in {time.time() - t0:.1f}s")
    for o in fs.SimulationObjects.Values:
        o = o.__implementation__
        if o.GetType().Name == "MaterialStream":
            print(f"{o.GraphicObject.Tag}: {describe(o)}")


if __name__ == "__main__":
    main()
