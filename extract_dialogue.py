"""
Extract editable Photoshop TypeLayers from page_01.psd..page_37.psd into dialogue_script.json.

Uses assets/pages_manifest.json to link each P<n> text layer to its panelIndex and initial speaker.
"""

import glob
import json
import os
import re
from pathlib import Path
from psd_tools import PSDImage

MANIFEST_PATH = Path("assets") / "pages_manifest.json"
OUTPUT_PATH = Path("dialogue_script.json")

PROPER_NOUNS = [
    "Heavens Arena",
    "Shingen-Ryu",
    "Killua",
    "Hisoka",
    "Zushi",
    "Riehlvelt",
    "Sadaso",
    "Gido",
    "Wing",
    "Gon",
    "Nen",
    "Ten",
    "Ren",
    "Zetsu",
    "Hatsu",
    "Gyo",
    "Hunter",
    "Hunters",
    "Mr.",
    "Ms.",
    "200th",
    "100th",
    "150th",
    "190th",
    "200F",
]

# Explicit speaker overrides verified against the manga panels (page_id/line_id -> speaker)
SPEAKER_OVERRIDES = {
    "p01_01": "gon",
    "p01_04": "wing",
    "p01_07": "zushi",
    "p05_01": "killua",
    "p05_04": "killua",
    "p05_05": "killua",
    "p07_02": "killua",
    "p07_05": "killua",
    "p08_01": "gon",
    "p08_02": "killua",
    "p09_02": "hisoka",
    "p09_03": "hisoka",
    "p09_08": "hisoka",
    "p12_01": "wing",
    "p12_02": "wing",
    "p13_03": "receptionist",
    "p13_04": "receptionist",
    "p13_05": "gon",
    "p13_09": "killua",
    "p14_02": "gon",
    "p14_04": "wing",
    "p14_05": "wing",
    "p15_04": "wing",
    "p15_05": "gon",
    "p15_06": "killua",
    "p15_09": "wing",
    "p15_10": "wing",
    "p16_03": "wing",
    "p16_04": "wing",
    "p16_08": "wing",
    "p16_09": "wing",
    "p19_03": "wing",
    "p19_04": "wing",
    "p20_01": "wing",
    "p20_02": "wing",
    "p21_04": "killua",
    "p21_05": "killua",
    "p21_07": "wing",
    "p21_08": "killua",
    "p21_09": "wing",
    "p21_10": "wing",
    "p21_11": "wing",
    "p22_05": "wing",
    "p22_06": "wing",
    "p22_09": "wing",
    "p22_10": "wing",
    "p22_11": "wing",
    "p23_03": "hisoka",
    "p23_04": "hisoka",
    "p23_05": "hisoka",
    "p23_10": "hisoka",
    "p24_01": "wing",
    "p24_02": "wing",
    "p24_06": "gon",
    "p24_07": "gon",
    "p25_06": "wing",
    "p25_07": "wing",
    "p25_08": "wing",
    "p25_09": "wing",
    "p26_05": "wing",
    "p26_06": "hisoka",
    "p26_07": "hisoka",
    "p26_08": "wing",
    "p27_01": "hisoka",
    "p27_02": "hisoka",
    "p27_03": "hisoka",
    "p28_05": "wing",
    "p30_02": "killua",
    "p30_04": "killua",
    "p31_01": "wing",
    "p31_06": "wing",
    "p31_07": "wing",
    "p31_08": "killua",
    "p33_07": "gon",
    "p33_08": "gon",
    "p37_03": "sadaso",
    "p37_04": "gido",
    "p37_05": "riehlvelt",
}


def clean_manga_text(raw: str) -> str:
    text = raw.replace("\r\n", "\n").replace("\r", "\n").strip()
    # Join hyphenated word breaks across lines (e.g. "EXTRA-\nORDINARY!" -> "EXTRAORDINARY!")
    text = re.sub(r"([A-Za-z])-\s*\n\s*([A-Za-z])", r"\1\2", text)
    # Collapse remaining line breaks & spaces
    text = re.sub(r"\s+", " ", text).strip()
    # Fix spaces before punctuation (e.g. "MASTER ?" -> "MASTER?", "THIS ..." -> "THIS...")
    text = re.sub(r"\s+([?!.,;:])", r"\1", text)
    text = re.sub(r"\s+\.\.\.", "...", text)
    # Remove heart/suit symbols that confuse TTS
    text = text.replace("♥", "").replace("♠", "").replace("♣", "").replace("♦", "").strip()
    # Collapse spaced-out dramatic lettering like "H I S O K A!!!?" or "A A R G H..."
    def _collapse_spaced(m: re.Match) -> str:
        return m.group(0).replace(" ", "")
    text = re.sub(r"\b(?:[A-Za-z]\s+){2,}[A-Za-z]\b", _collapse_spaced, text)
    text = re.sub(r"\s+", " ", text)
    return text


