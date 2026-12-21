# YSM 3.0 `.mxc` 逆向：5.3 协同闭环实测报告

> 时间：2026-12-21（UTC+8）　环境：Ubuntu 22.04 Linux VM（4 核 / 8 GB，无 GUI / 无 Minecraft 运行时 / 无 Blockbench / 无 IDA）
> 结论先行：**在不依赖游戏、不依赖任何第三方解析器的前提下，用 4 个真实 `.mxc` 样本跑通了“容器校验 → manifest/model 解析 → Semaweave 字节码反编译 → 第三方工具交叉复核 → 与原版源模型字段逐项对账”的完整闭环。** 同时实测纠正了参考文章的一处范围表述：mxc 的烘焙模型**仍然保留了骨骼级 pivot / rotation / parent / 名称**（100% 精确），被擦除的是**立方体（cube）级**的 origin/size/pivot/rotation/uv-box。

---

## 1. 样本：怎么来的（如实说明来源）

公开渠道排查结果：`YesSteveModel/YesSteveModel` 3.0-snapshot1 发布的 jar（53.9 MB）里没有 `.mxc`；`YesSteveModel/YSM-Model` 仓库只有 182 个 `.bbmodel`；`Elaina69/Yes-Steve-Model-Repo` 只有旧版 `.ysm`；Modrinth / ysm.rip 未检索到可下载的 `.mxc`（ysm.rip 通过当前代理返回 502）。**因此本轮没有拿到“野生作者导出的 mxc”，而是用官方 3.0-snap2 编译链把官方内置源模型（`assets/ysm/builtin/default` 与 `wine_fox/01_taisho_maid、07_jk、22_elf`）编译成 mxc**——字节完全由官方 `ModelParser.compile`（`RawModelAssembler` + `ModelFileWriter` + 真 `libysm.so`）产出，可视为真实、规范的 mxc 样本。

- 官方 jar：`samples/ysm-3.0-snap2-forge+mc1.20.1.jar`（sha256 `2e199bb9…f277e`）
- 无头编译驱动：`work/driver/src/MxcCompile.java`（JDK 21 + jar 内 `META-INF/native/libysm.so` + toolbox 的 `net.minecraft.util.StringUtil` 空实现桩 + Maven 运行期依赖，见 `work/libs/`）
  - 关键调用：`new Directory(src)` → `ModelParser.compile(dir, out, DefaultAnimationFilter.keepAll())` → 输出 `work/mxc/<name>/<hash>.mxc`
- 样本（`samples/mxc/`，哈希见 `SHA256SUMS`）：

| 样本 | 大小 | 容器块数 | 渲染目标 | Semaweave 程序数 | 解码成功 |
|---|---:|---:|---|---:|---:|
| `default.mxc` | 368,082 B | 28 | player×1, projectile×4, vehicle×3 | 1388 | 1388 (100%) |
| `wine_fox_01_taisho_maid.mxc` | 1,546,432 B | 58 | player×1, projectile×2, vehicle×4 | 881 | 881 (100%) |
| `wine_fox_07_jk.mxc` | 830,266 B | 23 | player×1 | 797 | 797 (100%) |
| `wine_fox_22_elf.mxc` | 1,507,739 B | 43 | player×1, projectile×1 | 1449 | 1449 (100%) |
| **合计** | 4,252,519 B | — | 18 个目标 | **4515** | **4515 (100%)** |

> `modelId`（manifest 属性 2）：default `hash:dab790f5…fe305`；01 `hash:d7f5dcab…0dd2`；07 `hash:346b6d2d…c68b`；22 `hash:be1fddaf…d41f`。编译诊断：default 0 条，其余各 4 条（上游解析器对源模型的告警，不影响产物）。

---

## 2. 独立 Python 解析器（不读官方 Java 代码实现，按 `docs/standards/asset-container.md` + proto 写）

文件：`work/mxc_tool.py`（容器 + protobuf wire 解码 + manifest/ModelData/Controller 结构化解码），`work/semaw_dec.py`（Semaweave 字节码解码 + 反编译），`work/batch_decode.py`，`work/compare_source.py`，`work/compare_ysmp.py`，`work/compare_cubes.py`。

对 4 个样本逐项校验通过（严格 fail-closed）：
- magic `EF BB BF "YSGP2\n\n"`、NUL 结尾 summary（如 `Default`）、64 字节 header（`headerSize=64`，版本 `0.1.2-unstable`，schema `mixel/character`，4 个 schema property：`0=0.1.2-unstable`、`2=hash:…`、`1=Yes Steve Model(ysm) vdev`、`3=(unsigned)`）
- chunk table（`manifest` + 若干 `blob-N`，编码 `zstd` / `WEBP` / `AVIF` / `JPEG`，`decodeSize` 对图片复用为 `(w<<16)|h`，如 `8388736=128×128`、`4194368=64×64`）
- verification chunk（`BLAKE3`，`hash32 + u16 signLength(=0)`），重算 `BLAKE3([0,chunkDataOffset))` 与 `containerId` 一致
- 每个普通 chunk 的 padding 全零、stored size / zstd 解压长度 / logical BLAKE3 哈希与 chunk table 逐项一致、文件末尾无尾随字节
- `manifest` protobuf 解析出 8/7/1/2 个渲染目标（id、kind、match 实体、blob_id、纹理名、stats：bones/cubes/faces、roaming_fields）
- ModelData（`blob-N` 解压后）：`geo_models`（main/arm：骨骼数、绑定盒数）、`animation_files`（12/6/5/8 个）、`animation_controllers`、`physics`（均为空）

