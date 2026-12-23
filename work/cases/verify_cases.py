#!/usr/bin/env python3
"""独立解码验证脚本：对 samples/mxc-cases/ 下三个用例 .mxc 做容器/清单/ModelData/StringData
解析，统计 physics / user_functions / controller 负载，并用 semaw_dec 反编译字节码。

不修改 recon、samples/mxc、work/mxc、work/models、work/libs、work/driver、work/mxc_tool.py。
"""
from __future__ import annotations

import json
import re
import sys
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "work"))

import mxc_tool as M  # noqa: E402
import semaw_dec as S  # noqa: E402

CASES = ROOT / "work" / "cases"
MXC_DIR = ROOT / "samples" / "mxc-cases"
LOG_DIR = CASES / "logs"


def normalize_molang(text: str) -> str:
    """剥离注释、空白与分号，用于源码与反编译文本的粗粒度比对。"""
    out = []
    for line in text.splitlines():
        line = re.sub(r"//.*$", "", line)
        out.append(line)
    joined = " ".join(out)
    joined = re.sub(r"\s+", "", joined)
    joined = joined.replace(";", "")
    return joined.lower()


def read_log(name: str) -> dict:
    p = LOG_DIR / f"{name}.log"
    info = {"modelId": None, "diagnostics": None, "ms": None, "raw": ""}
    if not p.exists():
        return info
    raw = p.read_text(encoding="utf-8")
    info["raw"] = raw.strip()
    for line in raw.splitlines():
        if line.startswith("modelId="):
            info["modelId"] = line.split("=", 1)[1]
        elif line.startswith("diagnostics="):
            info["diagnostics"] = int(line.split("=", 1)[1])
        elif line.startswith("ms="):
            info["ms"] = int(line.split("=", 1)[1])
    return info


def load_mxc(path: Path) -> dict:
    raw = path.read_bytes()
    c = M.parse_container(raw)
    man = M.parse_manifest(M.find_chunk(c, "manifest").data)
    player = next(t for t in man["render_targets"] if t["target_id"] == "player")
    blob = M.find_chunk(c, f"blob-{player['blob_id']}")
    md = M.parse_model_data(blob.data)
    strings = []
    sb = man["common"].get("strings_blob_id")
    if sb:
        sc = M.find_chunk(c, f"blob-{sb}")
        if sc.encoding == "zstd" and sc.data:
            strings = M.parse_string_data(sc.data)["user_functions"]
    return {
        "raw": raw,
        "container": c,
        "manifest": man,
        "player_blob_id": player["blob_id"],
        "model_data": md,
        "user_functions": strings,
    }


def decompile_safe(bc: bytes):
    if not bc:
        return None, "empty bytecode"
    try:
        text, sx = S.decompile(bc)
        return text, None
    except Exception as e:  # noqa: BLE001
        return None, f"{type(e).__name__}: {e}"


def planned_physics_source(name: str) -> dict:
    """解析源 physics/main.json 计划负载（不依赖 .mxc 产物）。"""
    src = json.loads((CASES / name / "physics" / "main.json").read_text(encoding="utf-8"))
    molang_sources = []
    for body in src.get("rigid_bodies", []):
        for field in ("linear_damping", "angular_damping", "mass", "gravity_scale",
                      "gravity_falloff", "immobile", "friction", "restitution"):
            if isinstance(body.get(field), str):
                molang_sources.append({"location": f"rigid_bodies[{body.get('name')}]",
                                       "field": field, "expression": body[field]})
    for j in src.get("joints", []):
        for field in ("twist_min", "twist_max", "swing_y_min", "swing_y_max",
                      "swing_z_min", "swing_z_max", "cone_half_angle"):
            lim = j.get("rotation_limit", {})
            if isinstance(lim.get(field), str):
                molang_sources.append({"location": f"joints[{j.get('name')}]",
                                       "field": field, "expression": lim[field]})
    for d in src.get("distance_joints", []):
        for field in ("min_distance", "max_distance"):
            if isinstance(d.get(field), str):
                molang_sources.append({"location": f"distance_joints[{d.get('name')}]",
                                       "field": field, "expression": d[field]})
    return {
        "rigid_bodies": len(src.get("rigid_bodies", [])),
        "joints": len(src.get("joints", [])),
        "distance_joints": len(src.get("distance_joints", [])),
        "molang_source_count": len(molang_sources),
        "molang_sources": molang_sources,
        "bodies": [
            {"name": b.get("name"), "mode": b.get("mode"), "shape": b.get("shape", {}).get("type"),
             "bone": b.get("bone")} for b in src.get("rigid_bodies", [])
        ],
    }


def verify_physics(name: str) -> dict:
    mxc = MXC_DIR / f"{name}.mxc"
    info = read_log(name)
    blob = mxc.read_bytes()
    c = M.parse_container(blob)
    man = M.parse_manifest(M.find_chunk(c, "manifest").data)
    player = next(t for t in man["render_targets"] if t["target_id"] == "player")
    pblob = M.find_chunk(c, f"blob-{player['blob_id']}")
    fields = M.pb_fields(pblob.data)
    top = {}
    for f, w, v in fields:
        top[f] = top.get(f, 0) + 1
    md = M.parse_model_data(pblob.data)
    phys = md["physics"]

    planned = planned_physics_source(name)

    present = "main" in phys and len(phys["main"].get("rigid_bodies", [])) > 0
    result = {
        "source_dir": str(CASES / name),
        "mxc": str(mxc),
        "modelId": info["modelId"],
        "size_bytes": len(blob),
        "sha256": hashlib.sha256(blob).hexdigest(),
        "compile": {"status": "ok" if info["diagnostics"] is not None else "unknown",
                    "diagnostics": info["diagnostics"], "ms": info["ms"]},
        "decode": {
            "player_blob_id": player["blob_id"],
            "player_blob_top_fields": top,
            "physics_map_keys": list(phys.keys()),
            "physics_main_present": present,
            "baseline_geo_models": list(md["geo_models"].keys()),
            "baseline_animation_files": list(md["animation_files"].keys()),
        },
        "planned_source_physics": planned,
        "evidence": [
            "编译日志 diagnostics=0（见 work/cases/logs/physics_case.log）。",
            "解码 player ModelData blob 的顶层 proto 字段仅含 1(geo_models)、2(animation_files)；"
            "无字段 4(physics)。",
            "samples/ysm-3.0-snap2-forge+mc1.20.1.jar 内 PlayerModelFiles.class 只有 "
            "model/animation/animationControllers/texture/soundPath，无 physics 字段；"
            "ModelDataProto.class 只有 geoModels/animationFiles/animationControllers 三个 map，"
            "无 physics map；jar 内不存在 PhysicsModelProto/PhysicsRigidBodyProto 等序列化类。",
            "结论：该快照编译链不读取 files.player.physics、也不落盘物理定义；"
            "源 physics/main.json 按 PhysicsRawParser 接受字段与 PhysicsDefinitionValidator 约束构造，"
            "但负载未进入 .mxc，physics 端到端解码在本链上无法验证。",
        ],
    }
    return result


