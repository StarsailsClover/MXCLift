# 外部 legacy `.mxc` 的 Windows YSM snap2 边界验证 —— Nopsil `sekka_ysm_q`

> 生成时间：2026-12-24（Asia/Shanghai）
> 验证对象：Nopsil v1.4 公开发布的 `sekka_ysm_q.mxc`（作者导出，不是本仓库内置样本）
> 性质：私有兼容性验证；第三方 `.mxc`、还原工程、重打包产物和截图均不入库，验证后已清理运行副本。

<!-- G i t H ub@ StarsailsClover -->

## 1. 结论速览

| 阶段 | 观察结果 |
|---|---|
| 原始样本 | 1,522,592 B，sha256 `961cb562a178b9b442613eb575e28a09254bbfafdf583100ac35a3397c47f926`；容器 `0.1.0-unstable`，schema `mixel/character`，9 chunks，199 个程序槽；作者 Nopsil，CC-BY-NC-SA-4.0 |
| 直接装入 snap2 | Windows `ysm-trace-1201`（MC 1.20.1 + Forge 47.3.0 + YSM `3.0-snap2`）Catalog Scan 直接拒收，异常为 `Container version is not supported: 0.1.0-unstable` |
| MXCLift 还原 | YSMParser 0.4.1 成功 1/1，0.42 s，输出 12 个文件：models 3、animations 3、textures 2、controller 1、avatar 1 |
| 官方 MxcCompile 重打包 | snap2 无头链 `diagnostics=0`、`ms=5612`；产物 1,464,974 B，sha256 `f77fb263caae7b95dbd560807b1f1fc67e7bafe4f62b8b59dd5536a408e44ac1` |
| 重打包容器 | header `0.1.2-unstable`，9 chunks，`thumbnail_source=1`，modelId `hash:aea231c1892f48267f2e40cb8b57348382d10bb7b680074633e4df625dddd649`，container `2f73392cc8dda245168016d851dd6348435904381b212c077e87bd5935b04717` |
| 独立 validate | `ok=true`，verification 通过；player 程序 199/199 全部解码，legacy source 0，failed 0 |
| Windows Catalog | 替换为 0.1.2 重打包文件后，Catalog Scan 不再报 `sekka` 错误；`sources=30`，收录 `models/sekka_ysm_q.mxc`，model/container 与 VM 编译结果一致 |
| 游戏内 UI | `Alt+Y` 打开 `PlayerModelScreen` 后可看到 `影之诗·雪华` 卡片与缩略图；tooltip 显示 Authors `Nopsil`、License `CC-BY-NC-SA-4.0`、104 bones、3341 cubes、15476 faces、1 textures |
| 选择与渲染 | 点击卡片后左侧预览切换为完整模型，Esc 回 `New World` 后左上角 HUD 模型与第三人称背面均显示该角色；BCDebug 导出计数 `renderReplacement=19776`、`updatePose=19776`、`animationPassProjected=37554` |
| 边界结论 | 外部 legacy `0.1.0-unstable` `.mxc` 不能被 Windows YSM `3.0-snap2` Catalog 直接接受；经 MXCLift `restore` → 官方 `MxcCompile` 重打包为 `0.1.2-unstable` 后，Catalog 准入、界面选择、预览和世界渲染均通过 |

<!-- GitH u b@Sta rsailsCl o ver -->

## 2. 原始样本直接装入 snap2 的拒收

来源与许可：`https://github.com/Nopsil/ysm-models/releases/tag/sekka-v1.4`（CC-BY-NC-SA-4.0）。样本下载后大小和 sha256 与 `work/harness/external_corpus.json` 记录一致。

在 Windows 实例 `C:\Users\Sails\AppData\Roaming\mdl\instances\ysm-trace-1201` 的 `ysm\model\sekka_ysm_q.mxc` 放入原始文件并启动 MC 1.20.1 + Forge 47.3.0 + YSM `ysm-3.0-snap2-forge+mc1.20.1.jar`。`YSM Catalog Scan` 对该文件的日志：

```text
[ysm/]: Model source failed location=local:sekka_ysm_q.mxc
java.io.IOException: Container version is not supported: 0.1.0-unstable
    at com.elfmcys.ysm.format.container.AssetContainerReader.readVerifiedPreamble(...)
```

同一轮日志中 `default.mxc`、3 个 `wine_fox_*.mxc` 仍因 `Direct model container has no embedded preview` 被拒，说明本次 `sekka` 的阻断点在容器版本校验，早于 preview 准入检查。

<!-- Git Hub @Starsails Clover -->

