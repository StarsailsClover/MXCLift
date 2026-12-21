# YSM 3.0 `.mxc` 进游戏前置 —— DirectContainerAdmission 的 embedded preview 检查

> 生成时间：2026-12-21（Asia/Shanghai）
> 工作目录：`/home/user/Doubao/chats/38460589109225474`
> 对应机器可读数据：`work/cases/cases_report.json` → `cases.preview_case`；脚本：`work/cases/verify_cases.py`（`verify_preview`）。

## 1. 结论速览

| 指标 | 结果 |
|---|---|
| 阻塞现象 | 4 个真实 `.mxc` 放入 `ysm/model/` 被 YSM Catalog Scan 以 `java.io.IOException: Direct model container has no embedded preview` 拒收 |
| 根因 | `DirectContainerAdmission.requireEmbeddedPreview` 要求 `manifest.info.thumbnail_source != PREVIEW_SOURCE_UNSPECIFIED`，且 chunk 表存在 `thumb-button`；内置源模型 `ysm.json` 的 `properties.thumbnail` 为空，编译链不写预览 |
| 修复 | 在 `work/cases/preview_case/ysm.json` 的 `properties` 增加 `"thumbnail": "avatar/gsl.png"`，其余源与默认模型一致 |
| 编译 | 官方 snapshot1（snap2 jar）无头链 `MxcCompile`，`diagnostics=0`，`ms=3327` |
| modelId | `hash:cbb73569f0e44fa5f0978273c3a2273b5e0faed0d2a7aafef7a235752e391634` |
| 产物 | `samples/mxc-cases/preview_case.mxc`，372,815 B，sha256 `e355bb976de3b1f556f0bbd368fe3fb6b7f53c370a00c03c7936c744151a3583` |
| 预览落盘 | `manifest.info.thumbnail_source=1`（`PREVIEW_SOURCE_RAW`）；新增 chunk `thumb-button`（AVIF，4668 B，decode_size=8388736） |
| 本地 admission 探针 | 旧 `physics_case.mxc` 被拒（no embedded preview）；`preview_case.mxc` **ADMITTED**（见日志 `work/cases/logs/preview_admission_probe.log`） |
| Windows 实机 · Catalog | 放入 `ysm-trace-1201\ysm\model\preview_case.mxc` 启动 MC 1.20.1 + Forge 47.3.0 + YSM snap2：`YSM Catalog Scan 1` 仅对旧 4 个样本报 `no embedded preview`，**无 `preview_case.mxc` 错误**；`catalog.sqlite` 的 `sources` 出现 `models/preview_case.mxc`（model `hash:cbb735...`）与 `directories` 的内联条目（见日志 `work/cases/logs/preview_windows_catalog.log`） |
| Windows 实机 · 选择 | Alt+Y 进入 `PlayerModelScreen`，搜索 `preview` 仅剩一张卡片；Shift tooltip 显示 `File: local:preview_case.mxc`、`Hash: hash:cbb735...1634`；左键点击后 `PlayerModelScreen.selectModel=1`、`ClientSelectionOwner.selectModel=1`、`begin=1`、`CurrentSelection.<init>=2` |
| Windows 实机 · 渲染链 | 点击后 10 秒内 `YSM Local Player Resource Worker` 加载 448 个类（含 17 个 `generated/v5/*` AOT 类）；约 45 分钟后 `CustomPlayerRenderer.renderReplacement=80100`、`AnimatableEntity.updatePose=80100`、`EntityExpressionRuntime.animationPassProjected=231912`；jstack 采到 Render thread 执行 `renderReplacement -> updatePose -> tickAnimationNow -> animationPassProjected -> runBody -> AnimationProcessor.tickAnimation`（见 `work/cases/logs/preview_windows_render.log`） |
| 边界 | 最终窗口截图仍停留在 `PlayerModelScreen`（前台窗口被宿主终端占用，注入输入无法关闭界面）；`preview_case` 只比默认模型多 `thumbnail`，外观与 `Default` 相同，无法仅凭截图区分，因此渲染验证以 BCDebug 计数、AOT 日志与 jstack 堆栈为证据 |

## 2. 根因链路（源码 / snap2 jar 对照）

`DirectContainerAdmission.java`：