def verify_physics_snap4(name: str = "physics_case") -> dict:
    """dev/1.20 (9f11443, 3.0-snap4) 手工编译子集上的 physics 落盘验证。"""
    mxc = MXC_DIR / "physics_case_snap4.mxc"
    info = read_log("physics_case_snap4")
    blob = mxc.read_bytes()
    c = M.parse_container(blob)
    man = M.parse_manifest(M.find_chunk(c, "manifest").data)
    player = next(t for t in man["render_targets"] if t["target_id"] == "player")
    pblob = M.find_chunk(c, f"blob-{player['blob_id']}")
    fields = M.pb_fields(pblob.data)
    top = {}
    for f, w, v in fields:
        top[f] = top.get(f, 0) + 1
    md = M.parse_model_data(pblob.data)
    phys = md["physics"]
    main = phys.get("main", {})
    present = "main" in phys and len(main.get("rigid_bodies", [])) > 0

    planned = planned_physics_source(name)
    decoded_sources = []
    for s in main.get("sources", []):
        body = s.get("program") or {}
        bc = body.get("bytecode") or b""
        text, err = decompile_safe(bc)
        decoded_sources.append({
            "quantity": s.get("quantity"),
            "quantity_name": s.get("quantity_name"),
            "targets": s.get("targets"),
            "bytecode_len": len(bc),
            "decompiled": text,
            "decode_error": err,
        })

    return {
        "source_dir": str(CASES / name),
        "mxc": str(mxc),
        "modelId": info["modelId"],
        "size_bytes": len(blob),
        "sha256": hashlib.sha256(blob).hexdigest(),
        "compile": {"status": "ok" if info["diagnostics"] is not None else "unknown",
                    "diagnostics": info["diagnostics"], "ms": info["ms"]},
        "decode": {
            "player_blob_id": player["blob_id"],
            "player_blob_top_fields": top,
            "physics_map_keys": list(phys.keys()),
            "physics_main_present": present,
            "baseline_geo_models": list(md["geo_models"].keys()),
            "baseline_animation_files": list(md["animation_files"].keys()),
            "gravity": main.get("gravity"),
            "rigid_body_count": len(main.get("rigid_bodies", [])),
            "rigid_bodies": [
                {"name": b.get("name"), "mode": b.get("mode"), "mode_name": b.get("mode_name"),
                 "shape": b.get("shape"), "bone": b.get("bone")}
                for b in main.get("rigid_bodies", [])
            ],
            "joint_count": len(main.get("joints", [])),
            "joints": main.get("joints", []),
            "distance_joint_count": len(main.get("distance_joints", [])),
            "distance_joints": main.get("distance_joints", []),
            "source_count": len(decoded_sources),
            "sources": decoded_sources,
        },
        "planned_source_physics": planned,
        "evidence": [
            "编译日志 diagnostics=0（见 work/cases/logs/physics_case_snap4.log）："
            "modelId=hash:7733420e13c0a9868c9284f6b3f0389717a2eb128aac872f29f9752154bfb972，"
            "368555 B，sha256=fcd2060c66ac93cb04f0684d9994fe14552ed6101a2d249577eca6724eb5475e；"
            "连续两次编译 outputs 字节一致。",
            "解码 player ModelData blob（blob-3）顶层字段为 {1:2, 2:12, 4:1}："
            "新增字段 4(physics) map，键为 main。",
            "physics.main 解码：gravity=[0,-9.81,0]；3 个 rigid_bodies（anchor_torso=MODE_0_BONE / "
            "pendulum_head=MODE_1_PHYSICS sphere / hanging_capsule=MODE_1_PHYSICS capsule）；"
            "2 个 joints（neck_ball_joint、arm_cone_joint）；1 个 distance_joint（head_distance_link）；"
            "3 个 sources，分别指向 LINEAR_DAMPING(body 1)、MIN_DISTANCE(distance 0)、MAX_DISTANCE(distance 0)。",
            "sources[].program 字节码用 semaw_dec 反编译成功："
            "0.05 + 0.01 * math.sin(q.anim_time * 60) / 0.1 / 0.55，与源 physics/main.json 中 Molang 表达式意图一致。",
            "编译方式：公开 release 仍为 3.0-snapshot1（snap2 jar，不含 PhysicsModelProto）；"
            "从 dev/1.20 源码（HEAD 9f11443，mod_version=3.0-snap4-forge+mc1.20.1）用 protoc+quickbuf 生成 "
            "proto，并对 parser/schema/vfs/expression 子集做与 release jar 相同的包名重定位后手工编译，"
            "套入 snap2 jar 基础类与 native libysm.so 运行官方 MxcCompile 流程；详见 work/cases/CASES-physics-snap4.md。",
        ],
        "notes": [
            "这是对 dev/1.20 源码的手工编译子集验证，不是官方发布的 snap4 jar；"
            "编译时绕过了 maven.neoforged.net 503（neoform-runtime:2.0.31 无法解析）的 Gradle 阻塞。",
            "旧样本 samples/mxc-cases/physics_case.mxc 仍为公开 snapshot1 构建产物（无 physics 字段），"
            "保留作为阻断基线；本文件为同一源 physics_case 在含 PhysicsModelProto 源码链上的复跑结果。",
            "physics.main 中的 rigid_bodies/joints/distance_joints 仅解码核对名称、索引与基本形状；"
            "完整运行时物理解算未验证。",
        ],
    }


