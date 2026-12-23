# YSM 3.0 `.mxc` 可逆还原与重打包闭环 —— roundtrip_case v2

> 生成时间：2026-12-23（Asia/Shanghai）
> 工作目录：`/home/user/Doubao/chats/38460589109225474`
> 对应机器可读数据：`work/cases/cases_report.json` → `cases.roundtrip_case`；脚本：`work/cases/verify_cases.py`（`verify_roundtrip`）、`work/cases/prepare_roundtrip.py`。

## 1. 结论速览

| 指标 | 结果 |
|---|---|
| 目标 | 从真实 `.mxc` 出发：YSMParser 0.4.1 还原为 YSM/Blockbench 源工程 → 亮 lime 改色 + 自定义缩略图 + lang 元数据重写 → 官方无头 `MxcCompile` 重打包 → Windows 实机验证 Catalog 接收、游戏内显示名/tooltip、选择与实际世界渲染 |
| 还原工具 | YSMParser 0.4.1（OpenYSM/YSMParser），format=`blockbench`，输入 `samples/mxc/default.mxc`（v4，359 KB，0.32s），输出 44 个文件：models 9 / animations 15 / textures 11 / avatar 6 / lang 2 |
| 还原容器 | `0.1.2-unstable`，schema `mixel/character`，28 chunks（日志 `work/cases/logs/roundtrip_prepare.log`） |
| 源工程修改（v2） | `textures/default.png`、`textures/blue.png` 全不透明像素映射为亮 lime 绿色渐变（保留 alpha）；新增 256×256 自定义缩略图 `avatar/roundtrip.png`；`ysm.json` 写入 `metadata.name="RoundtripCase"`、`metadata.tips="YSMParser 0.4.1 restored project, recolored and repacked via MxcCompile"`、`properties.thumbnail="avatar/roundtrip.png"`；同步重写 `lang/en_us.json` 与 `lang/zh_cn.json` 的 `metadata.name` / `metadata.tips` |
| 编译 | 官方 snap2 无头链 `MxcCompile`，`diagnostics=0`，`ms=2394`；staged 文件 `90dade87...c0d6cd03.mxc` 与产物逐字节一致 |
| modelId | `hash:061daba68f78b9eb302bacaef968300e16705fdf3be8bc0e717f13fe347bbc68` |
| 产物 | `samples/mxc-cases/roundtrip_case.mxc`，387,789 B，sha256 `e5dea7610e36ac030593f573d4800ebd397a1c2b1ce546c343b77a7db27c1107`（`.mxc` 二进制按 `.gitignore` 不入库） |
| 容器解码 | `verification.ok=true`，29 chunks；`manifest.info.thumbnail_source=1`，`icon_source=null`；`thumb-button` 为 AVIF，17,325 B，`decode_size=10,223,772`，hash `36886bcf...`；`manifest.info.metadata.name=RoundtripCase`，tips 为自定义字符串；player blob id=3，`geo_models=[main, arm]`，12 个动画文件，physics map 空 |
| 本地 admission 探针 | `roundtrip_case.mxc` **ADMITTED**；`preview_case.mxc` **ADMITTED**；`default.mxc` **REJECTED**（`Direct model container has no embedded preview`）（日志 `work/cases/logs/roundtrip_admission_probe.log`） |
| Windows 实机 · Catalog | 复制到实例 `ysm-trace-1201\ysm\model\roundtrip_case.mxc`（387,789 B，sha256 与 VM 一致），启动 MC 1.20.1 + Forge 47.3.0 + YSM snap2：`sources=29`、`directories=3`（含旧 `preview_case` 与 v1 缓存）；`models/roundtrip_case.mxc` → model `hash:061daba6...` → container `e78c8e9b...`；新增 `direct-inline-2/e78c8e9b...`（blob 7,307 B，含 `YSGP2` 头、`RoundtripCase`、`thumb-button`）；`Model source failed` 仍只有旧 4 个无 preview 样本，`roundtrip_case` 无错误行 |
| Windows 实机 · 界面身份 | 搜索返回 1 张亮绿色缩略图卡片；普通 tooltip 显示标题 `RoundtripCase` 与自定义 tips；Shift tooltip 追加 `File: local:roundtrip_case.mxc` 与 `Hash: hash:061daba6...`；说明 v2 的 lang 修复已生效，UI 不再回落显示 Default |
| Windows 实机 · 选择与渲染 | 点击卡片后左侧预览为亮 lime 绿色模型；Esc 回世界后左上角 HUD 模型与第一人称手臂均为亮 lime 绿色（自然夜晚，未改时间/未开作弊）；BCDebug：`PlayerModelScreen.selectModel=1`、`ClientSelectionOwner.selectModel=1`、`begin=1`、`CurrentSelection.<init>=2`、`closePage=1`、`CustomPlayerRenderer.renderReplacement=12071`、`AnimatableEntity.updatePose=12071`、`EntityExpressionRuntime.animationPassProjected=33721`；选择窗口新增 17 个 `semaweave.generated.v5.*` AOT 类加载；jstack 捕获 Render thread 的 `AnimationParallelTicker.renderWorld` 世界渲染路径 |
| 与 preview_case 的差异 | `preview_case` 仅补 `properties.thumbnail` 且外观与 Default 完全相同，截图停在 `PlayerModelScreen`；`roundtrip_case` 覆盖真实 `.mxc` 可逆还原、重着色、重打包、lang 显示名修复、世界内可区分截图与实际动画 AOT 执行的完整闭环 |

