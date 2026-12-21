# 路线③ 渲染侧逆向（从烘焙后变换矩阵 / 网格顶点拟合 pivot / origin / size / rotation / UV）预探索报告

> 探索日期：2026-12-21
> 范围：Yes Steve Model（YSM）3.0 `.mxc` 格式几何烘焙链路与几何反推可行性的实证型预探索。
> 标注约定：**【实测】**＝本环境实际运行 / 解析得到的结果；**【源码推断】**＝仅阅读官方或解析器源码得出、尚未在样本上逐项验证的结论。
> 硬约束遵守：未修改 `recon/` 下已有仓库（只读）；新产物全部落在 `route-3-artifacts/` 与本报告内；报告不含任何密钥 / token。

---

## 1. 结论摘要

1. **`.mxc` 内的几何是“骨骼局部空间（bone-local）”的顶点 + 法线 + UV 索引网格，不是世界空间预烘焙顶点**；骨骼层级（name/parent/pivot/rotate/cubeCount）在 proto 中**完整保留**，每帧渲染时再沿父链拼骨骼矩阵。Cube 自身的 `origin / size / pivot / rotation / inflate / mirror / UV 盒` 不作为字段保留，被烘焙进顶点位置与面法线。【实测 + 源码推断】
2. **骨骼级 pivot / rotation 可以精确还原**：对默认模型 64 根骨骼逐项比对 proto 与源 JSON，pivot 与 rotation 匹配率 64/64（仅符号 / 弧度换算差异）。Cube 级 `size` 在非膨胀样本上也几乎精确（中位偏差 0.000）；但 **Cube 级 pivot / origin 在旋转立方体上必然存在偏差**，样本中 pivot 最大偏差 19.46 像素、origin 最大偏差 13.84 像素。【实测】
3. **反推算法本质是“盒体拟合 + 规范正交系枚举”**：YSMParser 从面法线与 UV 等值线方向重建三个局部轴，枚举 6 轴排列 × 8 符号，按 UV 方向对齐度打分、欧拉角模长 tie-break，再用局部 AABB 反推 size / pivot / origin。旋转角只能恢复到“与观察到的法线 / UV 方向一致的规范等价姿态”，无法唯一确定原始欧拉分解。【源码推断 + 实测】
4. **信息论上不可恢复的字段**：非中心 pivot 的旋转立方体其原始 pivot 偏移、Cube inflate 数值、mirror 标志、per-face `uv_rotation`、box-uv / per-face-uv 模式标志——这些在烘焙后没有任何残留观测，渲染侧逆向无法精确还原。【源码推断 + 实测（inflate 已验证）】
5. **本环境可以落地解析链路**：上游 release 提供 `linux-x64` 预编译二进制，但因 glibc / libstdc++ 版本过新（要求 glibc 2.38、GLIBCXX_3.4.31/32）在本机（glibc 2.35、GCC 11）**无法运行**；改为从源码浅克隆 + 本机 g++11 编译 **成功**，产出的 `YSMParser-0.4.1` 可运行，已成功解析 2 个真实 `.mxc`（默认模型 44 个导出文件、taisho 模型 46 个导出文件，0 失败）。【实测】
6. **样本已具备**：`work/mxc/` 下已有 4 个真实 `.mxc`（default、01_taisho_maid、07_jk、22_elf），且与 `work/models/` 内 bundled 源 JSON 一一对应（骨骼数 / 立方体数完全吻合），可直接做“烘焙 → 反推 → 与源字段比对”的闭环。【实测】
7. 路线③**适合做“可再编辑的近似重建”和渲染等价性校验**，不适合承诺“逐字段还原原始 Blockbench 工程”；骨骼级可信，Cube 级旋转 / 膨胀 / 镜像相关字段必须标记为近似值。【综合判断】

---

## 2. 烘焙丢失与保留字段

### 2.1 格式层级（源码推断 + 实测确认）

