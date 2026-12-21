# YSM 3.0 `.mxc` 逆向 — Windows 侧补充报告（路线① 可视化验证 + 路线② 运行时动态追踪）

生成时间：2026-12-21（Asia/Shanghai）｜宿主机：Windows（env `client:582478:2891030952690825`）
工作目录：Windows 侧会话目录 `ysm-win`（宿主机 Windows，env `client:582478:2891030952690825`；本报告中的相对路径均相对于该目录）

---

## 0. 结论速览

| # | 事项 | 结果 |
|---|------|------|
| ① | Blockbench 5.2.4 导入 YSMParser 还原的 4 个工程（bedrock geometry 1.12.0） | **4/4 成功**，无报错；贴图需脚本手动绑定（见 §2） |
| ② | MC 1.20.1 + Forge 47.3.0 + YSM 3.0-snap2 隔离实例 + BCDebugJavaAgent v26.1 | **跑通**，拿到启动期与游戏内两段方法级调用统计 |
| ②-a | 游戏内每帧表达式求值路径 | **全部走 AOT 生成类**（`generated/v5/g5fa38e5…/Root.executeFloat` 等），**interpreter 子包游戏内增量 = 0** |
| ②-b | 4 个真 `.mxc` 放进 `ysm/model/` 后重启 | YSM Catalog Scan 全部发现但**拒收**：`Direct model container has no embedded preview` |
| ③ | YSM 原生层 | jar 内含 `ysm-core-3.0-snap2-forge+mc1.20.1.dll`（AVX2，`NativeRuntime.nInitialize`），可作为后续 IDA 路线目标 |

---

## 1. 环境与踩坑（可复用）

1. **MDL 26.6.0-alpha.4 + Forge 47.4.x 在本机固有崩溃**：`Blocks.<clinit>` 阶段 `ItemStack.m_41619_ ↔ m_41720_` 互相递归 → `StackOverflowError`；日志伴随 coremod `field_to_method.js` 对 `flowing_fluid_block / stairsblock / bucketitem` 的 transform 报错（`Field f_54689_ is not private` 等）。**禁用 javaagent、把 mods 全移走（mod-free）仍崩** → 与 agent / mod 无关，为 MDL 自带 NetEase 补丁版 ModLauncher 10.1.2 与 47.4.x 的兼容问题。
2. **降级 Forge 47.3.0 可启动**：MDL 实际读 `versions/1.20.1/version.json` 的 `id`（改 `instance.json` 的 `loader.version` 不生效）；从 `acb_prod` 实例拷贝 `version.json`（`1.20.1-forge-47.3.0`）后成功。
3. **Despotes v26.12.1 在 47.3.0 不可用**：`NoSuchMethodException: dev.despotes.forge.DespotesForgeLegacyClient.<init>()`（47.3.0 的 `FMLModContainer` 只调无参构造器，47.4.x 才支持构造器注入）。因此本次**没有 Despotes**，改用 Win32 鼠标/截图自动化（见 §1.5）。
4. **BCDebugJavaAgent v26.1 参数**（`instance.json` → `javaagents[0].params`）：
   `hookProfile=auto,mappingsAuto=true,logFile=true,exportIntervalSec=60,enableHttp=true,httpToken=<见 instance.json>,classFilters=com.elfmcys.ysm.`
   - 第一次跑只带 `hookProfile=auto,mappingsAuto=true,logFile=true,exportIntervalSec=60,httpToken=…`：**没有 HTTP（25595 拒连）**，且默认 classFilters 只有 `net.minecraft.;com.mojang.`（看不到 YSM）。
   - 全量 `net.minecraft./com.mojang.` 过滤会把世界生成拖到 **~1%/40 s**（1880 万次调用统计开销）；只过滤 `com.elfmcys.ysm.` 后，spawn 生成约 20 s、进存档后 45 s 即可导出。
   - 控制面：`GET /status`、`POST /export`、`GET/POST /filters?add=&remove=`、`POST /hooks/add?class=&method=&desc=&level=`；token 走 `X-BCDebug-Token` 头。