## 2. YSMParser 0.4.1 还原与 v2 源工程修改

### 2.1 还原命令与输出

```bash
work/ysmp-build/YSMParser/YSMParser \
  -i work/ysmp-roundtrip-tmp/in \
  -o work/ysmp-roundtrip-tmp/out
```

输入为 `samples/mxc/default.mxc`（1 个文件，1 线程）。日志 `work/cases/logs/roundtrip_prepare.log` 记录：

```text
YSMParser 0.4.1
  Format    blockbench
  Files     1  (1 thread)
  ok    default.mxc   v4     359 KB    0.32s
        parse 0.13s | export 0.17s | container 0.1.2-unstable, schema mixel/character, 28 chunks
        44 files: models 9, animations 15, textures 11, avatar 6, lang 2
  Success   1
  Failed    0
```

输出工程递归复制到 `work/cases/roundtrip_case/`（44 个文件），随后由 `work/cases/prepare_roundtrip.py` 执行改色、缩略图、`ysm.json` 与 lang 重写。

### 2.2 可视觉区分修改

- **重着色**：`textures/default.png` 与 `textures/blue.png` 的每个不透明像素按原亮度映射到亮 lime 绿色渐变（`R=20..90`、`G=90..255`、`B=10..55`，alpha 保留）；透明像素保持 `(0,0,0,0)`。既保留原贴图的明暗细节/遮罩关系，又让模型整体呈现 unmistakable 的亮绿色。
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

- **lang 元数据（v2 新增）**：还原工程的 `lang/en_us.json` 与 `lang/zh_cn.json` 原本仍保留 `"metadata.name": "Default"` / `"metadata.tips": "Default Model"`（zh_cn 为“默认模型”）。YSM 模型界面优先读取这两个翻译键，因此 v1 虽然 `ysm.json` 与容器 manifest 已是 `RoundtripCase`，游戏内卡片与 tooltip 仍显示 `Default`。v2 在 `prepare_roundtrip.py` 中同步写入两份 lang 的 `metadata.name="RoundtripCase"` 与上述 `metadata.tips`，并保留原有作者翻译条目；重新编译后实机 UI 已直接显示 `RoundtripCase` 与自定义 tips。

## 3. MxcCompile 重打包与容器解码

### 3.1 编译

复用 snap2 官方无头编译链：

```bash
CP="work/driver/out:samples/ysm-3.0-snap2-forge+mc1.20.1.jar:$(ls work/libs/*.jar | tr '\n' ':')"
tools/jdk-21.0.13.1+2/bin/java -cp "$CP" MxcCompile \
  work/cases/roundtrip_case work/mxc-cases-tmp/roundtrip_case work/native/META-INF/native/libysm.so \
  > work/cases/logs/roundtrip_case.log 2>&1
```

日志 `work/cases/logs/roundtrip_case.log` 结果：

```text
modelId=hash:061daba68f78b9eb302bacaef968300e16705fdf3be8bc0e717f13fe347bbc68
staged=.../work/mxc-cases-tmp/roundtrip_case/90dade8766110331ab5b0947138553509a112a6d6dc43a8e13baeb46c0d6cd03.mxc
diagnostics=0
ms=2394
```