- 导出侧：`RawModelAssembler` 读源 JSON → `GeoBuilder.build` 生成 `GeoModelProto`（bones + 序列化 Cubes）→ 写入 `.mxc` 的 `ModelData.geo_models` map（值为 protobuf bytes，zstd 压缩）。
- 运行时缓存侧：`BakedModelWriter` 另写一份客户端几何缓存（`manifest`＝同一份 GeoModelProto，`bake_hash`＝BLAKE3，`model`＝原生侧 `NativeBakedModel` 序列化负载）。该缓存是**运行时在本机生成的磁盘缓存**，不在随模型分发的 `.mxc` 内；实测 4 个 `.mxc` 的 chunk 类型只有 `manifest`、`verification`、`blob-N`，没有独立的原生 GPU 缓存块。

### 2.2 Proto Schema（`src/main/proto/asset/model/data/geo_model.proto`）

```proto
message CubeLegacy {
  uint32 faceCount = 1;
  repeated float pos = 2 [packed = true];
  repeated uint32 pos_indices = 3 [packed = true];
  repeated float uv = 4 [packed = true];
  repeated uint32 uv_indices = 5 [packed = true];
  repeated float normal = 6 [packed = true];
}
message Cubes { repeated CubeLegacy cubes_legacy = 1; }
message Bone {
  string name = 1;  optional string parent = 2;
  repeated float pivot = 3 [packed = true];
  repeated float rotate = 4 [packed = true];
  optional bool debug = 5;  optional uint32 cubeCount = 6;
}
message GeoProperties { float texture_height = 1; float texture_width = 2; }
message GeoModel { repeated Bone bones = 1; GeoProperties properties = 2; bytes cubes = 3; }
```

### 2.3 保留字段清单

| 层级 | 字段 | 状态 | 说明（源码 / 实测） |
|---|---|---|---|
| 骨骼 | `name` | 保留 | proto field 1 |
| 骨骼 | `parent` | 保留 | proto field 2；父链是层级矩阵重建的依据 |
| 骨骼 | `pivot` | 保留 | proto field 3；像素单位，写入时 x 取反（`GeoBuilder.toProto` L77-78）；读取方按契约换算 1/16 模型单位 |
| 骨骼 | `rotate` | 保留 | proto field 4；弧度，写入时 x/y 取反、z 不变（L79-81） |
| 骨骼 | `debug` | 保留 | proto field 5 |
| 骨骼 | `cubeCount` | 保留 | proto field 6；骨骼按列表顺序连续拥有该数量 Cube，所有骨骼 cubeCount 之和＝Cubes 记录总数（schema 契约，`assets-and-validation.md` L54） |
| 几何 | `texture_width / height` | 保留 | GeoProperties |
| Cube | `faceCount` | 保留 | 0–6 |
| Cube | 顶点位置池 `pos` + `pos_indices` | 保留 | ≤8 个唯一点，骨骼局部模型坐标，1 单位＝1 方块；Cube 自身旋转 / pivot 已在烘焙时作用到这些点上 |
| Cube | UV 池 `uv` + `uv_indices` | 保留 | 归一化 0..1（schema 不强制截断）；逐面 4 个 UV |
| Cube | 面法线 `normal` | 保留 | 每面一个三分量法线，已随 Cube 旋转一并旋转；schema 不强制单位长度、不从绕序重建 |
| Cube→骨骼 | 归属关系 | 保留（隐式） | 无显式 bone 索引，靠骨骼顺序 + cubeCount 游标切分；实测骨骼 / 立方体数与源 JSON 完全一致 |

### 2.4 丢失字段清单（烘焙后 proto 中无对应字段）

