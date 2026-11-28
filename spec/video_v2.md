# Video v2: follow the pipes, flare close-up

Same plant, same daylight art direction (`art_direction.md`), same scenario (`data/invista/scenario.json`).
v1 shows the plant mostly from afar. v2 keeps a few wide views but spends most of its time **low and close,
tracking the colour fronts along the pipes**, and has **one close-up on the H2 flare tip with its flame**.

v1 must stay reproducible bit for bit: everything below is selected by `GP3D_CUT=v2` (default `v1`).

## 1. Cut selection

- `common.py` reads `os.environ.get("GP3D_CUT", "v1")` once and exposes `CUT`, `DURATION_S`, `N_FRAMES`,
  `TIMELINE_VIDEO`, `TIMELINE_SIM`, `START_FILL` (`"order"` for v1, `"cascade"` for v2), and the time at
  which normal operation starts (v1: 6.0 s). Remove every hardcoded 6.0 / 24 / 26 / 779 / 780 that means
  "start of normal operation" or "end of video" (`build_scene.py` flame and fog keys, `effects.py`
  `duration_s=26.0`, `render.sh` frame ranges, `compose.py`, `make_stills.py`).
- `story.py`: v1 keeps its captions, label windows, chart times, end card and `camera_keys`; v2 gets its own
  (`camera_keys_v2`, `captions_v2`, ...), chosen from `CUT`.
- `render.sh`: output dir `out/` for v1, `out/v2/` for v2 (blend, labels, raw, comp, stills, video), file names
  `invista-h2-nh3-v2-1080x1350.mp4` and `invista-h2-nh3-v2-master-2160x2700.mp4`. Frame count from
  `N_FRAMES` (ask Python, do not hardcode).
- Check: with `GP3D_CUT` unset, `story.camera_keys`, `captions` and the timeline are unchanged (compare
  with `git stash` or a saved dump).

## 2. Start-up fill: causal cascade (v2 only)

v1 starts each fluid at a fixed offset (`fill_order_start_sim`). v2 fills causally, so that following one
front through the process makes sense:

- Utilities (water, steam, `air_to_iapa`) are full from the start, as in v1.
- Streams leaving a boundary (`IN_*`) start at sim 4 s. Every other stream starts when the first head front
  of a non-utility stream entering its source unit reaches the end of its route (earliest arrival, like
  Dijkstra over the stream graph; loops are fine). A stream whose source never receives anything, or which
  carries no flow, does not fill (same rule as v1 for zero flow).
- Front speed rule unchanged (contract 4b: real velocity / K, K = 4, sim time).
- Put the front integration in a pure Python module (`fronts.py`: no bpy, no mathutils) returning, per
  stream, the head and tail keys in sim seconds and metres. `pipes.py` uses it for the shader keys;
  `story.py` uses it for the camera, so the camera tracks exactly the rendered front. Route length: use
  the same length as the rendered pipe (the filleted sweep); if the fillet needs mathutils, compute the
  filleted polyline length in pure Python, or scale the raw polyline fraction by the length ratio.

## 3. Storyboard v2 (about 36 s, 30 fps, 2160 x 2700 master, 1080 x 1350 delivery)

Times are targets; set the timeline keys from the computed front arrivals. The timeline must be monotone.
During a follow shot, use about 10 to 13 simulated seconds per video second, so gas fronts move at
30 to 70 m per video second on screen. Between follows, time can run fast.