5. **`mdl kill` 后 `%APPDATA%\mdl\launching.lock` 残留旧 PID**：不删它 `mdl launch` 会一直「Another instance is already running (PID …). Waiting for it to close…」卡住（表现为工具调用超时）。**启动前必须删 lock**。
6. **Win32 输入自动化**：物理屏 2560×1440 @125% 缩放；PowerShell 进程必须先 `SetProcessDPIAware()`，截图坐标才与 `GetWindowRect` / `SetCursorPos` 一致（`sysshot.ps1` / `winauto.ps1` 已加）。`powershell.exe -File winauto.ps1` 会弹可见 console 抢焦点，必须在同一隐藏 shell 里 `& .\winauto.ps1 -Action …` 内联调用。
   - **鼠标 `mouse_event` 有效**（主菜单 → 单人 → 选存档 → 进入世界全程用 `fclick` 物理坐标完成）。
   - **键盘未生效**：`keybd_event`（带 scan code）与 `PostMessage WM_KEYDOWN` 都发不进 Minecraft（T 开聊天 / ESC 暂停 / F5 切视角均无反应）。故用「重启游戏」替代命令触发（见 §3.4）。

---

## 2. 任务①：Blockbench 5.2.4 验证 YSMParser 还原工程

- 方法：Blockbench 5.2.4 portable，`--remote-debugging-port=9222 <main.json>` 启动；用 Node 22 内置 WebSocket 写 `cdp.mjs` 连 `http://127.0.0.1:9222/json`，`Runtime.evaluate` 读模型状态、`Page.captureScreenshot` 截图。
- 贴图：导入的 `main.json` 不含贴图引用 → JS 新建 `Texture`，`loadContentFromPath(png)` → `add(false)` → `load()`，再遍历所有 cube 的每个 face 设 `face.texture = tex.uuid`，最后 `Canvas.updateAllFaces(); Canvas.updateAllUVs();`。

| 样本 | cubes | groups | 贴图 | 面数 | 结果 |
|---|---:|---:|---|---:|---|
| default.mxc | 172 | 64 | 128×128 | 1032 | ✅ |
| wine_fox_01_taisho_maid.mxc | 490 | 195 | 256×256 | 2940 | ✅ |
| wine_fox_07_jk.mxc | 335 | 113 | 256×256 | 2010 | ✅ |
| wine_fox_22_elf.mxc | 513 | 226 | 256×256 | 3078 | ✅ |

全部为 per-face UV，格式 bedrock geometry 1.12.0，4/4 无告警。截图：`shot-default.png`、`shot-default-tex.png`、`shot-wine_fox_01_taisho_maid.png`、`shot-wine_fox_07_jk.png`、`shot-wine_fox_22_elf.png`。

---

## 3. 任务②：运行时动态追踪（BCDebugJavaAgent）

