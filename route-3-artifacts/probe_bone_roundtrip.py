#!/usr/bin/env python3
"""Compare retained bone pivot/rotate in mxc proto against source JSON (default main)."""
import json, sys, math
from pathlib import Path
ROOT = Path(".")
sys.path.insert(0, str(ROOT / "work"))
import mxc_tool as M

mxc = ROOT / "work/mxc/default/2364a4fa99e93bf11ea63d21e52b0dd07643104ad315f3fc4cbbd84624d1ea97.mxc"
raw = mxc.read_bytes()
c = M.parse_container(raw)
man = M.parse_manifest(M.find_chunk(c, "manifest").data)
rt = next(x for x in man["render_targets"] if x["target_id"] == "player")
blob = M.find_chunk(c, f"blob-{rt['blob_id']}")
md = M.parse_model_data(blob.data)
g = md["geo_models"]["main"]
bones = M.parse_bones(g["raw_bones"])

src = json.load(open(ROOT / "work/models/assets/ysm/builtin/default/models/main.json"))
sg = src["minecraft:geometry"][0]
src_bones = {b["name"]: b for b in sg["bones"]}

def inv_pivot(p):  # proto: (-ox, oy, oz)
    return [-p[0], p[1], p[2]]
def inv_rot(r):   # proto: (-rx rad, -ry rad, rz rad)
    d = 180/math.pi
    return [-r[0]*d, -r[1]*d, r[2]*d]

mism_piv = mism_rot = checked = 0
for b in bones:
    s = src_bones.get(b["name"])
    if not s:
        continue
    checked += 1
    sp = s.get("pivot", [0,0,0])
    if b["pivot"]:
        pp = inv_pivot(b["pivot"])
        if any(abs(a-bb) > 0.06 for a,bb in zip(pp, sp)):
            mism_piv += 1
    sr = s.get("rotation", [0,0,0])
    if b["rotate"]:
        pr = inv_rot(b["rotate"])
        if any(abs(a-bb) > 0.6 for a,bb in zip(pr, sr)):
            mism_rot += 1

print(f"checked bones={checked} pivot_mismatch={mism_piv} rotation_mismatch={mism_rot}")
# show one non-zero rotation bone side by side
for b in bones:
    s = src_bones.get(b["name"])
    if s and s.get("rotation") and b["rotate"]:
        print("example bone:", b["name"])
        print("  source pivot:", s.get("pivot"), " rotation:", s.get("rotation"))
        print("  proto  pivot:", [round(x,4) for x in b["pivot"]],
              " rotate(rad):", [round(x,4) for x in b["rotate"]])
        print("  invert pivot:", [round(x,3) for x in inv_pivot(b["pivot"])],
              " invert rot(deg):", [round(x,3) for x in inv_rot(b["rotate"])])
        break

# rotated-cube evidence: count non-axis-aligned normals across all cubes in player/main
def decode(blob):
    out=[]
    for cb in M.pb_all(M.pb_fields(blob),1):
        f=M.pb_fields(cb)
        nrm=M.pb_packed_f32(M.pb_first(f,6)) if M.pb_first(f,6) else []
        out.append(nrm)
    return out
cubes = decode(g["_cubes_blob"])
nonaxis = 0
for nrm in cubes:
    for i in range(0, len(nrm), 3):
        n=[round(nrm[i],3),round(nrm[i+1],3),round(nrm[i+2],3)]
        ax = sorted(abs(x) for x in n)
        if ax[0] > 0.05 or ax[1] > 0.05:
            nonaxis += 1
print(f"cubes={len(cubes)} faces with non-axis-aligned normal={nonaxis}")
