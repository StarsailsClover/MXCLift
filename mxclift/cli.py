#!/usr/bin/env python3
"""MXCLift CLI: inspect/validate/diff .mxc, migrate legacy containers, and drive harness scripts."""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__

IMAGE_ENCODINGS = {"WEBP", "AVIF", "JPEG", "JPG", "PNG"}


class CliError(RuntimeError):
    pass


def find_repo_root(start: Path | None = None) -> Path:
    """Locate the MXCLift checkout containing work/mxc_tool.py."""
    candidates: list[Path] = []
    env_root = os.environ.get("MXCLIFT_ROOT")
    if env_root:
        candidates.append(Path(env_root).expanduser())
    candidates.extend(Path(__file__).resolve().parents)
    cwd = (start or Path.cwd()).resolve()
    candidates.extend([cwd, *cwd.parents])
    seen: set[Path] = set()
    for cand in candidates:
        try:
            cand = cand.resolve()
        except OSError:
            continue
        if cand in seen:
            continue
        seen.add(cand)
        if (cand / "work/mxc_tool.py").is_file() and (cand / "work/harness/roundtrip_matrix.py").is_file():
            return cand
    raise CliError(
        "cannot locate MXCLift checkout (need work/mxc_tool.py and work/harness/roundtrip_matrix.py); "
        "set MXCLIFT_ROOT or run from inside the repository"
    )


def load_core(root: Path):
    work = root / "work"
    if str(work) not in sys.path:
        sys.path.insert(0, str(work))
    try:
        import batch_decode as B  # type: ignore
        import mxc_tool as M  # type: ignore
        import semaw_dec as S  # type: ignore
    except Exception as exc:  # noqa: BLE001
        raise CliError(f"failed to import MXCLift core modules from {work}: {exc}") from exc
    return M, B, S


def load_matrix_module(root: Path):
    harness = root / "work/harness"
    if str(harness) not in sys.path:
        sys.path.insert(0, str(harness))
    try:
        import roundtrip_matrix as RM  # type: ignore
    except Exception as exc:  # noqa: BLE001
        raise CliError(f"failed to import roundtrip_matrix from {harness}: {exc}") from exc
    return RM


def _sound_summaries(M, raw_manifest: bytes, chunk_by_type: dict) -> list[dict]:
    f = M.pb_fields(raw_manifest)
    common = M.pb_first(f, 2)
    if common is None:
        return []
    out = []
    for sb in M.pb_all(M.pb_fields(common), 1):
        sf = M.pb_fields(sb)
        ids: list[int] = []
        for v in M.pb_all(sf, 7):
            if isinstance(v, (bytes, bytearray)):
                ids.extend(M.pb_packed_varint(v))
            elif isinstance(v, int):
                ids.append(v)
        first = bytes(M.pb_first(sf, 6) or b"")
        out.append({
            "name": M.pb_text(M.pb_first(sf, 1)) or "",
            "encoding": M.pb_text(M.pb_first(sf, 2)) or "",
            "channels": M.pb_first(sf, 3) or 0,
            "sample_rate": M.pb_first(sf, 4) or 0,
            "samples": M.pb_first(sf, 5) or 0,
            "first_page_size": len(first),
            "chunk_count": len(ids),
            "missing_chunk_ids": [i for i in ids if f"blob-{i}" not in chunk_by_type],
            "starts_ogg": first.startswith(b"OggS"),
        })
    return out