| 层级 | 字段 | 丢失后的表现 | 依据 |
|---|---|---|---|
| Cube | `origin` | 需由反推几何中心 / 盒体角点估算 | `GeoBuilder.buildCube` L100-118 由 origin/size/inflate 直接算出 p1..p8，origin 不入库 |
| Cube | `size` | 由烘焙后 AABB 边长反推；膨胀立方体尺寸被 inflate 污染 | 同上 |
| Cube | `inflate`（含负值） | 数值丢失；烘焙外廓＝源尺寸 + 2·inflate，反推按 inflate=0 处理会偏大 / 偏小 | `applyTransform` 不记录 inflate；实测 taisho 217 个膨胀 Cube 反推 `inflate=0`，尺寸中位偏差 1.000、最大 3.000 |
| Cube | `pivot` | 被烘焙进“绕该点旋转后的顶点”，残留只有旋转后盒体；非中心 pivot 偏移不可观测 | `CubeBuilder.applyTransform` L301-336 |
| Cube | `rotation` | 角度被烘焙进顶点 / 法线；只能反推规范等价姿态 | 同上 |
| Cube | `mirror` | 标志丢失；镜像 UV 布局可能被反推为翻转盒 | `Cube` pojo 有 mirror 字段，proto CubeLegacy 无对应位 |
| UV | 源 UV 盒（`uv` / `uv_size`）模式 | 最终 4 个 UV 保留，但“box-uv 还是 per-face-uv”的模式标志丢失； bundled 样本全部为 per-face-uv（25125 个），box-uv 路径未被样本覆盖 | `GeoBuilder.addBoxQuads / addPerFaceQuads` |
| UV | per-face `uv_rotation` | 官方解析侧本就**未实现**（`FaceUv` 中被注释掉），来源工程若使用，无法还原 | `FaceUv.java` 注释块 |
| Cube | 命名 / 注释 / 锁定等 Bedrock 附加标志 | 不入库 | pojo 与 proto 对比 |
| 模型级 | Molang 源码 | 编译为 Semaweave 字节码（另一条逆向路线，不在本报告几何范围内） | 参考文章与 `MolangDecompiler` |
| 模型级 | 原始贴图 / 音频 | 有损转码（WebP/AVIF、Opus 48 kHz），原始资产不可恢复 | 参考文章 |

### 2.5 顶点坐标系与骨骼矩阵是否保留（关键问题回答）

- **顶点空间：骨骼局部空间**。`GeoBuilder.buildCube` 只把 origin/size/inflate 与 Cube 自身 rotation/pivot 作用到顶点；**骨骼级 pivot/rotate 不烘焙进顶点**，渲染时由 GeckoLib 风格骨骼遍历（`GeoBone` 读取 proto pivot/rotate，沿 parent 链拼矩阵）逐帧施加。【源码推断：`GeoBuilder.java` L96-138、`GeoBone.java` 构造函数；实测：样本顶点量级与源模型局部坐标一致，如默认样本顶点 y≈1.53 对应源像素 y≈24.5/16】
- **变换矩阵是否保留**：proto 不存 4×4 矩阵，存的是骨骼 `pivot + rotate + parent` 三元组，矩阵在渲染侧重建。因此**骨骼层级 / 骨骼变换是保留的**；Cube 级变换矩阵没有保留。
- **保留骨骼矩阵是否足以恢复 pivot**：骨骼 pivot/rotate 本身就在 proto 里，可直接精确还原，不依赖从顶点反推；Cube pivot 则没有保留的矩阵可用。
- **没有 Cube 矩阵时如何反推旋转**：只能从面法线 / UV 等值线方向反推一个正交坐标系；欧拉角由固定 XYZ 顺序分解（`matrix_to_euler_xyz`），存在万向锁退化分支与“等价姿态”歧义。

---

## 3. YSMParser 反推算法总结

### 3.1 入口与数据流（V4 / mxc）

`YSMParserV4::convertGeometry`（`parsers/v4/YSMParserV4.cpp` L510-617）：
1. 从 `GeoModel` 读 texture 宽高；解析 `cubes` blob 为 Cubes 消息。
2. 逐骨骼：直接读 proto `name/parent/pivot/rotate/cubeCount`，pivot 反算 `(-x, y, z)`，rotate 弧度→角度并反算 `(-rx, -ry, rz)`；非零才写 `rotation` 字段。
3. 按 `cubeCount` 游标取 Cube，拆出 `faceCount / pos / pos_indices / uv / uv_indices / normal`，组装 `Face` 数组后调用 `restore_blockbench_cube`。
4. 反推失败的 Cube 计入 `failedCubes`，最终写入 warning（“N cube(s) could not be restored”）。

### 3.2 `restore_blockbench_cube` 步骤（`parsers/v3/YSMParserV3.cpp` L539-810，V3/V4 共用）

