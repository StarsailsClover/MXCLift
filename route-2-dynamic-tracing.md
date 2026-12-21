# 路线② 动态运行时追踪（JVM trace / 原生 DBI）预探索报告

> 任务：对「路线② 动态运行时追踪（JVM trace / 原生 DBI 追踪 Semaweave 表达式求值）」做实证型预探索，评估在无 Minecraft 运行时的 Linux VM 上离线搭 harness 的可行性、可恢复内容与硬性阻塞。
>
> 证据分级：**【已实测】**＝本环境用 JDK21 实际加载 jar / 编译运行 harness 得到的结果；**【阅读/反编译推断】**＝来自源码阅读、`javap` 反汇编或二进制常量池分析，未在运行时复现。

---

## 1. 结论摘要

1. **Semaweave 不是「指令栈式字节码解释器」单一层级，而是双执行层级**：解释执行（`dev.semaweave.interpreter` 包，97 个类，把 PortableProgram 语法树直接跑成 `InterpretedValue`）＋ AOT 编译（`dev.semaweave.compilation` 包 326 个类，经定制 Janino 把语法树生成 Janino AST、编译成 JVM 字节码、由独立 `ModuleClassLoader` 加载）。**【已实测】** 解释层级可在纯 Java 离线 harness 中构造环境并执行常量表达式；**【阅读/反编译推断】** AOT 层级在本环境未跑通。
2. **离线解码完全可行**：`PortableProgramCodec.v1()` 在纯 Java（引擎 jar 单独入 classpath，无需 Janino / commons-compiler / fastutil / ASM / MC）下即可完成 encode/decode 往返、结构校验与坏包拒绝。**【已实测】**
3. **离线执行 host 无关表达式可行**：空注册表 + 身份 BindingPlan + 自供 SHA-256 `IdentityHashAlgorithm` 即可构造 `InterpreterEnvironment`；常量表达式 `1 + 2` 经 prepare → executeFloat 得到 `3.0`。**【已实测】**
4. **离线拿不到真实 host 状态下的符号取值**：在空注册表 harness 中，未绑定的 `instance` 符号 prepare 通过、执行回落为 `0.0`，这是空宿主默认值，不是游戏实体/查询的真实值。要还原真实运行时值，必须重建宿主注册表与 provider 绑定，或挂到真实 MC 客户端上追踪。**【已实测】**
5. **原生 DBI（Frida/Stalker）在 JVM 场景下基本不可用**：表达式求值要么跑在 JIT 编译后的引擎方法内、要么生成的是 JVM 字节码，没有稳定的原生表达式边界；JIT 机器码还会被 HotSpot 随时替换，Stalker 噪音极大。追踪应走 JVM 层（harness 包装 / Java Agent / 字节码插桩 / 宿主方法 hook）。**【阅读/反编译推断】＋工程判断**
6. **官方没有「逐条记录符号读取与取值」的运行时诊断开关**：现有 trace/debug 通道只暴露解析失败、执行失败和调试覆盖层输出；表达式级没有逐次求值打点。**【阅读源码】**
7. **原始 Molang 文本（注释、空白、原始大小写、符号原名）无论是否动态追踪都无法恢复**：导出时符号名已被小写化、加前缀/改名，注释与格式化信息在打包前丢失。动态追踪最多恢复「语义等价的表达式 + 受控输入下的运行时取值」。**【阅读源码 + 第三方反编译佐证】**

---

## 2. 技术链路

### 2.1 构件与分发（jar / 包 / 依赖）

**【已实测】** 解包 `libs/semaweave-engine-0.1.0-SNAPSHOT.jar`，共 **623** 个 `.class`，包分布：

