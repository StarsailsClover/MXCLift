# YSM 3.0 `.mxc` 逆向 — 第二轮报告：全量编译、复杂用例、自动 harness 与 Windows 侧状态

> 时间：2026-12-21（UTC+8）　环境：Ubuntu 22.04 Linux VM（vm，4 核 / 8 GB，无 GUI）
> 前置报告：`REPORT.md`（总览）、`REPORT-5.3.md`（首轮 5.3 闭环详版）、`route-1..4-*.md`
> 结论先行：**wine_fox 全 22 子模型无头编译 22/22 成功；新增 misc 4 个、用例 3 个，共 30 个 .mxc 样本经自动 harness 全量跑通「解码反编译 → YSMParser 还原 → 与源模型对账」：29,259 段 Semaweave 程序解码 0 失败，5,962 根骨骼 pivot/rotation/parent 100% 匹配，23,921 个 cube 数量完全一致，真实语料 opcode 覆盖从 10/18 提升到 14/18。physics 在本快照（3.0-snapshot1 的 jar）编译链中被证实不落盘（缺解析与 proto 序列化类）；user_functions 与复杂控制器通过并覆盖。Windows 侧 Blockbench 验证与真机动态追踪因 Organizer 会话无法切换到 Windows 设备环境（`manage_environment` 只返回 vm，switch 报 `ENV_NOT_FOUND`）未能执行，材料已打包上传待 MainAgent/Windows 侧接管。**

---

## 1. 本轮新增一览

| 项 | 结果 | 证据 |
|---|---|---|
| wine_fox 全量编译 | **22/22 成功**，0 失败，总 19,171,933 B（约 18.28 MiB）；共 60 条诊断，全部为 `MOLANG_SYNTAX_DEGRADED`（上游告警，不影响产物） | `work/out/compile_all_winefox.json` / `.md`、`samples/mxc-all/` |
| 编译确定性 | 01_taisho_maid / 07_jk / 22_elf 重编译与 `samples/mxc/` 既有文件**逐字节一致**；default 重编译亦逐字节一致 | `work/out/compile_all_winefox.md`、`work/harness/out-test/default.mxc` |
| 内置 misc 模型 | 源码仓库 `src/main/resources/assets/ysm/builtin/misc/{1_alex,2_steve,3_default_boy,4_default_controllers}` 4/4 编译成功并跑通对账 | `samples/mxc-misc/`、`work/harness/out/misc_*.json` |
| user_functions 真实覆盖 | 3 个内置模型带 `functions/*.molang`：`15_kluonoa` 4 个、`18_wedding` 9 个、`21_saint` 1 个，共 **14 个真实用户函数**字节码全部解码成功；用例 `functions_case` 另加 3 个 | `work/harness/out/wine_fox_1{5,8}_*.json`、`wine_fox_21_saint.json`、`work/cases/CASES.md` |
| 复杂控制器 | 10 个内置模型共 14 个控制器文件；用例 `controller_case`（1 控制器 / 3 状态 / 12 段程序：on_entry 3、on_exit 1、transitions 4、animations 4）全部解码成功，`sound_effects`、关键点/线性 `blend_transition` 均落盘 | `work/cases/CASES.md`、`work/harness/out/controller_case.json` |
| physics | **本快照阻断**：按 dev 分支 `PhysicsRawParser`/`PhysicsDefinitionValidator` 规则构造了 `physics/main.json`（3 刚体 / 2 关节 / 1 距离约束 / 3 处 Molang 参数）并通过编译（diagnostics=0），但 `3.0-snap2` 的 jar 不读取也不落盘 physics（证据见 §4） | `work/cases/CASES.md` §3.3、`work/cases/logs/physics_case.log` |
| 自动 harness | `work/harness/harness.py`：编译 → 解码 → YSMParser 还原 → 对账，一条命令/清单跑完，产出 JSON + `summary.md` | `work/harness/README.md`、`work/harness/out/summary.md` |
| 实语料 opcode 覆盖 | 10/18 → **14/18**（新覆盖 Block 233、Control 149、Index 28、Member 294）；仍缺 Math、Loop、ForEach、WithContext（Math 仅由合成 IR 验证） | 全 30 样本统计（§5） |

---

## 2. Windows 侧状态（未执行，阻塞已上报）