| # | video (s) | sim (s) | shot | caption (French) |
|---|---|---|---|---|
| 1 | 0 to 2.5 | 0 | plan sheet seen from above, as v1 | intro, as v1 |
| 2 | 2.5 to 4.5 | 0 | the plant builds up while the camera dives low toward the natural gas inlet `ng_feed` | (none) |
| 3 | 4.5 to ~12.5 | 4 to ~100 | **follow the gas**: track the leading front along `ng_feed` → `desulf_to_reformer` → `reformed_gas` → `shifted_gas` → `h2_to_syngas_comp` → `nh3_syngas` (ends at NH3_SYNTH). Camera 15 to 35 m above ground, 30 to 60 m from the front, beside the pipe rack, moving with it. The N2 from the ASU is already at the compressor when the H2 arrives (show it if the framing allows) | « Le gaz naturel entre dans le reformeur » then « Il en sort de l’hydrogène » then « Hydrogène + azote → ammoniac » |
| 4 | ~12.5 to ~14.5 | ~100 to 290 | rise to a wide low oblique view, everything flowing | « Marche normale : environ 1 000 t d’ammoniac par jour » |
| 5 | ~14.5 to ~15.3 | 290 to 300 | glide down to the ASU cold box | « La séparation d’air s’arrête » (from the trip) |
| 6 | ~15.3 to ~18.7 | 300 to 334 | **follow the N2 drain**: the grey tail chasing the blue along `n2_to_syngas_comp`, west to east, ending at the syngas compressor (the `n2_backup` line ends there too) | « L’azote se vide » then from 330 s « Le secours prend le relais, à 60 % » |
| 7 | ~18.7 to ~20.3 | 334 to 362 | glide east to the PSA, where `h2_to_flare` starts | (keep the previous caption) |
| 8 | ~20.3 to ~24.1 | 362 to 400 | **follow the red H2 front** along `h2_to_flare` to the flare base. Keep the flare tip out of frame (low camera, pipe and derrick base), so the flame is revealed in shot 9 | « L’hydrogène en trop part à la torchère » |
| 9 | ~24.1 to ~25.3 | 400 to 420 | tilt and crane up the derrick to the tip | (same) |
| 10 | ~25.3 to ~30.3 | 420 to ~800 | **flare close-up**: camera 20 to 35 m from the tip, at or slightly below tip height, slow orbit of 20 to 30 degrees, sky behind, the plant small below. Flame fills a good part of the frame | « Jusqu’à 4 tonnes d’hydrogène par heure » |
| 11 | ~30.3 to ~34.3 | ~800 to 1600 | pull back to a wide view, the flame shrinks and goes out (1490 s) | « On baisse le reformeur : la torchère s’éteint au bout de 19 minutes » |
| 12 | ~34.3 to ~36.3 | 1600 to 2400 | end card over the wide view, as v1 | end lines, as v1 |

Camera rules for the follow shots:
- The front sits in the central third, with lead room: more space ahead of the front than behind it.
- Smooth: no jerk at segment changes (the chain turns at units; anticipate the turns, ease the target).
  Use a smoothed target (for example a moving average of the front position over ~0.5 video s) and
  limit the angular speed of the camera.
- Never inside or through equipment: check clearance against the layout bounding boxes (object `center`,
  `size`, `elevation`) along the whole path, minimum 4 m.
- Low shots show some sky in the upper part of the frame, as v1.

Labels (at most 4 at a time, only nodes in frame): shot 3 DESULF, REFORMER, CO_SHIFT, PSA, SYNGAS_COMP,
NH3_SYNTH (the ones near the front); shots 5 to 7 ASU, N2_BACKUP, SYNGAS_COMP; shot 8 PSA, H2_FLARE;
no label in the close-up; shot 11 H2_FLARE, REFORMER, ASU.

Gauge chart (as v1, same gauges, clock in min and s): from shot 4 to the end of shot 11. It must not
cover the flame in the close-up: move or shrink it there if needed.

## 4. Flare close-up quality

The flare is seen from 20 to 35 m, so it needs detail that v1 did not need:
- Flare tip: a short tip cylinder with a windshield ring, 3 pilot tubes with tiny pilot flames, the top
  platform with handrail, ladder up the derrick, the red and white lattice as now.
- Hydrogen flame (art direction: pale yellow white core, faint blue edges, semi transparent, no smoke,
  no orange oil flame): two layers (inner core and outer envelope), bent slightly downwind (wind toward
  plant north east, 10 to 20 degrees), slow organic flicker in shape and alpha, warm point light on the tip.
  Length from the `flame` series as now (12 m at level 1). It must read as a flame from 25 m, not as a
  blob or a cone: check stills at several flame levels (1.0, 0.5, 0.2).
- Keep it calm and realistic, nothing sensational.

## 5. Checks before the full render