staged 文件复制为 `samples/mxc-cases/roundtrip_case.mxc`，387,789 B，sha256 `e5dea7610e36ac030593f573d4800ebd397a1c2b1ce546c343b77a7db27c1107`。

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
| `samples/mxc-cases/roundtrip_case.mxc`（v2） | **`ADMITTED`** |
| `samples/mxc-cases/preview_case.mxc`（对照） | **`ADMITTED`** |
| `samples/mxc/default.mxc`（对照） | `REJECTED ... java.io.IOException: Direct model container has no embedded preview` |

## 4. Windows 实机验证（2026-12-23，PID 39956）

环境：Windows / Minecraft Forge 1.20.1 / YSM `ysm-3.0-snap2-forge+mc1.20.1.jar` / BCDebugJavaAgent；实例 `C:\Users\Sails\AppData\Roaming\mdl\instances\ysm-trace-1201`；启动命令：

```powershell
mdl launch ysm-trace-1201 --detach --no-queue --username Player --width 1280 --height 720 --no-idle-timeout --format json
```

### 4.1 文件下发与 Catalog Scan

- VM → CDN（FileBatchUpload）→ Windows 下载到 `C:\Users\Sails\Doubao\chats\2026-12-23\new-chat-34\roundtrip_v2\roundtrip_case_v2.mxc`，校验后替换实例 `ysm\model\roundtrip_case.mxc`；Windows 端文件 387,789 B，sha256 `e5dea7610e36ac030593f573d4800ebd397a1c2b1ce546c343b77a7db27c1107`，与 VM 一致。
- 启动后 `ysm\cache\f\catalog.sqlite`（进程退出后读取）：
  - `sources` 总数 **29**，`directories` 总数 **3**（含旧 `preview_case` 与上一轮 v1 `roundtrip_case` 的缓存目录）；
  - `models/preview_case.mxc` → model `hash:cbb735...1634`，container `676ae49a...50e4f`（保留此前样本）；
  - `models/roundtrip_case.mxc` → model `hash:061daba68f78b9eb302bacaef968300e16705fdf3be8bc0e717f13fe347bbc68`，container `e78c8e9b92209d2b95f45bb0c79dd4f52884c99d8af8e841a3dff9898795c06c`；
  - 新增 `direct-inline-2/e78c8e9b92209d2b95f45bb0c79dd4f52884c99d8af8e841a3dff9898795c06c`，blob **7,307 B**，sha256 `8edc786d7aec8e1ba1bb63561342976c8ddc937f22ee58898182dbe2bbb89aa9`；内容头为 `YSGP2\n\nRoundtripCase...`，含 `contains_RoundtripCase=True`、`contains_thumb-button=True`。
- `latest.log` 与 `launch_detached.log` 中 `Model source failed` 仍为旧 4 个无 preview 样本（`default.mxc`、`wine_fox_01_taisho_maid.mxc`、`wine_fox_07_jk.mxc`、`wine_fox_22_elf.mxc`），两次扫描共 8 行，原因均为 `DirectContainerAdmission.requireEmbeddedPreview: Direct model container has no embedded preview`；日志中包含 `roundtrip` 的行数为 0，说明 `roundtrip_case.mxc` v2 通过 DirectContainerAdmission 并被 Catalog 收录。

证据汇总日志：`work/cases/logs/roundtrip_windows_catalog.log`。

### 4.2 游戏内显示名、tooltip 与选择

- 进入单人存档 `New World`；19:28:51 按 Alt+Y 打开 `PlayerModelScreen`。模型网格中已可见 `RoundtripCase` 卡片（绿色自定义头像），左侧预览标题直接显示 `RoundtripCase`。
- 19:29:51 搜索框输入 `roundtrip` 关键词（输入框实际收到前缀 `roundtr`），唯一过滤出 1 张结果卡；卡片标题 `RoundtripCase`，缩略图为亮 lime 绿色头像（`screenshots/runtime/roundtrip_case_search.png`）。
- 19:31:08 悬停结果卡，普通 tooltip 显示（`screenshots/runtime/roundtrip_case_tooltip.png`）：

```text
RoundtripCase
YSMParser 0.4.1 restored project, recolored and repacked via MxcCompile
```

  UI 的标题与提示均为 v2 写入 lang 后的文本，不再显示 `Default` / `Default Model`。

- 19:31:31 按住 Shift 悬停结果卡（`screenshots/runtime/roundtrip_case_shift_tooltip.png`），tooltip 追加：

```text
File: local:roundtrip_case.mxc
Hash: hash:061daba68f78b9eb302bacaef968300e16705fdf3be8bc0e717f13fe347bbc68
```

  与 VM 侧 MxcCompile 的 `modelId`、admission 记录及 Catalog 的 model 一致。

