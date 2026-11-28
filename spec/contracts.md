# Contracts (version 1)

These files are shared between the four parts of the project. This document is the authority: if code
and contract disagree, fix the code, or ask the coordinator to change the contract.

| Part | Owner | Reads | Writes |
|---|---|---|---|
| Layout | layout worker | `data/invista/graph.json`, `data/invista/drawings/plot_plan_p24.png` | `data/invista/plot_measures.json`, `scripts/layout.py`, `data/invista/layout.json` |
| Simulation | sim worker | `graph.json` | `sim/*` (except `sim/dwsim_env.py`, read only), `data/invista/scenario.json` |
| 3D and video | blender worker | `graph.json`, `layout.json`, `scenario.json`, `assets/fonts/` | `blender/*`, `out/` (gitignored), `out/web/scene.glb`, `out/web/viewer.json`, `video/` |
| Web viewer | web worker | `layout.json`, `scenario.json`, `out/web/*` | `web/*`, `scripts/build_site.py`, `docs/` (GitHub Pages output) |

Until the real files exist, use the stubs: `data/invista/layout.stub.json`, `data/invista/scenario.stub.json`.
They follow the exact same schema with fewer objects. Never edit a file you do not own.

Ids are the glue: node ids and stream ids come from `graph.json` and never change.

## 1. World frame

- Units: metres. 1 ft = 0.3048 m.
- Origin: the PLANT DATUM POINT of the plot plan (northing 0, westing 0).
- x = plant east = right on the drawing, so `x = -0.3048 * westing`.
- y = plant north = up on the drawing, so `y = 0.3048 * northing`.
- z = up, ground level z = 0.
- In three.js (y up), a world point (x, y, z) becomes (x, z, -y).

## 2. `data/invista/layout.json`

```json
{
  "version": 1,
  "frame": {"units": "m", "origin": "PLANT DATUM POINT", "x": "plant east", "y": "plant north",
            "true_north_deg": 38.0},
  "ground": {
    "image": "drawings/plot_plan_p24.png",
    "pixel_to_world": [[a, b, c], [d, e, f]],
    "residual_m": 1.2,
    "image_corners_world": [[x, y], [x, y], [x, y], [x, y]],
    "model_extent": {"min": [x, y], "max": [x, y]}
  },
  "site": {
    "roads": [{"id": "road_1", "polyline": [[x, y], ...], "width": 7.0, "name": "SECOND STREET"}],
    "rail": [{"id": "rail_1", "polyline": [[x, y], ...], "tracks": 3}],
    "pads": [{"id": "pad_reformer", "polygon": [[x, y], ...], "kind": "concrete"}],
    "pipe_rack": [{"id": "rack_main", "polyline": [[x, y], ...], "width": 8.0, "levels": [6.0, 9.0]}],
    "fences": [{"id": "fence_1", "polyline": [[x, y], ...]}],
    "battery_limit": {"point": [x, y], "label": "B.L."}
  },
  "objects": [
    {"id": "REF_03B001", "node": "REFORMER", "tag": "03B001", "label_fr": "Reformeur", "shape": "reformer",
     "center": [x, y], "size": [sx, sy, h], "rotation_deg": 0.0, "elevation": 0.0,
     "evidence": "labelled", "label_priority": 1, "params": {}}
  ],
  "anchors": {"REFORMER": {"object": "REF_03B001", "point": [x, y, z]}},
  "routes": [
    {"stream": "reformed_gas", "fluid": "syngas", "points": [[x, y, z], ...], "diameter": 0.6}
  ]
}
```

- `pixel_to_world`: affine map from drawing pixels (u to the right, v down, on the 3405 x 2206
  `plot_plan_p24.png`) to world: `x = a*u + b*v + c`, `y = d*u + e*v + f`. Fitted by least squares on the
  5 points of `graph.json` `plot_reference` plus the PLANT DATUM POINT (0, 0). `residual_m` is the
  largest residual.
- `true_north_deg`: angle from plant north to true north, clockwise positive, measured on the drawing's
  north arrows. Used to place the sun.
- `objects[]`: one entry per physical item drawn in 3D. `node` is a graph node id, or `null` for site
  items that are not in the graph (pipe rack supports, small buildings). Ids are uppercase
  `<AREA>_<tag or name>` with only `[A-Z0-9_]`.
  - `center` is the footprint centre, `size` = [length along the rotated x axis, width, height], `rotation_deg`
    counterclockwise, `elevation` = z of the object base.
  - `shape` is one of the table below. `params` holds shape options (e.g. `{"cells": 4}` for a cooling
    tower).
  - `label_priority`: 1 = always labelled (main unit of a graph node), 2 = labelled when close, 3 = never.
    Exactly one object per graph node has priority 1.
