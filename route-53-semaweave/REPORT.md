# 协同逆向 5.3 — Semaweave PortableProgram 字节码支线闭环报告

> 目标：用官方 Semaweave 引擎把 Molang 编译成 PortableProgram 字节码，独立解码/反编译回 Molang 文本，
> 并通过「反编译文本重新编译」验证等价性。所有结论以随附引擎 jar 实测 + 官方源码/CFR 反编译为准，
> 第三方文章仅作对照。

## 1. 结论摘要

| 指标 | 结果 |
|---|---|
| 参与 Molang 源码用例（可编译/可解码） | 40 |
| 前端按预期拒绝的用例（语法/不支持构造） | 2 |
| 直接构造 IR 的合成用例 | 8 |
| **Molang 往返：逐字节一致** | **44 / 48**（40 真实 + 4 合成） |
| Molang 往返：AST 等价但字节不同 | 0 |
| Molang 往返：AST 不一致 | 0 |
| 仅 IR 可达、本快照前端无 Molang 拼写（opcode 18 Math） | 4 |
| 反编译失败 / 重新编译失败 | 0 / 0 |
| **编解码往返（解码 → 重新编码）字节稳定** | **48 / 48** |

- 文章样例 `v.roaming.a == 0 ? (v.wa == 2 ? 1) : 1` 编译出的字节码与文章给出的树结构完全吻合；
  反编译文本与原始源码逐字节一致。
- 文章 opcode 表为**十六进制标注**（01…0F、10、11、12）：0x11=17 即 WithContext、0x12=18 即 Math，
  与实测完全一致；若按十进制误读 11/12 才会以为编号有误（详见 §3.1 对照表）。
- 引擎分两层：纯前端把 Molang 源码 lowering 成 PortableProgram IR 树并编码 V1 字节码；
  Janino AOT 后端再把 IR 编译成 Java 类执行。本次闭环只涉及前端 + 编解码层，该层**只依赖 JDK**，
  不需要 Janino / commons-compiler / fastutil / ASM。

## 2. 引擎 API 与调用方式

### 2.1 入口类与方法（引擎 jar，包名 `dev.semaweave`）

| 用途 | 类 / 方法 |
|---|---|
| 取得 V1 编解码器 | `dev.semaweave.program.PortableProgramCodecs.v1()` → `PortableProgramCodec` |
| 编码 IR | `PortableProgramCodec.encode(PortableProgram)` → `EncodedProgram` |
| 解码字节 | `PortableProgramCodec.decode(int formatId, byte[])` / `decode(EncodedProgram)` → `PortableProgram` |
| 结构校验 | `PortableProgramCodec.validate(int, byte[])`；`canonicalZero()` |
| 构造 IR 程序 | `PortablePrograms.ofRoots(List<ProgramNode>)` |
| 信封 | `EncodedProgram(int formatId, ReadOnlyBytes payload)`；`formatId()` / `payload().toByteArray()` |
| IR 节点 | `ProgramNode` 接口，记录类型：`F32 / Bool / StringLiteral / Unset / Symbol / Member / Index / Unary / Binary / Math / Coalesce / Conditional / Assignment / Block / Control / Loop / ForEach / WithContext` |

编解码器实现：`dev.semaweave.program.PortableProgramV1Codec`、`PortableProgramStream`（只读游标 + 事件 Consumer）。
`formatId = 1`；空程序规范字节为 `01 04`（1 个根节点 + Unset）。

### 2.2 Molang 源码入口（YSM 前端，不在引擎 jar 内）

引擎 jar 只含 IR 模型与编解码；Molang 词法/语法分析在 YSM 前端包
`com.elfmcys.ysm.expression.frontend`（源码位于 `recon/ysm-src/src/main/java/.../frontend/`，
本支线在 `src/` 下做了只读副本参与编译）：

- `MolangFrontend#compile(String source, SourceMode mode, SourceLocation location)`
  → `Result`，`Result.program()` 即 `EncodedProgram`；`Result.referencedSymbols()` / `Result.statistics()` 为引用与统计。
