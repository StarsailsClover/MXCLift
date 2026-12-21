# YSM 3.0 `.mxc` 逆向闭环补样 —— physics_case 在含 `PhysicsModelProto` 的 snap4 源码链上复跑

> 生成时间：2026-12-21（Asia/Shanghai）
> 工作目录：`.`
> 对应机器可读数据：`work/cases/cases_report.json` → `cases.physics_case_snap4`；脚本：`work/cases/verify_cases.py`（`verify_physics_snap4`）。

## 1. 结论速览

| 指标 | 结果 |
|---|---|
| 原用例 | `work/cases/physics_case`（默认模型 + `physics/main.json`，源不改） |
| 复跑链 | YSM `dev/1.20` 源码（HEAD `9f11443`，`mod_version=3.0-snap4-forge+mc1.20.1`）的手工编译子集 + `MxcCompile` 流程 |
| 编译 | `diagnostics=0`，`ms=2223` |
| modelId | `hash:7733420e13c0a9868c9284f6b3f0389717a2eb128aac872f29f9752154bfb972` |
| 产物 | `samples/mxc-cases/physics_case_snap4.mxc`，368,555 B，sha256 `fcd2060c66ac93cb04f0684d9994fe14552ed6101a2d249577eca6724eb5475e` |
| 落盘结果 | player ModelData 顶层字段 `{1:2, 2:12, 4:1}`，**新增字段 4(`physics`) map，键 `main`** |
| physics.main 内容 | `gravity=[0,-9.81,0]`；3 个 rigid_bodies；2 个 joints；1 个 distance_joint；3 个 sources（Molang 程序反编译成功） |
| 复现性 | 连续两次编译产物逐字节一致（同 sha256、同 staged 文件名） |

**一句话结论**：公开 `3.0-snapshot1`（本仓库的 snap2 jar）确实不落盘 physics；但 `dev/1.20` 的 snap4 源码已完整实现 `RawModelAssembler.writePlayerModel → putPhysics("main", ...)`。在绕开 Gradle / `maven.neoforged.net` 503 后，用 snap4 源码子集重新编译同一份 `physics_case`，已实测 `.mxc` 的 player ModelData 字段 4 落入 `physics.main`，包含 3 刚体 / 2 关节 / 1 距离约束 / 3 段 Molang 来源程序。

## 2. 背景：为什么之前无法复跑

1. **公开 release 无更新**：GitHub `YesSteveModel/YesSteveModel` 的 release 仍只有 `3.0-snapshot1`（2026-12-06），唯一资产 `ysm-3.0-snap2-forge+mc1.20.1.jar` 即旧快照。旧 jar 的 `PlayerModelFiles` 无 `physics` 字段、`ModelDataProto` 无 map field 4、也没有 `PhysicsModelProto` 等类（见 `CASES.md` §3.3）。
2. **源码已有 physics**：本地 `recon/ysm-src` 的 `dev/1.20` 分支（`9f11443`，2026-12-16）已经包含：
   - `ModelData.proto`：`map<string, data.PhysicsModel> physics = 4;`
   - `physics.proto`：`PhysicsModel` 1 gravity、2 rigid_bodies、3 joints、4 distance_joints、5 sources；`PhysicsSource` 1 program、2 quantity、3 targets、4 max_pull_frequency_hz；
   - `RawModelAssembler.writePlayerModel`：存在 `files.physics` 时调用 `PhysicsRawParser.parse(...)` 并 `playerData.putPhysics("main", admitted.definition())`。
3. **本地 Gradle 构建被上游 503 阻塞**：`gradle shadowJar -x test` 在 `:createMinecraftArtifacts` 失败，无法解析 `net.neoforged:neoform-runtime:2.0.31`（`https://maven.neoforged.net/releases/...` 持续 503 / envoy upstream timeout；直连与代理均同，其他公共 Maven 镜像无该 artifact）。因此没有现成的 snap4 jar 可跑。

## 3. 手工编译子集方案（绕开 Gradle）

目标只是运行 snap4 的 raw model 编译链（非完整 Mod 启动），所以按 release jar 的结构做最小手工编译：

