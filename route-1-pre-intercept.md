# 路线① 前置拦截（导出链钩子 / 插桩，拿原始 Blockbench 工程）— 实证预探索报告

> 范围：YSM 3.0-snap2（Forge MC 1.20.1）。本文严格区分 **【已实测】**（在当前 Ubuntu 22.04 / JDK21 / Node22 / Python3.12 环境中实际运行、解压、读取得到的结论）与 **【源码推断】**（仅阅读官方源码 / Toolbox 源码 / 参考文章得出，未在本环境跑通）。
> 只读约束：`recon/` 下已有仓库未做任何修改；所有中间产物落在 `route-1-artifacts/`。

---

## 1. 结论摘要

1. **YSM 3.0 只有一条“源工程 → .mxc”的编译链**：`RawModelImporter.capture/convert` → `ModelParser.compile` → `RawModelAssembler.parse` → `ModelFileWriter` 写出 `.mxc`。游戏内 `/ysm export` / `/ysm export-all` **不是**源工程编译链，它只把已经装入目录的 `.mxc`（`ManagedContainer`）重新打包成另一个 `.mxc`，不接触 Blockbench 源文件。
2. **不可逆销毁发生在编译（assembler）内部，且一次完成**：几何被预烘焙成顶点/法线/UV 列表，原始 `origin/size/pivot/rotation/UV 盒` 字段被抹除；Molang 原文在编译期降为 Semaweave 字节码，容器里的 `ProgramProto` 只存 `format + bytecode`，**Molang 字符串不落地**；贴图/音频在导出时转码（头像/GUI/缩略图有损，贴图 WebP，音频 48 kHz Opus）。
3. **前置拦截可行的缝（seam）** 集中在三处：`RawModelSource` 的原始字节/JSON 读取层、`MolangFrontend` 的 Molang 原文编译入口、`RawModelImporter` 的冻结快照入口；在工具侧则可于 Blockbench 导出目录落地时、或 Toolbox 加载 `Source` 对象后、编译前截取。
4. **无头直调官方 jar 在本 VM 已实测成功**：无需 Forge/Minecraft 运行时。最小条件为 JDK21 + 一批补齐依赖（gson、fastutil 8.5.9、commons-lang3 3.12.0、netty-buffer/common 4.1.82.Final、jetbrains annotations 23.0.0、commons-io 2.11.0、guava 31.1-jre、night-config core 3.6.4、slf4j-api 2.0.1、jna 5.12.1、log4j-api/core 2.19.0、joml 1.10.5、fmlcore 1.20.1-47.4.3、plexus-utils 3.3.0、maven-artifact）+ 从 jar 解出的 `libysm.so` 经 `NativeRuntime.load(...)` 注册 + 一个 `net.minecraft.util.StringUtil.m_14408_` 空判断桩。已在 default 与 wine_fox 01/07/22 共 4 个源模型上成功产出 `YSGP2` 容器（default 约 3.6 s、0 诊断）。
5. **真正的硬阻塞只剩“输入源”问题**：对“别人已发布的 `.mxc`”，后置路线基本无效——工程原文在导出那一刻已销毁，反编译只能得到语义等价的近似物（Molang 丢大小写/注释/格式，几何需反渲染重建，贴图音频有损）。要拿到真正原稿，唯一可行的方向是 **接触作者的导出环境 / 可信输入源**（其源目录/压缩包、其 Blockbench 会话、其机器上的导出动作），而不是事后分析 `.mxc`。
6. **主要成本与风险**：无头编译本身成本可控（见 §4.2）；产物与 ABI / wire schema / 字节码 codec 版本强耦合；release jar 对第三方包做了 relocation，钩子按源码包名定位时必须映射到运行时包名；提取他人受版权/CC 协议保护的模型、动画、贴图、音频存在法律与授权风险。

---

## 2. 技术链路梳理

### 2.1 总体流向（源 → mxc）