- 19:32:20 左键点击结果卡完成选择；卡片高亮，左侧预览为亮 lime 绿色模型且标题为 `RoundtripCase`（`screenshots/runtime/roundtrip_case_selected_gui.png`）。
- 选择相关 BCDebug 方法计数（`bcdebug-output/bcdebug-method-stats.json`，最终 `POST /export` + Shutdown 导出后读取）：
  - `PlayerModelScreen.selectModel = 1`
  - `ClientSelectionOwner.selectModel = 1`
  - `ClientSelectionOwner.begin = 1`
  - `ClientSelectionOwner$CurrentSelection.<init> = 2`（初始会话 + 本轮新选择）
  - `PlayerModelScreen.closePage = 1`

### 4.3 真实渲染链：AOT 类加载 + 方法计数 + jstack + 世界内截图

- **进入世界**：19:35:04 关闭界面回到世界，左上角全身玩家模型与第一人称手臂/手部均为亮 lime 绿色（`screenshots/runtime/roundtrip_case_world.png`）。当时世界自然时段为游戏内夜晚，截图较暗，但绿色模型与手臂清晰可见；**未修改世界时间、未开启作弊**（一次尝试 `/time set day` 被服务端以未知/不完整命令拒绝，未生效；误发的一条 `time set day` 仅为普通聊天）。与 Default/preview_case 的粉发红衣外观明显不同。
- **会话结束**：19:39:47 区块全部保存，BCDebug-Shutdown 正常导出完成，PID 39956 已退出，无强杀。
- **AOT 生成类加载**（`bcdebug-output/bcdebug-logs.jsonl`，共 2720 行）：
  - 选择窗口 `2026-12-23T11:28Z`（本地 19:28）新增 **17 个唯一** `com.elfmcys.ysm.internal.expression.semaweave.generated.v5.*` 类加载，root 组为 `g80fce220b6d2e91a8bdbf4d0` 与 `g895d30ff846d60e35449b308`；
  - 全会话 `semaweave.generated` 类加载按分钟分布：`11:22=45`、`11:23=17`、`11:28=17`（共 79 行）；
  - 日志级别统计：`INFO=2717`、`WARN=3`（均为启动期 BC agent 映射/HTTP 警告）、`ERROR=0`。
- **方法计数**（`bcdebug-output/bcdebug-method-stats.json`，最终导出）：
  - `CustomPlayerRenderer.renderReplacement = 12071`
  - `AnimatableEntity.updatePose = 12071`
  - `EntityExpressionRuntime.animationPassProjected = 33721`
  - `renderReplacement` 与 `updatePose` 次数一致，说明世界内玩家替换渲染与姿态更新链持续执行；`animationPassProjected` 持续增长，说明动画 AOT 投影在执行。
- **jstack 采样范围（诚实记录）**：世界内绿色模型显示期间共采样 115 份 jstack（`jstack_scan_1.txt`～`jstack_scan_115.txt`）。
  - `Render thread` 捕获到 YSM 世界渲染路径（`jstack_scan_1.txt`）：

```text
"Render thread" #1
  at org.lwjgl.opengl.GL11C.nglDrawElements(Native Method)
  at com.mojang.blaze3d.vertex.VertexBuffer.m_166882_(VertexBuffer.java:109)
  at net.minecraft.client.renderer.LevelRenderer.m_172993_(LevelRenderer.java:1548)
  at com.elfmcys.ysm.client.animation.AnimationParallelTicker.renderWorld(AnimationParallelTicker.java:107)
  at net.minecraft.client.renderer.GameRenderer.m_109089_(GameRenderer.java:1126)
```

  - 115 份采样均未恰好停在 `CustomPlayerRenderer.renderReplacement` 方法体内，因此本轮**不声称**捕获到该方法的 jstack 栈帧；其调用量由方法计数 12071 证明。
  - jstack 可见 7 个 `"YSM Worker"` 线程，均处于 `ThreadPoolExecutor.getTask` 空闲等待；采样期间未捕获正在执行 `animationPassProjected` 的 Worker 栈帧，因此本轮**不声称**捕获到 Worker 动画栈；其执行量由方法计数 33721 证明。

证据汇总日志：`work/cases/logs/roundtrip_windows_render.log`。

### 4.4 截图清单

