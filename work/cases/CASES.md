# YSM 3.0 `.mxc` 逆向闭环补样 —— 复杂用例报告（physics / user_functions / controller）

> 生成时间：2026-12-21（Asia/Shanghai）；roundtrip_case v2 更新：2026-12-23
> 工作目录：`/home/user/Doubao/chats/38460589109225474`
> 本报告对应机器可读数据：`work/cases/cases_report.json`；独立解码脚本：`work/cases/verify_cases.py`。

## 1. 结论速览

| 用例 | 编译 | modelId | 大小 (B) | sha256 (前 16) | `.mxc` 负载解码结果 |
|---|---|---|---|---|---|
| `physics_case` | 成功，diagnostics=0 | `hash:43e9ee6ec5af44c1265e2fdbf2954a7e349376ecd3716bd656da1d9482ea69b5` | 368082 | `d2234260b022d6bc` | **未承载 physics**：player ModelData 无字段 4(physics)，physics map 为空（见 §3.3 阻断证据） |
| `functions_case` | 成功，diagnostics=0 | `hash:02a2b3dfad05e82cacb7a38127b4a64692b4861f07620077017604e419953eb1` | 368362 | `7cefd1e6990b292d` | **通过**：StringData 落盘 3 个用户函数，字节码全部反编译成功且与源码归一化一致；`fn.my_func(...)` 调用出现在被汇编的 `extra` 动画时间线指令中 |
| `controller_case` | 成功，diagnostics=0 | `hash:788c85227cda2e2fee9fab19084bf231f7da5479bb78ebcddbb0c7397162b5ef` | 368449 | `a71ad2f1b14fadd6` | **通过**：1 个控制器、3 个状态；on_entry/on_exit/transitions/animations 共 12 段程序全部反编译成功；sound_effects、blend_transition 均落盘 |

**一句话结论**：functions、controller 两类负载已在官方无头编译链下端到端编译并被现有 Python 工具解码验证；physics 类负载在本快照编译链上**无法进入 `.mxc`**——已按 `PhysicsRawParser`/`PhysicsDefinitionValidator` 规则构造源并保留日志，但打包链不读取、也不落盘物理定义（证据见 §3.3）。

> 后续（2026-12-21）：已从 `dev/1.20`（`9f11443`，snap4 源码）手工编译子集复跑同一 `physics_case`，确认 `.mxc` 的 player ModelData 字段 4 落盘 `physics.main`，详见 §9 与 `CASES-physics-snap4.md`。

## 2. 工具链、目录与约束

### 2.1 编译命令（官方无头链）

```bash
CP="work/driver/out:samples/ysm-3.0-snap2-forge+mc1.20.1.jar:$(ls work/libs/*.jar | tr '\n' ':')"
tools/jdk-21.0.13.1+2/bin/java -cp "$CP" MxcCompile <源目录> <临时输出目录> work/native/META-INF/native/libysm.so
```

产物：临时输出目录下 `<hash>.mxc`；本次归置到 `samples/mxc-cases/<case>.mxc`。

### 2.2 解码工具（未改动）

- `work/mxc_tool.py`：容器 / 清单 / ModelData / StringData / physics / controller 线格式解析（`parse_container`、`find_chunk`、`parse_manifest`、`parse_model_data`、`parse_string_data`、`parse_physics`、`parse_controller_file`）。
- `work/semaw_dec.py`：Semaweave 字节码解码 + 反编译（`decode_program`、`decompile`、`collect_opcodes`）。
- 流程参考 `work/batch_decode.py`。

### 2.3 约束遵守情况

- 未修改：`recon/ysm-src`、`samples/mxc`、`work/mxc`、`work/models`、`work/libs`、`work/driver`、`work/mxc_tool.py`。
- 新增文件仅落在：`work/cases/`、`samples/mxc-cases/`；编译中间产物在 `work/mxc-cases-tmp/`。

## 3. 用例一：`physics_case`

### 3.1 源构造

- 底模：完整复制 `work/models/assets/ysm/builtin/default/`（main/arm 模型、贴图、ysm.json、全部动画保留）。
- 新增物理定义：`work/cases/physics_case/physics/main.json`。
- 引用：`ysm.json` 的 `files.player.physics = "physics/main.json"`（字段名依据 `PlayerModelFiles.java`：`@SerializedName("physics") public String physics;`，单值路径字符串）。

源侧计划负载（按 `PhysicsRawParser` 接受字段白名单与 `PhysicsDefinitionValidator` 静态约束构造）：

