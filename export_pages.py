import glob
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from PIL import Image
from psd_tools import PSDImage

DEFAULT_SRC_DIR = r"d:\uni\storyboarding\HunterxHunter_project"
OUTPUT_DIR = os.path.join("assets", "pages")
TARGET_WIDTH = 1200


def _set_colour_visibility(psd: PSDImage, visible: bool) -> list[dict]:
    panels = []
    for layer in psd:
        if "COLOUR" in layer.name.upper():
            layer.visible = visible
            if hasattr(layer, "__iter__"):
                for sub in layer:
                    sub.visible = visible
                    if sub.bbox and sub.bbox != (0, 0, 0, 0):
                        panels.append({
                            "name": sub.name,
                            "bbox": list(sub.bbox),
                        })
    return panels


def export_page(psd_path: str) -> dict:
    base = os.path.splitext(os.path.basename(psd_path))[0]
    bw_path = os.path.join(OUTPUT_DIR, f"{base}_bw.webp")
    col_path = os.path.join(OUTPUT_DIR, f"{base}_color.webp")

    psd = PSDImage.open(psd_path)
    orig_w, orig_h = psd.size
    target_h = round(orig_h * (TARGET_WIDTH / orig_w))

    # 1. Black & white composite (COLOUR hidden)
    panels = _set_colour_visibility(psd, False)
    bw_img = psd.composite(force=True).convert("RGB")
    bw_img = bw_img.resize((TARGET_WIDTH, target_h), Image.Resampling.LANCZOS)
    bw_img.save(bw_path, "WEBP", quality=88, method=4)

    # 2. Color composite (COLOUR visible)
    _set_colour_visibility(psd, True)
    col_img = psd.composite(force=True).convert("RGB")
    col_img = col_img.resize((TARGET_WIDTH, target_h), Image.Resampling.LANCZOS)
    col_img.save(col_path, "WEBP", quality=88, method=4)

    norm_panels = []
    for p in reversed(panels):
        x1, y1, x2, y2 = p["bbox"]
        norm_panels.append({
            "name": p["name"],
            "x": round(x1 / orig_w, 4),
            "y": round(y1 / orig_h, 4),
            "w": round((x2 - x1) / orig_w, 4),
            "h": round((y2 - y1) / orig_h, 4),
        })

    return {
        "id": base,
        "isCover": False,
        "bw": f"assets/pages/{base}_bw.webp",
        "color": f"assets/pages/{base}_color.webp",
        "width": TARGET_WIDTH,
        "height": target_h,
        "panels": norm_panels,
    }


def export_cover(psd_path: str, label: str) -> dict:
    base = os.path.splitext(os.path.basename(psd_path))[0]
    out_path = os.path.join(OUTPUT_DIR, f"{base}.webp")

    psd = PSDImage.open(psd_path)
    orig_w, orig_h = psd.size
    target_h = round(orig_h * (TARGET_WIDTH / orig_w))

    img = psd.composite().convert("RGB")
    img = img.resize((TARGET_WIDTH, target_h), Image.Resampling.LANCZOS)
    img.save(out_path, "WEBP", quality=90, method=4)

    return {
        "id": base,
        "label": label,
        "isCover": True,
        "bw": f"assets/pages/{base}.webp",
        "color": f"assets/pages/{base}.webp",
        "width": TARGET_WIDTH,
        "height": target_h,
        "panels": [],
    }


def main():
    src_dir = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SRC_DIR
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    psd_files = sorted(glob.glob(os.path.join(src_dir, "page_*.psd")))
    results = {}

    front_cover_path = os.path.join(src_dir, "front_cover.psd")
    back_cover_path = os.path.join(src_dir, "back_cover.psd")

    with ProcessPoolExecutor(max_workers=10) as pool:
        futures = {pool.submit(export_page, f): f for f in psd_files}
        if os.path.exists(front_cover_path):
            futures[pool.submit(export_cover, front_cover_path, "Front Cover")] = front_cover_path
        if os.path.exists(back_cover_path):
            futures[pool.submit(export_cover, back_cover_path, "Back Cover")] = back_cover_path

        for fut in as_completed(futures):
            info = fut.result()
            results[info["id"]] = info
            print(f"Exported {info['id']}", flush=True)

    manifest = []
    if "front_cover" in results:
        manifest.append(results["front_cover"])
    for k in sorted(k for k in results.keys() if k.startswith("page_")):
        manifest.append(results[k])
    if "back_cover" in results:
        manifest.append(results["back_cover"])

    with open(os.path.join("assets", "pages_manifest.json"), "w", encoding="utf-8") as fp:
        json.dump(manifest, fp, indent=2)
    with open(os.path.join("assets", "pages_manifest.js"), "w", encoding="utf-8") as fp:
        fp.write("window.MANGA_PAGES = ")
        json.dump(manifest, fp, indent=2)
        fp.write(";\n")
    print(f"Done! Exported {len(manifest)} items (including covers).")


if __name__ == "__main__":
    main()
