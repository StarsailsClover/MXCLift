# YSM 3.0 `.mxc` 可逆还原与重打包闭环 —— roundtrip_case

> 生成时间：2026-12-21（Asia/Shanghai）
> 工作目录：`/home/user/Doubao/chats/38460589109225474`
> 对应机器可读数据：`work/cases/cases_report.json` → `cases.roundtrip_case`；脚本：`work/cases/verify_cases.py`（`verify_roundtrip`）、`work/cases/prepare_roundtrip.py`。

## 1. 结论速览

| 指标 | 结果 |
|---|---|
| 目标 | 从真实 `.mxc` 出发：YSMParser 0.4.1 还原为 YSM/Blockbench 源工程 → 做可视觉区分的改色与自定义缩略图 → 官方无头 `MxcCompile` 重打包 → Windows 实机验证 Catalog 接收、游戏内选择与真实世界渲染截图 |
| 还原工具 | YSMParser 0.4.1（OpenYSM/YSMParser），format=`blockbench`，输入 `samples/mxc/default.mxc`（v4，359 KB，0.39s），输出 44 个文件：models 9 / animations 15 / textures 11 / avatar 6 / lang 2 |
| 还原容器 | `0.1.2-unstable`，schema `mixel/character`，28 chunks（日志 `work/cases/logs/roundtrip_prepare.log`） |
| 源工程修改 | `textures/default.png`、`textures/blue.png` 全不透明像素映射为亮 lime 绿色渐变（保留 alpha）；新增自定义 256×256 缩略图 `avatar/roundtrip.png`；`ysm.json` 写入 `metadata.name="RoundtripCase"`、`metadata.tips="YSMParser 0.4.1 restored project, recolored and repacked via MxcCompile"`、`properties.thumbnail="avatar/roundtrip.png"` |
| 编译 | 官方 snap2 无头链 `MxcCompile`，`diagnostics=0`，`ms=3371`；staged 文件 `56f84e55...b80b3d.mxc` 与产物逐字节一致 |
| modelId | `hash:35157880f5c9b7b76cdcc64dbba6a23733fd53a567e9c1fef2bbdeff92f01baf` |
| 产物 | `samples/mxc-cases/roundtrip_case.mxc`，387,665 B，sha256 `c965ba090992d5197d76bbbc2162ed62a5c7110b2629d661355ba771e7e11471`（`.mxc` 二进制按 `.gitignore` 不入库） |
| 容器解码 | `verification.ok=true`，29 chunks；`manifest.info.thumbnail_source=1`，`icon_source=null`；`thumb-button` 为 AVIF，17,325 B，`decode_size=10,223,772`，hash `36886bcf...`；`manifest.info.metadata.name=RoundtripCase`；player blob id=3，`geo_models=[main, arm]`，12 个动画文件，physics map 空 |
| 本地 admission 探针 | `roundtrip_case.mxc` **ADMITTED**；`preview_case.mxc` **ADMITTED**；`default.mxc` **REJECTED**（`Direct model container has no embedded preview`）（日志 `work/cases/logs/roundtrip_admission_probe.log`） |
| Windows 实机 · Catalog | 复制到实例 `ysm-trace-1201\ysm\model\roundtrip_case.mxc`（387,665 B，sha256 与 VM 一致），启动 MC 1.20.1 + Forge 47.3.0 + YSM snap2：`catalog.sqlite` 的 `sources=29`、`directories=2`；`models/roundtrip_case.mxc` → model `hash:35157880...` → container `d8643618...`；`directories` 新增 `direct-inline-2/d8643618...`（blob 7,183 B，含 `YSGP2` 头、`RoundtripCase`、`thumb-button`）；`Model source failed` 仍只有旧 4 个无 preview 样本，`roundtrip_case` 无错误行 |
| Windows 实机 · 选择 | Alt+Y 打开 `PlayerModelScreen`，搜索 `roundtrip` 仅返回 1 张结果卡，缩略图为亮 lime 绿色头像；Shift tooltip 显示 `File: local:roundtrip_case.mxc` 与 `Hash: hash:35157880...f01baf`；左键点击后左侧预览变为亮 lime 绿色模型；BCDebug：`PlayerModelScreen.selectModel=1`、`ClientSelectionOwner.selectModel=1`、`begin=1`、`CurrentSelection.<init>=2`、`closePage=1` |
| Windows 实机 · 渲染链 | 选择窗口（13:26Z）新增 17 个唯一 `semaweave.generated.v5.*` AOT 类加载（root 组 `g9fa1f23142ffe726114b9cc1`、`g9ff919d023d8014c466b20a0`）；最终计数 `CustomPlayerRenderer.renderReplacement=18513`、`AnimatableEntity.updatePose=18513`、`EntityExpressionRuntime.animationPassProjected=53051`；jstack 同时捕获 Render thread（玩家渲染替换）与 YSM Worker（动画 AOT 执行）调用链 |
| Windows 实机 · 可区分外观 | Esc 回到世界后，左上角全身玩家模型与第一人称手臂/手部均为亮 lime 绿色，与 Default/preview_case 的粉发红衣外观明显可区分；暂停菜单中仍可见亮绿色模型；最终通过 `Save and Quit to Title` → `Quit Game` 正常退出（PID 37596，无强杀） |
| 界面显示名边界 | 搜索结果卡与普通 tooltip 的显示名/提示仍为 `Default` / `Default Model` 及原作者信息，不是 `RoundtripCase`；已查明还原工程的 `lang/en_us.json`、`lang/zh_cn.json` 中 `metadata.name`/`metadata.tips` 仍为 Default（UI 读取 lang 翻译覆盖了 `ysm.json` 的 metadata）。容器 manifest 的名称已是 `RoundtripCase`，样本身份以 Shift tooltip 的 `File` + `Hash` 及 Catalog 目录为准 |
| 与 preview_case 的差异 | `preview_case` 仅补 `properties.thumbnail` 且外观与 Default 完全相同，截图停在 `PlayerModelScreen`；`roundtrip_case` 覆盖了真实 `.mxc` 可逆还原、重着色、重打包、世界内可区分截图与实际动画 AOT 执行的完整闭环 |