| 类型 | 名称 | 模式 | 形状 | 绑定骨 | 关键参数 |
|---|---|---|---|---|---|
| 刚体（锚） | `anchor_torso` | `MODE_0_BONE` | `NONE` | `UpperBody` | 纯动画锚点，无质量 |
| 刚体（动态） | `pendulum_head` | `MODE_1_PHYSICS` | `SPHERE` r=0.22 | `Head` | mass=1.5；`linear_damping` 为 Molang 表达式；angular_damping=0.2；friction=0.4；restitution=0.25 |
| 刚体（动态） | `hanging_capsule` | `MODE_1_PHYSICS` | `CAPSULE` r=0.08，half_height=0.18 | `LeftArm` | mass=0.8；linear_damping=0.12；angular_damping=0.15；friction=0.35 |
| 六自由度关节 | `neck_ball_joint` | 连接 anchor_torso ↔ pendulum_head，锚骨 `UpperBody` | `SWING_TWIST`（twist ±45°，swing_y ±30°，swing_z ±25°） | `STIFFNESS` 弹簧（linear_stiffness [0,40,0]，angular_stiffness [2,2,2]，轴阻尼齐全） |
| 六自由度关节 | `arm_cone_joint` | 连接 anchor_torso ↔ hanging_capsule，锚骨 `UpperBody` | `CONE`（twist ±20°，cone_half_angle 35°） | `FREQUENCY` 弹簧（linear/angular frequency_hz 与 damping_ratio 齐全） |
| 距离约束 | `head_distance_link` | anchor_torso ↔ pendulum_head | min/max 距离均为 Molang 字符串；`STIFFNESS` 弹簧 stiffness=25，damping=0.8 |

Molang 字符串驱动的参数（在源码中将生成 `PhysicsSource` 程序）：

| 位置 | 字段 | 表达式 |
|---|---|---|
| `rigid_bodies[pendulum_head]` | `linear_damping` | `0.05 + 0.01 * math.sin(query.anim_time * 60)` |
| `distance_joints[head_distance_link]` | `min_distance` | `0.1` |
| `distance_joints[head_distance_link]` | `max_distance` | `0.55` |

### 3.2 编译结果

- `modelId=hash:43e9ee6ec5af44c1265e2fdbf2954a7e349376ecd3716bd656da1d9482ea69b5`
- `diagnostics=0`，`ms=4171`（日志：`work/cases/logs/physics_case.log`）。
- 产物：`samples/mxc-cases/physics_case.mxc`，368082 B，sha256 `d2234260b022d6bc4804dcd9bfb431d7fcbe723379a01854199af4c4d72fd076`。

### 3.3 解码验证：physics 负载未进入 `.mxc`（阻断证据）

对 player target 的 ModelData blob（`blob-3`）做 proto 线格式粗解析：

- 顶层字段计数：`{1: 2, 2: 12}` —— 仅字段 1(`geo_models`)、字段 2(`animation_files`)；**无字段 4(`physics`)**。
- `ModelData.physics` map 键为空：`physics_main_present=false`。
- 基线完整性：`geo_models=[main, arm]`；`animation_files` 12 个白名单动画文件均在（`main/arm/extra/tac/carryon/parcool/swem/slashblade/tlm/immersive_melodies/irons_spell_books/fp_arm`）。

证据链（均来自对 `samples/ysm-3.0-snap2-forge+mc1.20.1.jar` 的静态检查）：

1. `PlayerModelFiles.class` 字段仅：`model / animation / animationControllers / texture / soundPath`，**没有 `physics` 字段**——gson 解析 `files.player.physics` 时直接丢弃。
2. `ModelDataProto.class` 仅三个 map：`geoModels / animationFiles / animationControllers`，**没有 physics map**。
3. jar 内不存在 `PhysicsModelProto / PhysicsRigidBodyProto / PhysicsJointProto` 等序列化类（`unzip -l | grep -i physics` 仅命中 `client/animation/physics/*` 运行时动画物理管理器，与落盘定义无关）。
4. 解码 `blob-3` 顶层字段无 4；其余 zstd blob（projectile/vehicle/strings）结构也不含 `PhysicsModel`（字段 2/3/4/5 组合）。

> 结论：该快照编译链**既不读取 `files.player.physics`，也不落盘物理定义**。源 `physics/main.json` 已按 `PhysicsRawParser` 接受字段与 `PhysicsDefinitionValidator` 约束编写；但在本链路上 physics 端到端解码无法验证。若后续换到包含 physics 解析/序列化的构建，可用同一 `verify_cases.py` 直接复跑校验。

