<p style="font-size:28px;text-align:center;"><b>MXCLift</b></p>

![License: MIT](https://img.shields.io/badge/License-MIT-3DA639?style=flat-square)
![Status: v26.0-Alpha 1](https://img.shields.io/badge/Status-v26.0--Alpha%201-2ea44f?style=flat-square)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![JDK 21](https://img.shields.io/badge/JDK-21-ED8B00?style=flat-square&logo=openjdk&logoColor=white)

> **MXL** | 对 Yes Steve Model 3.0 `.mxc`（Mixed Asset Container）格式的实证型逆向——四条路线调研、Semaweave 字节码反编译器、30 模型「源 → 烘焙 → 反推 → 对账」harness、34 模型 `.mxc` roundtrip 保真度矩阵、Minecraft 实机运行时追踪，以及「还原 → 改色 → 重打包 → 实机渲染」全闭环。

<!-- GitH   u   b@S   t  a rsailsCl  ov er -->

> [!NOTE]
> 本仓库的出发点是 cubk 的文章 [**《Lifting the Yes Steve Model 3.0 MXC Format》**](https://cubk.cn/articles/lifting-ysm-mxc-format) 与解析器仓库 [OpenYSM/YSMParser](https://github.com/OpenYSM/YSMParser)。下面每一个数字都来自本仓库记录的实跑，并与之做了交叉验证。

[English](README.md)

---

## 1 引言

`MXCLift`（MXL）是一份研究快照：对 **Yes Steve Model 3.0 `.mxc`** 格式的实证型逆向预探索。覆盖四条备选路线与 5.3 协同逆向闭环，Linux 无头侧与 Windows 实机侧都跑出了可复核的产物。

起点是 cubk 的文章 [**《Lifting the Yes Steve Model 3.0 MXC Format》**](https://cubk.cn/articles/lifting-ysm-mxc-format)（cubk.cn，2026-12-07）和 cubk 的解析器仓库 [**OpenYSM/YSMParser**](https://github.com/OpenYSM/YSMParser)。本仓库在这个基础上做交叉验证与扩展：把 `.mxc` 的容器、Semaweave 字节码、几何还原、运行时求值链路都实测了一遍，并把「源 → 烘焙 → 反推 → 对账」做成了可重复执行的 harness。

**状态：** `v26.0-Alpha 1` —— 研究快照，不是受支持的产品。

## 2 结论速览

### 2.1 分层结论

| 层面 | 一句话结论 |
|---|---|
| 容器 | `EF BB BF` + `YSGP2\n\n` + 小端固定头 + 属性表 + chunk 表（含 BLAKE3-256 校验）；manifest 是 protobuf（Info / RenderTarget / CommonAssets / Settings）。独立 Python 解析器对 4 个基线样本容器层全过（含 verification chunk 的 BLAKE3 校验）。 |
| Semaweave 字节码 | `PortableProgram` 是 AST 式语法树（18 个 opcode，不是栈指令）。官方引擎 48 例往返：44 例逐字节一致、0 AST 不一致、4 例 Math-only IR；**30 个模型 29,259 段程序解码 0 失败**；opcode 覆盖 17/18：真实编译产物已覆盖除 Math 外的全部节点（前端把 `math.*` 降级为 EXTERNAL 调用，Math 由合成 IR 验证）；`work/cases/opcode_case` 补齐 Loop / ForEach / WithContext 的真实编译链覆盖。文章样例 `v.roaming.a == 0 ? (v.wa == 2 ? 1) : 1` 反编译文本与原文逐字节一致。 |
| 几何 | **骨骼级 `name / parent / pivot / rotation` 100% 精确**（5,962 / 5,962 根骨骼）——这是对文章「origin/size/pivot/rotation/UV 被擦除」的实测细化：被擦除的只是 **cube 级**。cube 级 0.1 舍入多重集命中：`size` 81.3%、`rotation` 82.9%、`origin` 32.0%、per-face `uv` 79.1%（16,583 / 20,955，详见 §2.3）。 |
| 四条路线 | ① 前置拦截只在作者侧有效；③ 渲染侧逆向是主力（**视觉等价的近似重建**，不能承诺逐字段原稿）；② 动态追踪用于语义 / 求值验证；④ 统计先验只适合做歧义打分。详见 §2.2。 |
| Windows 实机 | Blockbench 5.2.4 导入 YSMParser 还原工程 **4/4 成功**；MC 1.20.1 + Forge 47.3.0 + BCDebugJavaAgent v26.1 跟踪到游戏内求值热路径全部走 **AOT 生成类**（`generated/v5/*.executeFloat`），`semaweave/interpreter` 子包在游戏内增量 **0**；4 个 `.mxc` 放入 `ysm/model/` 被 `DirectContainerAdmission` 以 *no embedded preview* 拒收；根因是缺 `properties.thumbnail` 导致 `manifest.info.thumbnail_source` / `thumb-button` chunk 缺失，`preview_case.mxc`（源 + thumbnail，官方 snap2 链）已通过本地 admission 探针，并在 Windows 实机 YSM Catalog Scan 中被接收（`catalog.sqlite` 已收录 `models/preview_case.mxc` 及其 `direct-inline-2/...` 条目）；随后在 `New World` 中从 `PlayerModelScreen` 选中该模型（`PlayerModelScreen.selectModel=1`、`ClientSelectionOwner.selectModel=1`、`CurrentSelection.<init>=2`），10 秒内触发 17 个 `generated/v5/*` AOT 类加载，其玩家渲染链执行 `CustomPlayerRenderer.renderReplacement -> AnimatableEntity.updatePose -> EntityExpressionRuntime.animationPassProjected`（计数 `80100` / `80100` / `231912`，并采到 Render thread jstack 堆栈；最终截图停在模型选择界面且外观与 Default 一致，故以运行时计数/堆栈为证据；`work/cases/CASES-preview.md`）。 |
| Windows roundtrip 闭环 | `roundtrip_case` v2 补齐完整可逆闭环：YSMParser 0.4.1 将真实 `default.mxc` 还原为 44 个文件的 YSM 源工程（models 9 / animations 15 / textures 11 / avatar 6 / lang 2）；准备脚本把 `default.png`、`blue.png` 重着色为亮 lime 渐变（保留 alpha），生成 256×256 自定义缩略图，并同步重写 `ysm.json` 与 `lang/en_us.json` / `lang/zh_cn.json`（`metadata.name=RoundtripCase`、自定义 `metadata.tips`）。官方无头 `MxcCompile` 重打包（`diagnostics=0`、`ms=2394`、modelId `hash:061daba6...bbc68`、387,789 B、`thumbnail_source=1`、29 chunks）。本地 admission 与 Windows Catalog 均接收（`sources=29`、`directories=3`，含旧缓存；v2 新目录 blob 7,307 B 含 `YSGP2 ... RoundtripCase ... thumb-button`；4 个无 preview 对照仍被拒）。`New World` 中卡片、普通 tooltip 与 Shift tooltip 均显示 `RoundtripCase` 与自定义 tips（v1 因 lang 翻译回落显示 `Default` 的问题已修复），Shift tooltip 还显示 `File: local:roundtrip_case.mxc` 与匹配 Hash；选中后 Esc 回世界（自然夜晚，未开作弊/未改世界时间），左上角 HUD 玩家模型与第一人称手臂均呈亮 lime 绿色（`screenshots/runtime/roundtrip_case_world.png`，与 Default/preview_case 明显可区分）。运行时证据：选择窗口新增 17 个 `generated/v5/*` AOT 类加载，`renderReplacement=12071`、`updatePose=12071`、`animationPassProjected=33721`，Render thread jstack 捕获 `AnimationParallelTicker.renderWorld` 世界渲染路径（未采到 `renderReplacement` 或活跃 YSM Worker 栈，调用量由计数证明）；游戏正常保存并退出（`work/cases/CASES-roundtrip.md`）。 |
| physics | `3.0-snapshot1` 公开构建不落盘 physics（jar 内无相关 proto 类）；`dev/1.20`（`9f11443`，`3.0-snap4`）源码已实现：用 snap4 源码手工编译子集（Gradle 被 `maven.neoforged.net` 503 阻塞于 `neoform-runtime:2.0.31`；可用 `work/harness/snap4_compiler.py` 复现）复跑 `physics_case`，`.mxc` 的 ModelData 字段 4 落盘 `physics.main`——3 刚体 / 2 关节 / 1 距离约束 / 3 段 Molang source（`samples/mxc-cases/physics_case_snap4.mxc`，368,555 B；`work/cases/CASES-physics-snap4.md`）。随后用 snap4 官方 `PhysicsParameterPlan.bind` + `PhysicsSpecCompiler.compileSpec` 探针把该 `physics.main` 编译为 3,128 B 的 `CompiledPhysicsSpecProto`：64 骨骼、2 动态骨骼、3 刚体、2 关节、1 距离约束、3 个参数槽位（`LINEAR_DECAY_RATE#1:0`、`MIN_DISTANCE#0:0`、`MAX_DISTANCE#0:0`）、重力 `[0, -9.81, 0]`、0 个未锚定 Mode 2 刚体（`work/cases/CASES-physics-jolt-spec.md`；`work/harness/physics_spec_probe.py`）。由于公开 snapshot1 交付中没有 snap4 `NativePhysics*` Java/JNI 层，尚未执行原生 Jolt 求解。 |

### 2.2 四条路线一览

| 路线 | 本环境可落地性 | 实测到的程度 | 硬性局限 / 阻塞 | 定位 |
|---|---|---|---|---|
| ① 前置拦截 | 可行（无头编译链已打通） | 用官方编译链无头编译出 4 个真 `.mxc`；定位 `RawModelSource.readFile/readJson` 等最佳拦截缝 | 只对「导出前 / 导出中」有效；对别人已发布的 `.mxc` 无效 | 保留原稿字段的唯一确定路线（需作者侧环境 / 授权源） |
| ② 动态运行时追踪 | 部分可行（离线解释器可跑） | 引擎 jar 独立解码 / 编码；离线构造环境执行 `1+2=3.0` | 无 MC 宿主注册表拿不到真实 query 值；不恢复原文 | 语义验证 / 受控求值对照 |
| ③ 渲染侧逆向 | 可行（源码编译 YSMParser 0.4.1，4/4 样本解析） | 骨骼级 100% 精确；cube 级 size / rotation 多数可复，origin / pivot 不唯一 | cube 级 pivot / inflate / mirror / per-face uv_rotation 在信息论上不可恢复 | **主力路线** |
| ④ 统计与预测补全 | 可行但价值有限 | 83 内置几何 + 181 bbmodel、约 14.4 万 cube 的统计实测 | 先验（网格 / 15° 角度 / UV 版式）不严格，只能做歧义消解与候选打分 | 辅助路线 |
| ⑤ 5.3 协同逆向 | 已跑通闭环 | 4 个真 `.mxc`、4,515 段程序反编译、48 例引擎 round-trip、YSMParser 4/4 复核；第二轮扩到 30 个模型 | 样本来自官方内置模型编译（非野生作者导出） | 本轮主交付 |

### 2.3 30 模型全量对账

| 指标 | 结果 |
|---|---:|
| 模型数（default + wine_fox 22 + misc 4 + cases 3） | 30 |
| Semaweave 程序槽解码 | **29,259 / 29,259（0 失败）** |
| 骨骼（`parent` / `pivot≤0.02` / `rot≤0.5°` / 每骨 cube 数） | 5,962 / 5,962（全 100%） |
| cube 总数（还原 / 源） | 23,921 / 23,921 |
| cube `size` 命中 | 19,451 / 23,921 = 81.3% |
| cube `rotation` 命中 | 19,822 / 23,921 = 82.9% |
| cube `origin` 命中 | 7,648 / 23,921 = 32.0% |
| cube per-face `uv` 命中 | 16,583 / 20,955 = 79.1%（box-uv 2,966 个 cube 无逐面信息，不计入分母） |

<!-- Git  Hu b@ Stars  ailsClov er -->
> 口径：cube 级命中为「0.1 舍入多重集命中」，是保守下界，**不等于视觉等价率**（Linux 无 GUI，未做像素级验证）。逐模型明细见 [`work/harness/out/summary.md`](work/harness/out/summary.md)，合计 JSON 见 [`work/harness/out/summary.json`](work/harness/out/summary.json)。

### 2.4 Windows 侧实机要点

<!-- Gi t Hub@St  arsail   sC   l   over -->

- Blockbench 5.2.4：default 172 cubes / 64 groups、taisho 490 / 195、07_jk 335 / 113、22_elf 513 / 226，均 bedrock geometry 1.12.0、per-face UV；贴图需脚本手动绑定。
- 运行时（进存档后 45 s 增量）：`EntityExpressionRuntime$Evaluation.evaluate` 1,082,150 次；`generated/v5/<hash>` 单类 608,269 次（`Root.executeFloat` 145,440）；`semaweave/interpreter` = **0**。
- 4 个真 `.mxc` 进 `ysm/model/`：`YSM Catalog Scan` 全部发现但拒收 —— `java.io.IOException: Direct model container has no embedded preview`。补上 `properties.thumbnail` 得到 `preview_case.mxc`，已通过本地 admission 与 Windows 实机 Catalog Scan（已写入 `catalog.sqlite`；4 个对照组仍被拒）。随后在 `PlayerModelScreen` 中选中该模型并进入真实玩家渲染链：点击后立即加载 17 个 `generated/v5/*` AOT 类，约 45 分钟后 `CustomPlayerRenderer.renderReplacement=80100`、`AnimatableEntity.updatePose=80100`、`EntityExpressionRuntime.animationPassProjected=231912`，Render thread jstack 堆栈为 `renderReplacement -> updatePose -> tickAnimationNow -> animationPassProjected -> AnimationProcessor.tickAnimation`。边界：窗口截图仍停在选择界面（前台被宿主终端占用）、且该克隆模型外观与 Default 相同，故验证依赖运行时计数/日志/堆栈而非可区分截图。
- **roundtrip 全闭环（`roundtrip_case` v2）**：从真实 `default.mxc` 出发 → YSMParser 0.4.1 还原 44 文件 YSM 源工程 → `textures/default.png` + `textures/blue.png` 全不透明像素改为亮 lime 渐变（保留 alpha）、生成 256×256 `avatar/roundtrip.png`，并重写 `ysm.json` + `lang/en_us.json` + `lang/zh_cn.json` 为 `RoundtripCase` / 自定义 tips → 官方无头 `MxcCompile` 重打包为 `samples/mxc-cases/roundtrip_case.mxc`（`diagnostics=0`、`ms=2394`、387,789 B、modelId `hash:061daba6...bbc68`、`thumbnail_source=1`、29 chunks）。本地 admission 判定 `ADMITTED`；Windows `ysm-trace-1201` Catalog 变为 `sources=29` / `directories=3`（旧缓存保留），收录 `models/roundtrip_case.mxc` 及 v2 目录 blob 7,307 B（`YSGP2 ... RoundtripCase ... thumb-button`），旧 4 个无 preview 对照仍被拒且 `roundtrip_case` 无错误行。在 `New World` 的 `PlayerModelScreen` 搜索 `roundtrip` 得到 1 张亮绿色缩略图卡片；普通 tooltip 显示 `RoundtripCase` + `YSMParser 0.4.1 restored project, recolored and repacked via MxcCompile`，Shift tooltip 追加 `File: local:roundtrip_case.mxc` 与匹配 Hash；点击后 `selectModel=1`、`CurrentSelection.<init>=2`，Esc 回世界后左上角 HUD 模型与第一人称手臂均为亮 lime 绿色（`screenshots/runtime/roundtrip_case_world.png`，自然夜晚、未改世界时间）。运行时证据：选择窗口新增 17 个 `generated/v5/*` AOT 类加载，`CustomPlayerRenderer.renderReplacement=12071`、`AnimatableEntity.updatePose=12071`、`EntityExpressionRuntime.animationPassProjected=33721`，Render thread jstack 采到 `AnimationParallelTicker.renderWorld`（未恰好采到 `renderReplacement` / 活跃 YSM Worker 栈，调用量由计数证明）。v1 的界面边界（lang 翻译覆盖导致显示 `Default`）已在 v2 修复并由实机确认。
- **外部 legacy 边界（`sekka_ysm_q`，Nopsil v1.4）**：作者导出的 1,522,592 B `.mxc`（sha256 `961cb562...`，CC-BY-NC-SA-4.0）容器为 `0.1.0-unstable`，直接放入 `ysm/model/` 时 Windows YSM 3.0-snap2 Catalog Scan 报 `Container version is not supported: 0.1.0-unstable` 拒收。经 MXCLift `restore`（YSMParser 0.4.1，12 文件，0.42 s）与官方 snap2 `MxcCompile`（`diagnostics=0`、`ms=5612`）重打包为 1,464,974 B 的 `0.1.2-unstable` 容器（sha256 `f77fb263...`、modelId `hash:aea231...`、`thumbnail_source=1`，validate 199/199 程序、0 失败）。同一 Windows 实例中重打包文件被 Catalog 收录（`sources=30`；`models/sekka_ysm_q.mxc` 的 model/container 与 VM 结果一致），`PlayerModelScreen` 显示 `影之诗·雪华` 卡片与 Nopsil / CC-BY-NC-SA-4.0 tooltip，选中后左侧预览切换为完整模型，Esc 回到 `New World` 后 HUD 与第三人称均显示该角色（`renderReplacement=19776`、`updatePose=19776`、`animationPassProjected=37554`）。边界：只证明转换路径，不证明原始 `0.1.0-unstable` 二进制可被 snap2 直接接受；私有样本/还原工程/重打包副本验证后已清理（`work/cases/CASES-external-legacy.md`）。同一路径已封装为 `mxclift migrate`；在私有 Nopsil v1.4 / v1.3 / v1.2b 三个发布版上，三份 `0.1.0-unstable` 样本均转为 `0.1.2-unstable`，`diagnostics=0`，独立 validate 分别 199/199、179/179、143/143 程序全部解码（legacy source 0、failed 0）；v1.4 产物 SHA-256 与 Windows 实机验证过的二进制完全一致。

<!-- GitHub@StarsailsClover -->
### 2.5 34 模型 `.mxc` roundtrip 保真度矩阵

第二轮回归在全部 **34 个唯一 `.mxc` 样本**（default + wine_fox 22 + misc 4 + cases 7）上跑通 **原始 `.mxc`（A）→ YSMParser 0.4.1 还原 → `MxcCompile` 重打包（B）** 闭环。独立解码 A/B 后逐个渲染目标对账：容器/chunk 布局、图片 chunk/缩略图、manifest 元数据/目标/纹理层/统计与完整 `info.settings`（按钮 `config_forms` 读写/标签程序、extra animation、分类、GUI 图）、骨骼、cube 角点+UV 语义签名、有效 Semaweave 程序、动画、controller、physics、user_functions。

| 指标 | 结果 |
|---|---:|
| 还原 → 重打包 → 解码 | **34 / 34** |
| `MxcCompile` 干净重编译（`diagnostics=0`） | **34 / 34**（应用本地 YSMParser radio-value + physics-restore + WEBP-avatar 修复后） |
| 严格逐项语义一致（原始槽位/原始动画结构/原始音频流） | **17 / 34** |
| 归一化语义一致（折叠空 instruction 占位程序） | **34 / 34** |
| 程序槽位 A → B / 剔除空占位后的有效程序 | **34,823 → 34,431** / **34,431 → 34,431** |
| 有效程序反编译文本 / S-expr / bytecode 一致 | 各 **34,431 / 34,431** |
| 空 instruction 占位程序（`format=1`、bytecode `01 04`，解码为 `(unset)`） | **392 → 0**（16 个 wine_fox 模型，语义中性） |
| 骨骼一致 / cube 语义一致（角点+UV，容差 `1e-3`，忽略顶点序） | **6,665 / 6,665** / **29,517 / 29,517** |
| Manifest `info.settings` 一致 | **34 / 34**（含 `config_forms` 读/写/标签程序） |
| 音频 Ogg/Opus 流（`SoundProto`） | **11** 个模型共 **54** 条；**34 / 54** 逐字节一致，**20 / 54**（9 个模型）经 MxcCompile 有损 Opus 转码后兼容 |
| 转码音频 PCM 校验 | 解码帧数 **20 / 20** 一致；min SNR **24.18 dB**、min corr **0.99809**；YSMParser 还原的 `sounds/*.ogg` 与 A 逐字节一致 |
| 其余未完全一致 | **无**（34/34 通过归一化语义对账；严格差异仅来自被去除的空 instruction 占位程序和预期的 MxcCompile Opus 有损转码） |

> YSMParser 会去掉 392 个空 `(unset)` 的 instruction keyframe 占位程序，`MxcCompile` 重打包时写回紧凑序列；有效程序序列、动画、几何与 manifest 仍保持一致。本地 YSMParser 0.4.1 radio-value 修复（[`work/harness/patches/ysmp-radio-value.patch`](work/harness/patches/ysmp-radio-value.patch)）把 action-only radio `config_forms` 的 `value` 从错误默认值 `"0"` 改回 `""`，消除 `wine_fox_08_sta` 的 2 条 `MOLANG_SYNTAX_DEGRADED` 并恢复其 `return;` 写程序。physics 还原修复（[`work/harness/patches/ysmp-physics-restore.patch`](work/harness/patches/ysmp-physics-restore.patch)）把 `Player ModelData.physics` 导出为 `physics/main.json` + `files.player.physics`；`physics_case_snap4` 由本地 snap4 raw 编译子集（`work/harness/snap4_compiler.py`，因公开 snap2 jar 不写 `physics`）重打包，其 physics 模型、3 个 physics source 程序与全部 1,391 个 player 程序均与 A 一致。WEBP 头像修复（[`work/harness/patches/ysmp-webp-avatar.patch`](work/harness/patches/ysmp-webp-avatar.patch)）让 `avatar/` 下的 WEBP 图片保留原始字节并以 `.webp` 写出，避免还原成 PNG 后被 MxcCompile 重编码为 AVIF；3 个受影响模型（`wine_fox_13_matured`、`wine_fox_21_saint`、`wine_fox_22_elf`）的图片 chunk 现已逐字节一致。音频对账按 `SoundProto.first_page + 有序 chunk_ids` 重组 Ogg 流并校验页结构/EOS，字节变化时用 `ffmpeg` 解码 PCM 对比；MxcCompile 保留低码率 Opus 字节，对高码率音轨改用更小的有损转码候选（目标约 70 kbps），只有同名同序、metadata 一致、PCM 帧数一致且 SNR ≥ 15 dB、corr ≥ 0.95 才判定为兼容迁移。逐模型表与漂移明细见 [`work/harness/roundtrip-matrix/roundtrip_matrix.md`](work/harness/roundtrip-matrix/roundtrip_matrix.md)，机器可读汇总见 [`work/harness/roundtrip-matrix/roundtrip_matrix.json`](work/harness/roundtrip-matrix/roundtrip_matrix.json)。

<!-- Git Hu b@Sta rsail sCl over -->
## 3 仓库地图

```
MXCLift/
├── REPORT.md                     整合报告（四条路线 + 5.3 总览，先读这篇）
├── REPORT-5.3.md                 首轮 5.3 协同闭环详版（容器、字节码、交叉验证）
├── REPORT-round2.md              第二轮：wine_fox 全量编译、复杂用例、自动 harness
├── mxclift/                      可安装 CLI 包（inspect / validate / diff / matrix / external / restore / repack / migrate）
├── pyproject.toml                打包元数据与 `mxclift` 命令入口
├── tests/                        标准库 CLI 测试（`python3 -m unittest discover -s tests -v`）
├── REPORT-windows.md             Windows 侧：Blockbench 验证 + MC 运行时动态追踪
├── route-1-pre-intercept.md      路线① 前置拦截
├── route-2-dynamic-tracing.md    路线② 动态运行时追踪
├── route-3-render-reverse.md     路线③ 渲染侧逆向
├── route-4-statistics.md         路线④ 统计与预测补全
├── route-53-semaweave/           5.3 支线：decompile.py / verify.py / SemaweaveHarness.java / 结果 JSON
├── route-{1,2,3,4}-artifacts/    各路线证据（探针、日志、统计、比对 JSON）
├── work/                         工具链与对账结果
│   ├── mxc_tool.py               独立 Python 容器 / protobuf / physics / controller 解析器
│   ├── semaw_dec.py              Semaweave 字节码解码器 / 反编译器
│   ├── batch_decode.py           批量解码（全部程序槽）
│   ├── compare_*.py              源 ↔ 反编译 / 源 ↔ 还原几何 对账
│   ├── compile_all.py            wine_fox 全量无头编译脚本
│   ├── driver/                   官方无头编译驱动 MxcCompile.java（+ StringUtil 桩）
│   ├── harness/                  一条命令：编译 → 解码 → YSMParser 还原 → 对账（含 summary）；`roundtrip_matrix.py` 做 34 模型 A→B 保真度；`snap4_compiler.py` 构建 physics 用 snap4 raw 子集
│   ├── cases/                    复杂用例（functions / controller / physics / opcode / preview / roundtrip）、CASES.md + CASES-physics-snap4.md + CASES-preview.md + CASES-roundtrip.md + CASES-external-legacy.md
│   ├── roundtrip-matrix/         34 模型 A→B 保真度记录（`models/*.json`）
│   ├── patches/                  YSMParser v0.4.1 radio-value + physics-restore + WEBP-avatar 修复（`ysmp-radio-value.patch`、`ysmp-physics-restore.patch`、`ysmp-webp-avatar.patch`）
│   └── out/                      首轮解码报告、编译统计
├── windows/                      Windows 侧原始数据与脚本
│   ├── data/                     4 份 method-stats 快照 + 2 份运行日志
│   └── scripts/                  cdp.mjs、winauto.ps1、sysshot.ps1、stats*.py 等
├── screenshots/                  blockbench/ 5 张 + runtime/ 9 张
└── samples/                      SHA256SUMS + MANIFEST.md（.mxc 与官方 jar 不入库）
```

<!-- Git  Hu b@ Stars  ailsClov er -->
<!-- G   i  t Hu   b@   S t  ar  sa   i  ls C  l  o v   e  r -->
### 3.1 关键数据文件

<!-- Git   Hu   b@S   tarsa  i  lsC   lo   v  er -->

| 文件 | 内容 |
|---|---|
| `work/harness/out/summary.md` / `summary.json` | 30 模型合计与逐模型表 |
| `work/harness/out/<name>.json` | 单模型 compile / decode / ysmp / compare 全量结果（30 个） |
| `work/harness/roundtrip-matrix/roundtrip_matrix.md` / `roundtrip_matrix.json` | 34 模型 A→B roundtrip 保真度矩阵：严格/归一化一致、空占位、漂移明细、图片像素统计 |
| `work/harness/roundtrip-matrix/models/<name>.json` | 单模型 A/B 解码与对账记录（34 个） |
| `work/harness/patches/ysmp-radio-value.patch` | YSMParser v4 writer 修复：action-only radio 的 `value` 置空（修复 `wine_fox_08_sta`） |
| `work/harness/patches/ysmp-physics-restore.patch` | YSMParser v4 physics 还原：`ModelData.physics` → `physics/main.json` + `files.player.physics`（修复 `physics_case_snap4`） |
| `work/harness/patches/ysmp-webp-avatar.patch` | YSMParser v4 图片还原：`avatar/` 的 WEBP 保留原始字节并写为 `.webp`，不转 PNG（修复 3 个 wine_fox 头像漂移） |
| `work/harness/snap4_compiler.py` | 可复现构建 snap4 raw 编译子集（`dev/1.20 9f11443`），用于重打包 `physics_case_snap4` |
| `work/harness/physics_spec_probe.py`、`work/cases/physics_spec_probe.json` | snap4 `PhysicsSpecCompiler` 探针：把 `physics_case_snap4` 的 physics.main 编译为 Jolt `CompiledPhysicsSpecProto`（3,128 B）并校验参数槽位映射 |
| `work/out/decode_report.json`、`work/out/compile_all_winefox.md` | 首轮 4 样本解码报告、wine_fox 22 个编译统计 |
| `route-53-semaweave/verify-report.json`、`results.json` | 48 例引擎往返逐例判定、真实用例编译结果 |
| `route-3-artifacts/cube_compare.json`、`route-4-artifacts/stats.json` | 几何逐 cube 比对、语料统计 |
| `windows/data/stats-*.json` | 启动期 / 游戏内 / 重启后 method-stats 原始快照 |

## 4 如何复现

环境：Linux + JDK 21 + Python 3.12 + cmake / g++（编译 YSMParser 需要）。下列内容**不入库**，需自备：

- 官方 jar `ysm-3.0-snap2-forge+mc1.20.1.jar`（SHA-256 见 [`samples/MANIFEST.md`](samples/MANIFEST.md)）
- 官方内置源模型（从 YesSteveModel 源码的 `src/main/resources/assets/ysm/builtin/` 取）
- `work/libs/*.jar`、解出的 `libysm.so`、本机编译的 YSMParser v0.4.1（参考各报告「复现命令」小节）
- snap4 raw 编译子集所需的 `recon/ysm-src`（`dev/1.20` `9f11443`）；`work/harness/snap4_compiler.py` 会按需构建（首次下载 `protoc` 3.21.12）

```text
# 1) 官方源模型 → 无头编译为 .mxc（需工作区按原轮次布局放置 samples/、work/libs、work/native）
python3 work/compile_all.py

# 2) 自动 harness：编码 → 解码 → YSMParser 还原 → 对账 → 汇总
python3 work/harness/harness.py corpus --corpus work/harness/corpus_winefox.json --out work/harness/out
python3 work/harness/harness.py summary --out work/harness/out

# 2b) 34 模型 .mxc roundtrip 保真度矩阵（A = 原始；B = YSMParser 还原 → MxcCompile 重打包）
python3 work/harness/snap4_compiler.py        # 可选显式构建；matrix 会为 physics_case_snap4 按需自动构建
python3 work/harness/roundtrip_matrix.py run
python3 work/harness/roundtrip_matrix.py summary

# 2c) 外部验证：Tier A 作者真实 .mxc + Tier B 社区源工程经官方 MxcCompile 烘焙
#     （manifest 只记录 URL/SHA-256/许可，临时下载与烘焙产物默认自动清理）
python3 work/harness/external_matrix.py
python3 work/harness/external_matrix.py --name sekka_ysm_q --out work/harness/external-check
python3 work/harness/external_matrix.py --name hikari_zero --name megu --out work/harness/external-check-tier-b
# 也可直接验证任意本地 .mxc：roundtrip_matrix.py run --sample /path/to/model.mxc --out ...

# 3) 复杂用例解码验证（含 roundtrip_case 的 admission 与 Windows 证据检查）
python3 work/cases/verify_cases.py

# 3a) 可选：重新生成 roundtrip_case 源工程（需 YSMParser 0.4.1 + Pillow，之后用 MxcCompile 编译）
python3 work/cases/prepare_roundtrip.py

# 4) 5.3 Semaweave 往返验证（需官方引擎 jar 与 tools/cfr.jar，见 route-53-semaweave/REPORT.md §8）
python3 route-53-semaweave/verify.py
```

<!-- Git  Hu b@ Stars  ailsClov er -->
### 4.1 `mxclift` CLI

新增可选的 `mxclift` 命令行入口，封装 Python 解析器与 harness 脚本：

```bash
python3 -m pip install -e .          # 或在仓库根目录：PYTHONPATH=. python3 -m mxclift
mxclift inspect samples/mxc/default.mxc --json
mxclift validate samples/mxc/default.mxc
mxclift diff a.mxc b.mxc
mxclift matrix run --only default
mxclift external --name hikari_zero --name megu
mxclift restore model.mxc --out work/cli-out
mxclift repack work/ysmp-out/default --out work/cli-out
mxclift migrate legacy.mxc --out work/cli-out
python3 -m unittest discover -s tests -v
```

需要 Python 3.10+ 与包含 `work/` 的仓库检出（在仓库外运行时可用 `MXCLIFT_ROOT=/path/to/MXCLift` 指定）。`inspect` / `validate` / `diff` 只需要 Python 依赖（`blake3`、`zstandard`）；`restore` / `repack` / `migrate` / `matrix` / `external` 还需要本地 YSMParser / MxcCompile 工具链。`migrate` 串联 `restore` → 官方 `MxcCompile` 重打包 → `validate`，把产物复制到 `<out>/migrated/<name>.mxc`，并报告前后容器版本、大小、SHA-256、程序计数与检查项（`--json` 输出机器可读结果；可一次传多个输入）。`validate` 统计原始程序槽位（包含空 `(unset)` 占位），并把 legacy `format=0` 的 source-only 程序单独计数而不算失败。

> 说明：报告正文保留了各轮次的原始相对路径口径（如 `work/...`、`route-53-semaweave/...`），与仓库布局一一对应；[`work/harness/README.md`](work/harness/README.md) 里有完整命令行。

## 5 说明与边界

<!-- G  i  tHu  b   @Star sai l  s Clover -->

- **不入库的资产**：YSM jar、样本 `.mxc` 语料（30 模型对账集 + 复杂用例）与 YSMParser 还原工程（55 MB）都属于官方资产或直接派生产物，仓库只登记 SHA-256 与生成方式（[`samples/MANIFEST.md`](samples/MANIFEST.md)）。
- `route-53-semaweave/src/` 下 7 个 Java 文件是 YSM 上游前端源码的只读副本（Apache-2.0），仅为编译 harness 所需，未作修改。
- 报告里的「已实测 / 源码推断 / 估计」标注沿用各轮原文；所有数字来自本轮实跑，未从二手描述照抄。
- 路线① 的前置拦截仅建议在拥有作者导出环境 / 授权源模型时使用。

## 6 引用与致谢

**cubk 的工作（本仓库的出发点与对照基准）**

- 文章：cubk, *Lifting the Yes Steve Model 3.0 MXC Format*, 2026-12-07 — <https://cubk.cn/articles/lifting-ysm-mxc-format>
- 仓库：**[OpenYSM/YSMParser](https://github.com/OpenYSM/YSMParser)** — YSM 全版本解密 / 转 Blockbench 工程（MIT，v0.4.1 @ `1b84f01`）。本仓库从源码原生编译 v0.4.1，在 4 个基线样本与 30 个模型语料上用它做交叉复核与几何对账（上游 `main` 未改动）。本地修复保存在 `work/harness/patches/`，并已向上游提交 [OpenYSM/YSMParser#46](https://github.com/OpenYSM/YSMParser/pull/46)。
- 同组织其他仓库：[OpenYSM/YSM-Report](https://github.com/OpenYSM/YSM-Report)（早期 YSM 分析报告）、[OpenYSM/OpenYSM](https://github.com/OpenYSM/OpenYSM)
- 前文：[Yes Steve Model Technical Report](https://cubk.cn/en/articles/yes-steve-model-technical-report)、[OpenYSM Technical Report](https://cubk.cn/en/articles/openysm-technical-report)

**官方与第三方**

- YesSteveModel 官方源码、规范与 proto（Apache-2.0）：<https://github.com/YesSteveModel/YesSteveModel>（`docs/standards/asset-container.md`、`src/main/proto/**`）
- 公开模型语料：<https://github.com/YesSteveModel/YSM-Model>
- YSM-Toolbox：<https://github.com/Asuuuuuuuuu-gpu/YSM-Toolbox>
- 工具链：StarsailsClover/[MCDebugLauncher](https://github.com/StarsailsClover/MCDebugLauncher)（MDL）、NDBlockConnect/[BCDebugJavaAgent](https://github.com/NDBlockConnect/BCDebugJavaAgent)、NDBlockConnect/[Despotes](https://github.com/NDBlockConnect/Despotes)、Blockbench 5.2.4、JDK 21

---

License: [MIT](LICENSE) © 2026 StarsailsClover. 第三方内容（YSM 源码副本、引用文本等）遵循其原始许可。

GitHub@StarsailsClover