**阻塞事实**：本轮任务要求在 Windows 环境（`client:582478:2891030952690825`）上 ①装 Blockbench 验证 YSMParser 导出模型的可加载性；②用 bc-developmentndebugging 工具链（MDL 隔离实例 MC 1.20.1 + Forge + YSM 3.0-snap2 + BCDebugJavaAgent v26.1 GA）在真实 MC 运行时对 Semaweave 解释层下观测钩子，验证路线②能否拿到宿主值与求值轨迹；③可选用 IDA 9.0 看 Windows 版原生 dll。但 Organizer 会话的 `manage_environment(action="list")` 只返回 `vm`，`switch` 到上述 Windows 环境返回 `ENV_NOT_FOUND`（多次重试一致），且 `send_message` 给 MainAgent 返回 `entity not found`。因此三项 Windows 任务**未执行**，需要 MainAgent 直接切换设备环境接管（或另派具备该环境的入口）。

**已为 Windows 侧准备好的材料**（已上传公开下载链接，Windows 端可直接拉取）：
- `https://aka.doubaocdn.com/s/AhhdTrmDox` → `ysm-ysmp-out.zip`（8.9 MB）：含 `work/ysmp-out/`（4 个 YSMParser 还原工程：default、wine_fox_01_taisho_maid、wine_fox_07_jk、wine_fox_22_elf）与 `samples/mxc/`（4 个 mxc + SHA256SUMS）。
- 官方 mod jar 可在 Windows 端直接下载（sha256 `2e199bb92487acd217304613ce5841461c32dec52c9b8f71ed412adf22af277e`）：`https://github.com/YesSteveModel/YesSteveModel/releases/download/3.0-snapshot1/ysm-3.0-snap2-forge%2Bmc1.20.1.jar`
- 本轮新增的 `samples/mxc-all/*.mxc`、`samples/mxc-cases/*.mxc`、`samples/mxc-misc/*.mxc` 及 `work/harness/ysmp/<name>/` 还原工程均在 vm 工作区（未上传；需要时再打包）。

**给 Windows 操作的关键事实**（均已在本轮/首轮实测）：
1. YSMParser v0.4.1 还原的模型是 **Bedrock geometry JSON**（`format_version 1.12.0`，`minecraft:geometry`），不是 `.bbmodel`：`work/ysmp-out/<模型名>/models/main.json`（另有 arm.json 等）、`textures/*.png`、`animations/*.animation.json`、`controller/*.json`、`ysm.json`（`files.player.model.main` 指 `models/main.json`，`files.player.texture` 列贴图）。4 个工程里模型文件共 22 个（default 9、01 8、07 2、22 3）。Blockbench 用 File → Open Model 打开 `models/main.json`（Bedrock 几何格式），外部贴图需手动加载（`textures/skin.png` 等），per-face uv 为 `{uv, uv_size}` 对象。
2. 引擎类包名已 relocation：`com.elfmcys.ysm.internal.expression.semaweave`（源码命名空间 `dev.semaweave`；解释层 `dev.semaweave.interpreter` 对应 relocation 后包，97 个类，含 `InterpreterEnvironment`、`InterpretedValue`、`BindingPlan`、`ExpressionHost` 等）。BCDebugJavaAgent 的 `/hooks/add` 按 `class+method+desc` 挂点，建议先 `GET /classes?contains=expression.semaweave.interpreter` 确认类名再挂求值入口/符号查询方法。参数建议 `hookProfile=auto,mappingsAuto=true,logFile=true,exportIntervalSec=60` + 自定 `httpToken`。
3. bc 技能流程：`mdl create <name> --mc-version 1.20.1 --loader forge` 建隔离实例 → mods 放 ysm jar 及其前置（看 jar `mods.toml` 依赖）→ `mdl javaagent install <instance> <bcdebug-javaagent-v26.1.jar> --params ...` → `mdl launch <name> --detach --agent --wait-ready --oom-protect true`（无正版账号可 `--username <offline>`）。Despotes v26.12.1 有 `forge-1.20.1` 产物。本机无 mdl 时按 skill 官方 Releases 安装 `StarsailsClover/MCDebugLauncher`（v26.5.0 windows-x64 zip）与 `NDBlockConnect/BCDebugJavaAgent` v26.1 GA，`NDBlockConnect/Despotes` v26.12.1。

---

## 3. wine_fox 全量无头编译（22/22）

