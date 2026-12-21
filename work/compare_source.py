#!/usr/bin/env python3
"""Cross-validate decompiled Semaweave programs against the ORIGINAL Molang source
strings of the same official source models that were compiled to .mxc."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import mxc_tool as M
import semaw_dec as S
import batch_decode as B

NUM = re.compile(r"(?<![\w.])(\d+\.\d+|\d+)(?![\w.])")


def collect_expr_strings(obj, out):
    """Collect every string that looks like a Molang expression from animation json."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str):
                if k in ("pre", "post", "expr", "expression", "condition", "value") or (
                    k in ("rotation", "position", "scale", "vector") and not v.startswith("math.") and False
                ):
                    out.append(v)
            else:
                collect_expr_strings(v, out)
    elif isinstance(obj, list):
        # keyframes: {"post": [...], "pre": [...], "time": 0}
        for v in obj:
            if isinstance(v, str):
                out.append(v)
            else:
                collect_expr_strings(v, out)


def norm(s: str) -> str:
    s = s.strip().rstrip(";").lower()
    s = re.sub(r"\s+", "", s)
    return s


def num_norm(s: str) -> str:
    """Normalise float spellings so 0.7 and 0.70 and 0.700000 match."""
    def repl(m):
        try:
            f = float(m.group(1))
        except ValueError:
            return m.group(1)
        if f.is_integer():
            return str(int(f))
        return repr(round(f, 6))
    return NUM.sub(repl, s)


def main():
    samples = sys.argv[1:]
    total = matched = 0
    per = []
    for mxc_path in samples:
        name = Path(mxc_path).stem
        base = Path("models/assets/ysm/builtin")
        src = base / "default" if name == "default" else base / "wine_fox" / name.replace("wine_fox_", "")
        if not src.exists():
            print("source dir missing", src)
            continue
        exprs = set()
        for jf in list(src.rglob("animations/*.json")) + list(src.rglob("animations/**/*.json")):
            try:
                obj = json.loads(jf.read_text(encoding="utf-8"))
            except Exception:
                continue
            tmp = []
            collect_expr_strings(obj, tmp)
            for e in tmp:
                if e and e not in ("1", "0", "true", "false"):
                    exprs.add(norm(e))
                    exprs.add(num_norm(norm(e)))
        # decompile every program in every render target
        raw = Path(mxc_path).read_bytes()
        c = M.parse_container(raw)
        man = M.parse_manifest(M.find_chunk(c, "manifest").data)
        dec = []
        for rt in man["render_targets"]:
            ch = M.find_chunk(c, f"blob-{rt['blob_id']}")
            if ch.encoding != "zstd":
                continue
            try:
                md = M.parse_model_data(ch.data)
            except Exception:
                continue
            md["user_functions"] = []
            for loc, prog in B.iter_programs(md):
                if prog.get("bytecode"):
                    text, _ = S.decompile(prog["bytecode"])
                    if text:
                        dec.append(text)
        hit = 0
        for t in dec:
            n = norm(t)
            if n in exprs or num_norm(n) in exprs:
                hit += 1
        total += len(dec)
        matched += hit
        per.append({"sample": name, "prog_count": len(dec), "exact_match_original": hit,
                    "rate": round(hit / len(dec), 3) if dec else 0, "source_expr_pool": len(exprs)})
        print(per[-1])
    print("TOTAL", matched, "/", total, round(matched / total, 3) if total else 0)
    Path("out/source_match_report.json").write_text(json.dumps(per, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()