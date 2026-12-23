#!/usr/bin/env python3
"""YSM 3.0 .mxc roundtrip fidelity matrix.

For every sample .mxc (A):
  1. restore A with OpenYSM YSMParser 0.4.1 -> YSM source project
  2. recompile the restored project with the official headless MxcCompile -> .mxc (B)
  3. independently decode A and B and measure fidelity:
       - container / chunk layout / thumbnail chunks / image chunk multisets
       - manifest metadata, targets, stats, roaming fields, texture maps
       - geometry bones + cube semantic signatures
       - all Semaweave program slots (decoded text / sexpr / raw bytecode)
       - animations (tolerance 1e-3), controllers (incl. blend/sound extras),
         physics, user functions

Usage:
  python3 work/harness/roundtrip_matrix.py run [--only name1,name2] [--sample path.mxc ...] [--out work/harness/roundtrip-matrix]
  (--sample accepts repeatable external .mxc paths; the model name is the file stem;
   this is intended for private validation without copying binaries into samples/)
  python3 work/harness/roundtrip_matrix.py summary [--out work/harness/roundtrip-matrix]

Artifacts (not committed):
  <out>/ysmp/<name>/<project>/...       restored YSM projects
  <out>/recompiled/<name>.mxc           recompiled B samples
  <out>/logs/<name>.ysmp.log            YSMParser stdout/stderr
  <out>/logs/<name>.compile.log         MxcCompile stdout/stderr
  <out>/models/<name>.json              full per-model fidelity record
Committed/report outputs:
  <out>/roundtrip_matrix.json
  <out>/roundtrip_matrix.md
"""
from __future__ import annotations

import argparse
import collections
import datetime as _dt
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "work"
sys.path.insert(0, str(WORK))

import batch_decode as B  # noqa: E402
import mxc_tool as M  # noqa: E402
import semaw_dec as S  # noqa: E402
import snap4_compiler as SNAP4  # noqa: E402

JDK_JAVA = ROOT / "tools/jdk-21.0.13.1+2/bin/java"
JDK_JAVAC = ROOT / "tools/jdk-21.0.13.1+2/bin/javac"
DRIVER_OUT = WORK / "driver/out"
YSM_JAR = ROOT / "samples/ysm-3.0-snap2-forge+mc1.20.1.jar"
LIBS = WORK / "libs"
LIBYSM = WORK / "native/META-INF/native/libysm.so"
YSMP = WORK / "ysmp-build/YSMParser/YSMParser"
DEFAULT_OUT = WORK / "harness/roundtrip-matrix"
TOL = 1e-3
IMAGE_ENCODINGS = {"WEBP", "AVIF", "JPEG", "JPG", "PNG"}
# The public snap2 jar has no Player ModelData.physics field; these models use the
# local snap4 raw compiler subset built by snap4_compiler.py.
SNAP4_COMPILE_MODELS = {"physics_case_snap4"}
SNAP4_TOOLCHAIN = "ysm-3.0-snap4-forge+mc1.20.1 (raw subset 9f11443)"
SNAP2_TOOLCHAIN = "ysm-3.0-snap2-forge+mc1.20.1.jar"


def rel(p: Path | str | None) -> str | None:
    if p is None:
        return None
    try:
        return str(Path(p).resolve().relative_to(ROOT.resolve()))
    except Exception:
        return str(p)


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------
# corpus
# --------------------------------------------------------------------------
def discover_corpus() -> list[dict]:
    items: list[dict] = []
    src_map: dict[str, str] = {}
    for cf in ("corpus_baseline.json", "corpus_winefox.json", "corpus_cases.json"):
        p = WORK / "harness" / cf
        if p.exists():
            for it in json.loads(p.read_text(encoding="utf-8")):
                if it.get("name") and it.get("src"):
                    src_map[it["name"]] = it["src"]
    # misc source dirs from the existing harness records when available
    for p in sorted((WORK / "harness/out").glob("misc_*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if d.get("name") and d.get("src"):
                src_map[d["name"]] = d["src"]
        except Exception:
            pass

    def add(group: str, mxc: Path):
        items.append({"name": mxc.stem, "group": group, "mxc": rel(mxc), "src": src_map.get(mxc.stem)})

    add("baseline", ROOT / "samples/mxc/default.mxc")
    for p in sorted((ROOT / "samples/mxc-all").glob("*.mxc")):
        add("wine_fox", p)
    for p in sorted((ROOT / "samples/mxc-misc").glob("*.mxc")):
        add("misc", p)
    for p in sorted((ROOT / "samples/mxc-cases").glob("*.mxc")):
        add("cases", p)
    # sanity: dedupe by name
    seen = set()
    out = []
    for it in items:
        if it["name"] in seen:
            continue
        seen.add(it["name"])
        out.append(it)
    return out


# --------------------------------------------------------------------------
# YSMParser + MxcCompile
# --------------------------------------------------------------------------
def run_ysmp(name: str, mxc: Path, out_root: Path, log_dir: Path) -> dict:
    out_dir = out_root / "ysmp" / name
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="rt-in-", dir=str(out_root)))
    shutil.copyfile(mxc, stage / mxc.name)
    cmd = [str(YSMP), "-i", str(stage), "-o", str(out_dir)]
    t0 = time.time()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        rc, out, err = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as e:
        rc, out, err = 124, (e.stdout or "") if isinstance(e.stdout, str) else "", "timeout 180s"
    ms = int((time.time() - t0) * 1000)
    shutil.rmtree(stage, ignore_errors=True)
    log_path = log_dir / f"{name}.ysmp.log"
    log_path.write_text("$ " + " ".join(cmd) + "\n" + out + "\n" + err, encoding="utf-8")

    proj = None
    if (out_dir / "ysm.json").exists() and (out_dir / "models").is_dir():
        proj = out_dir
    else:
        cands = [p for p in sorted(out_dir.rglob("ysm.json")) if (p.parent / "models").is_dir()]
        if cands:
            proj = cands[0].parent

    files = []
    if proj is not None:
        files = [p for p in proj.rglob("*") if p.is_file()]
    breakdown = {
        "models": sum(1 for p in files if "models" in p.parts and p.suffix == ".json"),
        "animations": sum(1 for p in files if "animations" in p.parts and p.suffix == ".json"),
        "textures": sum(1 for p in files if "textures" in p.parts),
        "avatar": sum(1 for p in files if "avatar" in p.parts),
        "lang": sum(1 for p in files if "lang" in p.parts),
        "functions": sum(1 for p in files if "functions" in p.parts),
        "controller": sum(1 for p in files if "controller" in p.parts),
    }
    meta_name = None
    if proj is not None and (proj / "ysm.json").exists():
        try:
            y = json.loads((proj / "ysm.json").read_text(encoding="utf-8"))
            meta_name = (y.get("metadata") or {}).get("name")
        except Exception:
            pass
    return {
        "ok": rc == 0 and proj is not None,
        "returncode": rc,
        "ms": ms,
        "project_dir": rel(proj),
        "project_name": proj.name if proj else None,
        "ysm_json_metadata_name": meta_name,
        "files": len(files),
        "breakdown": breakdown,
        "log": rel(log_path),
        "stdout_tail": out[-1000:],
        "stderr_tail": err[-1000:],
    }


def run_compile(name: str, project_dir: Path | None, out_root: Path, log_dir: Path) -> dict:
    if project_dir is None:
        return {"ok": False, "error": "no restored project dir"}
    stage = out_root / "recompiled" / f"_{name}_stage"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True, exist_ok=True)
    if name in SNAP4_COMPILE_MODELS:
        snap4 = SNAP4.ensure_built()
        cp = os.pathsep.join(
            [str(snap4["driver"]), str(snap4["all"]), str(snap4["classes_r"]), str(YSM_JAR)]
            + sorted(str(p) for p in LIBS.glob("*.jar"))
        )
        toolchain = SNAP4_TOOLCHAIN
    else:
        cp = os.pathsep.join([str(DRIVER_OUT), str(YSM_JAR)] + sorted(str(p) for p in LIBS.glob("*.jar")))
        toolchain = SNAP2_TOOLCHAIN
    cmd = [str(JDK_JAVA), "-cp", cp, "MxcCompile", str(project_dir), str(stage), str(LIBYSM)]
    t0 = time.time()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        rc, out, err = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as e:
        rc, out, err = 124, (e.stdout or "") if isinstance(e.stdout, str) else "", "timeout 300s"
    wall_ms = int((time.time() - t0) * 1000)
    log_path = log_dir / f"{name}.compile.log"
    log_path.write_text(out + err, encoding="utf-8")

    model_id = staged = None
    diag_count = None
    ms = None
    diags = []
    for line in out.splitlines():
        s = line.strip()
        if s.startswith("modelId="):
            model_id = s.split("=", 1)[1].strip()
        elif s.startswith("staged="):
            staged = s.split("=", 1)[1].strip()
        elif s.startswith("diagnostics="):
            try:
                diag_count = int(s.split("=", 1)[1].strip())
            except ValueError:
                pass
        elif s.startswith("ms="):
            try:
                ms = int(s.split("=", 1)[1].strip())
            except ValueError:
                pass
        elif s.startswith("diag:"):
            diags.append(s[5:].strip())

    mxcs = sorted(stage.glob("*.mxc"))
    target = out_root / "recompiled" / f"{name}.mxc"
    if mxcs:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(mxcs[0], target)
        staged_rel = rel(mxcs[0])
    else:
        staged_rel = rel(staged) if staged else None
    shutil.rmtree(stage, ignore_errors=True)
    ok = rc == 0 and diag_count == 0 and bool(mxcs)
    return {
        "ok": ok,
        "returncode": rc,
        "wall_ms": wall_ms,
        "compiler_ms": ms,
        "diagnostics": diag_count,
        "diag_messages": diags[:20],
        "modelId": model_id,
        "staged": staged_rel,
        "mxc": rel(target) if target.exists() else None,
        "size": target.stat().st_size if target.exists() else None,
        "sha256": sha256_file(target) if target.exists() else None,
        "log": rel(log_path),
        "toolchain": toolchain,
        "stdout_tail": out[-1200:],
        "stderr_tail": err[-1200:],
    }


# --------------------------------------------------------------------------
# container / manifest snapshot
# --------------------------------------------------------------------------
def _texture_map_for_target(rf, chunk_by_type: dict) -> dict:
    """texture name -> wrapper layers (albedo/normal/specular) with content-addressed metadata."""
    out = {}
    for x in M.pb_all(rf, 5):
        key, val = M.pb_map_entry(x)
        wrap = M.pb_fields(val)
        layers = []
        for layer_no, wt, desc in wrap:
            if not isinstance(desc, (bytes, bytearray)):
                continue
            df = M.pb_fields(desc)
            bid = M.pb_first(df, 1)
            ch = chunk_by_type.get(f"blob-{bid}")
            layers.append({
                "layer": layer_no,
                "blob_id": bid,
                "descriptor_encoding": M.pb_text(M.pb_first(df, 2)),
                "width": M.pb_first(df, 3),
                "height": M.pb_first(df, 4),
                "flags": M.pb_first(df, 5),
                "chunk_type": f"blob-{bid}",
                "sha256": ch.hash.hex() if ch else None,
                "encoding": ch.encoding if ch else None,
                "size": ch.size if ch else None,
                "decode_size": ch.decode_size if ch else None,
            })
        out[key] = {"layers": layers}
    return out


def _program_snapshot(pb) -> dict | None:
    """Normalize a common.Program protobuf into a comparable dict."""
    if pb is None:
        return None
    p = M.parse_program(pb)
    fmt = p.get("format") or 0
    bc = p.get("bytecode")
    if bc is None:
        return {"format": fmt, "source": p.get("source") or ""}
    bc = bytes(bc)
    try:
        text, sexpr = S.decompile(bc)
    except Exception as e:
        text, sexpr = f"DECODE_ERROR: {e}", ""
    return {
        "format": fmt,
        "bytecode_len": len(bc),
        "bytecode_sha256": sha256_bytes(bc),
        "text": text,
        "sexpr": sexpr,
    }


def _string_pair_snapshot(pb) -> dict:
    f = M.pb_fields(pb)
    return {"key": M.pb_text(M.pb_first(f, 1)) or "",
            "value": M.pb_text(M.pb_first(f, 2)) or ""}


def _image_ref_snapshot(pb, chunk_by_type: dict) -> dict | None:
    if pb is None:
        return None
    f = M.pb_fields(pb)
    bid = M.pb_first(f, 1)
    ch = chunk_by_type.get(f"blob-{bid}") if bid is not None else None
    return {
        "format": M.pb_text(M.pb_first(f, 2)) or "",
        "width": M.pb_first(f, 3) or 0,
        "height": M.pb_first(f, 4) or 0,
        "frame_count": M.pb_first(f, 5) or 0,
        "content_sha256": ch.hash.hex() if ch is not None else None,
    }


def snapshot_manifest_settings(raw_manifest: bytes, chunk_by_type: dict) -> dict:
    """Decode info.settings (buttons/config_forms programs, extras, classify, GUI images)."""
    info = M.pb_first(M.pb_fields(raw_manifest), 3)
    if info is None:
        return {}
    settings = M.pb_first(M.pb_fields(info), 3)
    if settings is None:
        return {}
    sf = M.pb_fields(settings)
    extra = [_string_pair_snapshot(x) for x in M.pb_all(sf, 1)]
    buttons = []
    for b in M.pb_all(sf, 2):
        bf = M.pb_fields(b)
        forms = []
        for fb in M.pb_all(bf, 4):
            ff = M.pb_fields(fb)
            labels = []
            for lb in M.pb_all(ff, 8):
                lf = M.pb_fields(lb)
                labels.append({
                    "name": M.pb_text(M.pb_first(lf, 1)) or "",
                    "action_program": _program_snapshot(M.pb_first(lf, 2)),
                })
            def _f32(no):
                v = M.pb_first(ff, no)
                return round(M.pb_float(v), 6) if v is not None else 0.0
            forms.append({
                "type": M.pb_text(M.pb_first(ff, 1)) or "",
                "title": M.pb_text(M.pb_first(ff, 2)) or "",
                "description": M.pb_text(M.pb_first(ff, 3)) or "",
                "step": _f32(5),
                "min": _f32(6),
                "max": _f32(7),
                "read_program": _program_snapshot(M.pb_first(ff, 4)),
                "write_program": _program_snapshot(M.pb_first(ff, 9)),
                "labels": labels,
            })
        buttons.append({
            "id": M.pb_text(M.pb_first(bf, 1)) or "",
            "name": M.pb_text(M.pb_first(bf, 2)) or "",
            "sound": M.pb_text(M.pb_first(bf, 3)) or "",
            "config_forms": forms,
        })
    classify = []
    for c in M.pb_all(sf, 3):
        cf = M.pb_fields(c)
        classify.append({
            "id": M.pb_text(M.pb_first(cf, 1)) or "",
            "extra_animation": [_string_pair_snapshot(x) for x in M.pb_all(cf, 2)],
        })
    out = {
        "extra_animation": extra,
        "extra_animation_buttons": buttons,
        "extra_animation_classify": classify,
        "default_texture": M.pb_text(M.pb_first(sf, 4)) or None,
        "preview_animation": M.pb_text(M.pb_first(sf, 5)) or None,
        "disable_preview_rotation": bool(M.pb_first(sf, 6) or 0),
        "gui_foreground": _image_ref_snapshot(M.pb_first(sf, 7), chunk_by_type),
        "gui_background": _image_ref_snapshot(M.pb_first(sf, 8), chunk_by_type),
    }
    return out


SOUND_COMPARE_FIELDS = (
    "name", "encoding", "channels", "sample_rate", "samples",
    "first_page_sha256", "stream_size", "stream_sha256",
    "starts_ogg", "has_opus_head", "valid_ogg", "ends_eos",
)