## 3. 经 MXCLift 还原并由官方 MxcCompile 重打包

还原日志（`YSMParser 0.4.1`，`format=blockbench`）：

```text
ok    sekka_ysm_q.mxc  v4    1.45 MB    0.39s
      parse 0.30s | export 0.08s | container 0.1.0-unstable, schema mixel/character, 9 chunks
      12 files: models 3, animations 3, textures 2, controller 1, avatar 1
Success 1  Failed 0
```

还原文件为 `models/{main,arm,arrow}.json`、`animations/{main,arm,extra}.animation.json`、`textures/{default,arrow}.png`、`controller/main.animation_controllers.json`、`avatar/Nopsil.avif`、`ysm.json`、`thumbnail.png`。随后用 snap2 官方无头链 `MxcCompile` 重打包，产物检查：

```text
modelId=hash:aea231c1892f48267f2e40cb8b57348382d10bb7b680074633e4df625dddd649
diagnostics=0  ms=5612
size=1464974  sha256=f77fb263caae7b95dbd560807b1f1fc67e7bafe4f62b8b59dd5536a408e44ac1
header version=0.1.2-unstable schema=mixel/character chunks=9 thumbnail_source=1
validate: ok=true verification_ok=true programs=199 programs_bytecode_decoded=199 failed=0 legacy_source_programs=0
```

`mxclift inspect` 对原始与重打包文件均输出 2 个渲染目标（player 199 programs + projectile/0000 0 programs）；重打包后 modelId 从 legacy 不可读转为稳定 `hash:aea231...`。

<!-- GitHu b@ StarsailsC l over -->

## 4. Windows 实机 Catalog、界面与渲染

### 4.1 Catalog 准入

将 VM 重打包产物传回 Windows 实例同一路径（大小 1,464,974 B，sha256 与 VM 一致）后重新启动。Catalog Scan 日志中不再出现 `sekka_ysm_q.mxc` 错误；进程退出前只读查询 `ysm\cache\f\catalog.sqlite`：

```text
sources = 30
source   = models/sekka_ysm_q.mxc
model    = hash:aea231c1892f48267f2e40cb8b57348382d10bb7b680074633e4df625dddd649
container= 2f73392cc8dda245168016d851dd6348435904381b212c077e87bd5935b04717
scope    = ...ysm-trace-1201\ysm=:0.1.2-unstable:directory-inline-6:0.1.2-unstable
```

### 4.2 模型选择界面

干净重启后按 `Alt+Y` 打开 `PlayerModelScreen`，模型网格实际显示 6 张卡片：`Misc Model`、`Wine Fox &`、两个 `Default`、`RoundtripCase`、`影之诗·雪华`。悬停并点击最后一张卡片：

- 普通 tooltip 显示作者 `Fan Model Author: Nopsil`、许可 `CC-BY-NC-SA-4.0`、`104 bones, 3341 cubes, 15476 faces`、`1 textures`；
- 卡片高亮，左侧预览从 `RoundtripCase` 切换为 `影之诗·雪华` 角色模型（毛色、白红服饰、花篮均可见）；
- 底部版本标为 `3.0-snap2-forge+mc1.20.1`。

### 4.3 世界内渲染与运行时计数

按 `Esc` 关闭界面回到 `New World`（生存模式；未改世界时间、未开作弊）：左上角 HUD 立即显示已选角色；切到第三人称背面可见角色背面与狐耳轮廓。BCDebug 在本次新进程中的累计计数（选择后导出）：

```text
CustomPlayerRenderer.renderReplacement            19776
AnimatableEntity.updatePose                         19776
EntityExpressionRuntime.animationPassProjected      37554
```

证据边界：第三人称正面机位被树冠遮挡，截图为不可用的黑/灰块；采用选择界面预览、世界内 HUD 与第三人称背面截图作为外观证据，计数证明选择后渲染/动画链持续执行。

<!-- Git Hu b@Sta rsailsCl o ver -->

## 5. 限制与后续含义

1. 本轮证明的是 **MXCLift 转换路径**：legacy `0.1.0-unstable` `.mxc` 经 `restore` + 官方 snap2 `MxcCompile` 重打包为 `0.1.2-unstable` 后可用，不是原始 0.1.0 二进制被 snap2 直接兼容。
2. 原始文件在版本校验处即被拒收，未进入预览/渲染分支；因此“给 legacy 文件补 preview 是否能绕过”不在本轮结论范围内。
3. 重打包产物 `thumbnail_source=1`（由还原工程的 `thumbnail.png` 重新生成内嵌缩略图），UI 能正常展示卡片缩略图与作者/许可元数据。
4. 私有验证完成后已删除 Windows 实例中的 `sekka_ysm_q.mxc` 与 VM 中的原始样本/还原工程/重打包副本；仓库只保留本文字说明与可复现的命令口径，不提交第三方 `.mxc` 二进制或截图。