```text
[Blockbench 工程]
  geo.json / *.animation.json / *.animation_controllers.json / *.molang / 贴图 / 音频
        │  （作者手工组装为 YSM 源目录或压缩包；本仓库不含 Blockbench 插件）
        ▼
YSM 源目录/压缩包（根目录 ysm.json；旧版仅 main.json + arm.json）
        │  RawModelImporter.capture(Path)         冻结目录观测与字节（CapturedModel）
        │  RawModelImporter.convert(...)          ModelParser.compile(...)
        ▼
ModelParser.compile(VirtualFileSystem, outDir, filter[, originVer])
        │
        ▼
RawModelAssembler.parse()
  ├─ readManifest()            读 ysm.json（legacy 回退 LegacyManifestBuilder）
  ├─ readGeoModel()  → GeoBuilder.build()        几何预烘焙（顶点/法线/UV）
  ├─ readAnimation() → AnimationBuilder.build()  关键帧 + Molang → ProgramProto(bytecode)
  ├─ readAnimationController() → AnimationControllerBuilder.build()
  ├─ readTextureSet()/readImage()                图片探测 + 按策略转码
  ├─ collectSounds()/installSounds()             音频探测 + Opus 归一化切块
  ├─ writeFunctions()          *.molang → ProgramProto(bytecode)
  └─ ModelFileWriter.write(channel)              写 YSGP2 容器（manifest + blobs + chunks）
        ▼
 staged .mxc（blake3 模型 ID 命名）
```

### 2.2 各阶段“哪些原始字段/原文还在”对照表

| 阶段 | 几何字段（pivot/origin/rotation/UV） | Molang 原文 | 原始贴图/音频 | 依据 |
|---|---|---|---|---|
| Blockbench 工程 / 源目录 JSON | **全部原始**：`name/parent/pivot/rotation`、cube `origin/size/inflate/rotation/pivot/uv(box/per-face)` | **原文字符串**（`q.` / `v.` / `t.` / `math.` 等表达式直接出现在动画 JSON） | **原始文件**（PNG/JPG/AVIF/OGG 等） | 实测样本 `route-1-artifacts/sample-source/`；见 §4.1 |
| `RawModelSource.readJson/readFile`（编译输入） | **仍为原始 POJO/字节**，尚未烘焙 | **仍为原始字符串**，尚未降 AST | **仍为原始字节**，尚未转码 | `RawModelSource.java:41–80`；`RawModelAssembler.java:448–480, 500–515` |
| `GeoBuilder` 烘焙后（入 proto） | **被抹除**：`origin/size/pivot/rotation/UV 盒` 转成预烘焙顶点位置、法线、UV 索引；角度转弧度、坐标 /16 并绕 pivot 旋转 | — | — | `GeoBuilder.java:77–81, 96–138, 301–336` |
| `AnimationBuilder` / `FrontendPrograms` 编译后（入 proto） | — | **原文丢弃**：`UnionValue.STRING` 经 `MolangFrontend.compileModelSource` → `EncodedProgram` → `ProgramProto{format, bytecode}` | — | `AnimationBuilder.java:119–128`；`FrontendPrograms.java:15–23`；`EncodedProgramMapper.java:16–21` |
| 图片转码 | — | — | 贴图 `LOSSLESS_TEXTURE`（策略无损，但容器内仍按编码器格式落地）；头像/GUI/缩略图 `LOSSY` 限尺寸 | `RawImageCompressor.java:12–16, 28–66` |
| 音频转码 | — | — | 导出归一化为 48 kHz Ogg Opus，按头/数据切块；原始音频（常为 Vorbis）丢失 | `RawModelAssembler.java:549–627`；参考文章“Textures and Audio” |
| 最终 `.mxc` | 仅剩烘焙网格；无原始骨/盒语义 | 仅剩 Semaweave 字节码（可反编译为语义等价 Molang，但大小写、注释、空白/分组丢失） | WebP/AVIF 图、Opus 音频，有损转码后 | 参考文章；`docs/standards/model-schema/proto/expression/program.proto` |

### 2.3 官方游戏内导出命令（与源编译链无关）