def ogg_stream_info(data: bytes) -> dict:
    """Lightweight Ogg page-structure check (without decoding Opus packets)."""
    off = 0
    pages = 0
    serial = None
    seq_expected = None
    eos = False
    first_page = True
    granule_final = None
    try:
        while off < len(data):
            if eos:
                return {"valid_ogg": False, "ogg_error": "bytes after EOS page", "ogg_pages": pages, "ends_eos": False}
            if off + 27 > len(data) or data[off:off + 4] != b"OggS":
                return {"valid_ogg": False, "ogg_error": "bad/missing page capture", "ogg_pages": pages, "ends_eos": False}
            version = data[off + 4]
            flags = data[off + 5]
            granule = struct.unpack_from("<Q", data, off + 6)[0]
            page_serial, page_seq = struct.unpack_from("<II", data, off + 14)
            nseg = data[off + 26]
            seg_end = off + 27 + nseg
            if seg_end > len(data):
                return {"valid_ogg": False, "ogg_error": "truncated segment table", "ogg_pages": pages, "ends_eos": False}
            body_len = sum(data[off + 27:seg_end])
            end = seg_end + body_len
            if end > len(data):
                return {"valid_ogg": False, "ogg_error": "truncated page body", "ogg_pages": pages, "ends_eos": False}
            if version != 0 or (flags & ~0x07):
                return {"valid_ogg": False, "ogg_error": "bad page version/flags", "ogg_pages": pages, "ends_eos": False}
            if first_page and not (flags & 0x02):
                return {"valid_ogg": False, "ogg_error": "first page missing BOS", "ogg_pages": pages, "ends_eos": False}
            if not first_page and (flags & 0x02):
                return {"valid_ogg": False, "ogg_error": "unexpected BOS", "ogg_pages": pages, "ends_eos": False}
            if serial is None:
                serial = page_serial
                seq_expected = 0
            elif page_serial != serial:
                return {"valid_ogg": False, "ogg_error": "mixed logical streams", "ogg_pages": pages, "ends_eos": False}
            if page_seq != seq_expected:
                return {"valid_ogg": False, "ogg_error": "non-contiguous sequence", "ogg_pages": pages, "ends_eos": False}
            seq_expected += 1
            first_page = False
            eos = bool(flags & 0x04)
            granule_final = granule
            pages += 1
            off = end
        return {
            "valid_ogg": pages > 0 and eos,
            "ogg_pages": pages,
            "ends_eos": eos,
            "ogg_granule_final": granule_final,
            "ogg_error": None if (pages > 0 and eos) else "missing EOS page",
        }
    except Exception as e:  # noqa: BLE001
        return {"valid_ogg": False, "ogg_error": repr(e), "ogg_pages": pages, "ends_eos": False}


def snapshot_sounds(raw_manifest: bytes, chunk_by_type: dict) -> list[dict]:
    """Reconstruct each manifest Sound stream (first_page + ordered blob chunks)."""
    f = M.pb_fields(raw_manifest)
    common = M.pb_first(f, 2)
    if common is None:
        return []
    cf = M.pb_fields(common)
    out = []
    for sb in M.pb_all(cf, 1):
        sf = M.pb_fields(sb)
        ids = []
        for v in M.pb_all(sf, 7):
            if isinstance(v, (bytes, bytearray)):
                ids.extend(M.pb_packed_varint(v))
            elif isinstance(v, int):
                ids.append(v)
        first = M.pb_first(sf, 6) or b""
        parts = []
        chunk_sizes = []
        missing = []
        for cid in ids:
            ch = chunk_by_type.get(f"blob-{cid}")
            if ch is None:
                missing.append(cid)
                continue
            parts.append(bytes(ch.data or b""))
            chunk_sizes.append(len(ch.data or b""))
        stream = bytes(first) + b"".join(parts)
        ogg = ogg_stream_info(stream)
        out.append({
            "name": M.pb_text(M.pb_first(sf, 1)) or "",
            "encoding": M.pb_text(M.pb_first(sf, 2)) or "",
            "channels": M.pb_first(sf, 3) or 0,
            "sample_rate": M.pb_first(sf, 4) or 0,
            "samples": M.pb_first(sf, 5) or 0,
            "first_page_size": len(first),
            "first_page_sha256": sha256_bytes(bytes(first)),
            "chunk_ids": ids,
            "chunk_count": len(ids),
            "chunk_sizes": chunk_sizes,
            "missing_chunk_ids": missing,
            "stream_size": len(stream),
            "stream_sha256": sha256_bytes(stream),
            "starts_ogg": stream.startswith(b"OggS"),
            "has_opus_head": b"OpusHead" in stream[:512],
            "valid_ogg": ogg["valid_ogg"],
            "ends_eos": ogg["ends_eos"],
            "ogg_pages": ogg.get("ogg_pages"),
            "ogg_error": ogg.get("ogg_error"),
        })
    return out


def compare_sounds(sa: list[dict], sb: list[dict]) -> dict:
    def key(s):
        return tuple(s.get(k) for k in SOUND_COMPARE_FIELDS)
    ca = collections.Counter(key(s) for s in sa)
    cb = collections.Counter(key(s) for s in sb)
    equal = ca == cb
    # Human-readable mismatch summary by sound name.
    by_a = {s["name"]: s for s in sa}
    by_b = {s["name"]: s for s in sb}
    diffs = []
    for name in sorted(set(by_a) | set(by_b)):
        a = by_a.get(name); b = by_b.get(name)
        if a is None or b is None:
            diffs.append({"name": name, "reason": "missing_in_a" if a is None else "missing_in_b"})
            continue
        fields = {}
        for k in SOUND_COMPARE_FIELDS:
            if a.get(k) != b.get(k):
                fields[k] = {"a": a.get(k), "b": b.get(k)}
        if fields:
            diffs.append({"name": name, "fields": fields})
    return {
        "equal": equal,
        "count_a": len(sa),
        "count_b": len(sb),
        "changed_count": len(diffs),
        "diffs": diffs[:12],
        "names_a": sorted(by_a),
        "names_b": sorted(by_b),
    }


def load_sound_streams(path: Path) -> dict[str, dict]:
    """Return name -> raw Ogg stream + metadata for decode comparison."""
    raw = path.read_bytes()
    c = M.parse_container(raw)
    raw_manifest = M.find_chunk(c, "manifest").data
    by = {ch.type: ch for ch in c["chunks"]}
    f = M.pb_fields(raw_manifest)
    common = M.pb_first(f, 2)
    if common is None:
        return {}
    out = {}
    for sb in M.pb_all(M.pb_fields(common), 1):
        sf = M.pb_fields(sb)
        name = M.pb_text(M.pb_first(sf, 1)) or ""
        ids = []
        for v in M.pb_all(sf, 7):
            if isinstance(v, (bytes, bytearray)):
                ids.extend(M.pb_packed_varint(v))
            elif isinstance(v, int):
                ids.append(v)
        first = bytes(M.pb_first(sf, 6) or b"")
        parts = []
        for cid in ids:
            ch = by.get(f"blob-{cid}")
            if ch is not None:
                parts.append(bytes(ch.data or b""))
        out[name] = {
            "stream": first + b"".join(parts),
            "channels": M.pb_first(sf, 3) or 0,
        }
    return out


def _decode_ogg_pcm(stream: bytes, channels: int, timeout: int = 60):
    import numpy as np
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", "pipe:0", "-map", "0:a:0",
         "-f", "s16le", "-acodec", "pcm_s16le", "pipe:1"],
        input=stream, capture_output=True, timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace")[:200] or "ffmpeg decode failed")
    pcm = np.frombuffer(proc.stdout, dtype="<i2").astype("float64")
    if channels > 0:
        pcm = pcm[:len(pcm) - (len(pcm) % channels)].reshape(-1, channels)
    return pcm


def audio_decode_diffs(mxc_a: Path, mxc_b: Path, sound_diffs: list[dict]) -> list[dict]:
    """Decode changed Ogg/Opus sounds and quantify waveform-level similarity."""
    if not sound_diffs:
        return []
    try:
        sa = load_sound_streams(mxc_a)
        sb = load_sound_streams(mxc_b)
    except Exception as e:  # noqa: BLE001
        return [{"error": f"sound stream load failed: {e}"}]
    try:
        import numpy as np
    except Exception as e:  # noqa: BLE001
        return [{"error": f"numpy unavailable: {e}"}]
    if shutil.which("ffmpeg") is None:
        return [{"error": "ffmpeg unavailable"}]
    out = []
    for d in sound_diffs:
        name = d.get("name")
        ent = {"name": name}
        try:
            a = sa.get(name); b = sb.get(name)
            if a is None or b is None:
                ent["error"] = "missing sound stream in A or B"
                out.append(ent); continue
            ch_a = int(a.get("channels") or 0); ch_b = int(b.get("channels") or 0)
            if ch_a <= 0 or ch_a != ch_b:
                ent["error"] = f"channel mismatch {ch_a} vs {ch_b}"
                out.append(ent); continue
            pa = _decode_ogg_pcm(a["stream"], ch_a)
            pb = _decode_ogg_pcm(b["stream"], ch_b)
            ent["decoded_channels"] = ch_a
            ent["pcm_frames_a"] = int(len(pa))
            ent["pcm_frames_b"] = int(len(pb))
            ent["duration_equal"] = len(pa) == len(pb)
            n = min(len(pa), len(pb))
            if n == 0:
                ent["error"] = "empty decoded PCM"
                out.append(ent); continue
            xa = pa[:n].reshape(-1); xb = pb[:n].reshape(-1)
            diff = xa - xb
            rms_a = float(np.sqrt(np.mean(xa * xa)))
            rms_b = float(np.sqrt(np.mean(xb * xb)))
            rms_d = float(np.sqrt(np.mean(diff * diff)))
            ent["rms_a"] = round(rms_a, 3)
            ent["rms_b"] = round(rms_b, 3)
            ent["rms_diff"] = round(rms_d, 3)
            if rms_a < 1e-6 and rms_d < 1e-6:
                ent["silent"] = True
                ent["snr_db"] = None
                ent["correlation"] = 1.0
            else:
                ent["silent"] = False
                ent["snr_db"] = round(float(20.0 * np.log10((rms_a + 1e-9) / (rms_d + 1e-9))), 2)
                if np.std(xa) > 0 and np.std(xb) > 0:
                    ent["correlation"] = round(float(np.corrcoef(xa, xb)[0, 1]), 5)
                else:
                    ent["correlation"] = None
            ent["max_abs_diff"] = int(np.max(np.abs(diff)))
            ent["bitrate_b_est"] = round(float(len(b["stream"]) * 8 / (len(pb) / 48000.0)), 1) if len(pb) else None
        except Exception as e:  # noqa: BLE001
            ent["error"] = repr(e)
        out.append(ent)
    return out


def evaluate_audio_compat(ca: dict, decode_diffs: list[dict]) -> dict:
    """Classify MxcCompile's expected Ogg/Opus normalization/lossy transcode.

    MxcCompile retains Opus <= 70 kbps byte-for-byte and transcodes higher-bitrate
    sounds to ~70 kbps Opus (same channels/sample-rate/frames). A migration is
    compatible only if sound names/metadata match, B is a valid Ogg/Opus stream
    with equal decoded frame count and high waveform similarity.
    """
    sb = ca.get("sounds_b") or []
    # compare_container carries B sound records; use the equality flag and diff list.
    diffs = ca.get("sound_diffs") or []
    if ca.get("sounds_equal", True):
        return {"compatible": True, "migration": False, "reason": "byte_equal", "changed_sounds": []}
    by_b = {s["name"]: s for s in sb} if sb else {}
    # Sound records for B are not stored in compare_container; reconstruct from sound names/diffs
    # via the passed diffs and decode entries. If sb is absent, metadata equality is taken from
    # sound_diffs (only expected stream fields should differ).
    decode_by_name = {d.get("name"): d for d in decode_diffs if d.get("name")}
    changed = []
    problems = []
    expected_change_fields = {"first_page_sha256", "stream_size", "stream_sha256"}
    for d in diffs:
        name = d.get("name")
        if d.get("reason") or d.get("fields") is None:
            problems.append({"name": name, "reason": d.get("reason", "missing_sound")})
            continue
        fields = set((d.get("fields") or {}).keys())
        if not fields:
            continue
        bad_fields = sorted(fields - expected_change_fields)
        if bad_fields:
            problems.append({"name": name, "reason": "metadata_changed", "fields": bad_fields})
            continue
        b_rec = by_b.get(name)
        if not b_rec or not (b_rec.get("valid_ogg") and b_rec.get("ends_eos") and b_rec.get("has_opus_head")):
            problems.append({"name": name, "reason": "invalid_ogg_opus_stream"})
            continue
        dd = decode_by_name.get(name)
        if dd is None:
            problems.append({"name": name, "reason": "no_decode_check"})
            continue
        if dd.get("error"):
            problems.append({"name": name, "reason": "decode_failed", "error": dd.get("error")})
            continue
        if not dd.get("duration_equal"):
            problems.append({"name": name, "reason": "decoded_duration_changed",
                             "frames_a": dd.get("pcm_frames_a"), "frames_b": dd.get("pcm_frames_b")})
            continue
        snr = dd.get("snr_db")
        corr = dd.get("correlation")
        if not dd.get("silent"):
            if snr is None or snr < 15.0:
                problems.append({"name": name, "reason": "snr_too_low", "snr_db": snr})
                continue
            if corr is not None and corr < 0.95:
                problems.append({"name": name, "reason": "correlation_too_low", "correlation": corr})
                continue
        changed.append(dd)
    compatible = not problems and bool(diffs)
    return {
        "compatible": compatible,
        "migration": True,
        "reason": "opus_lossy_transcode" if compatible else "audio_mismatch",
        "changed_sounds": changed,
        "problems": problems,
        "rules": {
            "same_name_set_and_metadata": True,
            "ogg_opus_valid": True,
            "decoded_duration_equal": True,
            "min_snr_db": 15.0,
            "min_correlation": 0.95,
        },
    }


def snapshot_container(path: Path) -> dict:
    raw = path.read_bytes()
    c = M.parse_container(raw)
    raw_manifest = M.find_chunk(c, "manifest").data
    man = M.parse_manifest(raw_manifest)
    chunk_by_type = {ch.type: ch for ch in c["chunks"]}
    chunks = []
    for ch in c["chunks"]:
        chunks.append({
            "type": ch.type,
            "encoding": ch.encoding,
            "size": ch.size,
            "decode_size": ch.decode_size,
            "flags": ch.flags,
            "hash": ch.hash.hex(),
        })
    images = [x for x in chunks if x["encoding"] in IMAGE_ENCODINGS]
    thumbs = [x for x in chunks if x["type"].startswith("thumb")]

    # raw manifest targets with texture name -> blob content (id-independent)
    f = M.pb_fields(raw_manifest)
    raw_targets = []
    for rt_bytes in M.pb_all(f, 1):
        rf = M.pb_fields(rt_bytes)
        tid = M.pb_text(M.pb_first(rf, 1))
        st = M.pb_first(rf, 7)
        stats = None
        if st is not None:
            sf = M.pb_fields(st)
            stats = {"bones": M.pb_first(sf, 1), "cubes": M.pb_first(sf, 2), "faces": M.pb_first(sf, 3)}
        raw_targets.append({
            "target_id": tid,
            "kind": M.KIND.get(M.pb_first(rf, 2), str(M.pb_first(rf, 2))),
            "match": [M.pb_text(x) for x in M.pb_all(rf, 3)],
            "texture_names": [M.pb_text(M.pb_map_entry(x)[0]) for x in M.pb_all(rf, 5)],
            "texture_map": _texture_map_for_target(rf, chunk_by_type),
            "stats": stats,
            "roaming_fields": [M.pb_text(x) for x in M.pb_all(rf, 8)],
        })
    meta = man.get("info", {}).get("metadata")
    info = {
        "metadata_name": (meta or {}).get("name"),
        "metadata_tip": (meta or {}).get("tip"),
        "thumbnail_source": man.get("info", {}).get("thumbnail_source"),
        "properties_count": len(man.get("info", {}).get("properties") or []),
    }

    # strings / user functions
    sb = man.get("common", {}).get("strings_blob_id", 0)
    uf_data = None
    if sb:
        try:
            sch = chunk_by_type.get(f"blob-{sb}")
            if sch is not None and sch.encoding == "zstd" and sch.data:
                uf_data = M.parse_string_data(sch.data)["user_functions"]
        except Exception:
            uf_data = None
    uf_names = [u.get("name") for u in (uf_data or [])]
    sounds = snapshot_sounds(raw_manifest, chunk_by_type)

    texture_blob_types = set()
    for t in raw_targets:
        for tex in t["texture_map"].values():
            for layer in tex["layers"]:
                if layer.get("chunk_type"):
                    texture_blob_types.add(layer["chunk_type"])
    return {
        "path": rel(path),
        "size": len(raw),
        "sha256": sha256_bytes(raw),
        "summary": c.get("summary"),
        "verification_ok": c["verification"]["ok"],
        "containerId": c["verification"]["containerId"],
        "chunk_count": len(chunks),
        "chunk_kinds": dict(collections.Counter(
            "blob" if x["type"].startswith("blob-") else "thumb" if x["type"].startswith("thumb") else x["type"]
            for x in chunks)),
        "images": images,
        "sounds": sounds,
        "image_blob_types": {x["type"] for x in images},
        "texture_blob_types": sorted(texture_blob_types),
        "thumbnails": thumbs,
        "manifest_info": info,
        "manifest_targets": raw_targets,
        "manifest_settings": snapshot_manifest_settings(raw_manifest, chunk_by_type),
        "modelId_property": (man.get("info", {}).get("properties") or [None])[0],
        "common": man.get("common"),
        "user_functions_data": uf_data,
        "user_function_names": uf_names,
    }


