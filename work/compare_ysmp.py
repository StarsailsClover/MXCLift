#!/usr/bin/env python3
"""Compare YSMParser-reconstructed models (from real mxc) with the original source JSON."""
from __future__ import annotations

import json
import math
from pathlib import Path

CASES = [
    ("default", "work/models/assets/ysm/builtin/default"),
    ("wine_fox_01_taisho_maid", "work/models/assets/ysm/builtin/wine_fox/01_taisho_maid"),
    ("wine_fox_07_jk", "work/models/assets/ysm/builtin/wine_fox/07_jk"),
    ("wine_fox_22_elf", "work/models/assets/ysm/builtin/wine_fox/22_elf"),
]


def angdiff(a, b):
    d = (a - b + 180) % 360 - 180
    return abs(d)


def main():
    out = {}
    for name, src in CASES:
        for geom in ("main", "arm"):
            sp = Path(src) / "models" / f"{geom}.json"
            rp = Path("work/ysmp-out") / name / "models" / f"{geom}.json"
            if not sp.exists() or not rp.exists():
                continue
            s = json.loads(sp.read_text(encoding="utf-8"))["minecraft:geometry"][0]
            r = json.loads(rp.read_text(encoding="utf-8"))["minecraft:geometry"][0]
            sb = {b["name"]: b for b in s["bones"]}
            rb = {b["name"]: b for b in r["bones"]}
            common = [n for n in sb if n in rb]
            pivot_ok = rot_ok = 0
            max_pd = 0.0
            max_rd = 0.0
            for n in common:
                a, b = sb[n], rb[n]
                pa = [float(x) for x in (a.get("pivot") or [0, 0, 0])]
                pb = [float(x) for x in (b.get("pivot") or [0, 0, 0])]
                pd = max(abs(x - y) for x, y in zip(pa, pb))
                max_pd = max(max_pd, pd)
                if pd <= 0.02:
                    pivot_ok += 1
                ra = [float(x) for x in (a.get("rotation") or [0, 0, 0])]
                rb_ = [float(x) for x in (b.get("rotation") or [0, 0, 0])]
                rd = max(angdiff(x, y) for x, y in zip(ra, rb_))
                max_rd = max(max_rd, rd)
                if rd <= 0.5:
                    rot_ok += 1
            scubes = sum(len(b.get("cubes", [])) for b in s["bones"])
            rcubes = sum(len(b.get("cubes", [])) for b in r["bones"])
            rec = {
                "src_bones": len(s["bones"]), "rec_bones": len(r["bones"]), "common_names": len(common),
                "pivot_match_0.02": pivot_ok, "rot_match_0.5deg": rot_ok,
                "max_pivot_diff": round(max_pd, 4), "max_rot_diff_deg": round(max_rd, 3),
                "src_cubes": scubes, "rec_cubes": rcubes,
            }
            out[f"{name}/{geom}"] = rec
            print(f"{name}/{geom}: bones {rec['rec_bones']}/{rec['src_bones']} names {len(common)}, pivot ok {pivot_ok}/{len(common)} (maxΔ {max_pd:.3f}), rot ok {rot_ok}/{len(common)} (maxΔ {max_rd:.2f}°), cubes {rcubes}/{scubes}")
    Path("work/out/ysmp_compare.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()