1. **缩放与吸附**：顶点 ×16 回到像素单位，四舍五入到 1e-4。
2. **面内方向提取**：对每个面的 4 条边，按“du 不变 / dv 不变”区分 UV 方向边 `T_u` / `T_v`，记录边长；法线 `n_w` 直接取用。
3. **候选轴**：法线 + `T_u` + `T_v` 作为候选轴；点积 >0.95 视为同轴去重；再用对齐度更高的法线 refine 轴方向。
4. **补全三轴**：1 根轴时叉积补另外两根；2 根轴时叉积补第三根；0 根时回退世界轴。
5. **枚举正交系**：6 种轴排列 × 8 种符号；要求行列式 >0.9；列向量正交化（第二列剔平行分量，第三列叉积生成）。
6. **打分与 tie-break**：把法线 / T_u / T_v 转到局部系，与该法线对应的期望 UV 方向（`get_expected_uv_dirs`）算点积对齐度；同分取欧拉角绝对值之和最小者。
7. **盒体拟合**：所有顶点转局部系求 AABB → 局部中心 → 世界中心；`bb_pivot = (-cx, cy, cz)`；按法线与面中心偏移定 size 符号；`bb_size = 2·半宽 − 2·inflate`；`bb_origin = bb_pivot − bb_size/2`；`bb_rotation = (-ex, -ey, +ez)`。
8. **逐面 UV 盒**：4 个 UV × 纹理宽高取 min/max 得 `uv / uv_size`；若 T_u/T_v 与期望方向反向，翻转起点与尺寸符号；按局部法线映射到 `west/east/up/down/north/south`。

### 3.3 必然误判 / 高风险几何

| 情形 | 误判表现 | 触发条件 |
|---|---|---|
| 非中心 pivot 的旋转立方体 | 反推 pivot ＝ 旋转后 AABB 中心，与原始 pivot 偏移；origin 随之偏移；旋转角本身可能正确 | Cube 有非零 rotation 且 pivot 不在盒体中心。**实测**：默认模型 84 个旋转 Cube，pivot 偏差中位 1.17、最大 19.46，origin 偏差中位 0.32、最大 13.84 |
| 等边长 / 对称立方体 | 三轴排列枚举存在多个同分解，轴归属可能被任意置换 | size 三轴近似相等、法线近似对称 |
| 万向锁 / 近奇异姿态 | 欧拉分解退化分支，角度不稳定 | 某轴接近 ±90° 锁死 |
| 薄 / 零厚度立方体 | 缺失面导致候选轴不足，叉积补轴是猜测 | 某轴 size≈0 |
| inflate 立方体 | 反推 inflate 恒为 0；尺寸按 2·inflate 偏差；负 inflate 偏小、正 inflate 偏大 | Cube 带 inflate。**实测**：taisho 217 个膨胀 Cube，反推 inflate 全 0，尺寸中位偏差 1.000、最大 3.000 |
| mirror / 镜像 UV | UV 盒可能方向翻转；mirror 标志无法恢复 | 源 Cube `mirror=true` 或骨骼镜像布局 |
| per-face uv_rotation | 未实现，旋转过的 UV 盒方向错误 | 源工程使用 UV 旋转 |
| 近重合顶点 / 非标准棱柱 / 复杂嵌套旋转 | pivot 或旋转方向算错，部件错位、崩塌（README FAQ 明示） | 顶点间距极小；嵌套多级旋转；非长方体 |
| 被剔除面 / 不连通面 | AABB 仍可拟合，但面归属与 UV 盒可能错配 | 面缺失或几何体不连通 |

> README FAQ 原话要点：烘焙只留顶点 / 面数据，反推是“猜”参数；多种参数组合可拼出相同外观，因此反推参数可能与原文件有出入，但**渲染视觉外观一致**；复杂嵌套旋转、近重合顶点、非标准几何体可能误判 pivot / 方向。

---

## 4. 本环境已实测

### 4.1 工具链盘点

| 工具 | 版本 / 状态 | 结论 |
|---|---|---|
| g++ / gcc | 11.4.0（`/usr/bin/g++-11`） | 可用；C++20 代码实测可编过 |
| cmake / make | 3.22.1 / GNU Make | 可用 |
| Python | 3.12.11；`blake3 1.0.12`、`zstandard` 已装 | 可独立解析 mxc 容器与 proto |
| Node | 22.23.4 | 可用（WASM 路线备用） |
| JDK | 本地 `tools/jdk-21.0.13.1+2` | 官方 Java 编译 / 驱动备用 |
| zstd 头文件 | `/usr/include/zstd.h` 存在；pkg-config 未注册 | 源码侧 zstd 为 vendored 静态构建，不依赖系统 pkg-config |
| sudo | 免密可用 | 但本次未安装系统包 |