- `/ysm export <model_id> [extra]`、`/ysm export-all [pattern]`：`ExportCommand` → `ModelExportService.export`。
- 准入条件：整合服权限等级 2，专用服务器直接拒绝；`Environment.require` 校验当前集成环境归属；builtin 模型禁止导出。
- `ModelExporter.export` 从已打开的 `ManagedContainer` 读取各 chunk（剔除 verification/manifest/旧缩略图），补写 `ExportInfoProto{timestamp, extra}`，再原子替换落盘；`verify` 回读核对模型 ID、预览图、音效与 roaming 字段。
- 结论：**这条命令的输入已经是 `.mxc`，输出仍是 `.mxc`**；它不解析、不重建源工程，不能作为“拿原稿”的入口。
- 依据：`ExportCommand.java:23–88`；`ModelExportService.java:48–63, 122–148, 185–248`；`ModelExporter.java:41–109, 111–148`。

### 2.4 YSM-Toolbox 两条导出链路

**(a) 桌面 Java 服务（复用官方类库）**
- 入口：`PreviewServer` 的 `/api/export/mxc` 等端点 → `ModelExport.write(directory, staging, format)`。
- MXC 路径：`PhysicsMxcCompiler.compile` → `ManagedContainer.openDirect` → `ModelExporter.export(container, preview, output, "YSM Toolbox")`；其中 `compileDirectory` 直接调用官方 `ModelParser.compile(new Directory(directory), staging, DefaultAnimationFilter.keepAll())`。
- 依据：`toolbox/vibeview-core/src/main/java/vibeview/core/PreviewServer.java:133–150, 186–202`；`ModelExport.java:105–132, 146–150`。

**(b) 浏览器 / Android 端（TypeScript 独立重写）**
- 流向：`loadSource(job.files)` → `sourceTree(...)` → `mxcWriter.ts:writeMxc(source, preview)`，几何/动画/控制器/Molang 由 WASM/TS 编译模块产出字节码，容器在 Web 内拼装并回读校验。
- 依据：`toolbox/vibeview-web/src/packed/produce.ts:16–29`；`mxcWriter.ts:45–113`；`compile.ts:20–52`。

### 2.5 容器与版本标识（耦合点）

- 容器魔数：`EF BB BF 59 53 47 50 32 0A 0A`（`YSGP2\n\n`）；`docs/standards/asset-container.md`。
- 解析器/镜像策略/profile 版本：`ModelParser.PARSER_PROFILE_VERSION=1`、`IMAGE_POLICY_PROFILE_VERSION=2`、`CANONICALIZER_PROFILE_VERSION=2`（`ModelParser.java:28–30`）。
- 字节码 schema：`EncodedProgram{uint32 format=1; bytes payload=2;}`（`docs/standards/model-schema/proto/expression/program.proto`）。
- 包名 relocation（release jar 相对源码树）：`us.hebi.quickbuf → com.elfmcys.quickbuf`；`dev.semaweave → com.elfmcys.ysm.internal.expression.semaweave`；`org.codehaus.janino → ...internal.expression.janino`；`org.codehaus.commons.compiler → ...internal.expression.commonscompiler`（`build.gradle:384–389`）。

---

## 3. 前置拦截 / 插桩手段可行性评估

### 3.1 Java Agent / 字节码插桩（在真实 Forge 实例或 Toolbox Java 服务内）

**可行缝（按拦截信息完整度排序）：**

1. **`RawModelSource.readFile / readText / readJson`**（`RawModelSource.java:41–80`）：最靠输入侧。钩子在此可拿到每个源文件的**原始路径与原始字节**——几何 JSON、动画 JSON、控制器 JSON、`.molang` 函数体、贴图/音频原始字节，全部尚未经过烘焙与转码。这是“拿整份原稿”信息最完整的点。
2. **`MolangFrontend.compileModelSource` / `compileModelInstructions` / `compileHistoricalInstruction`**（经 `FrontendPrograms.java:15–23, 25–46` 调用）：在 AST/字节码生成前捕获 Molang 原文字符串与 `SourceMode/SourceLocation`；适合只补取表达式脚本。
3. **`RawModelImporter.capture(Path)` / `convert(CapturedModel, ...)`**（`RawModelImporter.java:42–98`）：在冻结快照与编译边界上截取整包来源（目录或压缩包路径），配合 `CapturedModel` 的观测清单。
4. **`Directory` / `NativeArchive.open`**（`RawModelImporter.java:43–50`）：区分输入是目录还是压缩包，便于落地落盘。

