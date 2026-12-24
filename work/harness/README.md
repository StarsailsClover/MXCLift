# work/harness — YSM 3.0 `.mxc` 烘焙→反推→对账自动 harness

一条命令跑完「官方源模型 → 官方无头编译为 `.mxc` → 独立 Python 容器/字节码解码 → YSMParser 还原为 Blockbench/Bedrock 几何工程 → 与原版源模型逐项对账」，输出结构化 JSON + Markdown 汇总表。

## 依赖（均已在仓库内就绪）

| 组件 | 路径 |
|---|---|
| JDK 21 | `tools/jdk-21.0.13.1+2/bin/java` |
| 无头编译驱动 | `work/driver/out`（`MxcCompile` + `net.minecraft.util.StringUtil` 桩） |
| 官方 jar（只读） | `samples/ysm-3.0-snap2-forge+mc1.20.1.jar` |
| 运行期依赖 | `work/libs/*.jar` |
| 原生库 | `work/native/META-INF/native/libysm.so` |
| 独立解码器 | `work/mxc_tool.py`（容器/proto/physics/controller/StringData）、`work/semaw_dec.py`（Semaweave 字节码） |
| YSMParser 本机编译 | `work/ysmp-build/YSMParser/YSMParser`（v0.4.1 源码构建；release 二进制要 glibc 2.38，本机 2.35 跑不起） |
| 音频解码校验 | `ffmpeg`（PATH 中可用；对发生 Opus 转码的音轨解码 PCM 比对时长/SNR/相关性） |

## 用法

```bash
cd <repo-root>

# 1) 单模型（已有 mxc，复用已有还原目录，只做解码+对账）
python3 work/harness/harness.py run --name default \
  --src work/models/assets/ysm/builtin/default \
  --mxc samples/mxc/default.mxc --ysmp-out work/ysmp-out/default --skip-ysmp

# 2) 单模型全链（无 mxc 时自动编译；指定 --recompile 强制重编译；YSMParser 输出到指定目录）
python3 work/harness/harness.py run --name misc_1_alex \
  --src recon/ysm-src/src/main/resources/assets/ysm/builtin/misc/1_alex \
  --mxc samples/mxc-misc/misc_1_alex.mxc --ysmp-out work/harness/ysmp/misc_1_alex --recompile

# 3) 批量：corpus json 为 [{"name","src","mxc","ysmp_out","skip_ysmp"?,"recompile"?}]
python3 work/harness/harness.py corpus --corpus work/harness/corpus_winefox.json --out work/harness/out

# 4) 重新汇总已有 per-model json
python3 work/harness/harness.py summary --out work/harness/out
```

## corpus 清单

<!-- Git  Hu b@ Stars  ailsClov er -->
| corpus | 内容 |
|---|---|
| `corpus_baseline.json` | 首轮 4 样本（default + wine_fox 01/07/22），复用 `work/ysmp-out/` |
| `corpus_winefox.json` | wine_fox 全 22 子模型（`samples/mxc-all/wine_fox_*.mxc`） |
| `corpus_cases.json` | `physics_case` / `functions_case` / `controller_case`（`samples/mxc-cases/`） |
| （misc 4 个） | 已用 `run --recompile` 单个跑过，mxc 在 `samples/mxc-misc/` |

<!-- G  it   H   ub   @ S  tar s  ai   l  s Cl   o ve r -->
## 输出

- `work/harness/out/<name>.json`：单模型全量结果（compile / decode / ysmp / compare）
- `work/harness/out/summary.json` + `summary.md`：汇总表与合计
- `work/harness/ysmp/<name>/<containerName>/`：YSMParser 还原工程
- `work/harness/out/<name>.compile.log`：重编译时的完整 stdout/stderr

## 指标口径