- `SourceMode`：`EXPRESSION`（单表达式）、`INSTRUCTION`（多语句/块/循环/返回控制）、`USER_FUNCTION`、`CONFIG_WRITE`。
- 源码 → proto 信封的映射缝合点：`com.elfmcys.ysm.expression.EncodedProgramMapper`
  （`toProto` / `fromProto` / `decode`）；格式见 §3.5。

### 2.3 依赖 footprint（实测）

- `dev.semaweave.program`（IR + 编解码）：**仅 JDK**，无第三方 import。
- `dev.semaweave.backend.janino`、`dev.semaweave.compilation`（AOT Java 后端）：引用 `org.codehaus.janino.*`、
  `org.codehaus.commons.compiler.*`；fastutil / ASM 按文章说明由 Forge 运行时提供，本支线闭环未触及。
- 发布 mod jar 中引擎被 relocate：`dev.semaweave.**` → `com.elfmcys.ysm.internal.expression.semaweave.**`
  （已在 `samples/ysm-3.0-snap2-forge+mc1.20.1.jar` 中核实）；前端类保留在 `com.elfmcys.ysm.expression.frontend`。

### 2.4 本次闭环的实际调用链

```
Molang 源码
  → MolangFrontend.compile(...)            // YSM 前端：词法/语法 → ProgramNode 树
  → PortablePrograms.ofRoots(roots)         // 引擎 IR
  → PortableProgramCodecs.v1().encode(...) // V1 字节码信封 EncodedProgram
  → 独立 Python 解码器 decode(payload)      // 本支线 decompile.py，不调用引擎
  → 反编译 Molang 文本
  → MolangFrontend.compile(反编译文本)      // 官方前端重编译
  → 与首次字节码逐字节比较 / 归一化 AST 比较
```

## 3. 字节码格式（实测，V1）

信封：`formatId(uint32 固定=1)` 不进 payload；payload 起始为**根节点数量 VarInt**，随后是前序遍历的节点流。
子节点紧随父节点；读取时按各节点类型确定子节点数量后递归解码。

### 3.1 Opcode 表（官方编号 vs 文章对照）

| 编号（十进制 / 十六进制） | 官方节点 | 载荷布局 | 文章编号（十六进制） | 对照 |
|---|---|---|---|---|
| 01 | F32 | 4 字节小端 IEEE-754 float32 raw bits | 01 Float32 | ✓ |
| 02 | Bool | 1 字节（0/1） | 02 Boolean | ✓ |
| 03 | String | VarString（VarInt 长度 + UTF-8） | 03 String | ✓ |
| 04 | Unset | 无载荷 | 04 UNSET | ✓ |
| 05 | Symbol | domain 字节 + VarString 名 + form 字节；form=1(INVOKE) 时再写 VarInt 实参个数 + 实参子树 | 05 Symbol | ✓ |
| 06 | Member | 子节点 target + VarString 成员名 | 06 Member | ✓ |
| 07 | Index | 子节点 target + 子节点 index | 07 Index | ✓ |
| 08 | Unary | op 字节 + 子节点 operand | 08 Unary | ✓ |
| 09 | Binary | op 字节 + left + right | 09 Binary | ✓ |
| 0A | Coalesce | left + right（`??`） | 0A Coalesce | ✓ |
| 0B | Conditional | condition + ifTrue + ifFalse | 0B Conditional | ✓ |
| 0C | Assignment | target + value | 0C Assign | ✓ |
| 0D | Block | VarInt 子节点数 + 语句子树 | 0D Block | ✓ |
| 0E | Control | op 字节；op=RETURN(1) 时再写 1 字节标志，标志=1 带 1 个子节点 | 0E Control | ✓ |
| 15 / 0x0F | Loop | count + body | 0x0F | ✓ |
| 16 / 0x10 | ForEach | domain+local 名 + iterable + body | 0x10 | ✓ |
| 17 / 0x11 | WithContext | subject + body（`->`） | 0x11 | ✓ |
| 18 / 0x12 | Math | op 字节 + VarInt 实参个数 + 实参子树 | 0x12 | ✓ |

> 文章标签均为十六进制：0x11=17 WithContext、0x12=18 Math，与官方编号一致；官方共 **18** 个标签。
> 文章二进制/一元/数学算子编号与官方一致（见下）。

