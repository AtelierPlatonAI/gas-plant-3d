# Art direction (video and web viewer)

Goal: a beautiful daylight model of a real hydrogen / ammonia plant, clearly different from the
previous kg-to-3d video (warm sepia studio light, close-ups on paper sheets, brown monochrome pipes).

Here: **outdoor, full daylight, aerial views, natural colours**. Think of a premium architectural
model photographed in the sun: crisp sun shadows, clear blue sky, clean industrial paint, colour coded
pipes. Calm, precise, no gimmicks.

## Light

- Blender Sky Texture (physical sky) plus a sun lamp at the same position. Sun elevation 42°, true
  azimuth 135° (late morning, sun from the south east). Convert to the plant frame with
  `layout.json` `frame.true_north_deg`. Sun angle about 1° for slightly soft shadow edges.
- View transform AgX, base look or Medium High Contrast. Whites (vessels) must not clip; check the
  histogram of the stills.
- Ambient occlusion on, so contacts with the ground read well. Light atmospheric haze at the horizon
  only (the far ground fades softly to the sky colour).
- Same sun in the web viewer (`viewer.json` `sun`), soft shadow maps.

## Ground and site

- Process areas: light concrete pads `#CFCBC3`. Roads: asphalt `#4A4C50` with faded edge lines
  `#E8E4D8`. Between pads: warm gravel `#B5AC9C`. Outside the fence: grass `#7E9A55` with a gentle large
  scale variation (no repetitive tiling visible from the air). Rail: ballast `#8A8378`, steel rails.
- The model extent is the process area of the plot plan plus a margin; beyond, the ground continues to
  the horizon in grass with the haze.

## Equipment

| item | colour | notes |
|---|---|---|
| vessels, columns, drums | warm white `#ECE8E1`, roughness 0.45 | elliptical heads, skirts, nozzles optional |
| structural steel, pipe rack | galvanised grey `#8E9399`, metallic 0.6, roughness 0.5 | real beams, not boxes |
| handrails, ladders, cages | safety yellow `#E8B931` | thin, only on columns and structures |
| cold box | pale blue grey `#C9D3DC` | vertical ribs |
| reformer | light grey `#BFC2C4`, burner rows `#6E7276` | roof penthouse |
| stack | concrete grey `#A9A9A6`, top bands red `#C8352E` / white | |
| flare derricks | red `#C8352E` and white lattice | slim stack inside |
| cooling tower | grey green `#9FA8A3`, dark fan stacks `#3A3F44` | |
| buildings | off-white walls `#E2DED6`, grey roof `#8C8F92` | few windows |
| compressors, pumps | machine grey `#6F767D`, motor blue `#2F5D8A` | shelters with light roofs |

Bevels on every box edge (a few cm), so edges catch the sun. No pure black, no pure white.

## Pipes and fluids

Base colours (sRGB), inspired by industrial pipe colour codes:

| fluid | colour |
|---|---|
| air | `#9CCBEA` |
| o2 | `#4DB6B0` |
| n2 | `#2F6BD8` |
| natural_gas | `#D4A12A` |
| fuel_gas | `#B9783A` |
| syngas | `#D9967A` |
| h2 | `#D8382E` |
| nh3_syngas | `#C25FB3` |
| nh3 | `#8A4FD0` |
| steam | `#C9CDD2` |
| water | `#4FA36A` |

- Main story fluids: n2 (blue), h2 (red), nh3 (violet), natural gas (ochre).
- A pipe that carries no flow is painted neutral light grey `#B9BCBF`. A flowing pipe takes its fluid
  colour, with a soft emission proportional to the flow (0 to 0.5): the more flow, the more vivid.
- Changes travel: when a stream starts, its colour fills the pipe from the source to the destination
  (front speed about 25 m per video second); when it stops, the colour drains the same way.
- **No dots, dashes or particles running along the pipes.** The flow is read from colour fill and
  intensity only.

## Effects driven by the simulation

- H2 flare: pale yellow white flame with faint blue edges, semi transparent (a hydrogen flame is
  discreet in daylight: no big orange oil flame, no black smoke), length up to about 12 m at full flow,
  slow organic flicker, warm point light. NH3 flare: pilot only.