### 3.4 遗留与建议

- 需在含 `PhysicsModelProto` 的构建中重新编译，再核对：rigid_bodies / joints / distance_joints / sources 数量，以及 `sources[].program.bytecode` 反编译 Molang（proto 字段：`PhysicsModel` 1 gravity、2 rigid_bodies、3 joints、4 distance_joints、5 sources；`PhysicsSource` 1 program、2 quantity、3 targets）。
- 本用例未使用 Mode 2（父支点锚点校验最复杂）；如后续补 Mode 2，需满足父支点容差 0.00001 m 的静态检查。
- **更新（2026-12-21）**：在 `dev/1.20`（`9f11443`）snap4 源码的手工编译子集上复跑通过，已新增 `samples/mxc-cases/physics_case_snap4.mxc`；结果见 §9 与 `CASES-physics-snap4.md`。

## 4. 用例二：`functions_case`

### 4.1 源构造

- 底模：完整复制 `default`。
- 函数目录：`work/cases/functions_case/functions/`（默认 `functions` 目录，无需 `function_path`）。

| 文件名（落盘函数名） | 类型 | 函数体要点 | 是否可被 `fn.<name>(...)` 调用 |
|---|---|---|---|
| `my_func.molang` | 普通 ASCII 标识符 | `v.func_sum = args[0] + args[1]; return v.func_sum;` | 是（`fn.my_func(...)`） |
| `@player_init.molang` | 以 `@` 开头的非标识符名 | `v.init_flag = 1; return v.init_flag;` | 否（定义保留，见 §4.4） |
| `姿态调整@player_init.molang` | 中文非标识符名 | `v.pose_offset = args[1] * 0.5; return v.pose_offset;` | 否（定义保留，见 §4.4） |

- `fn` 调用落点：被白名单收录的 `extra` 动画时间线指令 `func_probe`：
  ```
  v.roaming.func_result = fn.my_func(2.0, 3.5);
  v.roaming.func_double = fn.my_func(v.roaming.func_result, 1.0);
  ```

### 4.2 编译结果

- `modelId=hash:02a2b3dfad05e82cacb7a38127b4a64692b4861f07620077017604e419953eb1`
- `diagnostics=0`，`ms=4000`（日志：`work/cases/logs/functions_case.log`）。
- 产物：`samples/mxc-cases/functions_case.mxc`，368362 B，sha256 `7cefd1e6990b292d75634fdbdc9da4c81bc8a2f39a7cfd55b6d605559c16c22e`。

### 4.3 解码验证（StringData → user_functions）

StringData blob（`strings_blob_id=26`，zstd）解析结果：

| 落盘名称 | body format | 字节码长度 | 反编译 Molang | 源码归一化比对 | 解码错误 |
|---|---|---|---|---|---|
| `@player_init` | 1 | 36 | `v.init_flag = 1; return v.init_flag;` | 一致 | 无 |
| `my_func` | 1 | 59 | `v.func_sum = args[0] + args[1]; return v.func_sum;` | 一致 | 无 |
| `姿态调整@player_init` | 1 | 56 | `v.pose_offset = args[1] * 0.5; return v.pose_offset;` | 一致 | 无 |

动画时间线中的 `fn` 调用（`extra` / `func_probe`，1 段指令程序，字节码 165 B）反编译：

```
v.roaming.func_result = fn.my_func(2, 3.5); v.roaming.func_double = fn.my_func(v.roaming.func_result, 1);
```

- 可调用 ASCII 标识符：`my_func`；不可调用名称：`@player_init`、`姿态调整@player_init`。
- 归一化规则：剥离 `//` 注释、折叠空白、去分号后小写比对（注释与字面浮点写法不参与比对）。

### 4.4 非标识符名为何只能定义、不能调用（前端规则）

- 词法分析（`MolangLexer`）只把 ASCII 字母 / 数字 / 下划线识别为 `IDENTIFIER`；CJK、`@` 不构成标识符。
- 符号化（`MolangNames.userFunctionSymbol`）：ASCII 标识符直接用原名；非标识符名取 UTF-8 字节做 SHA-256，符号为 `ysm.user-function:f_<hex>`。
- 调用绑定（`InterpretedExpressionPrograms.callableSymbol`）：文件名以 `@` 分隔，前缀为空（即 `@xxx`）时返回 `null`，不建立可调用符号；中文前缀则走哈希符号，但调用端无法用可输入的标识符写出 `fn.…`。
- 因此这两个函数体已落盘并可被解码，但在 Molang 里不可直接调用；与任务约定一致（"如无法调用则只保留定义也可，但需说明"）。

