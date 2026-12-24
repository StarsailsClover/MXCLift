#!/usr/bin/env python3
"""Compile a physics_case ModelData.physics definition with YSM snap4's official
PhysicsParameterPlan + PhysicsSpecCompiler into a Jolt native spec protobuf,
without needing the snap4 native library or Minecraft runtime.

This verifies the intermediate representation between .mxc physics data and
the Jolt runtime: admitted rigid bodies/joints/distance joints, dynamic bone
count, gravity, and parameter slot mapping for the Molang-driven fields.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PROBE_DIR = SCRIPT_DIR / "physics_spec_probe"


def find_root() -> Path:
    env = os.environ.get("MXCLIFT_ROOT")
    candidates = []
    if env:
        candidates.append(Path(env).expanduser())
    candidates.extend(Path(__file__).resolve().parents)
    candidates.extend([Path.cwd(), *Path.cwd().parents])
    seen = set()
    for cand in candidates:
        try:
            cand = cand.resolve()
        except OSError:
            continue
        if cand in seen:
            continue
        seen.add(cand)
        if (cand / "work/harness/snap4_compiler.py").is_file() and (cand / "recon/ysm-src").is_dir():
            return cand
    raise SystemExit("error: cannot locate MXCLift workspace with recon/ysm-src; set MXCLIFT_ROOT")


def find_javac(root: Path) -> tuple[Path, Path]:
    bundled = root / "tools/jdk-21.0.13.1+2/bin"
    if (bundled / "javac").is_file() and (bundled / "java").is_file():
        return bundled / "javac", bundled / "java"
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return Path(javac), Path(java)
    raise SystemExit("error: javac/java not found; install JDK 21 or run from workspace containing tools/jdk-21.0.13.1+2")


def extract_player_modeldata(root: Path, mxc: Path, out: Path) -> None:
    sys.path.insert(0, str(root / "work"))
    try:
        import mxc_tool as M  # type: ignore
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(f"error: cannot import mxc_tool from {root / 'work'}: {exc}") from exc
    raw = mxc.read_bytes()
    c = M.parse_container(raw)
    man = M.parse_manifest(M.find_chunk(c, "manifest").data)
    chunks = {ch.type: ch for ch in c["chunks"]}
    for rt in man["render_targets"]:
        if rt.get("kind") != "player":
            continue
        ch = chunks.get(f"blob-{rt.get('blob_id')}")
        if ch is None:
            break
        out.write_bytes(ch.data)
        return
    raise SystemExit(f"error: player ModelData blob not found in {mxc}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mxc", default="samples/mxc-cases/physics_case_snap4.mxc", help="physics .mxc path")
    ap.add_argument("--out", default="", help="write JSON report to this path")
    ap.add_argument("--json", action="store_true", help="print JSON")
    args = ap.parse_args(argv)

    root = find_root()
    mxc = Path(args.mxc)
    if not mxc.is_absolute():
        mxc = root / mxc
    mxc = mxc.resolve()
    if not mxc.is_file():
        raise SystemExit(f"error: mxc not found: {mxc}")

    snap4_all = root / "work/snap4-build/all"
    snap4_protos = root / "work/snap4-build/classes_r"
    if not snap4_all.is_dir() or not snap4_protos.is_dir():
        raise SystemExit(
            f"error: snap4 build missing under {root / 'work/snap4-build'}; "
            "run `python3 work/harness/snap4_compiler.py` first"
        )
    ysm_jar = root / "samples/ysm-3.0-snap2-forge+mc1.20.1.jar"
    if not ysm_jar.is_file():
        raise SystemExit(f"error: YSM snap2 jar not found: {ysm_jar}")
    src = root / "recon/ysm-src/src/main/java/com/elfmcys/ysm/model/resource/client/render"
    sources = [
        PROBE_DIR / "stubs/com/elfmcys/ysm/natives/render/NativePhysicsBinding.java",
        src / "PhysicsParameterPlan.java",
        src / "PhysicsSpecCompiler.java",
        PROBE_DIR / "java/com/elfmcys/ysm/model/resource/client/render/JoltSpecProbe.java",
    ]
    for p in sources:
        if not p.is_file():
            raise SystemExit(f"error: required probe source missing: {p}")

    javac, java = find_javac(root)
    libs = sorted((root / "work/libs").glob("*.jar"))
    base_cp = os.pathsep.join([
        str(snap4_all), str(snap4_protos), str(ysm_jar), *[str(p) for p in libs],
    ])

    with tempfile.TemporaryDirectory(prefix="mxclift-jolt-probe-") as td:
        tmp = Path(td)
        modeldata = tmp / "player_modeldata.bin"
        extract_player_modeldata(root, mxc, modeldata)
        classes = tmp / "classes"
        classes.mkdir()
        comp = subprocess.run(
            [str(javac), "-proc:none", "-cp", base_cp, "-d", str(classes), *[str(p) for p in sources]],
            text=True, capture_output=True,
        )
        if comp.returncode != 0:
            print(comp.stdout, file=sys.stderr)
            print(comp.stderr, file=sys.stderr)
            raise SystemExit(f"error: javac failed with exit {comp.returncode}")
        run = subprocess.run(
            [str(java), "-cp", base_cp + os.pathsep + str(classes),
             "com.elfmcys.ysm.model.resource.client.render.JoltSpecProbe", str(modeldata)],
            text=True, capture_output=True,
        )
        if run.returncode != 0:
            print(run.stdout, file=sys.stderr)
            print(run.stderr, file=sys.stderr)
            raise SystemExit(f"error: JoltSpecProbe failed with exit {run.returncode}")
        try:
            spec = json.loads(run.stdout)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"error: probe returned non-JSON output: {run.stdout[:300]!r}") from exc

    raw = mxc.read_bytes()
    ready = {}
    ready_path = root / "work/snap4-build/ready.json"
    if ready_path.is_file():
        ready = json.loads(ready_path.read_text())
    expected = {
        "bones": 64,
        "dynamicBones": 2,
        "bodies": 3,
        "joints": 2,
        "distanceJoints": 1,
        "parameterSlots": 3,
        "initialSlots": 0,
        "unanchoredMode2Bodies": 0,
        "slotFields": ["LINEAR_DECAY_RATE#1:0", "MIN_DISTANCE#0:0", "MAX_DISTANCE#0:0"],
    }
    checks = {k: spec.get(k) == v for k, v in expected.items()}
    try:
        mxc_label = str(mxc.relative_to(root))
    except ValueError:
        mxc_label = str(mxc)
    report = {
        "ok": all(checks.values()),
        "mxc": mxc_label,
        "size": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "snap4_head": ready.get("snap4_head"),
        "probe": spec,
        "expected": expected,
        "checks": checks,
        "native_jolt_executed": False,
        "boundary": "public 3.0-snapshot1 delivery has no snap4 NativePhysics Java/JNI layer; "
                    "this probe stops at the official snap4 PhysicsSpecCompiler compiled spec",
        "note": "snap4 PhysicsParameterPlan.bind + PhysicsSpecCompiler.compileSpec probe; "
                "program binder is a compile-only placeholder because Molang runtime evaluation is not executed here",
    }
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(f"{status} physics spec: bodies={spec.get('bodies')} joints={spec.get('joints')} "
              f"distanceJoints={spec.get('distanceJoints')} dynamicBones={spec.get('dynamicBones')} "
              f"parameterSlots={spec.get('parameterSlots')} initialSlots={spec.get('initialSlots')} "
              f"gravity={spec.get('gravity')} specBytes={spec.get('specBytes')}")
        for k, ok in checks.items():
            if not ok:
                print(f"  check failed: {k}: got {spec.get(k)!r} expected {expected[k]!r}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