实测几何规模（player/main）：default 64 骨骼/172 立方体/1032 面；01 195/490/2940；07_jk 113/335/2010；22_elf 226/513/3078。立方体 `Cubes` 消息中每个 `CubeLegacy` 为 `faceCount + pos(24 float) + pos_indices(24) + uv(2 float) + uv_indices(24) + normal(18 float)`。

---

## 3. Semaweave 字节码：真实样本全量反编译

- 位置：每个 `AnimationFile → Animation → BoneAnimation → *KeyFrame.{pre,post} → ExpressionValue.program`（`common.Program{format, bytecode|source}`）与 `instruction_keyframes[].programs`，以及控制器 `state.on_entry/on_exit/transitions[].condition/animations[].condition`、`StringData.user_functions[].body`。
- 实测：4 个样本共 **4515 个程序全部是 `bytecode` 形式（`source` 字段 0 个）**，说明 Molang 原文确实不落盘。
- 解码器 `work/semaw_dec.py`：按实测字节与 OpenYSM `MolangDecompiler.cpp` 的布局实现 18 种 tag（0x01–0x12）。**4515/4515 解码成功、0 失败、0 尾随字节**。
- 节点覆盖直方图（4 样本合计）：`Binary 9324, Symbol 9530, F32 13656, Unary 2892, Conditional 2387, Unset 1282, Assignment 702, Bool 577, String 411, Coalesce 3`；`Member/Index/Block/Control/Loop/ForEach/WithContext/Math` 在内置语料中未出现（覆盖率 10/18；未覆盖节点由 5.3 的引擎对照支线用构造表达式验证）。
- 名字还原：domain 1 `wa→v.wa`、`__ysm_roaming_a→v.roaming.a`；2 `tmp→t.tmp`；3 `query:xxx→q.xxx`、`ysm.context:xxx→c.xxx`、`ysm:foo→ysm.foo`、`math:sin→math.sin`、其他命名空间保留 `ns.member`；4 `ns:foo→fn.foo`。全部小写（原文大小写不可逆）。
- 输出样例（真实字节）：
  - `v.roaming.a = 1 - v.roaming.b;`
  - `v.roaming.b = v.roaming.a;`
  - `-0.75 * ysm.head_pitch + (ctrl.elytra_fly == true ? -40 : 0);`
  - `ysm.head_yaw < 0 ? -10 - 0.7 * ysm.head_yaw : -10 - 0.2 * ysm.head_yaw;`
  - 文章样例（按文章 hex 手搓字节喂给解码器）：`v.roaming.a == 0 ? (v.wa == 2 ? 1) : 1;` ✓
- 与原版源模型动画 JSON 里的 Molang 原文逐条（小写化、去空白、数字归一后）比对：**2768 / 4427 = 62.5% 字面一致**（default 81.0%、01 55.6%、07 59.2%、22 50.4%）。不一致样例经抽查主要是编译器**常量折叠/代数重排**（如 `ysm.head_yaw < 0 ? -10 - 0.7*ysm.head_yaw : …`、`29.7174` 常量）以及浮点写法差异，不是解码错误；语义等价性以 5.3 引擎支线的 round-trip 为准。

---

## 4. 交叉验证：第三方 OpenYSM YSMParser v0.4.1

- 官方 release 的 `linux-x64` 二进制在本机缺 `GLIBC_2.38/GLIBCXX_3.4.32`；**从源码原生编译成功**（`recon/YSMParser` + `work/ysmp-build`，`cmake -G Ninja`，148 步 0 错，产物 `work/ysmp-build/YSMParser/YSMParser`）。
- 对 4 个样本运行：**4/4 成功**，导出 136 个文件（models 22、animations 38、textures 26、sounds 14、controller 2、avatar 22、lang 8），识别为 `v4`、`container 0.1.2-unstable, schema mixel/character`。→ 说明官方编译器产出的 mxc 与独立解析器完全互通。
- 反向对账（YSMParser 还原的 Blockbench JSON vs 原始源模型 JSON）：
  - **骨骼级**：8 个几何文件（main+arm）共 644 根骨骼，**名称、parent、pivot、rotation 全部 100% 匹配**（pivot 最大误差 0.000，rotation 最大误差 0.00°）。
  - **立方体级（多重集、0.1 舍入）**：default/main `size 172/172、rotation 172/172、uv 172/172、origin 97/172`；wine_fox_01 `origin 89/490、size 272/490、rotation 444/490、uv 2/490`；07_jk `origin 95/335、size 309/335、rotation 303/335、uv 303/335`；22_elf `origin 144/513、size 378/513、rotation 427/513、uv 422/513`。**cube 级 origin/uv-box 的反推在复杂模型上明显不唯一/会落空**（README 也承认“反推参数可能与原文件有出入、视觉一致即可”）；注意这是“参数逐字命中率”，不是视觉误差。