```java
public static void requireEmbeddedPreview(ModelContent content) throws IOException {
    Objects.requireNonNull(content, "content");
    var view = content.modelFile();
    if (view.getThumbnailPreviewSource() == PreviewSource.UNSPECIFIED) {
        throw new IOException("Direct model container has no embedded preview");
    }
    var chunk = view.getFileView().getAssetView().getChunkInfo(ModelFileConstant.THUMB_BUTTON_CHUNK_NAME);
    if (chunk == null) {
        throw new IOException("Direct model container preview is unavailable");
    }
}
```

- `ModelFileConstant.THUMB_BUTTON_CHUNK_NAME = "thumb-button"`。
- `PreviewSource`（`manifest/info/info.proto`）：0 `PREVIEW_SOURCE_UNSPECIFIED`、1 `PREVIEW_SOURCE_RAW`、2 `PREVIEW_SOURCE_GENERATED`。
- `RawModelAssembler.writeContainerImages`：只有 `properties.thumbnail` 非空时读取图片，调用 `writer.setThumbnail(img)`，并设置 `manifest.info.thumbnail_source = PREVIEW_SOURCE_RAW`。
- 默认模型（以及 4 个此前测试的真 `.mxc`）的 `ysm.json` 没有 `properties.thumbnail`，因此 `manifest.info.thumbnail_source` 为 null/0，且没有 `thumb-button` chunk → 目录扫描阶段被 `DirectContainerAdmission` 拒收，与模型有效载荷本身无关。

## 3. 修复与验证

### 3.1 源改动

`work/cases/preview_case/ysm.json` 的 `properties` 增加：

```json
"thumbnail": "avatar/gsl.png"
```

（`avatar/gsl.png` 为默认模型自带作者头像资源；`RawModelAssembler.readImage` 会通过 `RawImageCompressor.MODEL_THUMBNAIL` 转成 AVIF 存入 `thumb-button` chunk。）

### 3.2 编译

```bash
CP="work/driver/out:samples/ysm-3.0-snap2-forge+mc1.20.1.jar:$(ls work/libs/*.jar | tr '\n' ':')"
tools/jdk-21.0.13.1+2/bin/java -cp "$CP" MxcCompile \
  work/cases/preview_case work/mxc-cases-tmp/preview_case work/native/META-INF/native/libysm.so \
  > work/cases/logs/preview_case.log 2>&1
```

结果：`diagnostics=0`、`ms=3327`、368 个资源打包为 372,815 B；staged 文件名 `37133037825ede3a027105a266ff9b171785316bd44cd25831431e1af178b293.mxc`（与 `preview_case.mxc` 逐字节一致）。

### 3.3 `.mxc` 解码

- 容器 `verification.ok=true`，chunk 数 29（较默认 28 多 1）。
- `manifest.info.thumbnail_source = 1`，`icon_source = null`。
- chunk 列表在 `manifest` 之后多出 `thumb-button`：`enc=AVIF size=4668 decode=8388736 flags=0`，内容 hash `cc91e03c60338a076acb7692c7883d3ed6e4f839802b4e8704e5d5dc8b811794`。
- player ModelData 保持不变：`geo_models=[main, arm]`，12 个动画文件，physics map 空。

### 3.4 本地 `DirectContainerAdmission` 探针

因为 snap2 jar 的 `DirectContainerAdmission.open` 4 参重载需要 `DirectContainerIndex`，探针直接调用等价的 `ManagedContainer.openDirect(path, location)` + `DirectContainerAdmission.requireEmbeddedPreview(content)`（均来自 snap2 jar）：

```java
var location = CatalogLocation.parse("local:test");
var content = ManagedContainer.openDirect(Path.of(args[0]), location);
DirectContainerAdmission.requireEmbeddedPreview(content);
```

对照结果（日志 `work/cases/logs/preview_admission_probe.log`）：

| 文件 | 结果 |
|---|---|
| `samples/mxc-cases/physics_case.mxc`（无 thumbnail） | `REJECTED ... java.io.IOException: Direct model container has no embedded preview` |
| `samples/mxc-cases/preview_case.mxc`（有 thumbnail） | **`ADMITTED`** |

## 4. Windows 实机验证（2026-12-21）

### 4.1 Catalog Scan：接收并索引