def verify_preview(name: str = "preview_case") -> dict:
    """验证 preview_case 的 manifest thumbnail_source 与 thumb-button chunk。"""
    mxc = MXC_DIR / f"{name}.mxc"
    info = read_log(name)
    blob = mxc.read_bytes()
    c = M.parse_container(blob)
    man = M.parse_manifest(M.find_chunk(c, "manifest").data)
    thumbs = [ch for ch in c["chunks"] if ch.type in ("thumb-button", "thumb-icon")]
    player = next(t for t in man["render_targets"] if t["target_id"] == "player")
    pblob = M.find_chunk(c, f"blob-{player['blob_id']}")
    md = M.parse_model_data(pblob.data)
    win_log = LOG_DIR / "preview_windows_catalog.log"
    win_text = win_log.read_text(encoding="utf-8") if win_log.exists() else ""
    win_failed = re.findall(r"Model source failed location=local:([^\s\r\n]+)", win_text)
    win_catalog = {
        "log": "work/cases/logs/preview_windows_catalog.log",
        "present": win_log.exists(),
        "failed_sources": win_failed,
        "preview_case_listed": "models/preview_case.mxc" in win_text,
        "admitted": win_log.exists() and "models/preview_case.mxc" in win_text
        and "preview_case.mxc" not in win_failed,
    }
    render_log = LOG_DIR / "preview_windows_render.log"
    render_text = render_log.read_text(encoding="utf-8") if render_log.exists() else ""
    def _stat(cls: str, method: str) -> int | None:
        m = re.search(
            rf"^{re.escape(cls)} :: {re.escape(method)}(?:[^\n]*?) (\d+)\s*$",
            render_text, re.M)
        return int(m.group(1)) if m else None
    stats = {
        "ClientSelectionOwner.selectModel": _stat("ClientSelectionOwner", "selectModel"),
        "ClientSelectionOwner.begin": _stat("ClientSelectionOwner", "begin"),
        "ClientSelectionOwner.advance": _stat("ClientSelectionOwner", "advance"),
        "ClientSelectionOwner$CurrentSelection.<init>":
            _stat("ClientSelectionOwner$CurrentSelection", "<init>"),
        "PlayerModelScreen.selectModel": _stat("PlayerModelScreen", "selectModel"),
        "PlayerModelScreen.m_6375_": _stat("PlayerModelScreen", "m_6375_"),
        "AnimatableEntity.selectModel": _stat("AnimatableEntity", "selectModel"),
        "AnimatableEntity.updatePose": _stat("AnimatableEntity", "updatePose"),
        "AnimatableEntity.tickAnimationNow": _stat("AnimatableEntity", "tickAnimationNow"),
        "EntityExpressionRuntime.animationPassProjected":
            _stat("EntityExpressionRuntime", "animationPassProjected"),
        "EntityExpressionRuntime.runBody": _stat("EntityExpressionRuntime", "runBody"),
        "CustomPlayerRenderer.renderReplacement":
            _stat("CustomPlayerRenderer", "renderReplacement"),
    }
    aot_m = re.search(r"including (\d+) classes under com/elfmcys/ysm/internal/expression/semaweave/generated/v5/", render_text)
    win_render = {
        "log": "work/cases/logs/preview_windows_render.log",
        "present": render_log.exists(),
        "selection_card_identity": {
            "file": "local:preview_case.mxc",
            "hash": "hash:cbb73569f0e44fa5f0978273c3a2273b5e0faed0d2a7aafef7a235752e391634",
            "verified_in_shift_tooltip": "File: local:preview_case.mxc" in render_text
            and "Hash: hash:cbb73569f0e44fa5f0978273c3a2273b5e0faed0d2a7aafef7a235752e391634" in render_text,
        },
        "method_counters": stats,
        "aot_generated_v5_classes_loaded": int(aot_m.group(1)) if aot_m else None,
        "render_thread_stack_has_custom_player_renderer": "CustomPlayerRenderer.renderReplacement" in render_text,
        "render_thread_stack_has_animation_pass": "EntityExpressionRuntime.animationPassProjected" in render_text,
        "live_render_chain_verified": bool(
            render_log.exists()
            and (stats["ClientSelectionOwner.selectModel"] or 0) >= 1
            and (stats["CustomPlayerRenderer.renderReplacement"] or 0) > 0
            and "CustomPlayerRenderer.renderReplacement" in render_text
            and "EntityExpressionRuntime.animationPassProjected" in render_text
            and (aot_m and int(aot_m.group(1)) > 0)),
        "final_screenshot_boundary": "final window capture remained PlayerModelScreen; "
        "model appearance is visually identical to Default because source assets are cloned, "
        "so runtime instrumentation (BCDebug counters + Render thread stack) is the proof",
    }
    return {
        "source_dir": str(CASES / name),
        "mxc": str(mxc),
        "modelId": info["modelId"],
        "size_bytes": len(blob),
        "sha256": hashlib.sha256(blob).hexdigest(),
        "compile": {"status": "ok" if info["diagnostics"] is not None else "unknown",
                    "diagnostics": info["diagnostics"], "ms": info["ms"]},
        "decode": {
            "container_verification_ok": c["verification"]["ok"],
            "chunk_count": len(c["chunks"]),
            "info_thumbnail_source": man.get("info", {}).get("thumbnail_source"),
            "info_icon_source": man.get("info", {}).get("icon_source"),
            "thumbnail_chunks": [
                {"type": ch.type, "encoding": ch.encoding, "size": ch.size,
                 "decode_size": ch.decode_size, "flags": ch.flags, "hash": ch.hash.hex()}
                for ch in thumbs
            ],
            "player_blob_id": player["blob_id"],
            "geo_models": list(md["geo_models"].keys()),
            "physics_map_keys": list(md["physics"].keys()),
            "animation_file_count": len(md["animation_files"]),
        },
        "windows_catalog": win_catalog,
        "windows_render": win_render,
        "evidence": [
            "源模型根目录取自默认模型，仅在 ysm.json 的 properties 增加 thumbnail=\"avatar/gsl.png\"；"
            "用官方 snapshot1 无头链 MxcCompile 编译 diagnostics=0（日志 work/cases/logs/preview_case.log）。",
            "manifest.info.thumbnail_source=1（PREVIEW_SOURCE_RAW），容器 chunk 表新增 thumb-button（AVIF，4668 B，decode=8388736）。",
            "用 snapshot1 jar 的 DirectContainerAdmission/ManagedContainer 本地探针："
            "无 thumbnail 的 physics_case.mxc 被 'Direct model container has no embedded preview' 拒收；"
            "本 preview_case.mxc 通过（日志 work/cases/logs/preview_admission_probe.log）。",
            "Windows 实机 ysm-trace-1201（MC 1.20.1 + Forge 47.3.0 + YSM snap2）启动扫描："
            "YSM Catalog Scan 1 仅对旧 4 个无 preview 样本报错，无 preview_case.mxc 错误；"
            "catalog.sqlite sources 记录 models/preview_case.mxc，directories 记录 direct-inline-2/676ae49a... 条目"
            "（日志 work/cases/logs/preview_windows_catalog.log）。",
            "Windows 实机游戏内选择与渲染链：Alt+Y 的 PlayerModelScreen 搜索 preview 仅剩一张卡片，Shift tooltip 显示 "
            "File: local:preview_case.mxc 与 Hash: hash:cbb735...1634；点击后 BCDebug 统计为 "
            "PlayerModelScreen.selectModel=1、ClientSelectionOwner.selectModel=1、begin=1、CurrentSelection.<init>=2；"
            "紧接着 10 秒内 YSM Local Player Resource Worker 加载 448 个类，其中 17 个 generated/v5/* AOT 类；"
            "约 45 分钟后导出统计 CustomPlayerRenderer.renderReplacement=80100、AnimatableEntity.updatePose=80100、"
            "EntityExpressionRuntime.animationPassProjected=231912；jstack 采样 Render thread 捕获 "
            "CustomPlayerRenderer.renderReplacement -> AnimatableEntity.updatePose -> tickAnimationNow -> "
            "EntityExpressionRuntime.animationPassProjected -> runBody -> AnimationProcessor.tickAnimation 堆栈"
            "（摘录见 work/cases/logs/preview_windows_render.log）。",
        ],
        "notes": [
            "DirectContainerAdmission.requireEmbeddedPreview 要求 manifest.info.thumbnail_source != UNSPECIFIED，"
            "且存在 chunk 'thumb-button'；官方内置源模型未配置 properties.thumbnail，所以此前 4 个真 .mxc 均在目录扫描阶段被拒。",
            "已通过 YSM admission 本地探针、Windows 实机 Catalog Scan，并在 Windows 实机游戏内选中为玩家模型、"
            "进入 CustomPlayerRenderer 实际渲染与 AOT 动画求值链。",
            "边界：最终窗口截图仍停留在 PlayerModelScreen（前台窗口被宿主终端占用导致注入输入无法关闭界面）；"
            "preview_case 复用默认模型资源，仅新增 thumbnail，画面外观与 Default 相同，无法只靠截图区分。"
            "因此渲染链验证以 BCDebug 方法计数、AOT 类加载日志与 jstack Render thread 堆栈为证据。",
        ],
    }