### 3.2 Binary 算子编号（opcode 09）

| 编号 | 算子 | 优先级 | 编号 | 算子 | 优先级 |
|---|---|---|---|---|---|
| 1 | `&&` | 6 | 7 | `==` | 7 |
| 2 | `\|\|` | 5 | 8 | `!=` | 7 |
| 3 | `<` | 8 | 9 | `+` | 9 |
| 4 | `<=` | 8 | 10 | `-` | 9 |
| 5 | `>` | 8 | 11 | `*` | 10 |
| 6 | `>=` | 8 | 12 | `/` | 10 |

### 3.3 Unary 算子（opcode 08）

| 编号 | 算子 |
|---|---|
| 1 | `!` |
| 2 | `-` |
| 3 | `+` |

### 3.4 Math 算子（opcode 18，arity 已在枚举中校验）

| 编号 | 拼写 | 元数 | 编号 | 拼写 | 元数 |
|---|---|---|---|---|---|
| 1 | `math.abs` | 1 | 8 | `math.wrap_degrees` | 1 |
| 2 | `math.clamp` | 3 | 9 | `math.min` | 2 |
| 3 | `math.cos` | 1 | 10 | `math.mod` | 2 |
| 4 | `math.exp` | 1 | 11 | `math.pow` | 2 |
| 5 | `math.floor` | 1 | 12 | `math.round` | 1 |
| 6 | `math.lerp` | 3 | 13 | `math.sin` | 1 |
| 7 | `math.max` | 2 | 14 | `math.sqrt` | 1 |

Control 算子（opcode 0E）：1 `return`、2 `break`、3 `continue`。
访问形式：0 READ、1 INVOKE。

### 3.5 名字改写规则（domain → Molang 拼写）

| domain | 字节码内名 | 还原拼写 | 备注 |
|---|---|---|---|
| 1 INSTANCE | `wa` | `v.wa` | |
| 1 INSTANCE | `__ysm_roaming_<m>` | `v.roaming.<m>` | 漫游槽位前缀 `__ysm_roaming_` |
| 2 LOCAL | `tmp` | `t.tmp` | |
| 2 LOCAL | `args` | `args` | 事件实参视图 |
| 2 LOCAL | `_this` | `this` | |
| 3 EXTERNAL | `query:<m>` | `q.<m>` | |
| 3 EXTERNAL | `ysm.context:<m>` | `c.<m>` | |
| 3 EXTERNAL | `math:<m>` | `math.<m>` | |
| 3 EXTERNAL | `ysm:<m>` | `ysm.<m>` | |
| 3 EXTERNAL | `global:<m>` | `<m>` | 裸标识符落到 `global:` 命名空间（文章未列） |
| 3 EXTERNAL | 其他 `<ns>:<m>` | `<ns>.<m>` | |
| 4 USER_FUNCTION | `ysm.user-function:<m>` / `ysm.borrowed-user-function:<m>` | `fn.<m>` | 非标识符名会哈希为 `f_<sha256>`，原拼写不可逆 |

所有标识符在前端一律转小写，**原始大小写永久丢失**。

### 3.6 样例字节码反汇编（文章样例）

源码：`v.roaming.a == 0 ? (v.wa == 2 ? 1) : 1`

```
01                    根节点数 = 1
0B                    Conditional
  09 07               Binary ==
    05 01 0F 5F5F79736D5F726F616D696E675F61 00   Symbol INSTANCE "__ysm_roaming_a" READ
    01 00000000       F32 0.0
  0B                  Conditional
    09 07             Binary ==
      05 01 02 7761 00   Symbol INSTANCE "wa" READ
      01 00000040       F32 2.0
    01 0000803F       F32 1.0
    04                Unset
  01 0000803F         F32 1.0
```

S-expression：

```
(Conditional
  (Binary == (Symbol INSTANCE '__ysm_roaming_a' READ) (F32 0))
  (Conditional (Binary == (Symbol INSTANCE 'wa' READ) (F32 2)) (F32 1) (Unset))
  (F32 1))
```