### 4.2 预编译二进制核查（release v0.4.1）

- **【实测】** release 资产存在 `YSMParser-0.4.1-linux-x64.tar.gz`（2,109,827 字节，x86_64），已下载到 `route-3-artifacts/bin/`。
- **【实测】** 无法在本机运行：`ldd` 报缺 `GLIBCXX_3.4.31`、`GLIBCXX_3.4.32`（libstdc++）与 `GLIBC_2.38`（libc）；本机为 Ubuntu 22.04，glibc 2.35、libstdc++ 最高 `GLIBCXX_3.4.30`。直接执行报版本符号缺失退出。
- 其余资产：android-arm64-v8a、linux-arm64、linux-loongarch64、linux-riscv64、macos-arm64、wasm-node、wasm-web、windows-x64/x86。CI 在 ubuntu-24.04 上构建（glibc 2.39 / 新版工具链），这是预编译包要求过新 glibc 的原因。

### 4.3 源码编译（本机 g++11）

- **【实测】** 浅克隆完整源码到 `route-3-artifacts/src/`（1,143 文件；external 依赖全部 vendored：zstd、zlib、libwebp、cityhash、xchacha20、AES、md5、cpp-base64、fpng、json）。
- **【实测】** `cmake -DCMAKE_BUILD_TYPE=Release -DYSM_TARGET_JNI=OFF -DCMAKE_CXX_COMPILER=g++-11` 配置通过；`make -j4 YSMParser` 构建成功，产出 `route-3-artifacts/build/YSMParser/YSMParser-0.4.1`（3.31 MB，符号链接 `YSMParser`），`ldd` 无缺失，`--version` 输出 `0.4.1`。
- 说明：CLI 目标关闭了 JNI；若需 Java 集成库（`libYSMParserJNI`）需 JNI 头文件（本机 JDK21 可用）另行构建。

### 4.4 真实 mxc 解析与字段比对（闭环）

样本与对应源 JSON（`work/models/assets/ysm/builtin/...`）：

| mxc 样本 | 骨骼 / 立方体（mxc 实测） | 源 JSON 骨骼 / 立方体 | 备注 |
|---|---|---|---|
| default | player/main 64 / 172；arm 6 / 10；projectile×3；vehicle×3 | main 64 / 172 | 源 main 含 84 个旋转 Cube、12 根骨骼带旋转、0 膨胀 |
| 01_taisho_maid | main 195 / 490；arm 16 / 36；projectile×2；vehicle×4 | main 195 / 490 | 源含 375 个旋转 Cube、217 个膨胀 Cube |
| 07_jk | main 113 / 335；arm 8 / 12 | main 113 / 335 | 源 255 旋转、16 膨胀 |
| 22_elf | main 226 / 513；arm 16 / 36；projectile 5 / 16 | main 226 / 513 | 源 359 旋转、123 膨胀 |

**【实测】默认模型反推质量（源 main.json ↔ 解析器输出 main.json，逐骨骼逐 Cube 按序配对）**

- 骨骼：pivot 不匹配 0/64；rotation 不匹配 0/64。
- Cube size：88 个非旋转 Cube 与 84 个旋转 Cube，size 偏差中位 0.000、最大 0.000。
- Cube rotation：84 个源旋转 Cube 全部被恢复为非零旋转，角度偏差中位 0.000°、最大 0.000°。
- Cube pivot：非旋转 Cube 中位偏差 29.759 / 最大 42.800（源 pivot 常为非几何中心锚点，旋转为 0 时不影响外观）；旋转 Cube 中位 1.173 / 最大 19.458。
- Cube origin：非旋转 Cube 偏差 0.000；旋转 Cube 中位 0.320 / 最大 13.841。
- 最差旋转 Cube 例：`Hair[16]` 源 pivot `[2.366, 17.106, 2.880]` → 反推 `[5.380, 36.564, 1.763]`，pivot Δ `[3.014, 19.458, -1.117]`；旋转角 `[49.19, 86.71, 42.88]` 恢复一致。

