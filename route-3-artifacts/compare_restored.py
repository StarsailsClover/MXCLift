#!/usr/bin/env python3
"""Quantitative comparison: source main.json vs YSMParser-restored main.json (default mxc)."""
import json, math, statistics
from pathlib import Path
ROOT = Path(".")
SRC = ROOT / "work/models/assets/ysm/builtin/default/models/main.json"
RST = ROOT / "route-3-artifacts/out/default/models/main.json"

def load(p):
    m = json.load(open(p)); return m["minecraft:geometry"][0]
s, r = load(SRC), load(RST)
sb = {b["name"]: b for b in s["bones"]}
rb = {b["name"]: b for b in r["bones"]}
print(f"source bones={len(s['bones'])} cubes={sum(len(b.get('cubes') or []) for b in s['bones'])}")
print(f"rest  bones={len(r['bones'])} cubes={sum(len(b.get('cubes') or []) for b in r['bones'])}")

# bone-level pivot/rotation
bp = br = 0; btot = 0
for name, b in sb.items():
    if name not in rb: continue
    btot += 1
    sp, rp = b.get("pivot", [0,0,0]), rb[name].get("pivot", [0,0,0])
    sr, rr = b.get("rotation", [0,0,0]), rb[name].get("rotation", [0,0,0])
    if max(abs(a-c) for a,c in zip(sp,rp)) > 0.06: bp += 1
    if max(abs(a-c) for a,c in zip(sr,rr)) > 0.6: br += 1
print(f"bone pivot mismatches={bp}/{btot}  rotation mismatches={br}/{btot}")

# cube-level
def cubes(b): return b.get("cubes") or []
rows = []
for name, b in sb.items():
    if name not in rb: continue
    sc, rc = cubes(b), cubes(rb[name])
    for i, (cs, cr) in enumerate(zip(sc, rc)):
        rot_src = cs.get("rotation", [0,0,0])
        rotated = any(abs(x) > 0.01 for x in rot_src)
        ds = lambda k: [ (cr.get(k) or [0,0,0])[j] - (cs.get(k) or [0,0,0])[j] for j in range(3)]
        rows.append(dict(bone=name, idx=i, rotated=rotated,
            d_origin=ds("origin"), d_size=ds("size"), d_pivot=ds("pivot"),
            d_rotation=ds("rotation"),
            src_origin=cs.get("origin"), src_size=cs.get("size"),
            src_pivot=cs.get("pivot"), src_rot=rot_src,
            rst_origin=cr.get("origin"), rst_size=cr.get("size"),
            rst_pivot=cr.get("pivot"), rst_rot=cr.get("rotation")))

def stats(key, pred):
    vals = [max(abs(x) for x in row[key]) for row in rows if pred(row)]
    if not vals: return "n=0"
    return f"n={len(vals)} median={statistics.median(vals):.3f} max={max(vals):.3f}"

for label, pred in [("axis-aligned", lambda x: not x["rotated"]),
                    ("rotated", lambda x: x["rotated"]),
                    ("all", lambda x: True)]:
    print(f"[{label}] size Δ: {stats('d_size', pred)}  origin Δ: {stats('d_origin', pred)}  "
          f"pivot Δ: {stats('d_pivot', pred)}  rotation Δ(deg): {stats('d_rotation', pred)}")

# worst pivot mismatches (rotated cubes)
worst = sorted([x for x in rows if x["rotated"]], key=lambda x: -max(abs(v) for v in x["d_pivot"]))[:5]
print("\nworst rotated-cube pivot deltas:")
for w in worst:
    print(f"  {w['bone']}[{w['idx']}] src_pivot={w['src_pivot']} rst_pivot={w['rst_pivot']} "
          f"Δ={[round(v,3) for v in w['d_pivot']]} src_rot={w['src_rot']} rst_rot={w['rst_rot']}")

# rotation recovery: how many source-rotated cubes restored with nonzero rotation
src_rot = [x for x in rows if x["rotated"]]
rec = [x for x in src_rot if any(abs(v) > 0.01 for v in x["rst_rot"])]
print(f"\nsource rotated cubes={len(src_rot)}, restored with nonzero rotation={len(rec)}")
json.dump(rows, open(ROOT/"route-3-artifacts/cube_compare.json","w"), ensure_ascii=False, indent=1)