def inspect_file(path: Path, root: Path) -> dict:
    M, B, _ = load_core(root)
    raw = Path(path).read_bytes()
    c = M.parse_container(raw)
    raw_manifest = M.find_chunk(c, "manifest").data
    man = M.parse_manifest(raw_manifest)
    chunk_by_type = {ch.type: ch for ch in c["chunks"]}
    images = [
        {"type": ch.type, "encoding": ch.encoding, "size": ch.size, "decode_size": ch.decode_size}
        for ch in c["chunks"] if ch.encoding in IMAGE_ENCODINGS
    ]
    sounds = _sound_summaries(M, raw_manifest, chunk_by_type)
    uf_data: list = []
    strings_blob_id = (man.get("common") or {}).get("strings_blob_id")
    if strings_blob_id:
        try:
            sch = chunk_by_type.get(f"blob-{strings_blob_id}")
            if sch is not None and sch.encoding == "zstd" and sch.data:
                uf_data = M.parse_string_data(sch.data).get("user_functions", [])
        except Exception:  # noqa: BLE001
            uf_data = []
    uf_count = len(uf_data)

    targets = []
    total_programs = 0
    for rt in man["render_targets"]:
        ent = {
            "target_id": rt.get("target_id"),
            "kind": rt.get("kind"),
            "match": rt.get("match"),
            "stats": rt.get("stats"),
            "texture_count": len(rt.get("textures") or []),
        }
        blob = chunk_by_type.get(f"blob-{rt.get('blob_id')}")
        if blob is None or blob.encoding != "zstd":
            ent["decode_error"] = "missing or non-zstd ModelData blob"
            targets.append(ent)
            continue
        try:
            md = M.parse_model_data(blob.data)
            md["user_functions"] = uf_data
            programs = list(B.iter_programs(md))
            total_programs += len(programs)
            geo = md.get("geo_models") or {}
            ent.update({
                "geometries": len(geo),
                "bones": sum(int(g.get("bones") or 0) for g in geo.values()),
                "animation_files": len(md.get("animation_files") or {}),
                "controllers": sum(len(v.get("controllers") or []) for v in (md.get("animation_controllers") or {}).values()
                                   if isinstance(v, dict)),
                "physics_models": len(md.get("physics") or {}),
                "programs": len(programs),
            })
        except Exception as exc:  # noqa: BLE001
            ent["decode_error"] = repr(exc)
        targets.append(ent)

    chunk_kinds = collections.Counter(
        "blob" if ch.type.startswith("blob-") else "thumb" if ch.type.startswith("thumb") else ch.type
        for ch in c["chunks"]
    )
    meta = (man.get("info") or {}).get("metadata") or {}
    return {
        "file": str(Path(path)),
        "size": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "summary": c.get("summary"),
        "containerId": c.get("verification", {}).get("containerId"),
        "verification_ok": c.get("verification", {}).get("ok"),
        "header": {
            "version": c.get("header", {}).get("version"),
            "schema": c.get("header", {}).get("schema"),
            "chunkCount": c.get("header", {}).get("chunkCount"),
        },
        "properties": c.get("properties"),
        "chunk_count": len(c["chunks"]),
        "chunk_kinds": dict(chunk_kinds),
        "metadata": {"name": meta.get("name"), "tip": meta.get("tip")},
        "modelId": ((man.get("info") or {}).get("properties") or [None])[0],
        "thumbnail_source": (man.get("info") or {}).get("thumbnail_source"),
        "targets": targets,
        "images": {"count": len(images), "items": images},
        "sounds": sounds,
        "user_functions": uf_count,
        "programs_total": total_programs,
    }