| 包 | 类数 | 职责 |
|---|---:|---|
| `dev.semaweave`（顶层） | 95 | 类型/值/上下文/Abi/运行时值/签名等公共模型 |
| `dev.semaweave.compilation` | 326 | AOT 编译、语义分析、Janino 后端、模块加载、产物编解码 |
| `dev.semaweave.interpreter` | 97 | 解释层级：环境、实例、绑定、节点求值、漫游状态 |
| `dev.semaweave.program` | 48 | PortableProgram 线格式、节点记录、编解码、流式读取 |
| `dev.semaweave.registry` | 46 | 宿主注册表：类型、转换、函数、变量、绑定描述符 |
| `dev.semaweave.identity` | 4 | 指纹 / SHA-256 描述符 |
| `dev.semaweave.internal` / `internal.runtime` | 5 | 内部算术/数学内建/执行失败 |
| `dev.semaweave.backend.janino` | 1 | Janino 编译后端适配 |

引擎 jar 内 **未出现** `it/unimi`（fastutil）、`org/objectweb`（ASM）、`net/minecraft` 的类引用（二进制常量池扫描）。**【已实测】**

**【阅读源码】** `build.gradle` 依赖分层：

- 运行时随模打包：`semaweave-engine-0.1.0-SNAPSHOT.jar`、`janino-3.1.12-semaweave.jar`（本地定制）；
- 运行时 Maven 依赖：`org.codehaus.janino:commons-compiler:3.1.12`；
- `org.ow2.asm:asm / asm-tree:9.7.1` 与 `it.unimi.dsi:fastutil:8.5.9` 均为 **`compileOnly`**，运行时复用游戏/Forge 提供的同类版本，不单独打包、不 relocation。

**【已实测】** 解包官方模 `samples/ysm-3.0-snap2-forge+mc1.20.1.jar`，shadow 重定位后：

- 引擎：`com/elfmcys/ysm/internal/expression/semaweave/...`（588 个类）
- Janino：`com/elfmcys/ysm/internal/expression/janino/...`（519 个类）
- commons-compiler：`com/elfmcys/ysm/internal/expression/commonscompiler/...`（141 个类）
- `META-INF/semaweave/build-receipt.properties`：`source-revision=e959a9c…`、`source-tree-sha256=9d132029…`、`artifact-abi=0.1.0`。

构建脚本 `build.gradle` 的 relocation 规则与上述一致；引擎源码收据（source-revision / source-tree SHA-256）随 jar 内 `build-receipt.properties` 分发。参考文章称打包验证会记录两个 companion JAR 的 SHA-256；对应校验脚本 `gradle/expression-verification.gradle` 未包含在本次 recon 快照中，未能逐行复核。

### 2.2 PortableProgram 线格式（【已实测】＋【阅读源码】）

Proto 信封（`src/main/proto/common/program.proto`）：

```proto
message Program {
  uint32 format = 1;
  oneof payload { bytes bytecode = 2; string source = 3; }
}
```

引擎内部信封（`dev.semaweave.program.EncodedProgram`，record）：`int formatId` + `ReadOnlyBytes payload`；编解码接口 `PortableProgramCodec`：

- `encode(PortableProgram)` → `EncodedProgram`
- `decode(int formatId, byte[])` / `decode(EncodedProgram)` → `PortableProgram`
- `validate(...)`、`canonicalZero()`

`PortableProgram` 仅含 `List<ProgramNode> roots()`；`PortablePrograms.ofRoots(List)` 构造。**【已实测】** 版本 1 编解码器为 `dev.semaweave.program.PortableProgramV1Codec`，`formatId=1`。

**节点目录（`ProgramNode` 记录类型，harness 反射枚举得到，【已实测】）**：