1. **生成 snap4 protobuf Java 源码**：用 `protoc 3.21.12`（Maven Central 下载）加载仓库自带 `libs/protoc-gen-quickbuf-1.4.1-ysm-shaded.jar`（Main-Class `us.hebi.quickbuf.generator.QuickbufPlugin`），参数：
   ```
   -Isrc/main/proto --quickbuf_out=/tmp/snap4gen \
   --quickbuf_opt="replace_package=ysm=com.elfmcys.ysm.proto,replace_package=^mixel=com.elfmcys.ysm.proto.mixel,indent=4"
   ```
   得到 198 个 Java 文件，包含 `PhysicsModelProto` / `PhysicsSourceProto` / `PhysicsRigidBodyProto` 等。
2. **模拟 release jar 的包名重定位**（否则与 snap2 jar 内基础类不兼容）：
   - 生成源码：`us.hebi.quickbuf` → `com.elfmcys.quickbuf`；编译 `protoc` 生成类到 `/tmp/snap4classes_r`（410 个 class）。
   - snap4 的 `expression/frontend`、`expression/EncodedProgramMapper`（及其依赖 `dev.semaweave`）：`dev.semaweave` → `com.elfmcys.ysm.internal.expression.semaweave`，与 release jar 内重定位名一致。
3. **编译 snap4 编译链源码子集**：`format/parser`、`format/schema`、`format/vfs`、`expression/frontend`、`expression/inventory`、`expression/EncodedProgramMapper`、`util/ProtoUtil`（共 113 个源文件），classpath 使用 snap2 jar（提供 `buffer` / `natives` / `util` / 动画等基础类）+ `work/libs/*.jar`（gson、fastutil、joml 等），不引入未重定位的 `semaweave-engine` / janino jar（snap2 jar 已带重定位后的类）。
4. **必要的编译期垫片**（仅为了编译通过，不影响 physics 逻辑）：
   - `format/schema/file/AssetFileWriter.java:92`：snap2 jar 的 `Image.data()` 返回 `SharedBuffer`，snap4 源码期望 `NativeBuffer`；在实际运行对象为 `SharedNativeBuffer` 的前提下加了 `((NativeBuffer) image.data())` 强转。
   - `ModelFileWriter` 引用的 Forge 类型 `net.minecraftforge.fml.loading.moddiscovery.ModFileInfo`、`net.minecraftforge.forgespi.language.IModInfo` 提供最小 stub；仅用于编译，运行时 `YesSteveModel.MOD == null` 分支不会执行。
   - 复用 `work/driver/src/net/minecraft/util/StringUtil.java`（1.20.1 运行时 `m_14408_` 名字 stub）。
5. **运行**：与官方 `MxcCompile` 同一入口，改用 JDK 17 运行（手工编译 class 的 release 17）：
   ```bash
   CP="/tmp/snap4driver/out4:/tmp/snap4all:/tmp/snap4classes_r:/tmp/snap4stubsout:samples/ysm-3.0-snap2-forge+mc1.20.1.jar:$(ls work/libs/*.jar | tr '\n' ':')"
   /tmp/maint/jdk-17.0.21.1+2/bin/java -cp "$CP" MxcCompile \
     work/cases/physics_case work/mxc-cases-tmp/physics_case_snap4 work/native/META-INF/native/libysm.so
   ```
   其中 `/tmp/snap4driver/out4` 是用 snap4 class 重新编译的 `MxcCompile.java`；`/tmp/snap4all` 是第 3 步的 113 个源文件编译输出。

## 4. 编译结果

- `modelId=hash:7733420e13c0a9868c9284f6b3f0389717a2eb128aac872f29f9752154bfb972`
- `diagnostics=0`，`ms=2223`（日志：`work/cases/logs/physics_case_snap4.log`）
- 产物：`work/mxc-cases-tmp/physics_case_snap4/6f5f43a7713607e0e552223fa504c6ea7fa1af6d4b911d791efe0413da57bec8.mxc`，归置为 `samples/mxc-cases/physics_case_snap4.mxc`
- 368,555 B，sha256 `fcd2060c66ac93cb04f0684d9994fe14552ed6101a2d249577eca6724eb5475e`；连续两次编译输出逐字节一致。
- 与旧 `physics_case.mxc`（snap2 产物，368,082 B，sha256 `d2234260...`）相比：payload 增加约 0.5 KB，modelId 因新增 physics map 变化；旧文件保留作为公开 snapshot1 的阻断基线。