def validate_file(path: Path, root: Path) -> dict:
    M, B, S = load_core(root)
    raw = Path(path).read_bytes()
    errors: list[str] = []
    report = {
        "file": str(Path(path)),
        "size": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "ok": False,
        "verification_ok": False,
        "containerId": None,
        "modelId": None,
        "targets": {},
        "programs": 0,
        "programs_bytecode_decoded": 0,
        "legacy_source_programs": 0,
        "failed": 0,
        "user_functions": 0,
        "sounds": [],
        "errors": errors,
    }
    try:
        c = M.parse_container(raw)
        raw_manifest = M.find_chunk(c, "manifest").data
        man = M.parse_manifest(raw_manifest)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"container/manifest parse failed: {exc}")
        return report

    chunk_by_type = {ch.type: ch for ch in c["chunks"]}
    report["verification_ok"] = bool(c.get("verification", {}).get("ok"))
    report["containerId"] = c.get("verification", {}).get("containerId")
    report["modelId"] = ((man.get("info") or {}).get("properties") or [None])[0]

    uf_data = []
    strings_blob_id = (man.get("common") or {}).get("strings_blob_id")
    if strings_blob_id:
        try:
            sch = chunk_by_type.get(f"blob-{strings_blob_id}")
            if sch is not None and sch.encoding == "zstd" and sch.data:
                uf_data = M.parse_string_data(sch.data).get("user_functions", [])
        except Exception as exc:  # noqa: BLE001
            errors.append(f"string data parse failed: {exc}")
    report["user_functions"] = len(uf_data)

    total = decoded = legacy = failed = 0
    for rt in man["render_targets"]:
        tid = rt.get("target_id") or "unknown"
        ent = {
            "target_id": tid,
            "kind": rt.get("kind"),
            "programs": 0,
            "programs_bytecode_decoded": 0,
            "legacy_source_programs": 0,
            "failed": 0,
            "errors": [],
        }
        blob = chunk_by_type.get(f"blob-{rt.get('blob_id')}")
        if blob is None or blob.encoding != "zstd":
            ent["errors"].append("missing or non-zstd ModelData blob")
            failed += 1
            report["targets"][tid] = ent
            continue
        try:
            md = M.parse_model_data(blob.data)
            md["user_functions"] = uf_data
            for loc, prog in B.iter_programs(md):
                ent["programs"] += 1
                total += 1
                bc = prog.get("bytecode")
                if not bc:
                    if prog.get("format") == 0 and prog.get("source") is not None:
                        ent["legacy_source_programs"] += 1
                        legacy += 1
                        continue
                    ent["failed"] += 1
                    failed += 1
                    ent["errors"].append(f"{loc}: empty bytecode (format={prog.get('format')})")
                    continue
                try:
                    S.decompile(bytes(bc))
                    S.decode_program(bytes(bc))
                    ent["programs_bytecode_decoded"] += 1
                    decoded += 1
                except Exception as exc:  # noqa: BLE001
                    ent["failed"] += 1
                    failed += 1
                    ent["errors"].append(f"{loc}: {exc}")
        except Exception as exc:  # noqa: BLE001
            ent["errors"].append(f"ModelData parse failed: {exc!r}")
            failed += 1
        report["targets"][tid] = ent

    sounds = _sound_summaries(M, raw_manifest, chunk_by_type)
    for snd in sounds:
        if not snd["starts_ogg"]:
            errors.append(f"sound {snd['name']}: first_page is not an Ogg page")
        if snd["missing_chunk_ids"]:
            errors.append(f"sound {snd['name']}: missing chunk ids {snd['missing_chunk_ids']}")
    report["sounds"] = sounds
    report["programs"] = total
    report["programs_bytecode_decoded"] = decoded
    report["legacy_source_programs"] = legacy
    report["failed"] = failed
    report["ok"] = bool(report["verification_ok"] and not errors and failed == 0)
    return report


def _print_inspect(rep: dict) -> None:
    print(f"file: {rep['file']}")
    print(f"size: {rep['size']} bytes  sha256: {rep['sha256'][:16]}…")
    print(f"containerId: {rep['containerId']}  verification_ok={rep['verification_ok']}")
    print(f"header: version={rep['header']['version']} schema={rep['header']['schema']} chunks={rep['chunk_count']}")
    md = rep["metadata"]
    print(f"metadata: name={md.get('name')!r} tip={(md.get('tip') or '')[:80]!r}")
    print(f"modelId: {rep['modelId']}")
    print(f"chunks: {json.dumps(rep['chunk_kinds'], ensure_ascii=False)}")
    print(f"images: {rep['images']['count']}  thumbnail_source={rep['thumbnail_source']}  "
          f"sounds: {len(rep['sounds'])}  user_functions: {rep['user_functions']}")
    print(f"targets: {len(rep['targets'])}  programs_total={rep['programs_total']}")
    for t in rep["targets"]:
        if t.get("decode_error"):
            print(f"  - {t['target_id']} [{t['kind']}] decode_error={t['decode_error']}")
        else:
            print(f"  - {t['target_id']} [{t['kind']}] textures={t['texture_count']} geometries={t.get('geometries')} "
                  f"bones={t.get('bones')} animations={t.get('animation_files')} controllers={t.get('controllers')} "
                  f"physics={t.get('physics_models')} programs={t.get('programs')}")
    for s in rep["sounds"]:
        print(f"  sound {s['name']}: {s['encoding']} ch={s['channels']} rate={s['sample_rate']} "
              f"samples={s['samples']} chunks={s['chunk_count']} starts_ogg={s['starts_ogg']}")


def _print_validate(reps: list[dict]) -> None:
    for rep in reps:
        status = "PASS" if rep.get("ok") else "FAIL"
        print(f"{status} {rep['file']}")
        if rep.get("containerId") is not None:
            print(f"  size={rep.get('size')} verification_ok={rep.get('verification_ok')} "
                  f"targets={len(rep.get('targets') or {})} programs={rep.get('programs')} "
                  f"decoded={rep.get('programs_bytecode_decoded')} "
                  f"legacy_source={rep.get('legacy_source_programs')} failed={rep.get('failed')} "
                  f"sounds={len(rep.get('sounds') or [])} user_functions={rep.get('user_functions')}")
        for err in rep.get("errors") or []:
            print(f"  error: {err}")
        for tid, t in (rep.get("targets") or {}).items():
            for err in t.get("errors") or []:
                print(f"  target {tid}: {err}")