| 记录类型 | 组件 | 语义 |
|---|---|---|
| `F32` | `int rawBits`（`static of(float)`） | 32 位浮点常量 |
| `Bool` | `boolean value` | 布尔常量 |
| `StringLiteral` | `String value` | 字符串常量 |
| `Unset` | 无 | 空值 / NOP |
| `Symbol` | `SymbolRef ref, AccessForm accessForm, List<ProgramNode> arguments` | 符号读取/调用 |
| `SymbolRef` | `SymbolDomain domain, String name` | 符号定位键 |
| `Member` | `ProgramNode target, String member` | 成员取值 |
| `Index` | `ProgramNode target, ProgramNode index` | 下标取值 |
| `Unary` | `UnaryOperator operator, ProgramNode operand` | 一元运算 |
| `Binary` | `BinaryOperator operator, left, right` | 二元运算 |
| `Math` | `MathOperator operator, List arguments` | 数学内建调用 |
| `Coalesce` | `left, right` | 空值合并 |
| `Conditional` | `condition, ifTrue, ifFalse` | 三元/条件 |
| `Assignment` | `target, value` | 赋值 |
| `Block` | `List<ProgramNode> children` | 语句块 |
| `Control` | `ControlOperator operator, Optional<ProgramNode> value` | return / break / continue |
| `Loop` | `count, body` | 计数循环 |
| `ForEach` | `SymbolRef local, iterable, body` | 遍历 |
| `WithContext` | `subject, body` | `->` 上下文箭头 |

**枚举取值（【已实测】）**：

- `SymbolDomain`：`INSTANCE`(1) / `LOCAL`(2) / `EXTERNAL`(3) / `USER_FUNCTION`(4)
- `AccessForm`：`READ` / `INVOKE`
- `BinaryOperator`：`AND, OR, LT, LTE, GT, GTE, EQ, NEQ, ADD, SUB, MUL, DIV`（12 个）
- `UnaryOperator`：`LOGICAL_NOT, NEGATE, POSITIVE`
- `ControlOperator`：`RETURN, BREAK, CONTINUE`
- `MathOperator`：`ABS, CLAMP, COS_DEGREES, EXP, FLOOR, LERP, MAX, WRAP_DEGREES, MIN, REMAINDER, POW, ROUND, …`（`math.abs`…`math.sqrt` 一类内建）

线格式不是栈式指令序列：首字节为根语句数（VarInt），随后每个节点以「操作码 + 操作数 + 子树」递归编码，子节点跟随父节点。harness 实测编码出的字节流与第三方反编译记录的操作码布局一致（`0b` 条件、`09` 二元、`07` EQ、`05` 符号、`01` INSTANCE、`04` UNSET、`01` F32）。

### 2.3 执行模型：双层级（【阅读/反编译推断】，签名经 `javap` 核实）

**解释层级（`dev.semaweave.interpreter`）**

- `InterpreterEnvironment<C>`：注册表快照 + `BindingPlan` + `CompilerOptions` + `InterpreterFunctions`（用户函数回链）；
  - `prepare(InterpreterSource)` → `InterpreterProgram`
  - `newInstance(ProviderInstanceTable, InterpreterRoamingState, InterpreterDiagnostics)` → `InterpreterInstance<C>`
- `InterpreterInstance<C>`：`execute / executeFloat / executeBoolean / executeVoid(InterpreterProgram, C context, SubjectBinding, ExecutionFrame, List<InterpretedValue>)`；
- `InterpreterSource`：`ProgramKey, EncodedProgram, ProgramEntrySignature, DiagnosticLocation, EntryPermissions, Map<LocalName,String> roamingSlots`；
- 绑定探针接口：`InterpreterBindings<C>.bind(SymbolKey, AccessForm, arity)` → `Access<C>`；`Access.bind(List<Expression<S>>, Function<S,Invocation<C>>)` → `Expression<S>`；`Expression.value(S)` 返回 `InterpretedValue`。**这是解释层级上记录「符号读取/调用取值」的天然包装点。**

**AOT 层级（`dev.semaweave.compilation` + `backend.janino`）**

