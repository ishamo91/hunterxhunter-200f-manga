"""
ElevenLabs Voice-Over Generator for the Hunter x Hunter Interactive Manga.

Usage examples:
  python generate_voiceover.py --dry-run
  python generate_voiceover.py --list-voices
  python generate_voiceover.py --pages 1-3
  python generate_voiceover.py --pages all
  python generate_voiceover.py --pages 1 --force
"""

import argparse
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

API_BASE = "https://api.elevenlabs.io/v1"
SCRIPT_PATH = Path("dialogue_script.json")
VOICES_PATH = Path("voices_config.json")
AUDIO_ROOT = Path("assets") / "audio"
CACHE_PATH = AUDIO_ROOT / ".cache_index.json"
MANIFEST_JSON = Path("assets") / "audio_manifest.json"
MANIFEST_JS = Path("assets") / "audio_manifest.js"


def load_api_key() -> str:
    load_dotenv()
    return (os.environ.get("ELEVENLABS_API_KEY") or os.environ.get("XI_API_KEY") or "").strip()


def load_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as fp:
        return json.load(fp)


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fp:
        json.dump(data, fp, indent=2, ensure_ascii=False)


def parse_page_filter(spec: str, all_page_ids: list[str]) -> list[str]:
    if not spec or spec.lower() == "all":
        return list(all_page_ids)

    selected: set[str] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        m_range = re.fullmatch(r"(\d+)\s*-\s*(\d+)", part)
        if m_range:
            start, end = int(m_range.group(1)), int(m_range.group(2))
            for n in range(start, end + 1):
                selected.add(f"page_{n:02d}")
        elif part.isdigit():
            selected.add(f"page_{int(part):02d}")
        else:
            selected.add(part)

    return [pid for pid in all_page_ids if pid in selected]


