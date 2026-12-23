# YSM 3.0 `.mxc` roundtrip fidelity matrix

> 生成时间：2026-12-23T22:34:10+08:00（Asia/Shanghai）
> 工具链：YSMParser 0.4.1 + radio-value fix + physics restore + WEBP avatar passthrough（OpenYSM） + 官方 `ysm-3.0-snap2-forge+mc1.20.1.jar` 无头 `MxcCompile`；`physics_case_snap4` 使用本地 snap4 raw 编译子集 `dev/1.20 9f11443`
> 口径：A = 原始 `.mxc`；B = YSMParser 还原工程经 `MxcCompile` 重打包的 `.mxc`；数值容差 `0.001`；manifest settings（config_forms read/write/label 程序）逐项对账

## 1. 总览

| 指标 | 结果 |
|---|---:|
| 模型数 | 34 |
| YSMParser 还原成功 | 34 / 34 |
| MxcCompile 干净重编译（diagnostics=0） | 34 / 34 |
| 完成 restore→recompile→decode | 34 / 34 |
| 严格逐项语义一致（原始槽位、原始动画结构） | 17 / 34 |
| 归一化语义一致（空占位归一 + 结构化对账） | 34 / 34 |
| 仅因归一化而转为一致 | 17 / 34 |
| 原始程序槽位 A → B | 34823 → 34431 |
| 原始槽位缺失 / 额外（B 相对 A） | 392 / 0 |
| 空占位程序（format=1, `01 04` Unset） A / B | 392 / 0 |
| 有效程序（剔除空占位） A → B | 34431 → 34431 |
| 有效程序反编译文本逐项一致 | 34431 / 34431 |
| 有效程序 S-expr 逐项一致 | 34431 / 34431 |
| 有效程序原始 bytecode hash 一致 | 34431 / 34431 |
| 骨骼一致 | 6665 / 6665 |
| cube 语义一致（含 UV 角点，忽略顶点序） | 29517 / 29517 |
| cube 原始 protobuf 逐字节一致 | 3132 / 29517 |
| Manifest settings 一致（按钮 config_forms 读写/标签程序、分类、GUI 图） | 34 / 34 |
| 含音效模型数 | 11 / 34 |
| Ogg/Opus 音轨数（SoundProto） | 54 |
| 音频流逐字节一致（原始） | 34 / 54（2 / 11 模型） |
| 音频流经 MxcCompile 有损转码（目标 70 kbps）后兼容 | 20 / 54（9 / 11 模型） |
| 转码音频 PCM 时长/波形校验 | 时长一致 20/20，min SNR 24.18 dB，min corr 0.99809 |

<!-- GitHub@StarsailsClover -->
### 漂移类别计数（归一化后）

| 类别 | 模型数 |
|---|---:|
| `audio` | 9 |

### 分组

| group | models | ysmp_ok | compile_ok | strict | normalized |
|---|---:|---:|---:|---:|---:|
| baseline | 1 | 1 | 1 | 1 | 1 |
| cases | 7 | 7 | 7 | 7 | 7 |
| misc | 4 | 4 | 4 | 4 | 4 |
| wine_fox | 22 | 22 | 22 | 5 | 22 |

## 2. 逐模型矩阵