## 2. YSMParser 0.4.1 还原与改色

<!-- Git   Hu b @ St a  r sa i   ls   C  l ov e   r -->

### 2.1 还原命令与输出

```bash
work/ysmp-build/YSMParser/YSMParser \
  -i work/ysmp-roundtrip-tmp/in \
  -o work/ysmp-roundtrip-tmp/out
```

输入为 `samples/mxc/default.mxc`（1 个文件，1 线程）。日志 `work/cases/logs/roundtrip_prepare.log` 记录：

```text
YSMParser 0.4.1
  Input     .../work/ysmp-roundtrip-tmp/in
  Output    .../work/ysmp-roundtrip-tmp/out
  Format    blockbench
  Files     1  (1 thread)
  ok    default.mxc   v4     359 KB    0.39s
        parse 0.16s | export 0.21s | container 0.1.2-unstable, schema mixel/character, 28 chunks
        44 files: models 9, animations 15, textures 11, avatar 6, lang 2
  Success   1
  Failed    0
```

输出工程递归复制到 `work/cases/roundtrip_case/`（44 个文件），随后由 `work/cases/prepare_roundtrip.py` 执行改色、缩略图与 `ysm.json` 修改。

### 2.2 可视觉区分修改

- **重着色**：`textures/default.png` 与 `textures/blue.png` 的每个不透明像素按原亮度映射到亮 lime 绿色渐变（`R=20..90`、`G=90..255`、`B=10..55`，alpha 保留）；透明像素保持 `(0,0,0,0)`。这样既保留原贴图的明暗细节/遮罩关系，又让模型整体呈现 unmistakable 的亮绿色。
- **自定义缩略图**：`avatar/roundtrip.png` 为脚本生成的 256×256 RGBA 图像：深绿底、亮绿色斜纹、亮绿色描边，中央写 `ROUNDTRIP` 与 `YSMParser -> mxc`。
- **ysm.json 元数据**：

```json
{
  "metadata": {
    "name": "RoundtripCase",
    "tips": "YSMParser 0.4.1 restored project, recolored and repacked via MxcCompile"
  },
  "properties": {
    "thumbnail": "avatar/roundtrip.png"
  }
}
```

（以上为相关字段摘录，实际文件还保留 YSMParser 还原出的其余配置。）

### 2.3 显示名边界：lang 翻译覆盖 metadata

实机卡片与 tooltip 显示 `Default` / `Default Model` 而非 `RoundtripCase`。检查还原工程的翻译表确认原因：

