#!/usr/bin/env python3
"""Download and privately validate external author .mxc / community source samples.

The manifest records URLs, SHA-256 hashes and licenses; `.mxc` binaries are
downloaded into a temporary directory, verified, passed to roundtrip_matrix.py
via --sample, and deleted automatically unless --keep-downloads is requested.

Usage:
  python3 work/harness/external_matrix.py
  python3 work/harness/external_matrix.py --name sekka_ysm_q
  python3 work/harness/external_matrix.py --out work/harness/external-matrix

Tier A (`author_export`) downloads a real author-exported .mxc directly.
Tier B (`community_source_baked`) downloads a public modeled source archive
(ysm.json), verifies its SHA-256, bakes it with official MxcCompile into a
temporary .mxc, then runs the same roundtrip matrix; it is never labeled as an
author-exported .mxc.

Exit code is 0 only when every selected sample restores, recompiles cleanly,
and matches either strict/normalized semantic parity or legacy compatibility.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from contextlib import nullcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MATRIX = ROOT / "work/harness/roundtrip_matrix.py"
DEFAULT_MANIFEST = ROOT / "work/harness/external_corpus.json"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["curl", "--fail", "--location", "--retry", "4", "--retry-delay", "2",
           "--connect-timeout", "15", "--max-time", "120", "--speed-limit", "2048", "--speed-time", "20",
           "--silent", "--show-error", "--output", str(dest), url]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=150)
    if proc.returncode != 0:
        raise RuntimeError(f"download failed ({proc.returncode}) for {url}: {proc.stderr[-400:]}")


def safe_extract_zip(zip_path: Path, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest.resolve()
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename.replace("\\", "/")
            if name.startswith("__MACOSX/") or "/__MACOSX/" in name:
                continue
            target = (dest / name).resolve()
            if not target.is_relative_to(dest_resolved):
                raise RuntimeError(f"unsafe zip entry: {info.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
    return dest


def find_source_project(root: Path) -> Path:
    candidates = sorted(root.rglob("ysm.json"), key=lambda p: (len(p.parts), str(p)))
    if not candidates:
        raise RuntimeError("no ysm.json source project found in archive")
    if len(candidates) > 1:
        # Prefer the shallowest project (archive root style); reject ambiguous same-depth trees.
        same_depth = [p for p in candidates if len(p.parts) == len(candidates[0].parts)]
        if len(same_depth) > 1:
            rels = ", ".join(str(p.relative_to(root)) for p in same_depth[:5])
            raise RuntimeError(f"multiple ysm.json source projects found: {rels}")
    return candidates[0].parent


def bake_source_project(name: str, zip_path: Path, dl_dir: Path, sample: dict, log_dir: Path) -> Path:
    """Extract a community source archive and bake it with official MxcCompile."""
    import roundtrip_matrix as RM
    extract_dir = dl_dir / f"_{name}_source"
    if extract_dir.exists():
        shutil.rmtree(extract_dir)
    safe_extract_zip(zip_path, extract_dir)
    project_dir = find_source_project(extract_dir)
    bake_root = dl_dir / f"_{name}_bake"
    bake_logs = log_dir / f"_{name}_bake_logs"
    bake_logs.mkdir(parents=True, exist_ok=True)
    print(f"bake {name} [community_source_baked]: source={project_dir.relative_to(extract_dir)}", flush=True)
    res = RM.run_compile(name, project_dir, bake_root, bake_logs)
    if not res.get("ok"):
        raise RuntimeError(f"MxcCompile failed for source project {name}: {res.get('diag_messages') or res.get('stderr_tail')}")
    mxc_rel = res.get("mxc")
    if not mxc_rel:
        raise RuntimeError(f"MxcCompile produced no .mxc for source project {name}")
    baked = Path(mxc_rel)
    if not baked.is_absolute():
        baked = RM.ROOT / baked
    if not baked.is_file():
        raise RuntimeError(f"baked .mxc missing: {baked}")
    dest = dl_dir / f"{name}.mxc"
    shutil.copyfile(baked, dest)
    baked_info = sample.get("baked") or {}
    actual_sha = sha256_file(dest)
    actual_size = dest.stat().st_size
    if baked_info.get("size") is not None and actual_size != int(baked_info["size"]):
        raise RuntimeError(f"{name}: baked size mismatch: expected {baked_info['size']}, got {actual_size}")
    if baked_info.get("sha256") and actual_sha != str(baked_info["sha256"]).lower():
        raise RuntimeError(f"{name}: baked sha256 mismatch: expected {baked_info['sha256']}, got {actual_sha}")
    print(f"bake {name}: {actual_size} bytes, sha256 {actual_sha} OK", flush=True)
    return dest


def load_samples(path: Path, only: list[str]) -> list[dict]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    samples = raw.get("samples") if isinstance(raw, dict) else raw
    if not isinstance(samples, list) or not samples:
        raise SystemExit(f"manifest has no samples: {path}")
    seen = set()
    out = []
    for i, s in enumerate(samples):
        name = str(s.get("name", "")).strip()
        url = str(s.get("url", "")).strip()
        sha = str(s.get("sha256", "")).strip().lower()
        kind = str(s.get("kind", "author_export")).strip() or "author_export"
        if kind not in ("author_export", "community_source_baked"):
            raise SystemExit(f"manifest sample #{i} has unsupported kind: {kind}")
        if not name or not url or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            raise SystemExit(f"manifest sample #{i} is invalid (name/url/sha256 required)")
        s["kind"] = kind
        if name in seen:
            raise SystemExit(f"duplicate sample name in manifest: {name}")
        seen.add(name)
        if only and name not in only:
            continue
        out.append(s)
    if only:
        missing = sorted(set(only) - {s["name"] for s in out})
        if missing:
            raise SystemExit(f"unknown sample name(s): {', '.join(missing)}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    ap.add_argument("--name", action="append", default=[], help="only validate named sample (repeatable)")
    ap.add_argument("--out", default="", help="keep matrix artifacts in this directory (default: temporary, cleaned)")
    ap.add_argument("--keep-downloads", action="store_true", help="copy downloaded .mxc files into <out>/downloads")
    args = ap.parse_args()

    manifest = Path(args.manifest).expanduser().resolve()
    if not manifest.is_file():
        raise SystemExit(f"manifest not found: {manifest}")
    samples = load_samples(manifest, args.name)
    out_path = Path(args.out).expanduser().resolve() if args.out else None
    if args.keep_downloads and out_path is None:
        raise SystemExit("--keep-downloads requires --out")

    out_ctx = nullcontext(out_path) if out_path else tempfile.TemporaryDirectory(
        prefix="mxclift-external-out-", dir=str(ROOT / "work"))
    dl_ctx = tempfile.TemporaryDirectory(prefix="mxclift-external-dl-", dir=str(ROOT / "work"))
    rc = 1
    with out_ctx as out_raw, dl_ctx as dl_raw:
        out_root = Path(out_raw) if out_path else Path(out_raw)
        dl_dir = Path(dl_raw)
        out_root.mkdir(parents=True, exist_ok=True)
        log_dir = dl_dir / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        paths = []
        source_archives = []
        print(f"manifest: {manifest} ({len(samples)} sample(s))", flush=True)
        for s in samples:
            name = s["name"]
            kind = s.get("kind", "author_export")
            if kind == "author_export":
                dest = dl_dir / f"{name}.mxc"
                print(f"fetch {name} [author_export]: {s['url']}", flush=True)
                download(s["url"], dest)
                actual_sha = sha256_file(dest)
                if s.get("size") is not None and dest.stat().st_size != int(s["size"]):
                    raise SystemExit(f"{name}: size mismatch: expected {s['size']}, got {dest.stat().st_size}")
                if actual_sha != s["sha256"].lower():
                    raise SystemExit(f"{name}: sha256 mismatch: expected {s['sha256']}, got {actual_sha}")
                print(f"verify {name}: {dest.stat().st_size} bytes, sha256 {actual_sha} OK", flush=True)
                paths.append(dest)
            elif kind == "community_source_baked":
                archive = dl_dir / f"{name}.source.zip"
                print(f"fetch {name} [community_source_baked]: {s['url']}", flush=True)
                download(s["url"], archive)
                actual_sha = sha256_file(archive)
                if s.get("size") is not None and archive.stat().st_size != int(s["size"]):
                    raise SystemExit(f"{name}: source size mismatch: expected {s['size']}, got {archive.stat().st_size}")
                if actual_sha != s["sha256"].lower():
                    raise SystemExit(f"{name}: source sha256 mismatch: expected {s['sha256']}, got {actual_sha}")
                print(f"verify {name} source: {archive.stat().st_size} bytes, sha256 {actual_sha} OK", flush=True)
                source_archives.append((name, archive))
                paths.append(bake_source_project(name, archive, dl_dir, s, log_dir))

        run_cmd = [sys.executable, str(MATRIX), "run"]
        for p in paths:
            run_cmd += ["--sample", str(p)]
        run_cmd += ["--out", str(out_root)]
        print("running roundtrip matrix ...", flush=True)
        proc = subprocess.run(run_cmd)
        if proc.returncode != 0:
            raise SystemExit(f"roundtrip_matrix run failed with exit code {proc.returncode}")
        proc = subprocess.run([sys.executable, str(MATRIX), "summary", "--out", str(out_root)])
        if proc.returncode != 0:
            raise SystemExit(f"roundtrip_matrix summary failed with exit code {proc.returncode}")

        agg = json.loads((out_root / "roundtrip_matrix.json").read_text(encoding="utf-8"))
        rows = {r["name"]: r for r in agg.get("rows", [])}
        failed = []
        print("\nexternal validation summary:", flush=True)
        for s in samples:
            name = s["name"]
            row = rows.get(name)
            if row is None:
                print(f"  FAIL {name}: missing row in matrix report")
                failed.append(name)
                continue
            model_path = out_root / "models" / f"{name}.json"
            model = json.loads(model_path.read_text(encoding="utf-8")) if model_path.exists() else {}
            legacy = model.get("legacy_compat")
            unexpected = (legacy or {}).get("unexpected_drifts") or []
            ok = bool(
                row.get("ysmp_ok") and row.get("compile_ok") and row.get("diagnostics") == 0
                and (row.get("overall_semantic_equal") or row.get("compat_semantic_equal"))
                and not unexpected
            )
            if legacy is not None:
                detail = (f"legacy_source={row.get('legacy_source_programs')} "
                          f"compat={row.get('compat_semantic_equal')} "
                          f"unexpected={unexpected}")
            else:
                detail = f"drift={row.get('drift_categories')}"
            print(f"  {'PASS' if ok else 'FAIL'} {name} [{s.get('kind', 'author_export')}]: {detail}", flush=True)
            if not ok:
                failed.append(name)

        if args.keep_downloads:
            kept = out_root / "downloads"
            kept.mkdir(parents=True, exist_ok=True)
            for p in paths:
                shutil.copy2(p, kept / p.name)
            for _name, archive in source_archives:
                shutil.copy2(archive, kept / archive.name)
            print(f"kept downloads (baked .mxc + source archives): {kept}", flush=True)
        if out_path:
            print(f"kept matrix output: {out_root}", flush=True)
        else:
            print("temporary matrix output will be cleaned", flush=True)
        rc = 1 if failed else 0
        if failed:
            print(f"FAILED: {', '.join(failed)}", flush=True)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())