| model | group | A→B bytes (Δ) | YSMP files | compile ms/diag | raw slots A→B | effective progs A→B (text/sexpr/bc) | bones | cubes sem/raw | images | audio | thumb | manifest | strict | norm | drift |
|---|---|---:|---:|---|---|---|---|---|---|---|---|---|---|---|---|
| controller_case | cases | 368449→370941 (+2492) | 45 | 2634/0 | 1400→1400 | 1400→1400 (1400/1400/1400) | 89/89 ✓ | 419/419 ✓ / 112 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| default | baseline | 368082→370575 (+2493) | 44 | 2664/0 | 1388→1388 | 1388→1388 (1388/1388/1388) | 89/89 ✓ | 419/419 ✓ / 112 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| functions_case | cases | 368362→370843 (+2481) | 47 | 2720/0 | 1413→1413 | 1413→1413 (1413/1413/1413) | 89/89 ✓ | 419/419 ✓ / 112 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| misc_1_alex | misc | 45506→45531 (+25) | 11 | 1986/0 | 315→315 | 315→315 (315/315/315) | 75/75 ✓ | 60/60 ✓ / 44 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| misc_2_steve | misc | 48326→48371 (+45) | 11 | 1901/0 | 315→315 | 315→315 (315/315/315) | 75/75 ✓ | 58/58 ✓ / 42 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| misc_3_default_boy | misc | 56295→56394 (+99) | 11 | 2003/0 | 307→307 | 307→307 (307/307/307) | 65/65 ✓ | 168/168 ✓ / 38 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| misc_4_default_controllers | misc | 83176→84519 (+1343) | 12 | 2131/0 | 879→879 | 879→879 (879/879/879) | 149/149 ✓ | 255/255 ✓ / 54 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| opcode_case | cases | 368863→371350 (+2487) | 45 | 2692/0 | 1397→1397 | 1397→1397 (1397/1397/1397) | 89/89 ✓ | 419/419 ✓ / 112 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| physics_case | cases | 368082→370575 (+2493) | 44 | 2628/0 | 1388→1388 | 1388→1388 (1388/1388/1388) | 89/89 ✓ | 419/419 ✓ / 112 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| physics_case_snap4 | cases | 368555→371049 (+2494) | 45 | 4330/0 | 1391→1391 | 1391→1391 (1391/1391/1391) | 89/89 ✓ | 419/419 ✓ / 112 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| preview_case | cases | 372815→375308 (+2493) | 45 | 2668/0 | 1388→1388 | 1388→1388 (1388/1388/1388) | 89/89 ✓ | 419/419 ✓ / 112 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| roundtrip_case | cases | 387789→388428 (+639) | 45 | 2668/0 | 1388→1388 | 1388→1388 (1388/1388/1388) | 89/89 ✓ | 419/419 ✓ / 222 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| wine_fox_01_taisho_maid | wine_fox | 1546432→1549169 (+2737) | 46 | 5456/0 | 881→867 | 867→867 (867/867/867) | 416/416 ✓ | 1855/1855 ✓ / 257 | ✓ | ~ | ✓ | ✓ | ✗ | ✓ | audio |
| wine_fox_02_new_year | wine_fox | 122153→124353 (+2200) | 12 | 2159/0 | 786→772 | 772→772 (772/772/772) | 149/149 ✓ | 356/356 ✓ / 78 | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | — |
| wine_fox_03_astronaut | wine_fox | 135470→140396 (+4926) | 16 | 2291/0 | 624→624 | 624→624 (624/624/624) | 160/160 ✓ | 572/572 ✓ / 73 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| wine_fox_04_kongfu | wine_fox | 186009→189398 (+3389) | 16 | 2354/0 | 839→825 | 825→825 (825/825/825) | 167/167 ✓ | 475/475 ✓ / 75 | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | — |
| wine_fox_05_magical | wine_fox | 262879→271757 (+8878) | 21 | 2627/0 | 1311→1297 | 1297→1297 (1297/1297/1297) | 357/357 ✓ | 1578/1578 ✓ / 10 | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | — |
| wine_fox_06_hanfu | wine_fox | 152776→155664 (+2888) | 11 | 2352/0 | 1151→1137 | 1137→1137 (1137/1137/1137) | 132/132 ✓ | 493/493 ✓ / 49 | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | — |
| wine_fox_07_jk | wine_fox | 830266→831757 (+1491) | 16 | 3094/0 | 797→783 | 783→783 (783/783/783) | 121/121 ✓ | 347/347 ✓ / 63 | ✓ | ~ | ✓ | ✓ | ✗ | ✓ | audio |
| wine_fox_08_sta | wine_fox | 1352564→1371031 (+18467) | 18 | 3459/0 | 871→871 | 871→871 (871/871/871) | 534/534 ✓ | 4559/4559 ✓ / 224 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| wine_fox_09_hailuo | wine_fox | 148347→151818 (+3471) | 12 | 2149/0 | 108→108 | 108→108 (108/108/108) | 166/166 ✓ | 736/736 ✓ / 16 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| wine_fox_10_zhiban | wine_fox | 192541→200655 (+8114) | 10 | 2337/0 | 968→786 | 786→786 (786/786/786) | 246/246 ✓ | 1008/1008 ✓ / 21 | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | — |
| wine_fox_11_salesperson | wine_fox | 104409→106444 (+2035) | 14 | 2230/0 | 795→781 | 781→781 (781/781/781) | 113/113 ✓ | 302/302 ✓ / 64 | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | — |
| wine_fox_12_little | wine_fox | 141056→144012 (+2956) | 17 | 2449/0 | 822→808 | 808→808 (808/808/808) | 183/183 ✓ | 494/494 ✓ / 64 | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | — |
| wine_fox_13_matured | wine_fox | 475902→482072 (+6170) | 13 | 3128/0 | 1560→1560 | 1560→1560 (1560/1560/1560) | 272/272 ✓ | 668/668 ✓ / 65 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| wine_fox_14_momo | wine_fox | 3412582→3415472 (+2890) | 21 | 5261/0 | 1092→1078 | 1078→1078 (1078/1078/1078) | 313/313 ✓ | 557/557 ✓ / 13 | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | — |
| wine_fox_15_kluonoa | wine_fox | 1233477→1239283 (+5806) | 38 | 3921/0 | 1764→1764 | 1764→1764 (1764/1764/1764) | 283/283 ✓ | 1196/1196 ✓ / 80 | ✓ | ~ | ✓ | ✓ | ✗ | ✓ | audio |
| wine_fox_16_tactics | wine_fox | 1427914→1428523 (+609) | 34 | 4944/0 | 990→976 | 976→976 (976/976/976) | 155/155 ✓ | 1094/1094 ✓ / 273 | ✓ | ~ | ✓ | ✓ | ✗ | ✓ | audio |
| wine_fox_17_mini | wine_fox | 177940→180562 (+2622) | 17 | 2482/0 | 426→426 | 426→426 (426/426/426) | 220/220 ✓ | 610/610 ✓ / 2 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| wine_fox_18_wedding | wine_fox | 1779366→1804749 (+25383) | 45 | 5907/0 | 1179→1165 | 1165→1165 (1165/1165/1165) | 530/530 ✓ | 4707/4707 ✓ / 134 | ✓ | ~ | ✓ | ✓ | ✗ | ✓ | audio |
| wine_fox_19_nine_tailed | wine_fox | 1452076→1451279 (-797) | 43 | 5021/0 | 1559→1545 | 1545→1545 (1545/1545/1545) | 405/405 ✓ | 1259/1259 ✓ / 138 | ✓ | ~ | ✓ | ✓ | ✗ | ✓ | audio |
| wine_fox_20_survivor | wine_fox | 895867→903018 (+7151) | 16 | 3341/0 | 706→692 | 692→692 (692/692/692) | 208/208 ✓ | 1375/1375 ✓ / 115 | ✓ | ~ | ✓ | ✓ | ✗ | ✓ | audio |
| wine_fox_21_saint | wine_fox | 1634168→1633386 (-782) | 42 | 5576/0 | 1176→1162 | 1162→1162 (1162/1162/1162) | 212/212 ✓ | 818/818 ✓ / 43 | ✓ | ~ | ✓ | ✓ | ✗ | ✓ | audio |
| wine_fox_22_elf | wine_fox | 1507739→1505541 (-2198) | 30 | 5931/0 | 1449→1435 | 1435→1435 (1435/1435/1435) | 247/247 ✓ | 565/565 ✓ / 91 | ✓ | ~ | ✓ | ✓ | ✗ | ✓ | audio |