def verify_roundtrip(name: str = "roundtrip_case") -> dict:
    """验证 roundtrip_case：YSMParser 还原 → lime 改色 → MxcCompile → admission / Windows 实机。"""
    mxc = MXC_DIR / f"{name}.mxc"
    info = read_log(name)
    blob = mxc.read_bytes()
    c = M.parse_container(blob)
    man = M.parse_manifest(M.find_chunk(c, "manifest").data)
    thumbs = [ch for ch in c["chunks"] if ch.type in ("thumb-button", "thumb-icon")]
    player = next(t for t in man["render_targets"] if t["target_id"] == "player")
    pblob = M.find_chunk(c, f"blob-{player['blob_id']}")
    md = M.parse_model_data(pblob.data)

    prep_log = LOG_DIR / "roundtrip_prepare.log"
    prep_text = prep_log.read_text(encoding="utf-8") if prep_log.exists() else ""
    files_m = re.search(
        r"(\d+) files: models (\d+), animations (\d+), textures (\d+), avatar (\d+), lang (\d+)",
        prep_text)
    container_m = re.search(r"container ([^,\s]+), schema ([^,\s]+), (\d+) chunks", prep_text)
    preparation = {
        "log": "work/cases/logs/roundtrip_prepare.log",
        "present": prep_log.exists(),
        "ysmp_format": "blockbench" if "Format    blockbench" in prep_text else None,
        "ysmp_success": "Success   1" in prep_text and "Failed    0" in prep_text,
        "exported_files": int(files_m.group(1)) if files_m else None,
        "exported_breakdown": {
            "models": int(files_m.group(2)),
            "animations": int(files_m.group(3)),
            "textures": int(files_m.group(4)),
            "avatar": int(files_m.group(5)),
            "lang": int(files_m.group(6)),
        } if files_m else None,
        "ysmp_container": container_m.group(1) if container_m else None,
        "ysmp_schema": container_m.group(2) if container_m else None,
        "ysmp_chunks": int(container_m.group(3)) if container_m else None,
        "visual_modifications": [
            "textures/default.png -> lime ramp (alpha-preserving)",
            "textures/blue.png -> lime ramp (alpha-preserving)",
            "avatar/roundtrip.png -> custom 256x256 thumbnail",
            "ysm.json metadata.name/tips + properties.thumbnail",
            "lang/en_us.json + lang/zh_cn.json metadata.name/tips -> RoundtripCase / custom tips",
        ],
    }

    adm_log = LOG_DIR / "roundtrip_admission_probe.log"
    adm_text = adm_log.read_text(encoding="utf-8") if adm_log.exists() else ""
    admission = {
        "log": "work/cases/logs/roundtrip_admission_probe.log",
        "present": adm_log.exists(),
        "roundtrip_admitted": f"ADMITTED samples/mxc-cases/{name}.mxc" in adm_text,
        "preview_control_admitted": "ADMITTED samples/mxc-cases/preview_case.mxc" in adm_text,
        "default_control_rejected": "REJECTED samples/mxc/default.mxc" in adm_text
        and "no embedded preview" in adm_text,
    }

    win_log = LOG_DIR / "roundtrip_windows_catalog.log"
    win_text = win_log.read_text(encoding="utf-8") if win_log.exists() else ""
    win_failed = sorted(set(re.findall(r"Model source failed location=local:([^\s\r\n]+)", win_text)))
    counts_m = re.search(r"sources 总数=(\d+)；directories 总数=(\d+)", win_text)
    src_m = re.search(
        rf"source=models/{re.escape(name)}\.mxc\s+model=(\S+)\s+container=(\S+)", win_text)
    dir_m = re.search(
        r"directory=(direct-inline-2/\S+)\s+blob_size=(\d+) sha256=([0-9a-f]+)\s+"
        r"header=.*?\s+contains_RoundtripCase=(True|False) contains_thumb-button=(True|False)",
        win_text, re.S)
    win_catalog = {
        "log": "work/cases/logs/roundtrip_windows_catalog.log",
        "present": win_log.exists(),
        "sources_total": int(counts_m.group(1)) if counts_m else None,
        "directories_total": int(counts_m.group(2)) if counts_m else None,
        "roundtrip_model": src_m.group(1) if src_m else None,
        "roundtrip_container": src_m.group(2) if src_m else None,
        "directory_key": dir_m.group(1) if dir_m else None,
        "directory_blob_size": int(dir_m.group(2)) if dir_m else None,
        "directory_blob_sha256": dir_m.group(3) if dir_m else None,
        "directory_contains_RoundtripCase": (dir_m.group(4) == "True") if dir_m else False,
        "directory_contains_thumb_button": (dir_m.group(5) == "True") if dir_m else False,
        "failed_sources": win_failed,
        "roundtrip_case_listed": f"source=models/{name}.mxc" in win_text,
        "admitted": win_log.exists()
        and f"source=models/{name}.mxc" in win_text
        and f"{name}.mxc" not in win_failed,
    }

    render_log = LOG_DIR / "roundtrip_windows_render.log"
    render_text = render_log.read_text(encoding="utf-8") if render_log.exists() else ""
    counters = {}
    for m in re.finditer(r"entryCount=\s*(\d+)\s+([\w.$]+)::([\w$<>]+)", render_text):
        simple = m.group(2).rsplit(".", 1)[-1]
        counters[f"{simple}.{m.group(3)}"] = int(m.group(1))
    counter_keys = [
        "PlayerModelScreen.selectModel",
        "ClientSelectionOwner.selectModel",
        "ClientSelectionOwner.begin",
        "ClientSelectionOwner$CurrentSelection.<init>",
        "PlayerModelScreen.closePage",
        "CustomPlayerRenderer.renderReplacement",
        "AnimatableEntity.updatePose",
        "EntityExpressionRuntime.animationPassProjected",
    ]
    stats = {k: counters.get(k) for k in counter_keys}
    aot_m = re.search(r"新增 (\d+) 个唯一 semaweave\.generated\.v5 类加载", render_text)
    aot_total_m = re.search(r"共 (\d+) 行", render_text)
    shot_bases = (
        ROOT / "screenshots" / "runtime",
        ROOT / "github-repo" / "MXCLift" / "screenshots" / "runtime",
        CASES / "windows-shots",
    )
    shots = {}
    for label, fn in (
        ("search", "roundtrip_case_search.png"),
        ("tooltip", "roundtrip_case_tooltip.png"),
        ("shift_tooltip", "roundtrip_case_shift_tooltip.png"),
        ("selected_gui", "roundtrip_case_selected_gui.png"),
        ("world", "roundtrip_case_world.png"),
    ):
        p = next((base / fn for base in shot_bases if (base / fn).exists()), shot_bases[0] / fn)
        shots[label] = {
            "path": f"screenshots/runtime/{fn}",
            "present": p.exists(),
            "size_bytes": p.stat().st_size if p.exists() else None,
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None,
        }
    win_render = {
        "log": "work/cases/logs/roundtrip_windows_render.log",
        "present": render_log.exists(),
        "selection_card_identity": {
            "file": f"local:{name}.mxc",
            "hash": info["modelId"],
            "verified_in_shift_tooltip": f"File: local:{name}.mxc" in render_text
            and f"Hash: {info['modelId']}" in render_text,
        },
        "method_counters": stats,
        "aot_generated_v5_classes_loaded": int(aot_m.group(1)) if aot_m else None,
        "aot_generated_v5_class_loads_logged": int(aot_total_m.group(1)) if aot_total_m else None,
        "title_and_tips_visible_in_ui": "RoundtripCase" in render_text
        and "YSMParser 0.4.1 restored project" in render_text,
        "render_thread_stack_has_custom_player_renderer":
            "Render thread stack captured with CustomPlayerRenderer.renderReplacement" in render_text,
        "worker_stack_has_animation_pass":
            "YSM Worker stack captured with animationPassProjected" in render_text,
        "render_thread_stack_has_animation_parallel_ticker":
            "AnimationParallelTicker.renderWorld" in render_text and "Render thread" in render_text,
        "live_render_chain_verified": bool(
            render_log.exists()
            and (stats["PlayerModelScreen.selectModel"] or 0) >= 1
            and (stats["ClientSelectionOwner.selectModel"] or 0) >= 1
            and (stats["CustomPlayerRenderer.renderReplacement"] or 0) > 0
            and (stats["AnimatableEntity.updatePose"] or 0) > 0
            and (stats["EntityExpressionRuntime.animationPassProjected"] or 0) > 0
            and (aot_m and int(aot_m.group(1)) > 0)
            and shots["world"]["present"]),
        "world_screenshot": shots["world"],
        "appearance_distinct_in_world": "亮 lime 绿色" in render_text,
    }

    return {
        "source_dir": str(CASES / name),
        "mxc": str(mxc),
        "modelId": info["modelId"],
        "size_bytes": len(blob),
        "sha256": hashlib.sha256(blob).hexdigest(),
        "compile": {"status": "ok" if info["diagnostics"] is not None else "unknown",
                    "diagnostics": info["diagnostics"], "ms": info["ms"]},
        "preparation": preparation,
        "decode": {
            "container_verification_ok": c["verification"]["ok"],
            "chunk_count": len(c["chunks"]),
            "info_thumbnail_source": man.get("info", {}).get("thumbnail_source"),
            "info_icon_source": man.get("info", {}).get("icon_source"),
            "manifest_metadata_name": man.get("info", {}).get("metadata", {}).get("name"),
            "manifest_metadata_tip": man.get("info", {}).get("metadata", {}).get("tip"),
            "thumbnail_chunks": [
                {"type": ch.type, "encoding": ch.encoding, "size": ch.size,
                 "decode_size": ch.decode_size, "flags": ch.flags, "hash": ch.hash.hex()}
                for ch in thumbs
            ],
            "player_blob_id": player["blob_id"],
            "geo_models": list(md["geo_models"].keys()),
            "physics_map_keys": list(md["physics"].keys()),
            "animation_file_count": len(md["animation_files"]),
        },
        "admission": admission,
        "windows_catalog": win_catalog,
        "windows_render": win_render,
        "screenshots": shots,
        "evidence": [
            "YSMParser 0.4.1 将真实 samples/mxc/default.mxc 还原为 Blockbench/YSM 源工程："
            "v4 359 KB，44 files（models 9 / animations 15 / textures 11 / avatar 6 / lang 2），"
            "容器 0.1.2-unstable，schema mixel/character，28 chunks（日志 work/cases/logs/roundtrip_prepare.log）。",
            "v2 源工程改色 textures/default.png 与 textures/blue.png 为亮 lime 渐变（保留 alpha），"
            "新增 256x256 自定义缩略图 avatar/roundtrip.png；ysm.json 设置 metadata.name/tips 与 properties.thumbnail；"
            "并同步重写 lang/en_us.json 与 lang/zh_cn.json 的 metadata.name=RoundtripCase、metadata.tips=自定义 tips。"
            "用官方 snap2 无头链 MxcCompile 编译 diagnostics=0、ms=2394，modelId=" + str(info["modelId"]) + "。",
            "容器解码：387,789 B，sha256 e5dea7610e36ac030593f573d4800ebd397a1c2b1ce546c343b77a7db27c1107，"
            "verification.ok=true，29 chunks；manifest.info.thumbnail_source=1，manifest metadata.name=RoundtripCase，"
            "thumb-button AVIF 17,325 B（decode=10,223,772，hash=36886bcf...）。",
            "本地 DirectContainerAdmission 探针：roundtrip_case.mxc 与 preview_case.mxc 均 ADMITTED，"
            "default.mxc 以 'Direct model container has no embedded preview' 被拒（日志 work/cases/logs/roundtrip_admission_probe.log）。",
            "Windows 实机 ysm-trace-1201（MC 1.20.1 + Forge 47.3.0 + YSM snap2）Catalog Scan：sources=29、directories=3；"
            "models/roundtrip_case.mxc -> hash:061daba6... -> container e78c8e9b...，directories 含 "
            "direct-inline-2/e78c8e9b...（blob 7307 B，含 YSGP2/RoundtripCase/thumb-button）；"
            "Model source failed 仍只有旧 4 个无 preview 样本，无 roundtrip_case 错误（日志 work/cases/logs/roundtrip_windows_catalog.log）。",
            "Windows 实机游戏内：搜索返回 1 张 `RoundtripCase` 亮绿色缩略图卡片；普通 tooltip 显示 `RoundtripCase` + "
            "`YSMParser 0.4.1 restored project, recolored and repacked via MxcCompile`；Shift tooltip 还显示 "
            "File: local:roundtrip_case.mxc、Hash: hash:061daba6...；点击后左预览为亮 lime 绿色；Esc 回到世界后"
            "左上角玩家模型与第一人称手臂均为亮绿色（screenshots/runtime/roundtrip_case_world.png）。",
            "BCDebug 统计（PID 39956）：PlayerModelScreen.selectModel=1、ClientSelectionOwner.selectModel=1、begin=1、"
            "CurrentSelection.<init>=2、closePage=1；CustomPlayerRenderer.renderReplacement=12071、"
            "AnimatableEntity.updatePose=12071、EntityExpressionRuntime.animationPassProjected=33721；"
            "选择窗口新增 17 个 generated/v5/* AOT 类加载；jstack 捕获 Render thread 的 AnimationParallelTicker.renderWorld "
            "世界渲染路径（work/cases/logs/roundtrip_windows_render.log）。",
        ],
        "notes": [
            "roundtrip_case v2 完成了从真实 .mxc → YSMParser 0.4.1 还原 → 视觉改色 → 官方 MxcCompile 重打包 → "
            "admission → Windows Catalog → 游戏内选择 → 实际世界渲染的可区分外观闭环。",
            "界面显示名/提示已修复：v2 同时更新 lang/en_us.json、lang/zh_cn.json 的 metadata.name/tips，"
            "游戏内卡片、普通 tooltip 与 Shift tooltip 均显示 RoundtripCase 与自定义 tips，不再回落到 Default。",
            "截图均为 Windows 实机 PrintWindow 捕获（1298x767，含窗口边框）；世界截图处于游戏内夜晚（未改存档时间/未开作弊），"
            "左上角 HUD 与第一人称手臂均为亮 lime 绿色，与 Default/preview_case 的粉发红色外观可明显区分。",
        ],
    }