- 编译器接口 `ExpressionAotCompiler<C>.compile(TaskContext, CompilationUnit, HostAbi, RegistrySnapshot<C>, CompilerOptions, IdentityHashAlgorithm)`；
- `DefaultExpressionAotCompiler` 调用 `DeterministicJavaGenerator`（产出 `JaninoAst`/`JaninoWriter`/`JaninoMethodSplitter`），由 `backend.janino.JaninoJavaCompilerBackend` 经 `org.codehaus.janino.Compiler` / `ClassLoaderIClassLoader` / `IClassLoader` 编译为 JVM 字节码；
- 模块加载：`ModuleLoaders.standard()` → `ModuleLoader<C>.load(TaskContext, CompiledArtifact, ExpectedArtifactIdentity, RegistrySnapshot<C>, ClassLoader, IdentityHashAlgorithm)` → `CompiledModuleResource<C>`；
  - `CompiledModuleResource.retain()` → `ResourceLease<C>`；`newInstance(RuntimeLinkage<C>, CompiledRoamingState)` → `CompiledModuleInstance<C>`
  - `CompiledModuleInstance<C>`：`executeValue / executeFloat / executeBoolean / executeVoid(ProgramRef, C, SubjectBinding, ExecutionFrame, ProgramArguments)`；
- 产物编解码：`ArtifactV1Codec` / `CompiledArtifact` / `CompiledArtifactIdentity`，含指纹与 ABI 校验。

**关键判断**：AOT 生成的类是按「实际加载的引擎包名」生成的（relocation 后宿主从 manifest 的 `rootBinaryName()` / `generatedPackage()` 读生成名），生成代码直接回调宿主绑定的 Java 方法；解释层级则通过 `InterpreterBindings`/`ProviderInstanceTable` 回调。

### 2.4 ABI 与宿主依赖（【阅读源码】）

- YSM 侧 `ExpressionHost`（`com.elfmcys.ysm.expression.host.ExpressionHost`）是冻结的注册表/上下文 ABI/提供者链接权威：`ContextType<MolangContext>`、`RegistrySnapshot<MolangContext>`、内置函数/变量/类型/转换清单（`ManifestEntry`）、`HostAbi`（SHA-256 指纹）。
- `ExpressionHost.create(...)` 直接引用 `net.minecraft.world.entity.Entity.class`，并注册 fastutil `FloatList` 作为事件参数载体、`MolangVector`/`MolangContext` 等宿主类型；内置函数以 `JavaMemberBinding`（静态方法 + `MethodType`）登记在各 `EntityComponent` 实现上。
- 引擎 jar 本身不依赖 MC/fastutil/ASM；**MC/fastutil 耦合发生在 YSM 宿主层**（`ExpressionHost` / `MolangContext` / `ComponentScope` / 各 builtin 组件）。
- 哈希算法由宿主注入：`ExpressionIdentityHash.SHA_256`（`ysm:sha-256`, ABI 1，`MessageDigest` SHA-256），实现 `IdentityHashAlgorithm`。

---

## 3. 动态追踪可行性评估

### 3.1 (a) JVM 侧手段

| 手段 | 可行性 | 说明 / 探针点 |
|---|---|---|
| **纯 Java harness（离线）** | **部分已实测可行** | 引擎 jar 单独入 CP 即可解码/解释执行 host 无关表达式（见 §4）。扩展方向：自建空注册表快照 → 包装 `InterpreterBindings.Access/Expression` 记录每次符号读取与 `value()` 结果；用 `ProviderInstanceTable` 注入伪造的宿主对象；AOT 层级另挂 Janino + commons-compiler 走 `ModuleLoader.standard()`。 |
| **Java Agent / JVMTI 附着** | 可行但需 MC 运行时 | 附着到真实 MC 客户端，retransform 引擎/宿主类；可在 `InterpreterBindings.bind`、宿主 `JavaMemberBinding` 静态方法、`CompiledModuleInstance.execute*` 处插桩。本环境无 MC，未实测。 |
| **ByteBuddy / ASM 插桩** | 可行，需补依赖 | ByteBuddy/ASM 未随引擎分发；`build.gradle` 中 ASM 为 compileOnly。离线 harness 可手写 ASM 或引 Maven Central 的 ByteBuddy；对真实客户端则需 Agent 内自带。 |
| **宿主方法 hook（最稳）** | 推荐 | 内置函数/查询最终回调宿主登记的静态方法（`HostBindings`、各 `AnimationBuiltins/EntityBuiltins/…` 组件方法）。在这些方法入口记录调用名、参数、返回值，不依赖引擎内部结构，解释/AOT 两层都会经过。 |
| **改写生成的 Java 源码/AST** | 仅 AOT 层级 | AOT 走 `DeterministicJavaGenerator`→Janino AST；可在生成期插入日志语句，但产物是编译后字节码、离线样本内没有源码；需要在 harness 内重新编译样本程序才插得进去。 |

