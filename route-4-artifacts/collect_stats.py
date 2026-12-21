#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
路线④ 统计与预测补全 —— 公开源模型几何/UV/贴图尺寸 + Molang 标识符实测统计。

语料 A: 官方 mod jar 解压出的内置源模型 (minecraft:geometry JSON)
        work/models/assets/ysm/builtin/**/models/*.json (+ animations/*.json)
语料 B: 公开仓库 YesSteveModel/YSM-Model 的 182 个 .bbmodel (Blockbench 工程 JSON)

输出:
  stats.json        全部结构化统计
  stats-tables.md   人读统计表
所有坐标单位均为"像素"（1 像素 = 1/16 方块），与源 JSON 保持一致。
"""
import json, glob, os, re, math, statistics, collections, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILTIN = os.path.join(ROOT, "work", "models", "assets", "ysm", "builtin")
BB_DIR = os.path.join(ROOT, "route-4-artifacts", "bbmodel", "raw")
OUT_JSON = os.path.join(ROOT, "route-4-artifacts", "stats.json")
OUT_MD = os.path.join(ROOT, "route-4-artifacts", "stats-tables.md")

TOL = 1e-6

def near(v, step, tol=1e-4):
    return abs(v / step - round(v / step)) * step < tol

def grid_frac(values, step, tol=1e-4):
    if not values:
        return None
    hit = sum(1 for v in values if near(v, step, tol))
    return hit / len(values)

def angle_multiples_frac(angles, step_deg, tol=0.5):
    if not angles:
        return None
    hit = sum(1 for a in angles if abs(a / step_deg - round(a / step_deg)) * step_deg < tol)
    return hit / len(angles)

# ---------------------------------------------------------------------------
# 语料 A: builtin geometry JSON
# ---------------------------------------------------------------------------
def collect_builtin():
    geo_files = []
    for f in glob.glob(os.path.join(BUILTIN, "**", "models", "*.json"), recursive=True):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        if isinstance(d, dict) and "minecraft:geometry" in d:
            geo_files.append(f)

    bones = []
    cubes = []
    tex = []
    mirror_cube = 0
    cube_with_rotation = 0
    cube_with_pivot = 0
    uv_array = 0
    uv_object = 0

    for f in geo_files:
        d = json.load(open(f, encoding="utf-8"))
        for geo in d.get("minecraft:geometry", []):
            desc = geo.get("description", {})
            tw = desc.get("texture_width")
            th = desc.get("texture_height")
            if tw is not None:
                tex.append((tw, th))
            for b in geo.get("bones", []):
                bp = b.get("pivot")
                brot = b.get("rotation")
                bones.append({"pivot": bp, "rotation": brot, "name": b.get("name")})
                for c in b.get("cubes", []) or []:
                    origin = c.get("origin")
                    size = c.get("size")
                    crot = c.get("rotation")
                    cpiv = c.get("pivot")
                    uv = c.get("uv")
                    if isinstance(uv, list):
                        uv_array += 1
                    elif isinstance(uv, dict):
                        uv_object += 1
                    if c.get("mirror"):
                        mirror_cube += 1
                    if crot is not None:
                        cube_with_rotation += 1
                    if cpiv is not None:
                        cube_with_pivot += 1
                    cubes.append({"origin": origin, "size": size,
                                  "rotation": crot, "pivot": cpiv, "uv": uv})

    # 收集标量
    origin_vals, size_vals, cube_piv_vals, bone_piv_vals = [], [], [], []
    cub_rot_angles, bone_rot_angles = [], []
    for c in cubes:
        origin_vals += c["origin"] or []
        size_vals += c["size"] or []
        if c["pivot"]:
            cube_piv_vals += c["pivot"]
        if c["rotation"]:
            cub_rot_angles += c["rotation"]
    for b in bones:
        if b["pivot"]:
            bone_piv_vals += b["pivot"]
        if b["rotation"]:
            bone_rot_angles += b["rotation"]

    return {
        "files": len(geo_files),
        "bones": len(bones),
        "cubes": len(cubes),
        "median_cubes_per_file": statistics.median(
            [sum(len(b.get("cubes") or []) for b in (g.get("bones", [])))
             for f in geo_files for g in (safe_load(f) or {}).get("minecraft:geometry", [])]
            or [0]),
        "mirror_cubes": mirror_cube,
        "cubes_with_rotation": cube_with_rotation,
        "cubes_with_pivot": cube_with_pivot,
        "uv_array": uv_array,
        "uv_object": uv_object,
        "texture_pairs": collections.Counter(map(str, tex)).most_common(),
        "origin": scalar_block(origin_vals),
        "size": scalar_block(size_vals),
        "cube_pivot": scalar_block(cube_piv_vals),
        "bone_pivot": scalar_block(bone_piv_vals),
        "cube_rotation": angle_block(cub_rot_angles),
        "bone_rotation": angle_block(bone_rot_angles),
        "cube_rotation_nonzero": nonzero_rot_fraction(cubes),
        "bone_rotation_nonzero": nonzero_rot_fraction(bones),
        "symmetry": symmetry_block(cubes, key_origin="origin", key_pivot="pivot"),
    }

def scalar_block(vals):
    vals = [float(v) for v in vals if v is not None]
    if not vals:
        return {"n": 0}
    neg = sum(1 for v in vals if v < -TOL)
    common = {str(k): c for k, c in collections.Counter(round(v, 3) for v in vals).most_common(10)}
    return {
        "n": len(vals),
        "min": min(vals), "max": max(vals), "mean": statistics.fmean(vals),
        "median": statistics.median(vals),
        "frac_integer": grid_frac(vals, 1.0),
        "frac_half_grid": grid_frac(vals, 0.5),
        "frac_quarter_grid": grid_frac(vals, 0.25),
        "frac_1_16_grid": grid_frac(vals, 1/16),
        "frac_zero": sum(1 for v in vals if abs(v) < TOL) / len(vals),
        "frac_negative": neg / len(vals),
        "top_values": common,
        "hist_frac": histogram_fractional(vals),
    }

def safe_load(f):
    try:
        return json.load(open(f, encoding="utf-8"))
    except Exception:
        return None

def nonzero_rot_fraction(records, key="rotation"):
    total = nz = 0
    for r in records:
        rot = r.get(key)
        if rot is None:
            continue
        total += 1
        if any(abs(float(a)) > TOL for a in rot):
            nz += 1
    return {"present": total, "nonzero": nz,
            "frac_nonzero": (nz / total) if total else None}

def angle_block(angles):
    angles = [float(a) for a in angles if a is not None]
    if not angles:
        return {"n": 0}
    return {
        "n": len(angles),
        "frac_zero": sum(1 for a in angles if abs(a) < TOL) / len(angles),
        "frac_mult15": angle_multiples_frac(angles, 15),
        "frac_mult45": angle_multiples_frac(angles, 45),
        "frac_mult90": angle_multiples_frac(angles, 90),
        "top_angles": collections.Counter(round(a, 2) for a in angles).most_common(12),
        "min": min(angles), "max": max(angles),
    }

def histogram_fractional(vals, bins=8):
    """小数部分分布，用于判断是否落在规则网格上。"""
    fr = [abs(v - round(v)) for v in vals]
    hist, edges = [0] * bins, [i / bins for i in range(bins + 1)]
    for x in fr:
        i = min(int(x * bins), bins - 1)
        hist[i] += 1
    total = len(fr)
    return {"edges": [round(e, 3) for e in edges],
            "frac": [round(h / total, 4) for h in hist]}

def symmetry_block(cubes, key_origin, key_pivot):
    n = len(cubes)
    if not n:
        return {"n": 0}
    z0 = x0 = 0
    for c in cubes:
        o = c.get(key_origin)
        if o and abs(o[2]) < 1e-3: z0 += 1
        if o and abs(o[0]) < 1e-3: x0 += 1
    return {"n": n, "origin_z_near_zero": z0 / n, "origin_x_near_zero": x0 / n}

# ---------------------------------------------------------------------------
# 语料 B: bbmodel
# ---------------------------------------------------------------------------
def collect_bbmodel():
    files = sorted(glob.glob(os.path.join(BB_DIR, "**", "*.bbmodel"), recursive=True))
    groups, elements = [], []
    tex = []
    mirror_elem = 0
    elem_with_rotation = 0
    elem_with_pivot = 0
    face_uv_total = face_uv_hit = 0
    mesh_or_other = 0
    parsed = 0

    for f in files:
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        parsed += 1
        res = d.get("resolution") or {}
        if "width" in res:
            tex.append((res.get("width"), res.get("height")))
        for g in d.get("groups", []) or []:
            groups.append({"origin": g.get("origin"), "rotation": g.get("rotation")})
        for e in d.get("elements", []) or []:
            if e.get("type") not in (None, "cube"):
                mesh_or_other += 1
                continue
            frm, to = e.get("from"), e.get("to")
            size = None
            if frm and to:
                size = [to[i] - frm[i] for i in range(3)]
            rot = e.get("rotation")
            origin = e.get("origin")
            if rot not in (None, [0, 0, 0]):
                elem_with_rotation += 1
            if origin is not None:
                elem_with_pivot += 1
            if e.get("mirror"):
                mirror_elem += 1
            faces = e.get("faces") or {}
            for fn, fc in faces.items():
                face_uv_total += 1
                if fc and fc.get("uv"):
                    face_uv_hit += 1
            elements.append({"origin": origin, "size": size, "rotation": rot,
                             "from": frm, "to": to})

    size_vals, origin_vals, piv_vals = [], [], []
    rot_angles, grp_rot_angles, grp_piv_vals = [], [], []
    for e in elements:
        size_vals += e["size"] or []
        origin_vals += e["from"] or []
        if e["origin"]:
            piv_vals += e["origin"]
        if e["rotation"]:
            rot_angles += e["rotation"]
    for g in groups:
        if g["origin"]:
            grp_piv_vals += g["origin"]
        if g["rotation"]:
            grp_rot_angles += g["rotation"]

    return {
        "files": parsed,
        "groups": len(groups),
        "elements": len(elements),
        "median_elements_per_file": statistics.median(
            [len((safe_load(f) or {}).get("elements") or []) for f in files] or [0]),
        "mesh_or_other_elements": mesh_or_other,
        "mirror_elements": mirror_elem,
        "elements_with_rotation": elem_with_rotation,
        "elements_with_pivot": elem_with_pivot,
        "face_uv_total": face_uv_total,
        "face_uv_hit": face_uv_hit,
        "texture_pairs": collections.Counter(map(str, tex)).most_common(),
        "origin": scalar_block(origin_vals),
        "size": scalar_block(size_vals),
        "element_pivot": scalar_block(piv_vals),
        "group_pivot": scalar_block(grp_piv_vals),
        "element_rotation": angle_block(rot_angles),
        "group_rotation": angle_block(grp_rot_angles),
        "element_rotation_nonzero": nonzero_rot_fraction(elements),
        "group_rotation_nonzero": nonzero_rot_fraction(groups),
    }

# ---------------------------------------------------------------------------
# Molang 标识符词表实测
# ---------------------------------------------------------------------------
IDENT_RE = re.compile(r'\b(query|q|variable|v|temp|t|context|c|math|ysm|namespace|fn)\.([A-Za-z_][A-Za-z0-9_]*)')
# 源码中内置 host 注册的符号字面量（builtin/ 子包 + MathDeclarations）
def builtin_symbol_source():
    syms = set()
    host = os.path.join(ROOT, "recon", "ysm-src", "src", "main", "java", "com",
                        "elfmcys", "ysm", "expression", "host")
    for f in glob.glob(os.path.join(host, "**", "*.java"), recursive=True):
        try:
            txt = open(f, encoding="utf-8", errors="ignore").read()
        except Exception:
            continue
        for m in re.findall(r'"([a-z_][a-z0-9_]*)"', txt):
            syms.add(m)
    return syms

def collect_molang():
    strings = []
    for f in glob.glob(os.path.join(BUILTIN, "**", "*.json"), recursive=True):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        walk_strings(d, strings)
    for f in glob.glob(os.path.join(BUILTIN, "**", "*.molang"), recursive=True):
        try:
            strings.append(open(f, encoding="utf-8", errors="ignore").read())
        except Exception:
            pass

    tokens = collections.Counter()
    by_domain = collections.defaultdict(set)
    case_forms = collections.defaultdict(set)
    for s in strings:
        for dom, name in IDENT_RE.findall(s):
            tokens[f"{dom}.{name}"] += 1
            by_domain[dom].add(name)
            case_forms[name.lower()].add(name)

    builtin = builtin_symbol_source()
    builtin_hits = {n for names in by_domain.values() for n in names if n.lower() in builtin}
    # 大小写不唯一的标识符（说明源码里就混有大小写变体，词典恢复才有依据）
    mixed_case = {k: sorted(v) for k, v in case_forms.items() if len(v) > 1}
    return {
        "expression_strings_scanned": len(strings),
        "identifier_occurrences": sum(tokens.values()),
        "unique_identifiers": len(tokens),
        "domains": {k: len(v) for k, v in by_domain.items()},
        "builtin_source_symbols": len(builtin),
        "builtin_symbol_hits": len(builtin_hits),
        "top_identifiers": tokens.most_common(30),
        "mixed_case_identifiers": mixed_case,
    }

def walk_strings(obj, out):
    if isinstance(obj, str):
        if re.search(r'[A-Za-z]\.[A-Za-z_]', obj) and len(obj) < 500:
            out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            walk_strings(v, out)
    elif isinstance(obj, list):
        for v in obj:
            walk_strings(v, out)

# ---------------------------------------------------------------------------
def main():
    builtin = collect_builtin()
    bb = collect_bbmodel()
    molang = collect_molang()
    result = {"builtin_geometry": builtin, "bbmodel": bb, "molang": molang}
    json.dump(result, open(OUT_JSON, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    lines = ["# 路线④ 实测统计表（脚本自动生成）", ""]
    for label, block in [("A. jar 内置几何模型", builtin), ("B. 公开 bbmodel 工程", bb)]:
        lines += [f"## {label}",
                  f"- 文件数: {block['files']}　骨骼/组: {block.get('bones', block.get('groups'))}　立方体/元素: {block['cubes'] if 'cubes' in block else block['elements']}",
                  ""]
        for key in ("origin", "size", "cube_pivot", "element_pivot", "bone_pivot", "group_pivot"):
            blk = block.get(key)
            if blk and blk.get("n"):
                lines.append(f"### {key}（n={blk['n']}）")
                lines.append(f"- 整数比例: {pct(blk.get('frac_integer'))}　半格: {pct(blk.get('frac_half_grid'))}　1/4 格: {pct(blk.get('frac_quarter_grid'))}　1/16 格: {pct(blk.get('frac_1_16_grid'))}　零值: {pct(blk.get('frac_zero'))}")
                lines.append(f"- 范围: [{round(blk['min'],3)}, {round(blk['max'],3)}]　中位数: {round(blk['median'],3)}")
                lines.append("")
        for key in ("cube_rotation", "element_rotation", "bone_rotation", "group_rotation"):
            blk = block.get(key)
            if blk and blk.get("n"):
                lines.append(f"### {key}（n={blk['n']}）")
                lines.append(f"- 零角度: {pct(blk.get('frac_zero'))}　15° 倍数: {pct(blk.get('frac_mult15'))}　45° 倍数: {pct(blk.get('frac_mult45'))}　90° 倍数: {pct(blk.get('frac_mult90'))}")
                lines.append(f"- 常见角度: {blk['top_angles'][:8]}")
                lines.append("")
        if "texture_pairs" in block:
            lines.append(f"### 贴图分辨率 Top: {block['texture_pairs'][:10]}")
            lines.append("")

    lines += ["## C. Molang 标识符",
              f"- 扫描表达式字符串: {molang['expression_strings_scanned']}　标识符出现: {molang['identifier_occurrences']}　去重: {molang['unique_identifiers']}",
              f"- 源码内置符号表: {molang['builtin_source_symbols']}　语料命中内置符号: {molang['builtin_symbol_hits']}",
              f"- 域分布: {molang['domains']}",
              f"- Top 标识符: {molang['top_identifiers'][:15]}",
              f"- 存在多大小写变体的标识符数: {len(molang['mixed_case_identifiers'])}",
              ""]
    open(OUT_MD, "w", encoding="utf-8").write("\n".join(lines))
    print("written:", OUT_JSON)
    print("written:", OUT_MD)
    print(json.dumps({k: {"files": v["files"], "cubes": v.get("cubes", v.get("elements"))} for k, v in result.items() if k != "molang"}, ensure_ascii=False))

def pct(x):
    return "-" if x is None else f"{x*100:.1f}%"

if __name__ == "__main__":
    main()