- 脚本：`work/compile_all.py`（可重复执行）；产物目录 `samples/mxc-all/wine_fox_<subdir>.mxc` + `SHA256SUMS`（22 条全部 `sha256sum -c` 通过）；完整记录 `work/out/compile_all_winefox.json`，汇总 `work/out/compile_all_winefox.md`。
- 22 个模型全部成功，总 19,171,933 字节；诊断合计 60 条（13 个模型有诊断，9 个零诊断），全部为 `MOLANG_SYNTAX_DEGRADED`。
- 含 user_functions（`functions/*.molang`）的模型：`15_kluonoa` 4 个、`18_wedding` 9 个、`21_saint` 1 个。函数名示例：`@player_ctrl_pre_main`、`car_stuff@player_ctrl_parallel_6`、`eventsubscriber@sync`、`halo_battery_indicator`、`motorSynth`、`move@player_update`、`印度格挡（格挡连招控制器）@player_ctrl_use`、`ArrowShoot@player_ctrl_use` 等。
- 含控制器文件的模型 10 个（01、03、05、08、14、15、16、19、21、22），共 14 个控制器文件。
- 22 个模型的 `ysm.json` 均无 `files.player.physics`，源目录无 physics 文件（physics 为 0）。
- 确定性：`01_taisho_maid`、`07_jk`、`22_elf` 重编译 sha256 与 `samples/mxc/` 既有样本完全一致；`default` 重编译（经 harness）亦逐字节一致（`4542e631…3735f`）。

### 内置 misc 4 个模型（额外样本）

源码 `recon/ysm-src/src/main/resources/assets/ysm/builtin/misc/` 下 4 个模型经 harness `--recompile` 编译至 `samples/mxc-misc/` 并完成对账：`misc_1_alex` 315 程序、`misc_2_steve` 315、`misc_3_default_boy` 307、`misc_4_default_controllers` 879（带 1 个控制器），全部 0 失败、骨骼 100% 匹配。

---

## 4. 复杂用例（physics / user_functions / controller）

详见 `work/cases/CASES.md` 与 `work/cases/cases_report.json`、验证脚本 `work/cases/verify_cases.py`。三个用例源在 `work/cases/<case>/`，产物在 `samples/mxc-cases/`，编译日志 `work/cases/logs/`。

### 4.1 functions_case — 通过
- 源：`functions/my_func.molang`、`functions/@player_init.molang`、`functions/姿态调整@player_init.molang`；在 `extra` 动画指令里调用 `fn.my_func(2.0, 3.5)`、`fn.my_func(v.roaming.func_result, 1.0)`。
- 编译：modelId `hash:02a2b3df…3eb1`，368,362 B，sha256 `7cefd1e6…6c22e`，diagnostics 0。
- 解码：StringData 3 个用户函数字节码全部反编译成功，与源码归一化一致：
  - `my_func` → `v.func_sum = args[0] + args[1]; return v.func_sum;`
  - `@player_init` → `v.init_flag = 1; return v.init_flag;`
  - `姿态调整@player_init` → `v.pose_offset = args[1] * 0.5; return v.pose_offset;`
  - 动画指令反编译：`v.roaming.func_result = fn.my_func(2, 3.5); v.roaming.func_double = fn.my_func(v.roaming.func_result, 1);`
- 规则发现：词法只把 ASCII 标识符识别为 `fn.<name>` 可调用名；`@xxx` 前缀为空不建立可调用符号、中文名走 SHA-256 哈希符号（`ysm.user-function:f_<hex>`），二者**只能定义落盘、不能以 `fn.…` 调用**。内置 14 个函数中 `@player_ctrl_pre_main` 属此类，其余非 `@` 前缀（如 `car_stuff@player_ctrl_parallel_6` 前缀 `car_stuff` 为标识符）可用哈希符号。

### 4.2 controller_case — 通过
- 源：`controller/case_demo.animation_controllers.json`，控制器 `player.case_demo`，3 状态 default/alert/relaxed。
- 编译：modelId `hash:788c8522…b5ef`，368,449 B，sha256 `a71ad2f1…b84ac`，diagnostics 0。
- 解码：1 控制器 / 3 状态；on_entry 3、on_exit 1、transitions 4、animations 4 = 12 段程序全部反编译成功（0 失败）。`sound_effects`（alert→`def1`）与 `blend_transition`（linear 0.25 / 关键点 0.5→1.0 / linear 0.4）均落盘。示例：`q.is_sneaking && ctrl.idle && !ctrl.playing_extra_animation`、`q.all_animations_finished || !q.is_sneaking`。