### 3.2 (b) 原生 DBI（Frida / Stalker）

**【工程判断，依据 §2.3 运行模型】** 不推荐、基本不可用：

- 表达式不编译为原生机器码：解释层级跑在 JVM 对象（`InterpretedValue`/节点）之上，引擎方法自身被 JIT；AOT 层级产物是 JVM 字节码，由 JVM 解释/JIT 执行；
- 原生层没有稳定的「表达式求值函数边界」，HotSpot 还会随时替换 JIT 代码；Frida Stalker 跟踪 JIT 代码噪音大、易失同步；
- 符号/取值在 JVM 堆对象与宿主 Java 对象里，原生 DBI 看不到语义。

结论：若必须追踪，优先 JVM 层；原生 DBI 仅适合排查 JVM 崩溃/原生绑定问题，不适合表达式语义恢复。

### 3.3 (c) 官方调试 / 日志 / 诊断开关（【阅读源码】）

**trace 通道**

- 构建期注入 `ysm.trace_<network|storage|resource|entity|animation|gui>` 系统属性 / `YSM_TRACE_<CATEGORY>` 环境变量；游戏内命令 `/ysm trace animation global|target <面板>|<布尔>` 开关对应 `TraceScope`。
- `MolangTrace.parseFailure(...)`：仅在 **GLOBAL** ANIMATION trace 范围下上报源码级解析诊断；不是逐次求值记录。
- 执行失败走 `RuntimeDiagnostics` / `ExecutionFailure`（原因：用户函数深度、陈旧世代、实例执行），正常日志级别 `DEBUG`，挂调试源时升 `WARN`。

**调试覆盖层通道**

- 仅在调试动画评估时 `AnimationEvent.getDebugSource()` 非空（`DebugSource`），`debug_output*`、`dump_mods/dump_effects/dump_biome/dump_equipped_item/dump_relative_block` 等内建函数才向覆盖层打印；`enabled()` 返回 `debug != null`。
- 这些是「表达式主动调用的调试输出」，**不是**引擎对每个符号读取/每次求值的自动打点。

**结论**：官方没有暴露「记录表达式逐次读取的符号名、域、取值、调用参数」的开关；要拿到这类数据必须自行插桩或包装绑定层。

---

## 4. 本环境已实测

环境：Ubuntu 22.04 VM，JDK21（`tools/jdk-21.0.13.1+2`，`javac/java/javap`），无 MC/无 GUI；harness 源码与日志在 `route-2-artifacts/harness/`、`route-2-artifacts/Harness*.log`。

### 4.1 探针 1：codec 往返 + 节点目录（`HarnessMain`）

**【已实测】** 纯引擎 jar 入 CP：

- `codec = dev.semaweave.program.PortableProgramV1Codec`，`formatId=1`；
- 构造 `(v.wa == 2) ? 1 : unset` 并编码：`payloadBytes=21`，十六进制
  `01 0b 09 07 05 01 02 77 61 00 01 00 00 00 40 01 00 00 80 3f 04`；
- 解码回树：`Conditional → Binary(EQ) → Symbol(INSTANCE,"wa",READ) + F32(2.0)；F32(1.0)；Unset`，往返一致；
- `canonicalZero()`：`payloadBytes=6`，解码 1 个根节点；
- 坏包校验：`validate` 抛 `ProgramStructuralException: INVALID_BOOL at payload offset 2`；
- 反射枚举出 19 个 `ProgramNode` 记录类型（见 §2.2 表）。

### 4.2 探针 2：空解释环境构造（`Harness2Main`）