def cmd_inspect(args: argparse.Namespace) -> int:
    root = find_repo_root()
    rep = inspect_file(Path(args.file), root)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        _print_inspect(rep)
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    root = find_repo_root()
    reps = []
    for raw in args.files:
        p = Path(raw)
        if not p.is_file():
            reps.append({"file": str(p), "ok": False, "errors": ["file not found"]})
            continue
        try:
            reps.append(validate_file(p, root))
        except Exception as exc:  # noqa: BLE001
            reps.append({"file": str(p), "ok": False, "errors": [str(exc)]})
    if args.json:
        payload = reps[0] if len(reps) == 1 else reps
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_validate(reps)
    return 0 if all(r.get("ok") for r in reps) else 1


def cmd_diff(args: argparse.Namespace) -> int:
    root = find_repo_root()
    RM = load_matrix_module(root)
    a = Path(args.a).resolve()
    b = Path(args.b).resolve()
    for p in (a, b):
        if not p.is_file():
            raise CliError(f"file not found: {p}")
    la = RM.load_mxc(a)
    lb = RM.load_mxc(b)
    parity = RM.compare_mxc(la, lb)
    synthetic = {"ysmp": {"ok": True}, "mxc_b": "diff", "compile": {"ok": True}, "parity": parity}
    cats = RM.drift_categories(synthetic)
    ca = parity["container"]
    man = parity["manifest"]
    out = {
        "a": str(a),
        "b": str(b),
        "all_equal": parity.get("all_equal"),
        "raw_all_equal": parity.get("raw_all_equal"),
        "drift_categories": cats,
        "container": {k: ca.get(k) for k in (
            "verification_ok", "chunk_count_equal", "chunk_kinds_equal", "image_multiset_equal",
            "thumbnails_equal", "sounds_equal", "sound_count_a", "sound_count_b",
            "image_count_a", "image_count_b",
        )},
        "manifest": {k: man.get(k) for k in (
            "info_equal", "targets_equal", "stats_equal", "settings_equal",
        )},
        "targets": {
            tid: {"all_equal": r.get("all_equal"), "raw_all_equal": r.get("raw_all_equal")}
            for tid, r in (parity.get("targets") or {}).items()
        },
        "totals": parity.get("totals"),
    }
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(f"all_equal={out['all_equal']} raw_all_equal={out['raw_all_equal']} "
              f"drift={out['drift_categories'] or '—'}")
        print(f"targets_equal: {sum(1 for t in out['targets'].values() if t['all_equal'])}/{len(out['targets'])}")
    return 0 if out["all_equal"] else 1


def _proxy(script: Path, argv: list[str], root: Path) -> int:
    proc = subprocess.run([sys.executable, str(script), *argv])
    return proc.returncode


def cmd_matrix(args: argparse.Namespace) -> int:
    root = find_repo_root()
    return _proxy(root / "work/harness/roundtrip_matrix.py", args.args, root)


def cmd_external(args: argparse.Namespace) -> int:
    root = find_repo_root()
    return _proxy(root / "work/harness/external_matrix.py", args.args, root)


def cmd_restore(args: argparse.Namespace) -> int:
    root = find_repo_root()
    RM = load_matrix_module(root)
    mxc = Path(args.mxc).resolve()
    if not mxc.is_file():
        raise CliError(f"file not found: {mxc}")
    if not RM.YSMP.is_file():
        raise CliError(
            f"YSMParser binary not found: {RM.YSMP}; build YSMParser v0.4.1 first "
            "(see work/harness/README.md)"
        )
    out_root = Path(args.out).resolve() if args.out else root / "work/cli-out"
    log_dir = out_root / "logs"
    for d in (out_root, log_dir):
        d.mkdir(parents=True, exist_ok=True)
    res = RM.run_ysmp(mxc.stem, mxc, out_root, log_dir)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if res.get("ok") else "FAIL"
        print(f"{status} restore {mxc.name}: files={res.get('files')} project_dir={res.get('project_dir')}")
        if not res.get("ok"):
            print(f"  log={res.get('log')} stderr_tail={res.get('stderr_tail')!r}")
    return 0 if res.get("ok") else 1