- Backup vaporisers: white condensation fog drifting low around the finned tubes, amount proportional
  to `n2_backup` flow. This is what real ambient vaporisers do in humid air.
- Cooling tower: a constant soft white plume drifting with the wind (wind toward plant north east).
- ASU: when it trips, its streams drain; its label shows a red dot and « à l'arrêt ».
- Nothing semi transparent stays on screen after it should be gone: fades reach 0.

## Text (video)

All text is composited in 2D after rendering, at master resolution, never rendered in 3D:
crisp, no blur, no perspective. Fonts: `assets/fonts/Inter-SemiBold.ttf`, `Inter-Medium.ttf`,
`IBMPlexMono-Medium.ttf`.

- Labels: white cards (opacity 0.92, radius 14 px at 1080 px width), text `#1E2328`, a thin leader
  line to the anchor projected from the 3D empty `label_<node>`. Cards sit above their object and never
  cover it or another card. At most 4 labels at a time.
- Captions: one line at a time, French, top of the frame, Inter SemiBold, on a soft white card.
- Chart card (from 10 s): bottom of the frame, three rows (`n2_to_synthesis` blue, `h2_to_flare` red,
  `nh3_production` violet), each a sparkline of the whole scenario with a moving playhead and the
  current value in IBM Plex Mono, plus the simulated clock « t = 12 min ».
- French typography: non-breaking space before « : », decimal comma (17,3 t/h).

## Video storyboard (1080 x 1350, 30 fps, 26 s)

| video time | picture | caption |
|---|---|---|
| 0 to 2.5 s | top view of the scanned plot plan lying on the ground (paper, crisp), slow push in | « Un vrai plan d'usine : hydrogène et ammoniac, Texas » (small line: « Plan Uhde 2013, dossier public de l'EPA ») |
| 2.5 to 6 s | the paper dissolves into the site (a soft wipe), equipment rises from its footprint area by area, pipes draw along the rack; the camera tilts to an oblique aerial view | none |
| 6 to 10 s | normal operation: fluids fill their pipes in process order (air, N2, natural gas, syngas, H2, NH3); labels of the main units appear | « Marche normale : azote + hydrogène → ammoniac » |
| 10 to 11.5 s | the camera glides toward the ASU and its vaporisers | « La séparation d'air s'arrête » (at the trip) |
| 11.5 to 16 s | N2 drains, the vaporisers fog, backup N2 fills the pipe again; the camera follows the N2 line along the rack | « Le secours azote prend le relais » |
| 16 to 21 s | the H2 flare lights; framing with the flare and the plant | « L'hydrogène en trop part à la torchère » |
| 21 to 24 s | reformer load goes down, the flare shrinks and goes out | « On baisse le reformeur : la torchère s'éteint » |
| 24 to 26 s | wide pull back, end card | « Simulation DWSIM sur un plan public · valeurs plausibles, pas l'usine réelle » and « atelier-platon.ai » |

Simulation time follows `spec/contracts.md` section 5. Caption times follow the scenario events.

## Camera

Smooth eased moves only (no shake, no sudden cuts except at most one). Focal length 35 to 60 mm,
pitch 30° to 55° for aerial shots, never under 15°. Very light depth of field at most. The 4:5 frame
keeps the subject in the upper two thirds: the bottom fifth hosts the chart card from 10 s.

## Rendering and quality

- Master 2160 x 2700, downscaled with lanczos to 1080 x 1350, H.264 yuv420p TV range, CRF 18.
- Eevee (the GPU has only about 1 GB free because a vLLM server uses the rest). Measure the time per
  frame on a few frames before the full render, and say it.
- Before the full render, render stills at 1, 4, 8, 12, 14, 18, 22 and 25 s and review them as a
  demanding art director: aliasing, flicker sources, floating objects, interpenetrations, unreadable
  text, anything cheap. The coordinator reviews these stills before the full render.

## Web viewer

Same palette, same sun, same pipe colours. White UI cards like the video. Phone first: big touch
targets, pinch and drag, a « vue d'ensemble » button, a play button for the scenario with a timeline
showing the events, and the same three-row chart. Labels as HTML (CSS2D), never covering each other.
French UI.