- `work/cases/roundtrip_case/lang/en_us.json` 保留 `"metadata.name": "Default"`、`"metadata.tips": "Default Model"`；
- `work/cases/roundtrip_case/lang/zh_cn.json` 保留 `"metadata.name": "默认模型"`、`"metadata.tips": "默认模型"`；
- YSM 模型界面的显示名/提示文本优先读取 lang 翻译键，因此界面文本与这些值一致；`ysm.json` 与最终容器 manifest 的 `metadata.name` 已是 `RoundtripCase`（Catalog 目录 blob 头可直接看到 `YSGP2 ... RoundtripCase`）。

为保持已经完成 Windows 实机验证的样本哈希和证据链不变，本轮**没有**修改 lang 文件，也没有重新编译。`prepare_roundtrip.py` 已补注释说明这一行为。若后续要让界面直接显示新名字，可同步修改 `lang/en_us.json` 与 `lang/zh_cn.json` 的 `metadata.name`/`metadata.tips` 后重新编译，但需要重跑实机证据并更新样本哈希。

<!-- G i   t H u b@S  t ar s  a i  l sCl   o   v  e  r -->

## 3. MxcCompile 重打包与容器解码

### 3.1 编译

复用 snap2 官方无头编译链（与 `preview_case` 相同的类路径/命令）：

```bash
CP="work/driver/out:samples/ysm-3.0-snap2-forge+mc1.20.1.jar:$(ls work/libs/*.jar | tr '\n' ':')"
tools/jdk-21.0.13.1+2/bin/java -cp "$CP" MxcCompile \
  work/cases/roundtrip_case work/mxc-cases-tmp/roundtrip_case work/native/META-INF/native/libysm.so \
  > work/cases/logs/roundtrip_case.log 2>&1
```

日志 `work/cases/logs/roundtrip_case.log` 结果：

```text
modelId=hash:35157880f5c9b7b76cdcc64dbba6a23733fd53a567e9c1fef2bbdeff92f01baf
staged=.../work/mxc-cases-tmp/roundtrip_case/56f84e55ccc37a494375d20d6cd434898889ead25f8672f9724b214741b80b3d.mxc
diagnostics=0
ms=3371
```

staged 文件复制为 `samples/mxc-cases/roundtrip_case.mxc`，387,665 B，sha256 `c965ba090992d5197d76bbbc2162ed62a5c7110b2629d661355ba771e7e11471`。

### 3.2 独立 Python 解码校验

使用 `work/mxc_tool.py` 对最终 `.mxc` 独立解析（不依赖 Java）：

- 容器 `verification.ok=true`，chunk 数 **29**（比默认 28 多 `thumb-button`）；
- `manifest.info.thumbnail_source=1`（RAW），`icon_source=null`；
- `manifest.info.metadata.name=RoundtripCase`，`tip` 为上述 tips 字符串；
- `thumb-button`：encoding `AVIF`，size 17,325 B，decode_size 10,223,772，flags 0，hash `36886bcf4e73c3efba63eb2754ca4e06fdf9a5fed24f5a4334c4305af5cdb05c`；
- player render target 使用 blob id 3，blob sha256 `d7c432268acd5338673964cc25d9152a79465ff9311e680abf77fa747eef0d45`；`geo_models=[main, arm]`，12 个动画文件，physics map 空（与还原输入一致，无额外载荷变化）。

### 3.3 本地 `DirectContainerAdmission` 探针

与 `preview_case` 相同的 snap2 探针（`ManagedContainer.openDirect` + `DirectContainerAdmission.requireEmbeddedPreview`），日志 `work/cases/logs/roundtrip_admission_probe.log`：

| 文件 | 结果 |
|---|---|
| `samples/mxc-cases/roundtrip_case.mxc` | **`ADMITTED`** |
| `samples/mxc-cases/preview_case.mxc`（对照） | **`ADMITTED`** |
| `samples/mxc/default.mxc`（对照） | `REJECTED ... java.io.IOException: Direct model container has no embedded preview` |

## 4. Windows 实机验证（2026-12-21，PID 37596）

环境：Windows / Minecraft Forge 1.20.1 / YSM `ysm-3.0-snap2-forge+mc1.20.1.jar` / BCDebugJavaAgent；实例 `C:\Users\Sails\AppData\Roaming\mdl\instances\ysm-trace-1201`；启动命令：

```powershell
mdl launch ysm-trace-1201 --detach --no-queue --username Player --width 1280 --height 720 --no-idle-timeout --format json
```

（另一实例 `aprism-v2610-forge-live` 的 MDL 进程 PID 35368 当时占用队列，因此使用 `--no-queue` 绕过，未干扰该实例与 GradleDaemon PID 25892。）

### 4.1 文件下发与 Catalog Scan