- `anchors`: for every graph node that has streams, the object and the point where pipes attach.
  Boundary nodes anchor at the battery limit, the air intake, or the site edge.
- `routes[]`: one per graph stream except `power_in`. Orthogonal polylines (segments parallel to x, y or z)
  that rise from the source anchor to a pipe rack level, run along the rack in a lane of their own, and
  drop to the destination anchor. No two routes share a lane on the same rack segment.
  `diameter` in metres (0.15 to 0.9, larger for larger flows).

### Shapes

| shape | what | size meaning | typical height (m) |
|---|---|---|---|
| `vessel_v` | vertical vessel or reactor, elliptical heads, small skirt | [d, d, h] | 6 to 20 |
| `vessel_h` | horizontal drum or storage bullet on two saddles | [length, d, d] | d |
| `column` | tall column with platforms every 6 m and a caged ladder | [d, d, h] | 20 to 30 |
| `coldbox` | tall rectangular cold box with vertical ribs | [sx, sy, h] | 40 to 50 |
| `building` | flat roof building, few windows | [sx, sy, h] | 5 to 15 |
| `reformer` | box furnace with roof penthouse and burner rows on the walls | [sx, sy, h] | 20 to 25 |
| `stack` | tapered chimney, red and white bands near the top | [d, d, h] | 45 to 55 |
| `duct` | rectangular duct (flue gas, convection section), raised | [length, w, h] | box height, uses `elevation` |
| `flare` | slim flare stack on a triangular lattice derrick, tip at the top | [d, d, h] | 45 to 60 |
| `cooling_tower` | row of cells with fan stacks on the roof (`params.cells`) | [sx, sy, h] | 12 to 15 |
| `compressor` | machine train on a skid under an open shelter roof | [sx, sy, h] | 5 to 8 |
| `heat_exchanger` | horizontal shell and tube on two supports | [length, d, d] | d |
| `pump` | small pump and motor on a base | [sx, sy, h] | 1.5 |
| `fired_heater` | vertical cylindrical heater with a short stack | [d, d, h] | 15 to 25 |
| `vaporiser` | bank of tall finned ambient-air vaporiser tubes | [sx, sy, h] | 8 to 10 |
| `structure` | open steel frame with floors (`params.floors`) | [sx, sy, h] | 12 to 18 |
| `generic` | rounded box | [sx, sy, h] | any |

## 3. `data/invista/scenario.json`

```json
{
  "version": 1,
  "meta": {
    "title_fr": "La séparation d'air déclenche",
    "tool": "DWSIM 9.0.5",
    "method": "how DWSIM was used, one paragraph (native dynamic mode, or steady-state maps + Python dynamics)",
    "basis": {"ng_feed_t_h": 0, "h2_total_nm3_h": 0, "nh3_t_d": 0, "reformer_fired_mmbtu_h": 0},
    "assumptions_fr": ["Valeurs de dimensionnement supposées : ...", "..."]
  },
  "time": {"step_s": 10, "duration_s": 2400, "t": [0, 10, 20, "..."]},
  "events": [
    {"t": 300, "id": "asu_trip", "label_fr": "La séparation d'air déclenche"},
    {"t": 330, "id": "backup_start", "label_fr": "Le secours azote démarre"},
    {"t": 360, "id": "flare_open", "label_fr": "L'hydrogène en trop part à la torchère"},
    {"t": 480, "id": "operator_ramp", "label_fr": "On baisse la charge du reformeur"},
    {"t": 1500, "id": "flare_closed", "label_fr": "La torchère s'éteint"}
  ],
  "streams": {
    "<stream id>": {"mass_flow_t_h": [], "design_mass_flow_t_h": 0.0,
                    "temperature_c": [], "pressure_bar": [], "source": "dwsim|scaled|python"}
  },
  "units": {
    "ASU": {"running": []},
    "N2_BACKUP": {"running": []},
    "H2_FLARE": {"flame": []},
    "NH3_FLARE": {"flame": []}
  },
  "gauges": [
    {"id": "n2_to_synthesis", "label_fr": "Azote vers la synthèse", "unit": "t/h", "values": []},
    {"id": "h2_to_flare", "label_fr": "Hydrogène vers la torchère", "unit": "t/h", "values": []},
    {"id": "nh3_production", "label_fr": "Production d'ammoniac", "unit": "t/j", "values": []},
    {"id": "h2_header_pressure", "label_fr": "Pression du réseau H₂", "unit": "bar", "values": []}
  ]
}
```

