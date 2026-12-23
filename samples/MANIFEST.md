# 样本清单（不随仓库分发，仅列 SHA-256 与大小）

除 `physics_case_snap4.mxc` 由 YesSteveModel `dev/1.20`（`9f11443`，`3.0-snap4`）源码的手工编译子集在无头 Linux 上编译得到、`roundtrip_case.mxc` 由 YSMParser 0.4.1 从 `default.mxc` 还原的源工程经 lime 改色、自定义缩略图与 lang 名称/提示重写后用官方无头链 `MxcCompile` 重打包得到（v2，2026-12-23）外，其余 `.mxc` 均由官方 3.0-snapshot1 构建的公开 jar（`ysm-3.0-snap2-forge+mc1.20.1.jar`）在无头 Linux 上编译官方内置源模型得到；源模型与 jar 属 YesSteveModel 项目（Apache-2.0），本仓库只登记哈希，不复述资产。

## 首轮基线 4 个 (`samples/mxc/`)

| 文件 | 字节 | SHA-256 |
|---|---:|---|
| `default.mxc` | 368,082 | `4542e631b32892bc118e87f0e977fac3d470f050c1e4f660b5cb313604e3735f` |
| `wine_fox_01_taisho_maid.mxc` | 1,546,432 | `813e25e85af91f1a8639c29a5f4ee24289ff1095a225e3b2645de8d55e5ff76e` |
| `wine_fox_07_jk.mxc` | 830,266 | `2243781953181f924985567e171caafd5203964eae4bc8849f3c009af9c0c948` |
| `wine_fox_22_elf.mxc` | 1,507,739 | `cccff62080258d3e573a8d251d027eac7e3994c1c29b9d9faf195741e96feef4` |

## wine_fox 全量 22 个 (`samples/mxc-all/`)

| 文件 | 字节 | SHA-256 |
|---|---:|---|
| `wine_fox_01_taisho_maid.mxc` | 1,546,432 | `813e25e85af91f1a8639c29a5f4ee24289ff1095a225e3b2645de8d55e5ff76e` |
| `wine_fox_02_new_year.mxc` | 122,153 | `4637d9a73d320a12ae962803bf2304c396ff6a0336bd3f9de4b41d6700466d0a` |
| `wine_fox_03_astronaut.mxc` | 135,470 | `367ecb2aef8f56c8a4e6e7d8529d32cfd3204517280b5460a2a166767898c9c3` |
| `wine_fox_04_kongfu.mxc` | 186,009 | `84077bf710d7b08b6e115aa49db54c5c43700f46d8c5b24174998c2e005d2fff` |
| `wine_fox_05_magical.mxc` | 262,879 | `39edd7bf0177bb80d008db5e899bf14ef8cf211e6d0e9a26c3f9651e4dbc001a` |
| `wine_fox_06_hanfu.mxc` | 152,776 | `09390c54592ddd8c44f50cd5f341cb5c6f2759bfe0c1f817be93b6db6c58eab0` |
| `wine_fox_07_jk.mxc` | 830,266 | `2243781953181f924985567e171caafd5203964eae4bc8849f3c009af9c0c948` |
| `wine_fox_08_sta.mxc` | 1,352,564 | `c564b1d55718cc81535ff5c0d04c138eef2a53fdf3309729c466ed6e3d12ca34` |
| `wine_fox_09_hailuo.mxc` | 148,347 | `7677690dda53ede251d0cedd34d3d3f951cdb86523f83912ddd664d8269132b0` |
| `wine_fox_10_zhiban.mxc` | 192,541 | `0d5bac465364a81c463910fcfa428e85c9e8458e8f1844bea238a8121d2c0bf4` |
| `wine_fox_11_salesperson.mxc` | 104,409 | `f3a8dc39bbe7bf6b42745c3758f4ed0670f891a3464b4f272417b59e516c0aee` |
| `wine_fox_12_little.mxc` | 141,056 | `4e62ceb17b3d8b67601df23515e9ca4658b3c41cea8b76d463497f33d9807396` |
| `wine_fox_13_matured.mxc` | 475,902 | `632c04acfb7178c5497fdeefabe88b490ccfa139c9b16ba7cfa4ca328c023469` |
| `wine_fox_14_momo.mxc` | 3,412,582 | `fdf800abc5f7db7259b1249dd55ab7917599b7c5449faf270c1dc49b464b1145` |
| `wine_fox_15_kluonoa.mxc` | 1,233,477 | `46a766aaaedffb510c9466c59a1c331dd83ddce261089c17fa4d650a4ec8d213` |
| `wine_fox_16_tactics.mxc` | 1,427,914 | `792edf7d593b58679688ba7b1081caaa74efc668ad0db71c77b777abbd5f68b7` |
| `wine_fox_17_mini.mxc` | 177,940 | `ec522a3f74f613b74893e49ba8573ef9f1f6a950b8e7077e7b7a4ec3d58e9853` |
| `wine_fox_18_wedding.mxc` | 1,779,366 | `ddf961d23550358ea1fe320004a335b1dcd760f78b178304855f522795399e5d` |
| `wine_fox_19_nine_tailed.mxc` | 1,452,076 | `7fd4aa72a10c9784880b61fadac063f2d627b84b0038f86789a4b79aa823f2ed` |
| `wine_fox_20_survivor.mxc` | 895,867 | `2e9c5fbd33522b2d826eee3f826196b12b4d16657f01cd544e43fb847788dfc6` |
| `wine_fox_21_saint.mxc` | 1,634,168 | `e192868321fcd1647f93eb344d4124dd7abbf6d3e217d9d399bc54af712a6d4a` |
| `wine_fox_22_elf.mxc` | 1,507,739 | `cccff62080258d3e573a8d251d027eac7e3994c1c29b9d9faf195741e96feef4` |

