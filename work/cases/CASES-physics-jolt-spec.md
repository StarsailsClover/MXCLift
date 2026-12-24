# `physics_case_snap4` → snap4 官方 `PhysicsSpecCompiler` → Jolt 规格编译验证

> 生成时间：2026-12-24（Asia/Shanghai）
> 对应机器可读数据：`work/cases/physics_spec_probe.json`
> 复现脚本：`work/harness/physics_spec_probe.py`
> Java 探针源码：`work/harness/physics_spec_probe/java/`、`work/harness/physics_spec_probe/stubs/`

## 1. 结论速览

| 指标 | 结果 |
|---|---|
| 输入样本 | `samples/mxc-cases/physics_case_snap4.mxc`（368,555 B，sha256 `fcd2060c66ac93cb04f0684d9994fe14552ed6101a2d249577eca6724eb5475e`） |
| snap4 源码版本 | `recon/ysm-src` `dev/1.20` `9f11443` |
| 编译链 | 官方 `PhysicsDefinitionValidator.validate` → `PhysicsParameterPlan.bind` → `PhysicsSpecCompiler.compileSpec` |
| 骨骼 | 64 |
| 动态刚体骨骼 `dynamicBones` | 2（`pendulum_head`、`hanging_capsule` 两个 Mode 1 刚体） |
| 刚体 / 关节 / 距离约束 | 3 / 2 / 1 |
| 参数槽位 / 初始槽位 | 3 / 0 |
| 重力 | `[0.0, -9.81, 0.0]` |
| 未锚定 Mode 2 刚体 | 0 |
| 编译规格大小 | 3,128 B（`CompiledPhysicsSpecProto`） |
| Molang 参数槽位布局 | `LINEAR_DECAY_RATE#1:0`、`MIN_DISTANCE#0:0`、`MAX_DISTANCE#0:0` |

**结论**：`physics_case_snap4.mxc` 的 `player ModelData.physics["main"]` 不仅能还原为原始 physics proto 与 JSON，还能通过 YSM snap4 官方 `PhysicsParameterPlan` + `PhysicsSpecCompiler` 编译为 Jolt 原生绑定所需的 `CompiledPhysicsSpecProto`，3 个 Molang source 全部映射到对应的参数槽位。

## 2. 方法

1. 用 `mxc_tool` 读取 `physics_case_snap4.mxc` 的 player target，取出已解压的 `ModelData` 字节并写入临时文件。
2. Java 探针在 `work/harness/physics_spec_probe/` 中使用 `ModelDataProto.parseFrom` 读取 `geo_models.main`、`physics.main`；用 `PhysicsBindPose.from` 计算绑定姿态并把 64 根骨骼按 `preorder()` 构造为 `GeoBone` 顺序。
3. 调用 snap4 官方 `PhysicsDefinitionValidator.validate`，得到准入后的 `PhysicsModelProto` 和 `unanchoredMode2Bodies`。
4. 调用官方 `PhysicsParameterPlan.bind` 建立参数槽位：为避免执行 Molang 运行时，Java 探针里的 `AnimationProtoMapper.ProgramBinder` 返回空程序句柄（只验证官方槽位分配逻辑，不执行表达式求值）；随后调用官方 `PhysicsSpecCompiler.compileSpec` 生成 `CompiledPhysicsSpecProto`。
5. 对 `PhysicsSpecCompiler.java` 中未调用的 `NativePhysicsBinding.create` 符号提供 compile-only stub（`stubs/com/elfmcys/ysm/natives/render/NativePhysicsBinding.java`），不参与规格编译。

参数槽位与 `physics_case_snap4` 的 3 个 physics source 一一对应：

| 槽位 | quantity / target | 源表达式（还原自 `.mxc`） |
|---|---|---|
| `LINEAR_DECAY_RATE#1:0` | `LINEAR_DAMPING` → body 1 field 5 | `0.05 + 0.01 * math.sin(q.anim_time * 60);` |
| `MIN_DISTANCE#0:0` | `MIN_DISTANCE` → distance joint 0 field 20 | `0.1;` |
| `MAX_DISTANCE#0:0` | `MAX_DISTANCE` → distance joint 0 field 21 | `0.55;` |

## 3. 边界

- 本轮验证止于 **Jolt 原生规格编译**；设置 `native_jolt_executed=false`，未执行 Jolt 求解、未进入 Minecraft 实机。公开 snapshot1 交付中不包含 snap4 的 `NativePhysicsBinding` / `NativePhysicsWorld` 等 Java/JNI 层，本机没有可用的 snap4 原生 `libysm.so`，因此不把规格编译冒充为物理运行验证。
- 参数槽位验证使用空程序句柄 binder，未执行 Molang 参数求值；3 个 physics source 的字节码一致性已由 `roundtrip_matrix.py` 独立验证。
- 在 GitHub code search 检索 `"physics/main.json"`、`filename:main.json path:physics`、`filename:physics/main.json ysm`、`rigid_bodies joints ysm` 等关键词，未发现可下载的独立作者 YSM physics 源工程或 `.mxc`；本轮唯一可复现的 physics 样本仍是仓库内置的合成用例 `physics_case_snap4`。
- snap4 原始编译链依赖本地 `recon/ysm-src` 与 `work/snap4-build/`（均不入库）。

## 4. 复跑

```bash
python3 work/harness/snap4_compiler.py       # 如 work/snap4-build/ 不存在
python3 work/harness/physics_spec_probe.py --out work/cases/physics_spec_probe.json
```