- VM → CDN（FileBatchUpload）→ Windows 下载到 `C:\Users\Sails\Doubao\chats\2026-12-21\new-chat-53\roundtrip_case.mxc`，随后复制到实例 `ysm\model\roundtrip_case.mxc`；Windows 端文件 387,665 B，sha256 `c965ba090992d5197d76bbbc2162ed62a5c7110b2629d661355ba771e7e11471`，与 VM 一致。
- 启动后 `ysm\cache\f\catalog.sqlite`（进程退出后读取）：
  - `sources` 总数 **29**，`directories` 总数 **2**；
  - `models/preview_case.mxc` → model `hash:cbb735...1634`，container `676ae49a...50e4f`（保留此前样本）；
  - `models/roundtrip_case.mxc` → model `hash:35157880f5c9b7b76cdcc64dbba6a23733fd53a567e9c1fef2bbdeff92f01baf`，container `d8643618c0b2251ef61b5205c84c3f18fd9e2f7d8285a8c4f6a9b6c0fae84686`；
  - `directories` 新增 `direct-inline-2/d8643618c0b2251ef61b5205c84c3f18fd9e2f7d8285a8c4f6a9b6c0fae84686`，blob **7,183 B**，sha256 `2a7bf431e14b7d8692471ec2c2f1e85d299fcbf05bc76aaeaaa9aa33535b51d6`；内容头为 `YSGP2\n\nRoundtripCase...`，含 `contains_RoundtripCase=True`、`contains_thumb-button=True`。
- `latest.log` 与 `launch_detached.log` 中 `Model source failed` 仍为旧 4 个无 preview 样本（`default.mxc`、`wine_fox_01_taisho_maid.mxc`、`wine_fox_07_jk.mxc`、`wine_fox_22_elf.mxc`），两次扫描共 8 行，原因均为 `DirectContainerAdmission.requireEmbeddedPreview: Direct model container has no embedded preview`；日志中包含 `roundtrip` 的错误行数为 0，说明 `roundtrip_case.mxc` 通过 DirectContainerAdmission 并被 Catalog 收录。

证据汇总日志：`work/cases/logs/roundtrip_windows_catalog.log`。

<!-- G  i  t H  u   b   @   S t a   r   sail   s  Clo   v e   r -->

### 4.2 游戏内选择：卡片、身份与提交

- 进入单人存档 `New World` 后，21:24:34 按 Alt+Y 打开 `PlayerModelScreen`。
- 21:24:57 搜索框输入 `roundtrip`，仅返回 **1 张**结果卡；卡片缩略图已是亮 lime 绿色玩家头像（`screenshots/runtime/roundtrip_case_search.png`）。
- 21:25:51 按住 Shift 悬停结果卡，tooltip 显示（`screenshots/runtime/roundtrip_case_shift_tooltip.png`）：

```text
File: local:roundtrip_case.mxc
Hash: hash:35157880f5c9b7b76cdcc64dbba6a23733fd53a567e9c1fef2bbdeff92f01baf
```

与 VM 侧 MxcCompile 的 `modelId`、admission 记录及 Catalog 的 model 一致。

- 普通 tooltip 卡片标题仍显示 `Default` / `Default Model` 及原作者信息；原因已在 §2.3 查明为还原工程 `lang/*.json` 翻译覆盖，不是选错模型。
- 21:26:23 左键点击结果卡；21:26:45 左侧预览变为亮 lime 绿色模型（`screenshots/runtime/roundtrip_case_selected_gui.png`）。
- 选择相关 BCDebug 方法计数（`bcdebug-output/bcdebug-method-stats.json`，最终 POST `/export` 后读取）：
  - `PlayerModelScreen.selectModel = 1`
  - `ClientSelectionOwner.selectModel = 1`
  - `ClientSelectionOwner.begin = 1`
  - `ClientSelectionOwner$CurrentSelection.<init> = 2`（初始会话 + 本轮新选择）
  - `PlayerModelScreen.closePage = 1`
- 可见现象与 `selected_gui` 截图：左侧模型预览与搜索卡片缩略图均为亮 lime 绿，说明自定义缩略图与改色源资源都已进入 GUI 预览。

### 4.3 真实渲染链：AOT 类加载 + 方法计数 + jstack + 世界内截图

