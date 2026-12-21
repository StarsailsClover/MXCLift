# YSM 3.0 `.mxc` 四条备选路线预探索 + 5.3 协同逆向闭环——整合报告

> 日期：2026-12-21（UTC+8）　环境：Ubuntu 22.04 Linux VM，4 核 / 8 GB，无 GUI / 无 Minecraft 运行时 / 无 Blockbench / 无 IDA
> 任务：对四条路线做实证型预探索（可行性、所需样本与工具、本环境落地性、硬性阻塞），并把 5.3“协同逆向”真正跑出一轮可验证闭环（真实样本 + 可复核产物）。
> 参考文章：https://cubk.cn/articles/lifting-ysm-mxc-format （cubk，2026-12-07）
>
> **第二轮更新（2026-12-21 晚）**：wine_fox 全 22 子模型无头编译 22/22 成功、新增 misc 4 + 复杂用例 3、自动 harness 跑通 30 个模型（29,259 段程序 0 失败、5,962 根骨骼 100% 匹配、cube 级命中率见详表、实语料 opcode 覆盖 14/18）；physics 被证实不在 3.0-snapshot1 构建中落盘；Windows 侧 Blockbench 验证与路线②真机动态追踪因 Organizer 无法切入 Windows 设备环境而阻塞。详见 **`REPORT-round2.md`**。

---

## 0. 总览结论

| 路线 | 本 VM 可落地性 | 已实测到的程度 | 致命局限 / 硬阻塞 | 定位 |
|---|---|---|---|---|
| ① 前置拦截 | **可行**（无头编译链已打通） | 从官方内置源模型无头编译出 4 个真 mxc；定位出 `RawModelSource.readFile/readJson` 等最佳拦截缝 | 只对“导出前/导出中”有效；对**别人已发布的 mxc** 无效 | 保留“原稿字段”的唯一确定路线，但需要作者侧环境或可信源模型 |
| ② 动态运行时追踪 | **部分可行**（离线解释器可跑） | 引擎 jar 独立解码/编码、离线构造 InterpreterEnvironment 执行 `1+2=3.0` | 无 MC 宿主注册表→拿不到真实实体/query 值；AOT(Janino) 链路未跑通；原生 DBI 在 JVM 下无稳定边界；不恢复原文 | 适合做语义验证/求值对照，不适合作为主恢复手段 |
| ③ 渲染侧逆向 | **可行**（源码编译 YSMParser 0.4.1 成功，4/4 样本解析） | 骨骼级 pivot/rotation/parent **100% 精确**；cube 级 size/rotation/uv 多数可复，origin/pivot/inflate/mirror 不唯一 | cube 级非中心 pivot、inflate、mirror、per-face uv_rotation、box-uv 模式在信息论上不可恢复；无渲染栈做像素级等价校验 | **主力路线**，产出“视觉等价的近似重建”而非逐字段原稿 |
| ④ 统计与预测补全 | **可行但价值有限** | 83 内置几何 + 181 bbmodel、约 14.4 万 cube 的统计实测 | 先验（网格/15°角度/UV 版式）不严格，只能做歧义消解与候选打分；无成对真值时恢复率只能是估计 | **辅助路线**，规则先验 > 神经网络，先建 bake→restore→score harness |
| ⑤(5.3) 协同逆向 | **已跑通一轮闭环** | 4 个真 mxc、4515/4515 Semaweave 程序反编译、48 例引擎 round-trip（44 逐字节一致 + 4 Math-only IR）、YSMParser 4/4 复核 | 样本来自官方内置模型编译（非野生作者导出）；节点覆盖 10/18（内置语料） | 本轮主交付，见下 |

一句话综合方案：**①（能拿到源/作者环境时）拿原稿；否则 ③ 为主做视觉等价重建 + ② 做语义/求值验证 + ④ 做歧义打分；5.3 的分工（容器/字节码/几何/交叉验证）已在本机以纯 CLI 跑通，适合继续并行扩大样本与工具链。**

---

## 1. 样本与公共底座（本轮由主线程自建，所有路线共用）

