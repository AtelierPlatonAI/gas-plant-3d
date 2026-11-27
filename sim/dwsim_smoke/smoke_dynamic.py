"""Smoke test: run a DWSIM dynamic simulation headless (no GUI).

Loads the bundled sample "Dynamic Simulation - Separator Pressure and Level Control",
replays DWSIM's own integrator loop (DynamicsIntegratorControls.RunIntegrator in
DWSIM.UI.Desktop.Editors, which only exists in the GUI) and writes the time series to CSV.

Usage: .venv/bin/python dwsim_smoke/smoke_dynamic.py [out.csv]
"""

import csv
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dwsim_env import DWSIM_DIR, load_dwsim  # noqa: E402

SAMPLE = DWSIM_DIR / "samples/Dynamic Simulation - Separator Pressure and Level Control.dwxmz"
OUT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent / "separator_dynamic.csv"


def main():
    interf = load_dwsim()

    from System import DateTime
    from DWSIM.GlobalSettings import Settings
    from DWSIM.FlowsheetSolver import FlowsheetSolver
    from DWSIM.SharedClasses.SystemsOfUnits import Converter

    fs = interf.LoadFlowsheet(str(SAMPLE))
    fs.DynamicMode = True
    fs.SupressMessages = True

    dm = fs.DynamicsManager
    schedule = dm.ScheduleList[dm.CurrentSchedule]
    integrator = dm.IntegratorList[schedule.CurrentIntegrator].__implementation__
    events = list(dm.EventSetList[schedule.CurrentEventList].Events.Values) if schedule.UsesEventList else []

    # pythonnet hands out ISimulationObject wrappers: unwrap to the concrete DWSIM classes
    objects = [o.__implementation__ for o in fs.SimulationObjects.Values]
    by_tag = {o.GraphicObject.Tag: o for o in objects}
    controllers = [o for o in objects if o.GetType().Name == "PIDController"]
    valves = [o for o in objects if o.GetType().Name == "Valve"]
    for c in controllers:
        c.Reset()

    step = integrator.IntegrationStep.TotalSeconds
    n_steps = int(integrator.Duration.TotalSeconds / step)
    integrator.CurrentTime = DateTime.MinValue
    integrator.ShouldCalculateControl = True
    integrator.ShouldCalculateEquilibrium = True
    integrator.ShouldCalculatePressureFlow = True

    monitors = list(integrator.MonitoredVariables)
    header = ["t_s"] + [f"{m.Description} [{m.PropertyUnits}]" for m in monitors]
    header += [f"{c.GraphicObject.Tag} setpoint" for c in controllers]
    header += [f"{v.GraphicObject.Tag} opening [%]" for v in valves]
    rows = []

    t0 = time.time()
    for j in range(n_steps + 1):
        Settings.CalculatorActivated = True
        Settings.CalculatorBusy = False
        errors = FlowsheetSolver.SolveFlowsheet(fs, Settings.SolverMode)
        if errors is not None and errors.Count > 0:
            raise RuntimeError(f"step {j}: {errors[0].Message}")

        row = [j * step]
        for m in monitors:
            obj = fs.SimulationObjects[m.ObjectID].__implementation__
            row.append(Converter.ConvertFromSI(m.PropertyUnits, float(obj.GetPropertyValue(m.PropertyID))))
        row += [float(c.SetPoint) for c in controllers]
        row += [float(v.OpeningPct) for v in valves]
        rows.append(row)

        integrator.CurrentTime = integrator.CurrentTime.AddSeconds(step)
        for c in controllers:
            if c.Active:
                c.Solve()

        # Events whose time stamp falls in the step that just ended (same rule as DWSIM's ProcessEvents)
        start = integrator.CurrentTime.AddSeconds(-step)
        for ev in events:
            if ev.Enabled and str(ev.EventType) == "ChangeProperty" and start <= ev.TimeStamp < integrator.CurrentTime:
                obj = fs.SimulationObjects[ev.SimulationObjectID].__implementation__
                value = Converter.ConvertToSI(ev.SimulationObjectPropertyUnits, float(ev.SimulationObjectPropertyValue))
                obj.SetPropertyValue(ev.SimulationObjectProperty, value)
                print(f"t={j * step + step:.0f}s event '{ev.Description}': {by_tag.get(obj.GraphicObject.Tag).GraphicObject.Tag}.{ev.SimulationObjectProperty} = {ev.SimulationObjectPropertyValue}")

    elapsed = time.time() - t0
    with OUT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"{n_steps} steps of {step:.0f}s ({n_steps * step / 60:.0f} min simulated) in {elapsed:.1f}s wall time -> {OUT}")
    print(header)
    for r in rows[:: max(1, len(rows) // 12)]:
        print([round(x, 3) for x in r])


if __name__ == "__main__":
    main()