- **进入世界**：21:27:08 按 Esc 关闭 `PlayerModelScreen` 回到世界，左上角全身玩家模型与第一人称手臂/手部均立即显示为亮 lime 绿色（`screenshots/runtime/roundtrip_case_world.png`，783,638 B，sha256 `8b04be66a619440d834c03033f558b95d2217b66391a7c8dd57b4ecb1f9d0496`），与 Default/preview_case 的粉发红衣外观明显不同。
- **持续显示与优雅退出**：21:34:36 暂停菜单中仍可见亮绿色左上角模型；21:35:01 点击 `Save and Quit to Title` 保存回主菜单，随后点击 `Quit Game` 正常退出，PID 37596 进程退出，无强杀。
- **AOT 生成类加载**（`bcdebug-output/bcdebug-logs.jsonl`）：
  - 选择窗口 `2026-12-21T13:26Z`（本地 21:26）新增 **17 个唯一** `com.elfmcys.ysm.internal.expression.semaweave.generated.v5.*` 类加载，root 组为 `g9fa1f23142ffe726114b9cc1` 与 `g9ff919d023d8014c466b20a0`；
  - 全会话（PID 37596）`semaweave.generated` 类加载按分钟分布：`13:17=45`、`13:18=17`、`13:24=17`、`13:26=17`（共 96 行）；
  - 日志级别统计：`INFO=2709`、`WARN=3`（启动期 BC agent 映射/HTTP 警告）、`ERROR=0`。
- **方法计数**（`bcdebug-output/bcdebug-method-stats.json`，最终 POST `/export` 后读取）：
  - `CustomPlayerRenderer.renderReplacement = 18513`
  - `AnimatableEntity.updatePose = 18513`
  - `EntityExpressionRuntime.animationPassProjected = 53051`
  - 上述三者在世界内持续增长，且 `renderReplacement` 与 `updatePose` 次数一致，说明玩家替换渲染与姿态更新链持续执行。
- **Render thread jstack**（`rt_jstack_scan_14.txt`，世界内亮绿色模型显示期间采样）：

```text
"Render thread" #1
  at com.elfmcys.ysm.client.renderer.CustomPlayerRenderer.renderReplacement(CustomPlayerRenderer.java:62)
  at com.elfmcys.ysm.client.event.ReplacePlayerRenderEvent.lambda$onRender$1(ReplacePlayerRenderEvent.java:46)
  at com.elfmcys.ysm.client.event.ReplacePlayerRenderEvent.onRender(ReplacePlayerRenderEvent.java:36)
  at net.minecraft.client.renderer.entity.player.PlayerRenderer.m_7392_(PlayerRenderer.java:62)
```

同时可见 `CustomPlayerRenderer.renderReplacement -> AnimatableEntity.consumePrepared -> AnimatableEntity.inDrawBorrow -> ... -> getInstalledModelId -> ClientModelService.displayPath -> ClientCatalogProjection.displayPath -> PublishedModelId$Model.hash`。

- **YSM Worker jstack**（`rt_jstack5.txt`，世界内动画执行期间采样）：

```text
"YSM Worker" #221
  at com.elfmcys.ysm.expression.aot.EntityExpressionRuntime.animationPassProjected(EntityExpressionRuntime.java:363)
  at com.elfmcys.ysm.client.entity.AnimatableEntity.tickAnimationNow(AnimatableEntity.java:810)
  at com.elfmcys.ysm.client.entity.AnimatableEntity.tickAnimation(AnimatableEntity.java:743)
  at com.elfmcys.ysm.client.entity.AnimatableEntity.computePose(AnimatableEntity.java:570)
  ... -> AnimationProcessor.tickAnimation -> ... -> generated.v5.g9ff919d023d8014c466b20a0.E4.executeFloat / Root.executeFloat
```

证据汇总日志：`work/cases/logs/roundtrip_windows_render.log`。

<!-- G i tH  ub @S   t a  r  s  ai ls Cl  ov e r -->

### 4.4 截图清单

| 截图 | 内容 | 字节数 | sha256 |
|---|---|---|---|
| `screenshots/runtime/roundtrip_case_search.png` | 搜索 `roundtrip` 后唯一结果卡，缩略图为亮绿色玩家头像 | 70,070 | `8b963b081252b8ca085db932bdab99000e8430dd55e6817c2d971a1aadf00384` |
| `screenshots/runtime/roundtrip_case_shift_tooltip.png` | Shift tooltip 显示 `File: local:roundtrip_case.mxc` 与完整 Hash | 94,735 | `10e5376b9130e557bbdb5b05aa68cdf9adf2fcc46b0d9ae1b9078dda56e7d3ef` |
| `screenshots/runtime/roundtrip_case_selected_gui.png` | 点击后 `PlayerModelScreen` 左侧预览为亮 lime 绿色模型 | 85,647 | `ef5e8c4026ed9c8dabdcf7b60f11a9d02c1237551a4eeaeaf513d761b8c19147` |
| `screenshots/runtime/roundtrip_case_world.png` | 世界内实机画面：左上角全身模型与第一人称手臂均为亮 lime 绿色 | 783,638 | `8b04be66a619440d834c03033f558b95d2217b66391a7c8dd57b4ecb1f9d0496` |

