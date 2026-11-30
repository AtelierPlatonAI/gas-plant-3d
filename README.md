# gas-plant-3d

A walkable 3D model of a real gas plant, animated by a process simulation.

**[Walk around the plant and replay the incident in your browser](https://atelierplatonai.github.io/gas-plant-3d/)** · [video (38 s)](https://atelierplatonai.github.io/gas-plant-3d/invista-h2-nh3-v4-1080x1350.mp4) · [first cut (26 s)](https://atelierplatonai.github.io/gas-plant-3d/invista-h2-nh3-1080x1350.mp4)

Scenario: the air separation unit trips. Nitrogen runs short, the liquid nitrogen backup starts (60 %), the ammonia
synthesis slows down, the hydrogen it no longer uses goes to the flare, operators ramp the reformer down and the flare goes out.

> Not the real plant. The public file gives the drawings and the burner duties only: flows, pressures and controller
> settings are plausible assumptions. DWSIM computes the plant at each operating point; the transitions (gas headers,
> valves, controllers, operator ramp) are a simplified model in Python. Not affiliated with INVISTA or thyssenkrupp Uhde.

## Limits and precautions

This model is made for a visual demonstration. Read this before using anything from it.

- It shows a plausible behaviour, not the real plant, which may never have been built (the source is a 2013 permit
  application).
- Do not use any value from this repository to size, operate, modify, permit or inspect a plant, or to judge the
  safety of this plant or any other.
- Almost every value is assumed: the public file only gives the reformer burner duty.
- The model and the code were written with an AI agent (Claude) and have not been reviewed by an independent process
  engineer. The assumptions, the equations, the code and the numerical scheme must be checked by a competent person
  before any other use.
- Known simplifications: shift reactors at a fixed outlet temperature (real ones are adiabatic), ammonia converter at a
  fixed conversion per pass, PSA and air separation as ideal splitters, Peng-Robinson with the DWSIM default binary
  coefficients, quasi steady dynamics (first order lags between DWSIM steady states), explicit Euler at 0.25 s checked
  on the reference case only (flare peak about 3 % too high), one factor at a time sensitivity only.
- The full model note (equations, assumptions, limits and the checks a human should do, in French):
  [https://claude.ai/artifact/WCTd5NYhya7nQyzoVZCUgb](https://claude.ai/artifact/WCTd5NYhya7nQyzoVZCUgb).
- Pipe diameters are estimated from the design flows (20 m/s for gases, 30 m/s for steam, 2 m/s for liquids); the
  colour fronts travel at the real velocity computed with these diameters, divided by 4. Pipes are drawn larger so
  that they stay visible (at least 0.5 m in the 3D model, 0.6 m in the video).
- MIT license: no warranty of any kind.

Case study: the INVISTA combined hydrogen / ammonia unit (Victoria, Texas), from its public 2013
greenhouse gas permit application (US EPA Region 6 archive). The PFD gives what is connected to what,
the Uhde plot plan gives where things are.

## Status

| Step | What | State |
|---|---|---|
| 1 | Plant graph from the PFD (`data/invista/graph.json`) | done |
| 2 | DWSIM feasibility (headless, Python, dynamic mode with PID) | done |
| 3 | Layout from the plot plan (`scripts/layout.py`: 119 objects, affine fit on 6 points, pipes sized from flows) | done |
| 4 | Scenario (`sim/run_scenario.py`: DWSIM steady-state maps + Python dynamics, sensitivity in `sim/out/sensitivity.md`) | done |
| 5 | Blender scene and video (`blender/`), web viewer (`web/`, built into `docs/` by `scripts/build_site.py`) | done |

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
- three.js (MIT) for the web viewer, Blender for the scene and the video.

The drawings are reproduced from the public EPA archive and credited to their authors; they will be removed on request.
Code: MIT license (see LICENSE).