**【已实测】** 自供 SHA-256 `IdentityHashAlgorithm`（`ysm:sha-256`, ABI 1），`ContextTypes.create("route2:probe", 1, Object.class, SHA256)`，`ExpressionRegistry.builder(...).freeze()`（`providers=0, functions=0, types=0`），`BindingPlan.identity()`，`CompilerOptions.DEFAULT`，空 `InterpreterFunctions`（`bind→Missing`，`acquire→Absent`）：

- `InterpreterEnvironment` 成功构造：`dev.semaweave.interpreter.InterpreterEnvironment`。

### 4.3 探针 3：host 无关常量表达式执行（`Harness3Main`）

**【已实测】** 程序 `1 + 2`：

- 编码 `payloadBytes=13`；`prepare` 成功，`warnings=0`；
- `ProviderInstanceTable.create(snapshot, BindingPlan.identity(), Map.of())`，`newRoamingState(CONSUMER)`，`newInstance(..., InterpreterDiagnostics.NONE)`；
- `executeFloat(prepared, null, null, frame, List.of())` → **`3.0`**。
- **额外验证**：去掉 Janino、commons-compiler 后仅以引擎 jar 入 CP 重跑，结果仍为 `3.0`——解释/解码路径不依赖 Janino 后端。

### 4.4 探针 4：未知宿主符号行为（`Harness4Main`）

**【已实测】** 单符号 `instance:wa`（READ）：

- `prepare` 通过，`warnings=0`；
- 空 provider 表下 `executeFloat` → **`0.0`**（空宿主回落默认值；不代表实体/查询真实取值）。

### 4.5 实测未能完成的部分

- **AOT 层级未跑通**：未在 harness 内构造 `CompilationUnit`、经 `ExpressionAotCompiler.compile` 生成 `CompiledArtifact` 并由 `ModuleLoader.standard()` 加载执行；签名已从 `javap` 取得（§2.3）。
- **未挂真实 MC 客户端**：无法观测游戏内实体/查询/漫游变量的真实求值与覆盖层调试输出。
- **未解析真实 `.mxc` 内的表达式载荷**：本次 harness 直接以代码构造 `PortableProgram`；从 `.mxc` 容器取出 `ProgramProto`（`format` + `bytecode`）→ `EncodedProgram` 的映射见 `EncodedProgramMapper`（`fromProto/decode`），属路线①解析范围。

---

## 5. 仅凭动态追踪能拿到什么 / 拿不到什么

### 5.1 能拿到（受控条件下）

- **求值路径与调用关系**：被执行了哪些节点、条件分支走向、循环/遍历次数、用户函数调用链；
- **符号读取清单**：读了哪些域/名字（instance/local/external/user_function）、是否 INVOKE、参数个数；
- **受控输入下的取值**：在伪造/注入的宿主状态下，符号与内置函数的返回值；真实客户端上则是实体/查询/事件参数/漫游变量的真实运行时值；
- **宿主解析结果**：哪些 provider/内置函数被解析、参数类型与转换是否成功、缺失/未绑定符号的回落情况；
- **执行失败归因**：深度超限、世代陈旧、实例执行错误及出处（`ExecutionFailure` provenance）。

### 5.2 拿不到 / 无法保证

- **原始 Molang 文本**：注释、空白、缩进、换行、格式化在导出前丢失；符号名被小写化（`v.L1_P1 → l1_p1`）并加 `__ysm_roaming_` 等前缀，`v./t./q./c./fn.` 等前缀记号在字节码里转为域+改名后的名字。**大小写与原名不可逆**，动态追踪也无法还原；
- **未执行分支/死代码**：不被求值的表达式不会留下运行时痕迹；
- **真实宿主未知状态的离线取值**：空 harness 回落 `0.0`/默认值；没有模拟实体、查询、事件参数、漫游状态就得不到真实数；
- **跨模型上下文**：用户函数/借用函数在本模型外的实现，离线 harness 无对应 provider；
- **反推原始工程结构**：预渲染几何、音频/纹理已在导出时有损转码，与表达式追踪无关，一并不可恢复。