- Stills (composed, with captions) at about 2, 4, 6, 8, 10, 12, 13.5, 15, 16.5, 18, 19.5, 21, 23, 24.7, 26,
  28, 30, 32, 33.5, 35.5 s; plus a contact sheet. In each follow still the front must be visible and in
  the central third; nothing must cut through equipment.
- A low resolution flipbook of the whole camera path (for example 540 x 675, Eevee low samples, every
  3rd frame) to check smoothness and front tracking before the full render.
- Full render, compose, both mp4, a frame sheet (one frame per second), poster (1200 x 628) and thumbnail
  (1080 x 1350) from the flare close-up.

## 6. As built (implementation notes)

Files: `blender/fronts.py` (fronts and cascade, pure Python), `blender/story_v2.py` and `blender/camera_path.py`
(camera, pure Python), `blender/check_camera.py` (numerical checks: `GP3D_CUT=v2 python3 blender/check_camera.py`),
`blender/effects.py` (`add_flame_v2`), `blender/shapes.py` (`shape_flare_v2`), `blender/make_poster.py`,
`blender/render.sh` (`GP3D_CUT=v2 blender/render.sh stills|flipbook|full`, output in `out/v2/`).
`GP3D_CUT` unset gives the v1 scene again: camera keys, captions, label windows and timeline are identical to the
published version, the pipe keys differ by less than 1e-4 m (the route length is now computed in double precision
by `fronts.py` instead of float32 by mathutils), labels.json is identical.

Timeline v2 (video s to sim s): 0 to 0, 4.5 to 4, 12.5 to 102, 14.5 to 290, 15.3 to 302.7, 18.7 to 335, 20.3 to 359,
24.1 to 399, 25.3 to 420, 30.3 to 800, 34.3 to 1600, 36.3 to 2400 (36.3 s, 1089 frames).

Choices that go beyond the text above:

- Cascade: fuel and start-up streams (`role` fuel or startup) never trigger a fill, so that burner gas arriving in
  the reformer does not start the syngas before the feed gas gets there. A unit that mixes several feeds (the
  syngas compressor gets N2 and H2) is ready when all of them have arrived, except for feeds that come from its own
  recycle loop. Result (sim seconds): ng_feed 4 to 28, desulf_to_reformer 28 to 38, reformed_gas 38 to 54,
  shifted_gas 54 to 70, h2_to_syngas_comp 70 to 94, nh3_syngas 94 to 102.
- Drain: in v2 the colour of the lines of a unit that stops (ASU: `running` under 0.98) starts to drain at that
  moment, not when the flow has fallen to 3 % (55 s later, as in v1). The N2 tail leaves the ASU at 302.7 s and
  reaches the compressor at 335 s, so shot 6 can follow it. The H2 front on h2_to_flare runs from 360.9 to 398.9 s.
- Front highlight: a soft emission band (peak 3.5, half width 3.2 m) at the visible edge of every head front (v2
  only). Pipes: minimum rendered diameter 0.6 m, 0.9 m for the streams the camera follows (v2 only). No particles,
  nothing runs along the pipes.
- Camera: the position rides a heavily smoothed copy of the front path, the aim point a lightly smoothed copy plus a
  lead along the heading, so the front stays in the central third (2 frames of 241 slightly outside in the gas
  follow). Splines between the follow shots match the end slopes of the neighbouring shots. South side views
  (sun behind the camera), with a steeper pitch while the front passes behind the CO shift structure. The H2
  follow is seen from the south east, the close-up from the south east (lens 65 mm, 20 to 22 m from the tip).
- Flare (v2 only): derrick lattice up to 6 m under the tip, caged ladder, two platforms with handrail, windshield
  ring, 3 pilot tubes with pilot flames. Flame: two layers of three crossed sheets whose silhouette is displaced by
  an upward scrolling noise (pale yellow white core, faint blue edge, no smoke), leaning 8 to 14 degrees toward the
  north east, warm halo and warm light. `GP3D_FLAME_LEVEL=0.5` at build time forces a constant H2 flame level
  (used to check the flame at levels 1.0, 0.5 and 0.2).
- In the close-up the plant is not in the frame: with a lens that fills the portrait frame with the flame, the
  plant lies 55 m below the camera and under the lower edge. The wide shots before and after show it.