## 4. 验证闭环方法

### 4.1 步骤

1. `cases.json` 列出 42 个 Molang 用例（表达式/指令两种模式，覆盖字面量、成员、索引、一元、二元、
   三元、赋值、块、循环、for_each、用户函数调用、外部调用、`??`、`->`、布尔/字符串/null、控制流、
   左结合、比较与逻辑运算，以及 2 个预期拒绝的负例）。
2. `SemaweaveHarness compile` 调官方前端逐例编译，dump `formatId / payload 十六进制 / 节点数 / 引用符号 / 官方 AST toString`。
3. `SemaweaveHarness synthetic` 绕过前端，直接按引擎 API 构造 IR 树（含 opcode 18 Math、ForEach、
   WithContext、Control 等），编码并解码校验，补齐前端不发射的 opcode 覆盖。
4. `decompile.py` 用独立 Python 实现解码：节点树 → S-expression + 带优先级括号的 Molang 文本。
5. `verify.py` 把反编译文本交回官方前端重编译：
   - 字节完全一致 → `byte-identical`；
   - 字节不同则两边都用 Python 解码器还原归一化 AST 做结构等价比较；
   - 另跑 `reencode` 模式：官方解码 → 重新编码，检查编解码往返字节稳定性。

### 4.2 优先级与括号规则（与前端结合实测）

优先级（高 → 低）：primary 13（字面量/符号/调用/成员/索引）> `->` 12 > 一元 11 > `* /` 10 >
`+ -` 9 > 比较 8 > 相等 7 > `&&` 6 > `||` 5 > 三元 4 > `??` 2 > 赋值 1。
二元右子节点要求高一级优先级以保左结合；三元 then 分支若以开放三元（else=Unset）结尾且存在 else，
则加括号；开放三元 `cond ? then`（无 `:`）合法，else 为 Unset。

### 4.3 结果汇总

| 类别 | 数量 | 说明 |
|---|---|---|
| byte-identical | 44 | 反编译文本重编译后与首次字节码逐字节一致 |
| ast-equivalent-bytes-differ | 0 | 无「结构等价但字节不同」用例 |
| ir-only-opcode | 4 | opcode 18 Math 合成节点；本快照前端无对应 Molang 拼写，Molang 往返不适用 |
| ast-differ | 0 | — |
| recompile-failed | 0 | — |
| decode-failed | 0 | — |
| 编解码往返稳定 | 48/48 | 解码后重新编码字节不变 |

逐例明细见 `verify-report.json`（含原始/重编译十六进制、反编译 Molang、归一化 AST、判定结论）。

### 4.4 覆盖到的 opcode（真实 Molang / 合成 IR）

| opcode（十进制/十六进制） | 节点 | 真实 | 合成 |
|---|---|---|---|
| 1 / 01 | F32 | 38 | 9 |
| 2 / 02 | Bool | 2 | 0 |
| 3 / 03 | String | 2 | 0 |
| 4 / 04 | Unset | 3 | 0 |
| 5 / 05 | Symbol | 56 | 5 |
| 6 / 06 | Member | 1 | 0 |
| 7 / 07 | Index | 2 | 0 |
| 8 / 08 | Unary | 4 | 1 |
| 9 / 09 | Binary | 22 | 1 |
| 10 / 0A | Coalesce | 1 | 0 |
| 11 / 0B | Conditional | 8 | 0 |
| 12 / 0C | Assignment | 10 | 0 |
| 13 / 0D | Block | 3 | 0 |
| 14 / 0E | Control | 3 | 2 |
| 15 / 0F | Loop | 1 | 0 |
| 16 / 10 | ForEach | 1 | 1 |
| 17 / 11 | WithContext | 1 | 1 |
| 18 / 12 | Math | 0 | 4 |

## 5. 反例与无法还原的情形

1. **开放三元**：`v.a > 1 ? 2` 的 else 为 Unset（opcode 04）。往返可还原为同样的开放三元；
   但「悬空 else 绑定到最近三元」的语义只在树内保留，原始括号分组无法恢复。
