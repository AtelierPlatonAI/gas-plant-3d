# gas-plant-3d

A walkable 3D model of a real gas plant, animated by a process simulation.

Case study: the INVISTA combined hydrogen / ammonia unit (Victoria, Texas), from its public 2013
greenhouse gas permit application (US EPA Region 6 archive). The PFD gives what is connected to what,
the Uhde plot plan gives where things are.

## Status

| Step | What | State |
|---|---|---|
| 1 | Plant graph from the PFD (`data/invista/graph.json`) | done |
| 2 | DWSIM feasibility (headless, Python, dynamic mode with PID) | done |
| 3 | 3D scene on the plot plan (Blender + three.js, reusing kg-to-3d) | todo |
| 4 | DWSIM model of the scenario (ASU trip) | todo |
| 5 | Replay the simulated time series in the 3D viewer | todo |

## Layout

- `data/invista/graph.json`: the shared contract. Node and stream ids are stable: the 3D scene and the
  simulation both key their data by these ids. Every stream says where it comes from (`evidence`:
  `pfd` = drawn on the PFD, `text` = only described in the application text). Plot plan tags carry
  `labelled` (read on the drawing) or `inferred` (guessed from the Uhde area numbering).
- `data/invista/drawings/`: the PFD (p. 22) and the plot plan (p. 24) as extracted from the PDF.
- `sim/dwsim_env.py`: loads DWSIM 9.0.5 and .NET 8 into Python (pythonnet, coreclr).
- `sim/dwsim_smoke/`: smoke tests (steady-state reforming sample, dynamic separator sample).

## DWSIM setup (no root needed)

DWSIM 9.0.5 (official `.deb` from GitHub) and `dotnet-runtime-8.0` (Ubuntu archive) are extracted
with `dpkg-deb -x` into `~/opt/dwsim-9.0.5/root`. Python side:

```sh
cd sim
python3.12 -m venv .venv && .venv/bin/pip install pythonnet matplotlib
.venv/bin/python dwsim_smoke/smoke_smr.py
.venv/bin/python dwsim_smoke/smoke_dynamic.py
```

DWSIM's time-stepping loop lives in its GUI (`DynamicsIntegratorControls.RunIntegrator`), so
`smoke_dynamic.py` replays it: solve the flowsheet, advance the integrator clock, run the PID
controllers, apply the scheduled events.

## Sources

- INVISTA S.a r.l., Greenhouse Gas PSD Permit Application, Combined Hydrogen/Ammonia Unit, Trinity
  Consultants, September 2013: https://archive.epa.gov/region6/6pd/air/pd-r/ghg/web/pdf/invista-ammonia-unit-app.pdf
- Plot plan: Uhde (ThyssenKrupp) USAPL-PI-LD-00001 rev B, concept plot plan option B, 2013.
- DWSIM: https://github.com/DanWBR/dwsim (GPL v3).