## 6. 私有证据清单（不随仓库分发）

Windows 本地归档目录：`C:\Users\Sails\Doubao\chats\2026-12-24\new-chat-15\sekka-evidence\`

- `sekka_direct_reject_latest.log`：原始 0.1.0 直接装入时的 Catalog 拒收日志；
- `sekka_selected_latest.log`：替换为 0.1.2 重打包文件后的启动/进入世界/退出日志；
- `sekka_catalog_after_select.json`：Catalog `sources=30` 与 sekka 记录；
- `sekka_bcdebug_metrics.json`：渲染/动画方法计数；
- `sekka_selected_tooltip.png`：选择界面、卡片与作者/许可/几何统计 tooltip；
- `sekka_world_ingame.png` / `sekka_world_firstperson_final.png`：世界内 HUD 角色模型；
- `sekka_world_thirdperson.png`：第三人称背面渲染（正面机位被树冠遮挡，`sekka_world_frontview.png` 仅作失败对照）。

<!-- Git Hub @ Starsails Clover -->

## 7. 后续：`mxclift migrate` 与三个发布版本的 VM 批量转换

为把上述 `restore` → 官方 `MxcCompile` 重打包路径变成可复用入口，CLI 新增 `mxclift migrate`：依次执行 YSMParser 还原、官方 snap2 `MxcCompile` 编译与独立 `validate`，把最终产物复制到 `<out>/migrated/<name>.mxc`，并输出前后版本、大小、SHA-256、程序计数、日志路径与 `checks`。

```bash
PYTHONPATH=. MXCLIFT_ROOT=/path/to/MXCLift python3 -m mxclift migrate \
  sekka_v1_4.mxc sekka_v1_3.mxc sekka_v1_2b.mxc --out work/cli-out --json
```

（临时私有验证输出目录为 `work/external-migrate-check/out`，验证后已清理；实际命令使用各自样本路径。）

在 VM 上对 Nopsil 三个公开 legacy 发布版实跑，均经 YSMParser 0.4.1 还原 12 个文件、snap2 `MxcCompile` `diagnostics=0`、重打包为 9-chunk `0.1.2-unstable` 且 `thumbnail_source=1`，独立 `validate` 全部通过：

| 发布版 | 原始样本 | restore / compile | 重打包产物 | validate |
|---|---|---|---|---|
| v1.4 | `0.1.0-unstable`，1,522,592 B，sha256 `961cb562a178b9b442613eb575e28a09254bbfafdf583100ac35a3397c47f926` | 12 files / 722 ms；`diagnostics=0` / 6,501 ms | 1,464,974 B，sha256 `f77fb263caae7b95dbd560807b1f1fc67e7bafe4f62b8b59dd5536a408e44ac1` | ok=true；199/199 程序解码，legacy 0，failed 0 |
| v1.3 | `0.1.0-unstable`，1,278,728 B，sha256 `61cacf47830d2484a7ef5a5c6685e2f4097d73a522a1e2a2121f8a1f9f348d89` | 12 files / 661 ms；`diagnostics=0` / 4,928 ms | 1,220,253 B，sha256 `1ffb7a2299fd3e58cbf7268333f960a36404272d6ac2bcaa7cac0c2fc14b1c10` | ok=true；179/179 程序解码，legacy 0，failed 0 |
| v1.2b | `0.1.0-unstable`，1,276,384 B，sha256 `6f429fc96c6bc6e36dd7d5a0580182539f178b971030fc1339100637cbf070d2` | 12 files / 666 ms；`diagnostics=0` / 4,804 ms | 1,217,929 B，sha256 `ae2519b116bcb70e969e18843d17d422fab48e2f55e8a49091c8a839eed852a1` | ok=true；143/143 程序解码，legacy 0，failed 0 |

三份结果的 `checks` 均为 `validate_ok=true`、`bytecode_only=true`、`failed_zero=true`。其中 **v1.4 的 migrate 产物 sha256 `f77fb263...` 与第 3–4 节 Windows 实机验证过的重打包文件逐字节一致**，说明 CLI 串接路径复现了实机验证产物；v1.3 与 v1.2b 仅完成 VM 上的 restore→repack→validate 对账，未重复做 Windows 实机启动验证，不扩大为实机结论。私有下载、还原工程与重打包产物均在检查后删除。
