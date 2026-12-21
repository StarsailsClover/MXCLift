#!/usr/bin/env python3
"""批量编译 YSM 3.0-snap2 内置 wine_fox 全部子模型为 .mxc。

可重复执行：每次重新编译到临时目录 work/mxc-all-tmp/<subdir>/，
产物复制为 samples/mxc-all/wine_fox_<subdir>.mxc，
并输出结构化统计 JSON / 中文汇总 MD / SHA256SUMS。

约束：不修改 recon/ysm-src、samples/mxc、work/mxc；不写密钥。
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
sys.path.insert(0, str(WORK))

import mxc_tool  # noqa: E402

JAVA = ROOT / "tools/jdk-21.0.13.1+2/bin/java"
OFFICIAL_JAR = ROOT / "samples/ysm-3.0-snap2-forge+mc1.20.1.jar"
SRC_ROOT = ROOT / "work/models/assets/ysm/builtin/wine_fox"
TMP_ROOT = ROOT / "work/mxc-all-tmp"
OUT_DIR = ROOT / "samples/mxc-all"
OUT_JSON = ROOT / "work/out/compile_all_winefox.json"
OUT_MD = ROOT / "work/out/compile_all_winefox.md"
NATIVE = ROOT / "work/native/META-INF/native/libysm.so"

DETERMINISM_SUBDIRS = {"01_taisho_maid", "07_jk", "22_elf"}
EXISTING_MXC_DIR = ROOT / "samples/mxc"

DIAG_RE = re.compile(r"^\s*diag:\s*(.*)$")
MODELID_RE = re.compile(r"^modelId=(.*)$")
STAGED_RE = re.compile(r"^staged=(.*)$")
DIAGN_RE = re.compile(r"^diagnostics=(\d+)$")
MS_RE = re.compile(r"^ms=(\d+)$")


def build_classpath() -> str:
    jars = sorted(str(p) for p in (WORK / "libs").glob("*.jar"))
    return ":".join(["work/driver/out", str(OFFICIAL_JAR)] + jars)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def source_stats(subdir: Path) -> dict:
    """统计源目录：physics 标志/文件、.molang 数、controller 文件数。"""
    stats = {
        "physics_flag": {},
        "physics_files": [],
        "molang_files": [],
        "molang_count": 0,
        "controller_files": [],
        "controller_refs": [],
    }
    ysm = subdir / "ysm.json"
    if ysm.exists():
        try:
            j = json.loads(ysm.read_text(encoding="utf-8"))
            files = j.get("files") or {}
            for entity in ("player", "projectile", "vehicle"):
                ent = files.get(entity) or {}
                if isinstance(ent, dict) and ent.get("physics") is not None:
                    stats["physics_flag"][entity] = ent["physics"]
            refs = files.get("player", {}).get("animation_controllers") or []
            stats["controller_refs"] = list(refs)
        except Exception as e:  # 解析失败如实记录
            stats["physics_flag"]["error"] = str(e)

    for f in sorted(subdir.rglob("*physics*.json")):
        if f.is_file():
            stats["physics_files"].append(str(f.relative_to(subdir)))

    func_dir = subdir / "functions"
    if func_dir.is_dir():
        stats["molang_files"] = sorted(
            str(f.relative_to(subdir)) for f in func_dir.rglob("*.molang") if f.is_file()
        )
    stats["molang_count"] = len(stats["molang_files"])

    ctrl_dir = subdir / "controller"
    if ctrl_dir.is_dir():
        stats["controller_files"] = sorted(
            str(f.relative_to(subdir)) for f in ctrl_dir.rglob("*") if f.is_file()
        )
    return stats


def parse_stdout(stdout: str) -> dict:
    model_id = staged = None
    diag_count = None
    diags: list[str] = []
    ms = None
    for line in stdout.splitlines():
        m = MODELID_RE.match(line)
        if m:
            model_id = m.group(1).strip()
        m = STAGED_RE.match(line)
        if m:
            staged = m.group(1).strip()
        m = DIAGN_RE.match(line)
        if m:
            diag_count = int(m.group(1))
        m = DIAG_RE.match(line)
        if m:
            diags.append(m.group(1).strip())
        m = MS_RE.match(line)
        if m:
            ms = int(m.group(1))
    return {
        "model_id": model_id,
        "staged": staged,
        "diagnostics_count": diag_count if diag_count is not None else len(diags),
        "diagnostics": diags,
        "elapsed_ms": ms,
    }


def container_stats(raw: bytes) -> dict:
    out: dict = {"parse_error": None, "chunk_count": 0, "blob_count": 0,
                 "render_targets": 0, "kind_distribution": {}, "targets": []}
    try:
        container = mxc_tool.parse_container(raw)
        out["chunk_count"] = len(container["chunks"])
        out["blob_count"] = sum(1 for ch in container["chunks"] if ch.type.startswith("blob-"))
        manifest = mxc_tool.parse_manifest(mxc_tool.find_chunk(container, "manifest").data)
        out["render_targets"] = len(manifest["render_targets"])
        out["kind_distribution"] = dict(Counter(r["kind"] for r in manifest["render_targets"]))
        out["targets"] = [
            {"id": r["target_id"], "kind": r["kind"], "match": r["match"],
             "textures": r["textures"]}
            for r in manifest["render_targets"]
        ]
    except Exception as e:
        out["parse_error"] = f"{type(e).__name__}: {e}"
    return out


def compile_one(subdir: Path) -> dict:
    name = subdir.name
    tmp = TMP_ROOT / name
    if tmp.exists():
        for f in tmp.rglob("*"):
            if f.is_file():
                f.unlink()
    tmp.mkdir(parents=True, exist_ok=True)

    record = {
        "subdir": name,
        "source_dir": str(subdir.relative_to(ROOT)),
        "mxc_path": None,
        "size_bytes": None,
        "sha256": None,
        "modelId": None,
        "staged": None,
        "elapsed_ms": None,
        "diagnostics_count": None,
        "diagnostics": [],
        "success": False,
        "error": None,
        "stdout_tail": [],
        "stderr_tail": [],
        "source": source_stats(subdir),
        "container": {},
    }

    cmd = [str(JAVA), "-cp", build_classpath(), "MxcCompile",
           str(subdir), str(tmp), str(NATIVE)]
    t0 = time.monotonic()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        wall_ms = int((time.monotonic() - t0) * 1000)
        stdout, stderr = proc.stdout, proc.stderr
        info = parse_stdout(stdout)
        record["modelId"] = info["model_id"]
        record["staged"] = info["staged"]
        record["diagnostics_count"] = info["diagnostics_count"]
        record["diagnostics"] = info["diagnostics"]
        record["elapsed_ms"] = info["elapsed_ms"] if info["elapsed_ms"] is not None else wall_ms
        record["stdout_tail"] = stdout.splitlines()[-30:]
        record["stderr_tail"] = stderr.splitlines()[-30:]

        # 定位产物：优先 staged 路径，否则目录内唯一 *.mxc
        staged = info["staged"]
        candidate = Path(staged) if staged else None
        if candidate is None or not candidate.is_file():
            mxc_files = sorted(tmp.rglob("*.mxc"))
            candidate = mxc_files[0] if mxc_files else None

        if proc.returncode != 0:
            record["error"] = f"java exit {proc.returncode}"
        elif candidate is None:
            record["error"] = "no .mxc produced in tmp dir"
        else:
            dest = OUT_DIR / f"wine_fox_{name}.mxc"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(candidate.read_bytes())
            record["mxc_path"] = str(dest.relative_to(ROOT))
            record["size_bytes"] = dest.stat().st_size
            record["sha256"] = sha256_file(dest)
            record["container"] = container_stats(dest.read_bytes())
            record["success"] = True
    except subprocess.TimeoutExpired as e:
        record["error"] = f"timeout after 600s: {e}"
        record["stdout_tail"] = (e.stdout or b"").decode("utf-8", "replace").splitlines()[-30:]
        record["stderr_tail"] = (e.stderr or b"").decode("utf-8", "replace").splitlines()[-30:]
    except Exception as e:
        record["error"] = f"{type(e).__name__}: {e}"

    return record


def determinism_checks(records: list[dict]) -> dict:
    checks: dict = {}
    for r in records:
        if r["subdir"] not in DETERMINISM_SUBDIRS:
            continue
        existing = EXISTING_MXC_DIR / f"wine_fox_{r['subdir']}.mxc"
        entry = {"existing_mxc": str(existing.relative_to(ROOT)), "existing_sha256": None,
                 "rebuilt_sha256": r["sha256"], "byte_identical": None, "note": None}
        if existing.is_file():
            entry["existing_sha256"] = sha256_file(existing)
            entry["byte_identical"] = entry["existing_sha256"] == r["sha256"]
        else:
            entry["note"] = "existing sample missing"
        checks[r["subdir"]] = entry
    return checks


def write_sums(records: list[dict]) -> None:
    lines = []
    for r in records:
        if r["success"]:
            lines.append(f"{r['sha256']}  {Path(r['mxc_path']).name}")
    (OUT_DIR / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_md(records: list[dict], checks: dict) -> None:
    ok = [r for r in records if r["success"]]
    fail = [r for r in records if not r["success"]]
    total_size = sum(r["size_bytes"] or 0 for r in ok)
    lines = [
        "# wine_fox 全量编译汇总（YSM 3.0-snap2 官方编译链）",
        "",
        f"- 模型总数：{len(records)}；成功：{len(ok)}；失败：{len(fail)}",
        f"- 产物总大小：{total_size:,} 字节",
        "",
        "| 模型 | 大小(B) | 渲染目标 | 目标 kind 分布 | blob 数 | 诊断数 | 耗时(ms) |",
        "|---|---:|---:|---|---:|---:|---:|",
    ]
    for r in records:
        c = r["container"] or {}
        kind = ", ".join(f"{k}×{v}" for k, v in (c.get("kind_distribution") or {}).items())
        size = f"{r['size_bytes']:,}" if r["size_bytes"] is not None else "—"
        tgt = c.get("render_targets", "—")
        blob = c.get("blob_count", "—")
        diag = r["diagnostics_count"] if r["diagnostics_count"] is not None else "—"
        ms = r["elapsed_ms"] if r["elapsed_ms"] is not None else "—"
        lines.append(f"| {r['subdir']} | {size} | {tgt} | {kind} | {blob} | {diag} | {ms} |")
    lines += ["", "## 三样本编译确定性对比", ""]
    for sub, ch in checks.items():
        ident = "逐字节一致" if ch["byte_identical"] else ("不一致" if ch["byte_identical"] is False else "—")
        lines.append(f"- `{sub}`：existing `{ch['existing_sha256']}`；rebuilt `{ch['rebuilt_sha256']}`；**{ident}**")
    if fail:
        lines += ["", "## 失败模型", ""]
        for r in fail:
            lines.append(f"- `{r['subdir']}`：{r['error']}")
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    subdirs = sorted(
        (p for p in SRC_ROOT.iterdir() if p.is_dir() and re.match(r"^\d+_", p.name)),
        key=lambda p: int(p.name.split("_", 1)[0]),
    )
    records = [compile_one(p) for p in subdirs]
    checks = determinism_checks(records)

    ok = [r for r in records if r["success"]]
    fail = [r for r in records if not r["success"]]
    report = {
        "meta": {
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S %z"),
            "root": str(ROOT),
            "source_root": str(SRC_ROOT.relative_to(ROOT)),
            "total": len(records),
            "success": len(ok),
            "failed": len(fail),
            "total_size_bytes": sum(r["size_bytes"] or 0 for r in ok),
            "official_jar": str(OFFICIAL_JAR.relative_to(ROOT)),
            "native": str(NATIVE.relative_to(ROOT)),
        },
        "determinism": checks,
        "models": records,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    write_sums(records)
    write_md(records, checks)

    print(f"total={len(records)} success={len(ok)} failed={len(fail)} "
          f"total_size={report['meta']['total_size_bytes']}")
    for r in records:
        print(f"  {'OK ' if r['success'] else 'FAIL'} {r['subdir']:22s} "
              f"size={r['size_bytes']} diag={r['diagnostics_count']} ms={r['elapsed_ms']}")


if __name__ == "__main__":
    main()