def to_natural_case(text: str) -> str:
    """Convert ALL-CAPS manga lettering into natural sentence case for expressive TTS."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return text
    # Only convert if predominantly uppercase
    upper_ratio = sum(1 for c in letters if c.isupper()) / len(letters)
    if upper_ratio < 0.75:
        return text

    lower = text.lower()
    # Capitalize start of string and after sentence-ending punctuation
    chars = list(lower)
    cap_next = True
    for i, ch in enumerate(chars):
        if cap_next and ch.isalpha():
            chars[i] = ch.upper()
            cap_next = False
        elif ch in ".!?":
            cap_next = True
    result = "".join(chars)

    # Restore standalone "I" and contractions (I'm, I've, I'll, I'd)
    result = re.sub(r"\bi('(?:m|ve|ll|d))?\b", lambda m: "I" + (m.group(1) or ""), result)

    # Restore proper nouns
    for noun in PROPER_NOUNS:
        pattern = re.compile(r"\b" + re.escape(noun) + r"\b", re.IGNORECASE)
        result = pattern.sub(noun, result)

    return result


def infer_speaker_from_panel(panel_name: str) -> str:
    low = (panel_name or "").lower()
    if "hisoka" in low:
        return "hisoka"
    if "receptionist" in low:
        return "receptionist"
    if "zushi" in low:
        return "zushi"
    if "wing" in low and "gon" not in low and "killua" not in low:
        return "wing"
    if "gon" in low and "killua" not in low and "wing" not in low:
        return "gon"
    if "killua" in low and "gon" not in low and "wing" not in low:
        return "killua"
    if "gido" in low and "sadaso" not in low:
        return "gido"
    if "sadaso" in low and "gido" not in low:
        return "sadaso"
    if "riehlvelt" in low and "gido" not in low:
        return "riehlvelt"
    if "wing" in low:
        return "wing"
    if "gon" in low:
        return "gon"
    if "killua" in low:
        return "killua"
    return "narrator"


def parse_panel_number(layer_name: str) -> int | None:
    m = re.match(r"^\s*P(\d+)\b", layer_name or "", re.IGNORECASE)
    return int(m.group(1)) if m else None


def find_panel_index(panel_num: int | None, panels: list[dict], cx: float, cy: float) -> int | None:
    if not panels:
        return None
    if panel_num is not None:
        prefix = f"panel {panel_num}"
        for idx, p in enumerate(panels):
            if p.get("name", "").lower().startswith(prefix):
                return idx
        if 1 <= panel_num <= len(panels):
            return panel_num - 1

    # Fallback: center-point hit test
    for idx, p in enumerate(panels):
        if p["x"] <= cx <= p["x"] + p["w"] and p["y"] <= cy <= p["y"] + p["h"]:
            return idx
    return None


def is_sfx_layer(layer_name: str, cleaned_text: str) -> bool:
    name_up = (layer_name or "").upper()
    if "SFX" in name_up:
        return True
    stripped = cleaned_text.strip()
    # Pure page number
    if re.fullmatch(r"\d{1,3}", stripped):
        return True
    # Pure punctuation (e.g. "?", "!", "...") — cannot be spoken naturally
    if not any(ch.isalnum() for ch in stripped):
        return True
    return False


def extract_page_dialogue(psd_path: str, page_meta: dict | None) -> list[dict]:
    psd = PSDImage.open(psd_path)
    orig_w, orig_h = psd.size
    panels = (page_meta or {}).get("panels", [])
    base = Path(psd_path).stem
    page_num_str = base.replace("page_", "")

    raw_items = []
    # Reverse descendants so bottom-to-top PSD stacking order gives P1 -> Pn order
    for order_idx, layer in enumerate(reversed(list(psd.descendants()))):
        if layer.kind != "type" or not layer.is_visible():
            continue
        raw_text = (layer.text or "").strip()
        if not raw_text:
            continue
        bbox = layer.bbox
        if not bbox or bbox == (0, 0, 0, 0):
            continue

        cleaned = clean_manga_text(raw_text)
        if not cleaned:
            continue

        x1, y1, x2, y2 = bbox
        # Add subtle padding around text so bubble highlight frames the bubble nicely
        pad_x = orig_w * 0.012
        pad_y = orig_h * 0.008
        nx1 = max(0.0, (x1 - pad_x) / orig_w)
        ny1 = max(0.0, (y1 - pad_y) / orig_h)
        nx2 = min(1.0, (x2 + pad_x) / orig_w)
        ny2 = min(1.0, (y2 + pad_y) / orig_h)
        cx = (nx1 + nx2) / 2.0
        cy = (ny1 + ny2) / 2.0

        p_num = parse_panel_number(layer.name)
        p_idx = find_panel_index(p_num, panels, cx, cy)
        panel_name = panels[p_idx]["name"] if (p_idx is not None and p_idx < len(panels)) else ""

        skip = is_sfx_layer(layer.name, cleaned)
        spoken_text = cleaned if skip else to_natural_case(cleaned)
        speaker = infer_speaker_from_panel(panel_name) if not skip else "sfx"

        raw_items.append(
            {
                "panelNum": p_num if p_num is not None else 999,
                "orderIdx": order_idx,
                "cx": cx,
                "cy": cy,
                "panelIndex": p_idx,
                "panelName": panel_name,
                "layerName": layer.name,
                "speaker": speaker,
                "text": spoken_text,
                "bbox": {
                    "x": round(nx1, 4),
                    "y": round(ny1, 4),
                    "w": round(nx2 - nx1, 4),
                    "h": round(ny2 - ny1, 4),
                },
                "pauseAfterMs": 320,
                "skip": skip,
            }
        )

    # Sort by panel number, then within a panel keep right-to-left / top-to-bottom (using PSD order as tie-breaker)
    raw_items.sort(key=lambda it: (it["panelNum"], it["orderIdx"]))

    entries = []
    voiced_counter = 0
    sfx_counter = 0
    for it in raw_items:
        if it["skip"]:
            sfx_counter += 1
            line_id = f"p{page_num_str}_sfx_{sfx_counter:02d}"
            speaker = it["speaker"]
        else:
            voiced_counter += 1
            line_id = f"p{page_num_str}_{voiced_counter:02d}"
            speaker = SPEAKER_OVERRIDES.get(line_id, it["speaker"])

        entries.append(
            {
                "id": line_id,
                "panelIndex": it["panelIndex"],
                "panelName": it["panelName"],
                "layerName": it["layerName"],
                "speaker": speaker,
                "text": it["text"],
                "bbox": it["bbox"],
                "pauseAfterMs": it["pauseAfterMs"],
                "skip": it["skip"],
            }
        )

    return entries


def main() -> None:
    manifest_map = {}
    if MANIFEST_PATH.exists():
        with MANIFEST_PATH.open("r", encoding="utf-8") as fp:
            for item in json.load(fp):
                manifest_map[item["id"]] = item

    psd_files = sorted(glob.glob("page_*.psd"))
    script = {}
    total_voiced = 0
    total_sfx = 0
    total_chars = 0

    for psd_path in psd_files:
        page_id = Path(psd_path).stem
        entries = extract_page_dialogue(psd_path, manifest_map.get(page_id))
        script[page_id] = entries
        voiced = [e for e in entries if not e["skip"]]
        sfx = [e for e in entries if e["skip"]]
        total_voiced += len(voiced)
        total_sfx += len(sfx)
        total_chars += sum(len(e["text"]) for e in voiced)
        print(f"{page_id}: {len(voiced)} voiced lines, {len(sfx)} SFX skipped")

    with OUTPUT_PATH.open("w", encoding="utf-8") as fp:
        json.dump(script, fp, indent=2, ensure_ascii=False)

    print(f"\nSaved {OUTPUT_PATH}: {total_voiced} voiced lines ({total_chars:,} chars), {total_sfx} SFX skipped.")


if __name__ == "__main__":
    main()
