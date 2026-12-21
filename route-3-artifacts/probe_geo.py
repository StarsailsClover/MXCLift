#!/usr/bin/env python3
"""Route-3 empirical probe: decode baked GeoModel proto from real .mxc samples.

Reuses the schema-free container/protobuf helpers from work/mxc_tool.py (read-only).
Reports which bone/cube fields survive baking, and compares counts with source JSON.
"""
from __future__ import annotations
import json, math, sys, glob, os
from pathlib import Path

ROOT = Path(".")
sys.path.insert(0, str(ROOT / "work"))
import mxc_tool as M  # noqa: E402

MXC_DIR = ROOT / "work" / "mxc"
SRC_DIR = ROOT / "work" / "models" / "assets" / "ysm" / "builtin"


def decode_cubes(blob: bytes):
    """Cubes { repeated CubeLegacy cubes_legacy = 1 }.
    CubeLegacy { faceCount=1, pos=2(packed f32), pos_indices=3(varint),
                 uv=4(packed f32), uv_indices=5(varint), normal=6(packed f32) }."""
    cubes = []
    for cb in M.pb_all(M.pb_fields(blob), 1):
        f = M.pb_fields(cb)
        face = M.pb_first(f, 1) or 0
        pos = M.pb_packed_f32(M.pb_first(f, 2)) if M.pb_first(f, 2) else []
        pidx = M.pb_packed_varint(M.pb_first(f, 3)) if M.pb_first(f, 3) else []
        uv = M.pb_packed_f32(M.pb_first(f, 4)) if M.pb_first(f, 4) else []
        uvidx = M.pb_packed_varint(M.pb_first(f, 5)) if M.pb_first(f, 5) else []
        nrm = M.pb_packed_f32(M.pb_first(f, 6)) if M.pb_first(f, 6) else []
        cubes.append(dict(face=face, n_pos=len(pos) // 3, n_uv=len(uv) // 2,
                          n_nrm=len(nrm) // 3, n_pidx=len(pidx), n_uvidx=len(uvidx),
                          pos=pos, uv=uv, nrm=nrm))
    return cubes


def load_geo(mxc_path: Path):
    raw = mxc_path.read_bytes()
    c = M.parse_container(raw)
    man = M.parse_manifest(M.find_chunk(c, "manifest").data)
    out = {}
    for rt in man["render_targets"]:
        bid = rt.get("blob_id")
        if not bid:
            continue
        blob = M.find_chunk(c, f"blob-{bid}")
        if blob.encoding != "zstd":
            continue
        md = M.parse_model_data(blob.data)
        for gname, g in md["geo_models"].items():
            bones = M.parse_bones(g["raw_bones"])
            cubes = decode_cubes(g["_cubes_blob"])
            out[f"{rt['target_id']}/{gname}"] = dict(bones=bones, cubes=cubes,
                                                     props=g["properties"])
    return out


def src_stats(rel: str):
    p = SRC_DIR / rel
    if not p.exists():
        return None
    m = json.load(open(p))
    g = m["minecraft:geometry"][0]
    tot = rot = piv = infl = 0
    bone_rot = 0
    for bb in g["bones"]:
        if bb.get("rotation"):
            bone_rot += 1
        for cc in bb.get("cubes") or []:
            tot += 1
            if cc.get("rotation"): rot += 1
            if cc.get("pivot"): piv += 1
            if cc.get("inflate"): infl += 1
    return dict(bones=len(g["bones"]), cubes=tot, cube_rot=rot, cube_piv=piv,
                inflate=infl, bone_rot=bone_rot)


def main():
    report = {}
    for mxc in sorted(MXC_DIR.glob("**/*.mxc")):
        tag = mxc.parent.name
        geo = load_geo(mxc)
        entry = {}
        for gname, g in geo.items():
            n_cubes = len(g["cubes"])
            n_faces = sum(c["face"] for c in g["cubes"])
            n_bones = len(g["bones"])
            # retained bone fields
            retained_pivot = sum(1 for b in g["bones"] if b["pivot"])
            retained_rot = sum(1 for b in g["bones"] if b["rotate"])
            cc = g["cubes"][0] if g["cubes"] else None
            entry[gname] = dict(
                bones=n_bones, cubes=n_cubes, faces=n_faces,
                bones_with_pivot=retained_pivot, bones_with_rotate=retained_rot,
                props=g["props"],
                sample_cube=(None if cc is None else dict(
                    face=cc["face"], n_pos=cc["n_pos"], n_uv=cc["n_uv"],
                    n_nrm=cc["n_nrm"],
                    pos_sample=[round(x, 4) for x in cc["pos"][:6]],
                    uv_sample=[round(x, 4) for x in cc["uv"][:8]],
                    nrm_sample=[round(x, 4) for x in cc["nrm"][:3]])))
        report[tag] = entry
        print(f"== {tag} ({mxc.name})")
        for gname, e in entry.items():
            print(f"  {gname}: bones={e['bones']} cubes={e['cubes']} faces={e['faces']} "
                  f"bonesPivot={e['bones_with_pivot']} bonesRot={e['bones_with_rotate']} "
                  f"props={e['props']}")
            if e["sample_cube"]:
                print(f"    sample cube: {e['sample_cube']}")

    # source JSON cross-checks
    print("\n== source JSON comparison ==")
    for rel in ["default/models/main.json",
                "wine_fox/01_taisho_maid/models/main.json",
                "wine_fox/07_jk/models/main.json",
                "wine_fox/22_elf/models/main.json"]:
        s = src_stats(rel)
        print(f"  {rel}: {s}")

    (ROOT / "route-3-artifacts" / "geo_probe_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2))
    print("\nwritten: route-3-artifacts/geo_probe_report.json")


if __name__ == "__main__":
    main()