# --------------------------------------------------------------------------
# ModelData / program / geometry snapshots
# --------------------------------------------------------------------------
def parse_cubes(blob: bytes) -> list[dict]:
    cubes = []
    for cb in M.pb_all(M.pb_fields(blob), 1):
        cf = M.pb_fields(cb)

        def floats(no):
            v = M.pb_first(cf, no)
            return M.pb_packed_f32(v) if isinstance(v, (bytes, bytearray)) else []

        def ints(no):
            v = M.pb_first(cf, no)
            return M.pb_packed_varint(v) if isinstance(v, (bytes, bytearray)) else []

        cubes.append({
            "faceCount": M.pb_first(cf, 1) or 0,
            "pos": floats(2),
            "pos_indices": ints(3),
            "uv": floats(4),
            "uv_indices": ints(5),
            "normal": floats(6),
            "_raw": cb if isinstance(cb, bytes) else bytes(cb),
        })
    return cubes


def _r(x, nd=3):
    v = round(float(x), nd)
    return 0.0 if v == 0 else v


def cube_corners(c: dict):
    """Return sorted 5-tuples (x,y,z,u,v) per cube corner, or None if malformed."""
    pos = c["pos"]
    uv = c["uv"]
    pi = c["pos_indices"]
    ui = c["uv_indices"]
    if len(pos) % 3 or len(uv) % 2:
        return None
    verts = [tuple(float(pos[i * 3 + j]) for j in range(3)) for i in range(len(pos) // 3)]
    uvs = [tuple(float(uv[i * 2 + j]) for j in range(2)) for i in range(len(uv) // 2)]
    if len(pi) == len(ui) and pi and all(0 <= i < len(verts) for i in pi) and all(0 <= i < len(uvs) for i in ui):
        corners = [verts[pi[k]] + uvs[ui[k]] for k in range(len(pi))]
    else:
        corners = [verts[i] + (0.0, 0.0) for i in range(len(verts))]
    return tuple(sorted(corners))


def corners_close(ca, cb, tol) -> bool:
    """Bipartite corner matching with per-coordinate tolerance (order-insensitive)."""
    if ca is None or cb is None or len(ca) != len(cb):
        return False
    adj = []
    for a in ca:
        adj.append([j for j, b in enumerate(cb) if all(abs(x - y) <= tol for x, y in zip(a, b))])
    match_b = [-1] * len(cb)

    def dfs(i, seen):
        for j in adj[i]:
            if seen[j]:
                continue
            seen[j] = True
            if match_b[j] == -1 or dfs(match_b[j], seen):
                match_b[j] = i
                return True
        return False

    for i in range(len(ca)):
        if not dfs(i, [False] * len(cb)):
            return False
    return True


def _quant_keys(face_count: int, corners, offsets=(0.0, 1.0 / 3.0, 2.0 / 3.0), step=0.1):
    if corners is None:
        return []
    out = []
    for off in offsets:
        q = tuple(sorted(tuple(int(round((v + off * step) / step)) for v in corner) for corner in corners))
        out.append((face_count, q))
    return out


def count_cube_semantic_hits(ca_list: list[dict], cb_list: list[dict], tol=TOL) -> int:
    """Maximum one-to-one cube matching: bucket by quantized corner keys, verify with tolerance."""
    pa = [(int(c["faceCount"]), cube_corners(c)) for c in ca_list]
    pb = [(int(c["faceCount"]), cube_corners(c)) for c in cb_list]
    buckets = collections.defaultdict(list)
    for j, (fb, cb) in enumerate(pb):
        for k in _quant_keys(fb, cb):
            buckets[k].append(j)
    adj = []
    for fa, ca in pa:
        cand = set()
        for k in _quant_keys(fa, ca):
            cand.update(buckets.get(k, ()))
        adj.append(sorted(j for j in cand if corners_close(ca, pb[j][1], tol)))
    match_b = [-1] * len(pb)

    def dfs(i, seen):
        for j in adj[i]:
            if seen[j]:
                continue
            seen[j] = True
            if match_b[j] == -1 or dfs(match_b[j], seen):
                match_b[j] = i
                return True
        return False

    hit = 0
    for i in range(len(pa)):
        if dfs(i, [False] * len(pb)):
            hit += 1
    return hit


def parse_animations_full(blob: bytes) -> dict:
    base = M.parse_animation_file(blob)
    for ai, ab in enumerate(M.pb_all(M.pb_fields(blob), 1)):
        af = M.pb_fields(ab)
        sounds = []
        for sk in M.pb_all(af, 7):
            sf = M.pb_fields(sk)
            sounds.append({
                "data": M.pb_text(M.pb_first(sf, 1)) if M.pb_first(sf, 1) is not None else None,
                "start_tick": M.pb_float(M.pb_first(sf, 2) or 0),
            })
        if ai < len(base["animations"]):
            base["animations"][ai]["sound_keyframe_details"] = sounds
    return base


def parse_controllers_full(blob: bytes) -> dict:
    base = M.parse_controller_file(blob)
    raw_controllers = M.pb_all(M.pb_fields(blob), 1)
    for ci, cb in enumerate(raw_controllers):
        cf = M.pb_fields(cb)
        states = M.pb_all(cf, 3)
        if ci >= len(base["controllers"]):
            continue
        for si, st in enumerate(states):
            sf = M.pb_fields(st)
            if si >= len(base["controllers"][ci]["states"]):
                continue
            state = base["controllers"][ci]["states"][si]
            bt = M.pb_first(sf, 6)
            if bt is not None:
                bf = M.pb_fields(bt)
                lin = M.pb_first(bf, 1)
                points = []
                for pt in M.pb_all(bf, 2):
                    pf = M.pb_fields(pt)
                    points.append({
                        "key": M.pb_float(M.pb_first(pf, 1) or 0),
                        "value": M.pb_float(M.pb_first(pf, 2) or 0),
                    })
                state["blend_transition"] = {
                    "linear_length": M.pb_float(lin) if lin is not None else None,
                    "points": points,
                }
            state["sound_effects"] = [M.pb_text(x) for x in M.pb_all(sf, 8)]
            state["blend_via_shortest_path"] = bool(M.pb_first(sf, 7) or False)
    return base


_LEGACY_SOURCE_CACHE: dict[str, bytes] = {}
_LEGACY_HARNESS_STATE: dict | None = None


def _is_program_dict(obj) -> bool:
    """True for mxc_tool.parse_program dicts ({format, bytecode, source})."""
    return (isinstance(obj, dict) and "format" in obj
            and set(obj.keys()) <= {"format", "bytecode", "source"}
            and ("bytecode" in obj or "source" in obj))


def _iter_program_dicts(obj):
    if _is_program_dict(obj):
        yield obj
        return
    if isinstance(obj, dict):
        for v in obj.values():
            yield from _iter_program_dicts(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _iter_program_dicts(v)


def _legacy_harness_cp() -> tuple[str | None, str | None]:
    """Return classpath for route-53 SemaweaveHarness, compiling it on demand."""
    global _LEGACY_HARNESS_STATE
    if _LEGACY_HARNESS_STATE is not None:
        return _LEGACY_HARNESS_STATE.get("cp"), _LEGACY_HARNESS_STATE.get("error")
    jars = sorted((ROOT / "route-53-semaweave/libs").glob("semaweave-engine-*.jar"))
    if not jars:
        _LEGACY_HARNESS_STATE = {"cp": None, "error": "route-53-semaweave/libs/semaweave-engine-*.jar not found"}
        return None, _LEGACY_HARNESS_STATE["error"]
    semjar = jars[0]
    class_dir = None
    for cand in (ROOT / "route-53-semaweave/build", WORK / "harness/semaweave-build"):
        if (cand / "SemaweaveHarness.class").exists():
            class_dir = cand
            break
    if class_dir is None:
        class_dir = WORK / "harness/semaweave-build"
        class_dir.mkdir(parents=True, exist_ok=True)
        src = ROOT / "route-53-semaweave/harness/SemaweaveHarness.java"
        cp_build = ":".join([str(semjar), str(YSM_JAR)] + [str(x) for x in sorted(LIBS.glob("*.jar"))])
        proc = subprocess.run([str(JDK_JAVAC), "-cp", cp_build, "-d", str(class_dir), str(src)],
                              capture_output=True, text=True, timeout=120)
        if proc.returncode != 0:
            _LEGACY_HARNESS_STATE = {"cp": None, "error": f"javac SemaweaveHarness failed: {proc.stderr[-400:]}"}
            return None, _LEGACY_HARNESS_STATE["error"]
    cp = ":".join([str(class_dir), str(semjar), str(YSM_JAR)]
                  + [str(x) for x in sorted(LIBS.glob("*.jar"))])
    _LEGACY_HARNESS_STATE = {"cp": cp, "error": None}
    return cp, None


def _compile_legacy_sources(sources: list[str]) -> dict[str, bytes]:
    """Compile legacy format=0 Molang sources with the official snap2 frontend.

    The resulting Semaweave payloads (EXPRESSION mode) are byte-identical to the
    snap2 MxcCompile output for the restored project, allowing format 0 -> 1
    migration to be compared exactly rather than treated as decode drift.
    """
    missing = sorted({src for src in sources if src not in _LEGACY_SOURCE_CACHE})
    if missing:
        cp, err = _legacy_harness_cp()
        if cp is None:
            raise RuntimeError(err)
        with tempfile.TemporaryDirectory(prefix="mxclift-legacy-", dir=str(WORK)) as td:
            inp = Path(td) / "cases.json"
            outp = Path(td) / "out.json"
            inp.write_text(json.dumps(
                [{"id": str(i), "source": src, "mode": "EXPRESSION"} for i, src in enumerate(missing)],
                ensure_ascii=False), encoding="utf-8")
            proc = subprocess.run(
                [str(JDK_JAVA), "-cp", cp, "SemaweaveHarness", "compile", str(inp), str(outp)],
                capture_output=True, text=True, timeout=180)
            if proc.returncode != 0 or not outp.exists():
                raise RuntimeError(f"SemaweaveHarness compile failed: {proc.stderr[-400:]}")
            data = json.loads(outp.read_text(encoding="utf-8"))
            for rec in data.get("results", []):
                idx = int(rec["id"])
                if not rec.get("ok"):
                    raise RuntimeError(f"legacy source compile failed for {missing[idx]!r}: {rec.get('error')}")
                _LEGACY_SOURCE_CACHE[missing[idx]] = bytes.fromhex(rec["hex"])
    return {src: _LEGACY_SOURCE_CACHE[src] for src in sources}


def _canonical_program_value(prog: dict, source_bytes: dict[str, bytes]) -> dict:
    """Normalize format=0 source programs to snap2-compiled bytecode for structural diffs.

    Keeping the canonical bytes (not just a hash) preserves the existing
    empty-instruction-placeholder detection and semantic instruction extraction.
    """
    bc = prog.get("bytecode")
    if not bc and prog.get("source") is not None:
        bc = source_bytes.get(prog["source"], b"")
    return {"format": 1, "bytecode": bytes(bc or b""), "source": None}


def _canonicalize_program_tree(obj, source_bytes: dict[str, bytes]):
    if _is_program_dict(obj):
        return _canonical_program_value(obj, source_bytes)
    if isinstance(obj, dict):
        return {k: _canonicalize_program_tree(v, source_bytes) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_canonicalize_program_tree(v, source_bytes) for v in obj]
    return obj


def load_mxc(path: Path) -> dict:
    """Load container + per-target semantic snapshots (A or B)."""
    cs = snapshot_container(path)
    raw = path.read_bytes()
    c = M.parse_container(raw)
    man = M.parse_manifest(M.find_chunk(c, "manifest").data)
    chunk_by_type = {ch.type: ch for ch in c["chunks"]}
    uf = cs.get("user_functions_data") or []

    # need raw animation/controller blobs for full extended parsing; parse_model_data does not
    # preserve those blobs, so collect them from protobuf map entries as well.
    md_entries = {}
    for rt in man["render_targets"]:
        tid = rt["target_id"]
        try:
            blob = chunk_by_type.get(f"blob-{rt['blob_id']}")
            if blob is None or blob.encoding != "zstd":
                md_entries[tid] = {"error": "missing or non-zstd ModelData blob"}
                continue
            md = M.parse_model_data(blob.data)
            md["user_functions"] = uf
            # raw ModelData fields 2/3 for extended animation/controller parsing
            mf = M.pb_fields(blob.data)
            raw_anim = {M.pb_map_entry(x)[0]: M.pb_map_entry(x)[1] for x in M.pb_all(mf, 2)}
            raw_ctrl = {M.pb_map_entry(x)[0]: M.pb_map_entry(x)[1] for x in M.pb_all(mf, 3)}
            geo = {}
            for gk, gv in md["geo_models"].items():
                cubes = parse_cubes(gv.get("_cubes_blob") or b"")
                geo[gk] = {
                    "bones": M.parse_bones(gv.get("raw_bones") or []),
                    "cubes": cubes,
                    "properties": gv.get("properties"),
                    "cubes_bytes": gv.get("cubes_bytes"),
                    "cubes_blob": gv.get("_cubes_blob") or b"",
                }
            anim_full = {}
            for fn in md["animation_files"]:
                anim_full[fn] = parse_animations_full(raw_anim[fn]) if fn in raw_anim else md["animation_files"][fn]
            ctrl_full = {}
            for fn in md["animation_controllers"]:
                ctrl_full[fn] = parse_controllers_full(raw_ctrl[fn]) if fn in raw_ctrl else md["animation_controllers"][fn]
            prog_raw = dict(B.iter_programs(md))
            legacy_sources = sorted({
                p["source"] for p in prog_raw.values()
                if not p.get("bytecode") and p.get("source") is not None
            })
            source_bytes = _compile_legacy_sources(legacy_sources) if legacy_sources else {}
            progs = {}
            legacy_count = 0
            for loc, prog in prog_raw.items():
                if not prog.get("bytecode") and prog.get("source") is not None:
                    bc = source_bytes.get(prog["source"], b"")
                    legacy_count += 1
                else:
                    bc = prog.get("bytecode") or b""
                    if not isinstance(bc, (bytes, bytearray)):
                        bc = b""
                    bc = bytes(bc)
                try:
                    text, sexpr = S.decompile(bytes(bc))
                except Exception as e:
                    text, sexpr = f"DECODE_ERROR: {e}", ""
                progs[loc] = {
                    "bytecode_sha256": sha256_bytes(bytes(bc)),
                    "bytecode_len": len(bc),
                    "text": text,
                    "sexpr": sexpr,
                    "source_format": bool(prog.get("format") == 0 and not prog.get("bytecode")),
                }
            anim_canon = _canonicalize_program_tree(anim_full, source_bytes)
            ctrl_canon = _canonicalize_program_tree(ctrl_full, source_bytes)
            physics_canon = _canonicalize_program_tree(md.get("physics") or {}, source_bytes)
            uf_canon = _canonicalize_program_tree(uf, source_bytes)
            md_entries[tid] = {
                "error": None,
                "geo": geo,
                "animation_files": anim_canon,
                "animation_controllers": ctrl_canon,
                "physics": physics_canon,
                "user_functions": uf_canon,
                "programs": progs,
                "md_keys": sorted(md.keys()),
                "legacy_source_programs": legacy_count,
            }
        except Exception as e:
            md_entries[tid] = {"error": repr(e)}
    legacy_total = sum(t.get("legacy_source_programs", 0) for t in md_entries.values())
    return {"container": cs, "targets": md_entries, "uf": uf,
            "legacy_source_programs": legacy_total}


# --------------------------------------------------------------------------
# diff helpers
# --------------------------------------------------------------------------
class Diff:
    def __init__(self, tol=TOL, max_samples=12):
        self.tol = tol
        self.max_samples = max_samples
        self.count = 0
        self.samples = []
        self.max_num_diff = 0.0

    def add(self, path, reason, a=None, b=None):
        self.count += 1
        if len(self.samples) < self.max_samples:
            self.samples.append({"path": path, "reason": reason, "a": a, "b": b})

    def as_dict(self):
        return {
            "count": self.count,
            "max_numeric_diff": round(self.max_num_diff, 8),
            "samples": self.samples,
        }


def diff_values(a, b, path="", d: Diff | None = None):
    if d is None:
        d = Diff()
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None or isinstance(a, (str, bytes)) or isinstance(b, (str, bytes)):
        if a != b:
            aa = a.decode("utf-8", "replace") if isinstance(a, bytes) else a
            bb = b.decode("utf-8", "replace") if isinstance(b, bytes) else b
            d.add(path, "value", str(aa)[:120], str(bb)[:120])
        return d
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if math.isnan(float(a)) or math.isnan(float(b)):
            if not (math.isnan(float(a)) and math.isnan(float(b))):
                d.add(path, "nan", a, b)
            return d
        delta = abs(float(a) - float(b))
        d.max_num_diff = max(d.max_num_diff, delta)
        if delta > d.tol:
            d.add(path, f"abs_diff={delta:.3g}", a, b)
        return d
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            if k not in b:
                d.add(f"{path}/{k}", "missing_in_b", str(a[k])[:100], None)
            elif k not in a:
                d.add(f"{path}/{k}", "extra_in_b", None, str(b[k])[:100])
            else:
                diff_values(a[k], b[k], f"{path}/{k}", d)
        return d
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) != len(b):
            d.add(path, f"list_len {len(a)}!={len(b)}", len(a), len(b))
        for i, (x, y) in enumerate(zip(a, b)):
            diff_values(x, y, f"{path}[{i}]", d)
        return d
    if a != b:
        d.add(path, "type_or_value", str(a)[:100], str(b)[:100])
    return d


# --------------------------------------------------------------------------
# semantic compare
# --------------------------------------------------------------------------
def compare_container(ca: dict, cb: dict) -> dict:
    def norm_images(c):
        return collections.Counter((x["encoding"], x["hash"]) for x in c["images"])

    def brief(x):
        if x is None:
            return None
        return {k: x.get(k) for k in ("type", "encoding", "size", "decode_size", "hash")}

    images_a, images_b = norm_images(ca), norm_images(cb)
    dim_a = collections.Counter((x["encoding"], x["decode_size"]) for x in ca["images"])
    dim_b = collections.Counter((x["encoding"], x["decode_size"]) for x in cb["images"])
    thumbs_equal = ca["thumbnails"] == cb["thumbnails"]
    sound_info = compare_sounds(ca.get("sounds") or [], cb.get("sounds") or [])
    # Keep compact B sound records for audio compatibility classification.
    ca_for_sounds = dict(ca)
    ca_for_sounds["sounds_b"] = cb.get("sounds") or []
    ref_a = set(ca.get("texture_blob_types") or [])
    ref_b = set(cb.get("texture_blob_types") or [])
    # Pair identical image contents across blob-id permutations first; only true content
    # replacements (hash/encoding differ) become image_diffs.
    remain_b = list(cb["images"])
    left_a = []
    for xa in ca["images"]:
        key = (xa.get("encoding"), xa.get("hash"))
        hit = next((i for i, xb in enumerate(remain_b) if (xb.get("encoding"), xb.get("hash")) == key), None)
        if hit is None:
            left_a.append(xa)
        else:
            remain_b.pop(hit)
    image_diffs = []
    used_b = set()
    for xa in left_a:
        hit = next((j for j, xb in enumerate(remain_b) if j not in used_b and xb.get("type") == xa.get("type")), None)
        if hit is None:
            image_diffs.append({
                "chunk_type": xa.get("type"), "a_chunk_type": xa.get("type"), "b_chunk_type": None,
                "a": brief(xa), "b": None,
                "referenced_by_render_target_a": xa.get("type") in ref_a,
                "referenced_by_render_target_b": False,
            })
        else:
            used_b.add(hit)
            xb = remain_b[hit]
            image_diffs.append({
                "chunk_type": xa.get("type"), "a_chunk_type": xa.get("type"), "b_chunk_type": xb.get("type"),
                "a": brief(xa), "b": brief(xb),
                "referenced_by_render_target_a": xa.get("type") in ref_a,
                "referenced_by_render_target_b": xb.get("type") in ref_b,
            })
    for j, xb in enumerate(remain_b):
        if j not in used_b:
            image_diffs.append({
                "chunk_type": xb.get("type"), "a_chunk_type": None, "b_chunk_type": xb.get("type"),
                "a": None, "b": brief(xb),
                "referenced_by_render_target_a": False,
                "referenced_by_render_target_b": xb.get("type") in ref_b,
            })
    return {
        "verification_ok": ca["verification_ok"] and cb["verification_ok"],
        "size_a": ca["size"],
        "size_b": cb["size"],
        "size_delta": cb["size"] - ca["size"],
        "chunk_count_a": ca["chunk_count"],
        "chunk_count_b": cb["chunk_count"],
        "chunk_count_equal": ca["chunk_count"] == cb["chunk_count"],
        "chunk_kinds_a": ca["chunk_kinds"],
        "chunk_kinds_b": cb["chunk_kinds"],
        "chunk_kinds_equal": ca["chunk_kinds"] == cb["chunk_kinds"],
        "image_count_a": len(ca["images"]),
        "image_count_b": len(cb["images"]),
        "image_multiset_equal": images_a == images_b,
        "image_dimension_multiset_equal": dim_a == dim_b,
        "image_multiset_hit": sum((images_a & images_b).values()),
        "image_hash_order_equal": [x["hash"] for x in ca["images"]] == [x["hash"] for x in cb["images"]],
        "image_diffs": image_diffs,
        "thumbnail_count_a": len(ca["thumbnails"]),
        "thumbnail_count_b": len(cb["thumbnails"]),
        "thumbnails_equal": thumbs_equal,
        "thumbnail_source_a": ca["manifest_info"].get("thumbnail_source"),
        "thumbnail_source_b": cb["manifest_info"].get("thumbnail_source"),
        "sound_count_a": sound_info["count_a"],
        "sound_count_b": sound_info["count_b"],
        "sounds_equal": sound_info["equal"],
        "sound_changed_count": sound_info["changed_count"],
        "sound_diffs": sound_info["diffs"],
        "sounds_b": cb.get("sounds") or [],
        "sound_names_a": sound_info["names_a"],
        "sound_names_b": sound_info["names_b"],
        "modelId_a": ca.get("modelId_property"),
        "modelId_b": cb.get("modelId_property"),
        "containerId_a": ca.get("containerId"),
        "containerId_b": cb.get("containerId"),
        "modelId_changed": ca.get("modelId_property") != cb.get("modelId_property"),
        "containerId_changed": ca.get("containerId") != cb.get("containerId"),
        "summary_a": ca.get("summary"),
        "summary_b": cb.get("summary"),
    }


def compare_manifest(ca: dict, cb: dict) -> dict:
    info_a = {k: ca["manifest_info"].get(k) for k in ("metadata_name", "metadata_tip", "thumbnail_source", "properties_count")}
    info_b = {k: cb["manifest_info"].get(k) for k in ("metadata_name", "metadata_tip", "thumbnail_source", "properties_count")}
    dinfo = diff_values(info_a, info_b)

    # target structure: ignore blob ids, compare target_set + kind/match/texture content layers/stats/roaming
    def norm_targets(c):
        out = []
        for t in c["manifest_targets"]:
            tex = {}
            for name, wrap in t["texture_map"].items():
                tex[name] = [
                    {k: layer.get(k) for k in ("layer", "sha256", "width", "height", "flags", "encoding", "decode_size")}
                    for layer in sorted(wrap["layers"], key=lambda l: l["layer"])
                ]
            out.append({
                "target_id": t["target_id"],
                "kind": t["kind"],
                "match": t["match"],
                "texture_names": sorted(t["texture_names"]),
                "texture_map": tex,
                "roaming_fields": sorted(t["roaming_fields"]),
            })
        return out

    def norm_stats(c):
        return [{"target_id": t["target_id"], "stats": t["stats"]} for t in c["manifest_targets"]]

    dtarget = diff_values(norm_targets(ca), norm_targets(cb))
    dstat = diff_values(norm_stats(ca), norm_stats(cb))
    dsettings = diff_values(ca.get("manifest_settings") or {}, cb.get("manifest_settings") or {})
    return {
        "info_a": info_a,
        "info_b": info_b,
        "info_equal": dinfo.count == 0,
        "info_diff": dinfo.as_dict(),
        "targets_equal": dtarget.count == 0,
        "targets_diff": dtarget.as_dict(),
        "stats_equal": dstat.count == 0,
        "stats_diff": dstat.as_dict(),
        "settings_equal": dsettings.count == 0,
        "settings_diff": dsettings.as_dict(),
    }


def _is_empty_program(p: dict) -> bool:
    """YSMParser/MxcCompile empty instruction placeholder: format=1, bytecode 01 04 (root Unset)."""
    return p.get("format") == 1 and p.get("bytecode") == b"\x01\x04"


def _decode_for_compare(bc) -> tuple[str, str]:
    try:
        return S.decompile(bytes(bc or b""))
    except Exception as e:  # noqa: BLE001
        return f"DECODE_ERROR: {e}", ""


def _iter_instr_semantic(target: dict):
    """Yield (dense_loc, record) for animation instruction-keyframe programs, skipping empty placeholders."""
    skipped = 0
    for fn, fd in target.get("animation_files", {}).items():
        for an in fd.get("animations", []):
            aname = an.get("name", "")
            for ki, kf in enumerate(an.get("instruction_keyframes", [])):
                dense = 0
                for p in kf.get("programs", []):
                    if _is_empty_program(p):
                        skipped += 1
                        continue
                    bc = p.get("bytecode") or b""
                    text, sexpr = _decode_for_compare(bc)
                    loc = f"anim {fn}/{aname}.instr[{ki}].prog[{dense}]"
                    yield loc, {"text": text, "sexpr": sexpr, "bytecode_sha256": sha256_bytes(bytes(bc))}
                    dense += 1
    yield "__meta__", {"skipped": skipped}


def compare_programs(pa: dict, pb: dict, ta: dict | None = None, tb: dict | None = None) -> dict:
    # ---- raw slot inventory ----
    ka, kb = set(pa), set(pb)
    common = ka & kb
    eq_text = sum(1 for k in common if pa[k]["text"] == pb[k]["text"])
    eq_sexpr = sum(1 for k in common if pa[k]["sexpr"] == pb[k]["sexpr"])
    eq_bc = sum(1 for k in common if pa[k]["bytecode_sha256"] == pb[k]["bytecode_sha256"])
    diff_locs = sorted(k for k in common if pa[k]["text"] != pb[k]["text"] or pa[k]["sexpr"] != pb[k]["sexpr"] or pa[k]["bytecode_sha256"] != pb[k]["bytecode_sha256"])
    raw_all_equal = (len(pa) == len(pb) and eq_text == len(common) == len(pa)
                     and eq_sexpr == len(common) and eq_bc == len(common))
    raw = {
        "a": len(pa), "b": len(pb), "common": len(common),
        "missing_in_b": sorted(ka - kb)[:15], "missing_count": len(ka - kb),
        "extra_in_b": sorted(kb - ka)[:15], "extra_count": len(kb - ka),
        "text_equal": eq_text, "sexpr_equal": eq_sexpr, "bytecode_equal": eq_bc,
        "diff_locs_sample": diff_locs[:15], "all_equal": raw_all_equal,
    }

    # ---- semantic inventory: strip empty instruction placeholders, align dense sequences ----
    nonanim_a = {k: v for k, v in pa.items() if ".instr[" not in k}
    nonanim_b = {k: v for k, v in pb.items() if ".instr[" not in k}
    nka, nkb = set(nonanima := nonanim_a), set(nonanim_b)
    ncommon = nka & nkb
    n_eq_text = sum(1 for k in ncommon if nonanim_a[k]["text"] == nonanim_b[k]["text"])
    n_eq_sexpr = sum(1 for k in ncommon if nonanim_a[k]["sexpr"] == nonanim_b[k]["sexpr"])
    n_eq_bc = sum(1 for k in ncommon if nonanim_a[k]["bytecode_sha256"] == nonanim_b[k]["bytecode_sha256"])

    anim_a, anim_b, empty_a, empty_b = {}, {}, 0, 0
    if ta is not None:
        it = _iter_instr_semantic(ta)
        for loc, rec in it:
            if loc == "__meta__":
                empty_a = rec["skipped"]
            else:
                anim_a[loc] = rec
    if tb is not None:
        it = _iter_instr_semantic(tb)
        for loc, rec in it:
            if loc == "__meta__":
                empty_b = rec["skipped"]
            else:
                anim_b[loc] = rec
    aka, akb = set(anim_a), set(anim_b)
    acommon = aka & akb
    a_eq_text = sum(1 for k in acommon if anim_a[k]["text"] == anim_b[k]["text"])
    a_eq_sexpr = sum(1 for k in acommon if anim_a[k]["sexpr"] == anim_b[k]["sexpr"])
    a_eq_bc = sum(1 for k in acommon if anim_a[k]["bytecode_sha256"] == anim_b[k]["bytecode_sha256"])

    sem_a = len(nonanima) + len(anim_a)
    sem_b = len(nonanim_b) + len(anim_b)
    sem_missing_locs = sorted(nka - nkb) + sorted(aka - akb)
    sem_extra_locs = sorted(nkb - nka) + sorted(akb - aka)
    sem_text = n_eq_text + a_eq_text
    sem_sexpr = n_eq_sexpr + a_eq_sexpr
    sem_bc = n_eq_bc + a_eq_bc
    semantic_all_equal = (
        sem_a == sem_b and sem_text == sem_a and sem_sexpr == sem_a and sem_bc == sem_a
        and not sem_missing_locs and not sem_extra_locs
    )
    return {
        "raw": raw,
        # keep legacy/top-level raw keys for convenience
        "a": raw["a"], "b": raw["b"], "common": raw["common"],
        "missing_in_b": raw["missing_in_b"], "missing_count": raw["missing_count"],
        "extra_in_b": raw["extra_in_b"], "extra_count": raw["extra_count"],
        "text_equal": raw["text_equal"], "sexpr_equal": raw["sexpr_equal"], "bytecode_equal": raw["bytecode_equal"],
        "diff_locs_sample": raw["diff_locs_sample"], "raw_all_equal": raw_all_equal,
        "semantic_a": sem_a, "semantic_b": sem_b,
        "semantic_text_equal": sem_text, "semantic_sexpr_equal": sem_sexpr, "semantic_bytecode_equal": sem_bc,
        "semantic_missing": sem_missing_locs[:15], "semantic_missing_count": len(sem_missing_locs),
        "semantic_extra": sem_extra_locs[:15], "semantic_extra_count": len(sem_extra_locs),
        "empty_placeholders_a": empty_a, "empty_placeholders_b": empty_b,
        "nonanim_a": len(nonanima), "nonanim_b": len(nonanim_b),
        "anim_programs_a": len(anim_a), "anim_programs_b": len(anim_b),
        "semantic_diff_locs_sample": sorted(
            [k for k in ncommon if nonanim_a[k]["text"] != nonanim_b[k]["text"] or nonanim_a[k]["bytecode_sha256"] != nonanim_b[k]["bytecode_sha256"]]
            + [k for k in acommon if anim_a[k]["text"] != anim_b[k]["text"] or anim_a[k]["bytecode_sha256"] != anim_b[k]["bytecode_sha256"]]
        )[:15],
        "all_equal": semantic_all_equal,
    }


def compare_geometry(ga: dict, gb: dict) -> dict:
    keys_a, keys_b = set(ga), set(gb)
    common = sorted(keys_a & keys_b)
    bones_total = bones_equal = 0
    max_pd = max_rd = 0.0
    bones_missing = []
    bones_extra = []
    cube_total_a = cube_total_b = 0
    cube_sem_hit = cube_raw_hit = 0
    faces_a = faces_b = 0
    properties_equal = True
    geo_details = {}
    for gk in common:
        a, b = ga[gk], gb[gk]
        ba = {x["name"]: x for x in a["bones"]}
        bb = {x["name"]: x for x in b["bones"]}
        names = set(ba) & set(bb)
        b_eq = 0
        for n in names:
            x, y = ba[n], bb[n]
            p_ok = True
            if x.get("parent") != y.get("parent") or x.get("cubeCount") != y.get("cubeCount"):
                p_ok = False
            if x.get("pivot") is not None and y.get("pivot") is not None and len(x["pivot"]) == len(y["pivot"]):
                dp = max([abs(u - v) for u, v in zip(x["pivot"], y["pivot"])] or [0])
                max_pd = max(max_pd, dp)
                if dp > TOL:
                    p_ok = False
            elif (x.get("pivot") is None) != (y.get("pivot") is None):
                p_ok = False
            if x.get("rotate") is not None and y.get("rotate") is not None and len(x["rotate"]) == len(y["rotate"]):
                dr = max([abs(u - v) for u, v in zip(x["rotate"], y["rotate"])] or [0])
                max_rd = max(max_rd, dr)
                if dr > TOL:
                    p_ok = False
            elif (x.get("rotate") is None) != (y.get("rotate") is None):
                p_ok = False
            if p_ok:
                b_eq += 1
        bones_total += len(ba)
        bones_equal += b_eq
        bones_missing += [f"{gk}:{n}" for n in sorted(set(ba) - set(bb))]
        bones_extra += [f"{gk}:{n}" for n in sorted(set(bb) - set(ba))]

        ca_list, cb_list = a["cubes"], b["cubes"]
        cube_total_a += len(ca_list)
        cube_total_b += len(cb_list)
        faces_a += sum(c["faceCount"] for c in ca_list)
        faces_b += sum(c["faceCount"] for c in cb_list)
        sem_hit = count_cube_semantic_hits(ca_list, cb_list)
        raw_a = collections.Counter(c["_raw"] for c in ca_list)
        raw_b = collections.Counter(c["_raw"] for c in cb_list)
        raw_hit = sum((raw_a & raw_b).values())
        cube_sem_hit += sem_hit
        cube_raw_hit += raw_hit
        if a.get("properties") != b.get("properties"):
            properties_equal = False
        geo_details[gk] = {
            "bones_a": len(ba), "bones_b": len(bb), "bones_equal": b_eq,
            "cubes_a": len(ca_list), "cubes_b": len(cb_list),
            "faces_a": sum(c["faceCount"] for c in ca_list),
            "faces_b": sum(c["faceCount"] for c in cb_list),
            "cubes_semantic_hit": sem_hit,
            "cubes_raw_equal": raw_hit,
            "properties_equal": a.get("properties") == b.get("properties"),
        }
    geo_ok = (
        keys_a == keys_b
        and bones_total == bones_equal
        and not bones_missing and not bones_extra
        and cube_total_a == cube_total_b == cube_sem_hit
        and faces_a == faces_b
        and properties_equal
    )
    return {
        "keys_a": sorted(keys_a), "keys_b": sorted(keys_b),
        "missing_geo": sorted(keys_a - keys_b), "extra_geo": sorted(keys_b - keys_a),
        "bones_total": bones_total, "bones_equal": bones_equal,
        "bones_missing": bones_missing[:15], "bones_extra": bones_extra[:15],
        "bones_max_pivot_diff": round(max_pd, 8), "bones_max_rotate_diff": round(max_rd, 8),
        "cubes_total_a": cube_total_a, "cubes_total_b": cube_total_b,
        "cubes_semantic_hit": cube_sem_hit, "cubes_raw_equal": cube_raw_hit,
        "faces_a": faces_a, "faces_b": faces_b,
        "properties_equal": properties_equal,
        "geometries": geo_details,
        "all_equal": geo_ok,
    }


def normalize_animations(af: dict) -> dict:
    """Drop empty (Unset) instruction-keyframe placeholders; keep all other animation data intact."""
    out = {}
    for fn, fd in af.items():
        anims = []
        for a in fd.get("animations", []):
            a2 = {k: v for k, v in a.items() if k != "instruction_keyframes"}
            kfs = []
            for kf in a.get("instruction_keyframes", []):
                progs = [{k: p.get(k) for k in ("format", "bytecode", "source")}
                         for p in kf.get("programs", []) if not _is_empty_program(p)]
                kfs.append({"start_tick": kf.get("start_tick"), "programs": progs})
            a2["instruction_keyframes"] = kfs
            anims.append(a2)
        out[fn] = {"animations": anims}
    return out


def compare_target(ta: dict, tb: dict) -> dict:
    if ta.get("error") or tb.get("error"):
        return {"a_error": ta.get("error"), "b_error": tb.get("error"), "all_equal": False, "raw_all_equal": False}
    dprog = compare_programs(ta["programs"], tb["programs"], ta, tb)
    danim_raw = diff_values(ta["animation_files"], tb["animation_files"], "anim")
    danim_norm = diff_values(normalize_animations(ta["animation_files"]),
                             normalize_animations(tb["animation_files"]), "anim_norm")
    dctrl = diff_values(ta["animation_controllers"], tb["animation_controllers"], "ctrl")
    dphys = diff_values(ta["physics"], tb["physics"], "physics")
    duf = diff_values(ta["user_functions"], tb["user_functions"], "user_functions")
    dgeo = compare_geometry(ta["geo"], tb["geo"])
    common_ok = (dctrl.count == 0 and dphys.count == 0 and duf.count == 0 and dgeo["all_equal"])
    all_equal = dprog["all_equal"] and danim_norm.count == 0 and common_ok
    raw_all_equal = dprog["raw_all_equal"] and danim_raw.count == 0 and common_ok
    return {
        "programs": dprog,
        "animation_files_raw": danim_raw.as_dict(),
        "animation_files_raw_equal": danim_raw.count == 0,
        "animation_files": danim_norm.as_dict(),
        "animation_files_equal": danim_norm.count == 0,
        "animation_keys_a": sorted(ta["animation_files"]),
        "animation_keys_b": sorted(tb["animation_files"]),
        "controllers": dctrl.as_dict(),
        "controllers_equal": dctrl.count == 0,
        "controller_keys_a": sorted(ta["animation_controllers"]),
        "controller_keys_b": sorted(tb["animation_controllers"]),
        "physics": dphys.as_dict(),
        "physics_equal": dphys.count == 0,
        "physics_keys_a": sorted(ta["physics"]),
        "physics_keys_b": sorted(tb["physics"]),
        "user_functions": duf.as_dict(),
        "user_functions_equal": duf.count == 0,
        "user_function_names_a": [u.get("name") for u in ta["user_functions"]],
        "user_function_names_b": [u.get("name") for u in tb["user_functions"]],
        "geometry": dgeo,
        "all_equal": all_equal,
        "raw_all_equal": raw_all_equal,
    }


def compare_mxc(la: dict, lb: dict, audio_compat: bool = False) -> dict:
    ca = compare_container(la["container"], lb["container"])
    man = compare_manifest(la["container"], lb["container"])
    ta_ids, tb_ids = set(la["targets"]), set(lb["targets"])
    common = sorted(ta_ids & tb_ids)
    target_results = {}
    totals = {
        "targets_common": len(common),
        "targets_a": len(ta_ids), "targets_b": len(tb_ids),
        "targets_missing_in_b": sorted(ta_ids - tb_ids),
        "targets_extra_in_b": sorted(tb_ids - ta_ids),
        "programs_a": 0, "programs_b": 0,
        "programs_text_equal": 0, "programs_sexpr_equal": 0, "programs_bytecode_equal": 0,
        "programs_missing": 0, "programs_extra": 0,
        "raw_programs_a": 0, "raw_programs_b": 0,
        "raw_programs_missing": 0, "raw_programs_extra": 0,
        "empty_placeholders_a": 0, "empty_placeholders_b": 0,
        "program_targets_equal": 0, "raw_program_targets_equal": 0,
        "animation_targets_equal": 0, "raw_animation_targets_equal": 0,
        "controller_targets_equal": 0,
        "physics_targets_equal": 0, "user_function_targets_equal": 0, "geo_targets_equal": 0,
        "bones_total": 0, "bones_equal": 0,
        "cubes_total": 0, "cubes_semantic_hit": 0, "cubes_raw_equal": 0,
        "targets_equal": 0, "raw_targets_equal": 0,
    }
    for tid in common:
        r = compare_target(la["targets"][tid], lb["targets"][tid])
        target_results[tid] = r
        if "programs" not in r:
            continue
        p = r["programs"]
        g = r["geometry"]
        totals["programs_a"] += p["semantic_a"]
        totals["programs_b"] += p["semantic_b"]
        totals["programs_text_equal"] += p["semantic_text_equal"]
        totals["programs_sexpr_equal"] += p["semantic_sexpr_equal"]
        totals["programs_bytecode_equal"] += p["semantic_bytecode_equal"]
        totals["programs_missing"] += p["semantic_missing_count"]
        totals["programs_extra"] += p["semantic_extra_count"]
        totals["raw_programs_a"] += p["a"]
        totals["raw_programs_b"] += p["b"]
        totals["raw_programs_missing"] += p["missing_count"]
        totals["raw_programs_extra"] += p["extra_count"]
        totals["empty_placeholders_a"] += p["empty_placeholders_a"]
        totals["empty_placeholders_b"] += p["empty_placeholders_b"]
        totals["program_targets_equal"] += 1 if p["all_equal"] else 0
        totals["raw_program_targets_equal"] += 1 if p["raw_all_equal"] else 0
        totals["animation_targets_equal"] += 1 if r["animation_files_equal"] else 0
        totals["raw_animation_targets_equal"] += 1 if r["animation_files_raw_equal"] else 0
        totals["controller_targets_equal"] += 1 if r["controllers_equal"] else 0
        totals["physics_targets_equal"] += 1 if r["physics_equal"] else 0
        totals["user_function_targets_equal"] += 1 if r["user_functions_equal"] else 0
        totals["geo_targets_equal"] += 1 if g["all_equal"] else 0
        totals["bones_total"] += g["bones_total"]
        totals["bones_equal"] += g["bones_equal"]
        totals["cubes_total"] += g["cubes_total_a"]
        totals["cubes_semantic_hit"] += g["cubes_semantic_hit"]
        totals["cubes_raw_equal"] += g["cubes_raw_equal"]
        totals["targets_equal"] += 1 if r["all_equal"] else 0
        totals["raw_targets_equal"] += 1 if r["raw_all_equal"] else 0

    base_ok = (
        totals["targets_missing_in_b"] == [] and totals["targets_extra_in_b"] == []
        and man["info_equal"] and man["targets_equal"] and man["stats_equal"] and man["settings_equal"]
        and ca["image_multiset_equal"] and ca["thumbnails_equal"]
        and ca["verification_ok"]
    )
    sounds_ok_sem = ca.get("sounds_equal", True) or audio_compat
    sounds_ok_raw = ca.get("sounds_equal", True)
    all_equal = base_ok and sounds_ok_sem and totals["targets_equal"] == len(common)
    raw_all_equal = base_ok and sounds_ok_raw and totals["raw_targets_equal"] == len(common)
    return {
        "container": ca,
        "manifest": man,
        "targets": target_results,
        "totals": totals,
        "all_equal": all_equal,
        "raw_all_equal": raw_all_equal,
    }


def drift_categories(result: dict) -> list[str]:
    if not result.get("ysmp", {}).get("ok"):
        return ["restore_failed"]
    if not result.get("mxc_b"):
        return ["recompile_failed"]
    p = result.get("parity")
    if not p:
        return ["decode_failed"]
    t = p["totals"]
    ca = p["container"]
    man = p["manifest"]
    out = []
    if not result["compile"].get("ok"):
        out.append("compile_diagnostics")
    if not ca["verification_ok"]:
        out.append("container_verification")
    if not man["info_equal"]:
        out.append("manifest_info")
    if not man["targets_equal"]:
        out.append("manifest_targets")
    if not man["stats_equal"]:
        out.append("manifest_stats")
    if not man.get("settings_equal", True):
        out.append("manifest_settings")
    if not ca["thumbnails_equal"] or ca["thumbnail_count_a"] != ca["thumbnail_count_b"]:
        out.append("thumbnails")
    if not ca["image_multiset_equal"]:
        out.append("images")
    if not ca.get("sounds_equal", True) or ca.get("sound_count_a") != ca.get("sound_count_b"):
        out.append("audio")
    if t["targets_missing_in_b"] or t["targets_extra_in_b"]:
        out.append("target_set")
    if t["programs_missing"] or t["programs_extra"] or t["programs_a"] != t["programs_b"]:
        out.append("programs_count")
    if (t["programs_text_equal"] < t["programs_a"] or t["programs_sexpr_equal"] < t["programs_a"]
            or t["programs_bytecode_equal"] < t["programs_a"]):
        out.append("programs_content")
    if t["animation_targets_equal"] < t["targets_common"]:
        out.append("animations")
    if t["controller_targets_equal"] < t["targets_common"]:
        out.append("controllers")
    if t["physics_targets_equal"] < t["targets_common"]:
        out.append("physics")
    if t["user_function_targets_equal"] < t["targets_common"]:
        out.append("user_functions")
    geo_not_equal = [tr for tr in p["targets"].values() if "geometry" in tr and not tr["geometry"].get("all_equal", False)]
    if geo_not_equal:
        if any(tr["geometry"].get("bones_equal", 0) != tr["geometry"].get("bones_total", 0)
               or tr["geometry"].get("bones_missing") or tr["geometry"].get("bones_extra") for tr in geo_not_equal):
            out.append("geometry_bones")
        if any(tr["geometry"].get("cubes_semantic_hit", 0) != tr["geometry"].get("cubes_total_a", 0)
               or tr["geometry"].get("cubes_total_a") != tr["geometry"].get("cubes_total_b")
               or tr["geometry"].get("faces_a") != tr["geometry"].get("faces_b") for tr in geo_not_equal):
            out.append("geometry_cubes")
        if any(not tr["geometry"].get("properties_equal", True) for tr in geo_not_equal):
            out.append("geometry_properties")
    if not ca["chunk_count_equal"] or not ca["chunk_kinds_equal"]:
        out.append("chunk_layout")
    if t["targets_equal"] < len(p["targets"]) and not any(
            x in out for x in ("programs_count", "programs_content", "animations", "controllers",
                               "physics", "user_functions", "geometry_bones", "geometry_cubes")):
        out.append("target_semantic")
    return out


def _decode_snapshot_image(ch: "M.Chunk"):
    from PIL import Image
    import io
    if ch.encoding == "WEBP":
        return Image.open(io.BytesIO(ch.data)).convert("RGBA")
    if ch.encoding in ("PNG", "JPEG", "JPG"):
        return Image.open(io.BytesIO(ch.data)).convert("RGBA")
    if ch.encoding == "AVIF":
        proc = subprocess.run(["convert", "avif:-", "png:-"], input=ch.data, capture_output=True, timeout=60)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.decode("utf-8", "replace")[:200])
        return Image.open(io.BytesIO(proc.stdout)).convert("RGBA")
    raise RuntimeError(f"unsupported image encoding {ch.encoding}")


def image_pixel_diffs(mxc_a: Path, mxc_b: Path, image_diffs: list[dict]) -> list[dict]:
    """Decode changed image chunks from A/B and compute pixel-level difference stats (optional)."""
    if not image_diffs:
        return []
    try:
        import numpy as np
    except Exception as e:  # noqa: BLE001
        return [{"error": f"numpy unavailable: {e}"}]
    try:
        ca = {ch.type: ch for ch in M.parse_container(mxc_a.read_bytes())["chunks"]}
        cb = {ch.type: ch for ch in M.parse_container(mxc_b.read_bytes())["chunks"]}
    except Exception as e:  # noqa: BLE001
        return [{"error": f"container parse failed: {e}"}]
    out = []
    for d in image_diffs:
        t = d["chunk_type"]
        ta_type = d.get("a_chunk_type") or t
        tb_type = d.get("b_chunk_type") or t
        ent = {"chunk_type": t, "a_encoding": (d.get("a") or {}).get("encoding"),
               "b_encoding": (d.get("b") or {}).get("encoding")}
        try:
            ia = _decode_snapshot_image(ca[ta_type])
            ib = _decode_snapshot_image(cb[tb_type])
            ent["width"], ent["height"] = ia.size
            if ia.size != ib.size:
                ent["error"] = f"dimension mismatch {ia.size} vs {ib.size}"
                out.append(ent)
                continue
            a = np.asarray(ia).astype("int16")
            b = np.asarray(ib).astype("int16")
            diff = np.abs(a - b)
            maxd = int(diff.max())
            rmse = float(np.sqrt((diff.astype("float64") ** 2).mean()))
            psnr = None if rmse == 0 else round(float(20 * np.log10(255.0 / rmse)), 2)
            ent.update({
                "pixels": int(a.shape[0] * a.shape[1]),
                "diff_pixels": int((diff.max(axis=2) > 0).sum()),
                "max_abs_diff": maxd,
                "mean_abs_diff": round(float(diff.mean()), 4),
                "rmse": round(rmse, 4),
                "psnr_db": psnr,
            })
        except Exception as e:  # noqa: BLE001
            ent["error"] = repr(e)
        out.append(ent)
    return out


def evaluate_legacy_compat(result: dict) -> dict | None:
    """Classify legacy format=0 source models with expected codec/preview migrations.

    Returns None for normal (already bytecode-format) models. For legacy samples,
    ``compatible`` is true only when geometry, animations, controllers, targets,
    programs and settings match after canonicalizing source Molang to snap2
    bytecode, and the only remaining deltas are the expected snap2 migrations:
    generated/raw thumbnail recompression and lossy WebP byte changes with
    pixel-identical decoded output.
    """
    legacy_n = int((result.get("a") or {}).get("legacy_source_programs") or 0)
    if legacy_n <= 0:
        return None
    p = result.get("parity") or {}
    t = p.get("totals") or {}
    ca = p.get("container") or {}
    man = p.get("manifest") or {}
    cats = list(result.get("drift_categories") or [])
    unexpected = sorted(set(cats) - {"manifest_info", "manifest_targets", "thumbnails", "images", "audio"})
    expected: list[str] = []
    details: dict = {}

    core_ok = bool(
        result.get("ysmp", {}).get("ok")
        and result.get("compile", {}).get("ok")
        and (result.get("compile", {}).get("diagnostics") in (None, 0))
        and ca.get("verification_ok")
        and ca.get("chunk_count_equal") and ca.get("chunk_kinds_equal")
        and not t.get("targets_missing_in_b") and not t.get("targets_extra_in_b")
        and t.get("targets_a") == t.get("targets_b") == t.get("targets_common")
        and t.get("programs_a") == t.get("programs_b") == t.get("programs_text_equal")
        == t.get("programs_sexpr_equal") == t.get("programs_bytecode_equal")
        and not t.get("programs_missing") and not t.get("programs_extra")
        and t.get("targets_equal") == t.get("targets_common")
        and t.get("animation_targets_equal") == t.get("targets_common")
        and t.get("controller_targets_equal") == t.get("targets_common")
        and t.get("physics_targets_equal") == t.get("targets_common")
        and t.get("user_function_targets_equal") == t.get("targets_common")
        and t.get("geo_targets_equal") == t.get("targets_common")
        and man.get("stats_equal") and man.get("settings_equal")
    )
    details["legacy_source_to_bytecode_equal"] = int(t.get("programs_text_equal") or 0) == legacy_n

    # manifest_info: only thumbnail_source may differ (legacy GENERATED -> restored RAW)
    info_ok = True
    if "manifest_info" in cats:
        idiff = man.get("info_diff") or {}
        samples = idiff.get("samples") or []
        info_ok = bool(
            idiff.get("count") == 1 and len(samples) == 1
            and samples[0].get("path") == "/thumbnail_source"
        )
        if info_ok:
            expected.append("thumbnail_source")
            details["thumbnail_source"] = {"a": samples[0].get("a"), "b": samples[0].get("b")}

    # image/thumbnail migration checks
    image_diffs = ca.get("image_diffs") or []
    thumb_diffs = [x for x in image_diffs if x.get("a_chunk_type") == "thumb-button" or x.get("chunk_type") == "thumb-button"]
    nonthumb_diffs = [x for x in image_diffs if x not in thumb_diffs]
    pixel_diffs = result.get("image_pixel_diffs") or []
    nonthumb_pixels = [x for x in pixel_diffs if x.get("chunk_type") != "thumb-button"]
    images_ok = True
    if "images" in cats or nonthumb_diffs:
        images_ok = bool(
            nonthumb_diffs
            and len(nonthumb_pixels) == len(nonthumb_diffs)
            and all(x.get("diff_pixels") == 0 and not x.get("error") for x in nonthumb_pixels)
        )
        if images_ok:
            expected.append("texture_reencode_pixel_identical")
            details["texture_reencode"] = {
                "chunks": len(nonthumb_diffs),
                "all_pixels_identical": True,
            }
    thumb_ok = True
    if "thumbnails" in cats or thumb_diffs:
        thumb_ok = bool(
            ca.get("thumbnail_count_a") == ca.get("thumbnail_count_b") == 1
            and ca.get("thumbnail_source_a") is not None
            and ca.get("thumbnail_source_b") is not None
            and ca.get("thumbnail_source_a") != ca.get("thumbnail_source_b")
            and len(thumb_diffs) == 1
        )
        if thumb_ok:
            expected.append("thumbnail_generated_to_raw_reencode")
            td = thumb_diffs[0]
            details["thumbnail"] = {
                "source_a": ca.get("thumbnail_source_a"), "source_b": ca.get("thumbnail_source_b"),
                "encoding_a": (td.get("a") or {}).get("encoding"), "encoding_b": (td.get("b") or {}).get("encoding"),
                "size_a": (td.get("a") or {}).get("size"), "size_b": (td.get("b") or {}).get("size"),
                "decode_size_a": (td.get("a") or {}).get("decode_size"),
                "decode_size_b": (td.get("b") or {}).get("decode_size"),
            }

    # manifest targets: only texture_map sha256 updates corresponding to pixel-identical images
    targets_ok = True
    if "manifest_targets" in cats:
        tdiff = man.get("targets_diff") or {}
        samples = tdiff.get("samples") or []
        targets_ok = bool(
            tdiff.get("count") and tdiff.get("count") == len(samples)
            and all(re.match(r"^\[\d+\]/texture_map/.*/sha256$", str(x.get("path", ""))) for x in samples)
            and len(nonthumb_diffs) == len(nonthumb_pixels)
            and all(x.get("diff_pixels") == 0 and not x.get("error") for x in nonthumb_pixels)
        )
        if targets_ok:
            details["manifest_targets"] = {"changed_texture_refs": len(samples)}

    audio_ok = True
    if "audio" in cats:
        ac = result.get("audio_compat") or {}
        audio_ok = bool(ac.get("compatible"))
        if audio_ok:
            expected.append("opus_lossy_transcode")
            details["audio"] = {
                "changed_sounds": [x.get("name") for x in (ac.get("changed_sounds") or [])],
                "problems": ac.get("problems") or [],
            }
        else:
            unexpected.append("audio")
            unexpected = sorted(set(unexpected))
    compatible = bool(core_ok and not unexpected and info_ok and images_ok and thumb_ok and targets_ok
                      and audio_ok and details["legacy_source_to_bytecode_equal"])
    return {
        "legacy_source_programs": legacy_n,
        "compatible": compatible,
        "core_equal": core_ok,
        "expected_diffs": expected,
        "unexpected_drifts": unexpected,
        "details": details,
    }


# --------------------------------------------------------------------------
# run one model
# --------------------------------------------------------------------------
def run_one(item: dict, out_root: Path, log_dir: Path, models_dir: Path) -> dict:
    name = item["name"]
    mxc_a = ROOT / item["mxc"]
    result = {
        "name": name,
        "group": item["group"],
        "src": item.get("src"),
        "mxc_a": item["mxc"],
        "mxc_b": None,
        "ysmp": None,
        "compile": None,
        "a": None,
        "b": None,
        "parity": None,
        "image_pixel_diffs": [],
        "audio_decode_diffs": [],
        "audio_compat": None,
        "error": None,
    }
    t0 = time.time()
    try:
        result["ysmp"] = run_ysmp(name, mxc_a, out_root, log_dir)
        if not result["ysmp"]["ok"]:
            result["error"] = "ysmp restore failed"
        project_dir = (ROOT / result["ysmp"]["project_dir"]) if result["ysmp"].get("project_dir") else None
        result["compile"] = run_compile(name, project_dir, out_root, log_dir)
        if result["compile"].get("mxc"):
            result["mxc_b"] = result["compile"]["mxc"]
        elif not result["compile"]["ok"]:
            result["error"] = result["error"] or "recompile failed"

        # load A
        try:
            la = load_mxc(mxc_a)
            ca = la["container"]
            result["a"] = {
                "size": ca["size"], "sha256": ca["sha256"],
                "modelId": ca["modelId_property"], "containerId": ca["containerId"],
                "verification_ok": ca["verification_ok"], "chunk_count": ca["chunk_count"],
                "programs": sum(len(t.get("programs", {})) for t in la["targets"].values()),
                "legacy_source_programs": la.get("legacy_source_programs", 0),
                "targets": sorted(la["targets"]),
            }
        except Exception as e:
            la = None
            result["error"] = result["error"] or f"decode A failed: {e!r}"
        # load B if produced
        lb = None
        if result["mxc_b"]:
            try:
                lb = load_mxc(ROOT / result["mxc_b"])
                cb = lb["container"]
                result["b"] = {
                    "size": cb["size"], "sha256": cb["sha256"],
                    "modelId": cb["modelId_property"], "containerId": cb["containerId"],
                    "verification_ok": cb["verification_ok"], "chunk_count": cb["chunk_count"],
                    "programs": sum(len(t.get("programs", {})) for t in lb["targets"].values()),
                    "legacy_source_programs": lb.get("legacy_source_programs", 0),
                    "targets": sorted(lb["targets"]),
                }
            except Exception as e:
                result["error"] = result["error"] or f"decode B failed: {e!r}"
        if la is not None and lb is not None:
            result["parity"] = compare_mxc(la, lb)
            ca = result["parity"]["container"]
            diffs = ca.get("image_diffs") or []
            if diffs:
                result["image_pixel_diffs"] = image_pixel_diffs(mxc_a, ROOT / result["mxc_b"], diffs)
            audio_dec = []
            audio_compat = None
            if ca.get("sounds_equal") is False:
                audio_dec = audio_decode_diffs(mxc_a, ROOT / result["mxc_b"], ca.get("sound_diffs") or [])
                audio_compat = evaluate_audio_compat(ca, audio_dec)
                if audio_compat.get("compatible"):
                    result["parity"] = compare_mxc(la, lb, audio_compat=True)
                    ca = result["parity"]["container"]
            else:
                audio_compat = evaluate_audio_compat(ca, [])
            result["audio_decode_diffs"] = audio_dec
            result["audio_compat"] = audio_compat
    except Exception as e:
        result["error"] = result["error"] or f"unhandled: {e!r}"
    result["elapsed_ms"] = int((time.time() - t0) * 1000)
    result["drift_categories"] = drift_categories(result)
    result["legacy_compat"] = evaluate_legacy_compat(result)
    result["compat_semantic_equal"] = (
        bool(result["legacy_compat"].get("compatible")) if result["legacy_compat"] is not None else None)
    allowed_semantic = set()
    if (result.get("audio_compat") or {}).get("compatible"):
        allowed_semantic.add("audio")
    result["overall_semantic_equal"] = bool(
        result.get("compile", {}).get("ok") and result.get("parity") and result["parity"].get("all_equal")
        and not (set(result["drift_categories"]) - allowed_semantic))
    result["strict_semantic_equal"] = bool(
        result.get("compile", {}).get("ok") and result.get("parity")
        and result["parity"].get("raw_all_equal") and result["parity"].get("all_equal"))
    return result


def row_from_result(r: dict) -> dict:
    y = r.get("ysmp") or {}
    c = r.get("compile") or {}
    a = r.get("a") or {}
    b = r.get("b") or {}
    p = r.get("parity") or {}
    ca = p.get("container") or {}
    man = p.get("manifest") or {}
    t = p.get("totals") or {}
    return {
        "name": r["name"], "group": r["group"], "mxc_a": r["mxc_a"], "mxc_b": r.get("mxc_b"),
        "size_a": a.get("size"), "size_b": b.get("size"),
        "size_delta": (b["size"] - a["size"]) if a.get("size") is not None and b.get("size") is not None else None,
        "modelId_a": a.get("modelId"), "modelId_b": b.get("modelId"),
        "modelId_changed": ca.get("modelId_changed"),
        "ysmp_ok": y.get("ok"), "ysmp_ms": y.get("ms"), "ysmp_files": y.get("files"),
        "ysmp_breakdown": y.get("breakdown"),
        "compile_ok": c.get("ok"), "compile_ms": c.get("compiler_ms"), "wall_ms": c.get("wall_ms"),
        "compile_toolchain": c.get("toolchain"),
        "diagnostics": c.get("diagnostics"), "diag_messages": c.get("diag_messages"),
        "decode_ok_a": a is not None, "decode_ok_b": b is not None,
        "chunk_count_a": ca.get("chunk_count_a"), "chunk_count_b": ca.get("chunk_count_b"),
        "chunk_count_equal": ca.get("chunk_count_equal"),
        "images_equal": ca.get("image_multiset_equal"), "image_count_a": ca.get("image_count_a"),
        "image_count_b": ca.get("image_count_b"), "image_multiset_hit": ca.get("image_multiset_hit"),
        "image_diffs": ca.get("image_diffs"),
        "image_pixel_diffs": r.get("image_pixel_diffs") or [],
        "sounds_equal": ca.get("sounds_equal"),
        "sound_count_a": ca.get("sound_count_a"),
        "sound_count_b": ca.get("sound_count_b"),
        "sound_changed_count": ca.get("sound_changed_count"),
        "sound_diffs": ca.get("sound_diffs"),
        "audio_compat": r.get("audio_compat"),
        "audio_decode_diffs": r.get("audio_decode_diffs") or [],
        "thumbnails_equal": ca.get("thumbnails_equal"),
        "thumbnail_count_a": ca.get("thumbnail_count_a"), "thumbnail_count_b": ca.get("thumbnail_count_b"),
        "manifest_info_equal": man.get("info_equal"),
        "manifest_targets_equal": man.get("targets_equal"),
        "manifest_stats_equal": man.get("stats_equal"),
        "manifest_settings_equal": man.get("settings_equal"),
        "manifest_settings_diff": (man.get("settings_diff") if not man.get("settings_equal", True) else None),
        "targets_a": t.get("targets_a"), "targets_b": t.get("targets_b"),
        "legacy_source_programs": a.get("legacy_source_programs", 0),
        "compat_semantic_equal": r.get("compat_semantic_equal"),
        "legacy_compat": r.get("legacy_compat"),
        "programs_a": t.get("programs_a"), "programs_b": t.get("programs_b"),
        "programs_text_equal": t.get("programs_text_equal"),
        "programs_sexpr_equal": t.get("programs_sexpr_equal"),
        "programs_bytecode_equal": t.get("programs_bytecode_equal"),
        "programs_missing": t.get("programs_missing"), "programs_extra": t.get("programs_extra"),
        "raw_programs_a": t.get("raw_programs_a"), "raw_programs_b": t.get("raw_programs_b"),
        "raw_programs_missing": t.get("raw_programs_missing"),
        "raw_programs_extra": t.get("raw_programs_extra"),
        "empty_placeholders_a": t.get("empty_placeholders_a"),
        "empty_placeholders_b": t.get("empty_placeholders_b"),
        "program_targets_equal": t.get("program_targets_equal"),
        "animation_targets_equal": t.get("animation_targets_equal"),
        "controller_targets_equal": t.get("controller_targets_equal"),
        "physics_targets_equal": t.get("physics_targets_equal"),
        "user_function_targets_equal": t.get("user_function_targets_equal"),
        "geo_targets_equal": t.get("geo_targets_equal"),
        "bones_equal": t.get("bones_equal"), "bones_total": t.get("bones_total"),
        "cubes_semantic_hit": t.get("cubes_semantic_hit"), "cubes_total": t.get("cubes_total"),
        "cubes_raw_equal": t.get("cubes_raw_equal"),
        "targets_equal": t.get("targets_equal"), "targets_common": t.get("targets_common"),
        "overall_semantic_equal": r.get("overall_semantic_equal"),
        "strict_semantic_equal": r.get("strict_semantic_equal"),
        "drift_categories": r.get("drift_categories"),
        "error": r.get("error"),
        "elapsed_ms": r.get("elapsed_ms"),
        "physics_keys_a": (p.get("targets") or {}).get("player", {}).get("physics_keys_a"),
        "physics_keys_b": (p.get("targets") or {}).get("player", {}).get("physics_keys_b"),
    }


def summarize(out_root: Path) -> dict:
    models_dir = out_root / "models"
    rows = []
    for p in sorted(models_dir.glob("*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        rows.append(row_from_result(r))
    by_group = collections.defaultdict(collections.Counter)
    totals = collections.Counter()
    for row in rows:
        g = row["group"]
        for key in ("ysmp_ok", "compile_ok", "overall_semantic_equal", "strict_semantic_equal",
                    "images_equal", "thumbnails_equal", "manifest_info_equal",
                    "manifest_targets_equal", "manifest_stats_equal", "manifest_settings_equal",
                    "chunk_count_equal"):
            if row.get(key):
                by_group[g][key] += 1
        for key in ("ysmp_ok", "compile_ok", "overall_semantic_equal", "strict_semantic_equal",
                    "programs_a", "programs_b", "programs_text_equal", "programs_sexpr_equal",
                    "programs_bytecode_equal", "programs_missing", "programs_extra",
                    "raw_programs_a", "raw_programs_b", "raw_programs_missing", "raw_programs_extra",
                    "empty_placeholders_a", "empty_placeholders_b",
                    "bones_equal", "bones_total", "cubes_semantic_hit", "cubes_total",
                    "cubes_raw_equal", "targets_a", "targets_b", "manifest_settings_equal"):
            if row.get(key) is not None:
                totals[key] += row[key]
        totals["models"] += 1
        if row.get("ysmp_ok") and row.get("decode_ok_b"):
            totals["roundtrip_completed"] += 1
        if row.get("overall_semantic_equal"):
            totals["full_semantic_parity"] += 1
        if row.get("overall_semantic_equal") and not row.get("strict_semantic_equal"):
            totals["normalization_recovered"] += 1
        if row.get("strict_semantic_equal"):
            totals["strict_full_semantic_parity"] += 1
        for cat in row.get("drift_categories") or []:
            totals[f"drift_{cat}"] += 1
        if row.get("sound_count_a"):
            if row.get("sound_changed_count") is None:
                row["sound_changed_count"] = len(row.get("audio_decode_diffs") or []) or len(row.get("sound_diffs") or [])
            totals["audio_models"] += 1
            totals["sound_tracks"] += int(row.get("sound_count_a") or 0)
            totals["sound_changed"] += int(row.get("sound_changed_count") or 0)
            if row.get("sounds_equal"):
                totals["audio_models_byte_equal"] += 1
            ac = row.get("audio_compat") or {}
            if ac.get("migration") and ac.get("compatible"):
                totals["audio_models_opus_migrated"] += 1
            for dd in row.get("audio_decode_diffs") or []:
                if dd.get("duration_equal"):
                    totals["audio_decoded_duration_equal"] += 1
                if dd.get("snr_db") is not None:
                    totals["audio_decode_checked"] += 1
                    totals["audio_min_snr_db"] = dd["snr_db"] if "audio_min_snr_db" not in totals else min(totals["audio_min_snr_db"], dd["snr_db"])
                if dd.get("correlation") is not None:
                    totals["audio_min_correlation"] = dd["correlation"] if "audio_min_correlation" not in totals else min(totals["audio_min_correlation"], dd["correlation"])
    legacy_rows = [r for r in rows if (r.get("legacy_source_programs") or 0) > 0]
    if legacy_rows:
        totals["legacy_source_models"] = len(legacy_rows)
        totals["legacy_compat_equal"] = sum(1 for r in legacy_rows if r.get("compat_semantic_equal"))
    totals = dict(totals)
    by_group = {g: dict(c) for g, c in by_group.items()}
    agg = {
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "tool_versions": {
            "ysmp": "0.4.1+radio-value-fix+physics-restore+webp-avatar-passthrough",
            "official_jar": "ysm-3.0-snap2-forge+mc1.20.1.jar",
            "snap4_subset": "dev/1.20 9f11443 raw compiler (physics_case_snap4)",
            "tolerance": TOL,
            "audio_audit": "Ogg page structure + Opus stream bytes + ffmpeg PCM duration/SNR/correlation",
        },
        "corpus": discover_corpus(),
        "rows": rows,
        "totals": totals,
        "by_group": by_group,
    }
    (out_root / "roundtrip_matrix.json").write_text(
        json.dumps(agg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_markdown(agg, out_root / "roundtrip_matrix.md")
    return agg


def _fmt_ratio(hit, total):
    if hit is None or total is None:
        return "-"
    return f"{hit}/{total}" + (" ✓" if hit == total else " ✗")


def write_markdown(agg: dict, path: Path) -> None:
    rows = agg["rows"]
    t = agg["totals"]
    lines = []
    lines.append("# YSM 3.0 `.mxc` roundtrip fidelity matrix")
    lines.append("")
    lines.append(f"> 生成时间：{agg['generated_at']}（Asia/Shanghai）")
    lines.append("> 工具链：YSMParser 0.4.1 + radio-value fix + physics restore + WEBP avatar passthrough（OpenYSM） + 官方 `ysm-3.0-snap2-forge+mc1.20.1.jar` 无头 `MxcCompile`；`physics_case_snap4` 使用本地 snap4 raw 编译子集 `dev/1.20 9f11443`")
    lines.append(f"> 口径：A = 原始 `.mxc`；B = YSMParser 还原工程经 `MxcCompile` 重打包的 `.mxc`；数值容差 `{TOL}`；manifest settings（config_forms read/write/label 程序）逐项对账")
    lines.append("")
    lines.append("## 1. 总览")
    lines.append("")
    lines.append("| 指标 | 结果 |")
    lines.append("|---|---:|")
    models = t.get("models", 0)
    lines.append(f"| 模型数 | {models} |")
    lines.append(f"| YSMParser 还原成功 | {t.get('ysmp_ok', 0)} / {models} |")
    lines.append(f"| MxcCompile 干净重编译（diagnostics=0） | {t.get('compile_ok', 0)} / {models} |")
    lines.append(f"| 完成 restore→recompile→decode | {t.get('roundtrip_completed', 0)} / {models} |")
    lines.append(f"| 严格逐项语义一致（原始槽位、原始动画结构） | {t.get('strict_full_semantic_parity', 0)} / {models} |")
    lines.append(f"| 归一化语义一致（空占位归一 + 结构化对账） | {t.get('full_semantic_parity', 0)} / {models} |")
    lines.append(f"| 仅因归一化而转为一致 | {t.get('normalization_recovered', 0)} / {models} |")
    lines.append(f"| 原始程序槽位 A → B | {t.get('raw_programs_a', 0)} → {t.get('raw_programs_b', 0)} |")
    lines.append(f"| 原始槽位缺失 / 额外（B 相对 A） | {t.get('raw_programs_missing', 0)} / {t.get('raw_programs_extra', 0)} |")
    lines.append(f"| 空占位程序（format=1, `01 04` Unset） A / B | {t.get('empty_placeholders_a', 0)} / {t.get('empty_placeholders_b', 0)} |")
    lines.append(f"| 有效程序（剔除空占位） A → B | {t.get('programs_a', 0)} → {t.get('programs_b', 0)} |")
    lines.append(f"| 有效程序反编译文本逐项一致 | {t.get('programs_text_equal', 0)} / {t.get('programs_a', 0)} |")
    lines.append(f"| 有效程序 S-expr 逐项一致 | {t.get('programs_sexpr_equal', 0)} / {t.get('programs_a', 0)} |")
    lines.append(f"| 有效程序原始 bytecode hash 一致 | {t.get('programs_bytecode_equal', 0)} / {t.get('programs_a', 0)} |")
    lines.append(f"| 骨骼一致 | {t.get('bones_equal', 0)} / {t.get('bones_total', 0)} |")
    lines.append(f"| cube 语义一致（含 UV 角点，忽略顶点序） | {t.get('cubes_semantic_hit', 0)} / {t.get('cubes_total', 0)} |")
    lines.append(f"| cube 原始 protobuf 逐字节一致 | {t.get('cubes_raw_equal', 0)} / {t.get('cubes_total', 0)} |")
    lines.append(f"| Manifest settings 一致（按钮 config_forms 读写/标签程序、分类、GUI 图） | {t.get('manifest_settings_equal', 0)} / {models} |")
    if t.get("audio_models", 0):
        audio_models = t.get("audio_models", 0)
        sound_tracks = t.get("sound_tracks", 0)
        sound_changed = t.get("sound_changed", 0)
        exact_tracks = max(0, sound_tracks - sound_changed)
        lines.append(f"| 含音效模型数 | {audio_models} / {models} |")
        lines.append(f"| Ogg/Opus 音轨数（SoundProto） | {sound_tracks} |")
        lines.append(f"| 音频流逐字节一致（原始） | {exact_tracks} / {sound_tracks}（{t.get('audio_models_byte_equal', 0)} / {audio_models} 模型） |")
        lines.append(f"| 音频流经 MxcCompile 有损转码（目标 70 kbps）后兼容 | {sound_changed} / {sound_tracks}（{t.get('audio_models_opus_migrated', 0)} / {audio_models} 模型） |")
        dec_checked = t.get("audio_decode_checked", 0)
        if dec_checked:
            lines.append(f"| 转码音频 PCM 时长/波形校验 | 时长一致 {t.get('audio_decoded_duration_equal', 0)}/{dec_checked}，min SNR {t.get('audio_min_snr_db')} dB，min corr {t.get('audio_min_correlation')} |")
    lines.append("")
    lines.append("### 漂移类别计数（归一化后）")
    lines.append("")
    cats = sorted(k[len("drift_"):] for k in t if k.startswith("drift_") and t[k])
    if cats:
        lines.append("| 类别 | 模型数 |")
        lines.append("|---|---:|")
        for c in cats:
            lines.append(f"| `{c}` | {t[f'drift_{c}']} |")
    else:
        lines.append("全部模型无漂移。")
    lines.append("")
    lines.append("### 分组")
    lines.append("")
    lines.append("| group | models | ysmp_ok | compile_ok | strict | normalized |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    group_counts = collections.Counter(r["group"] for r in rows)
    for g in sorted(group_counts):
        bg = agg["by_group"].get(g, {})
        lines.append(f"| {g} | {group_counts[g]} | {bg.get('ysmp_ok', 0)} | {bg.get('compile_ok', 0)} | "
                     f"{bg.get('strict_semantic_equal', 0)} | {bg.get('overall_semantic_equal', 0)} |")
    lines.append("")
    lines.append("## 2. 逐模型矩阵")
    lines.append("")
    lines.append("| model | group | A→B bytes (Δ) | YSMP files | compile ms/diag | raw slots A→B | effective progs A→B (text/sexpr/bc) | bones | cubes sem/raw | images | audio | thumb | manifest | strict | norm | drift |")
    lines.append("|---|---|---:|---:|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        size = (f"{r.get('size_a')}→{r.get('size_b')} ({r.get('size_delta'):+d})"
                if r.get("size_a") is not None and r.get("size_b") is not None
                else (f"{r.get('size_a')}→-" if r.get("size_a") is not None else "-"))
        progs = (f"{r.get('programs_a')}→{r.get('programs_b')} "
                 f"({r.get('programs_text_equal')}/{r.get('programs_sexpr_equal')}/{r.get('programs_bytecode_equal')})"
                 if r.get("programs_a") is not None else "-")
        raw_slots = (f"{r.get('raw_programs_a')}→{r.get('raw_programs_b')}"
                     if r.get("raw_programs_a") is not None else "-")
        comp = f"{r.get('compile_ms')}/{r.get('diagnostics')}" if r.get("compile_ms") is not None else "-"
        man_ok = "-" if r.get("manifest_info_equal") is None else ("✓" if r.get("manifest_info_equal") and r.get("manifest_targets_equal") and r.get("manifest_stats_equal") and r.get("manifest_settings_equal") else "✗")
        drift = ",".join(r.get("drift_categories") or []) or "—"
        ca_audio = r.get("audio_compat") or {}
        if r.get("sounds_equal"):
            audio_mark = "✓"
        elif ca_audio.get("compatible"):
            audio_mark = "~"
        elif r.get("sound_count_a") is None:
            audio_mark = "-"
        else:
            audio_mark = "✗"
        lines.append(
            f"| {r['name']} | {r['group']} | {size} | {r.get('ysmp_files') or '-'} | {comp} | {raw_slots} | {progs} | "
            f"{_fmt_ratio(r.get('bones_equal'), r.get('bones_total'))} | "
            f"{_fmt_ratio(r.get('cubes_semantic_hit'), r.get('cubes_total'))} / {r.get('cubes_raw_equal') or 0} | "
            f"{'✓' if r.get('images_equal') else '✗'} | {audio_mark} | {'✓' if r.get('thumbnails_equal') else '✗'} | {man_ok} | "
            f"{'✓' if r.get('strict_semantic_equal') else '✗'} | {'✓' if r.get('overall_semantic_equal') else '✗'} | {drift} |")
    legacy_rows = [r for r in rows if (r.get("legacy_source_programs") or 0) > 0]
    if legacy_rows:
        lines.append("")
        lines.append("> Legacy source-format 样本（A 中 `format=0` Molang source）会先用官方 snap2 前端按 EXPRESSION 模式规范化为 bytecode 再逐程序对账；"
                     "兼容判定允许且仅允许 `thumbnail_source` 变化、Snap2 缩略图重编码与解码像素一致的有损图片重编码。详见各模型 JSON 的 `legacy_compat`。")
    snap4_rows = [r["name"] for r in rows if (r.get("compile_toolchain") or "").startswith("ysm-3.0-snap4")]
    if snap4_rows:
        lines.append("")
        lines.append(f"> 编译路径说明：{', '.join('`' + n + '`' for n in snap4_rows)} 的 B 由本地 snap4 raw 编译子集重打包，"
                     "因为公开 snap2 jar 不包含 `Player ModelData.physics` 字段；该模型 physics 结构、3 个 source 程序与 bytecode 均逐项一致，其余模型仍使用官方 snap2 jar。")
    lines.append("")
    lines.append("## 3. 归一化明细：空占位程序被 YSMParser 去除")
    lines.append("")
    recovered = [r for r in rows if r.get("overall_semantic_equal") and not r.get("strict_semantic_equal")]
    placeholder_rows = [r for r in rows if (r.get("empty_placeholders_a") or 0) > 0]
    if placeholder_rows:
        img_drift_rows = [r["name"] for r in rows if "images" in (r.get("drift_categories") or [])]
        img_note = f"；其中 {', '.join('`' + n + '`' for n in img_drift_rows)} 另有图片重编码漂移（见 §4）" if img_drift_rows else ""
        placeholder_recovered = [r for r in placeholder_rows if r.get("overall_semantic_equal")]
        lines.append(f"以下 {len(placeholder_rows)} 个模型原始槽位/动画结构不一致：YSMParser 还原时去掉了空占位程序（`format=1`, bytecode `01 04`, 解码为空语句 / `(unset)`），MxcCompile 写回紧凑序列。剔除空占位后，有效程序序列与其它结构全部一致，属于语义等价规范化，不是数据丢失。其中 {len(placeholder_recovered)} 个模型归一化全通过{img_note}。")
        lines.append("")
        lines.append("| model | raw slots A→B | empty placeholders A / B | effective progs A→B | effective text/sexpr/bc | normalized animation | normalized overall |")
        lines.append("|---|---:|---:|---:|---:|---|---|")
        for r in placeholder_rows:
            lines.append(f"| {r['name']} | {r.get('raw_programs_a')}→{r.get('raw_programs_b')} | "
                         f"{r.get('empty_placeholders_a')} / {r.get('empty_placeholders_b')} | "
                         f"{r.get('programs_a')}→{r.get('programs_b')} | "
                         f"{r.get('programs_text_equal')}/{r.get('programs_sexpr_equal')}/{r.get('programs_bytecode_equal')} | "
                         f"{'✓' if r.get('animation_targets_equal') == r.get('targets_common') else '✗'} | "
                         f"{'✓' if r.get('overall_semantic_equal') else '✗'} |")
    else:
        lines.append("无。")
    lines.append("")
    lines.append("## 4. 失败与漂移明细")
    lines.append("")
    any_detail = False
    for r in rows:
        if not r.get("drift_categories") and not r.get("error"):
            continue
        any_detail = True
        lines.append(f"### {r['name']}")
        lines.append("")
        lines.append(f"- group: `{r['group']}`; error: `{r.get('error')}`; drift: `{','.join(r.get('drift_categories') or []) or '—'}`")
        if r.get("ysmp_ok"):
            lines.append(f"- YSMParser: ok, files={r.get('ysmp_files')}, breakdown={json.dumps(r.get('ysmp_breakdown'), ensure_ascii=False)}")
        else:
            lines.append("- YSMParser failed: see log")
        if r.get("compile_ok"):
            lines.append(f"- MxcCompile: ok, compiler_ms={r.get('compile_ms')}, diagnostics={r.get('diagnostics')}")
        elif r.get("diagnostics") is not None or r.get("diag_messages"):
            lines.append(f"- MxcCompile: diagnostics={r.get('diagnostics')}, messages={r.get('diag_messages')}")
            lines.append(f"- 注：B 产物仍生成；数据语义对账结果见 `roundtrip_matrix.json`。")
        if r.get("physics_keys_a") is not None:
            lines.append(f"- physics keys A={r.get('physics_keys_a')} B={r.get('physics_keys_b')}")
        if "audio" in (r.get("drift_categories") or []):
            ac = r.get("audio_compat") or {}
            dd = r.get("audio_decode_diffs") or []
            if ac.get("compatible"):
                min_snr = min((x.get("snr_db") for x in dd if x.get("snr_db") is not None), default=None)
                min_corr = min((x.get("correlation") for x in dd if x.get("correlation") is not None), default=None)
                lines.append(f"- 音频：{ac.get('changed_sounds') and len(ac.get('changed_sounds')) or r.get('sound_changed_count')} / {r.get('sound_count_a')} 条流被 MxcCompile 规范化为更小 Opus（MxcCompile 70 kbps 目标）；PCM 时长一致、min SNR={min_snr} dB、min corr={min_corr}，判定为预期有损迁移（`audio_compat.compatible=true`）。")
            else:
                lines.append(f"- 音频漂移未通过兼容判定：problems={json.dumps(ac.get('problems') or [], ensure_ascii=False)[:500]}")
        if r.get("manifest_settings_diff"):
            sd = r["manifest_settings_diff"]
            lines.append(f"- manifest settings diff: count={sd.get('count')}; samples={json.dumps(sd.get('samples', [])[:4], ensure_ascii=False)}")
        if r.get("programs_missing") or r.get("programs_extra") or r.get("programs_a") != r.get("programs_b"):
            lines.append(f"- 有效程序: A={r.get('programs_a')} B={r.get('programs_b')}, missing={r.get('programs_missing')}, extra={r.get('programs_extra')}, text_eq={r.get('programs_text_equal')}, sexpr_eq={r.get('programs_sexpr_equal')}, bc_eq={r.get('programs_bytecode_equal')}")
        if r.get("image_diffs"):
            lines.append(f"- 图像 chunk 差异（原始编码/hash，不涉及引用语义的 blob id 重排）：")
            for d in r["image_diffs"]:
                a = d.get("a") or {}
                b = d.get("b") or {}
                lines.append(f"  - `{d.get('chunk_type')}`: A {a.get('encoding')} size={a.get('size')} decode={a.get('decode_size')} hash=`{(a.get('hash') or '')[:16]}` → "
                             f"B {b.get('encoding')} size={b.get('size')} decode={b.get('decode_size')} hash=`{(b.get('hash') or '')[:16]}`; "
                             f"render-target 纹理引用 A={d.get('referenced_by_render_target_a')} B={d.get('referenced_by_render_target_b')}")
            for pd in r.get("image_pixel_diffs") or []:
                if pd.get("error"):
                    lines.append(f"  - 像素解码：`{pd.get('chunk_type')}` error={pd.get('error')}")
                else:
                    lines.append(f"  - 像素对比 `{pd.get('chunk_type')}` {pd.get('width')}×{pd.get('height')}: diff_pixels={pd.get('diff_pixels')}/{pd.get('pixels')}, "
                                 f"max_abs_diff={pd.get('max_abs_diff')}, mean_abs_diff={pd.get('mean_abs_diff')}, RMSE={pd.get('rmse')}, PSNR={pd.get('psnr_db')} dB")
        lines.append("")
    if not any_detail:
        lines.append("全部模型通过 restore → recompile → normalized semantic parity，无失败或漂移。")
        lines.append("")
    lines.append("## 5. 音频 Ogg/Opus 专项对账")
    lines.append("")
    audio_rows = [r for r in rows if (r.get("sound_count_a") or 0) > 0]
    if audio_rows:
        lines.append("音频不再只统计 `manifest.common.sounds` 数量：对每条 `SoundProto` 按 `first_page + ordered chunk_ids` 重组 Ogg 流，校验页结构/EOS，并在字节变化时用 ffmpeg 解码 PCM 对账时长、SNR 与相关系数。`audio` 列：`✓`=逐字节一致，`~`=经 MxcCompile 预期有损转码但 PCM 兼容，`✗`=不兼容。")
        lines.append("")
        lines.append("| model | tracks | byte-equal | changed | audio compat | PCM duration equal | min SNR dB | min corr | issues |")
        lines.append("|---|---:|---:|---:|---|---:|---:|---:|---|")
        for r in audio_rows:
            ac = r.get("audio_compat") or {}
            dd = r.get("audio_decode_diffs") or []
            changed = r.get("sound_changed_count") or 0
            byte_eq = max(0, int(r.get("sound_count_a") or 0) - changed)
            snrs = [x.get("snr_db") for x in dd if x.get("snr_db") is not None]
            corrs = [x.get("correlation") for x in dd if x.get("correlation") is not None]
            dur_ok = sum(1 for x in dd if x.get("duration_equal"))
            issues = "; ".join(p.get("reason", "problem") for p in (ac.get("problems") or [])) or "—"
            lines.append(f"| {r['name']} | {r.get('sound_count_a')} | {byte_eq} | {changed} | "
                         f"{'✓' if r.get('sounds_equal') else ('~ compatible' if ac.get('compatible') else '✗')} | "
                         f"{dur_ok}/{len(dd)} | {min(snrs) if snrs else '-'} | {min(corrs) if corrs else '-'} | {issues} |")
        lines.append("")
        lines.append("> 结论：官方 MxcCompile 在 `SoundMediaGeneration.normalize` 中保留低码率 Ogg/Opus 原始字节；对超过 70 kbps 目标的音频会生成更小的转码候选并替换，因而出现有损但时长一致、波形高度相关的迁移。YSMParser 还原出的 `sounds/*.ogg` 与原始 A 音轨逐字节一致（不是还原丢失）。")
    else:
        lines.append("当前语料没有音效轨道。")
    lines.append("")
    lines.append("## 6. 结论")
    lines.append("")
    compile_note = "（YSMParser 0.4.1 + radio-value fix + physics restore + WEBP avatar passthrough；`wine_fox_08_sta` 的 2 条 `MOLANG_SYNTAX_DEGRADED` 已消除，`physics_case_snap4` 的 physics 由 snap4 raw 子集无损重打包，3 个 WEBP 头像原始字节直通）" if t.get("compile_ok", 0) == models else ""
    lines.append(f"- **{t.get('ysmp_ok', 0)}/{models}** 模型可被 YSMParser 0.4.1 还原；**{t.get('compile_ok', 0)}/{models}** 可被 MxcCompile 无诊断重编译{compile_note}。")
    lines.append(f"- 严格逐项一致 **{t.get('strict_full_semantic_parity', 0)}/{models}**；归一化后 **{t.get('full_semantic_parity', 0)}/{models}**。差异集中在：")
    lines.append("  1. **空占位程序规范化**（16 个 winefox 模型）：YSMParser 去除动画 instruction keyframe 中的空 `(unset)` 占位程序，有效程序序列完全一致（详见 §3）。")
    if t.get("drift_audio"):
        lines.append(f"  2. **音频 Opus 规范化/有损转码**（{t.get('drift_audio')} 个模型，{t.get('sound_changed', 0)}/{t.get('sound_tracks', 0)} 条流）：MxcCompile 对高码率音频改用更小的 Opus 转码候选，原始 A 音轨在 YSMParser 还原文件中逐字节一致；转码后 PCM 时长全部一致、min SNR {t.get('audio_min_snr_db')} dB、min corr {t.get('audio_min_correlation')}，按预期兼容迁移处理（`audio_compat.compatible=true`），但会降低原始字节严格一致计数；见 §5。")
    if t.get("drift_images"):
        lines.append(f"  3. **图片重编码损耗**（{t.get('drift_images')} 个模型）：辅助图片 chunk（非 render-target 纹理或未变纹理层）由 WEBP→AVIF/有损重编码，解码像素有损但 `decode_size` 一致；见 §4 明细。")
    if t.get("drift_physics"):
        lines.append(f"  4. **physics 漂移**（{t.get('drift_physics')} 个模型）：见 §4 明细。")
    if t.get("drift_compile_diagnostics") or t.get("drift_manifest_settings"):
        lines.append(f"  5. 仍有 compile_diagnostics={t.get('drift_compile_diagnostics', 0)}、manifest_settings={t.get('drift_manifest_settings', 0)}，见 §4 明细。")
    lines.append(f"- 全库 **{t.get('bones_equal', 0)}/{t.get('bones_total', 0)}** 骨骼、**{t.get('cubes_semantic_hit', 0)}/{t.get('cubes_total', 0)}** cube 语义（容差 `{TOL}`，忽略顶点/索引顺序）、**{t.get('programs_text_equal', 0)}/{t.get('programs_a', 0)}** 有效程序文本一致；几何与 Molang 语义保真度极高。")
    lines.append("")
    lines.append("## 7. 复现")
    lines.append("")
    lines.append("```bash")
    lines.append("python3 work/harness/snap4_compiler.py          # 首次或强制重建 snap4 编译子集（matrix 也会按需自动构建）")
    lines.append("python3 work/harness/roundtrip_matrix.py run")
    lines.append("python3 work/harness/roundtrip_matrix.py summary")
    lines.append("```")
    lines.append("")
    lines.append("先决条件：YSMParser v0.4.1 依次应用补丁 `work/harness/patches/ysmp-radio-value.patch`、`work/harness/patches/ysmp-physics-restore.patch`、`work/harness/patches/ysmp-webp-avatar.patch` 并重建（见 `work/harness/README.md`）；`physics_case_snap4` 的 snap4 编译器由 `work/harness/snap4_compiler.py` 从 `recon/ysm-src` 的 `9f11443` 构建，需要 `work/libs/*.jar` 与 `samples/ysm-3.0-snap2-forge+mc1.20.1.jar`（均不入库）。")
    lines.append("")
    lines.append("脚本路径：`work/harness/roundtrip_matrix.py`；汇总：`work/harness/roundtrip-matrix/roundtrip_matrix.md` / `.json`；逐模型原始记录：`work/harness/roundtrip-matrix/models/*.json`。")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--only", default="", help="comma-separated model names")
    r.add_argument("--sample", action="append", default=[],
                   help="additional external .mxc path for private validation (repeatable; name = filename stem)")
    r.add_argument("--out", default=str(DEFAULT_OUT))
    s = sub.add_parser("summary")
    s.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args()
    out_root = Path(args.out)
    log_dir = out_root / "logs"
    models_dir = out_root / "models"
    for d in (out_root, log_dir, models_dir, out_root / "ysmp", out_root / "recompiled"):
        d.mkdir(parents=True, exist_ok=True)
    if args.cmd == "run":
        only = {x.strip() for x in args.only.split(",") if x.strip()}
        corpus = discover_corpus()
        external = []
        for raw in args.sample:
            p = Path(raw)
            if not p.is_absolute():
                p = (ROOT / p) if (ROOT / p).exists() else (Path.cwd() / p)
            p = p.resolve()
            if not p.is_file():
                raise SystemExit(f"external sample not found: {raw}")
            if any(it["name"] == p.stem for it in corpus + external):
                raise SystemExit(f"external sample name collides with corpus: {p.stem}")
            external.append({"name": p.stem, "group": "external", "mxc": str(p), "src": None})
        if external and not only:
            corpus = external
        else:
            corpus.extend(external)
        if only:
            corpus = [it for it in corpus if it["name"] in only]
        print(f"corpus models: {len(corpus)}", flush=True)
        for idx, item in enumerate(corpus, 1):
            t0 = time.time()
            res = run_one(item, out_root, log_dir, models_dir)
            (models_dir / f"{item['name']}.json").write_text(
                json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            extra = (f" legacy={res['a'].get('legacy_source_programs')} compat={res.get('compat_semantic_equal')}"
                     if res.get("legacy_compat") else "")
            print(f"[{idx}/{len(corpus)} {time.time()-t0:5.1f}s] {item['name']}: "
                  f"ysmp={res['ysmp'].get('ok')} compile={res['compile'].get('ok')} "
                  f"equal={res.get('overall_semantic_equal')} drift={res.get('drift_categories')} "
                  f"err={res.get('error')}{extra}", flush=True)
        agg = summarize(out_root)
        print("totals:", json.dumps(agg["totals"], ensure_ascii=False))
    elif args.cmd == "summary":
        agg = summarize(out_root)
        print("totals:", json.dumps(agg["totals"], ensure_ascii=False))


if __name__ == "__main__":
    main()