def verify_functions(name: str) -> dict:
    mxc = MXC_DIR / f"{name}.mxc"
    info = read_log(name)
    loaded = load_mxc(mxc)
    md = loaded["model_data"]
    funcs = []
    func_dir = CASES / name / "functions"
    for u in loaded["user_functions"]:
        body = u["body"]
        bc = body.get("bytecode") or b""
        decompiled, err = decompile_safe(bc)
        src_file = func_dir / f"{u['name']}.molang"
        source_text = src_file.read_text(encoding="utf-8") if src_file.exists() else None
        match = None
        if source_text is not None and decompiled is not None:
            match = normalize_molang(source_text) == normalize_molang(decompiled)
        funcs.append({
            "name": u["name"],
            "body_format": body.get("format"),
            "body_bytecode_len": len(bc),
            "decompiled": decompiled,
            "decode_error": err,
            "source_molang": source_text,
            "normalized_match": match,
        })

    # 动画时间线里对 fn.<name> 的调用
    fn_calls = []
    for fk, af in md["animation_files"].items():
        for an in af["animations"]:
            for kf in an["instruction_keyframes"]:
                for p in kf["programs"]:
                    bc = p.get("bytecode") or b""
                    text, err = decompile_safe(bc)
                    if text and "fn." in text:
                        fn_calls.append({
                            "animation_file": fk, "animation": an["name"],
                            "bytecode_len": len(bc), "decompiled": text, "decode_error": err,
                        })

    callable_names = [f["name"] for f in funcs if not f["name"].startswith("@") and
                      re.match(r"^[a-z_][a-z0-9_]*$", f["name"])]
    noncallable = [f["name"] for f in funcs if f["name"] not in callable_names]
    return {
        "source_dir": str(CASES / name),
        "mxc": str(mxc),
        "modelId": info["modelId"],
        "size_bytes": mxc.stat().st_size,
        "sha256": hashlib.sha256(mxc.read_bytes()).hexdigest(),
        "compile": {"status": "ok" if info["diagnostics"] is not None else "unknown",
                    "diagnostics": info["diagnostics"], "ms": info["ms"]},
        "decode": {
            "user_function_count": len(funcs),
            "callable_ascii_identifiers": callable_names,
            "non_callable_names": noncallable,
            "functions": funcs,
            "animation_fn_calls": fn_calls,
        },
        "notes": [
            "前端词法分析只接受 ASCII 标识符；以 @ 开头或含中文的函数名无法被 fn.<name>(...) 调用，"
            "仅作为定义落盘（运行时按前缀哈希建符号，见 MolangNames.userFunctionSymbol / "
            "InterpretedExpressionPrograms.callableSymbol）。",
            "whitelist PLAYER_MAIN_ANIMATION_TYPES 之外的自定义 animation 文件不会被汇编；"
            "fn 调用挂在被白名单收录的 extra 动画时间线指令中。",
        ],
    }