### 1.1 样本来源（如实说明）
- 公开渠道排查：官方 3.0-snapshot1 release jar（`ysm-3.0-snap2-forge+mc1.20.1.jar`，53.9 MB，sha256 `2e199bb92487acd217304613ce5841461c32dec52c9b8f71ed412adf22af277e`）内**无 .mxc**（`assets/ysm/builtin` 下是 JSON/Molang/音频源模型）；`YesSteveModel/YSM-Model` 仓库 182 个 `.bbmodel`；`Elaina69/Yes-Steve-Model-Repo` 906 个旧版 `.ysm`；Modrinth 未检到 `.mxc`；ysm.rip 经代理 502。**没拿到野生作者导出的 mxc。**
- 替代方案（已落地）：用官方 3.0-snap2 编译链在无头 Linux 上把官方内置源模型编译成 `.mxc`——字节由官方 `ModelParser.compile` + `RawModelAssembler` + `ModelFileWriter` + 真 `libysm.so` 产出。
- 关键步骤：JDK 21（`tools/jdk-21.0.13.1+2`）+ Maven 依赖（`work/libs/`：gson/fastutil/commons-lang3/netty/netty-common/jetbrains-annotations/commons-io/guava/night-config/slf4j/jna/log4j/joml/maven-artifact/plexus-utils/fmlcore）+ 从 jar 解出的 `META-INF/native/libysm.so` 经 `NativeRuntime.load(absPath)` 加载 + `net.minecraft.util.StringUtil` 空实现桩。驱动：`work/driver/src/MxcCompile.java`。
- 4 个样本（`samples/mxc/`，`SHA256SUMS` 已存）：`default.mxc`（368,082 B，28 chunk，8 渲染目标，1388 程序）、`wine_fox_01_taisho_maid.mxc`（1,546,432 B，58 chunk，7 目标，881 程序）、`wine_fox_07_jk.mxc`（830,266 B，23 chunk，1 目标，797 程序）、`wine_fox_22_elf.mxc`（1,507,739 B，43 chunk，2 目标，1449 程序）。总计 18 个渲染目标、**4515 个 Semaweave 程序**。容器版本 `0.1.2-unstable`，schema `mixel/character`。

### 1.2 5.3 闭环结果（详版见 `REPORT-5.3.md`、`route-53-semaweave/REPORT.md`）
1. **容器层**：独立 Python 实现（`work/mxc_tool.py`，依据 `recon/ysm-src/docs/standards/asset-container.md`）对 4 个样本全部通过：magic `EF BB BF "YSGP2\n\n"`、summary、64 字节 header（`0.1.2-unstable`）、4 个 schema property（含 `hash:…` modelId）、chunk table（`manifest` + `blob-N`；编码 zstd/WEBP/AVIF/JPEG；图片 `decodeSize=(w<<16)|h`）、verification chunk（BLAKE3 over `[0,chunkDataOffset)`）、每个普通 chunk 的零 padding / 解压长度 / logical BLAKE3 / 无尾随字节，全部一致。manifest protobuf 解出渲染目标（player/projectile/vehicle）、纹理、stats、roaming_fields。
2. **Semaweave 字节码**：4 样本 **4515/4515 程序解码成功**（0 失败、0 尾随字节），全部为 `bytecode` 形式（`source` 字段 0 个）。独立解码/反编译器：`work/semaw_dec.py`；节点直方图：Binary 9324、Symbol 9530、F32 13656、Unary 2892、Conditional 2387、Unset 1282、Assignment 702、Bool 577、String 411、Coalesce 3（10/18 节点种类；其余在该内置语料未出现，已由 5.3 引擎支线构造覆盖）。反编译结果与原版源 JSON 的 Molang 字面（小写化+去空白+数字归一）一致率 **2768/4427 = 62.5%**（default 81.0%、01 55.6%、07 59.2%、22 50.4%），不一致样例抽查为常量折叠/代数重排/浮点写法差异，非解码错误。
3. **5.3 引擎支线（`route-53-semaweave/`）**：用 `MolangFrontend.compile` + `dev.semaweave.program.PortableProgramCodecs.v1()` 做往返：48 例（40 真实 Molang + 8 合成 IR，另 2 负例按预期拒绝）中 **44 逐字节一致、0 AST 不一致、0 失败**；4 例 Math-only IR（opcode 18：math_abs/clamp/sin_deg/lerp，纯前端不发射，Molang 拼写不适用）；编解码 **48/48 稳定**。文章样例 `v.roaming.a == 0 ? (v.wa == 2 ? 1) : 1` 反编译文本与原始逐字节一致。文章 opcode 表是**十六进制标注**（0x11=17 WithContext、0x12=18 Math），与官方一致；官方共 18 个 tag。名字还原规则详见 `route-53-semaweave/REPORT.md` §3.5（含 `global:`、`ysm.user-function:` 等文章未列项）。
4. **第三方交叉复核**：OpenYSM YSMParser v0.4.1 的 linux-x64 release 二进制在本机跑不起来（要 glibc 2.38 / GLIBCXX_3.4.31-32）；**从源码原生编译成功**（`recon/YSMParser` + `work/ysmp-build`，cmake+Ninja，148 步 0 错）。对 4 样本运行：4/4 成功，导出 136 个 Blockbench 工程文件（models 22、animations 38、textures 26、sounds 14、controller 2、avatar 22、lang 8），识别 v4 / container 0.1.2-unstable。
5. **骨骼级/立方体级对账**：
   - 骨骼级：8 个几何（main+arm）共 644 根骨骼，**name/parent/pivot/rotation 100% 精确匹配**（pivot 最大误差 0.000，rotation 最大误差 0.00°）。换算：`pivot' = (-x, y, z)`，`rotate' = radians(-rx, -ry, rz)`。
   - 反推工具 YSMParser 的 cube 级参数多重集命中（0.1 舍入）：default main `size 172/172、rotation 172/172、uv 172/172、origin 97/172`；taisho `origin 89/490、size 272/490、rotation 444/490、uv 2/490`；07_jk `95/335、309/335、303/335、303/335`；22_elf `144/513、378/513、427/513、422/513`（顺序 origin/size/rotation/uv）。→ cube 级 origin/pivot/uv-box 反推在复杂模型上明显不唯一。
   - **重要实测纠正**：参考文章“origin/size/pivot/rotation/UV 盒被擦除”只对**cube 级**成立；**骨骼级** `Bone.pivot / Bone.rotate / parent / name` 在 BakedModel proto 中保留且可 100% 还原。cube 的 rotation 被烘焙进顶点/法线（非轴对齐法线的 cube 数与源带 rotation 的 cube 数大体一致：default 84/84、07_jk 255/255，01 372/375、22 329/359）。

