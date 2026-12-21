#!/usr/bin/env python3
"""Cube-level fidelity of YSMParser reconstruction (origin/size/rotation) vs original source."""
from __future__ import annotations

import json
from pathlib import Path

CASES = [
    ("default", "work/models/assets/ysm/builtin/default"),
    ("wine_fox_01_taisho_maid", "work/models/assets/ysm/builtin/wine_fox/01_taisho_maid"),
    ("wine_fox_07_jk", "work/models/assets/ysm/builtin/wine_fox/07_jk"),
    ("wine_fox_22_elf", "work/models/assets/ysm/builtin/wine_fox/22_elf"),
]


def main():
    for name, src in CASES:
        for geom in ("main", "arm"):
            sp = Path(src) / "models" / f"{geom}.json"
            rp = Path("work/ysmp-out") / name / "models" / f"{geom}.json"
            if not sp.exists() or not rp.exists():
                continue
            s = json.loads(sp.read_text(encoding="utf-8"))["minecraft:geometry"][0]["bones"]
            r = json.loads(rp.read_text(encoding="utf-8"))["minecraft:geometry"][0]["bones"]
            rb = {b["name"]: b for b in r}
            tot = 0
            origin_ok = size_ok = rot_ok = all_ok = 0
            maxod = maxsd = maxrd = 0.0
            for sb in s:
                cubes_s = sb.get("cubes", [])
                tgt = rb.get(sb["name"], {})
                cubes_r = tgt.get("cubes", [])
                if not cubes_s:
                    continue
                # YSM merges cubes from children into bones differently: match by nearest origin? simple: if counts equal pair in order
                for i, cs in enumerate(cubes_s):
                    if i >= len(cubes_r):
                        tot += 1
                        continue
                    cr = cubes_r[i]
                    tot += 1
                    so = [float(x) for x in cs.get("origin", [0, 0, 0])]
                    ro = [float(x) for x in cr.get("origin", [0, 0, 0])]
                    od = max(abs(a - b) for a, b in zip(so, ro))
                    ss = [float(x) for x in cs.get("size", [0, 0, 0])]
                    rs = [float(x) for x in cr.get("size", [0, 0, 0])]
                    sd = max(abs(a - b) for a, b in zip(ss, rs))
                    sr = [float(x) for x in (cs.get("rotation") or [0, 0, 0])]
                    rr = [float(x) for x in (cr.get("rotation") or [0, 0, 0])]
                    rd = max(abs(((a - b + 180) % 360) - 180) for a, b in zip(sr, rr))
                    maxod = max(maxod, od); maxsd = max(maxsd, sd); maxrd = max(maxrd, rd)
                    if od <= 0.05:
                        origin_ok += 1
                    if sd <= 0.05:
                        size_ok += 1
                    if rd <= 1.0:
                        rot_ok += 1
                    if od <= 0.05 and sd <= 0.05 and rd <= 1.0:
                        all_ok += 1
            print(f"{name}/{geom}: cubes={tot} origin<=.05 {origin_ok} size<=.05 {size_ok} rot<=1deg {rot_ok} all {all_ok} | max originΔ {maxod:.2f} sizeΔ {maxsd:.2f} rotΔ {maxrd:.1f}deg")


if __name__ == "__main__":
    main()