<!-- GitHub@StarsailsClover -->
> 编译路径说明：`physics_case_snap4` 的 B 由本地 snap4 raw 编译子集重打包，因为公开 snap2 jar 不包含 `Player ModelData.physics` 字段；该模型 physics 结构、3 个 source 程序与 bytecode 均逐项一致，其余模型仍使用官方 snap2 jar。

## 3. 归一化明细：空占位程序被 YSMParser 去除

以下 16 个模型原始槽位/动画结构不一致：YSMParser 还原时去掉了空占位程序（`format=1`, bytecode `01 04`, 解码为空语句 / `(unset)`），MxcCompile 写回紧凑序列。剔除空占位后，有效程序序列与其它结构全部一致，属于语义等价规范化，不是数据丢失。其中 16 个模型归一化全通过。

| model | raw slots A→B | empty placeholders A / B | effective progs A→B | effective text/sexpr/bc | normalized animation | normalized overall |
|---|---:|---:|---:|---:|---|---|
| wine_fox_01_taisho_maid | 881→867 | 14 / 0 | 867→867 | 867/867/867 | ✓ | ✓ |
| wine_fox_02_new_year | 786→772 | 14 / 0 | 772→772 | 772/772/772 | ✓ | ✓ |
| wine_fox_04_kongfu | 839→825 | 14 / 0 | 825→825 | 825/825/825 | ✓ | ✓ |
| wine_fox_05_magical | 1311→1297 | 14 / 0 | 1297→1297 | 1297/1297/1297 | ✓ | ✓ |
| wine_fox_06_hanfu | 1151→1137 | 14 / 0 | 1137→1137 | 1137/1137/1137 | ✓ | ✓ |
| wine_fox_07_jk | 797→783 | 14 / 0 | 783→783 | 783/783/783 | ✓ | ✓ |
| wine_fox_10_zhiban | 968→786 | 182 / 0 | 786→786 | 786/786/786 | ✓ | ✓ |
| wine_fox_11_salesperson | 795→781 | 14 / 0 | 781→781 | 781/781/781 | ✓ | ✓ |
| wine_fox_12_little | 822→808 | 14 / 0 | 808→808 | 808/808/808 | ✓ | ✓ |
| wine_fox_14_momo | 1092→1078 | 14 / 0 | 1078→1078 | 1078/1078/1078 | ✓ | ✓ |
| wine_fox_16_tactics | 990→976 | 14 / 0 | 976→976 | 976/976/976 | ✓ | ✓ |
| wine_fox_18_wedding | 1179→1165 | 14 / 0 | 1165→1165 | 1165/1165/1165 | ✓ | ✓ |
| wine_fox_19_nine_tailed | 1559→1545 | 14 / 0 | 1545→1545 | 1545/1545/1545 | ✓ | ✓ |
| wine_fox_20_survivor | 706→692 | 14 / 0 | 692→692 | 692/692/692 | ✓ | ✓ |
| wine_fox_21_saint | 1176→1162 | 14 / 0 | 1162→1162 | 1162/1162/1162 | ✓ | ✓ |
| wine_fox_22_elf | 1449→1435 | 14 / 0 | 1435→1435 | 1435/1435/1435 | ✓ | ✓ |