**【实测】taisho 模型**：195 骨骼 / 490 立方体计数一致；217 个源膨胀 Cube 反推 `inflate=0`，尺寸偏差中位 1.000、最大 3.000（例：源 inflate=-0.2、size `[8.6,1,5.7]` → 反推 size `[8.2,0.6,5.3]`，Δ=-0.4/轴）；273 个非膨胀 Cube 尺寸偏差 0.000。两次解析均 `Success 1 / Failed 0`。

### 4.5 既有上游产物（本环境 `work/`，只读复用）

- `work/mxc_tool.py`：独立 schema-free 容器 / protobuf 解析器（BLAKE3、zstd）。
- `work/driver/src/MxcCompile.java`：调用官方 `ModelParser.compile` 把源工程目录烘焙为 `.mxc` 的驱动（产物 `work/driver/out/MxcCompile.class`，依赖 `work/libs/`）。
- `work/models/...`：从官方 jar 解出的 bundled 源工程（JSON 几何 / 动画 / 贴图 / 音效 / 语言）。
- 本报告探针脚本与中间数据见 `route-3-artifacts/`（见第 9 节）。

---

## 5. 可行性评估

| 目标 | 可行性 | 依据 |
|---|---|---|
| 解析 `.mxc` 取出骨骼 / 立方体几何 | **可行** | 本机编译的解析器已跑通真实样本；proto 结构清晰，亦可自写 Python 探针（`probe_geo.py` 已验证） |
| 精确还原骨骼 pivot / rotation / 层级 | **可行（精确）** | 字段在 proto 保留，实测 64/64 匹配 |
| 还原 Cube size（非膨胀） | **基本可行** | 实测偏差 0.000 量级；注意 1/16 单位换算与浮点吸附 |
| 还原 Cube rotation | **规范等价可行** | 实测角度一致，但存在等价姿态 / 万向锁 / 对称置换歧义，不能保证唯一分解 |
| 还原 Cube pivot / origin（旋转 Cube） | **部分可行，必有偏差** | 非中心 pivot 不可观测；实测最大偏差近 20 像素 |
| 还原 inflate / mirror / uv_rotation / UV 模式 | **不可行（精确）** | 字段无残留；inflate 数值实测丢失，尺寸连带偏差 |
| 无 GUI 下做视觉等价性校验 | **受限** | 本机无 Blockbench / Minecraft / 渲染器；目前只能做几何数值比对，无法逐像素比对渲染结果 |
| 复用官方 V3 反推算法到 mxc | **可行** | 文章与代码均确认 mxc 预烘焙与 V3 同构，`restore_blockbench_cube` V3/V4 共用 |

---

## 6. 所需样本与工具

### 6.1 已有样本（可直接用）

- `work/mxc/default/*.mxc`、`work/mxc/01_taisho_maid/*.mxc`、`work/mxc/07_jk/*.mxc`、`work/mxc/22_elf/*.mxc`。
- 对应源工程：`work/models/assets/ysm/builtin/default/`、`wine_fox/01_taisho_maid/`、`wine_fox/07_jk/`、`wine_fox/22_elf/`。
- 官方 jar：`samples/ysm-3.0-snap2-forge+mc1.20.1.jar`（内含类与 Semaweave 内置字节码；**不含** `.mxc`，已实测 jar 内 `.mxc` 计数为 0）。

### 6.2 建议补充的样本类型（覆盖当前盲区）

1. **box-uv 立方体**：当前 bundled 样本 0 个 box-uv；需找 / 烘焙一个使用 box UV 的模型，验证盒状 UV 反推路径。
2. **正膨胀 / 大 inflate 立方体**：量化 inflate→尺寸偏差曲线，评估是否可由外廓反推 inflate 量级（信息不足时只能标注）。
3. **等边长旋转立方体**：暴露轴向置换歧义。
4. **薄壳 / 单片立方体**（某轴 size=0）：验证缺面时补轴策略。
5. **多级嵌套骨骼旋转 + 非中心 Cube pivot**：复现 README 所述错位 / 崩塌误判。
6. **带 mirror 与 per-face uv_rotation 的工程**：验证丢失标志的影响面。
7. 成对“源工程 + 烘焙 mxc”样本：只有成对数据才能做 pivot / origin 偏差的真值评估；当前 4 组已具备此条件。

### 6.3 工具链