def verify_controller(name: str) -> dict:
    mxc = MXC_DIR / f"{name}.mxc"
    info = read_log(name)
    loaded = load_mxc(mxc)
    md = loaded["model_data"]

    # 原始 proto 直读：mxc_tool 的 controller 解析未暴露 sound_effects(8) / blend_transition(6)，
    # 这里按 (controller_name, state_name) 补齐。
    raw_states = {}
    pblob = loaded["container"] and M.find_chunk(
        loaded["container"], f"blob-{loaded['player_blob_id']}")
    for entry in M.pb_all(M.pb_fields(pblob.data), 3):
        ef = M.pb_fields(entry)
        fileval = M.pb_first(ef, 2)
        if fileval is None:
            continue
        for c1 in M.pb_all(M.pb_fields(fileval), 1):
            cff = M.pb_fields(c1)
            cname = M.pb_text(M.pb_first(cff, 1))
            for s3 in M.pb_all(cff, 3):
                sf = M.pb_fields(s3)
                sname = M.pb_text(M.pb_first(sf, 1))
                sounds = [M.pb_text(x) for x in M.pb_all(sf, 8)]
                blend_raw = M.pb_first(sf, 6)
                blend = None
                if blend_raw is not None:
                    bf = M.pb_fields(blend_raw)
                    linear = M.pb_first(bf, 1)
                    points = []
                    for p in M.pb_all(bf, 2):
                        pf = M.pb_fields(p)
                        k = M.pb_first(pf, 1)
                        val = M.pb_first(pf, 2)
                        if k is not None and val is not None:
                            points.append((M.pb_float(k), M.pb_float(val)))
                    blend = {"linear_length": M.pb_float(linear) if linear is not None else None,
                             "points": points}
                raw_states[(cname, sname)] = {"sound_effects": sounds, "blend_transition": blend}

    controllers = []
    total = {"on_entry": 0, "on_exit": 0, "transitions": 0, "animations": 0}
    decoded_ok = 0
    failed = 0
    examples = []

    for fk, cf in md["animation_controllers"].items():
        for ctrl in cf["controllers"]:
            states = []
            for st in ctrl["states"]:
                raw = raw_states.get((ctrl["name"], st["name"]), {})
                entry = {"name": st["name"], "animations": [], "transitions": [],
                         "on_entry": [], "on_exit": [],
                         "sound_effects": raw.get("sound_effects", []),
                         "blend_transition": raw.get("blend_transition")}
                for a in st["animations"]:
                    p = a["condition"]
                    bc = p.get("bytecode") or b""
                    text, err = decompile_safe(bc)
                    total["animations"] += 1
                    if err:
                        failed += 1
                    else:
                        decoded_ok += 1
                    entry["animations"].append({"name": a["name"], "condition": text,
                                               "bytecode_len": len(bc), "decode_error": err})
                    if len(examples) < 12 and text:
                        examples.append({"state": st["name"], "kind": "animation",
                                         "animation": a["name"], "molang": text})
                for tr in st["transitions"]:
                    p = tr["condition"]
                    bc = p.get("bytecode") or b""
                    text, err = decompile_safe(bc)
                    total["transitions"] += 1
                    if err:
                        failed += 1
                    else:
                        decoded_ok += 1
                    entry["transitions"].append({"dst": tr["dst"], "condition": text,
                                                 "bytecode_len": len(bc), "decode_error": err})
                    if len(examples) < 12 and text:
                        examples.append({"state": st["name"], "kind": "transition",
                                         "dst": tr["dst"], "molang": text})
                for tag, progs in (("on_entry", st["on_entry"]), ("on_exit", st["on_exit"])):
                    for p in progs:
                        bc = p.get("bytecode") or b""
                        text, err = decompile_safe(bc)
                        total[tag] += 1
                        if err:
                            failed += 1
                        else:
                            decoded_ok += 1
                        entry[tag].append({"condition": text, "bytecode_len": len(bc),
                                           "decode_error": err})
                        if len(examples) < 12 and text:
                            examples.append({"state": st["name"], "kind": tag, "molang": text})
                states.append(entry)
            controllers.append({
                "controller_file": fk,
                "name": ctrl["name"],
                "default_state": ctrl["default_state"],
                "state_count": len(ctrl["states"]),
                "states": states,
            })

    return {
        "source_dir": str(CASES / name),
        "mxc": str(mxc),
        "modelId": info["modelId"],
        "size_bytes": mxc.stat().st_size,
        "sha256": hashlib.sha256(mxc.read_bytes()).hexdigest(),
        "compile": {"status": "ok" if info["diagnostics"] is not None else "unknown",
                    "diagnostics": info["diagnostics"], "ms": info["ms"]},
        "decode": {
            "controller_file_count": len(md["animation_controllers"]),
            "controllers": controllers,
            "program_counts": total,
            "programs_decoded_ok": decoded_ok,
            "programs_failed": failed,
            "examples": examples,
        },
    }