![roundtrip_case 搜索卡片：亮绿色缩略图](../../screenshots/runtime/roundtrip_case_search.png)

![roundtrip_case Shift tooltip：File 与 Hash 对上样本身份](../../screenshots/runtime/roundtrip_case_shift_tooltip.png)

![roundtrip_case 点击后左侧预览为亮 lime 绿色模型](../../screenshots/runtime/roundtrip_case_selected_gui.png)

![roundtrip_case 世界内实机画面：左上角全身模型与第一人称手臂均为亮绿色](../../screenshots/runtime/roundtrip_case_world.png)

## 5. 边界与说明

- **界面显示名**：卡片与 tooltip 标题仍为 `Default` / `Default Model` / 原作者信息，原因是还原工程 `lang/en_us.json`、`lang/zh_cn.json` 的 `metadata.name`/`metadata.tips` 保留默认翻译并覆盖 `ysm.json` 的 metadata；`ysm.json` 与容器 manifest 中的 `metadata.name` 为 `RoundtripCase`。身份由 Shift tooltip 的 `File`/`Hash`、Catalog 的 `source`/model/container 以及目录 blob 头 `YSGP2 ... RoundtripCase` 共同锚定。本轮为保持实测样本哈希不变未修改 lang；若修改 lang 后重编译可让显示名生效，但需重跑实机证据。
- **physics map 空**：还原工程本身 physics 为空（YSMParser 导出的 `mixel/character` 无 physics 数据），本轮未额外构造 physics；已由 `physics_case` / `physics_case_snap4` 覆盖。
- **四张截图来源**：均为本轮 PID 37596 会话的实机窗口截图（Windows `PrintWindow(h, hdc, 2)`，1298×767，含窗口边框）；与早期 `preview_case` 截图分属不同批次，不混用。
- **可区分性**：`roundtrip_case` 的亮 lime 绿色在搜索缩略图、左侧 GUI 预览、世界内左上角 HUD 模型与第一人称手臂四个阶段均可见；与 `Default`/`preview_case` 的原始粉发红衣外观可明显区分。
- **实机环境边界**：仅使用 `ysm-trace-1201` 实例；另一实例 `aprism-v2610-forge-live`（MDL PID 35368）与 GradleDaemon PID 25892 未受影响；游戏进程 PID 37596 通过游戏内菜单正常退出。
- **`.mxc` 不入库**：仓库 `.gitignore` 含 `samples/**/*.mxc`，样本二进制不提交；通过 `samples/MANIFEST.md`、`samples/SHA256SUMS` 记录大小、hash、modelId、containerId 与复现步骤；截图与证据日志入库。

## 6. 产物与日志路径

- 准备脚本：`./work/cases/prepare_roundtrip.py`
- 源用例：`./work/cases/roundtrip_case/`（44 个文件；工作区衍生文件，仅保留在 VM，不随仓库提交）
- 产物：`./samples/mxc-cases/roundtrip_case.mxc`（gitignored）
- 编译日志：`./work/cases/logs/roundtrip_case.log`
- YSMParser 还原日志：`./work/cases/logs/roundtrip_prepare.log`
- admission 探针日志：`./work/cases/logs/roundtrip_admission_probe.log`
- Windows 实机 Catalog 证据：`./work/cases/logs/roundtrip_windows_catalog.log`
- Windows 实机选择/渲染链证据：`./work/cases/logs/roundtrip_windows_render.log`
- 实机截图：`./screenshots/runtime/roundtrip_case_search.png`、`roundtrip_case_shift_tooltip.png`、`roundtrip_case_selected_gui.png`、`roundtrip_case_world.png`
- 中间 staged 文件：`./work/mxc-cases-tmp/roundtrip_case/56f84e55ccc37a494375d20d6cd434898889ead25f8672f9724b214741b80b3d.mxc`
- 机器可读校验：`./work/cases/verify_cases.py`（`verify_roundtrip`）→ `./work/cases/cases_report.json` → `cases.roundtrip_case`