### 5.3 离线 Linux 搭 harness 的条件盘点

| 所需组件 | 引擎内自带？ | 离线 harness 处置 |
|---|---|---|
| 引擎 jar（codec + 解释 + 注册表模型） | 是 | 直接加载（已实测） |
| Janino + commons-compiler | 否（仅 AOT 编译需要） | 需 Maven Central 取 commons-compiler 3.1.12；本地定制 Janino 用 `libs/janino-3.1.12-semaweave.jar`；解释路径不需要 |
| `IdentityHashAlgorithm` 实现 | 否（宿主注入） | 自写 SHA-256 实现（harness 已演示） |
| 注册表快照 / `ContextType` / `BindingPlan` | 接口在引擎内；真实清单在 YSM 宿主 | 空注册表可构造；要解析真实符号需重建类型/转换/内置函数/变量/转换清单 |
| `SubjectBinding` / `ProviderInstanceTable` / 宿主对象 | 接口在引擎内；实现由 YSM 宿主提供 | 注入伪造 provider 表 + 假 `SubjectBinding`；模拟 query/entity/roaming 取值 |
| fastutil `FloatList` 载体 | 引擎不引用；YSM 宿主注册 | 仅在重建事件参数载体时需要（可用游戏/Forge 提供版本或自行替身） |
| ASM / asm-tree | 引擎不引用 | 仅插桩工具需要，非执行必需 |
| Minecraft 类 | 不需要于解释/codec 路径 | 原则上离线 harness 可不引 MC；但完整复刻宿主绑定（实体类型、内置函数方法）工作量大 |

---

## 6. 硬性阻塞

1. **本环境无 Minecraft 运行时**：无法附着 Agent/JVMTI、无法观察真实客户端求值、无法触发 `DebugSource` 覆盖层；现有实测只覆盖引擎离线层。
2. **宿主注册表重建成本高**：`ExpressionHost.create` 直接绑定 `net.minecraft.entity.Entity` 与 fastutil/宿主类型；离线 harness 要解析真实符号，必须重建类型、转换、内置函数/变量、subject 访问器与绑定计划——这是本路线最大的工程量。
3. **原始文本不可恢复**：无论追踪与否，注释/格式化/原始大小写/符号原名在导出阶段已丢失，属格式级不可逆。
4. **AOT 产物离线不可读源码**：样本内只有编译后的模块产物；要在 AOT 层插桩，必须在 harness 内重新编译样本程序，无法直接改写已分发字节码里的「源码」。
5. **真实宿主取值依赖模拟状态**：离线侧不模拟实体/查询/事件参数/漫游变量时，未知符号只能得到默认回落值，不能当作真实运行时证据。
6. **第三方运行时依赖未随引擎分发**：commons-compiler 需联网取 Maven Central；定制 Janino 仅在本地 `libs/`；fastutil/ASM 走游戏/Forge 提供版本。

---

## 7. 建议下一步

1. **扩展离线 harness（优先）**：在现有 `Harness3Main/4Main` 基础上，实现可注入的伪造 `ProviderInstanceTable` 与假 `SubjectBinding`，把 `InterpreterBindings.Access/Expression` 包一层记录器：逐条落盘「符号域、名字、访问形式、参数、返回值、类型、是否缺失」。
2. **打通 AOT 层级**：挂 Janino + commons-compiler，构造 `CompilationUnit`，经 `ExpressionAotCompiler.compile` → `ModuleLoader.standard().load` → `CompiledModuleResource.newInstance`，验证生成模块的 `execute*` 可在离线 harness 跑通；记录生成类的 `rootBinaryName()/generatedPackage()`。
3. **接入真实样本**：在路线①解析出 `.mxc` 内 `ProgramProto`（format+bytecode）后，用 `EncodedProgramMapper` 同款路径喂给 harness；先跑常量/字面量程序，再逐步补宿主替身。
4. **Agent 方案备用**：若需要真实客户端数据，制作一个 Java Agent，插桩点选在宿主 `JavaMemberBinding` 静态方法与 `CompiledModuleInstance.execute*`；在 dev 客户端开 `/ysm trace animation global`，对照离线 harness 记录。
5. **与路线①交叉验证**：把第三方 `MolangDecompiler.cpp` 从字节码重建的语义等价 Molang，用 harness 以相同输入重放，比对取值与分支走向，验证离线重建结果的正确性。
6. **补全运行时依赖清单**：在 harness 内固化 commons-compiler 3.1.12 坐标与定制 Janino 来源；记录 fastutil/ASM 在目标运行时由谁提供，避免离线/在线两侧类路径不一致。