def compute_line_hash(voice_id: str, model_id: str, output_format: str, text: str, settings: dict) -> str:
    payload = json.dumps(
        {
            "voice_id": voice_id,
            "model_id": model_id,
            "output_format": output_format,
            "text": text,
            "voice_settings": settings,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def list_account_voices(api_key: str) -> None:
    if not api_key:
        print("Error: ELEVENLABS_API_KEY is not set (add it to .env or your environment).", file=sys.stderr)
        sys.exit(1)

    resp = requests.get(
        f"{API_BASE}/voices",
        headers={"xi-api-key": api_key},
        timeout=30,
    )
    resp.raise_for_status()
    voices = resp.json().get("voices", [])
    print(f"Found {len(voices)} voices in your ElevenLabs account:\n")
    for v in voices:
        labels = v.get("labels") or {}
        desc = ", ".join(f"{k}={val}" for k, val in labels.items() if val)
        print(f"  {v.get('voice_id')}  |  {v.get('name', '?'):<22} |  {desc}")


class QuotaExceededError(RuntimeError):
    pass


def synthesize_line(
    api_key: str,
    voice_id: str,
    model_id: str,
    output_format: str,
    text: str,
    voice_settings: dict,
    previous_text: str | None = None,
    next_text: str | None = None,
    max_retries: int = 4,
) -> bytes:
    url = f"{API_BASE}/text-to-speech/{voice_id}"
    headers = {
        "xi-api-key": api_key,
        "Content-Type": "application/json",
        "Accept": "audio/mpeg",
    }
    body: dict = {
        "text": text,
        "model_id": model_id,
        "voice_settings": voice_settings,
    }
    if not model_id.startswith("eleven_v3"):
        if previous_text:
            body["previous_text"] = previous_text
        if next_text:
            body["next_text"] = next_text

    params = {"output_format": output_format}

    for attempt in range(1, max_retries + 1):
        resp = requests.post(url, headers=headers, params=params, json=body, timeout=60)
        if resp.status_code == 200:
            return resp.content
        if resp.status_code in (429, 500, 502, 503, 504) and attempt < max_retries:
            wait = 2 ** attempt
            print(f"    [retry {attempt}/{max_retries}] HTTP {resp.status_code}, waiting {wait}s...", flush=True)
            time.sleep(wait)
            continue
        detail = resp.text[:400]
        if resp.status_code == 401 and "quota_exceeded" in detail:
            raise QuotaExceededError(f"ElevenLabs quota exceeded: {detail}")
        raise RuntimeError(f"ElevenLabs API error {resp.status_code}: {detail}")

    raise RuntimeError("Unreachable retry exhaustion")


def write_audio_manifests(script: dict, voices_cfg: dict) -> dict:
    characters = voices_cfg.get("characters", {})
    default_pause = voices_cfg.get("default_pause_ms", 320)
    manifest: dict = {
        "characters": {
            k: {
                "displayName": v.get("displayName", k.title()),
                "color": v.get("color", "#f2bc38"),
            }
            for k, v in characters.items()
        },
        "pages": {},
    }

    total_ready = 0
    for page_id, lines in script.items():
        page_entries = []
        for line in lines:
            if line.get("skip"):
                continue
            text = (line.get("text") or "").strip()
            if not text:
                continue
            line_id = line["id"]
            audio_rel = f"assets/audio/{page_id}/{line_id}.mp3"
            audio_path = Path(audio_rel)
            has_audio = audio_path.is_file() and audio_path.stat().st_size > 0
            if has_audio:
                total_ready += 1
            audio_url = f"{audio_rel}?v={int(audio_path.stat().st_mtime)}" if has_audio else None
            page_entries.append(
                {
                    "id": line_id,
                    "panelIndex": line.get("panelIndex"),
                    "speaker": line.get("speaker", "narrator"),
                    "text": text,
                    "bbox": line.get("bbox"),
                    "pauseAfterMs": line.get("pauseAfterMs", default_pause),
                    "audio": audio_url,
                }
            )
        if page_entries:
            manifest["pages"][page_id] = page_entries

    save_json(MANIFEST_JSON, manifest)
    MANIFEST_JS.parent.mkdir(parents=True, exist_ok=True)
    with MANIFEST_JS.open("w", encoding="utf-8") as fp:
        fp.write("window.MANGA_AUDIO = ")
        json.dump(manifest, fp, indent=2, ensure_ascii=False)
        fp.write(";\n")

    print(f"Wrote {MANIFEST_JSON} and {MANIFEST_JS} ({total_ready} audio clips ready).")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate ElevenLabs voice-over for interactive manga.")
    parser.add_argument("--list-voices", action="store_true", help="List voices in your ElevenLabs account.")
    parser.add_argument("--dry-run", action="store_true", help="Validate script & print character counts without API calls.")
    parser.add_argument("--pages", default="all", help="Pages to generate: e.g. '1-3', '1,4,5', 'page_01', or 'all'.")
    parser.add_argument("--force", action="store_true", help="Ignore cache and regenerate selected lines.")
    parser.add_argument("--manifest-only", action="store_true", help="Rebuild audio_manifest.js/.json from existing MP3s.")
    args = parser.parse_args()

    api_key = load_api_key()
    if args.list_voices:
        list_account_voices(api_key)
        return

    if not SCRIPT_PATH.exists():
        print(f"Error: {SCRIPT_PATH} not found. Run `python extract_dialogue.py` first.", file=sys.stderr)
        sys.exit(1)
    if not VOICES_PATH.exists():
        print(f"Error: {VOICES_PATH} not found.", file=sys.stderr)
        sys.exit(1)

    script = load_json(SCRIPT_PATH)
    voices_cfg = load_json(VOICES_PATH)
    characters = voices_cfg.get("characters", {})
    model_id = voices_cfg.get("model_id", "eleven_multilingual_v2")
    output_format = voices_cfg.get("output_format", "mp3_44100_128")

    if args.manifest_only:
        write_audio_manifests(script, voices_cfg)
        return

    all_page_ids = list(script.keys())
    target_pages = parse_page_filter(args.pages, all_page_ids)

    # Validate & compute stats
    speaker_chars: dict[str, int] = {}
    speaker_lines: dict[str, int] = {}
    unknown_speakers: set[str] = set()
    total_lines = 0
    total_chars = 0

    for pid in target_pages:
        for line in script.get(pid, []):
            if line.get("skip"):
                continue
            text = (line.get("text") or "").strip()
            if not text:
                continue
            spk = line.get("speaker", "narrator")
            if spk not in characters:
                unknown_speakers.add(spk)
            speaker_chars[spk] = speaker_chars.get(spk, 0) + len(text)
            speaker_lines[spk] = speaker_lines.get(spk, 0) + 1
            total_lines += 1
            total_chars += len(text)

    print(f"Target pages ({len(target_pages)}): {', '.join(target_pages[:10])}{'...' if len(target_pages) > 10 else ''}")
    print(f"Model: {model_id} | Format: {output_format}")
    print(f"Total voiced lines: {total_lines} | Total characters: {total_chars:,}")
    print("\nBreakdown by speaker:")
    for spk in sorted(speaker_chars, key=lambda k: -speaker_chars[k]):
        vname = characters.get(spk, {}).get("voice_name", "UNKNOWN")
        print(f"  {spk:<14} {speaker_lines[spk]:>4} lines | {speaker_chars[spk]:>6,} chars | {vname}")

    if unknown_speakers:
        print(f"\nERROR: Unknown speakers not in {VOICES_PATH}: {', '.join(sorted(unknown_speakers))}", file=sys.stderr)
        sys.exit(1)

    if args.dry_run:
        write_audio_manifests(script, voices_cfg)
        print("\nDry run complete — no API calls made.")
        return

    if not api_key or api_key == "your_elevenlabs_api_key_here":
        print(
            "\nError: ELEVENLABS_API_KEY is missing. Copy .env.example to .env and add your ElevenLabs API key.",
            file=sys.stderr,
        )
        sys.exit(1)

    cache: dict = load_json(CACHE_PATH) if CACHE_PATH.exists() else {}
    generated = 0
    cached_hits = 0

    for pid in target_pages:
        active_lines = [l for l in script.get(pid, []) if not l.get("skip") and (l.get("text") or "").strip()]
        if not active_lines:
            continue

        page_dir = AUDIO_ROOT / pid
        page_dir.mkdir(parents=True, exist_ok=True)

        for idx, line in enumerate(active_lines):
            line_id = line["id"]
            spk = line.get("speaker", "narrator")
            display_text = line["text"].strip()
            tts_text = (line.get("dub_text") or display_text).strip()
            char_cfg = characters[spk]
            voice_id = char_cfg["voice_id"]
            voice_settings = char_cfg.get("voice_settings", {})

            line_hash = compute_line_hash(voice_id, model_id, output_format, tts_text, voice_settings)
            out_file = page_dir / f"{line_id}.mp3"

            if not args.force and cache.get(line_id) == line_hash and out_file.is_file() and out_file.stat().st_size > 0:
                cached_hits += 1
                continue

            prev_text = None
            if idx > 0 and active_lines[idx - 1].get("speaker") == spk:
                prev_text = active_lines[idx - 1]["text"].strip()
            next_text = None
            if idx + 1 < len(active_lines) and active_lines[idx + 1].get("speaker") == spk:
                next_text = active_lines[idx + 1]["text"].strip()

            print(f"  [{pid}] {line_id} ({spk}): {tts_text[:72]}{'...' if len(tts_text) > 72 else ''}", flush=True)
            try:
                audio_bytes = synthesize_line(
                    api_key=api_key,
                    voice_id=voice_id,
                    model_id=model_id,
                    output_format=output_format,
                    text=tts_text,
                    voice_settings=voice_settings,
                    previous_text=prev_text,
                    next_text=next_text,
                )
            except QuotaExceededError as exc:
                print(f"\nSTOPPED EARLY — {exc}", flush=True)
                print(f"Saved {generated} newly generated clips before hitting quota limit.", flush=True)
                write_audio_manifests(script, voices_cfg)
                return
            out_file.write_bytes(audio_bytes)
            cache[line_id] = line_hash
            save_json(CACHE_PATH, cache)
            generated += 1

    print(f"\nGeneration finished: {generated} generated, {cached_hits} served from cache.")
    write_audio_manifests(script, voices_cfg)


if __name__ == "__main__":
    main()
