"""
Build a clean, optimized, self-contained release archive: dist/HunterxHunter_proj.zip

- Excludes all secrets (.env), PSD sources, dev scripts, JSON duplicates, cache files, and unused fonts.
- Optimizes all 76 WebP manga pages (quality=82, method=6, keeping original if already smaller).
- Compacts pages_manifest.js and audio_manifest.js and strips ?v= query strings for pure file:// support.
- Packages everything under root folder HunterxHunter_proj/ (no _1) and runs a strict security + integrity audit.
"""

import json
import shutil
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PIL import Image

RELEASE_NAME = "HunterxHunter_proj"
DIST_DIR = Path("dist")
STAGE_DIR = DIST_DIR / RELEASE_NAME
ZIP_PATH = DIST_DIR / f"{RELEASE_NAME}.zip"

CORE_FILES = [
    Path("index.html"),
    Path("styles.css"),
    Path("app.js"),
    Path("HunterxHunter_200F_Synopsis_and_Characters.pdf"),
    Path("assets/audio/bgm_200f.mp3"),
    Path("cover_fonts/BarlowSemiCondensed-Medium.ttf"),
    Path("cover_fonts/BarlowSemiCondensed-Bold.ttf"),
    Path("cover_fonts/LICENSE"),
    Path("manga_fonts/Bangers-Regular.ttf"),
    Path("manga_fonts/Bangers-LICENSE.txt"),
]

WEBP_QUALITY = 82
WEBP_METHOD = 6


def optimize_webp(src: Path, dst: Path) -> tuple[int, int]:
    dst.parent.mkdir(parents=True, exist_ok=True)
    orig_size = src.stat().st_size
    with Image.open(src) as im:
        im.save(dst, "WEBP", quality=WEBP_QUALITY, method=WEBP_METHOD)
    new_size = dst.stat().st_size
    if new_size >= orig_size:
        shutil.copy2(src, dst)
        return orig_size, orig_size
    return orig_size, new_size


def build_clean_manifests(stage_dir: Path) -> tuple[set[str], set[str]]:
    pages_data = json.loads(Path("assets/pages_manifest.json").read_text(encoding="utf-8"))
    audio_data = json.loads(Path("assets/audio_manifest.json").read_text(encoding="utf-8"))

    # Collect referenced WebP pages
    referenced_webps: set[str] = set()
    for p in pages_data:
        for key in ("bw", "color"):
            rel = p.get(key)
            if rel:
                referenced_webps.add(rel.replace("\\", "/"))

    # Strip ?v=... query strings from audio URLs for pure static / file:// packaging
    referenced_mp3s: set[str] = set()
    for lines in audio_data.get("pages", {}).values():
        for line in lines:
            if line.get("audio"):
                clean_rel = line["audio"].split("?")[0].replace("\\", "/")
                line["audio"] = clean_rel
                referenced_mp3s.add(clean_rel)

    assets_dir = stage_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    pages_js = "window.MANGA_PAGES=" + json.dumps(pages_data, separators=(",", ":"), ensure_ascii=False) + ";\n"
    audio_js = "window.MANGA_AUDIO=" + json.dumps(audio_data, separators=(",", ":"), ensure_ascii=False) + ";\n"

    (assets_dir / "pages_manifest.js").write_text(pages_js, encoding="utf-8")
    (assets_dir / "audio_manifest.js").write_text(audio_js, encoding="utf-8")

    return referenced_webps, referenced_mp3s


