#!/bin/bash
# Pipeline: build scene, project labels, render frames (Eevee), compose text, assemble videos.
#
#   blender/render.sh stills [times]      control stills -> out/stills/ (v2: out/v2/stills/, with a contact sheet)
#   blender/render.sh flipbook            v2 review: every 3rd frame at 25 % size, low samples -> out/v2/flipbook/
#   blender/render.sh full                all frames, composition, mp4, poster, thumbnail, frame sheet
#   blender/render.sh scene               only build the scene and project the labels
#   blender/render.sh export              GLB + viewer.json -> out/web/
#
# Cut: GP3D_CUT=v1 (default, the published 26 s video, output in out/) or GP3D_CUT=v2 (follow the fronts and the
# flare close-up, output in out/v2/). The frame count comes from blender/common.py (N_FRAMES).
# Inputs (override by environment): LAYOUT, GRAPH, SCENARIO, PLAN.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BLENDER="${BLENDER:-$HOME/opt/blender-5.2.5-linux-x64/blender}"
LAYOUT="${LAYOUT:-$ROOT/data/invista/layout.json}"
GRAPH="${GRAPH:-$ROOT/data/invista/graph.json}"
SCENARIO="${SCENARIO:-$ROOT/data/invista/scenario.json}"
PLAN="${PLAN:-}"
export GP3D_CUT="${GP3D_CUT:-v1}"
OUT="$ROOT/out"
NAME="invista-h2-nh3"
POSTER_T=17
STILLS_DEFAULT="1,4,8,12,14,18,22,25"
if [ "$GP3D_CUT" = "v2" ]; then
  OUT="$ROOT/out/v2"
  NAME="invista-h2-nh3-v2"
  POSTER_T=30
  STILLS_DEFAULT="2,4,6,8,8.5,9,9.5,10,12,13.3,15,16.5,17.7,18.5,19.5,20.5,22,23.8,25.5,27,28.9,30,31.5,33,34.6,36,37.9"
fi
NFR="$(python3 -c "import sys; sys.path.insert(0, '$ROOT/blender'); import common; print(common.N_FRAMES)")"
LAST=$((NFR - 1))
JOBS="${JOBS:-$(nproc)}"
mkdir -p "$OUT"
MODE="${1:-stills}"
TIMES="${2:-$STILLS_DEFAULT}"
PLAN_ARG=()
[ -n "$PLAN" ] && PLAN_ARG=(--plan "$PLAN")

build() {
  "$BLENDER" -b -P "$ROOT/blender/build_scene.py" -- --layout "$LAYOUT" --graph "$GRAPH" --scenario "$SCENARIO" \
      "${PLAN_ARG[@]}" --out "$OUT/invista.blend" 2>&1 | grep -E "build_scene|Error|Traceback|File \"" || true
  "$BLENDER" -b "$OUT/invista.blend" -P "$ROOT/blender/project_labels.py" -- --out "$OUT/labels.json" 2>&1 \
      | grep -E "project_labels|Error|Traceback" || true
}

case "$MODE" in
  scene) build ;;
  export)
    "$BLENDER" -b "$OUT/invista.blend" -P "$ROOT/blender/export_glb.py" -- --layout "$LAYOUT" --graph "$GRAPH" \
        --out-dir "$OUT/web" 2>&1 | grep -E "export_glb|Error|Traceback" ;;
  stills)
    build
    rm -rf "$OUT/raw_stills" "$OUT/stills"; mkdir -p "$OUT/raw_stills" "$OUT/stills"
    "$BLENDER" -b "$OUT/invista.blend" -P "$ROOT/blender/render_frames.py" -- --out "$OUT/raw_stills" --times "$TIMES" 2>&1 \
        | grep -E "render_frames|Error|Traceback"
    python3 "$ROOT/blender/compose.py" --raw "$OUT/raw_stills" --out "$OUT/stills" --layout "$LAYOUT" \
        --scenario "$SCENARIO" --labels "$OUT/labels.json" --times "$TIMES" --jobs "$JOBS"
    [ "$GP3D_CUT" = "v2" ] && python3 "$ROOT/blender/make_contact.py" "$OUT/stills" "$TIMES"
    true
    ;;
  flipbook)
    build
    rm -rf "$OUT/flipbook"; mkdir -p "$OUT/flipbook"
    "$BLENDER" -b "$OUT/invista.blend" -P "$ROOT/blender/render_frames.py" -- --out "$OUT/flipbook" --range 0 "$LAST" \
        --step 3 --percent 25 --samples 4 2>&1 | grep -E "render_frames\] ([0-9]+ frames|frame [0-9]*[05]0 )|Error|Traceback"
    python3 "$ROOT/blender/make_contact.py" --flipbook "$OUT/flipbook"
    ;;
  full)
    build
    mkdir -p "$OUT/raw" "$OUT/comp" "$OUT/video"
    "$BLENDER" -b "$OUT/invista.blend" -P "$ROOT/blender/render_frames.py" -- --out "$OUT/raw" --range 0 "$LAST" \
        --skip-existing 2>&1 | grep -E "render_frames\] (frame (0|[0-9]*00) |[0-9]+ frames)|Error|Traceback" || true  # grep finds nothing when every frame already exists
    python3 "$ROOT/blender/compose.py" --raw "$OUT/raw" --out "$OUT/comp" --layout "$LAYOUT" --scenario "$SCENARIO" \
        --labels "$OUT/labels.json" --frames 0 "$LAST" --jobs "$JOBS"
    COMMON=(-hide_banner -loglevel error -y -framerate 30 -i "$OUT/comp/comp_%04d.png" -frames:v "$NFR"
            -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -color_range tv -colorspace bt709
            -color_primaries bt709 -color_trc bt709 -movflags +faststart)
    ffmpeg "${COMMON[@]}" -vf "scale=2160:2700:flags=lanczos:out_range=tv:out_color_matrix=bt709,format=yuv420p" \
        "$OUT/video/$NAME-master-2160x2700.mp4"
    ffmpeg "${COMMON[@]}" -vf "scale=1080:1350:flags=lanczos:out_range=tv:out_color_matrix=bt709,format=yuv420p" \
        "$OUT/video/$NAME-1080x1350.mp4"
    POSTER_ARG=()
    if [ "$GP3D_CUT" = "v2" ]; then
      # landscape poster rendered from the flare close-up camera (the portrait frame cannot hold the flame in 1200 x 628)
      "$BLENDER" -b "$OUT/invista.blend" -P "$ROOT/blender/make_poster.py" -- --frame $((POSTER_T * 30)) \
          --out "$OUT/poster_raw.png" 2>&1 | grep -E "make_poster|Error|Traceback"
      POSTER_ARG=(--poster-src "$OUT/poster_raw.png" --sheet)
    fi
    python3 "$ROOT/blender/make_stills.py" --raw "$OUT/raw" --comp "$OUT/comp" --out "$OUT/video" \
        --poster-t "$POSTER_T" --thumb-t "$POSTER_T" "${POSTER_ARG[@]}"
    ;;
  *) echo "usage: render.sh stills|flipbook|full|scene|export"; exit 1 ;;
esac