## 4. 失败与漂移明细

### wine_fox_01_taisho_maid

- group: `wine_fox`; error: `None`; drift: `audio`
- YSMParser: ok, files=46, breakdown={"models": 8, "animations": 9, "textures": 10, "avatar": 10, "lang": 2, "functions": 0, "controller": 1}
- MxcCompile: ok, compiler_ms=5456, diagnostics=0
- physics keys A=[] B=[]
- 音频：3 / 5 条流被 MxcCompile 规范化为更小 Opus（MxcCompile 70 kbps 目标）；PCM 时长一致、min SNR=24.18 dB、min corr=0.99809，判定为预期有损迁移（`audio_compat.compatible=true`）。

### wine_fox_07_jk

- group: `wine_fox`; error: `None`; drift: `audio`
- YSMParser: ok, files=16, breakdown={"models": 2, "animations": 5, "textures": 1, "avatar": 4, "lang": 2, "functions": 0, "controller": 0}
- MxcCompile: ok, compiler_ms=3094, diagnostics=0
- physics keys A=[] B=[]
- 音频：1 / 1 条流被 MxcCompile 规范化为更小 Opus（MxcCompile 70 kbps 目标）；PCM 时长一致、min SNR=32.05 dB、min corr=0.99969，判定为预期有损迁移（`audio_compat.compatible=true`）。

<!-- GitHub@StarsailsClover -->
### wine_fox_15_kluonoa

- group: `wine_fox`; error: `None`; drift: `audio`
- YSMParser: ok, files=38, breakdown={"models": 2, "animations": 8, "textures": 2, "avatar": 12, "lang": 2, "functions": 4, "controller": 3}
- MxcCompile: ok, compiler_ms=3921, diagnostics=0
- physics keys A=[] B=[]
- 音频：1 / 4 条流被 MxcCompile 规范化为更小 Opus（MxcCompile 70 kbps 目标）；PCM 时长一致、min SNR=42.3 dB、min corr=0.99997，判定为预期有损迁移（`audio_compat.compatible=true`）。

### wine_fox_16_tactics