把 `samples/mxc-cases/preview_case.mxc` 复制到 Windows 实例 `ysm-trace-1201\ysm\model\preview_case.mxc`（同目录保留旧 4 个无 preview 样本作对照），以 MCDebugLauncher v26.3.0-alpha.2 启动 Minecraft 1.20.1 + Forge 47.3.0 + `ysm-3.0-snap2-forge+mc1.20.1.jar` + BCDebugJavaAgent v26.1。启动期 `YSM Catalog Scan 1` 结果：

- `launch_detached.log` 中 `Model source failed` 仍只有旧 4 条：`wine_fox_07_jk.mxc`、`wine_fox_01_taisho_maid.mxc`、`default.mxc`、`wine_fox_22_elf.mxc`，原因均为 `Direct model container has no embedded preview`；
- 全日志没有 `preview_case.mxc` 相关错误，`YSM Catalog Scan 1` 完成并进入 `YSM Catalog Reload 1`；
- 复制扫描后的 `ysm\cache\f\catalog.sqlite` 查询：`sources` 共 28 条 = 27 个 `builtin/%` + 1 条 `models/preview_case.mxc`（model `hash:cbb73569f0e44fa5f0978273c3a2273b5e0faed0d2a7aafef7a235752e391634`，container `676ae49acbdc41bc762a2570e68cf6de76c7cd16c285bd1d014aa48feb550e4f`，`file_id=NULL` 属 direct-container 源）；旧 4 个被拒样本在 `sources` 中无记录；
- `directories` 出现 `direct-inline-2/676ae49acbdc41bc762a2570e68cf6de76c7cd16c285bd1d014aa48feb550e4f`，7,131 B，sha256 `b566bc704b66d37aa09317625ae440facd1919fd82f5f07cba0aea63b6767912`，内容含 `YSGP2` 头、`thumbnail_source=1` 的 manifest 与 `thumb-button` AVIF chunk。

证据日志：`work/cases/logs/preview_windows_catalog.log`。

### 4.2 游戏内选择：卡片身份与选择提交

同一实例进入单人存档 `New World` 后，用 Alt+Y 打开 `PlayerModelScreen`：

- 搜索框输入 `preview` 后仅剩一张粉发女仆缩略图卡片（其余目录卡片被过滤掉）；
- 按住 Shift 悬停该卡片，tooltip 显示 `File: local:preview_case.mxc` 与 `Hash: hash:cbb73569f0e44fa5f0978273c3a2273b5e0faed0d2a7aafef7a235752e391634`，与样本 `modelId` 一致；卡片显示名 `Default` 是因为 `config\ysm-client.toml` 中 `ShowModelIdFirst=false` 且模型 metadata 名称为 `Default`，并非选中了内置默认模型；
![preview_case 卡片的 Shift tooltip：File 与 Hash 已与样本身份对上](../../screenshots/runtime/preview_case_shift_tooltip.png)

- 左键点击卡片（本地时间 19:12:05，UTC+8）。点击后的 BCDebug 方法计数（`bcdebug-method-stats.json`，19:57:43 导出）显示：
  - `PlayerModelScreen.selectModel` entry=1、`PlayerModelScreen.m_6375_`（mouseClicked）=5；
  - `ClientSelectionOwner.selectModel` entry=1、`begin` entry=1、`advance` entry=6；
  - `ClientSelectionOwner$CurrentSelection.<init>` entry=2。源码中 `new CurrentSelection` 仅出现在 `ClientSelectionOwner` 的 textureOnly 分支与常规提交分支两处，因此 2 次构造对应“初始默认选择 + 点击 preview_case 后的第二次提交”；
  - `AnimatableEntity.selectModel`=7、`finishModelSelection`=7、`acceptInstallation`=5、`installedForSelection`=61542、`hasInstalledModel`=1629210——说明选择操作已进入实体安装/判定路径，未出现 `Selection installation timed out` 或安装失败日志。

### 4.3 资源安装与实际渲染链：AOT 日志 + 计数器 + 堆栈