---

## 2. 路线① 前置拦截（报告 `route-1-pre-intercept.md`，产物 `route-1-artifacts/`）

- **技术链路**：源模型文件夹/Blockbench → `RawModelImporter` → `ModelParser.compile` → `RawModelAssembler`（一次性完成烘焙/编译/转码）→ `ModelFileWriter` → mxc。游戏内 `/ysm export`（`ModelExportService`）只是把已装入的 `.mxc` 再打包，**不接触源工程**（`ModelExportService.java:48–63`、`ModelExporter.java:78–109`）。
- **不可逆销毁在 assembler 内部一次完成**：几何烘焙（`GeoBuilder.java:77–138, 301–336`）、Molang 原文→Semaweave 字节码（`EncodedProgramMapper.java:16–21`、`common/program.proto`）、贴图 WebP/AVIF、音频 48 kHz Opus。
- **最佳拦截缝（信息完整度排序）**：`RawModelSource.readFile/readJson`（原始字节+路径，烘焙/转码前）→ `MolangFrontend.compileModelSource`（编译前原 AST）→ `RawModelImporter.capture/convert`（整包冻结边界）；工具侧可在 Blockbench 导出落盘瞬间或 YSM-Toolbox `Source` 对象编译前截取。
- **本 VM 已实测**：无头直调官方 jar 可行（见 §1.1；路线①子代理最初卡在依赖/Forge 类，被主线程用 `work/libs` + `StringUtil` 桩 + `NativeRuntime.load(libysm.so)` 打通，报告已同步修订）。
- **硬阻塞/风险**：对已发布 `.mxc` 无效（原稿字节不落盘）；必须拥有作者导出环境或可信输入源；jar 内包名已 relocation（`dev.semaweave` → `com.elfmcys.ysm.internal.expression.semaweave`），钩子按源码包名定位会找不到类；与 YSGP2 wire 版本、字节码 codec v1、ABI 强绑定；需遵守模型授权/许可。
- **结论**：可行且有确定收益，但定位为“作者侧保险/可信源再导出”，不是对野生 mxc 的恢复手段。

## 3. 路线② 动态运行时追踪（报告 `route-2-dynamic-tracing.md`，产物 `route-2-artifacts/`）