**插桩手段【源码推断 + 通用 Java 经验】：**
- `javaagent` + ASM（jar 内已自带一份 ASM 于 `com/elfmcys/ysm/api/internal/processor/asm/`，可参考）在上述方法入口/出口拷贝参数与返回值；
- 或在 Toolbox Java 服务进程内做类装饰/反射包装；
- 注意 release jar 的 relocation：钩子类名要按运行时包名（§2.5），不能直接照源码树包名。
- 前提：被 hook 进程可以是真实 Forge 实例、Toolbox Java 服务，也可以是 §3.2 已验证可行的无头 JVM；后两者均无需启动 Minecraft 客户端。

### 3.2 无 GUI Linux 上直接调用官方 jar 的 `ModelParser.compile`（无头导出/捕获）— 已实测可行

**目标**：不起 Minecraft/Forge 客户端，直接在 JVM 里喂源目录、捕获编译前的原始对象或直接产出 `.mxc`。

**实测结论（本 VM，Ubuntu 22.04 + JDK21）**：可行。无头驱动 `MxcCompile.java` 调用 `new Directory(src)` → `ModelParser.compile(dir, out, DefaultAnimationFilter.keepAll())`，在 4 个源模型上成功写出 `YSGP2` 容器（产物 `samples/mxc/`）。所需条件：

1. **补齐依赖**（均在 `work/libs/`）：gson 2.10.1、fastutil 8.5.9、commons-lang3 3.12.0、netty-buffer/common 4.1.82.Final、jetbrains annotations 23.0.0、commons-io 2.11.0、guava 31.1-jre、night-config core 3.6.4、slf4j-api 2.0.1、jna 5.12.1、log4j-api/core 2.19.0、joml 1.10.5、fmlcore 1.20.1-47.4.3、plexus-utils 3.3.0、maven-artifact。
2. **注册 native**：从 mod jar 的 `META-INF/native/` 解出 `libysm.so`（`work/native/META-INF/native/libysm.so`，x86-64 ELF，Ubuntu 22.04 glibc 可直接加载），驱动入口先调 `com.elfmcys.ysm.natives.NativeRuntime.load("<绝对路径>/libysm.so")`；运行日志显示 SIMD 类型 AVX2。
3. **MC 桩类**：补一个 `net.minecraft.util.StringUtil.m_14408_(String)` 的 null-or-empty 判断桩（源码 `work/driver/src/net/minecraft/util/StringUtil.java`，参照 `recon/toolbox/vibeview-core/src/main/java/net/minecraft/util/StringUtil.java`）。`ModelFileWriter` 构造虽引用 `YesSteveModel.MOD`，但在 `MOD == null` 的无头分支下走 `vdev` 兜底，不需要真实 `ModContainer`。

**说明**：早期最小探针（`route-1-artifacts/headless/Probe.java`）在依赖未补齐时先后报出缺 gson、缺 `DefaultArtifactVersion`、缺 `IConfigSpec`；这些是“依赖未装全”的逐级表象，不是不可逾越的耦合——按上面清单补齐依赖、注册 native、补桩后即打通。`NativeRuntime.load` 见 `NativeRuntime.java:139–156`；native 方法声明见 `NativeObject.java:106`。

**用途**：无头 JVM 可作为前置捕获的宿主——在 `ModelParser.compile` 前后挂监听/包装，即可在不启动游戏的情况下对自有或授权源目录做整包留存与编译复核。

### 3.3 拦截 Blockbench 插件 / 源目录落地

- 本仓库与 Toolbox 均**未附带 Blockbench 插件**；作者通常在 Blockbench 完成 geo/动画后，手工整理成 YSM 源目录（`ysm.json` + `models/` + `animations/` + `textures/` + `sounds/` + `functions/`）。
- 前置拦截点因此是：**源目录/压缩包写入磁盘的时刻**——文件监听（inotify/FS Watcher）即可在编译前整包拷贝；若存在第三方 Blockbench 导出 YSM 的插件，钩子应落在插件写出 `geo.json/animation.json` 的回调处。