| 截图 | 内容 | 字节数 | sha256 |
|---|---|---|---|
| `screenshots/runtime/roundtrip_case_search.png` | 搜索 `roundtrip` 后唯一结果卡 `RoundtripCase`，亮绿色头像 | 66,726 | `52a3263ace0f3844ae0961d01c5788dbc2337d26a11e17baf1a3f595b21b4163` |
| `screenshots/runtime/roundtrip_case_tooltip.png` | 普通 tooltip：标题 `RoundtripCase` 与自定义 tips | 82,160 | `e28b87f769f7a44cf69f2124464efaa06e3f32f7bc34f12e0f62862f45c229ec` |
| `screenshots/runtime/roundtrip_case_shift_tooltip.png` | Shift tooltip：追加 File 与 v2 Hash | 90,763 | `959e4361a9a469a6640669fb839d89beb00442cf8d4a48c9ee96153231ac3df7` |
| `screenshots/runtime/roundtrip_case_selected_gui.png` | 点击后 `PlayerModelScreen` 左侧预览为亮 lime 绿色模型 | 64,632 | `69945e4c83144f2f6f55ea0fa27129a75e041cd1a9614e71df6d131c40beec2c` |
| `screenshots/runtime/roundtrip_case_world.png` | 世界内实机画面（夜晚）：左上角全身模型与第一人称手臂均为亮 lime 绿色 | 437,976 | `d72f2731441f3f80a27396b81c9bf0cef92cda53a09a4b65023331c190254935` |

![roundtrip_case 搜索卡片：亮绿色缩略图](../../screenshots/runtime/roundtrip_case_search.png)

![roundtrip_case 普通 tooltip：RoundtripCase 与自定义 tips](../../screenshots/runtime/roundtrip_case_tooltip.png)

![roundtrip_case Shift tooltip：File 与 Hash 对上样本身份](../../screenshots/runtime/roundtrip_case_shift_tooltip.png)

![roundtrip_case 点击后左侧预览为亮 lime 绿色模型](../../screenshots/runtime/roundtrip_case_selected_gui.png)

![roundtrip_case 世界内实机画面：夜晚中左上角全身模型与第一人称手臂均为亮绿色](../../screenshots/runtime/roundtrip_case_world.png)

## 5. 边界与说明

- **界面显示名（已修复）**：v1 的界面显示 `Default` 是还原工程 `lang/en_us.json`、`lang/zh_cn.json` 的翻译覆盖所致。v2 已同步重写两份 lang 的 `metadata.name`/`metadata.tips` 并重新编译；实机卡片、普通 tooltip 与 Shift tooltip 均已确认显示 `RoundtripCase` 与自定义 tips。作者列表仍保留原模型作者翻译（因为本轮只改名称与提示）。
- **physics map 空**：还原工程本身 physics 为空（YSMParser 导出的 `mixel/character` 无 physics 数据），本轮未额外构造 physics；已由 `physics_case` / `physics_case_snap4` 覆盖。
- **五张截图来源**：均为本轮 PID 39956 会话的实机窗口截图（Windows `PrintWindow(h, hdc, 2)`，1298×767，含窗口边框）；与 `preview_case` 或 v1 截图分属不同批次，不混用。v2 新增普通 tooltip 截图用于直接证明界面显示名已修复。
- **世界时间与作弊**：实机世界未开启作弊，未修改任何存档时间/NBT；世界截图处于游戏内自然夜晚。测试实例以正常保存/退出结束（19:39:47 BCDebug-Shutdown 正常导出，PID 39956 退出）。
- **可区分性**：`roundtrip_case` 的亮 lime 绿色在搜索缩略图、左侧 GUI 预览、世界内左上角 HUD 模型与第一人称手臂四个阶段均可见；与 `Default`/`preview_case` 的原始粉发红衣外观可明显区分。
- **实机环境边界**：仅使用 `ysm-trace-1201` 实例；未干扰其他实例与 GradleDaemon。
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
- 实机截图：`./screenshots/runtime/roundtrip_case_search.png`、`roundtrip_case_tooltip.png`、`roundtrip_case_shift_tooltip.png`、`roundtrip_case_selected_gui.png`、`roundtrip_case_world.png`
- 中间 staged 文件：`./work/mxc-cases-tmp/roundtrip_case/90dade8766110331ab5b0947138553509a112a6d6dc43a8e13baeb46c0d6cd03.mxc`
- 机器可读校验：`./work/cases/verify_cases.py`（`verify_roundtrip`）→ `./work/cases/cases_report.json` → `cases.roundtrip_case`