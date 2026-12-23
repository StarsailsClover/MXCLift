#!/usr/bin/env python3
"""Prepare roundtrip_case source from a real .mxc via YSMParser.

Pipeline:
  1. Run YSMParser 0.4.1 on samples/mxc/default.mxc
  2. Copy the restored YSM source project to work/cases/roundtrip_case/
  3. Apply an unmistakable visual signature (lime recolor + custom thumbnail)
  4. Set metadata.name, properties.thumbnail and lang overrides so the card shows RoundtripCase

YSM UI card title/tooltip localization reads lang/en_us.json and lang/zh_cn.json
(metadata.name / metadata.tips keys), so those translations are rewritten to
RoundtripCase / the custom tips string as well.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
SRC_MXC = ROOT / "samples" / "mxc" / "default.mxc"
YSMP = ROOT / "work" / "ysmp-build" / "YSMParser" / "YSMParser"
STAGE_IN = ROOT / "work" / "ysmp-roundtrip-tmp" / "in"
STAGE_OUT = ROOT / "work" / "ysmp-roundtrip-tmp" / "out"
CASE_DIR = ROOT / "work" / "cases" / "roundtrip_case"


def run_ysmp() -> None:
    if STAGE_IN.exists():
        shutil.rmtree(STAGE_IN)
    if STAGE_OUT.exists():
        shutil.rmtree(STAGE_OUT)
    STAGE_IN.mkdir(parents=True)
    STAGE_OUT.mkdir(parents=True)
    shutil.copyfile(SRC_MXC, STAGE_IN / SRC_MXC.name)
    subprocess.run(
        [str(YSMP), "-i", str(STAGE_IN), "-o", str(STAGE_OUT)],
        check=True,
    )


def recolor_lime(path: Path) -> None:
    """Map every opaque pixel to a vivid lime ramp while preserving alpha."""
    im = Image.open(path).convert("RGBA")
    out = Image.new("RGBA", im.size)
    src = im.load()
    dst = out.load()
    w, h = im.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = src[x, y]
            if a == 0:
                dst[x, y] = (0, 0, 0, 0)
                continue
            v = max(r, g, b) / 255.0
            dst[x, y] = (
                min(255, int(20 + v * 70)),
                min(255, int(90 + v * 165)),
                min(255, int(10 + v * 45)),
                a,
            )
    out.save(path)


def make_thumbnail(path: Path) -> None:
    size = 256
    im = Image.new("RGBA", (size, size), (18, 38, 16, 255))
    d = ImageDraw.Draw(im)
    for i in range(-size, size, 32):
        d.line((i, 0, i + size, size), fill=(110, 235, 60, 90), width=12)
    d.rectangle((10, 10, size - 11, size - 11), outline=(160, 255, 90, 255), width=6)
    font = None
    for candidate in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
    ):
        if Path(candidate).exists():
            font = ImageFont.truetype(candidate, 34)
            break
    if font is None:
        font = ImageFont.load_default()
    d.text((128, 102), "ROUNDTRIP", anchor="mm", font=font, fill=(245, 255, 230, 255))
    d.text((128, 150), "YSMParser -> mxc", anchor="mm", font=ImageFont.load_default(), fill=(205, 255, 170, 255))
    im.save(path)


def main() -> None:
    if not SRC_MXC.exists():
        raise SystemExit(f"missing {SRC_MXC}")
    if not YSMP.exists():
        raise SystemExit(f"missing {YSMP}")
    run_ysmp()
    restored = STAGE_OUT / "default"
    if not restored.is_dir():
        raise SystemExit(f"YSMParser output not found: {restored}")
    if CASE_DIR.exists():
        shutil.rmtree(CASE_DIR)
    shutil.copytree(restored, CASE_DIR)

    make_thumbnail(CASE_DIR / "avatar" / "roundtrip.png")
    for tex in ("default.png", "blue.png"):
        recolor_lime(CASE_DIR / "textures" / tex)

    ysm_path = CASE_DIR / "ysm.json"
    data = json.loads(ysm_path.read_text(encoding="utf-8"))
    data["metadata"]["name"] = "RoundtripCase"
    tips = "YSMParser 0.4.1 restored project, recolored and repacked via MxcCompile"
    data["metadata"]["tips"] = tips
    data["properties"]["thumbnail"] = "avatar/roundtrip.png"
    ysm_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Rewrite the restored translations too, otherwise the in-game card title and
    # tooltip still show Default / Default Model even though manifest metadata says RoundtripCase.
    for lang_name in ("en_us.json", "zh_cn.json"):
        lang_path = CASE_DIR / "lang" / lang_name
        lang = json.loads(lang_path.read_text(encoding="utf-8"))
        lang["metadata.name"] = "RoundtripCase"
        lang["metadata.tips"] = tips
        lang_path.write_text(json.dumps(lang, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"prepared {CASE_DIR}")


if __name__ == "__main__":
    main()