# YSM 3.0 `.mxc` 逆向闭环补样 —— opcode_case（Loop / ForEach / WithContext）

> 生成时间：2026-12-21（Asia/Shanghai）
> 工作目录：`.`
> 对应机器可读数据：`work/cases/cases_report.json` → `cases.opcode_case`；脚本：`work/cases/verify_cases.py`（`verify_opcode`）。

## 1. 结论速览

| 指标 | 结果 |
|---|---|
| 用例 | `opcode_case`（默认模型 + `functions/opcode_probe.molang` + `extra` 动画时间线指令 `opcode_probe`） |
| 编译 | 官方无头编译链 `MxcCompile`，`diagnostics=0`，`ms=3908` |
| modelId | `hash:d645621ecf35d794adffb0e9aac513a852fac494b2076f2d6a6bc525393bfb2b` |
| 产物 | `samples/mxc-cases/opcode_case.mxc`，368,863 B，sha256 `8cc33236dbf8f447337b1f5ef51d124e3621d0c0483b73dd1c446aadb0263a2e` |
| 新覆盖 opcode | **Loop (15 / 0x0F)**、**ForEach (16 / 0x10)**、**WithContext (17 / 0x11)** 均在真实 `.mxc` 中解码并反编译成功 |
| 真实编译链 opcode 覆盖 | **17 / 18**（此前真实语料 14/18；唯一缺口为 Math） |
| Math (18 / 0x12) | 前端仍不发射：`math.*` 降级为 `EXTERNAL(math:*)` 调用符号；YSM 自身代码不构造 `ProgramNode.Math`（仅引擎内部/合成 IR 可达） |

## 2. 源构造

底模复制自 `work/models/assets/ysm/builtin/default/`。新增：

### 2.1 用户函数 `functions/opcode_probe.molang`（USER_FUNCTION 模式）

```
// opcode_probe.molang
// 覆盖 Semaweave 真实语料中缺失的 3 个节点：Loop(15) / ForEach(16) / WithContext(17)。
v.roaming.loop_acc = 0;
loop(4, { v.roaming.loop_acc = v.roaming.loop_acc + 1; });
for_each(t.entry, v.roaming.list, { v.roaming.last_entry = t.entry; });
v.roaming.ctx_value = v.roaming.subject -> v.roaming.body;
return v.roaming.loop_acc;
```

语法依据（`route-53-semaweave/src/.../MolangSourceParser.java`）：
- `loop(count, body)` → `ProgramNode.Loop`（第 477–483 行）。
- `for_each(t.<local>, collection, body)` → `ProgramNode.ForEach`，首参必须是直接 `t.*` 局部符号（第 485–492 行）。
- `a -> b` → 二元运算符 `ARROW`（优先级 12）→ `ProgramNode.WithContext`（第 143 行 / 第 604 行）。

### 2.2 `animations/extra.animation.json` 新增时间线指令动画 `opcode_probe`

```json
"opcode_probe": {
  "loop": true, "animation_length": 0.5,
  "timeline": { "0.0": [
    "loop(2, { v.roaming.anim_loop = v.roaming.anim_loop + 1; });",
    "for_each(t.anim_item, v.roaming.anim_list, { v.roaming.anim_last = t.anim_item; });",
    "v.roaming.anim_ctx = v.roaming.anim_subject -> v.roaming.anim_body;"
  ]}
}
```

`extra` 在 `PLAYER_MAIN_ANIMATION_TYPES` 白名单内，时间线指令按 INSTRUCTION 模式汇编入 ModelData。

## 3. 编译命令与结果

```bash
CP="work/driver/out:samples/ysm-3.0-snap2-forge+mc1.20.1.jar:$(ls work/libs/*.jar | tr '\n' ':')"
tools/jdk-21.0.13.1+2/bin/java -cp "$CP" MxcCompile \
  work/cases/opcode_case work/mxc-cases-tmp/opcode_case work/native/META-INF/native/libysm.so \
  > work/cases/logs/opcode_case.log 2>&1
```

日志：`modelId=hash:d645621ecf35d794adffb0e9aac513a852fac494b2076f2d6a6bc525393bfb2b`、`diagnostics=0`、`ms=3908`。
产物从 `work/mxc-cases-tmp/opcode_case/734d57caebe7d7c5099a7ae4d35e21c3c12feb93d520989cd3189955c0662a4e.mxc` 归置为 `samples/mxc-cases/opcode_case.mxc`。

## 4. 解码验证（`work/cases/verify_cases.py::verify_opcode`）

### 4.1 StringData 用户函数 `opcode_probe`

- 字节码 276 B，反编译成功，归一化文本与源码一致。
- 反编译文本：

```
v.roaming.loop_acc = 0; loop(4, {v.roaming.loop_acc = v.roaming.loop_acc + 1;}); for_each(t.entry, v.roaming.list, {v.roaming.last_entry = t.entry;}); v.roaming.ctx_value = v.roaming.subject->v.roaming.body; return v.roaming.loop_acc;
```

