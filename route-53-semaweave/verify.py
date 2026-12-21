#!/usr/bin/env python3
"""
Round-trip verification pipeline for the Semaweave branch.

Steps:
  1. Read harness results.json (Molang source -> PortableProgram bytes) and
     synthetic.json (IR nodes built directly against the engine API).
  2. Decode every payload with the independent Python decoder (decompile.py).
  3. Ask the official harness to recompile the decompiled Molang text, compare
     bytes; when bytes differ, compare normalized ASTs.
  4. Ask the official harness to decode -> re-encode the original payload
     (codec round-trip) and check byte stability.
  5. Write verify-report.json and print a summary table.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
JDK = HERE.parent / "tools" / "jdk-21.0.13.1+2" / "bin" / "java"
ENGINE = HERE / "libs" / "semaweave-engine-0.1.0-SNAPSHOT.jar"
BUILD = HERE / "build"

sys.path.insert(0, str(HERE))
import decompile as D  # noqa: E402


def run_harness(mode: str, in_path: str | None, out_path: str) -> dict:
    cmd = [str(JDK), "-cp", f"{BUILD}:{ENGINE}", "SemaweaveHarness", mode]
    if in_path is not None:
        cmd += [in_path]
    cmd += [out_path]
    subprocess.run(cmd, check=True, cwd=HERE)
    return json.load(open(out_path, encoding="utf-8"))


def main() -> None:
    results = json.load(open(HERE / "results.json", encoding="utf-8"))["results"]
    synthetic = json.load(open(HERE / "synthetic.json", encoding="utf-8"))["results"]

    entries = []
    recompile_cases = []
    reencode_cases = []

    for r in results + synthetic:
        entry = {
            "id": r["id"],
            "source": r.get("source", ""),
            "mode": r.get("mode", ""),
            "original_ok": r["ok"],
            "original_hex": r.get("hex", ""),
            "error": r.get("error", ""),
            "synthetic": r.get("mode") == "SYNTHETIC",
        }
        if r["ok"]:
            try:
                roots = D.decode_program(bytes.fromhex(r["hex"]))
                entry["molang"] = D.program_to_molang(roots)
                entry["ast"] = [D.normalize(n) for n in roots]
                entry["decode_ok"] = True
            except D.DecodeError as e:
                entry["decode_ok"] = False
                entry["error"] = "decode: " + str(e)
            # recompile input: empty molang (Unset root) -> null so the frontend
            # emits the same Unset node.
            text = entry["molang"] if entry["molang"] else "null"
            mode = r.get("mode", "EXPRESSION")
            if mode == "SYNTHETIC":
                mode = "EXPRESSION"
            recompile_cases.append({"id": r["id"], "source": text, "mode": mode})
            reencode_cases.append({"id": r["id"], "hex": r["hex"]})
        entries.append(entry)

    # Molang round-trip: decompiled text recompiled by the official frontend.
    (HERE / "recompile-in.json").write_text(
        json.dumps(recompile_cases, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    recompiled = run_harness("recompile", str(HERE / "recompile-in.json"), str(HERE / "recompiled.json"))
    recompiled_by = {r["id"]: r for r in recompiled["results"]}

    # Codec round-trip: decode original payload, re-encode, check byte stability.
    (HERE / "reencode-in.json").write_text(
        json.dumps(reencode_cases, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    reencoded = run_harness("reencode", str(HERE / "reencode-in.json"), str(HERE / "reencoded.json"))
    reencoded_by = {r["id"]: r for r in reencoded["results"]}

    n_total = 0
    n_byte = 0
    n_ast = 0
    n_ir_only = 0
    n_recompile_fail = 0
    n_decode_fail = 0
    n_codec_stable = 0
    n_codec_total = 0
    rows = []

    def has_math_node(ast):
        if isinstance(ast, list):
            if ast and ast[0] == "math":
                return True
            return any(has_math_node(x) for x in ast)
        return False

    for e in entries:
        if not e["original_ok"]:
            rows.append({**e, "verdict": "frontend-rejected"})
            continue
        n_total += 1
        if not e["decode_ok"]:
            n_decode_fail += 1
            rows.append({**e, "verdict": "decode-failed"})
            continue

        rc = recompiled_by.get(e["id"])
        if rc is None or not rc["ok"]:
            n_recompile_fail += 1
            rows.append({**e, "verdict": "recompile-failed", "recompile_error": rc and rc.get("error")})
            continue

        if e["original_hex"] == rc["hex"]:
            verdict = "byte-identical"
            n_byte += 1
        else:
            # compare normalized ASTs
            try:
                rc_roots = D.decode_program(bytes.fromhex(rc["hex"]))
                rc_ast = [D.normalize(n) for n in rc_roots]
                if rc_ast == e["ast"]:
                    verdict = "ast-equivalent-bytes-differ"
                    n_ast += 1
                else:
                    verdict = "ast-differ"
            except D.DecodeError as ex:
                verdict = "ast-compare-failed"
                e["recompile_error"] = str(ex)

        # codec stability
        re = reencoded_by.get(e["id"])
        codec_stable = bool(re and re.get("stable"))
        n_codec_total += 1
        if codec_stable:
            n_codec_stable += 1

        # Synthetic IR-only opcodes (e.g. Math node) have no Molang spelling in this
        # frontend snapshot; Molang round-trip is not applicable to them.
        if e["synthetic"] and has_math_node(e["ast"]):
            verdict = "ir-only-opcode"
            n_ir_only += 1

        rows.append(
            {
                **e,
                "verdict": verdict,
                "recompiled_hex": rc["hex"],
                "recompiled_molang": rc.get("source", ""),
                "codec_stable": codec_stable,
            }
        )

    summary = {
        "total": n_total,
        "byte_identical": n_byte,
        "ast_equivalent_bytes_differ": n_ast,
        "ir_only_opcode": n_ir_only,
        "ast_differ": sum(1 for r in rows if r["verdict"] == "ast-differ"),
        "recompile_failed": n_recompile_fail,
        "decode_failed": n_decode_fail,
        "codec_roundtrip_total": n_codec_total,
        "codec_roundtrip_stable": n_codec_stable,
    }
    report = {"summary": summary, "rows": rows}
    (HERE / "verify-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"{'id':22s} {'verdict':32s} codec")
    for r in rows:
        print(f"{r['id']:22s} {r['verdict']:32s} {r.get('codec_stable', '-')}")
    print()
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