- 解析：本机编译产物 `route-3-artifacts/build/YSMParser/YSMParser-0.4.1`（CLI：`-i <目录> -o <目录> [--output-format blockbench|v1|v2|v3] [-j 线程] [-v|-q]`）。
- 烘焙闭环：`work/driver/src/MxcCompile.java`（官方 `ModelParser.compile`，JDK21 + `work/libs/`）。
- 自助解析：`work/mxc_tool.py` + 本报告 `route-3-artifacts/probe_geo.py`、`probe_bone_roundtrip.py`、`compare_restored.py`。
- 备用：GitHub release 的 wasm-node / wasm-web 资产可在无原生工具链时经 Node 运行。

---

## 7. 硬性阻塞

1. **预编译二进制本机不可运行**：release linux-x64 要求 glibc 2.38 / GLIBCXX_3.4.31-32，本机 glibc 2.35 / GCC 11 不满足；当前绕过方式是本机源码编译（已验证可行）。若更换环境，优先选 ubuntu-24.04 容器或带 glibc≥2.38 的发行版。
2. **Cube 级 pivot / origin（旋转体）、inflate 数值、mirror、uv_rotation、UV 模式标志为信息论丢失**：任何渲染侧逆向都无法精确恢复，只能给近似值或显式标注“不可恢复”。
3. **无视觉渲染环境**：本机无 Blockbench / Minecraft / GPU 渲染栈，无法做渲染逐帧 / 逐像素等价性核验；当前结论基于几何数值比对。
4. **box-uv 与高风险几何样本缺失**：相关反推路径仅有源码推断，未在样本上实测。
5. （范围外但需知悉）Molang→Semaweave 字节码还原、贴图 / 音频还原属于另外两条路线，本报告不覆盖其可行性结论。

---

## 8. 建议下一步

1. **扩充成对样本集**：用 `MxcCompile` 把剩余 bundled 工程（arrow/boat/minecart/trident 等）全部烘焙成 mxc，跑解析器，按第 3.3 节分类统计误判率与各字段误差分布。
2. **补盲区样本**：构造 / 收集 box-uv、大 inflate、等边旋转、薄壳、嵌套旋转模型，单独记录失败 Cube 与 warning。
3. **建立误差基线**：以源 JSON 为真值，输出骨骼 pivot/rotate、Cube size/rotation/pivot/origin/UV 盒的误差表（中位 / 最大 / 分位数），区分“精确恢复 / 规范等价 / 不可恢复”三档。
4. **交叉验证**：同一 mxc 分别走 YSMParser V4 与官方 V3 解析路径，比对几何输出差异。
5. **评估二次烘焙一致性**：把反推得到的 Blockbench 工程再次烘焙成 mxc，比较两版顶点 / 法线 / UV 网格的几何偏差，作为“渲染等价”的可量化代理指标。
6. **路线③定位建议**：产物定位为“近似可再编辑工程 + 骨骼级精确重建”；交付时对旋转 / 膨胀 / 镜像 Cube 的 pivot、origin、size、UV 字段加近似标记，不承诺原始工程逐字段还原。
7. 若需在本机长期使用解析器：保留 `route-3-artifacts/src` 与 `build` 目录；或在 ubuntu-24.04 容器内重新出包，规避 glibc 阻塞。

---

## 9. 证据来源与产物索引

### 9.1 官方源码（只读，`recon/ysm-src/`）

- `src/main/proto/asset/model/data/geo_model.proto`：Bone / CubeLegacy / Cubes / GeoModel schema。
- `src/main/java/com/elfmcys/ysm/format/parser/GeoBuilder.java`：
  - L71-94 骨骼 proto 转换（pivot 取反、rotate 弧度与符号）；
  - L96-138 Cube 顶点 p1..p8 由 origin/size/inflate 计算；
  - L301-336 `applyTransform`：Cube rotation/pivot 烘焙进顶点与法线；
  - L344-356 旋转向量分解；L140-195 per-face / box UV 四边形生成。