- 本函数内 opcode 统计：`Assignment 4, Binary 1, Block 2, Control 1, F32 3, ForEach 1, Loop 1, Symbol 10, WithContext 1`。

### 4.2 `extra` 动画 `opcode_probe` 时间线指令

- 字节码 238 B，反编译成功。
- 反编译文本：

```
loop(2, {v.roaming.anim_loop = v.roaming.anim_loop + 1;}); for_each(t.anim_item, v.roaming.anim_list, {v.roaming.anim_last = t.anim_item;}); v.roaming.anim_ctx = v.roaming.anim_subject->v.roaming.anim_body;
```

- 本程序内 opcode 统计：`Assignment 3, Binary 1, Block 2, F32 2, ForEach 1, Loop 1, Symbol 8, WithContext 1`。

### 4.3 用例全容器程序普查

`opcode_case.mxc` 共 6 段程序（1 个用户函数 + 5 段动画指令），0 解码失败；本用例内共出现 12/18 种节点（默认模型自带动画还带出 Unary / Conditional / Unset 等）。将其并回此前 30 模型 + 3 个补样的真实编译产物集后，节点集合覆盖 **17/18**：

| opcode（十进制 / 十六进制） | 节点 | 真实编译产物 | 说明 |
|---|---|---|---|
| 15 / 0x0F | Loop | ✅ | 本用例补齐（函数 + 动画各 1） |
| 16 / 0x10 | ForEach | ✅ | 本用例补齐（函数 + 动画各 1，含 `t.*` 局部符号） |
| 17 / 0x11 | WithContext | ✅ | 本用例补齐（`->` 运算符） |
| 18 / 0x12 | Math | ❌（仅合成 IR） | 前端不发射；见 §5 |

### 4.4 全样本 opcode 普查（加入 `opcode_case` 前后）

口径：`samples/mxc-all/*.mxc` + `samples/mxc/*.mxc` + `samples/mxc-misc/*.mxc` + `samples/mxc-cases/*.mxc` 的 player target 全部程序（动画骨骼关键帧 pre/post、时间线指令、blend_weight、控制器各程序、StringData 用户函数）。

| 集合 | 文件数 | 程序数 | 解码失败 | 覆盖节点 | 缺失 |
|---|---:|---:|---:|---:|---|
| 加入 `opcode_case` 前 | 33 | 32,245 | 0 | 14 / 18 | Loop / ForEach / WithContext / Math |
| 加入 `opcode_case` 后 | 34 | 33,633 | 0 | **17 / 18** | Math |

加入后全样本节点计数：`F32 93,965; Bool 3,031; String 3,402; Unset 9,488; Symbol 70,904; Member 294; Index 7; Unary 22,634; Binary 67,702; Coalesce 25; Conditional 16,499; Assignment 5,325; Block 106; Control 58; Loop 2; ForEach 2; WithContext 2`。

## 5. Math 为何在真实编译链不可达（静态证据）

1. 前端 `MolangSourceParser.lowerCall` 把所有 `math.<x>(...)` 作为 EXTERNAL 调用符号（名 `math:<x>`）输出，不生成 `ProgramNode.Math`。
2. 对 `samples/ysm-3.0-snap2-forge+mc1.20.1.jar` 全量检索引用 `ProgramNode$Math` 的类：
   - 编解码 / 结构校验 / 遍历：`PortableProgramV1Codec`、`PortableProgramStream`、`ProgramNode$Math`、`ProgramNode$MathOperator`；
   - 消费端：`MathIntrinsic`（注册表）、`ScalarFolding` / `PresenceIrOptimizer` / `PreparationNumbers` / `InterpreterCompiler` / `DeterministicJavaGenerator`（读取与常量折叠）；
   - `ModelProgramInventory` 仅遍历/克隆已存在的 `Math` 节点；
   - **无任何类构造新的 `ProgramNode.Math`**（除反序列化器/克隆外）。`ModelProgramInventory` 的 `new ProgramNode.Math(...)` 位于 `eventNode()` 克隆分支，入参必须是已有 Math 节点。
3. 因此在本快照中 opcode 18 只能由引擎内部 IR 变换/合成 IR 产生；真实编译链覆盖上限为 17/18。合成 IR 编解码与往返仍由 `route-53-semaweave` 的 4 例 `ir-only-opcode` 覆盖。

## 6. 复跑命令与产物路径

```bash
# 重新编译
CP="work/driver/out:samples/ysm-3.0-snap2-forge+mc1.20.1.jar:$(ls work/libs/*.jar | tr '\n' ':')"
tools/jdk-21.0.13.1+2/bin/java -cp "$CP" MxcCompile \
  work/cases/opcode_case work/mxc-cases-tmp/opcode_case work/native/META-INF/native/libysm.so

# 校验（同时刷新 cases_report.json）
python3 work/cases/verify_cases.py
```

- 源用例：`./work/cases/opcode_case/`
- 产物：`./samples/mxc-cases/opcode_case.mxc`
- 日志：`./work/cases/logs/opcode_case.log`
- 机器可读报告：`./work/cases/cases_report.json`（`cases.opcode_case`）