- **decode**：所有渲染目标的 `ModelData`（zstd blob）+ `StringData.user_functions` 中的 Semaweave 程序逐个解码反编译；`failed` 必须为 0。
- **bones**：源/还原几何同名文件逐骨骼比对 `parent`（相等）、`pivot`（≤0.02 px）、`rotation`（≤0.5°）。
- **cube 级（0.1 舍入多重集命中）**：`origin`、`size`、`rotation`（角度归一到 (-180,180]）；`uv` 只统计源模型使用 per-face uv 对象的 cube（box-uv 数组无逐面信息，记为 `src_uv_box_uv_cubes`，不计入分母）。
- **textures**：还原 `ysm.json` 引用的贴图文件是否实际存在。
- 注意：参数逐字命中率 ≠ 视觉等价率；无 GUI 环境下无法做像素级验证。
## roundtrip_matrix（34 模型 A→B 保真度）

独立脚本 `roundtrip_matrix.py` 在全部 34 个唯一 `.mxc` 上验证**原始 `.mxc`（A）→ YSMParser 0.4.1 还原 → 官方无头 `MxcCompile` 重打包（B）**的保真度，不依赖官方源目录。

```bash
cd <repo-root>
python3 work/harness/snap4_compiler.py                         # 可选；matrix 首次遇到 physics_case_snap4 时自动构建
python3 work/harness/roundtrip_matrix.py run                    # 全量 34 模型
python3 work/harness/roundtrip_matrix.py run --only default,physics_case_snap4
python3 work/harness/roundtrip_matrix.py summary                # 只重算汇总/报告

# 私有外部样本：不入库二进制，模型名取文件名 stem，输出写入独立 --out
python3 work/harness/roundtrip_matrix.py run --sample /path/to/external.mxc --out work/harness/external-check
python3 work/harness/roundtrip_matrix.py summary --out work/harness/external-check
```

输入：`samples/mxc/default.mxc`、`samples/mxc-all/wine_fox_*.mxc`（22）、`samples/mxc-misc/misc_*.mxc`（4）、`samples/mxc-cases/*.mxc`（7：`controller_case`, `functions_case`, `opcode_case`, `physics_case`, `physics_case_snap4`, `preview_case`, `roundtrip_case`）。依赖同上，另需 Python Pillow + numpy + ImageMagick `convert` 以完成 AVIF/WEBP 图片像素对账；`physics_case_snap4` 由 `snap4_compiler.py` 从 `recon/ysm-src`（`dev/1.20` `9f11443`）构建 snap4 raw 编译子集（首次下载 `protoc` 3.21.12）。

输出：

- `work/harness/roundtrip-matrix/roundtrip_matrix.json` + `roundtrip_matrix.md`：总览、逐模型矩阵、归一化明细、漂移明细
- `work/harness/roundtrip-matrix/models/<name>.json`：34 份单模型 A/B 解码与对账记录
- 本地产物（不入库）：`ysmp/<name>/<name>/` 还原工程、`recompiled/<name>.mxc` 重打包 B、`logs/<name>.{ysmp,compile}.log`

口径：