## 5. 用例三：`controller_case`

### 5.1 源构造

- 底模：完整复制 `default`。
- 新增控制器：`work/cases/controller_case/controller/case_demo.animation_controllers.json`。
- 注册：`ysm.json` 的 `files.player.animation_controllers = ["controller/case_demo.animation_controllers.json"]`。

控制器 `player.case_demo`，`initial_state=default`，共 3 个状态：

| 状态 | animations | on_entry | on_exit | transitions | blend_transition |
|---|---|---|---|---|---|
| `default` | `idle` | `v.roaming.ctrl_state = 0;` `v.roaming.alert = 0;` | — | → `alert`：`q.is_sneaking && ctrl.idle && !ctrl.playing_extra_animation`；→ `relaxed`：`v.roaming.next_pose == 2 && ctrl.idle && !ctrl.playing_extra_animation` | 线性 0.25 |
| `alert` | `walk`（条件 `ctrl.playing_extra_animation`）、`idle`（条件 `true`） | `v.roaming.ctrl_state = 1;` `v.roaming.alert = 1;` | `v.roaming.alert = 0;` | → `default`：`q.all_animations_finished || !q.is_sneaking` | 关键点 `{0.0:0.0, 0.5:1.0}` |
| `relaxed` | `idle` | `v.roaming.ctrl_state = 2;` | — | → `default`：`q.all_animations_finished || v.roaming.next_pose != 2` | 线性 0.4 |

附加字段：`sound_effects`（alert 状态 `def1`）、复合 Molang 转移条件（`&&` / `||` / `!`）、动画条件对象 `{"walk": "…"}`、`blend_transition` 关键点与线性长度两种形态。

### 5.2 编译结果

- `modelId=hash:788c85227cda2e2fee9fab19084bf231f7da5479bb78ebcddbb0c7397162b5ef`
- `diagnostics=0`，`ms=3964`（日志：`work/cases/logs/controller_case.log`）。
- 产物：`samples/mxc-cases/controller_case.mxc`，368449 B，sha256 `a71ad2f1b14fadd68d82fdf9867cca7c0d927f4fdfb9929236b4fc94b5bd84ac`。

### 5.3 解码验证（animation_controllers）

- 控制器文件数：1；控制器 `player.case_demo`，默认状态 `default`，**状态数 3**。
- 程序统计：`on_entry=3`、`on_exit=1`、`transitions=4`、`animations=4`；**反编译成功 12，失败 0**。
- 附加负载落盘情况（原始 proto 直读，字段 8 sound_effects / 字段 6 blend_transition）：

| 状态 | sound_effects | blend_transition |
|---|---|---|
| `default` | `[]` | linear_length=0.25 |
| `alert` | `["def1"]` | points=[(0.5, 1.0)]（linear_length 缺省） |
| `relaxed` | `[]` | linear_length=0.4 |

示例反编译 Molang（节选）：

| 状态 | 类型 | 目标 | 反编译文本 |
|---|---|---|---|
| `default` | transition | → `alert` | `q.is_sneaking && ctrl.idle && !ctrl.playing_extra_animation;` |
| `default` | transition | → `relaxed` | `v.roaming.next_pose == 2 && ctrl.idle && !ctrl.playing_extra_animation;` |
| `default` | on_entry | — | `v.roaming.ctrl_state = 0; v.roaming.alert = 0;` |
| `alert` | animation | `walk` | `ctrl.playing_extra_animation;` |
| `alert` | animation | `idle` | `true;` |
| `alert` | transition | → `default` | `q.all_animations_finished || !q.is_sneaking;` |
| `alert` | on_entry | — | `v.roaming.ctrl_state = 1; v.roaming.alert = 1;` |
| `alert` | on_exit | — | `v.roaming.alert = 0;` |
| `relaxed` | transition | → `default` | `q.all_animations_finished || v.roaming.next_pose != 2;` |
| `relaxed` | on_entry | — | `v.roaming.ctrl_state = 2;` |

> 说明：控制器 `on_entry/on_exit` 多条指令在汇编时按 `mergeInstructions` 合并为单段程序；反编译以 `; ` 连接，与源语句一一对应。

## 6. 遇到的坑与解决

