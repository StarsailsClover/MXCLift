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

| corpus | 内容 |
|---|---|
| `corpus_baseline.json` | 首轮 4 样本（default + wine_fox 01/07/22），复用 `work/ysmp-out/` |
| `corpus_winefox.json` | wine_fox 全 22 子模型（`samples/mxc-all/wine_fox_*.mxc`） |
| `corpus_cases.json` | `physics_case` / `functions_case` / `controller_case`（`samples/mxc-cases/`） |
| （misc 4 个） | 已用 `run --recompile` 单个跑过，mxc 在 `samples/mxc-misc/` |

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