- Every series has exactly `len(time.t)` values. `t` in seconds, uniform step.
- `streams` covers every stream of `graph.json` except `power_in` (including `n2_backup`, `h2_to_flare`,
  `nh3_to_flare` and `startup_heat`, which are zero most of the time). `temperature_c` and
  `pressure_bar` may be omitted for streams that are only scaled.
- `units.*.running` and `flame` are 0 to 1 (flame = flare flow / its peak in the scenario, 0 when closed).
- The four gauges above are mandatory, with these ids. Others may be added.
- `events` ids above are mandatory; their times come from the simulation.

## 4. Blender scene, GLB and `viewer.json`

`out/web/scene.glb` (Draco, target under 8 MB) is exported from the Blender scene.

- Node names: `eq_<object id>` per layout object (children allowed, the root carries the name),
  `pipe_<stream id>` per route (one mesh), `rack_<id>`, `road_<id>`, `rail_<id>`, `pad_<id>`, `ground`.
  When a site id already starts with its prefix (`rack_main`), use it as is (no `rack_rack_main`).
- Empties: `flame_<node id>` at each flare tip, `fog_<object id>` at each vaporiser bank,
  `plume_<object id>` above each cooling tower cell row, `label_<node id>` where the label of the node sits.
- Materials named `mat_<name>`; pipe materials `fluid_<fluid>` with the base colours of
  `spec/art_direction.md`. Each pipe mesh has its own material instance (named
  `fluid_<fluid>_<stream id>`) so the viewer can tint every stream on its own.
- Pipe UVs: `u` = normalised distance along the route, 0 at the source end and 1 at the destination end;
  `v` goes around the pipe. The viewer uses `u` to make colour fronts travel.

`out/web/viewer.json` (three.js frame, y up):

```json
{
  "version": 1,
  "camera": {"home": {"position": [x, y, z], "target": [x, y, z]},
             "home_phone": {"position": [x, y, z], "target": [x, y, z]}},
  "sun": {"direction": [x, y, z], "elevation_deg": 42, "azimuth_deg": 0},
  "bounds": {"min": [x, y, z], "max": [x, y, z]},
  "nodes": {"<node id>": {"label_fr": "", "description_fr": "", "objects": ["eq_..."], "label_anchor": [x, y, z],
                          "tag": "", "evidence": "labelled|inferred", "label_priority": 1}},
  "streams": {"<stream id>": {"node": "pipe_<stream id>", "fluid": "", "color": "#rrggbb", "from": "", "to": "",
                              "length_m": 0.0, "diameter_m": 0.0}},
  "flames": {"H2_FLARE": [x, y, z], "NH3_FLARE": [x, y, z]},
  "fogs": [[x, y, z]],
  "plumes": [[x, y, z]],
  "credits_fr": ["..."]
}
```

- `sun.direction`: unit vector pointing from the scene toward the sun (y > 0).
- `nodes.*.tag`, `evidence`, `label_priority`: copied from the node's priority 1 object in `layout.json`.
- `streams.*.length_m`: length of the route polyline; `diameter_m`: the rendered pipe diameter.

## 4b. Slowed flow fronts (video and web)

- `scenario.json` streams also carry `phase` (`gas` or `liquid`) and `density_kg_m3` (design point).
- `layout.py` sizes each pipe from its design flow: diameter = sqrt(4 Q / (pi v)), with Q = design mass flow /
  density and v = 20 m/s for gas, 30 m/s for steam, 2 m/s for liquid; clamp 0.1 to 1.2 m. It reads
  `scenario.json` for this.
- Real velocity at time t: v(t) = mass flow(t) / (density x pipe area).
- A colour front travels along the pipe at v(t) / K in simulation time, with **K = 4** everywhere (video
  and web). In the video, where one second shows 60 to 130 simulated seconds, a gas front crosses
  300 m in about one second, a liquid one about ten times slower.
- Start-up fill (video 6 to 10 s): utilities (water, steam, air to IA/PA) are already full; the other
  streams fill in process order with the same rule.
- The web Sources panel says: « Les fronts de couleur sont ralentis 4 fois par rapport à la vitesse réelle
  du fluide calculée par la simulation. »

## 5. Video timeline (sim time to video time)

The video maps simulation time to video time with these keys (linear between keys):

| video (s) | 0 | 6 | 10 | 11.5 | 16 | 21 | 24 | 26 |
|---|---|---|---|---|---|---|---|---|
| sim (s) | 0 | 0 | 240 | 300 | 370 | 1100 | 1600 | 2400 |

(Revised after the real scenario: flare_open = 370 s lands at 16 s, flare_closed = 1490 s at about 23.3 s.)

Before 6 s the plant builds up, at sim time 0.