- group: `wine_fox`; error: `None`; drift: `audio`
- YSMParser: ok, files=34, breakdown={"models": 7, "animations": 8, "textures": 7, "avatar": 3, "lang": 2, "functions": 0, "controller": 1}
- MxcCompile: ok, compiler_ms=4944, diagnostics=0
- physics keys A=[] B=[]
- 音频：3 / 5 条流被 MxcCompile 规范化为更小 Opus（MxcCompile 70 kbps 目标）；PCM 时长一致、min SNR=24.18 dB、min corr=0.99809，判定为预期有损迁移（`audio_compat.compatible=true`）。

### wine_fox_18_wedding

- group: `wine_fox`; error: `None`; drift: `audio`
- YSMParser: ok, files=45, breakdown={"models": 5, "animations": 9, "textures": 4, "avatar": 6, "lang": 2, "functions": 9, "controller": 0}
- MxcCompile: ok, compiler_ms=5907, diagnostics=0
- physics keys A=[] B=[]
- 音频：3 / 9 条流被 MxcCompile 规范化为更小 Opus（MxcCompile 70 kbps 目标）；PCM 时长一致、min SNR=24.18 dB、min corr=0.99809，判定为预期有损迁移（`audio_compat.compatible=true`）。

### wine_fox_19_nine_tailed

- group: `wine_fox`; error: `None`; drift: `audio`
- YSMParser: ok, files=43, breakdown={"models": 7, "animations": 9, "textures": 7, "avatar": 11, "lang": 2, "functions": 0, "controller": 1}
- MxcCompile: ok, compiler_ms=5021, diagnostics=0
- physics keys A=[] B=[]
- 音频：3 / 5 条流被 MxcCompile 规范化为更小 Opus（MxcCompile 70 kbps 目标）；PCM 时长一致、min SNR=24.18 dB、min corr=0.99809，判定为预期有损迁移（`audio_compat.compatible=true`）。

### wine_fox_20_survivor

- group: `wine_fox`; error: `None`; drift: `audio`
- YSMParser: ok, files=16, breakdown={"models": 3, "animations": 6, "textures": 2, "avatar": 1, "lang": 2, "functions": 0, "controller": 0}
- MxcCompile: ok, compiler_ms=3341, diagnostics=0
- physics keys A=[] B=[]
- 音频：1 / 1 条流被 MxcCompile 规范化为更小 Opus（MxcCompile 70 kbps 目标）；PCM 时长一致、min SNR=32.05 dB、min corr=0.99969，判定为预期有损迁移（`audio_compat.compatible=true`）。

<!-- GitHub@StarsailsClover -->
### wine_fox_21_saint

- group: `wine_fox`; error: `None`; drift: `audio`
- YSMParser: ok, files=42, breakdown={"models": 4, "animations": 8, "textures": 11, "avatar": 2, "lang": 2, "functions": 1, "controller": 2}
- MxcCompile: ok, compiler_ms=5576, diagnostics=0
- physics keys A=[] B=[]
- 音频：2 / 11 条流被 MxcCompile 规范化为更小 Opus（MxcCompile 70 kbps 目标）；PCM 时长一致、min SNR=24.18 dB、min corr=0.99809，判定为预期有损迁移（`audio_compat.compatible=true`）。

### wine_fox_22_elf

- group: `wine_fox`; error: `None`; drift: `audio`
- YSMParser: ok, files=30, breakdown={"models": 3, "animations": 9, "textures": 4, "avatar": 2, "lang": 2, "functions": 0, "controller": 1}
- MxcCompile: ok, compiler_ms=5931, diagnostics=0
- physics keys A=[] B=[]
- 音频：3 / 8 条流被 MxcCompile 规范化为更小 Opus（MxcCompile 70 kbps 目标）；PCM 时长一致、min SNR=24.18 dB、min corr=0.99809，判定为预期有损迁移（`audio_compat.compatible=true`）。

## 5. 音频 Ogg/Opus 专项对账

音频不再只统计 `manifest.common.sounds` 数量：对每条 `SoundProto` 按 `first_page + ordered chunk_ids` 重组 Ogg 流，校验页结构/EOS，并在字节变化时用 ffmpeg 解码 PCM 对账时长、SNR 与相关系数。`audio` 列：`✓`=逐字节一致，`~`=经 MxcCompile 预期有损转码但 PCM 兼容，`✗`=不兼容。