实例 `ysm-trace-1201`：MC 1.20.1 / Forge 47.3.0 / Forge mods 仅 `ysm-3.0-snap2-forge+mc1.20.1.jar`（Despotes 移入 `mods-off\`）/ javaagent bcdebug v26.1（参数见 §1.4）/ 存档 `New World`（此轮新建）。

### 3.1 启动阶段（主菜单，`stats-startup-menu.json`）

- 总量：**18,878,043 次调用 / 5,225 方法 / 1,092 类**
- 热点（前 5）：`ReadOnlyBytes.byteAt` 4,488,391 · `SharedBuffer.storage` 565,054 · `ExpressionValueProto.getSerializedSize` 564,284 · `ExpressionValueProto.hasNum` 561,630 · `UniBufferIO.get` 376,510
- `internal/expression/semaweave/*` 小计：**6,562,977 次 / 1,153 方法 / 215 类**，分子包：

| 子包 | 类数 | 调用数 |
|---|---:|---:|
| semaweave/program | 130 | 5,396,584 |
| semaweave/compilation | 344 | 586,319 |
| semaweave/registry | 347 | 253,297 |
| semaweave/internal | 18 | 230,278 |
| semaweave（顶层） | 141 | 86,566 |
| **semaweave/interpreter** | 80 | **6,798** |
| semaweave/identity | 19 | 3,048 |
| semaweave/backend/janino | 4 | 17 |
| generated/v5/g&lt;hash&gt;（AOT 类） | 26 | 70（每方法 1 次：`Root.semaweaveInstanceSlotNames/Profiles`、`Root$R.<clinit>`、`ChildBindings.<init>` 等） |

- 另有 Molang 前端：`MolangLexer` / `MolangSourceParser`（21,593 次 advance）、`ModelProgramInventory`、`expression/aot/FloatExpression`、`expression/host/MolangExtensionLoader` 等；解析侧 `proto/mixel`、`format/parser`、`BakedAnimationMapper`。
- 对应日志：`Finished builtin default model initialization targets=9`；`Molang extension admission … dependency rejected: …`（11 个第三方兼容组件因缺依赖被拒，正常）。

### 3.2 进入存档后 45 s 增量（`stats-ingame.json − stats-startup-menu.json`）

- 总增量：**48,788,376 次 / 4,613 方法**（累计方法 8,390）
- 主要增量（top）：

| 方法 | 45 s 增量 |
|---|---:|
| `expression/aot/EntityExpressionRuntime$Evaluation.evaluate(FloatExpression)` | 1,082,150 |
| `client/entity/EntityExecutionLifecycle.assertStateAccess` | 1,027,613 |
| `buffer/SharedBuffer.storage` | 943,822 |
| `expression/aot/FloatExpression$Literal.value` | 871,897 |
| `geckolib3/geo/render/built/GeoBone.rotation` | 863,395 |
| `event/LivingShieldBlockEvent.onLivingTick` | 848,238 |
| `client/entity/EntityExecutionLifecycle.assertMainThread` | 805,707 |
| `geckolib3/core/keyframe/bone/Vector3v.eval` | 339,144 |
| `geckolib3/model/AnimatedGeoBone.setPosition/setRotation/setScale/setHidden` | 234,605 × 4 |
| `geckolib3/core/processor/AnimationProcessor.lambda$tickAnimation$1` | 234,604 |
| `client/animation/physics/SecondOrder.getValue / setArgs` | 161,782 |
| `expression/aot/EntityExpressionRuntime.beginEvaluation / endEvaluation / runBody` | 12,135 |

- **semaweave 增量：2,060,151 次 / 189 方法**，主要是 AOT 生成类与编译/绑定层：

| 项 | 增量 |
|---|---:|
| `generated/v5/g5fa38e5c994891a4c6f8eca4`（单个生成 Root，含 E0/E3/E4 等） | **608,269** |
| 其中 `Root.executeFloat` | 145,440 |
| 其中 `Root.constant` | 161,600 |
| `compilation/DefaultModuleLoader$DefaultModuleInstance.executeFloat` | 145,618 |
| `compilation/ProgramRef.entryId / actionAllowed` | 145,618 |
| `internal/ValueBoundary.finite` | 339,776 |
| `internal/IntrinsicMath.clamp` | 121,350 |
| `internal/Arithmetic.div` | 40,448 |
| `registry/JavaMemberBinding.owner()` | 65,056（累计 162,891） |
| 其余 3 个生成类 g5470a3a1 / g38dcc9ec / g2b9b167 | 4,049 / 757 / 14 |
| **semaweave/interpreter 子包** | **0** |

> **解读**：运行时热路径是 `FloatExpression(Program)` → `ProgramBinding$Aot` → `EntityExpressionRuntime$State.aotInstance()` → 生成类的 `executeFloat(entryId, …)`（`generated.v5.*`）。interpreter 子包 80 个类只在启动装载期被调用 6,798 次，**游戏内 0 次** → 「解释层」不是运行时路径，AOT 生成类才是。

- 游戏内画面：左上角 YSM 的 extra_player_render 正在渲染玩家模型（红衣狐娘，内建默认模型），HUD/世界正常 → 见 `screen23.png`。

### 3.3 快照文件

- `run2-out/stats-startup-menu.json`（启动后、主菜单）
- `run2-out/stats-ingame.json`（进存档 +45 s）
- `run2-out/stats-ingame-with-mxc-files.json`（同一次运行、停止前最终）
- `run2-out/stats-run3-after-restart.json`（放 4 个 mxc 重启后的启动期快照）
- `run2-out/launch-run2-ingame.log`、`run2-out/launch-run3-mxc-catalog.log`

### 3.4 4 个真 `.mxc` 的运行时装载试验

把 4 个样本拷入 `%APPDATA%\mdl\instances\ysm-trace-1201\ysm\model\`（YSM 的 `CatalogRootKind.MODELS` 根），重启后 `YSM Catalog Scan 1` 输出：

```
[16:22:19] [YSM Catalog Scan 1/ERROR] [ysm/]: Model source failed location=local:default.mxc
[16:22:19] [YSM Catalog Scan 1/ERROR] [ysm/]: Model source failed location=local:wine_fox_01_taisho_maid.mxc
[16:22:19] [YSM Catalog Scan 1/ERROR] [ysm/]: Model source failed location=local:wine_fox_07_jk.mxc
[16:22:19] [YSM Catalog Scan 1/ERROR] [ysm/]: Model source failed location=local:wine_fox_22_elf.mxc
Caused by: java.io.IOException: Direct model container has no embedded preview
  at com.elfmcys.ysm.model.catalog.content.DirectContainerAdmission.requireEmbeddedPreview(DirectContainerAdmission.java:37)
  at com.elfmcys.ysm.model.catalog.content.DirectContainerAdmission.open(DirectContainerAdmission.java:23)
  at com.elfmcys.ysm.model.catalog.source.ModelSourceResolver.openDirect(ModelSourceResolver.java:234)
```

- 4 个样本的容器头均为 `EF BB BF` + `YSGP2\n\nDefault…`（旧式容器）。
- 结论：YSM 3.0 直读 `.mxc` 的 admission 分支要求容器内嵌 preview（`ModelFileView.previewSource()` 非空），否则拒收；另一个分支 `ConvertedContainerAdmission` 属旧包转换路径（另有一条 `legacy/LegacyModelImporter`）。要让样本真正被 YSM 3.0 运行时装载，需要补 preview 或走转换入口。
- 附带线索：`/ysm export`（`ModelExportService`）与客户端命令 `/ysmclient model reload`、`/ysmclient cache …` 存在于 jar 中，但本次键盘注入不通，未能执行。

---

## 4. 产物清单（Windows）

| 路径 | 说明 |
|---|---|
| `REPORT-windows.md` | 本报告 |
| `run2-out/` | 4 份 method-stats 快照 + 2 份运行日志 |
| `screen20.png` | 主菜单（Forge 47.3.0） |
| `screen21.png` | 选存档界面（New World） |
| `screen23.png` | 进入存档：YSM extra_player_render 正在渲染默认模型 |
| `shot-default*.png`、`shot-wine_fox_*.png` | Blockbench 5.2.4 验证截图（5 张） |
| `cdp.mjs`、`winauto.ps1`、`sysshot.ps1`、`postkey.ps1`、`stats.py`、`stats2.py`、`diffstats.py`、`update_params.py` | 工具脚本 |

MDL 实例：`ysm-trace-1201`（已优雅停止；`ysm\model\` 内保留 4 个 .mxc 供复现）；`ysm-trace-1201c`（47.4.32 失败实验，可删）；`%APPDATA%\mdl\launching.lock` 已清理。

---

## 5. 未完成 / 后续建议

1. **Despotes 不可用**：需要 Forge 47.4.x 能在 MDL 下启动（换回官方 ModLauncher 等，未验证）。当前可用鼠标自动化替代。
2. **键盘注入不通**：`keybd_event`（带 scan code）与 `PostMessage WM_KEYDOWN` 均无效，仅 `mouse_event` 有效 → `/ysmclient model reload`、`/ysm export`、F5 视角未测。
3. **4 个 mxc 被拒**（no embedded preview）→ 可尝试给容器补 preview 字段，或构造旧格式包走 `ConvertedContainerAdmission` 重测。
4. **IDA / 原生层未开始**：`ysm-core-3.0-snap2-forge+mc1.20.1.dll`（AVX2、tracy 可关、`NativeRuntime.nInitialize`），jar 内 `com/elfmcys/ysm/natives` 129 个类。