- `src/main/java/com/elfmcys/ysm/format/parser/RawModelAssembler.java`：源工程 → mxc 导出装配（ModelData.geo_models）。
- `src/main/java/com/elfmcys/ysm/format/schema/baked/model/BakedModelWriter.java` / `BakedModelView.java`：客户端几何缓存（manifest proto + bake hash + 原生 model 块）。
- `src/main/java/com/elfmcys/ysm/geckolib3/geo/render/built/GeoBone.java`：渲染侧读取骨骼 pivot/rotate 建矩阵。
- `src/main/java/com/elfmcys/ysm/format/parser/pojo/model/FaceUv.java`：`uv_rotation` 未实现注释。
- `docs/standards/model-schema/assets-and-validation.md` L44、L53-59：两层字节嵌套、骨骼 pivot/rotate 单位、cubeCount 连续性、顶点 / UV / 法线契约。
- `docs/standards/model-schema/proto/asset/model/data/geo_model.proto`：与 `src/main/proto` 副本一致（已 diff 确认）。

### 9.2 解析器源码（只读，`recon/YSMParser/`；完整克隆见 `route-3-artifacts/src/`）

- `YSMParser/parsers/CubeRestore.hpp`：`BlockbenchCube` / `Face` / `UVBox` 结构与函数声明。
- `YSMParser/parsers/v3/YSMParserV3.cpp`：
  - L490-515 欧拉 XYZ 分解（含万向锁分支）；L517-526 期望 UV 方向；L535-537 数值吸附；
  - L539-810 `restore_blockbench_cube` 完整反推；L812-828 解析骨骼 / Cube 结构。
- `YSMParser/parsers/v4/YSMParserV4.cpp` L510-632：mxc GeoModel → Blockbench JSON 转换（骨骼直读、Cube 反推、失败计数）。
- `YSMParser/writers/v3/ProjectReader.cpp`：V3 工程写回侧（几何 / 动画装配）。
- release README FAQ：反推参数可能与原文件有出入、外观一致；复杂嵌套旋转 / 近重合顶点 / 非标准几何可致误判。

### 9.3 外部参考

- 文章：`https://cubk.cn/articles/lifting-ysm-mxc-format`（mxc 预烘焙与 V3 同构；origin/size/pivot/rotation/UV 盒导出时擦除；V3 解析代码开源；OpenYSM/YSMParser 已可解析回 Blockbench 工程）。
- Release：`https://github.com/OpenYSM/YSMParser/releases/tag/v0.4.1`（linux-x64 等 10 个资产）。

### 9.4 本地产物（`route-3-artifacts/`）

| 路径 | 内容 |
|---|---|
| `probe_geo.py` | 真实 mxc 几何探针：解析骨骼 / 立方体 / 面 / 顶点 / UV / 法线，输出计数与样本 |
| `probe_bone_roundtrip.py` | 骨骼 pivot/rotate 与源 JSON 的数值闭环比对；非轴向法线统计 |
| `compare_restored.py` | 反推工程 vs 源 JSON 的 Cube 级 size/origin/pivot/rotation 偏差统计 |
| `geo_probe_report.json` | 4 个 mxc 全部几何模型的计数 / 样本顶点 UV 法线记录 |
| `cube_compare.json` | 默认模型 172 个 Cube 的逐字段偏差明细 |
| `bin/ysmparser.tar.gz`、`bin/YSMParser`、`bin/libYSMParserJNI.so`、`bin/README.md` | 下载的上游预编译包（本机不可运行，glibc 阻塞） |
| `src/` | YSMParser v0.4.1 完整浅克隆（含 external vendored 依赖） |
| `build/YSMParser/YSMParser-0.4.1` | 本机 g++11 编译产物（可运行，已验证解析样本） |
| `out/`、`out2/` | 解析器导出的 Blockbench 风格工程（default、taisho） |
| `in/`、`in2/` | 输入 mxc 暂存 |

### 9.5 环境实测记录

- 预编译包缺失符号：`GLIBCXX_3.4.31`、`GLIBCXX_3.4.32`、`GLIBC_2.38`；本机 glibc 2.35、libstdc++ `GLIBCXX_3.4.30` 封顶。
- 源码编译：cmake 3.22.1 + g++11.4.0，`YSM_TARGET_JNI=OFF`，`make -j4 YSMParser` 退出码 0。
- 解析结果：default → 44 文件（models 9 / animations 15 / textures 11 / avatar 6 / lang 2）；taisho → 46 文件（models 8 / animations 9 / textures 10 / sounds 5 / controller 1 / avatar 10 / lang 2）；均 `Failed 0`。