| model | tracks | byte-equal | changed | audio compat | PCM duration equal | min SNR dB | min corr | issues |
|---|---:|---:|---:|---|---:|---:|---:|---|
| wine_fox_01_taisho_maid | 5 | 2 | 3 | ~ compatible | 3/3 | 24.18 | 0.99809 | — |
| wine_fox_07_jk | 1 | 0 | 1 | ~ compatible | 1/1 | 32.05 | 0.99969 | — |
| wine_fox_08_sta | 1 | 1 | 0 | ✓ | 0/0 | - | - | — |
| wine_fox_14_momo | 4 | 4 | 0 | ✓ | 0/0 | - | - | — |
| wine_fox_15_kluonoa | 4 | 3 | 1 | ~ compatible | 1/1 | 42.3 | 0.99997 | — |
| wine_fox_16_tactics | 5 | 2 | 3 | ~ compatible | 3/3 | 24.18 | 0.99809 | — |
| wine_fox_18_wedding | 9 | 6 | 3 | ~ compatible | 3/3 | 24.18 | 0.99809 | — |
| wine_fox_19_nine_tailed | 5 | 2 | 3 | ~ compatible | 3/3 | 24.18 | 0.99809 | — |
| wine_fox_20_survivor | 1 | 0 | 1 | ~ compatible | 1/1 | 32.05 | 0.99969 | — |
| wine_fox_21_saint | 11 | 9 | 2 | ~ compatible | 2/2 | 24.18 | 0.99809 | — |
| wine_fox_22_elf | 8 | 5 | 3 | ~ compatible | 3/3 | 24.18 | 0.99809 | — |

> 结论：官方 MxcCompile 在 `SoundMediaGeneration.normalize` 中保留低码率 Ogg/Opus 原始字节；对超过 70 kbps 目标的音频会生成更小的转码候选并替换，因而出现有损但时长一致、波形高度相关的迁移。YSMParser 还原出的 `sounds/*.ogg` 与原始 A 音轨逐字节一致（不是还原丢失）。

## 6. 结论

- **34/34** 模型可被 YSMParser 0.4.1 还原；**34/34** 可被 MxcCompile 无诊断重编译（YSMParser 0.4.1 + radio-value fix + physics restore + WEBP avatar passthrough；`wine_fox_08_sta` 的 2 条 `MOLANG_SYNTAX_DEGRADED` 已消除，`physics_case_snap4` 的 physics 由 snap4 raw 子集无损重打包，3 个 WEBP 头像原始字节直通）。
- 严格逐项一致 **17/34**；归一化后 **34/34**。差异集中在：
  1. **空占位程序规范化**（16 个 winefox 模型）：YSMParser 去除动画 instruction keyframe 中的空 `(unset)` 占位程序，有效程序序列完全一致（详见 §3）。
  2. **音频 Opus 规范化/有损转码**（9 个模型，20/54 条流）：MxcCompile 对高码率音频改用更小的 Opus 转码候选，原始 A 音轨在 YSMParser 还原文件中逐字节一致；转码后 PCM 时长全部一致、min SNR 24.18 dB、min corr 0.99809，按预期兼容迁移处理（`audio_compat.compatible=true`），但会降低原始字节严格一致计数；见 §5。
- 全库 **6665/6665** 骨骼、**29517/29517** cube 语义（容差 `0.001`，忽略顶点/索引顺序）、**34431/34431** 有效程序文本一致；几何与 Molang 语义保真度极高。

<!-- GitHub@StarsailsClover -->
## 7. 复现

```bash
python3 work/harness/snap4_compiler.py          # 首次或强制重建 snap4 编译子集（matrix 也会按需自动构建）
python3 work/harness/roundtrip_matrix.py run
python3 work/harness/roundtrip_matrix.py summary
```

先决条件：YSMParser v0.4.1 依次应用补丁 `work/harness/patches/ysmp-radio-value.patch`、`work/harness/patches/ysmp-physics-restore.patch`、`work/harness/patches/ysmp-webp-avatar.patch` 并重建（见 `work/harness/README.md`）；`physics_case_snap4` 的 snap4 编译器由 `work/harness/snap4_compiler.py` 从 `recon/ysm-src` 的 `9f11443` 构建，需要 `work/libs/*.jar` 与 `samples/ysm-3.0-snap2-forge+mc1.20.1.jar`（均不入库）。

脚本路径：`work/harness/roundtrip_matrix.py`；汇总：`work/harness/roundtrip-matrix/roundtrip_matrix.md` / `.json`；逐模型原始记录：`work/harness/roundtrip-matrix/models/*.json`。
<!-- GitHub@StarsailsClover -->