def cmd_repack(args: argparse.Namespace) -> int:
    root = find_repo_root()
    RM = load_matrix_module(root)
    project = Path(args.project).resolve()
    if not (project / "ysm.json").is_file():
        raise CliError(f"not a YSM source project (missing ysm.json): {project}")
    missing = [str(p) for p in (RM.JDK_JAVA, RM.DRIVER_OUT, RM.YSM_JAR, RM.LIBYSM) if not p.exists()]
    if missing:
        raise CliError("MxcCompile toolchain missing: " + ", ".join(missing))
    out_root = Path(args.out).resolve() if args.out else root / "work/cli-out"
    log_dir = out_root / "logs"
    for d in (out_root, log_dir):
        d.mkdir(parents=True, exist_ok=True)
    res = RM.run_compile(project.name, project, out_root, log_dir)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if res.get("ok") else "FAIL"
        print(f"{status} repack {project.name}: diagnostics={res.get('diagnostics')} "
              f"size={res.get('size')} mxc={res.get('mxc')}")
        if not res.get("ok"):
            print(f"  messages={res.get('diag_messages')} stderr_tail={res.get('stderr_tail')!r}")
    return 0 if res.get("ok") else 1


def _resolve_reported(root: Path, value: str | None) -> Path | None:
    if not value:
        return None
    p = Path(value)
    return p if p.is_absolute() else root / p


def _migrate_summary(res: dict) -> None:
    status = "PASS" if res.get("ok") else "FAIL"
    src = res.get("source") or {}
    out = res.get("output_header") or {}
    val = res.get("validate") or {}
    repack = res.get("repack") or {}
    print(f"{status} migrate {Path(res.get('file', '')).name}: "
          f"{src.get('container_version')} -> {out.get('version')} "
          f"files={(res.get('restore') or {}).get('files')} "
          f"size={res.get('output_size')} validate={'ok' if val.get('ok') else 'fail'} "
          f"programs={val.get('programs_bytecode_decoded')}/{val.get('programs')} "
          f"failed={val.get('failed')} compile_ms={repack.get('compiler_ms')} "
          f"output={res.get('output')}")
    if not res.get("ok"):
        stage = res.get("failed_stage")
        print(f"  failed_stage={stage} error={res.get('error')!r}")
        if stage == "restore":
            r = res.get("restore") or {}
            print(f"  log={r.get('log')} stderr_tail={r.get('stderr_tail')!r}")
        elif stage == "repack":
            r = res.get("repack") or {}
            print(f"  log={r.get('log')} diagnostics={r.get('diagnostics')} "
                  f"messages={r.get('diag_messages')}")
        elif stage == "validate":
            print(f"  validation_errors={val.get('errors')}")


def migrate_file(path: Path, root: Path, out_root: Path) -> dict:
    """Restore a legacy .mxc with YSMParser and repack it with official MxcCompile."""
    RM = load_matrix_module(root)
    src = inspect_file(path, root)
    result: dict = {
        "ok": False,
        "file": str(path),
        "source": {
            "size": src.get("size"),
            "sha256": src.get("sha256"),
            "containerId": src.get("containerId"),
            "container_version": (src.get("header") or {}).get("version"),
            "schema": (src.get("header") or {}).get("schema"),
            "chunk_count": src.get("chunk_count"),
            "thumbnail_source": src.get("thumbnail_source"),
            "modelId": src.get("modelId"),
        },
        "restore": None,
        "repack": None,
        "output": None,
        "output_size": None,
        "output_sha256": None,
        "output_header": None,
        "output_thumbnail_source": None,
        "validate": None,
    }
    log_dir = out_root / "logs"
    for d in (out_root, log_dir):
        d.mkdir(parents=True, exist_ok=True)

    restore_res = RM.run_ysmp(path.stem, path, out_root, log_dir)
    result["restore"] = restore_res
    if not restore_res.get("ok"):
        result.update({"failed_stage": "restore", "error": restore_res.get("stderr_tail") or "YSMParser failed"})
        return result
    project = _resolve_reported(root, restore_res.get("project_dir"))
    if project is None or not (project / "ysm.json").is_file():
        result.update({"failed_stage": "restore", "error": "restored project has no ysm.json"})
        return result

    compile_res = RM.run_compile(project.name, project, out_root, log_dir)
    result["repack"] = compile_res
    if not compile_res.get("ok"):
        result.update({
            "failed_stage": "repack",
            "error": compile_res.get("error") or compile_res.get("stderr_tail") or "MxcCompile failed",
        })
        return result
    compiled = _resolve_reported(root, compile_res.get("mxc"))
    if compiled is None or not compiled.is_file():
        result.update({"failed_stage": "repack", "error": "MxcCompile produced no .mxc"})
        return result

    migrated_dir = out_root / "migrated"
    migrated_dir.mkdir(parents=True, exist_ok=True)
    output = migrated_dir / f"{path.stem}.mxc"
    shutil.copyfile(compiled, output)
    out_info = inspect_file(output, root)
    validation = validate_file(output, root)
    result.update({
        "output": str(output),
        "output_size": out_info.get("size"),
        "output_sha256": out_info.get("sha256"),
        "output_header": out_info.get("header"),
        "output_thumbnail_source": out_info.get("thumbnail_source"),
        "validate": validation,
        "checks": {
            "validate_ok": bool(validation.get("ok")),
            "bytecode_only": validation.get("legacy_source_programs") == 0,
            "failed_zero": validation.get("failed") == 0,
        },
    })
    if not validation.get("ok"):
        result.update({"failed_stage": "validate", "error": "validation failed after repack"})
        return result
    result["ok"] = True
    return result