## 内置 misc 4 个 (`samples/mxc-misc/`)

| 文件 | 字节 | SHA-256 |
|---|---:|---|
| `misc_1_alex.mxc` | 45,506 | `406e40d036c8649d60cf7e32ac3fe837065eaa5ed5864ffde5b0d636568be378` |
| `misc_2_steve.mxc` | 48,326 | `f1a59dd81c944e207fe387243eeb5ed50ee4d574c928b5462ef8eea2a43496a1` |
| `misc_3_default_boy.mxc` | 56,295 | `7f466b7bd6b611dd134b63680b2aead8e65b01230a8b1515b48b85a5b84f4e81` |
| `misc_4_default_controllers.mxc` | 83,176 | `8e37a21a733ccb20b83f07f93e51b41df78ef95f9874d7573439f52b90355ba5` |

## 复杂用例 7 个 (`samples/mxc-cases/`)

| 文件 | 字节 | SHA-256 |
|---|---:|---|
| `controller_case.mxc` | 368,449 | `a71ad2f1b14fadd68d82fdf9867cca7c0d927f4fdfb9929236b4fc94b5bd84ac` |
| `functions_case.mxc` | 368,362 | `7cefd1e6990b292d75634fdbdc9da4c81bc8a2f39a7cfd55b6d605559c16c22e` |
| `opcode_case.mxc` | 368,863 | `8cc33236dbf8f447337b1f5ef51d124e3621d0c0483b73dd1c446aadb0263a2e` |
| `physics_case.mxc` | 368,082 | `d2234260b022d6bc4804dcd9bfb431d7fcbe723379a01854199af4c4d72fd076` |
| `physics_case_snap4.mxc` | 368,555 | `fcd2060c66ac93cb04f0684d9994fe14552ed6101a2d249577eca6724eb5475e` |
| `preview_case.mxc` | 372,815 | `e355bb976de3b1f556f0bbd368fe3fb6b7f53c370a00c03c7936c744151a3583` |
| `roundtrip_case.mxc` | 387,789 | `e5dea7610e36ac030593f573d4800ebd397a1c2b1ce546c343b77a7db27c1107` |

## 官方 jar（不入库）

| 文件 | 字节 | SHA-256 |
|---|---:|---|
| `ysm-3.0-snap2-forge+mc1.20.1.jar` | 53,910,908 | `2e199bb92487acd217304613ce5841461c32dec52c9b8f71ed412adf22af277e` |