def create_zip(stage_dir: Path, zip_path: Path) -> None:
    if zip_path.exists():
        zip_path.unlink()

    precompressed_exts = {".webp", ".mp3", ".png", ".jpg", ".jpeg", ".woff2"}
    files = sorted(p for p in stage_dir.rglob("*") if p.is_file())

    with zipfile.ZipFile(zip_path, "w") as zf:
        for f in files:
            arcname = f"{RELEASE_NAME}/{f.relative_to(stage_dir).as_posix()}"
            if f.suffix.lower() in precompressed_exts:
                zf.write(f, arcname=arcname, compress_type=zipfile.ZIP_STORED)
            else:
                zf.write(f, arcname=arcname, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def audit_zip(zip_path: Path, expected_webps: set[str], expected_mp3s: set[str]) -> None:
    forbidden_exts = {".psd", ".py", ".env", ".json", ".pyc"}
    forbidden_names = {".env", ".env.example", ".gitignore", ".cache_index.json", "ComicNeue-Bold.ttf"}

    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        names = [i.filename for i in infos]
        name_set = set(names)

        # 1. Verify root folder has no _1 and every entry starts with HunterxHunter_proj/
        for n in names:
            assert n.startswith(f"{RELEASE_NAME}/"), f"Unexpected root path: {n}"
            top = n.split("/", 1)[0]
            assert "_1" not in top, f"Root folder still contains _1: {top}"

        # 2. Verify zero forbidden files or extensions
        for info in infos:
            p = Path(info.filename)
            assert p.name not in forbidden_names, f"Forbidden file leaked into zip: {info.filename}"
            assert p.suffix.lower() not in forbidden_exts, f"Forbidden extension leaked into zip: {info.filename}"
            assert info.file_size > 0, f"Zero-byte file in zip: {info.filename}"

        # 3. Verify zero secret strings in text files
        for info in infos:
            if Path(info.filename).suffix.lower() in {".html", ".css", ".js", ".txt"}:
                content = zf.read(info.filename).decode("utf-8", errors="ignore")
                assert "ELEVENLABS_API_KEY" not in content, f"Secret reference found in {info.filename}"
                assert "sk_" not in content, f"Potential API key leaked in {info.filename}"

        # 4. Verify all referenced WebPs and MP3s exist inside the zip
        for rel in expected_webps:
            full = f"{RELEASE_NAME}/{rel}"
            assert full in name_set, f"Missing WebP in zip: {full}"
        for rel in expected_mp3s:
            full = f"{RELEASE_NAME}/{rel}"
            assert full in name_set, f"Missing MP3 in zip: {full}"

    print(
        f"Audit PASSED: {len(infos)} files verified "
        f"({len(expected_webps)} WebPs, {len(expected_mp3s)} MP3s, 0 secrets, 0 PSDs, 0 dev files)."
    )


def main() -> None:
    if STAGE_DIR.exists():
        shutil.rmtree(STAGE_DIR)
    STAGE_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Copy allowlisted core files & fonts
    for rel in CORE_FILES:
        dst = STAGE_DIR / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(rel, dst)

    # 2. Build compact static manifests & collect exact asset lists
    referenced_webps, referenced_mp3s = build_clean_manifests(STAGE_DIR)

    # 3. Optimize all referenced WebP pages in parallel
    webp_pairs = [(Path(rel), STAGE_DIR / rel) for rel in sorted(referenced_webps)]
    orig_webp_bytes = 0
    opt_webp_bytes = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        for orig_sz, opt_sz in pool.map(lambda pair: optimize_webp(pair[0], pair[1]), webp_pairs):
            orig_webp_bytes += orig_sz
            opt_webp_bytes += opt_sz

    # 4. Copy all referenced MP3 clips
    mp3_bytes = 0
    for rel in sorted(referenced_mp3s):
        src = Path(rel)
        dst = STAGE_DIR / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        mp3_bytes += src.stat().st_size

    # 5. Zip & audit
    create_zip(STAGE_DIR, ZIP_PATH)
    audit_zip(ZIP_PATH, referenced_webps, referenced_mp3s)

    zip_mb = ZIP_PATH.stat().st_size / (1024 * 1024)
    print(
        f"WebP optimization: {orig_webp_bytes/1024/1024:.2f} MB -> {opt_webp_bytes/1024/1024:.2f} MB "
        f"(saved {(orig_webp_bytes - opt_webp_bytes)/1024/1024:.2f} MB)"
    )
    print(f"MP3 audio total:   {mp3_bytes/1024/1024:.2f} MB ({len(referenced_mp3s)} clips)")
    print(f"Release zip ready: {ZIP_PATH.resolve()} ({zip_mb:.2f} MB)")


if __name__ == "__main__":
    main()