- **AOT 编译触发**：点击后 `launch_detached.log` 在 `11:12:05–11:12:15`（UTC，即 19:12:05–19:12:15 UTC+8）的 10 秒窗口内出现 448 条来自线程 `YSM Local Player Resource Worker` 的 `Class loaded` 记录，其中 17 条属于 `com/elfmcys/ysm/internal/expression/semaweave/generated/v5/`（如 `gff278c623feec5d7e75e7c46.E0`–`E2`、`g3d46cd0dd86990df955a6144.Root$R/$S`）。这说明该模型的表达式已经过 Semaweave/Janino AOT 编译并加载到运行时。
- **持续渲染计数**：约 45 分钟后的 19:57:43 导出（进程存活、世界未退出）显示 `CustomPlayerRenderer.renderReplacement` entry=80100、`AnimatableEntity.updatePose`=80100、`AnimatableEntity.tickAnimationNow`=235099、`EntityExpressionRuntime.animationPassProjected`=231912、`runBody`=231912；`PlayerModelScreen.m_88315_`（界面 render）与 `renderReferenceEntity` 均为 36445。期间除启动阶段旧 4 个对照模型的 Catalog 拒收外，日志没有新增 ERROR/WARN，更没有模型安装/渲染异常。
- **Render thread 现场堆栈**：20:09 左右对 PID 33400 循环 jstack 采样，第 13 次命中实际玩家渲染链（以下为调用链自底向上摘录）：

```text
CustomPlayerRenderer.renderReplacement(CustomPlayerRenderer.java:61)
  -> AnimatableEntity.update
  -> AnimatableEntity.updatePose(AnimatableEntity.java:546)
  -> AnimatableEntity.tickAnimation(AnimatableEntity.java:743)
  -> AnimatableEntity.tickAnimationNow(AnimatableEntity.java:810)
  -> EntityExpressionRuntime.animationPassProjected(EntityExpressionRuntime.java:363)
  -> EntityExpressionRuntime.runBody(EntityExpressionRuntime.java:826)
  -> DeclarationComponentScope.evaluate
  -> AnimatableEntity.lambda$tickAnimationNow$8
  -> AnimationProcessor.tickAnimation
  -> HybridAnimationController.visitBoneAnimationQueues
  -> CodedAnimationController.SingleBoneAnimationQueue.pollRotationPoint
  -> TransitionKeyFrame.getLerpPoint
```

这说明实际游戏玩家渲染器正在对已安装模型执行 AOT 动画求值及骨骼动画采样，而不是只停留在 Catalog 索引或静态资源加载阶段。

### 4.4 边界与限制

![最终窗口画面仍停留在 PlayerModelScreen（搜索框 preview_、单张卡片、普通 tooltip）](../../screenshots/runtime/preview_case_selected_gui.png)

- 由于 Windows 前台窗口被宿主终端进程占用，重连后鼠标/键盘注入和 `WM_KEYDOWN`/`WM_CHAR` 消息均未能关闭 `PlayerModelScreen`；最终窗口截图仍停留在模型选择界面（搜索框 `preview_`、单张卡片、普通 tooltip），没有拍到世界内画面。
- `preview_case` 复用默认模型的全部资源，仅新增 `properties.thumbnail`，因此其渲染外观与 `Default` 完全一致，无法单凭截图判别；上述选择方法计数、AOT 类加载、`renderReplacement`/`animationPassProjected` 计数与 Render thread 堆栈共同构成“已选中并进入实际渲染链”的运行时证据。
- 验证结束后已用 `CloseMainWindow` 优雅关闭测试实例 PID 33400，存档与 BCDebug 导出均正常落盘（`Stopping!` → 保存维度 → `BCDebug-Shutdown`）。

## 5. 产物与日志路径

- 源用例：`./work/cases/preview_case/`
- 产物：`./samples/mxc-cases/preview_case.mxc`
- 编译日志：`./work/cases/logs/preview_case.log`
- admission 探针日志：`./work/cases/logs/preview_admission_probe.log`
- Windows 实机 catalog scan 证据：`./work/cases/logs/preview_windows_catalog.log`
- Windows 实机选择/渲染链证据（BCDebug 计数、AOT 类加载、Render thread 堆栈、干净退出摘录）：`work/cases/logs/preview_windows_render.log`
- 实机截图：`screenshots/runtime/preview_case_shift_tooltip.png`（Shift tooltip 显示 File/Hash）、`screenshots/runtime/preview_case_selected_gui.png`（点击后最终界面）
- 中间 staged 文件：`./work/mxc-cases-tmp/preview_case/37133037825ede3a027105a266ff9b171785316bd44cd25831431e1af178b293.mxc`