#!/usr/bin/env python3
"""YSM 3.0 .mxc "bake -> restore -> reconcile" harness.

One command per model runs the full loop against an official source model directory:
  1. compile   source dir --(official ModelParser.compile via MxcCompile.java)--> .mxc
  2. decode    independent Python container / proto / Semaweave bytecode decoder
  3. restore   OpenYSM YSMParser (locally built) mxc --> Bedrock/Blockbench geometry JSON project
  4. reconcile restored geometry vs original source (bones, cubes, UV, textures)

Usage:
  python3 work/harness/harness.py run --name default --src work/models/assets/ysm/builtin/default \
      --mxc samples/mxc/default.mxc [--ysmp-out work/ysmp-out/default] [--recompile] [--skip-ysmp]
  python3 work/harness/harness.py corpus --corpus work/harness/corpus.json [--out work/harness/out]
  python3 work/harness/harness.py summary --out work/harness/out

All paths are resolved relative to the repository root (two levels above this file).
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "work"
sys.path.insert(0, str(WORK))

import mxc_tool as M  # noqa: E402
import semaw_dec as S  # noqa: E402
import batch_decode as B  # noqa: E402

JDK_JAVA = ROOT / "tools/jdk-21.0.13.1+2/bin/java"
DRIVER_OUT = WORK / "driver/out"
YSM_JAR = ROOT / "samples/ysm-3.0-snap2-forge+mc1.20.1.jar"
LIBS = WORK / "libs"
LIBYSM = WORK / "native/META-INF/native/libysm.so"
YSMP = WORK / "ysmp-build/YSMParser/YSMParser"
HARNESS = WORK / "harness"


def rel(p) -> str:
    try:
        return str(Path(p).resolve().relative_to(ROOT))
    except Exception:
        return str(p)


# --------------------------------------------------------------------------
# 1. compile
# --------------------------------------------------------------------------
def compile_model(src: Path, out_mxc: Path, log_path: Path | None = None) -> dict:
    cp = os.pathsep.join([str(DRIVER_OUT), str(YSM_JAR)] + sorted(str(p) for p in LIBS.glob("*.jar")))
    tmp = Path(tempfile.mkdtemp(prefix="mxc-compile-", dir=str(WORK / "harness")))
    cmd = [str(JDK_JAVA), "-cp", cp, "MxcCompile", str(src), str(tmp), str(LIBYSM)]
    t0 = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True)
    ms = int((time.time() - t0) * 1000)
    out = proc.stdout + proc.stderr
    if log_path:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(out)
    rec = {"ok": False, "ms": ms, "diagnostics": [], "stdout": out[-4000:]}
    if proc.returncode != 0:
        rec["error"] = f"exit {proc.returncode}"
        shutil.rmtree(tmp, ignore_errors=True)
        return rec
    mxcs = sorted(tmp.glob("*.mxc"))
    if not mxcs:
        rec["error"] = "no .mxc produced"
        shutil.rmtree(tmp, ignore_errors=True)
        return rec
    out_mxc.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(mxcs[0], out_mxc)
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line.startswith("modelId="):
            rec["modelId"] = line.split("=", 1)[1]
        elif line.startswith("diagnostics="):
            rec["diagnostic_count"] = int(line.split("=", 1)[1])
        elif line.startswith("diag: "):
            rec["diagnostics"].append(line[6:])
    rec["ok"] = True
    rec["mxc"] = rel(out_mxc)
    rec["size"] = out_mxc.stat().st_size
    rec["sha256"] = sha256_file(out_mxc)
    shutil.rmtree(tmp, ignore_errors=True)
    return rec


def sha256_file(p: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------
# 2. decode
# --------------------------------------------------------------------------
def decode_mxc(mxc: Path) -> dict:
    raw = mxc.read_bytes()
    c = M.parse_container(raw)
    man = M.parse_manifest(M.find_chunk(c, "manifest").data)
    rec = {
        "mxc": rel(mxc), "size": len(raw), "summary": c.get("summary"), "containerId": c["verification"]["containerId"],
        "targets": {}, "programs": 0, "decoded": 0, "failed": 0, "errors": [], "opcodes": {},
        "physics": {}, "user_functions": [], "controllers": {},
    }
    ops = collections.Counter()
    sb = man["common"].get("strings_blob_id", 0)
    user_functions = []
    if sb:
        try:
            sch = M.find_chunk(c, f"blob-{sb}")
            if sch.encoding == "zstd" and sch.data:
                user_functions = M.parse_string_data(sch.data)["user_functions"]
        except Exception as e:  # noqa
            rec["errors"].append(f"strings: {e}")
    for rt in man["render_targets"]:
        tid = rt["target_id"]
        trec = {"kind": rt["kind"], "programs": 0, "decoded": 0, "failed": 0, "errors": [],
                "bones": {}, "anims": 0, "controllers": 0, "physics": None, "user_functions": 0}
        rec["targets"][tid] = trec
        try:
            blob = M.find_chunk(c, f"blob-{rt['blob_id']}")
        except Exception as e:  # noqa
            trec["errors"].append(str(e))
            continue
        if blob.encoding != "zstd":
            continue
        try:
            md = M.parse_model_data(blob.data)
        except Exception as e:  # noqa
            trec["errors"].append(f"model_data: {e}")
            continue
        md["user_functions"] = user_functions
        trec["bones"] = {k: v["bones"] for k, v in md["geo_models"].items()}
        trec["anims"] = len(md["animation_files"])
        trec["controllers"] = len(md["animation_controllers"])
        trec["user_functions"] = len(user_functions)
        if md.get("physics"):
            ph = {}
            for k, v in md["physics"].items():
                ph[k] = {
                    "rigid_bodies": len(v["rigid_bodies"]), "joints": len(v["joints"]),
                    "distance_joints": len(v["distance_joints"]), "sources": len(v["sources"]),
                    "gravity": v["gravity"],
                    "source_quantities": [s["quantity_name"] for s in v["sources"]],
                }
                rec["physics"][f"{tid}/{k}"] = ph[k]
            trec["physics"] = ph
        for loc, prog in B.iter_programs(md):
            trec["programs"] += 1
            rec["programs"] += 1
            bc = prog.get("bytecode")
            if not bc:
                trec["failed"] += 1
                rec["failed"] += 1
                trec["errors"].append(f"{loc}: empty bytecode (source={prog.get('source')!r})")
                continue
            try:
                S.decompile(bc)
                for r in S.decode_program(bc):
                    S.collect_opcodes(r, ops)
                trec["decoded"] += 1
                rec["decoded"] += 1
            except Exception as e:  # noqa
                trec["failed"] += 1
                rec["failed"] += 1
                trec["errors"].append(f"{loc}: {e}")
    rec["opcodes"] = dict(sorted(ops.items()))
    rec["user_functions"] = [u["name"] for u in user_functions]
    for tid, trec in rec["targets"].items():
        for k in ("controllers",):
            pass
    rec["animation_controllers"] = sum(t["controllers"] for t in rec["targets"].values())
    rec["model_data_targets"] = sum(1 for t in rec["targets"].values() if t["bones"] or t["programs"])
    return rec


# --------------------------------------------------------------------------
# 3. restore via YSMParser
# --------------------------------------------------------------------------
def run_ysmp(mxc: Path, out_dir: Path) -> dict:
    """Run YSMParser on a single mxc; returns info with the project dir."""
    stage = Path(tempfile.mkdtemp(prefix="ysmp-in-", dir=str(WORK / "harness")))
    shutil.copyfile(mxc, stage / mxc.name)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    proc = subprocess.run([str(YSMP), "-i", str(stage), "-o", str(out_dir)], capture_output=True, text=True)
    ms = int((time.time() - t0) * 1000)
    shutil.rmtree(stage, ignore_errors=True)
    rec = {"ok": proc.returncode == 0, "ms": ms, "out_dir": rel(out_dir),
           "stdout_tail": proc.stdout[-1500:], "stderr_tail": proc.stderr[-1500:]}
    if proc.returncode != 0:
        return rec
    subdirs = [p for p in out_dir.iterdir() if p.is_dir()]
    if len(subdirs) == 1:
        proj = subdirs[0]
        if proj.name != out_dir.name:
            dst = out_dir / "_project"
            # keep layout <out_dir>/<containerName>; callers discover it
        rec["project_dir"] = rel(proj)
        rec["project_name"] = proj.name
    elif subdirs:
        rec["project_dir"] = rel(subdirs[0])
        rec["project_name"] = subdirs[0].name
    files = [p for p in out_dir.rglob("*") if p.is_file()]
    rec["files"] = len(files)
    rec["models"] = len([p for p in files if p.suffix == ".json" and "models" in p.parts])
    return rec


def find_project_dir(out_dir: Path) -> Path | None:
    if not out_dir.exists():
        return None
    if (out_dir / "models").is_dir():
        return out_dir
    subs = [p for p in out_dir.iterdir() if p.is_dir() and (p / "models").is_dir()]
    if len(subs) >= 1:
        return subs[0]
    return None


# --------------------------------------------------------------------------
# 4. reconcile
# --------------------------------------------------------------------------
def r1(x):
    v = round(float(x), 1)
    return 0.0 if v == 0 else v


def ang360(x):
    d = (float(x) + 180.0) % 360.0 - 180.0
    return d


def angdiff(a, b):
    return abs((float(a) - float(b) + 180) % 360 - 180)


def cube_uv_key(c):
    uv = c.get("uv")
    if isinstance(uv, dict):
        items = []
        for face, f in uv.items():
            fuv = f.get("uv", [0, 0])
            fsz = f.get("uv_size", [0, 0])
            items.append((face, r1(fuv[0]), r1(fuv[1]), r1(fsz[0]), r1(fsz[1])))
        return ("faces", tuple(sorted(items)))
    if isinstance(uv, (list, tuple)) and uv and isinstance(uv[0], (int, float)):
        return ("box", tuple(r1(x) for x in uv))
    return None


def cube_key(c, field):
    if field == "origin":
        return tuple(r1(x) for x in c.get("origin", [0, 0, 0]))
    if field == "size":
        return tuple(r1(x) for x in c.get("size", [0, 0, 0]))
    if field == "rotation":
        return tuple(r1(ang360(x)) for x in (c.get("rotation") or [0, 0, 0]))
    if field == "uv":
        return cube_uv_key(c)
    raise KeyError(field)


def multiset_hit(src_keys, rec_keys):
    sc, rc = collections.Counter(src_keys), collections.Counter(rec_keys)
    return sum(min(sc[k], rc[k]) for k in sc)


def load_geo(path: Path):
    d = json.loads(path.read_text(encoding="utf-8"))
    geos = d.get("minecraft:geometry", [])
    if not geos:
        return None
    return geos[0]


def compare_models(src_root: Path, rec_root: Path) -> dict:
    out = {"geometries": {}, "totals": {}, "textures": {}}
    sdir, rdir = src_root / "models", rec_root / "models"
    if not rdir.is_dir():
        out["error"] = "reconstructed models dir missing"
        return out
    tot = collections.Counter()
    for rp in sorted(rdir.glob("*.json")):
        sp = sdir / rp.name
        if not sp.exists():
            out["geometries"][rp.name] = {"note": "no source file with same name"}
            continue
        sg, rg = load_geo(sp), load_geo(rp)
        if sg is None or rg is None:
            out["geometries"][rp.name] = {"error": "missing minecraft:geometry"}
            continue
        sb = {b["name"]: b for b in sg.get("bones", [])}
        rb = {b["name"]: b for b in rg.get("bones", [])}
        common = [n for n in sb if n in rb]
        pivot_ok = rot_ok = parent_ok = cube_count_ok = 0
        max_pd = max_rd = 0.0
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
            if (a.get("parent") or "") == (b.get("parent") or ""):
                parent_ok += 1
            if len(a.get("cubes", [])) == len(b.get("cubes", [])):
                cube_count_ok += 1
        scubes = [c for b in sg.get("bones", []) for c in b.get("cubes", [])]
        rcubes = [c for b in rg.get("bones", []) for c in b.get("cubes", [])]
        rec = {
            "src_bones": len(sb), "rec_bones": len(rb), "common_names": len(common),
            "missing_in_rec": sorted(set(sb) - set(rb))[:10], "extra_in_rec": sorted(set(rb) - set(sb))[:10],
            "parent_match": parent_ok, "pivot_match_0.02": pivot_ok, "rot_match_0.5deg": rot_ok,
            "max_pivot_diff": round(max_pd, 4), "max_rot_diff_deg": round(max_rd, 3),
            "bone_cube_count_match": cube_count_ok,
            "src_cubes": len(scubes), "rec_cubes": len(rcubes),
        }
        for f in ("origin", "size", "rotation"):
            hits = multiset_hit([cube_key(c, f) for c in scubes], [cube_key(c, f) for c in rcubes])
            rec[f"cube_{f}_hit_0.1"] = hits
        # UV only comparable where the source uses per-face uv objects (box-uv arrays have no per-face info)
        suv = [cube_uv_key(c) for c in scubes if isinstance(c.get("uv"), dict)]
        ruv = [cube_uv_key(c) for c in rcubes if isinstance(c.get("uv"), dict)]
        rec["cube_uv_hit_0.1"] = multiset_hit(suv, ruv)
        rec["uv_comparable"] = len(suv)
        rec["src_uv_per_face_cubes"] = len(suv)
        rec["src_uv_box_uv_cubes"] = sum(1 for c in scubes if not isinstance(c.get("uv"), dict))
        rec["src_rotated_cubes"] = sum(
            1 for c in scubes if any(abs(ang360(x)) > 0.01 for x in (c.get("rotation") or [0, 0, 0])))
        out["geometries"][rp.name] = rec
        tot["src_bones"] += len(sb)
        tot["common_names"] += len(common)
        tot["parent_match"] += parent_ok
        tot["pivot_match"] += pivot_ok
        tot["rot_match"] += rot_ok
        tot["src_cubes"] += len(scubes)
        tot["rec_cubes"] += len(rcubes)
        for f in ("origin", "size", "rotation", "uv"):
            tot[f"cube_{f}_hit"] += rec[f"cube_{f}_hit_0.1"]
        tot["uv_comparable"] += rec.get("uv_comparable", 0)
        tot["src_uv_box_uv_cubes"] += rec.get("src_uv_box_uv_cubes", 0)
        tot["bone_cube_count_match"] += rec.get("bone_cube_count_match", 0)

    # textures referenced by reconstructed ysm.json exist on disk?
    ry = rec_root / "ysm.json"
    trec = {"ysm_json": ry.exists(), "referenced": 0, "missing": []}
    if ry.exists():
        try:
            j = json.loads(ry.read_text(encoding="utf-8"))
            tex = (((j.get("files") or {}).get("player") or {}).get("texture")) or []
            paths = []
            if isinstance(tex, list):
                for t in tex:
                    if isinstance(t, str):
                        paths.append(t)
                    elif isinstance(t, dict):
                        for v in t.values():
                            if isinstance(v, str):
                                paths.append(v)
            elif isinstance(tex, dict):
                for v in tex.values():
                    if isinstance(v, str):
                        paths.append(v)
            trec["referenced"] = len(paths)
            trec["missing"] = [p for p in paths if not (rec_root / p).exists()]
        except Exception as e:  # noqa
            trec["error"] = str(e)
    out["textures"] = trec
    out["totals"] = dict(tot)
    return out


# --------------------------------------------------------------------------
# run one / corpus / summary
# --------------------------------------------------------------------------
def run_one(name: str, src: Path, mxc: Path, ysmp_out: Path | None = None, recompile=False,
            skip_ysmp=False, out_dir: Path | None = None, compile_log: Path | None = None) -> dict:
    out_dir = out_dir or (HARNESS / "out")
    out_dir.mkdir(parents=True, exist_ok=True)
    res = {"name": name, "src": rel(src), "mxc_path": rel(mxc), "ysmp_out": rel(ysmp_out) if ysmp_out else None}
    # 1. compile
    if recompile or not mxc.exists():
        res["compile"] = compile_model(src, mxc, compile_log or (out_dir / f"{name}.compile.log"))
        if not res["compile"].get("ok"):
            res["error"] = f"compile failed: {res['compile'].get('error')}"
            (out_dir / f"{name}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
            return res
    else:
        res["compile"] = {"skipped": True, "mxc": rel(mxc), "size": mxc.stat().st_size, "sha256": sha256_file(mxc)}
    # 2. decode
    try:
        res["decode"] = decode_mxc(mxc)
    except Exception as e:  # noqa
        res["decode_error"] = repr(e)
    # 3. restore
    rec_dir = None
    if skip_ysmp:
        rec_dir = find_project_dir(ysmp_out) if ysmp_out else None
        res["ysmp"] = {"skipped": True, "project_dir": rel(rec_dir) if rec_dir else None}
    else:
        ydir = ysmp_out or (HARNESS / "ysmp" / name)
        yrs = run_ysmp(mxc, ydir)
        res["ysmp"] = yrs
        if yrs.get("ok"):
            rec_dir = Path(ROOT / yrs["project_dir"]) if yrs.get("project_dir") else find_project_dir(ydir)
    # 4. reconcile
    if rec_dir is not None and rec_dir.exists():
        try:
            res["compare"] = compare_models(src, rec_dir)
        except Exception as e:  # noqa
            res["compare_error"] = repr(e)
    else:
        res["compare"] = {"error": "no restored project dir"}
    (out_dir / f"{name}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    return res


def summarize(out_dir: Path) -> dict:
    files = sorted(p for p in out_dir.glob("*.json") if p.name not in ("summary.json", "corpus.json"))
    s = {"models": [], "totals": collections.Counter()}
    for f in files:
        r = json.loads(f.read_text())
        if "decode" not in r and "compare" not in r:
            continue
        d = r.get("decode") or {}
        c = (r.get("compare") or {}).get("totals") or {}
        geo = (r.get("compare") or {}).get("geometries") or {}
        t = s["totals"]
        t["models"] += 1
        t["models_compiled"] += 1 if r.get("compile", {}).get("ok") else 0
        t["programs"] += d.get("programs", 0)
        t["decoded"] += d.get("decoded", 0)
        t["failed"] += d.get("failed", 0)
        t["src_bones"] += c.get("src_bones", 0)
        t["common_names"] += c.get("common_names", 0)
        t["pivot_match"] += c.get("pivot_match", 0)
        t["rot_match"] += c.get("rot_match", 0)
        t["parent_match"] += c.get("parent_match", 0)
        t["src_cubes"] += c.get("src_cubes", 0)
        t["rec_cubes"] += c.get("rec_cubes", 0)
        for k in ("origin", "size", "rotation", "uv"):
            t[f"cube_{k}_hit"] += c.get(f"cube_{k}_hit", 0)
        t["uv_comparable"] += c.get("uv_comparable", 0)
        t["bone_cube_count_match"] += c.get("bone_cube_count_match", 0)
        t["user_functions"] += len(d.get("user_functions", []))
        t["physics_targets"] += len(d.get("physics", {}))
        t["controllers"] += d.get("animation_controllers", 0)
        row = {
            "name": r.get("name"), "ok": bool(r.get("compile", {}).get("ok") or r.get("compile", {}).get("skipped")),
            "size": d.get("size"), "programs": d.get("programs", 0), "decoded": d.get("decoded", 0),
            "failed": d.get("failed", 0), "user_functions": len(d.get("user_functions", [])),
            "physics": list((d.get("physics") or {}).keys()),
            "controllers": d.get("animation_controllers", 0),
            "bones": f"{c.get('pivot_match', 0) + c.get('rot_match', 0)}/{2 * c.get('common_names', 0)}"
                     if c else None,
            "bones_src": c.get("src_bones"), "bones_rec": c.get("common_names"),
            "pivot_match": f"{c.get('pivot_match', 0)}/{c.get('common_names', 0)}" if c else None,
            "rot_match": f"{c.get('rot_match', 0)}/{c.get('common_names', 0)}" if c else None,
            "parent_match": f"{c.get('parent_match', 0)}/{c.get('common_names', 0)}" if c else None,
            "cubes": f"{c.get('rec_cubes', 0)}/{c.get('src_cubes', 0)}" if c else None,
            "origin_hit": f"{c.get('cube_origin_hit', 0)}/{c.get('src_cubes', 0)}" if c else None,
            "size_hit": f"{c.get('cube_size_hit', 0)}/{c.get('src_cubes', 0)}" if c else None,
            "rotation_hit": f"{c.get('cube_rotation_hit', 0)}/{c.get('src_cubes', 0)}" if c else None,
            "uv_hit": f"{c.get('cube_uv_hit', 0)}/{c.get('uv_comparable', 0)}" if c else None,
            "geoms": {g: {k: v for k, v in gv.items() if k not in ("missing_in_rec", "extra_in_rec")}
                      for g, gv in geo.items() if isinstance(gv, dict) and "src_bones" in gv},
            "error": r.get("error") or (r.get("ysmp") or {}).get("error"),
        }
        s["models"].append(row)
    s["totals"] = dict(s["totals"])
    (out_dir / "summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=1))
    lines = ["# YSM mxc harness summary", "",
             "| model | size | programs (dec/fail) | user_fn | physics | ctrls | bones (rec/common) | pivot | rot | parent | cubes (rec/src) | size hit | rot hit | origin hit | uv hit |",
             "|---|---:|---|---:|---:|---:|---|---|---|---|---|---|---|---|---|"]
    for m in s["models"]:
        lines.append(
            f"| {m['name']} | {m.get('size') or '-'} | {m['decoded']}/{m['programs']} (fail {m['failed']}) | "
            f"{m['user_functions']} | {len(m['physics'])} | {m['controllers']} | {m['bones_src']}/{m['bones_rec'] if m['bones_rec'] is not None else '-'} | "
            f"{m['pivot_match'] or '-'} | {m['rot_match'] or '-'} | {m['parent_match'] or '-'} | {m['cubes'] or '-'} | "
            f"{m['size_hit'] or '-'} | {m['rotation_hit'] or '-'} | {m['origin_hit'] or '-'} | {m['uv_hit'] or '-'} |")
    t = s["totals"]
    lines += ["", "## totals", "", "```json", json.dumps(t, ensure_ascii=False, indent=1), "```"]
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n")
    return s


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--name", required=True)
    r.add_argument("--src", required=True)
    r.add_argument("--mxc", required=True)
    r.add_argument("--ysmp-out", default=None)
    r.add_argument("--recompile", action="store_true")
    r.add_argument("--skip-ysmp", action="store_true")
    r.add_argument("--out", default=str(HARNESS / "out"))
    c = sub.add_parser("corpus")
    c.add_argument("--corpus", required=True)
    c.add_argument("--out", default=str(HARNESS / "out"))
    sm = sub.add_parser("summary")
    sm.add_argument("--out", default=str(HARNESS / "out"))
    args = ap.parse_args()
    if args.cmd == "run":
        res = run_one(args.name, ROOT / args.src, ROOT / args.mxc,
                      ROOT / args.ysmp_out if args.ysmp_out else None, args.recompile, args.skip_ysmp,
                      Path(args.out))
        c = (res.get("compare") or {}).get("totals", {})
        print(f"{args.name}: compile={'ok' if res.get('compile', {}).get('ok') or res.get('compile', {}).get('skipped') else 'FAIL'} "
              f"programs={(res.get('decode') or {}).get('programs')} decoded={(res.get('decode') or {}).get('decoded')} "
              f"failed={(res.get('decode') or {}).get('failed')} bones_common={c.get('common_names')} "
              f"pivot={c.get('pivot_match')} rot={c.get('rot_match')} parent={c.get('parent_match')} "
              f"cubes={c.get('rec_cubes')}/{c.get('src_cubes')}")
    elif args.cmd == "corpus":
        items = json.loads(Path(args.corpus).read_text())
        out = Path(args.out)
        for it in items:
            if it.get("skip"):
                continue
            t0 = time.time()
            res = run_one(it["name"], ROOT / it["src"], ROOT / it.get("mxc", ""), 
                          ROOT / it["ysmp_out"] if it.get("ysmp_out") else None,
                          recompile=bool(it.get("recompile")), skip_ysmp=bool(it.get("skip_ysmp")),
                          out_dir=out)
            print(f"[{time.time()-t0:6.1f}s] {it['name']}: {'ok' if res.get('compare', {}).get('totals') else 'FAIL'}"
                  + (f" ({res.get('error')})" if res.get("error") else ""), flush=True)
        s = summarize(out)
        print("totals:", json.dumps(s["totals"], ensure_ascii=False))
    elif args.cmd == "summary":
        s = summarize(Path(args.out))
        print(json.dumps(s["totals"], ensure_ascii=False))


if __name__ == "__main__":
    main()