- **A/B 独立解码**：容器/chunks/images/thumbnails；manifest metadata/targets/纹理三层描述符/stats 与完整 `info.settings`（`extra_animation`、`extra_animation_buttons` 的 `config_forms` 读/写/标签程序、`extra_animation_classify`、`default_texture`、`preview_animation`、GUI 图）；各 target 的 `ModelData`；bones/cubes；有效 Semaweave 程序（反编译文本、S-expr、bytecode hash）；动画（raw 与归一化）；controller；physics；user functions。
- **数值容差** `TOL = 1e-3`；颜色/字符串/bytes 精确比较。
- **cube 语义一致**：`faceCount` + 角点 `(x,y,z,u,v)` 多重集做容差二分匹配，允许顶点/索引重排；每个 cube 内部角点也做二分匹配。
- **空 instruction 占位归一**：YSMParser 会去掉 `format=1` 且 bytecode 为 `01 04`（解码 `''` / `(unset)`）的 keyframe 占位程序；报告同时保留 raw 槽位对比与剔除空占位后的 dense 有效程序序列对比，`strict_semantic_equal` 与 `overall_semantic_equal` 分开统计。
- **图片**：先按 `(encoding, hash)` 多重集配对，忽略 blob id 重排；真正内容替换才记入 `image_diffs`，并用 Pillow / ImageMagick `convert` 解码比对像素（`image_pixel_diffs`，含 diff_pixels / max_abs_diff / mean_abs_diff / RMSE / PSNR）。
- **音频 / Opus**：按 `manifest.common.sounds` 的每条 `SoundProto`（`first_page + 有序 chunk_ids`）重组 Ogg 流，检查页结构/EOS 并比较 metadata 与流 hash；发生字节变化时用 `ffmpeg` 解码 PCM，核对帧数、SNR 与相关系数。`audio_compat` 只允许官方 MxcCompile 的预期 Opus 有损转码：同名同序、`encoding/channels/sample_rate/samples` 不变、PCM 时长一致、SNR ≥ 15 dB 且 corr ≥ 0.95；其余音频差异记为未兼容漂移。
- **诊断**：`MxcCompile` 非零 diagnostics 记录为 `compile_diagnostics` 漂移；若 B 仍生成则继续解码对账。
- **编译路径**：默认用公开 snap2 jar 的官方无头 `MxcCompile`；`physics_case_snap4` 因 snap2 jar 不含 `Player ModelData.physics` 字段，单独使用 snap4 raw 编译子集（`compile_toolchain = ysm-3.0-snap4-forge+mc1.20.1 (raw subset 9f11443)`），记录在每个模型 JSON 与矩阵报告中。
- **Legacy source（`format=0`）**：旧版 `0.1.0-unstable` 容器可直接存 Molang source（没有 bytecode）。矩阵会调用官方 snap2 前端（`route-53-semaweave/harness/SemaweaveHarness.java`，按需编译，需 JDK 21 与 `route-53-semaweave/libs/semaweave-engine-*.jar`）以 `EXPRESSION` 模式把 source 规范化为 bytecode，再与重编译 B 逐程序比对；`legacy_compat` 单独汇总兼容判定，只允许 `thumbnail_source` 变化、snap2 缩略图重编码与解码像素一致的有损图片重编码为预期迁移差异，其余仍按真实漂移处理。

<!-- Git  Hu b@ Stars  ailsClov er -->
<!-- G  i  t  H  ub  @  Stars  a  i l  sC  l ov  e r -->

最终汇总（2026-12-23，YSMParser + radio-value fix + physics restore + WEBP avatar passthrough）：还原 34/34，干净重编译 34/34，严格一致 17/34，归一化一致 34/34；空占位 `392 → 0`；有效程序文本/S-expr/bytecode 各 `34,431 / 34,431` 一致（无缺失；`physics_case_snap4` 的 3 个 physics sources 已恢复）；`info.settings` 34/34 一致；骨骼 `6,665 / 6,665`，cube 语义 `29,517 / 29,517`；3 个 WEBP 头像 chunk 原始字节直通，无图片漂移；音频 Ogg/Opus 共 11 个模型 / 54 条 `SoundProto`，34/54 条流逐字节一致，9 个模型 / 20 条流被官方 MxcCompile 按 70 kbps 目标有损转码后兼容（PCM 时长 20/20 一致，min SNR 24.18 dB，min corr 0.99809）。`physics_case_snap4` 为严格一致：45 个还原文件（含 `physics/main.json`）、snap4 重编译 `diagnostics=0`、physics 全字段与 3 个 source 程序字节码一致、player 有效程序 1,391/1,391（raw 1,391/1,391）。

## mxclift CLI

仓库根目录新增 `mxclift/` 包与 `pyproject.toml`，提供统一命令入口（需要 Python 3.10+ 与本地 `work/`）：

```bash
python3 -m pip install -e .          # 或在仓库根目录：PYTHONPATH=. python3 -m mxclift
mxclift inspect samples/mxc/default.mxc --json
mxclift validate samples/mxc/default.mxc
mxclift diff a.mxc b.mxc
mxclift matrix run --only default
mxclift matrix summary
mxclift external --name hikari_zero --name megu
mxclift restore model.mxc --out work/cli-out
mxclift repack work/ysmp-out/default --out work/cli-out
mxclift migrate legacy.mxc --out work/cli-out
python3 -m unittest discover -s tests -v
```