- **执行模型双层级**：解释层 `dev.semaweave.interpreter`（97 类，AST 直接求值）+ AOT 层 `dev.semaweave.compilation`（326 类，经定制 Janino AST→JVM 字节码→独立 ModuleClassLoader）。引擎 jar 623 个 class；纯解码/编解码只依赖 JDK；AOT 依赖 Janino/commons-compiler（fastutil/ASM 由 Forge 运行时提供）。
- **本 VM 已实测**：纯引擎 jar 可做 v1 encode/decode 往返与坏包拒绝；空注册表 + 身份 BindingPlan + 自供 SHA-256 构造 `InterpreterEnvironment`，常量 `1+2` prepare→executeFloat 得 3.0；去掉 Janino 不影响。未绑定 instance 符号回落到 0.0（空宿主默认，不是真实游戏值）。
- **不可行/低效**：原生 DBI（Frida/Stalker）在 JVM JIT 下无稳定表达式边界、噪音极大；官方无逐次求值打点开关（trace 仅上报解析/执行失败；`debug_output*` 需表达式自身调用与 DebugSource 覆盖层）。
- **硬阻塞**：无 MC 运行时，真实宿主注册表/provider（`ExpressionHost` 绑定 `net.minecraft.entity.Entity`、fastutil 等）重建工作量大；AOT 链路未在本机跑通；不恢复原文（大小写/注释/空白已丢）。
- **结论**：适合作为语义对照与“受控输入求值验证”（能补强 ③/5.3 的等价性测试），不是恢复主路线。

## 4. 路线③ 渲染侧逆向（报告 `route-3-render-reverse.md`，产物 `route-3-artifacts/`）

- **几何在哪**：mxc 的 `GeoModel` 存**骨骼局部空间**顶点+法线+UV 索引（非 world-space 预烘焙）；骨骼 `name/parent/pivot/rotate/cubeCount` 完整保留，渲染时沿父链重建矩阵。
- **保留/丢失**：骨骼级全保留；cube 级保留 `faceCount`、pos+pos_indices（≤8 唯一点）、uv+uv_indices（归一化 0..1，逐面 4 UV）、normal；**cube 级 `origin/size/pivot/rotation/inflate/mirror/per-face uv_rotation/box-uv 模式` 丢失**（旋转与膨胀烘焙进顶点/法线）。
- **反推算法**：`CubeRestore` 从法线/UV 等值线重建三轴 → 枚举 6 排列 × 8 符号，按 UV 对齐度打分、欧拉角模长 tie-break → 局部 AABB 反推 size/pivot/origin；只能恢复“规范等价姿态”（万向锁、对称轴置换、薄壳缺面为必然误判）。
- **实测**：default 64 骨骼 64/64 匹配；84 个旋转 cube 的 pivot 相对原始中位偏差 1.17、最大 19.46 px，origin 中位 0.32、最大 13.84 px，而 rotation 恢复 84/84；taisho 217 个膨胀 cube 反推 inflate 全 0、size 中位偏差 1.000、最大 3.000。
- **本 VM 落地**：release linux-x64 二进制因 glibc 2.38 不可运行；源码本机编译成功并解析 4 个样本（见 §1.2）。
- **结论**：主力路线；承诺“视觉等价的近似重建”，不能承诺逐字段原稿。无 GUI 无法像素级验证视觉等价（本机只做几何数值比对）。

## 5. 路线④ 统计与预测补全（报告 `route-4-statistics.md`，产物 `route-4-artifacts/`）

- **语料实测**：83 个内置几何（5565 骨骼 / 24307 cube）+ 181 个公开 bbmodel（2318 组 / 120307 元素）+ 23484 条 Molang 表达式 + 54 个 Ogg（GitHub API 未认证限流，改用 codeload 归档下载）。
- **先验有多强**：尺寸整数占比 25.5%（内置）/39.1%（bbmodel），在 1/16 网格 34.1%/51.2%；约 77% cube 带非零旋转，非零旋转最大轴角中位约 45°，<10° 占 10–11%，15°/45° 网格只覆盖约一半；bbmodel 面 UV 框覆盖 100%（内置六面独立框 21539 vs 旧式数组 2768）；贴图以 64/128/256/512/1024 方图为主；原始 cube pivot 与质心（CubeRestore 输出）中位偏差 1.51px（内置）/2.21px（bbmodel），仅 32.5–40.3% 落在 1px 内。
- **Molang 大小写**：按出现次数 53.5% 是可查词典的 query/math/ysm/扩展符号，45.2% 是 `v.*` 用户变量；语料中 381 次大写标识符全是用户占位符（如 `v.L*_P*`），无源码不可恢复；注释/空白 100% 丢失。音频时长分布过宽（0.17–174.18 s，中位 10.39 s），价值低。
- **结论**：规则先验 > 统计模型；GNN/序列模型只适合后置处理镜像/小角度/UV 翻转等残余歧义；报告中 4.1 节的恢复率（size 85–95%、pivot@1px 35–45%、rotation 60–75%、UV 70–85%）是**估计值**，需先建 bake→restore→score 闭环（本轮 5.3 已提供 4 对源/烘焙样本，可继续扩样本做真值评测）。