### 4.3 physics_case — 本快照编译链阻断（不落盘）
- 源：复制 default 并加 `physics/main.json`（`ysm.json` `files.player.physics = "physics/main.json"`）：1 个 `MODE_0_BONE` NONE 锚（UpperBody）、2 个 `MODE_1_PHYSICS` 动态体（球 `pendulum_head` r=0.22/mass=1.5、胶囊 `hanging_capsule` r=0.08 half_height=0.18）、2 条关节（SWING_TWIST+STIFFNESS、CONE+FREQUENCY）、1 条距离约束；3 处 Molang 字符串参数（如 `0.05 + 0.01 * math.sin(query.anim_time * 60)`）。
- 编译成功、diagnostics=0，modelId `hash:43e9ee6e…69b6`，368,082 B，但产物 player `ModelData`（blob-3）顶层字段只有 `{1:2, 2:12}`（geo_models / animation_files），**无字段 4 physics**。
- 证据链（对 `samples/ysm-3.0-snap2-forge+mc1.20.1.jar` 静态检查）：
  1. jar 内 `PlayerModelFiles.class` 字段只有 `model / animation / animationControllers / texture / soundPath`，无 `physics`；
  2. `ModelDataProto.class` 只有 `geoModels / animationFiles / animationControllers` 三个 map，无 physics map；
  3. jar 内不存在 `PhysicsModelProto / PhysicsRigidBodyProto / PhysicsJointProto` 等序列化类（`unzip -l | grep -i physics` 仅命中 `client/animation/physics/*` 运行时物理管理器，与落盘定义无关）；
  4. dev 分支源码（`recon/ysm-src`，2026-12-16 合并提交 `9f11443`）已有 `PhysicsRawParser` 等，但 release `3.0-snapshot1` 的 jar（文件时间 2026-12-07）早于该功能；GitHub releases 查询只有 `3.0-snapshot1` 这一个 3.0 发布。
- 结论：physics 负载**无法在当前公开构建进入 `.mxc`**；源用例、解码侧 `mxc_tool.parse_physics()` 与 `verify_cases.py` 已就绪，待含 `PhysicsModelProto` 的新构建可直接复跑。

---

## 5. 自动 harness 与全量对账结果（30 个模型）

工具：`work/harness/harness.py`（用法见 `work/harness/README.md`）。流程：`compile_model`（官方 `MxcCompile`）→ `decode_mxc`（`mxc_tool` 容器/proto + `semaw_dec` 反编译全部程序，含动画/控制器/用户函数/physics sources）→ `run_ysmp`（本机编译的 YSMParser v0.4.1）→ `compare_models`（源 vs 还原几何）。`work/mxc_tool.py` 新增 `parse_physics()`（解析 PhysicsModel 的 gravity、rigid_bodies、joints、distance_joints、sources 及 program），`work/batch_decode.py` 的 `iter_programs` 增加 physics sources 输出。

**全量合计（30 个模型 = default + 22 wine_fox + 4 misc + 3 cases）**：

| 指标 | 合计 |
|---|---:|
| 模型数 / 编译成功 | 30（22 个 wine_fox + 4 misc + 3 cases 为本轮新编译；default 复用首轮样本，重编译验证确定性） |
| Semaweave 程序槽解码 | **29,259 / 29,259（0 失败）** |
| 程序类别（槽位） | 动画 28,552；控制器 640；用户函数 67（按 target 计槽；去重后真实用户函数 14 内置 + 3 用例 = 17 个） |
| 几何文件对照 | 全部同名文件（main/arm 及 projectile/vehicle 模型） |
| 骨骼（common） | 5,962 / 5,962；`parent` 5,962/5,962；`pivot≤0.02` 5,962/5,962；`rot≤0.5°` 5,962/5,962；每骨 cube 数 5,962/5,962 |
| cube 总数 | 还原 23,921 / 源 23,921（逐模型完全一致） |
| cube `size` 命中（0.1 舍入多重集） | 19,451 / 23,921 = 81.3% |
| cube `rotation` 命中 | 19,822 / 23,921 = 82.9% |
| cube `origin` 命中 | 7,648 / 23,921 = 32.0% |
| cube per-face `uv` 命中 | 16,583 / 20,955 = 79.1%（box-uv 2,966 个 cube 无逐面信息，不计入分母） |
| 带 user_functions 的样本 | 真实内置 3 个（15/18/21，共 14 个函数）+ `functions_case`（3 个） |
| 带控制器的样本 | 内置 10 个模型 / 14 个控制器 + misc_4_default_controllers（1）+ controller_case（1） |
| physics | 0（见 §4.3） |