### 3.4 拦截 Toolbox 导出请求

- **桌面 Java**：源目录在宿主磁盘上，直接复制目录即可；或在 `ModelExport.write/compileDirectory` 处插桩（§3.1 同款缝）。
- **浏览器/Android**：原始文件只存在于浏览器内存/选择器句柄；`Source` 对象在 `writeMxc` 编译前已成形（`produce.ts:20–28`）。可在 Web Worker 边界、`loadSource` 出口或打包请求处拦截原始文件集合；静态网页无磁盘落盘，拿不到“原稿文件夹”，只能拿到上传的文件集合。

### 3.5 `.mxc` 是否可逆（后置路线评估）

- **几何**：源盒被烘焙为顶点/法线/UV，`origin/size/pivot/rotation/UV 盒` 已擦除；需“反渲染”重建 Blockbench 工程（参考文章称可复用 V3 的反渲染算法），但骨层级/Inflate/Mirror 等语义需推断。
- **Molang**：字节码为 AST 编码（opcode + 子节点），可恢复出**语义等价**的 Molang；但符号被归一化为 `Domain:fullname` 并小写，`v.L1_P1 → l1_p1`，**原始大小写、注释、空白与括号分组不可恢复**。
- **贴图**：容器内 WebP（头像/GUI/缩略图 AVIF）；可转回 PNG，但有损/限尺寸版本，非原稿。
- **音频**：48 kHz Ogg Opus 切块，拼回完整 `.ogg`；原始 Vorbis/其他格式已在转码中丢失。
- 依据：参考文章《Lifting the Yes Steve Model 3.0 MXC Format》全文；`GeoBuilder.java:96–138`；`EncodedProgramMapper.java:16–21`；`RawImageCompressor.java:12–16`。
- **结论**：对已发布 `.mxc`，只能做“近似重建”，无法得到可编辑原稿；路线①（前置拦截）的价值恰恰在于绕开这次不可逆编译。

### 3.6 为什么“别人已发布的 `.mxc`”这条路线无效（除非拿到作者导出环境）

编译是**单向且销毁性**的：一旦 `RawModelAssembler.parse` 跑完，原始 JSON 文本、原始 Molang 字符串、原始未转码媒体都不再进入容器；容器内只有烘焙网格、字节码、转码媒体。事后分析 `.mxc` 无法反推出被销毁的原文/原始资产。只有当你能接触到**作者导出那一刻之前的环境**——其源目录/压缩包、Blockbench 会话工程文件、或其机器上触发导出的进程——前置拦截才有信息完整度可言。对已分发到第三方的 `.mxc`，不满足这个前提。

---

## 4. 本环境已实测（含证据与产物）

### 4.1 样本与源字段核对【已实测】

- 从官方 mod jar 解出内置源模型 `wine_fox/02_new_year`（保留目录结构）至 `route-1-artifacts/sample-source/`，含 `ysm.json`、`models/main.json|arm.json|arrow.json`、`animations/*.json`、`textures/*.png`、`avatar/*`、`lang/*`。
- 实测源 JSON 中保留原始字段：
  - 骨：`pivot=[0,19.7,0]`；cube：`origin=[-3.00113,18.68289,-2.09]`、`size=[3.725,1,4.17]`、per-face `uv/uv_size`（`models/main.json`）。
  - Molang 原文直出现在动画 JSON，如 `v.bv=math.lerp(20,math.cos(q.anim_time*1440)*-20,math.exp(-q.anim_time*5))`、`v.L10_C=0.6;`（`animations/main.animation.json`）。
- jar 内**未附带任何 `.mxc`**：`assets/ysm/builtin/**` 全部为源 JSON/媒体；内置默认模型在启动时由 `ModelParser.parseBuiltinDefaultMemory` 在内存编译（`BuiltinModelCatalog.java:60–61`）。

### 4.2 无头最小驱动实验【已实测：编译成功】

