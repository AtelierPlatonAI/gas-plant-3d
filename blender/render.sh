#!/bin/bash
# Pipeline: build scene, project labels, render frames (Eevee), compose text, assemble videos.
#
#   blender/render.sh stills [times]      control stills (default 1,4,8,12,14,18,22,25) -> out/stills/
#   blender/render.sh full                all 780 frames, composition, mp4, poster, thumbnail
#   blender/render.sh scene               only build the scene and project the labels
#   blender/render.sh export              GLB + viewer.json -> out/web/
#
# Inputs (override by environment): LAYOUT, GRAPH, SCENARIO, PLAN.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BLENDER="${BLENDER:-$HOME/opt/blender-5.2.5-linux-x64/blender}"
LAYOUT="${LAYOUT:-$ROOT/data/invista/layout.stub.json}"
GRAPH="${GRAPH:-$ROOT/data/invista/graph.json}"
SCENARIO="${SCENARIO:-$ROOT/data/invista/scenario.stub.json}"
PLAN="${PLAN:-}"
OUT="$ROOT/out"
JOBS="${JOBS:-$(nproc)}"
mkdir -p "$OUT"
MODE="${1:-stills}"
TIMES="${2:-1,4,8,12,14,18,22,25}"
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
    ;;
  full)
    build
    mkdir -p "$OUT/raw" "$OUT/comp" "$OUT/video"
    "$BLENDER" -b "$OUT/invista.blend" -P "$ROOT/blender/render_frames.py" -- --out "$OUT/raw" --range 0 779 \
        --skip-existing 2>&1 | grep -E "render_frames\] (frame (0|[0-9]*00) |[0-9]+ frames)|Error|Traceback"
    python3 "$ROOT/blender/compose.py" --raw "$OUT/raw" --out "$OUT/comp" --layout "$LAYOUT" --scenario "$SCENARIO" \
        --labels "$OUT/labels.json" --frames 0 779 --jobs "$JOBS"
    COMMON=(-hide_banner -loglevel error -y -framerate 30 -i "$OUT/comp/comp_%04d.png" -frames:v 780
            -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -color_range tv -colorspace bt709
            -color_primaries bt709 -color_trc bt709 -movflags +faststart)
    ffmpeg "${COMMON[@]}" -vf "scale=2160:2700:flags=lanczos:out_range=tv:out_color_matrix=bt709,format=yuv420p" \
        "$OUT/video/invista-h2-nh3-master-2160x2700.mp4"
    ffmpeg "${COMMON[@]}" -vf "scale=1080:1350:flags=lanczos:out_range=tv:out_color_matrix=bt709,format=yuv420p" \
        "$OUT/video/invista-h2-nh3-1080x1350.mp4"
    python3 "$ROOT/blender/make_stills.py" --raw "$OUT/raw" --comp "$OUT/comp" --out "$OUT/video"
    ;;
  *) echo "usage: render.sh stills|full|scene|export"; exit 1 ;;
esac