## 5. 解码验证（`verify_cases.py::verify_physics_snap4`）

对 `physics_case_snap4.mxc` 的 player target ModelData blob（`blob-3`）：

- 顶层 proto 字段计数：`{1:2, 2:12, 4:1}` —— 除字段 1(`geo_models`)、字段 2(`animation_files`) 外，**出现字段 4(`physics`) 1 次**。
- `ModelData.physics` map 键：`["main"]`，`physics_main_present=true`。
- 基线完整：`geo_models=[main, arm]`；`animation_files` 12 个白名单动画文件全在。
- `physics.main` 解码结果：

| 组件 | 数量 | 明细 |
|---|---:|---|
| `gravity` | — | `[0.0, -9.8100004196167, 0.0]` |
| `rigid_bodies` | 3 | `anchor_torso`（Mode 0 BONE，无形状，`UpperBody`）；`pendulum_head`（Mode 1 PHYSICS，sphere，`Head`）；`hanging_capsule`（Mode 1 PHYSICS，capsule，`LeftArm`） |
| `joints` | 2 | `neck_ball_joint`（body 0↔1）、`arm_cone_joint`（body 0↔2） |
| `distance_joints` | 1 | `head_distance_link`（body 0↔1） |
| `sources` | 3 | 见下表 |

`PhysicsSource` 程序反编译（`semaw_dec.decompile`）与源 `physics/main.json` 对照：

| quantity | 目标 | 字节码长度 | 反编译文本 | 源表达式 |
|---|---|---:|---|---|
| `LINEAR_DAMPING` (5) | BODY index 1, field 5 | 54 B | `0.05 + 0.01 * math.sin(q.anim_time * 60);` | `0.05 + 0.01 * math.sin(query.anim_time * 60)` |
| `MIN_DISTANCE` (20) | DISTANCE index 0, field 20 | 6 B | `0.1;` | `0.1` |
| `MAX_DISTANCE` (21) | DISTANCE index 0, field 21 | 6 B | `0.55;` | `0.55` |

> 说明：反编译把 `query.anim_time` 缩写为 `q.anim_time`（同一 query 符号域），数值常量与表达式结构一致。`mxc_tool.parse_physics` 读出的 `sources[].targets[].field` 字段号（5 / 20 / 21）对应新的 `PhysicsQuantity` 枚举值。

另外，直接调用 snap4 `PhysicsRawParser.parse` 的独立探针（`work/cases/logs/physics_probe_snap4.log`）同样通过：

```
geometry bones=64
diagnostics=0
gravity=yes
rigid_bodies=3
joints=2
distance_joints=1
sources=3
unanchored=0
bytes=895
```

即 `PhysicsModelProto` 序列化后为 895 B，无未锚定 Mode 2 刚体，诊断数为 0。

## 6. 边界与未验证项

- 本结果来自 **snap4 源码的手工编译子集**，不是官方发布的 snap4 jar；`maven.neoforged.net` 恢复后建议用官方 Gradle 构建重新编译同一用例做二次确认。
- 仅编译并运行了 raw asset 编译链（`format` / `expression.frontend` / proto）；没有构建完整 Mod jar，也未进入 Minecraft 实机测试物理运行时解算。
- 为兼容 snap2 jar 基础类做了 1 行 `AssetFileWriter` 强转与 2 个 Forge 编译 stub；不影响 physics raw parser 与 ModelData 字段序列化路径。
- 旧 `samples/mxc-cases/physics_case.mxc` 仍保留（公开 snapshot1 无 physics 字段的对照产物）。

## 7. 复跑与产物路径

```bash
# 校验（刷新 work/cases/cases_report.json）
python3 work/cases/verify_cases.py
```

- 源用例：`./work/cases/physics_case/`
- snap4 产物：`./samples/mxc-cases/physics_case_snap4.mxc`
- 编译日志：`./work/cases/logs/physics_case_snap4.log`
- 直接 parser 探针日志：`./work/cases/logs/physics_probe_snap4.log`
- 机器可读报告：`./work/cases/cases_report.json`（`cases.physics_case_snap4`）
- 中间 staged 文件：`./work/mxc-cases-tmp/physics_case_snap4/6f5f43a7713607e0e552223fa504c6ea7fa1af6d4b911d791efe0413da57bec8.mxc`