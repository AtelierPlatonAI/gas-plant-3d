# gas-plant-3d

A walkable 3D model of a real gas plant, animated by a process simulation.

**[Walk around the plant and replay the incident in your browser](https://atelierplatonai.github.io/gas-plant-3d/)** · [video (40 s)](https://atelierplatonai.github.io/gas-plant-3d/invista-h2-nh3-v2-1080x1350.mp4) · [first cut (26 s)](https://atelierplatonai.github.io/gas-plant-3d/invista-h2-nh3-1080x1350.mp4)

Scenario: the air separation unit trips. Nitrogen runs short, the liquid nitrogen backup starts (60 %), the ammonia
synthesis slows down, the hydrogen it no longer uses goes to the flare, operators ramp the reformer down and the flare goes out.

> Not the real plant. The public file gives the drawings and the burner duties only: flows, pressures and controller
> settings are plausible assumptions. DWSIM computes the plant at each operating point; the transitions (gas headers,
> valves, controllers, operator ramp) are a simplified model in Python. Not affiliated with INVISTA or thyssenkrupp Uhde.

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
