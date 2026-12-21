#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
补充实测：量化"先验/几何反推"与原始字段之间的差距。

1. pivot 间隙：反推算法只能重建包围盒质心（CubeRestore 中 bb_pivot = dump_center），
   原始 cube pivot 是任意铰链点。在源语料上计算 |original_pivot - 质心| 的分布，
   衡量 pivot 字段到底丢失了多少信息。
2. 小角度旋转：非零 cube 旋转中，最大轴角 <5° / <10° 的比例；
   这类小角度在仅有面法线/UV 方向的反渲染中难以稳定检出。
3. 左右对称：骨骼名 Left/Right 配对与 pivot z≈0 的比例（对称性先验的适用面）。
"""
import json, glob, os, math, statistics, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILTIN = os.path.join(ROOT, "work", "models", "assets", "ysm", "builtin")
BB_DIR = os.path.join(ROOT, "route-4-artifacts", "bbmodel", "raw")
OUT = os.path.join(ROOT, "route-4-artifacts", "prior-gap.json")

def dist(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))

def gap_summary(gaps):
    if not gaps:
        return {"n": 0}
    gaps.sort()
    n = len(gaps)
    return {
        "n": n,
        "median": statistics.median(gaps),
        "mean": statistics.fmean(gaps),
        "p90": gaps[int(n * 0.9)],
        "max": gaps[-1],
        "frac_within_0.5px": sum(1 for g in gaps if g <= 0.5) / n,
        "frac_within_1px": sum(1 for g in gaps if g <= 1.0) / n,
        "frac_within_2px": sum(1 for g in gaps if g <= 2.0) / n,
    }

def rot_summary(rot_list):
    """rot_list: 每立方体最大轴角（绝对值）。"""
    if not rot_list:
        return {"n": 0}
    n = len(rot_list)
    return {
        "n": n,
        "median_max_angle": statistics.median(rot_list),
        "frac_lt_5deg": sum(1 for a in rot_list if a < 5) / n,
        "frac_lt_10deg": sum(1 for a in rot_list if a < 10) / n,
        "frac_ge_45deg": sum(1 for a in rot_list if a >= 45) / n,
    }

def builtin():
    gaps, rots, bone_piv_z0, lr = [], [], 0, []
    n_bone = 0
    for f in glob.glob(os.path.join(BUILTIN, "**", "models", "*.json"), recursive=True):
        d = json.load(open(f, encoding="utf-8"))
        if "minecraft:geometry" not in d:
            continue
        for g in d["minecraft:geometry"]:
            for b in g.get("bones", []):
                n_bone += 1
                bp = b.get("pivot")
                if bp and abs(bp[2]) < 1e-3:
                    bone_piv_z0 += 1
                nm = (b.get("name") or "")
                if nm.lower().startswith(("left", "right")):
                    lr.append(nm)
                for c in b.get("cubes") or []:
                    o, s, p = c.get("origin"), c.get("size"), c.get("pivot")
                    if o and s and p:
                        centroid = [o[i] + s[i] / 2 for i in range(3)]
                        gaps.append(dist(p, centroid))
                    r = c.get("rotation")
                    if r and any(abs(float(a)) > 1e-6 for a in r):
                        rots.append(max(abs(float(a)) for a in r))
    return {
        "pivot_gap_px": gap_summary(gaps),
        "nonzero_cube_rotation": rot_summary(rots),
        "bones": n_bone,
        "bone_pivot_z_near_zero": bone_piv_z0 / n_bone if n_bone else None,
        "left_right_named_bones": len(lr),
    }

def bbmodel():
    gaps, rots, grp_z0, n_grp = [], [], 0, 0
    for f in glob.glob(os.path.join(BB_DIR, "**", "*.bbmodel"), recursive=True):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        for g in d.get("groups") or []:
            n_grp += 1
            if g.get("origin") and abs(g["origin"][2]) < 1e-3:
                grp_z0 += 1
        for e in d.get("elements") or []:
            if e.get("type") not in (None, "cube"):
                continue
            frm, to, p = e.get("from"), e.get("to"), e.get("origin")
            if frm and to and p:
                centroid = [(frm[i] + to[i]) / 2 for i in range(3)]
                gaps.append(dist(p, centroid))
            r = e.get("rotation")
            if r and any(abs(float(a)) > 1e-6 for a in r):
                rots.append(max(abs(float(a)) for a in r))
    return {
        "pivot_gap_px": gap_summary(gaps),
        "nonzero_element_rotation": rot_summary(rots),
        "groups": n_grp,
        "group_pivot_z_near_zero": grp_z0 / n_grp if n_grp else None,
    }

if __name__ == "__main__":
    result = {"builtin_geometry": builtin(), "bbmodel": bbmodel()}
    json.dump(result, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False, indent=2))