1. **自定义 animation 文件被汇编白名单丢弃**
   - 现象：最初把 `fn` 调用放在新建的 `animations/funcs.animation.json` 并在 `ysm.json` 注册 `animation.funcs`，编译后 ModelData 里查无此文件。
   - 根因：汇编器只遍历 `PLAYER_MAIN_ANIMATION_TYPES` 白名单（`main/arm/fp_arm/extra/tac/carryon/parcool/swem/slashblade/tlm/immersive_melodies/irons_spell_books`），自定义键不被读取（`RawModelAssembler.java` 第 256–274 行）。
   - 解决：把探针动画 `func_probe` 注入被白名单收录的 `extra.animation.json` 时间线指令，`fn` 调用随即进入编译产物并解码成功。

2. **非标识符函数名无法从 Molang 调用**
   - 现象：中文 / `@` 前缀函数名若尝试 `fn.姿态调整(...)`，前端词法不识别为标识符。
   - 根因：见 §4.4。
   - 解决：保留定义（落盘 StringData 并可解码），不在动画/控制器中编写不可调用的 `fn.` 引用；报告中明确标注可调用 / 不可调用分组。

3. **physics 负载在快照链上不落盘**
   - 现象：`files.player.physics` 已引用，编译 diagnostics=0，但解码 ModelData 无 physics 字段。
   - 根因：本快照 jar 的 `PlayerModelFiles` / `ModelDataProto` 均无 physics 槽位，也无 physics 序列化类（§3.3 证据链）。
   - 解决：源按 `PhysicsRawParser`/`PhysicsDefinitionValidator` 规则构造并保留日志；如实报告该类负载在本链上无法端到端验证，未伪造解码结果。后续在含 physics 落盘逻辑的 `dev/1.20` snap4 源码上手编子集复跑成功（§9）。

4. **proto 直读时的两个解析细节**
   - `blend_transition` 关键点为 repeated 子消息；空子消息（默认值被裁剪）需跳过，避免对 `None` 解包 f32。
   - `sound_effects` 在 StateProto 为字段 8（`parse_controller_file` 未暴露），需按原始 proto 字段补齐。

## 7. 产物绝对路径清单

### 7.1 编译产物（`.mxc`）

- `./samples/mxc-cases/physics_case.mxc`
- `./samples/mxc-cases/functions_case.mxc`
- `./samples/mxc-cases/controller_case.mxc`
- `./samples/mxc-cases/physics_case_snap4.mxc`（snap4 源码子集复跑产物）
- `./samples/mxc-cases/preview_case.mxc`（带 thumbnail 的 admission 修复样本）
- `./samples/mxc-cases/roundtrip_case.mxc`（YSMParser 0.4.1 还原 → lime 改色 → MxcCompile 重打包样本）

### 7.2 源用例（`work/cases/`）

- 物理用例源：`./work/cases/physics_case/`
  - 物理定义：`…/physics/main.json`；清单：`…/ysm.json`；模型/动画/贴图：复制自 `default`。
- 函数用例源：`./work/cases/functions_case/`
  - 函数：`…/functions/my_func.molang`、`…/functions/@player_init.molang`、`…/functions/姿态调整@player_init.molang`；探针动画：`…/animations/extra.animation.json`（`func_probe`）。
- 控制器用例源：`./work/cases/controller_case/`
  - 控制器：`…/controller/case_demo.animation_controllers.json`；清单：`…/ysm.json`。

### 7.3 报告、脚本与日志

- 机器可读报告：`./work/cases/cases_report.json`
- 独立解码/校验脚本：`./work/cases/verify_cases.py`（`verify_roundtrip` 负责 roundtrip_case）
- roundtrip 准备脚本：`./work/cases/prepare_roundtrip.py`
- 编译日志：
  - `./work/cases/logs/physics_case.log`
  - `./work/cases/logs/functions_case.log`
  - `./work/cases/logs/controller_case.log`
  - `./work/cases/logs/physics_case_snap4.log`
  - `./work/cases/logs/physics_probe_snap4.log`
  - `./work/cases/logs/preview_case.log`
  - `./work/cases/logs/preview_admission_probe.log`
  - `./work/cases/logs/preview_windows_catalog.log`
  - `./work/cases/logs/preview_windows_render.log`
  - `./work/cases/logs/roundtrip_prepare.log`
  - `./work/cases/logs/roundtrip_case.log`
  - `./work/cases/logs/roundtrip_admission_probe.log`
  - `./work/cases/logs/roundtrip_windows_catalog.log`
  - `./work/cases/logs/roundtrip_windows_render.log`
