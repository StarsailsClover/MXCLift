#!/usr/bin/env python3
"""Batch-decode every Semaweave program in a set of real .mxc samples."""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

import mxc_tool as M
import semaw_dec as S


def _has_program_payload(p) -> bool:
    return isinstance(p, dict) and bool(p.get("bytecode") or p.get("source") is not None)


def iter_programs(md):
    """Yield (location, program dict) for all programs inside a ModelData."""
    for fname, af in md["animation_files"].items():
        for an in af["animations"]:
            for b in an["bones"]:
                for ch in ("rotation", "position", "scale"):
                    for fi, fr in enumerate(b[ch]):
                        for kind in ("pre", "post"):
                            for ei, ev in enumerate(fr[kind]):
                                if "program" in ev:
                                    yield f"anim {fname}/{an['name']}/{b['bone_name']}.{ch}[{fi}].{kind}[{ei}]", ev["program"]
            for ki, kf in enumerate(an["instruction_keyframes"]):
                for pi, p in enumerate(kf["programs"]):
                    yield f"anim {fname}/{an['name']}.instr[{ki}].prog[{pi}]", p
            bw = an.get("blend_weight")
            if bw and "program" in bw:
                yield f"anim {fname}/{an['name']}.blend_weight", bw["program"]
    for fname, ctrlfile in md.get("animation_controllers", {}).items():
        if not isinstance(ctrlfile, dict) or "controllers" not in ctrlfile:
            continue
        for ctrl in ctrlfile["controllers"]:
            for state in ctrl["states"]:
                for i, p in enumerate(state["on_entry"]):
                    if _has_program_payload(p):
                        yield f"ctrl {fname}/{ctrl['name']}/{state['name']}.on_entry[{i}]", p
                for i, p in enumerate(state["on_exit"]):
                    if _has_program_payload(p):
                        yield f"ctrl {fname}/{ctrl['name']}/{state['name']}.on_exit[{i}]", p
                for i, a in enumerate(state["animations"]):
                    if _has_program_payload(a["condition"]):
                        yield f"ctrl {fname}/{ctrl['name']}/{state['name']}.anim[{a['name']}]", a["condition"]
                for i, t in enumerate(state["transitions"]):
                    if _has_program_payload(t["condition"]):
                        yield f"ctrl {fname}/{ctrl['name']}/{state['name']}.trans->{t['dst']}", t["condition"]
    for u in md.get("user_functions", []):
        if _has_program_payload(u.get("body", {})):
            yield f"fn {u['name']}", u["body"]
    for k, ph in md.get("physics", {}).items():
        for i, src in enumerate(ph.get("sources", [])):
            prog = src.get("program")
            if _has_program_payload(prog):
                yield f"physics {k}.sources[{i}]({src.get('quantity_name')})", prog


def main():
    files = sys.argv[1:]
    report = {}
    all_ops = collections.Counter()
    for f in files:
        raw = Path(f).read_bytes()
        c = M.parse_container(raw)
        man = M.parse_manifest(M.find_chunk(c, "manifest").data)
        sample_ops = collections.Counter()
        rec = {"size": len(raw), "containerId": c["verification"]["containerId"], "targets": {}, "programs": 0,
               "decoded": 0, "failed": 0, "opcodes": {}, "examples": []}
        for rt in man["render_targets"]:
            blob = M.find_chunk(c, f"blob-{rt['blob_id']}")
            # only zstd-encoded ModelData blobs are protobuf model data
            if blob.encoding != "zstd":
                continue
            try:
                md = M.parse_model_data(blob.data)
            except Exception as e:  # noqa
                rec["targets"][rt["target_id"]] = {"error": str(e)}
                continue
            sb = man["common"].get("strings_blob_id", 0)
            if sb:
                try:
                    strings_chunk = M.find_chunk(c, f"blob-{sb}")
                    if strings_chunk.encoding == "zstd" and strings_chunk.data:
                        sd = M.parse_string_data(strings_chunk.data)
                        md["user_functions"] = sd["user_functions"]
                    else:
                        md["user_functions"] = []
                except Exception:
                    md["user_functions"] = []
            else:
                md["user_functions"] = []
            tstat = {"programs": 0, "decoded": 0, "failed": 0, "errors": [],
                     "anims": len(md["animation_files"]), "geo": {k: v["bones"] for k, v in md["geo_models"].items()}}
            for loc, prog in iter_programs(md):
                bc = prog.get("bytecode")
                tstat["programs"] += 1
                rec["programs"] += 1
                if not bc:
                    tstat["failed"] += 1
                    rec["failed"] += 1
                    tstat["errors"].append(f"{loc}: empty bytecode (format={prog.get('format')})")
                    continue
                try:
                    text, sx = S.decompile(bc)
                    roots = S.decode_program(bc)
                    for r in roots:
                        S.collect_opcodes(r, sample_ops)
                    tstat["decoded"] += 1
                    rec["decoded"] += 1
                    if len(rec["examples"]) < 6:
                        rec["examples"].append({"location": loc, "len": len(bc), "molang": text, "sexpr": sx[:600]})
                except Exception as e:  # noqa
                    tstat["failed"] += 1
                    rec["failed"] += 1
                    tstat["errors"].append(f"{loc}: {e}")
            rec["targets"][rt["target_id"]] = tstat
        all_ops.update(sample_ops)
        rec["opcodes"] = dict(sample_ops)
        report[f] = rec
        print(f"{Path(f).name}: programs={rec['programs']} decoded={rec['decoded']} failed={rec['failed']} targets={len(rec['targets'])}")
    print("opcode histogram (all samples):", dict(sorted(all_ops.items())))
    out = Path("out/decode_report.json")
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print("wrote", out)


if __name__ == "__main__":
    main()