def cmd_migrate(args: argparse.Namespace) -> int:
    root = find_repo_root()
    out_root = Path(args.out).resolve() if args.out else root / "work/cli-out"
    results = []
    for raw in args.files:
        p = Path(raw).resolve()
        if not p.is_file():
            results.append({"ok": False, "file": str(p), "failed_stage": "input", "error": "file not found"})
            continue
        try:
            results.append(migrate_file(p, root, out_root))
        except Exception as exc:  # noqa: BLE001
            results.append({"ok": False, "file": str(p), "failed_stage": "exception", "error": str(exc)})
    if args.json:
        payload = results[0] if len(results) == 1 else results
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for res in results:
            if res.get("failed_stage") == "input":
                print(f"FAIL migrate {res.get('file')}: {res.get('error')}")
            else:
                _migrate_summary(res)
    return 0 if all(r.get("ok") for r in results) else 1


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="mxclift", description=__doc__)
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("inspect", help="summarise a .mxc container, targets, images and sounds")
    p.add_argument("file")
    p.add_argument("--json", action="store_true", help="emit JSON")
    p.set_defaults(func=cmd_inspect)

    p = sub.add_parser("validate", help="verify container and decode all bytecode programs")
    p.add_argument("files", nargs="+")
    p.add_argument("--json", action="store_true", help="emit JSON")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("diff", help="compare two .mxc semantic snapshots")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--json", action="store_true", help="emit JSON")
    p.set_defaults(func=cmd_diff)

    p = sub.add_parser("matrix", help="pass through to work/harness/roundtrip_matrix.py")
    p.add_argument("args", nargs=argparse.REMAINDER)
    p.set_defaults(func=cmd_matrix)

    p = sub.add_parser("external", help="pass through to work/harness/external_matrix.py")
    p.add_argument("args", nargs=argparse.REMAINDER)
    p.set_defaults(func=cmd_external)

    p = sub.add_parser("restore", help="restore a .mxc with YSMParser")
    p.add_argument("mxc")
    p.add_argument("--out", default="", help="output directory")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_restore)

    p = sub.add_parser("repack", help="repack a YSM source project with official MxcCompile")
    p.add_argument("project")
    p.add_argument("--out", default="", help="output directory")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_repack)

    p = sub.add_parser("migrate", help="restore and repack legacy .mxc files into snap2-compatible containers")
    p.add_argument("files", nargs="+")
    p.add_argument("--out", default="", help="output directory")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_migrate)
    return ap


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    # Pass-through commands accept arbitrary native arguments (including --name/--only
    # before any positional token), so intercept them before argparse consumes options.
    if raw and raw[0] in ("matrix", "external"):
        try:
            root = find_repo_root()
            script = root / "work/harness/roundtrip_matrix.py" if raw[0] == "matrix" else root / "work/harness/external_matrix.py"
            return _proxy(script, raw[1:], root)
        except CliError as exc:
            print(f"mxclift: error: {exc}", file=sys.stderr)
            return 2
    ap = build_parser()
    args = ap.parse_args(raw)
    try:
        return int(args.func(args) or 0)
    except CliError as exc:
        print(f"mxclift: error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("mxclift: interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