- `inspect`：容器/目标/图片/音效/程序槽位摘要，支持 `--json`。
- `validate`：校验容器 BLAKE3 与 manifest，逐目标解析 ModelData 并解码全部 bytecode 程序；统计原始程序槽位（含空 `(unset)` 占位），legacy `format=0` source-only 程序单独记为 `legacy_source_programs`，不计失败。
- `diff`：加载两个 `.mxc` 的语义快照，输出 `all_equal` / `raw_all_equal` / `drift_categories`；相等时退出 0，不同时退出 1。
- `matrix` / `external`：透传到 `roundtrip_matrix.py` / `external_matrix.py`。
- `restore` / `repack`：分别封装 YSMParser 与官方 MxcCompile；缺少工具链时会明确报错，不会伪造产物。
- `migrate`：把 legacy `.mxc` 一步串到 `restore` → 官方 `MxcCompile` 重打包 → `validate`，最终产物复制到 `<out>/migrated/<name>.mxc`，报告含 source/output 容器版本、大小、SHA-256、modelId、restore/compile 日志路径、程序计数与 `checks`；可一次传入多个文件，`--json` 输出结构化结果。Nopsil v1.4 / v1.3 / v1.2b 的私有验证均通过（199 / 179 / 143 个程序全部解码，legacy source 0，failed 0）。
- 在仓库外运行时可设 `MXCLIFT_ROOT=/path/to/MXCLift`。

### physics / Jolt 规格编译探针

`work/harness/physics_spec_probe.py` 用 `recon/ysm-src` `dev/1.20` `9f11443` 的官方 `PhysicsDefinitionValidator`、`PhysicsParameterPlan`、`PhysicsSpecCompiler`，把 `physics_case_snap4` 的 `physics.main` 编译为 `CompiledPhysicsSpecProto`（Java 源码在 `work/harness/physics_spec_probe/`，结果在 `work/cases/physics_spec_probe.json`，说明见 `work/cases/CASES-physics-jolt-spec.md`）：

```bash
python3 work/harness/snap4_compiler.py       # 如 work/snap4-build/ 不存在
python3 work/harness/physics_spec_probe.py --out work/cases/physics_spec_probe.json
```

当前结果：`ok=true`，`bones=64`、`dynamicBones=2`、`bodies=3`、`joints=2`、`distanceJoints=1`、`parameterSlots=3`、`initialSlots=0`、`unanchoredMode2Bodies=0`、`specBytes=3128`；三个 Molang source 映射到 `LINEAR_DECAY_RATE#1:0`、`MIN_DISTANCE#0:0`、`MAX_DISTANCE#0:0`。边界：只验证到 Jolt 规格编译，未执行 Jolt 求解；参数槽位绑定使用 compile-only 空程序句柄 binder；公开 snapshot1 交付没有 snap4 的 `NativePhysics*` Java/JNI 层。

### external_matrix（Tier A 真实 `.mxc` + Tier B 社区源工程烘焙验证）

`work/harness/external_corpus.json` 不提交模型二进制，只记录外部样本的 `name / kind / url / sha256 / size / license / author / source / notes`（Tier B 额外记录 `baked` 的目标大小与哈希）：

- **Tier A `author_export`**：作者直接导出/发布的真实 `.mxc`，直接进入 roundtrip matrix。
- **Tier B `community_source_baked`**：公开独立作者的模型源工程 zip（含 `ysm.json`）；`external_matrix.py` 校验源 zip 大小/SHA-256 后在临时目录解压，调用官方 `MxcCompile` 烘焙为 `.mxc`，再走同一条 roundtrip matrix。它明确归类为源工程烘焙验证，不冒充作者直接导出的 `.mxc`。

`external_matrix.py` 默认使用临时目录并自动清理下载、源包、烘焙产物与矩阵输出；传 `--out` 保留矩阵报告，`--keep-downloads` 才会把 `.mxc` 与源 zip 复制到 `<out>/downloads/`。