**最终成功产物：**
- 驱动源码：`work/driver/src/MxcCompile.java`（`new Directory(src)` → `ModelParser.compile(dir, out, DefaultAnimationFilter.keepAll())`，入口先 `NativeRuntime.load(...)` 注册 native）；MC 桩：`work/driver/src/net/minecraft/util/StringUtil.java`。
- 依赖：`work/libs/`（清单见 §3.2 第 1 项）；native：`work/native/META-INF/native/libysm.so`。
- 产出容器：`samples/mxc/`——`default.mxc`、`wine_fox_01_taisho_maid.mxc`、`wine_fox_07_jk.mxc`、`wine_fox_22_elf.mxc`，均以 `EF BB BF 59 53 47 50 32 0A 0A`（`YSGP2\n\n`）开头；`default.mxc` 约 3.6 s、0 诊断；附 `SHA256SUMS`。

**早期探针记录（依赖未补齐阶段，供追溯）：**
- `route-1-artifacts/headless/Probe.java` / `Probe.class`：反射驱动 `keepAll()` → `new Directory(source)` → `ModelParser.compile(...)`，逐阶段打印 `Throwable` 链；`bare-run.log`（仅 mod jar）与 `probe-run.log`（部分补依赖）记录了逐级缺失：先 `NoClassDefFoundError: com/google/gson/Gson`（`RawModelAssembler.<init>:69`），再 `DefaultArtifactVersion`，再 `net/minecraftforge/fml/config/IConfigSpec`。
- 这些是**依赖未装全的逐级表象，不是硬阻塞**：按 §3.2 清单补齐依赖、注册 `libysm.so`、补 `StringUtil` 桩后即打通；`ModelFileWriter` 在 `YesSteveModel.MOD == null` 时走 `vdev` 兜底分支，无需真实 `ModContainer`。

- 关键观察：
  - release mod jar **不捆绑** gson、fastutil、joml、commons-lang3 等；这些由外挂 classpath 提供（jar 内只含 relocation 后的 quickbuf/semaweave/janino/commons-compiler、annotations 与 native）。
  - native（媒体探测、原生缓冲、归档解析、blake3）必须先经 `NativeRuntime.load` 注册 `libysm.so`；未注册会在到达 native 调用点时抛 `UnsatisfiedLinkError`。
- **已达成**：在本 VM 无头 JVM 内产出 4 个 `.mxc`；编译前对象/源目录的捕获可在同一驱动内于 `ModelParser.compile` 前后加挂监听（见 §3.1、§7）。

### 4.3 jar 清单核对【已实测】

- 顶层包：`assets / com / data / licenses / org`；第三方残留仅 `org/codehaus/commons/nullanalysis`、`org/intellij/lang`、`org/jetbrains/annotations`。
- relocation 包实测存在：`com/elfmcys/quickbuf/...`、`com/elfmcys/ysm/internal/expression/semaweave/...`、`.../janino/...`、`.../commonscompiler/...`。
- native：`META-INF/native/libysm.so`（ELF64 x86-64，stripped，19.7 MiB）、`libysm.dylib`、`libysm-android.so`、`ysm.dll`。

---

## 5. 所需样本与工具（最小可落地清单）

**已有（本环境）：**
- 官方源码：`recon/ysm-src/`；官方 mod jar：`samples/ysm-3.0-snap2-forge+mc1.20.1.jar`；Toolbox 源码：`recon/toolbox/`；JDK21、Python3.12、Node22、外网 Maven Central。

**要把路线①从“探路”推进到“可截获”，还需：**
1. **一份自有或已授权的 YSM 源目录/压缩包**（可先用 jar 内内置模型做白盒演练；注意其 LICENSE，如 `wine_fox/15_kluonoa/LICENSE`）。
2. **无头编译宿主（已在本 VM 跑通，无需 Forge/MC 客户端）**：JDK21 + §3.2 所列依赖 + 解出的 `libysm.so` + `StringUtil` 桩；驱动可直接复用 `work/driver/src/MxcCompile.java`。若改用真实 Forge 实例或 Toolbox 桌面 Java 服务作为宿主亦可。
3. **插桩载体**：Java Agent（ASM 字节码）或进程内装饰；若走文件层，Java/Node/Python 的目录监听即可。
4. **对照样本**：一份已知原稿与其导出的 `.mxc`（`samples/mxc/` 内 4 个可作对照），用于验证拦截到的原稿与容器内烘焙结果一一对应。