- roundtrip 实机截图：`./screenshots/runtime/roundtrip_case_search.png`、`roundtrip_case_shift_tooltip.png`、`roundtrip_case_selected_gui.png`、`roundtrip_case_world.png`
- 编译中间目录：`./work/mxc-cases-tmp/`（各用例子目录，各含 staged `<hash>.mxc`）。

## 8. 补充：opcode_case（2026-12-21）

补齐真实编译产物缺失的 3 个 Semaweave 节点 **Loop / ForEach / WithContext**，真实编译链覆盖 14/18 → **17/18**（仅 Math 仍为前端不可达，由合成 IR 验证）。详见 `work/cases/CASES-opcode.md`；产物 `samples/mxc-cases/opcode_case.mxc`（368,863 B，sha256 `8cc33236dbf8f447337b1f5ef51d124e3621d0c0483b73dd1c446aadb0263a2e`）。

## 9. 补充：physics_case 在 snap4 源码链复跑（2026-12-21）

公开 `3.0-snapshot1` 仍只有旧 jar；但 `dev/1.20`（HEAD `9f11443`，`mod_version=3.0-snap4-forge+mc1.20.1`）已实现 `ModelData.physics = 4` map 与 `RawModelAssembler → putPhysics("main", ...)`。因 Gradle 在 `:createMinecraftArtifacts` 解析 `net.neoforged:neoform-runtime:2.0.31` 时遭 `maven.neoforged.net` 503 阻塞，改用 protoc + quickbuf 生成 snap4 proto，重定位包名并手工编译 parser/schema/vfs/expression 子集（113 个源文件）后，以同一 `MxcCompile` 入口重编 `work/cases/physics_case`。

- 产物：`samples/mxc-cases/physics_case_snap4.mxc`，368,555 B，sha256 `fcd2060c66ac93cb04f0684d9994fe14552ed6101a2d249577eca6724eb5475e`；modelId `hash:7733420e13c0a9868c9284f6b3f0389717a2eb128aac872f29f9752154bfb972`；两次编译逐字节一致。
- 解码：player ModelData 顶层字段 `{1:2, 2:12, 4:1}`；`physics.main` 含 gravity `[0,-9.81,0]`、3 rigid_bodies、2 joints、1 distance_joint、3 sources；3 段字节码反编译为 `0.05 + 0.01 * math.sin(q.anim_time * 60);`、`0.1;`、`0.55;`。
- 旧产物 `samples/mxc-cases/physics_case.mxc` 保留为公开 snapshot1 阻断基线；新报告：`work/cases/CASES-physics-snap4.md`；机器可读数据：`work/cases/cases_report.json` → `cases.physics_case_snap4`。

## 10. 补充：preview_case —— 通过 DirectContainerAdmission 的 embedded preview 检查（2026-12-21）

Windows 实机拒收 `no embedded preview` 的根因已定位：`DirectContainerAdmission.requireEmbeddedPreview` 要求 `manifest.info.thumbnail_source != UNSPECIFIED` 且存在 `thumb-button` chunk。默认源 `ysm.json` 缺少 `properties.thumbnail`，所以官方无头编译链不会写预览。在 `work/cases/preview_case/ysm.json` 的 `properties` 增加 `"thumbnail": "avatar/gsl.png"` 后，用官方 snapshot1 链重编得到 `samples/mxc-cases/preview_case.mxc`（372,815 B，sha256 `e355bb976de3b1f556f0bbd368fe3fb6b7f53c370a00c03c7936c744151a3583`）：`manifest.info.thumbnail_source=1`，`thumb-button` chunk 为 AVIF 4668 B。用 snap2 jar 的 `ManagedContainer.openDirect` + `DirectContainerAdmission.requireEmbeddedPreview` 本地探针验证：旧 `physics_case.mxc` 被拒，`preview_case.mxc` 通过（ADMITTED）。随后在 Windows 实机 `ysm-trace-1201` 启动 MC 1.20.1 + Forge 47.3.0 + YSM snap2 复测：`YSM Catalog Scan 1` 只对旧 4 个样本报 `no embedded preview`，无 `preview_case.mxc` 错误；扫描后的 `catalog.sqlite` 的 `sources` 出现 `models/preview_case.mxc`（27 builtin + 1 = 28 条），`directories` 出现 `direct-inline-2/676ae49a...` 内联条目（7,131 B，含 `thumb-button` AVIF chunk）。随后在同一实例的 `New World` 中用 Alt+Y 打开 `PlayerModelScreen` 搜索 `preview`，Shift tooltip 核实卡片为 `File: local:preview_case.mxc` / `Hash: hash:cbb735...1634` 并左键点击选中：BCDebug 统计 `PlayerModelScreen.selectModel=1`、`ClientSelectionOwner.selectModel=1`、`begin=1`、`CurrentSelection.<init>=2`；点击后 10 秒内 `YSM Local Player Resource Worker` 加载 448 个类（含 17 个 `generated/v5/*` AOT 类）；约 45 分钟后 `CustomPlayerRenderer.renderReplacement=80100`、`AnimatableEntity.updatePose=80100`、`EntityExpressionRuntime.animationPassProjected=231912`，jstack Render thread 采到 `CustomPlayerRenderer.renderReplacement -> AnimatableEntity.updatePose -> tickAnimationNow -> EntityExpressionRuntime.animationPassProjected -> runBody -> AnimationProcessor.tickAnimation` 堆栈，确认该模型进入实际游戏渲染与 AOT 动画求值链。边界：最终窗口截图仍停留在模型选择界面（宿主终端占用前台导致注入输入无法关闭界面），且 `preview_case` 复用默认模型资源、外观与 Default 相同，故以运行时计数/日志/堆栈为证据。详见 `work/cases/CASES-preview.md`、`work/cases/logs/preview_windows_catalog.log` 与 `work/cases/logs/preview_windows_render.log`。