```bash
python3 work/harness/external_matrix.py
python3 work/harness/external_matrix.py --name sekka_ysm_q --out work/harness/external-check
python3 work/harness/external_matrix.py --name hikari_zero --name megu --out work/harness/external-check-tier-b
```

<!-- Git  Hu b@ Stars  ailsClov er -->
当前清单：

- **Tier A**：`Nopsil/ysm-models` 的 3 个真实发布版 `.mxc`（`sekka-v1.4`、`v1.3`、`v1.2b`，均 CC-BY-NC-SA-4.0）：3/3 通过 YSMParser 还原、snap2 `MxcCompile` `diagnostics=0`、`legacy_compat=true`、`unexpected_drifts=[]`。三个版本分别是 legacy `format=0` source 程序 199 / 179 / 143 条，规范化后逐程序 521/521 与重编译 B 的 text/S-expr/bytecode 全一致；骨骼 310/310、cube 语义 8,613/8,613。
- **Tier B**：`hikari_zero`（`lq-wylqpd/hikari-zero-ysm` v1.0.0，源 zip 680,716 B，烘焙 `.mxc` 561,886 B）与 `megu`（`DeerInForestovo/My-YSM-Models` v1.0.0 的 `Chimame-Megu-Summer-v1.0.0.zip`，源 zip 419,297 B，烘焙 `.mxc` 418,234 B），均为 CC-BY-NC-SA-4.0；`MxcCompile diagnostics=0`、`strict=true`、`overall=true`、`drift=[]`，分别 398/2,372 个程序、101/167 骨骼、1,623/748 cube，全部一致。此结果仅用于抽样增强验证，不改变 34 模型官方基线。

### 音频 Ogg/Opus 专项对账

官方 `MxcCompile` 的 `SoundMediaGeneration.normalize` 会保留低码率 Opus 原始字节，但对超过约 70 kbps 目标的高码率音轨生成更小的 Opus 转码候选并替换。新增对账不会把这种迁移误判为还原丢失：

- `snapshot_sounds` 从每条 `SoundProto` 重组 `first_page + ordered chunk_ids` 的 Ogg 流，记录 metadata、流大小/hash、Ogg 页数与 EOS/OpusHead 检查结果。
- 流字节变化时，`audio_decode_diffs` 用 `ffmpeg` 解码两侧 PCM，核对帧数、RMS、SNR、相关系数；`audio_compat.compatible=true` 需同名同序且 metadata 一致、PCM 时长一致、SNR ≥ 15 dB、corr ≥ 0.95。
- 34 模型结果：有音效模型 11 个、音轨 54 条；34/54 条流逐字节一致（2 个模型全量字节一致），9 个模型 / 20 条流触发官方有损转码迁移；20/20 条 PCM 帧数一致，min SNR **24.18 dB**，min corr **0.99809**；YSMParser 还原出的 `sounds/*.ogg` 与原始 A 音轨逐字节一致，确认差异来自 MxcCompile 重打包阶段而非还原阶段。
- 报告：`work/harness/roundtrip-matrix/roundtrip_matrix.md` §5 与各模型 JSON 的 `audio_compat` / `audio_decode_diffs`。

### YSMParser radio-value patch

`wine_fox_08_sta` 之前的 2 条 `MOLANG_SYNTAX_DEGRADED` 来自 YSMParser v4 writer：对 action-only radio `config_forms`（write program 为裸 `return;`）把 `value` 写成 `"0"` 而非 `""`，YSM 编译器会把它当成非法赋值目标并丢掉写程序。补丁 [`work/harness/patches/ysmp-radio-value.patch`](patches/ysmp-radio-value.patch) 在 `YSMParser/parsers/v4/YSMParserV4.cpp` 把默认值改回空字符串，重编译后 diagnostics 归零且 `write_program` 与 A 一致。