**单模型明细（节选；完整表见 `work/harness/out/summary.md`，30 行）**：

| 模型 | 程序（解码/失败） | 骨骼 | cube 还原/源 | size 命中 | rot 命中 | origin 命中 | uv 命中 |
|---|---:|---|---:|---:|---:|---:|---:|
| default | 1388 / 0 | 89/89 | 419/419 | 373 | 393 | 201 | 383/409 |
| wine_fox_01_taisho_maid | 881 / 0 | 238/238 | 753/753 | 500 | 648 | 158 | 134/231 |
| wine_fox_07_jk | 797 / 0 | 121/121 | 347/347 | 321 | 315 | 104 | 315/347 |
| wine_fox_22_elf | 1449 / 0 | 247/247 | 565/565 | 430 | 471 | 161 | 472/564 |
| wine_fox_08_sta | 871 / 0 | 534/534 | 4559/4559 | 4187 | 3559 | 1644 | 3242/4555 |
| wine_fox_14_momo（最大 3.41 MB） | 1092 / 0 | 313/313 | 557/557 | 351 | 513 | 136 | 66/66 |
| wine_fox_15_kluonoa（4 个 fn） | 1764 / 0 | 283/283 | 1196/1196 | 917 | 1002 | 493 | 988/1196 |
| wine_fox_18_wedding（9 个 fn） | 1179 / 0 | 374/374 | 1933/1933 | 993 | 1178 | 347 | 1150/1933 |
| wine_fox_21_saint（1 个 fn） | 1176 / 0 | 212/212 | 818/818 | 607 | 583 | 164 | 557/798 |
| functions_case | 1413 / 0 | 89/89 | 419/419 | 373 | 393 | 201 | 383/409 |
| controller_case | 1400 / 0 | 89/89 | 419/419 | 373 | 393 | 201 | 383/409 |
| physics_case（无 physics 落盘） | 1388 / 0 | 89/89 | 419/419 | 373 | 393 | 201 | 383/409 |

**忠实解读**：
- 骨骼级依然 100% 精确（包括新增的 26 个几何、5,962 根骨骼样本），再次确认“骨骼 pivot/rotation/parent 保留、被擦除的是 cube 级”。
- cube 级：size 81.3%、rotation 82.9% 的“逐字 0.1 舍入命中”是保守下界（还原误差常落在 0.1 舍入边界两侧，比如 1.80002 vs 1.8 命中，而 27.33544 vs 27.3 落空）；与首轮“default main 172/172、origin 97/172”口径一致。origin 命中 32.0% 说明**旋转 cube 的 origin/pivot 在复杂模型上大面积不唯一**（旋转后 AABB 反推质心漂移），比首轮仅 4 个样本的结论更稳固。
- 真实语料 opcode 覆盖 14/18：新增 `Block 233`、`Control 149`、`Index 28`、`Member 294`（来自 15/18/21 的 `.molang` 用户函数与复杂控制器）；仍缺 `Math`、`Loop`、`ForEach`、`WithContext`（前两者仅在 `route-53-semaweave` 合成 IR 中验证过 Math）。

---

## 6. 复现命令

```bash
cd <repo-root>

# wine_fox 全量编译（22 个）+ 统计
python3 work/compile_all.py
# 或在已有 mxc 时逐模型重编译验证：
python3 work/harness/harness.py run --name default --src work/models/assets/ysm/builtin/default \
  --mxc samples/mxc/default.mxc --ysmp-out work/harness/ysmp/default --recompile

# 全量 harness（baseline 4 复用 work/ysmp-out；wine_fox 22、cases 3 重新跑 YSMParser；misc 4 见 README）
python3 work/harness/harness.py corpus --corpus work/harness/corpus_baseline.json --out work/harness/out
python3 work/harness/harness.py corpus --corpus work/harness/corpus_winefox.json --out work/harness/out
python3 work/harness/harness.py corpus --corpus work/harness/corpus_cases.json  --out work/harness/out
python3 work/harness/harness.py summary --out work/harness/out

# 用例解码验证（physics / functions / controller）
python3 work/cases/verify_cases.py
```