---

## 6. 硬性阻塞点、成本与风险

### 6.1 硬性阻塞
- **输入源阻塞（路线①真正的硬限制）**：对他人已发布的 `.mxc`，原稿在导出时已销毁，后置分析无法恢复；必须拿到作者导出环境或可信输入源（源目录/压缩包、Blockbench 会话工程、导出进程所在机器）。无此输入源，拦截与编译都无从谈起。
- **版本/ABI 耦合**：容器 wire 版本 `YSGP2`、解析器 profile 版本、镜像策略版本、字节码 codec v1、quickbuf/protobuf schema 均与 ABI 绑定；跨版本钩子或产物比对需核对 `docs/standards/` 下规范。
- **relocation 差异**：运行时包名与源码树不一致（§2.5），按源码包名写的钩子/反射在 release jar 上会找不到类。
- **浏览器端无落盘**：Web/Android 路线只在内存持有源文件，无法像桌面那样直接复制目录。
- **已排除的非阻塞项**：无头编译不需要 Forge/Minecraft 客户端；`ModelFileWriter` 在 `MOD == null` 走 `vdev` 兜底；native 只需 `NativeRuntime.load` 注册随 jar 附带的 `libysm.so`（Ubuntu 22.04 glibc 可直接加载）；仅剩一个 `StringUtil` 空判断桩需自备。

### 6.2 成本
- 无头编译/捕获宿主：低—中等（本 VM 已跑通）；复用 `work/driver/src/MxcCompile.java`，补齐 §3.2 依赖与桩即可。
- Agent 插桩：中等（开发一个小 agent + 选定 §3.1 缝）；宿主可选无头 JVM、Toolbox Java 服务或真实 Forge 实例。
- 后置 `.mxc` 重建：高（反渲染 + 字节码反编译 + 媒体还原），且结果不完整、不等价于原稿。

### 6.3 法律 / 授权 / 风险
- 模型、动画、控制器脚本、贴图、音频、立绘通常受版权与 CC 协议约束；提取他人已发布 `.mxc` 中的素材或绕过其分发限制，可能侵犯作者权利。Toolbox 自身许可亦声明“不授予模型/贴图/音频/立绘使用权”（`toolbox/README.md:100`）。
- 路线①应限定于**自有模型或已获明确授权**的源工程；内置样例仅作白盒工程演练，再分发需遵守其 LICENSE。
- 插桩 Agent 只读取本进程内参数，不绕过加密/鉴权；但对他人进程/机器实施拦截需另行评估合规性。

---

## 7. 建议下一步

1. **优先（低成本、信息完整）**：复用已跑通的无头驱动 `work/driver/src/MxcCompile.java`，在 `ModelParser.compile` 前后加挂监听/包装，在 `RawModelSource.readFile/readJson` 入口拷贝原始字节与路径，按 `ysm.json` 清单还原源目录；先用 jar 内置模型自测，核对截获稿与 `samples/mxc/` 容器的对应关系。宿主也可换用 Toolbox 桌面 Java 服务或真实 Forge 实例。
2. **补充脚本层**：在 `MolangFrontend.compileModelSource` 出口单独留存 Molang 原文与 `SourceLocation`，作为动画脚本的旁路备份。
3. **无头批量离线编译已具备条件**：依赖、native、桩均已就位；如需批量处理自有/授权源目录，可在驱动上并行化，不必再先补 Forge/MC classpath。
4. **后置对照**：另立路线②（`.mxc` 静态解析/反渲染/字节码反编译）作为“只能拿到容器”时的兜底；其定位是近似重建，不与路线①的原稿获取混淆。
5. **版本登记**：记录本次核对的 jar 构建日期、`YSGP2`、解析器 profile 与字节码 codec 版本，后续升级 mod 时复核钩子类名（含 relocation）与 ABI 兼容。

---

## 8. 证据来源