---

## 8. 证据来源

### 8.1 本地材料（只读）

- 引擎源码树：`recon/ysm-src/src/main/java/com/elfmcys/ysm/expression/`
  - 前端：`frontend/MolangFrontend.java`（Molang 源 → PortableProgram 编码）
  - 宿主：`host/ExpressionHost.java`、`host/MolangContext.java`、`host/ComponentScope.java`、`host/builtin/*Builtins.java`、`host/AnimationDiagnostics.java`、`host/ExecutionFailure.java`
  - AOT/运行时：`aot/EntityExpressionRuntime.java`、`aot/InterpretedExpressionPrograms.java`、`aot/InterpreterRuntimeUse.java`、`aot/ExpressionArtifactStore.java`
  - 映射：`expression/EncodedProgramMapper.java`
- Proto：`src/main/proto/common/program.proto`、`docs/standards/model-schema/proto/expression/program.proto`
- 构建：`build.gradle`（依赖分层、relocation 规则、trace 环境变量）
- 引擎 jar：`libs/semaweave-engine-0.1.0-SNAPSHOT.jar`（623 类；解包目录 `route-2-artifacts/jar-extract/`，类清单 `route-2-artifacts/engine-classes.txt`）
- 定制 Janino：`libs/janino-3.1.12-semaweave.jar`（521 类；解包 `route-2-artifacts/janino-extract/`）
- 官方模 jar：`samples/ysm-3.0-snap2-forge+mc1.20.1.jar`（解包 `route-2-artifacts/mod-extract/`；relocation 后引擎 588 / janino 519 / commons-compiler 141 类；`META-INF/semaweave/build-receipt.properties`）
- 第三方离线反编译：`recon/YSMParser/YSMParser/parsers/v4/MolangDecompiler.cpp`（操作码/域/优先级枚举，与引擎节点目录互证）
- 工具箱：`recon/toolbox/TECHNICAL.md`（自带 TS Molang 解释器，与 Semaweave 引擎无关，仅作对照）

### 8.2 本环境产物

- `route-2-artifacts/harness/HarnessMain.java` / `Harness2Main.java` / `Harness3Main.java` / `Harness4Main.java`（编译产物 `harness/out/`）
- `route-2-artifacts/HarnessMain.log` / `Harness2Main.log` / `Harness3Main.log` / `Harness4Main.log`（实测输出）
- `route-2-artifacts/libs/commons-compiler-3.1.12.jar`（Maven Central 拉取，备用 AOT 路径）
- `route-2-artifacts/engine-classes.txt`（引擎 jar 全量类名清单）

### 8.3 外部参考

- 参考文章：https://cubk.cn/articles/lifting-ysm-mxc-format （`.mxc` 容器、Semaweave 字节码操作码/域/改名规则、AOT 依赖与打包验证说明）
-  Maven Central：`org.codehaus.janino:commons-compiler:3.1.12`（已下载验证可达）

### 8.4 未复核 / 缺口

- `gradle/expression-verification.gradle` 等打包校验脚本未包含在 recon 快照内；「两个 companion JAR SHA-256 记录」一说来自参考文章与 `build-receipt.properties` 旁证，未逐行复核。
- AOT 编译/加载/执行链路在本环境未实测；其接口签名来自 `javap` 静态反汇编，行为描述属推断。