---

## 5. 关键实测发现（对四条路线的影响）

1. **骨骼级 pivot / rotation 没有丢。** BakedModel `GeoModel.bones[]` 的 `pivot`、`rotate`、`parent`、`name` 字段在所有样本中均存在；与源模型逐根比对 644/644 完全一致，换算关系为：`pivot' = (-x, y, z)`（X 镜像，Blockbench 右手→YSM 坐标系），`rotate' = radians(-rx, -ry, rz)`（X/Y 取反，Z 不变；实测角度误差 <0.01°）。参考文章“origin/size/pivot/rotation 被擦除”应限定为**cube 级**字段。
2. **cube 级只有顶点/法线/UV 索引**；cube 的 rotation 被烘焙进顶点（非轴对齐法线的 cube 数与源模型带 rotation 的 cube 数大体一致：default 84/84、07_jk 255/255，01 372/375、22 329/359——差异应来自 90° 倍数/零旋转，未深究）。需要几何拟合或先验补全的仅是 cube 级 origin/size/pivot/rotation/uv-box。
3. **Semaweave 字节码可 100% 逐节点还原为语法树**（真实 4515 个程序全部解码），变成可再导入的 Molang 文本只差括号/优先级打印规则（见 5.3 支线与 `route-53-semaweave/REPORT.md`）。
4. 纹理/头像为 `WEBP/AVIF/JPEG`、音频分块存储（manifest.sounds：0/5/1/8 个）；mxc 容器本身**无加密**，完整性只靠 BLAKE3，不提供作者签名。
5. 无头 Linux 可完整跑官方编译器与第三方解析器（只需 JDK21 + 真 `libysm.so` + 一个 `StringUtil` 桩 + Maven 依赖）；不需要 Minecraft / GUI。

---

## 6. 复现命令

```bash
cd <repo-root>
JDK=tools/jdk-21.0.13.1+2
CP="work/driver/out:samples/ysm-3.0-snap2-forge+mc1.20.1.jar:$(ls work/libs/*.jar | tr '\n' ':')"
# 1) 用官方编译器把内置源模型编译成 mxc
$JDK/bin/java -cp "$CP" MxcCompile work/models/assets/ysm/builtin/default work/mxc/default work/native/META-INF/native/libysm.so
# 2) 独立解析 + 校验（容器/protobuf/manifest）
python3 work/mxc_tool.py samples/mxc/default.mxc --json work/out/default.json
# 3) 全量 Semaweave 字节码反编译
python3 work/batch_decode.py samples/mxc/*.mxc
# 4) 第三方 YSMParser 交叉复核
work/ysmp-build/YSMParser/YSMParser -i samples/mxc -o work/ysmp-out
python3 work/compare_ysmp.py && python3 work/compare_cubes.py
```

## 7. 局限

- 4 个样本均为官方内置模型编译产物，非野生作者导出的 mxc（已尽力检索，未能获取）；样本数 4、均属同一作者体系（default/wine_fox），对非常规模型（physics、user_functions、动画控制器复杂逻辑、多材质 PBR）覆盖有限。
- `comparison source match 62.5%` 是字面归一化比对的保守下界，不是语义等价率。
- cube 级 fidelity 统计按 `0.1` 舍入做多重集比对，未做视觉/渲染等价校验（无 GUI）。
- 程序覆盖 10/18 种 Semaweave 节点；余下 8 种仅通过引擎支线（见 `route-53-semaweave/REPORT.md`）验证。

## 8. 证据与产物清单

| 路径 | 内容 |
|---|---|
| `samples/mxc/*.mxc`, `samples/mxc/SHA256SUMS` | 4 个真实 mxc 样本与校验和 |
| `work/driver/src/MxcCompile.java` | 官方编译链无头驱动 |
| `work/mxc_tool.py` | 独立容器 + protobuf 解析器 |
| `work/semaw_dec.py` | Semaweave 字节码解码/反编译 |
| `work/batch_decode.py` → `work/out/decode_report.json` | 4515 程序批量解码报告 |
| `work/compare_source.py` → `work/out/source_match_report.json` | 与原文 Molang 字面比对 |
| `work/out/default.json`, `work/out/default-chunks/` | default.mxc 解析与 chunk dump |
| `work/ysmp-out/` | YSMParser 还原的 136 个工程文件 |
| `work/out/ysmp_compare.json` | 骨骼级对账 |
| `recon/ysm-src/docs/standards/asset-container.md`, `recon/ysm-src/src/main/proto/**`, `recon/YSMParser/YSMParser/parsers/v4/MolangDecompiler.cpp` | 规范/协议/参考实现 |