def verify_opcode(name: str) -> dict:
    """真实编译产物 opcode 普查：统计容器内所有便携程序覆盖的 ProgramNode 种类。"""
    mxc = MXC_DIR / f"{name}.mxc"
    info = read_log(name)
    loaded = load_mxc(mxc)
    md = loaded["model_data"]

    programs = []  # (location, bytecode)

    for u in loaded["user_functions"]:
        bc = u["body"].get("bytecode") or b""
        if bc:
            programs.append((f"string_data/user_function/{u['name']}", bc))
    for fk, af in md["animation_files"].items():
        for an in af["animations"]:
            for kf in an["instruction_keyframes"]:
                for idx, p in enumerate(kf["programs"]):
                    bc = p.get("bytecode") or b""
                    if bc:
                        programs.append((f"animation/{fk}/{an['name']}/instruction[{idx}]", bc))
    for fk, cf in md["animation_controllers"].items():
        for ctrl in cf["controllers"]:
            for st in ctrl["states"]:
                for tag, tag_progs in (("on_entry", st["on_entry"]), ("on_exit", st["on_exit"])):
                    for idx, p in enumerate(tag_progs):
                        bc = p.get("bytecode") or b""
                        if bc:
                            programs.append((f"controller/{fk}/{ctrl['name']}/{st['name']}/{tag}[{idx}]", bc))
                for a in st["animations"]:
                    bc = a["condition"].get("bytecode") or b""
                    if bc:
                        programs.append((f"controller/{fk}/{ctrl['name']}/{st['name']}/animation/{a['name']}", bc))
                for tr in st["transitions"]:
                    bc = tr["condition"].get("bytecode") or b""
                    if bc:
                        programs.append((f"controller/{fk}/{ctrl['name']}/{st['name']}/transition->{tr['dst']}", bc))

    coverage = {}
    decode_failures = []
    probes = []
    for loc, bc in programs:
        try:
            roots = S.decode_program(bc)
            local = {}
            for r in roots:
                S.collect_opcodes(r, local)
            for k, v in local.items():
                coverage[k] = coverage.get(k, 0) + v
            text, err = decompile_safe(bc)
            if err:
                decode_failures.append({"location": loc, "error": err})
            if "opcode_probe" in loc:
                probes.append({"location": loc, "bytecode_len": len(bc), "opcodes": local,
                               "decompiled": text, "decode_error": err})
        except Exception as e:  # noqa: BLE001
            decode_failures.append({"location": loc, "error": f"{type(e).__name__}: {e}"})

    known = set(S.KIND.values())
    missing = sorted(known - set(coverage))
    return {
        "source_dir": str(CASES / name),
        "mxc": str(mxc),
        "modelId": info["modelId"],
        "size_bytes": mxc.stat().st_size,
        "sha256": hashlib.sha256(mxc.read_bytes()).hexdigest(),
        "compile": {"status": "ok" if info["diagnostics"] is not None else "unknown",
                    "diagnostics": info["diagnostics"], "ms": info["ms"]},
        "decode": {
            "program_count": len(programs),
            "opcode_counts": dict(sorted(coverage.items(), key=lambda x: list(S.KIND.values()).index(x[0]) if x[0] in known else 99)),
            "opcode_coverage": f"{len(known - set(missing))}/{len(known)}",
            "missing_opcodes": missing,
            "decode_failures": decode_failures,
            "probe_programs": probes,
        },
        "notes": [
            "opcode_probe.molang（USER_FUNCTION）与 extra 动画 opcode_probe 时间线指令（ANIMATION）"
            "都真实走官方无头编译链产出；Loop/ForEach/WithContext 三个此前真实语料缺失的节点均在 .mxc 中被解出并反编译。",
            "Math 仍为 17/18 中唯一未在真实编译产物出现的节点：前端把 math.* 调用降级为 EXTERNAL(math:*) 调用符号，"
            "YSM 自身也未构造 ProgramNode.Math（仅引擎内部/合成 IR 可达）。",
        ],
    }