```bash
# 在 OpenYSM/YSMParser v0.4.1 源码根目录依次应用并重建
git apply work/harness/patches/ysmp-radio-value.patch
git apply work/harness/patches/ysmp-physics-restore.patch
git apply work/harness/patches/ysmp-webp-avatar.patch
cmake -S <YSMParser-src> -B <build-dir> -DCMAKE_BUILD_TYPE=Release
cmake --build <build-dir> -j
```

### YSMParser physics-restore patch

`physics_case_snap4` 的 A 含 `Player ModelData` 字段 4（`physics.main`：3 rigid bodies / 2 joints / 1 distance joint / 3 Molang sources）。此前 `YSMParser` 没有 physics 路径，还原工程缺少 `physics/main.json` 与 `files.player.physics`，B 因此丢掉整个 physics 和 3 个 source 程序。增量补丁 [`work/harness/patches/ysmp-physics-restore.patch`](patches/ysmp-physics-restore.patch) 在 `YSMParserV4::convertTarget` 中把 physics map 还原为 `physics/<key>.json` 并写入 `files.player.physics`；新增 `PhysicsRestorer` 覆盖 `gravity`、`rigid_bodies`、`joints`、`distance_joints`、`sources` 的常量/表达式还原（含关节角度弧度→度、轴阻尼多目标 source 合并、碰撞组/掩码等），MoLang 表达式由现有 `ProgramWriter` 反编译。

公开 snap2 jar 不包含 `ModelData.physics` 字段，故矩阵对 `physics_case_snap4` 的 B 使用 `work/harness/snap4_compiler.py` 构建的 snap4 raw 子集（`recon/ysm-src` `dev/1.20` `9f11443`：protoc 3.21.12 + quickbuf 1.4.1-ysm → 生成/重定位 protobuf 类 → 编译 format/parser/schema/vfs + expression/frontend/inventory 共 114 个源文件 → 编译 `MxcCompile`）；其余 33 个模型继续使用官方 snap2 jar。脚本把产物放在已忽略的 `work/snap4-build/`，需要本地 `work/libs/*.jar`、`samples/ysm-3.0-snap2-forge+mc1.20.1.jar` 与 `recon/ysm-src`，首次运行会下载 protoc。

```bash
python3 work/harness/snap4_compiler.py --force   # 从 clean build 重建（约 16s）
python3 work/harness/roundtrip_matrix.py run --only physics_case_snap4
python3 work/harness/roundtrip_matrix.py summary
```

校验结果：`physics_case_snap4` 还原 45 文件（含 `physics 1`）、`compile.toolchain = ysm-3.0-snap4-forge+mc1.20.1 (raw subset 9f11443)`、`diagnostics=0`、`strict_semantic_equal=true`、`drift=[]`；A/B 的 physics 解析结构逐项相等，3 个 source 的 bytecode 逐字节相等，player 有效程序 1,391/1,391 且 raw 槽位 1,391/1,391 一致。

### YSMParser webp-avatar patch

`wine_fox_13_matured`、`wine_fox_21_saint`、`wine_fox_22_elf` 的头像在原始 `.mxc` 中是作者上传的有损 WEBP 字节。此前 `YSMParserV4::writeImage` 会把 WEBP 解码为 PNG 写出，`MxcCompile` 又把 PNG 头像重编码为 AVIF，导致图片 chunk 内容变化（PSNR ≈ 40–41 dB）。补丁 [`work/harness/patches/ysmp-webp-avatar.patch`](patches/ysmp-webp-avatar.patch) 让 `avatar/` 路径下的 WEBP 直接按原始字节写为 `.webp`，MxcCompile 随之直通原始字节；其他纹理与头像路径逻辑不变。

<!-- Git  Hu b@ Stars  ailsClov er -->
校验结果：上述 3 个模型还原工程含 `avatar/*.webp`，重编译后图片 chunk 的 encoding/hash 与 A 完全一致，`image_diffs=[]`；34 模型矩阵归一化语义一致升到 34/34、严格一致 18/34（剩余 16 个 wine_fox 模型只有空 instruction 占位规范化差异）。
<!-- Git  Hu b@ Stars  ailsClov er -->