### 8.1 本地文件（源码树 `recon/ysm-src/src/main/java/com/elfmcys/ysm/`）
- 解析入口：`format/parser/ModelParser.java:28–30, 45–107, 142–158`
- 汇编器：`format/parser/RawModelAssembler.java:64, 124–180, 182–198, 200–309, 312–378, 448–463, 466–480, 483–497, 500–515, 517–547, 549–627, 655–665`
- 原始读取层：`format/parser/RawModelSource.java:29–80, 116–170`
- 几何烘焙：`format/parser/GeoBuilder.java:71–94, 96–138, 259–336`
- 动画/Molang 编译：`format/parser/AnimationBuilder.java:101–128`；`format/parser/FrontendPrograms.java:15–46`
- 字节码映射（无原文字段）：`expression/EncodedProgramMapper.java:16–21`
- 图片策略：`format/parser/RawImageCompressor.java:12–16, 28–66`
- 导入器：`model/catalog/RawModelImporter.java:42–51, 63–98, 100–110`
- 游戏内导出服务：`model/service/ModelExportService.java:48–63, 76–120, 122–148, 185–248`
- 容器写出/校验：`model/catalog/content/ModelExporter.java:41–76, 78–109, 111–148`
- 命令：`command/sub/ExportCommand.java:23–88`
- 写入器 Forge 耦合：`format/schema/model/ModelFileWriter.java:17–31`；`YesSteveModel.java:14–30, 35`
- 原生对象：`natives/NativeObject.java:106`；`util/NativeLibUtil.java:1–40`
- 版本/relocation：`build.gradle:182–206, 384–389`；`docs/standards/asset-container.md`；`docs/standards/model-schema/proto/expression/program.proto`

### 8.2 Toolbox 源码 `recon/toolbox/`
- Java 导出：`vibeview-core/src/main/java/vibeview/core/ModelExport.java:39–69, 105–132, 146–157, 159–180`
- 服务端点：`vibeview-core/src/main/java/vibeview/core/PreviewServer.java:133–150, 186–202`
- Web 导出：`vibeview-web/src/packed/produce.ts:16–29`；`vibeview-web/src/packed/mxcWriter.ts:45–113`；`vibeview-web/src/packed/compile.ts:20–52`
- 许可声明：`README.md:100`

### 8.3 参考文章（URL）
- 《Lifting the Yes Steve Model 3.0 MXC Format》，cubk's homepage，2026-12-07：https://cubk.cn/articles/lifting-ysm-mxc-format
  - 要点：mxc 无加密、几何预烘焙、Molang→Semaweave 字节码（原文不存）、贴图 WebP/AVIF、音频 48 kHz Opus；字节码 opcode 表与名称归一化/大小写丢失；反编译仅得语义等价 Molang。

### 8.4 本地产物
- 报告：`./route-1-pre-intercept.md`
- **无头成功驱动与产物（本 VM 实测编译通过）**：
  - 驱动：`work/driver/src/MxcCompile.java`；MC 桩：`work/driver/src/net/minecraft/util/StringUtil.java`
  - 依赖：`work/libs/`（gson、fastutil 8.5.9、commons-lang3 3.12.0、netty-buffer/common 4.1.82.Final、annotations 23.0.0、commons-io 2.11.0、guava 31.1-jre、night-config core 3.6.4、slf4j-api 2.0.1、jna 5.12.1、log4j-api/core 2.19.0、joml 1.10.5、fmlcore 1.20.1-47.4.3、plexus-utils 3.3.0、maven-artifact）
  - native：`work/native/META-INF/native/libysm.so`（从 mod jar 解出）
  - 产出：`samples/mxc/`（default、wine_fox 01/07/22 共 4 个 `.mxc` + `SHA256SUMS`）
- 早期探针中间产物（依赖未补齐阶段，供追溯）：`./route-1-artifacts/`
  - `sample-source/`：解出的内置源模型样本（目录结构保留）
  - `headless/Probe.java`、`headless/Probe.class`：无头反射探针
  - `headless/bare-run.log`、`headless/probe-run.log`：依赖未补齐时的逐级缺失记录
  - `headless/deps-manifest.txt`：初版依赖与缺失项清单
  - `headless/jar-extracted/`：mod jar 解压副本
  - `headless/libs/`：初版 Maven 补齐依赖