2. **opcode 18 Math 不被纯前端发射**：本快照中 `math.sin(...)`、`math.clamp(...)` 等 lowering 为
   EXTERNAL 调用符号（`math:sin`、`math:clamp` …），运行时由 `MathIntrinsic` 注册表解析；
   `ProgramNode.Math` 树节点只出现在内部 IR 变换/AOT 路径。合成用例证明其编解码路径可用，
   但无法从 Molang 文本重建出该节点形态。
3. **成员上的调用不支持**：`v.a.b()` 被前端拒绝（`invocation through a struct member is not
   representable in Portable Program V1`），V1 只允许命名符号直接调用。
4. **大小写/空白/注释永久丢失**：前端标识符一律小写，注释与格式不进字节码。
5. **用户函数哈希名**：非标识符函数名经 SHA-256 折叠为 `f_<hex>`，原始拼写不可逆。
6. **浮点最短表示**：反编译按 float32 最短往返格式打印；测试用例（含 `math.pi`、0.5、整数）均字节一致，
   极端 float 值建议在目标数据上复核打印串能否解析回同一 bits。
7. **负例（前端拒绝，非解码器问题）**：`v.a.b()`（UNSUPPORTED）、`v.a +`（SYNTAX 缺表达式）。

## 6. 局限

- 材料中没有现成的 `.mxc` 模型 fixture；样例全部由官方前端从 Molang 源码编译得到，
  尚未在真实导出模型的程序字节上抽样复核。
- 本次闭环未触及 Janino AOT 后端：IR → Java 类的生成、加载与执行模型未验证；
  引擎内 `ExpressionAotCompiler` / `CompiledArtifact` 等类仅做了接口层面的 javap 核对。
- 解码器只实现 V1（`formatId=1`）；`PortableProgramCodec` 接口虽预留多版本，当前引擎仅注册 v1。
- 字符串字面量不支持转义序列（与前端词法一致）；非 ASCII 按 UTF-8 VarString 处理。

## 7. 文件清单

```
route-53-semaweave/
├── REPORT.md                         本报告
├── cases.json                        42 个 Molang 编译用例（含 2 个负例）
├── decompile.py                       独立 Python 解码器/反编译器（树 + S-expression + Molang）
├── verify.py                          往返验证编排（编译→解码→重编译→字节/AST 比较，编解码往返）
├── harness/
│   └── SemaweaveHarness.java          JDK21  harness：compile / recompile / reencode / synthetic 四模式
├── src/com/elfmcys/ysm/              前端源码只读副本（参与编译，未改 recon 仓库）
│   ├── api/molang/MolangNames.java
│   └── expression/frontend/            MolangFrontend / Parser / Lexer / Segments / Names / Exception
├── libs/semaweave-engine-0.1.0-SNAPSHOT.jar   官方引擎 jar（未混淆原件）
├── results.json                       真实用例编译结果（hex / 引用 / 官方 AST）
├── synthetic.json                     合成 IR 用例编码结果
├── decompiled.json                    Python 解码结果（S-expression + Molang 文本 + 归一化 AST）
├── recompiled.json                    反编译文本重编译结果
├── reencoded.json                     解码→重编码往返稳定性结果
├── verify-report.json                 逐例判定明细 + 汇总统计
├── tools/cfr.jar                      CFR 反编译器（仅用于读取引擎类内部实现作证据）
└── scratch/                           引擎 jar 解包与 CFR 反编译缓存（证据副本，非交付物）
```

## 8. 复现命令

```bash
JDK=tools/jdk-21.0.13.1+2/bin
# 1. 编译 harness
$JDK/javac -cp libs/semaweave-engine-0.1.0-SNAPSHOT.jar -d build \
    $(find src -name '*.java') harness/SemaweaveHarness.java

# 2. 真实用例编译 / 合成 IR
$JDK/java -cp build:libs/semaweave-engine-0.1.0-SNAPSHOT.jar SemaweaveHarness compile    cases.json   results.json
$JDK/java -cp build:libs/semaweave-engine-0.1.0-SNAPSHOT.jar SemaweaveHarness synthetic  -            synthetic.json

# 3. 解码 + 往返验证（内部自动调 recompile / reencode）
python3 verify.py
```
