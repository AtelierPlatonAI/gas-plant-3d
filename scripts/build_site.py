#!/usr/bin/env python3
"""Assemble docs/ (GitHub Pages) from web/ and the exported scene, scenario and layout.

    python3 scripts/build_site.py            # real data: out/web/*, data/invista/scenario.json, layout.json
    python3 scripts/build_site.py --stub     # stub data: scenario.stub.json, layout.stub.json

Inputs
    web/index.html, web/viewer.js, web/viewer.css
    out/web/scene.glb, out/web/viewer.json            (Blender export, contract section 4)
    data/invista/scenario.json (or the stub)           (contract section 3)
    data/invista/layout.json (or the stub)             (only to write layout_meta.json: label priority and evidence per node)
    out/video/poster-1200x628.jpg, else out/web_shots/poster_capture.png

Output: docs/ with index.html (title, description, og:image and og:url filled), viewer.js, viewer.css, scene.glb,
viewer.json, scenario.json, layout_meta.json, poster.jpg, fonts/, .nojekyll
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE_URL = "https://atelierplatonai.github.io/gas-plant-3d/"
FONTS = ["Inter-Medium.ttf", "Inter-SemiBold.ttf", "IBMPlexMono-Medium.ttf", "Inter-LICENSE.txt", "IBMPlexMono-LICENSE.txt"]
POSTER_VIDEO = ROOT / "out/video/poster-1200x628.jpg"
POSTER_CAPTURE = ROOT / "out/web_shots/poster_capture.png"
GENERATED = ["index.html", "viewer.js", "viewer.css", "scene.glb", "viewer.json", "scenario.json", "layout_meta.json",
             "poster.jpg", "fonts", ".nojekyll"]


def die(message):
    print(f"build_site: {message}", file=sys.stderr)
    sys.exit(1)


def layout_meta(layout):
    """Fallback for viewers of older viewer.json: per node label priority, evidence and tag, and pipe diameters."""
    nodes = {}
    for obj in layout["objects"]:
        node = obj.get("node")
        if not node:
            continue
        entry = nodes.setdefault(node, {"priority": 9, "evidence": None, "tag": None})
        priority = obj.get("label_priority", 3)
        if priority < entry["priority"]:
            entry.update(priority=priority, evidence=obj.get("evidence"), tag=obj.get("tag"))
    routes = {r["stream"]: r["diameter"] for r in layout.get("routes", [])}
    return {"version": 1, "nodes": nodes, "routes": routes}


def make_poster(dest):
    """Write the 1200x628 og:image. Returns True if one was produced."""
    if POSTER_VIDEO.exists():
        shutil.copyfile(POSTER_VIDEO, dest)
        return True
    if POSTER_CAPTURE.exists():
        try:
            from PIL import Image
        except ImportError:
            print("build_site: Pillow missing, cannot convert the capture", file=sys.stderr)
            return False
        img = Image.open(POSTER_CAPTURE).convert("RGB")
        target = 1200 / 628
        w, h = img.size
        if w / h > target:  # too wide: crop the sides
            nw = int(h * target)
            img = img.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
        else:               # too tall: crop top and bottom
            nh = int(w / target)
            img = img.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
        img.resize((1200, 628), Image.LANCZOS).save(dest, quality=88)
        return True
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stub", action="store_true", help="use scenario.stub.json and layout.stub.json")
    ap.add_argument("--scenario", type=Path, help="scenario file (overrides the default)")
    ap.add_argument("--layout", type=Path, help="layout file (overrides the default)")
    ap.add_argument("--out", type=Path, default=ROOT / "docs", help="output directory (default docs/)")
    ap.add_argument("--site-url", default=SITE_URL)
    args = ap.parse_args()

    data = ROOT / "data/invista"
    scenario_path = args.scenario or data / ("scenario.stub.json" if args.stub else "scenario.json")
    layout_path = args.layout or data / ("layout.stub.json" if args.stub else "layout.json")
    glb, viewer_json = ROOT / "out/web/scene.glb", ROOT / "out/web/viewer.json"
    for path in (glb, viewer_json, scenario_path, layout_path, *(ROOT / "web" / n for n in ("index.html", "viewer.js", "viewer.css"))):
        if not path.exists():
            die(f"missing input {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")

    scenario = json.loads(scenario_path.read_text(encoding="utf-8"))
    layout = json.loads(layout_path.read_text(encoding="utf-8"))
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    for name in GENERATED:
        target = out / name
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()

    # Assets
    for name in ("viewer.js", "viewer.css"):
        shutil.copyfile(ROOT / "web" / name, out / name)
    shutil.copyfile(glb, out / "scene.glb")
    shutil.copyfile(viewer_json, out / "viewer.json")
    shutil.copyfile(scenario_path, out / "scenario.json")
    (out / "layout_meta.json").write_text(json.dumps(layout_meta(layout), ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "fonts").mkdir()
    for name in FONTS:
        shutil.copyfile(ROOT / "assets/fonts" / name, out / "fonts" / name)
    (out / ".nojekyll").write_text("", encoding="utf-8")
    has_poster = make_poster(out / "poster.jpg")

    # index.html
    scenario_title = scenario.get("meta", {}).get("title_fr", "Incident simulé : la séparation d'air s'arrête")
    title = f"{scenario_title} · usine hydrogène et ammoniac en 3D"
    description = ("Promenez-vous dans la maquette 3D d'une usine d'hydrogène et d'ammoniac (Texas, plan public de 2013) "
                   "et rejouez une simulation : la séparation d'air s'arrête, l'azote de secours prend le relais, la torchère s'allume.")
    html = (ROOT / "web/index.html").read_text(encoding="utf-8")
    lines = []
    for line in html.splitlines():
        if "{{OG_IMAGE}}" in line and not has_poster:
            continue  # no poster: drop og:image and twitter:image rather than point to nothing
        lines.append(line)
    html = "\n".join(lines) + "\n"
    attr = lambda s: s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
    html = (html.replace("{{TITLE}}", attr(title)).replace("{{DESCRIPTION}}", attr(description))
            .replace("{{OG_IMAGE}}", args.site_url + "poster.jpg").replace("{{SITE_URL}}", args.site_url))
    if "{{" in html:
        die("unreplaced placeholder left in index.html")
    (out / "index.html").write_text(html, encoding="utf-8")

    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"docs ready: {out} ({size / 1e6:.2f} MB), scenario={scenario_path.name}, poster={'yes' if has_poster else 'NO'}")
    if not has_poster:
        print("build_site: no poster found (out/video/poster-1200x628.jpg or out/web_shots/poster_capture.png): og:image omitted")


if __name__ == "__main__":
    main()