## 11. 补充：roundtrip_case v2 —— 真 `.mxc` 可逆还原、改色重打包、lang 修复与实机闭环（2026-12-23）

- **还原与修改**：YSMParser 0.4.1 从 `samples/mxc/default.mxc` 还原 44 文件源工程（`0.1.2-unstable`，`mixel/character`，28 chunks）；`work/cases/prepare_roundtrip.py` 将 `textures/default.png`、`textures/blue.png` 不透明像素重着色为亮 lime 渐变（保留 alpha），生成 256×256 `avatar/roundtrip.png`，写入 `ysm.json` 的 `metadata.name`/`metadata.tips`/`properties.thumbnail`，并同步重写 `lang/en_us.json`、`lang/zh_cn.json` 的 `metadata.name=RoundtripCase` 与自定义 tips（修复 v1 界面回落显示 Default 的问题）。
- **编译与解码**：官方无头 `MxcCompile` 编译 `diagnostics=0`、`ms=2394`，得到 `samples/mxc-cases/roundtrip_case.mxc`（387,789 B，sha256 `e5dea7610e36ac030593f573d4800ebd397a1c2b1ce546c343b77a7db27c1107`；modelId `hash:061daba68f78b9eb302bacaef968300e16705fdf3be8bc0e717f13fe347bbc68`；container `e78c8e9b92209d2b95f45bb0c79dd4f52884c99d8af8e841a3dff9898795c06c`；29 chunks；`thumbnail_source=1`；`thumb-button` AVIF 17,325 B，hash `36886bcf...`）。
- **admission**：`roundtrip_case.mxc` 与 `preview_case.mxc` 均 ADMITTED；`default.mxc` 以 `Direct model container has no embedded preview` 被拒。
- **Windows 实机**：`ysm-trace-1201`（MC 1.20.1 + Forge 47.3.0 + YSM snap2）启动 PID 39956。Catalog `sources=29`、`directories=3`；新增 `direct-inline-2/e78c8e9b...`（blob 7,307 B，含 `YSGP2 ... RoundtripCase ... thumb-button`）；`roundtrip_case` 无错误行，旧 4 个无 preview 对照仍被拒。游戏内搜索 `roundtrip` 返回 1 张亮绿色缩略图卡片；普通 tooltip 显示 `RoundtripCase` 与自定义 tips，Shift tooltip 追加 `File: local:roundtrip_case.mxc` 与匹配 Hash；选中后左预览为亮 lime 绿色；Esc 回世界（自然夜晚，未改世界时间/未开作弊）后左上角 HUD 模型与第一人称手臂均为亮 lime 绿色。
- **渲染证据**：选择窗口 11:28Z 新增 17 个唯一 `semaweave.generated.v5.*` AOT 类加载（root 组 `g80fce220b6d2e91a8bdbf4d0`、`g895d30ff846d60e35449b308`）；最终 `CustomPlayerRenderer.renderReplacement=12071`、`AnimatableEntity.updatePose=12071`、`EntityExpressionRuntime.animationPassProjected=33721`；jstack 捕获 Render thread 的 `AnimationParallelTicker.renderWorld` 世界渲染路径，未恰好捕获 `renderReplacement` 方法栈或活跃 YSM Worker 栈（不虚构栈捕获）。游戏 19:39:47 正常保存并导出后退出。
- **详见**：`work/cases/CASES-roundtrip.md`、`work/cases/logs/roundtrip_windows_catalog.log`、`work/cases/logs/roundtrip_windows_render.log`、`screenshots/runtime/roundtrip_case_{search,tooltip,shift_tooltip,selected_gui,world}.png`；机器可读数据 `work/cases/cases_report.json` → `cases.roundtrip_case`。