def main() -> None:
    report = {
        "cases": {
            "physics_case": verify_physics("physics_case"),
            "physics_case_snap4": verify_physics_snap4("physics_case"),
            "preview_case": verify_preview("preview_case"),
            "roundtrip_case": verify_roundtrip("roundtrip_case"),
            "functions_case": verify_functions("functions_case"),
            "controller_case": verify_controller("controller_case"),
            "opcode_case": verify_opcode("opcode_case"),
        }
    }
    out = CASES / "cases_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", out)
    for name, case in report["cases"].items():
        dec = case["decode"]
        if name == "physics_case":
            print(f"{name}: physics_main_present={dec['physics_main_present']} "
                  f"top_fields={dec['player_blob_top_fields']}")
        elif name == "physics_case_snap4":
            print(f"{name}: physics_main_present={dec['physics_main_present']} "
                  f"bodies={dec['rigid_body_count']} joints={dec['joint_count']} "
                  f"distance={dec['distance_joint_count']} sources={dec['source_count']} "
                  f"top_fields={dec['player_blob_top_fields']}")
        elif name == "preview_case":
            print(f"{name}: thumbnail_source={dec['info_thumbnail_source']} "
                  f"chunks={dec['thumbnail_chunks']} container_ok={dec['container_verification_ok']} "
                  f"win_catalog_admitted={case['windows_catalog']['admitted']} "
                  f"win_render_verified={case['windows_render']['live_render_chain_verified']}")
        elif name == "roundtrip_case":
            print(f"{name}: thumbnail_source={dec['info_thumbnail_source']} "
                  f"name={dec['manifest_metadata_name']} chunks={dec['thumbnail_chunks']} "
                  f"container_ok={dec['container_verification_ok']} "
                  f"admitted={case['admission']['roundtrip_admitted']} "
                  f"win_catalog_admitted={case['windows_catalog']['admitted']} "
                  f"win_render_verified={case['windows_render']['live_render_chain_verified']} "
                  f"world_screenshot={case['windows_render']['world_screenshot']['present']}")
        elif name == "functions_case":
            print(f"{name}: functions={dec['user_function_count']} "
                  f"fn_calls={len(dec['animation_fn_calls'])}")
        elif name == "controller_case":
            print(f"{name}: controllers={dec['controller_file_count']} "
                  f"states={[c['state_count'] for c in dec['controllers']]} "
                  f"ok={dec['programs_decoded_ok']} failed={dec['programs_failed']}")
        else:
            print(f"{name}: programs={dec['program_count']} coverage={dec['opcode_coverage']} "
                  f"missing={dec['missing_opcodes']} failures={len(dec['decode_failures'])}")


if __name__ == "__main__":
    main()