---

## 7. 局限与后续

1. **Windows 三项未做**：Blockbench 可加载性、路线②真机动态追踪、IDA 看 dll——均阻塞在 Organizer 无法切入 Windows 设备环境；需 MainAgent 接管。材料：`https://aka.doubaocdn.com/s/AhhdTrmDox`（ysmp-out + samples/mxc 打包），YSM jar 官方 URL 见 §2。
2. **physics 仍无真实 `.mxc` 样证**：3.0-snapshot1 的公开 jar 没有 physics 解析/落盘；dev 源码已有，待新构建出现后复跑 `work/cases/physics_case` 即可。
3. **样本覆盖**：30 个模型均出自官方内置（default + wine_fox 22 + misc 4）与基于 default 改造的 3 个用例；仍无“野生作者导出的 mxc”，亦无 Mode 2 物理链（如未来构建支持）与嵌套复杂 controller 之外的语料。
4. **仍无像素级验证**：Linux 无 Blockbench/Minecraft，cube 级只做参数多重集对账，不等于视觉等价。
5. **`fn` 非标识符名不可调用**：`@xxx` 前缀函数与中文名函数只能落盘不能以 `fn.…` 调用（前端词法/符号规则），已在用例报告说明。

---

## 8. 本轮新增产物清单（均在本仓库根目录下）

| 路径 | 内容 |
|---|---|
| `REPORT-round2.md` | 本报告 |
| `samples/mxc-all/`（22 个 `wine_fox_*.mxc` + `SHA256SUMS`） | wine_fox 全量编译产物，19,171,933 B |
| `samples/mxc-misc/`（4 个 `misc_*.mxc`） | 内置 misc 编译产物 |
| `samples/mxc-cases/`（`physics_case.mxc`、`functions_case.mxc`、`controller_case.mxc`） | 三个用例产物 |
| `work/compile_all.py` | wine_fox 批量编译脚本（可重复执行） |
| `work/out/compile_all_winefox.json` / `.md` | 编译统计与诊断原文 |
| `work/cases/`（`physics_case/`、`functions_case/`、`controller_case/`、`logs/`、`CASES.md`、`cases_report.json`、`verify_cases.py`） | 用例源、日志、报告、验证脚本 |
| `work/mxc_tool.py` | 新增 `parse_physics()`、`strip_model_data_for_json()`；`parse_model_data` 的 physics 改为结构化解析 |
| `work/batch_decode.py` | `iter_programs` 增加 physics sources |
| `work/harness/harness.py`、`README.md`、`corpus_baseline.json`、`corpus_winefox.json`、`corpus_cases.json` | 自动 harness 与清单 |
| `work/harness/out/<name>.json`（30 个）、`summary.json`、`summary.md`、`*.compile.log` | 全量对账结果与汇总 |
| `work/harness/ysmp/<name>/` | 本轮 YSMParser 还原工程（22 wine_fox + 4 misc + 3 cases） |
| `handoff-win/ysm-ysmp-out.zip`（已上传 `https://aka.doubaocdn.com/s/AhhdTrmDox`） | 发往 Windows 侧的材料包 |
| `REPORT.md`（已加第二轮指引） | 总报告 |

---

## 9. 来源

- 官方仓库/发布：https://github.com/YesSteveModel/YesSteveModel （release `3.0-snapshot1`：`ysm-3.0-snap2-forge+mc1.20.1.jar`）
- 规范与 proto：`recon/ysm-src/docs/standards/asset-container.md`、`docs/standards/model-schema/assets-and-validation.md`、`src/main/proto/**`
- YSMParser：https://github.com/OpenYSM/YSMParser （v0.4.1 源码本机编译）
- 参考文章：https://cubk.cn/articles/lifting-ysm-mxc-format
- bc 工具链（Windows 侧待用）：https://github.com/StarsailsClover/MCDebugLauncher 、https://github.com/NDBlockConnect/BCDebugJavaAgent 、https://github.com/NDBlockConnect/Despotes