## 12. 补充：外部 Nopsil legacy `.mxc` 的 Windows YSM snap2 边界（2026-12-24）

- **原始样本**：Nopsil v1.4 `sekka_ysm_q.mxc`（作者导出，CC-BY-NC-SA-4.0），1,522,592 B，sha256 `961cb562a178b9b442613eb575e28a09254bbfafdf583100ac35a3397c47f926`；容器 `0.1.0-unstable`，schema `mixel/character`，9 chunks，199 个程序槽。
- **直接装入 snap2 的阻断**：放入 Windows `ysm-trace-1201\ysm\model\sekka_ysm_q.mxc` 后，MC 1.20.1 + Forge 47.3.0 + YSM `3.0-snap2` 的 Catalog Scan 报 `java.io.IOException: Container version is not supported: 0.1.0-unstable`（`AssetContainerReader.readVerifiedPreamble`），在 preview/渲染分支之前即拒收。
- **转换路径**：MXCLift `restore` 经 YSMParser 0.4.1 还原 12 文件源工程（models 3、animations 3、textures 2、controller 1、avatar 1；0.42 s）；官方 snap2 `MxcCompile` 重打包 `diagnostics=0`、`ms=5612`，产物 1,464,974 B，sha256 `f77fb263caae7b95dbd560807b1f1fc67e7bafe4f62b8b59dd5536a408e44ac1`，header `0.1.2-unstable`，`thumbnail_source=1`，modelId `hash:aea231c1892f48267f2e40cb8b57348382d10bb7b680074633e4df625dddd649`，container `2f73392cc8dda245168016d851dd6348435904381b212c077e87bd5935b04717`；独立 validate 为 `ok=true`、199/199 程序解码、0 失败。
- **Windows 实机**：替换为重打包文件后 Catalog Scan 不再报 `sekka` 错误；`catalog.sqlite` 的 `sources=30`，`models/sekka_ysm_q.mxc` 对应上述 model/container。干净重启后 `Alt+Y` 打开 `PlayerModelScreen`，卡片名 `影之诗·雪华`，tooltip 显示 Authors `Nopsil`、License `CC-BY-NC-SA-4.0`、`104 bones, 3341 cubes, 15476 faces, 1 textures`；点击后卡片高亮，左侧预览切换为完整模型；Esc 回 `New World` 后 HUD 与第三人称背面均显示该角色（未改世界时间/未开作弊；第三人称正面机位被树冠遮挡，未用作截图证据）。BCDebug 本次进程累计计数 `renderReplacement=19776`、`updatePose=19776`、`animationPassProjected=37554`。
- **边界与清理**：证明 MXCLift `restore` + snap2 `MxcCompile` 转换路径可从 `0.1.0-unstable` 得到 snap2 可准入/可选择/可渲染的 `0.1.2-unstable` 容器；不证明原始 0.1.0 二进制可直接被 snap2 接受。第三方样本、还原工程、重打包产物与截图不入库；验证后已从 Windows 实例和 VM 运行目录清理。详见 `work/cases/CASES-external-legacy.md`。
- **可复用 CLI（`mxclift migrate`）**：新增 `migrate` 子命令，把 YSMParser `restore`、官方 snap2 `MxcCompile` 重打包和独立 `validate` 串为一步，产物写到 `<out>/migrated/<name>.mxc`。在 Nopsil v1.4 / v1.3 / v1.2b 三个私有发布版上均通过：`0.1.0-unstable` → `0.1.2-unstable`，`diagnostics=0`，validate 分别 199/199、179/179、143/143 程序解码（legacy source 0、failed 0）；v1.4 产物 sha256 `f77fb263...` 与 Windows 实机验证过的二进制一致，v1.3 / v1.2b 仅做 VM 对账、未重复 Windows 实机启动。详见 `work/cases/CASES-external-legacy.md` §7。