---

## 6. 建议的下一步（按优先级）

1. **扩大 5.3 样本面**：目前 4 个样本均来自官方内置 default/wine_fox；继续用无头编译器批量编译 `assets/ysm/builtin/wine_fox` 其它 18 个子模型，并找/等野生作者导出的 `.mxc` 做盲测；对 physics、user_functions、复杂控制器补用例（当前 0 physics、0 user_functions）。
2. **建 bake→restore→score 真值 harness**：用官方编译器烘焙“源→mxc”，用 YSMParser/自写 Python 反推，自动对比 pivot/origin/rotation/uv 命中率与视觉（几何）等价性；把路线④的估计兑换成实测恢复率。
3. **继续 5.3 分工自动化**：本轮已有 4 个可复用件：官方无头编译驱动、独立容器/ModelData 解析器、Semaweave 反编译器 + 引擎 round-trip harness、YSMParser 原生构建；可封装成一条 `bake → verify → decompile → roundtrip → restore → diff` Makefile/脚本。
4. **路线①仅在有授权源模型时启用**：在 `RawModelSource.readFile/readJson` 处做整包捕获（作者自用/合规场景）；不要在无授权模型上抓原稿。
5. **路线②作为语义验证补充**：用解释器 harness 对反编译 Molang 与原始程序在相同符号赋值下比对输出（比字面比对更严谨的语义等价测试）。

---

## 7. 交付物索引（相对路径，均在本仓库根目录下）

| 路径 | 说明 |
|---|---|
| `REPORT.md` | 本整合报告 |
| `REPORT-5.3.md` | 5.3 闭环详版（样本、容器解析、字节码、交叉验证、复现命令） |
| `route-1-pre-intercept.md` + `route-1-artifacts/` | 路线①报告与日志/探针 |
| `route-2-dynamic-tracing.md` + `route-2-artifacts/` | 路线②报告与 harness/日志 |
| `route-3-render-reverse.md` + `route-3-artifacts/` | 路线③报告与比对 JSON/构建产物 |
| `route-4-statistics.md` + `route-4-artifacts/` | 路线④报告与统计脚本/数据 |
| `route-53-semaweave/REPORT.md` + `decompile.py` + `verify.py` + `harness/` | 5.3 引擎 round-trip 支线 |
| `samples/mxc/*.mxc` + `SHA256SUMS` | 4 个真实 mxc 样本 |
| `work/mxc_tool.py`, `work/semaw_dec.py`, `work/batch_decode.py`, `work/compare_source.py`, `work/compare_ysmp.py`, `work/compare_cubes.py`, `work/driver/src/MxcCompile.java` | 独立解析/反编译/对账脚本与官方无头编译驱动 |
| `work/out/decode_report.json`, `work/out/source_match_report.json`, `work/out/ysmp_compare.json`, `work/ysmp-out/` | 批量解码/比对结果与 YSMParser 还原工程 |
| `recon/ysm-src`, `recon/YSMParser`, `recon/toolbox` | 官方/第三方只读参考仓库（YSMParser 已补齐 sparse checkout 并本机构建于 `work/ysmp-build`） |

## 8. 主要证据来源（URL / 本地文件）

- 文章：https://cubk.cn/articles/lifting-ysm-mxc-format
- 官方源码：https://github.com/YesSteveModel/YesSteveModel （本地 `recon/ysm-src`；规范 `docs/standards/asset-container.md`；proto `src/main/proto/**`；jar release `3.0-snapshot1`）
- 官方内置源模型：`assets/ysm/builtin/default`、`wine_fox/*`（解压于 `work/models/`）
- OpenYSM YSMParser：https://github.com/OpenYSM/YSMParser （本地 `recon/YSMParser`，release v0.4.1；本地构建 `work/ysmp-build/YSMParser/YSMParser`）
- YSM-Toolbox（mxcWriter / MxcReferenceCheck / StringUtil 桩来源）：https://github.com/Asuuuuuuuuu-gpu/YSM-Toolbox （本地 `recon/toolbox`）
- 公开语料：https://github.com/YesSteveModel/YSM-Model （182 bbmodel）
- 第三方锚点：https://www.ysm.rip/ 经代理 502（未获取到可用样本）

> 说明：本报告所有数字均来自本机实跑（脚本/日志/JSON 均在上述路径），未从子报告照抄未经复核的估计值；路线④的恢复率估计已明确标注为“估计”。