# wine_fox 全量编译汇总（YSM 3.0-snap2 官方编译链）

- 模型总数：22；成功：22；失败：0
- 产物总大小：19,171,933 字节

| 模型 | 大小(B) | 渲染目标 | 目标 kind 分布 | blob 数 | 诊断数 | 耗时(ms) |
|---|---:|---:|---|---:|---:|---:|
| 01_taisho_maid | 1,546,432 | 7 | player×1, projectile×2, vehicle×4 | 56 | 4 | 5195 |
| 02_new_year | 122,153 | 1 | player×1 | 5 | 4 | 3575 |
| 03_astronaut | 135,470 | 1 | player×1 | 7 | 0 | 3319 |
| 04_kongfu | 186,009 | 1 | player×1 | 9 | 4 | 3523 |
| 05_magical | 262,879 | 1 | player×1 | 10 | 0 | 3837 |
| 06_hanfu | 152,776 | 1 | player×1 | 4 | 4 | 3453 |
| 07_jk | 830,266 | 1 | player×1 | 21 | 4 | 5833 |
| 08_sta | 1,352,564 | 1 | player×1 | 23 | 0 | 5478 |
| 09_hailuo | 148,347 | 1 | player×1 | 7 | 0 | 3207 |
| 10_zhiban | 192,541 | 1 | player×1 | 5 | 10 | 3113 |
| 11_salesperson | 104,409 | 1 | player×1 | 7 | 4 | 3530 |
| 12_little | 141,056 | 2 | player×1, projectile×1 | 8 | 4 | 3397 |
| 13_matured | 475,902 | 1 | player×1 | 4 | 4 | 4481 |
| 14_momo | 3,412,582 | 1 | player×1 | 83 | 5 | 7455 |
| 15_kluonoa | 1,233,477 | 1 | player×1 | 40 | 0 | 4542 |
| 16_tactics | 1,427,914 | 6 | player×1, projectile×2, vehicle×3 | 45 | 0 | 5016 |
| 17_mini | 177,940 | 3 | player×1, projectile×1, vehicle×1 | 10 | 0 | 3595 |
| 18_wedding | 1,779,366 | 4 | player×1, projectile×1, vehicle×2 | 46 | 0 | 5382 |
| 19_nine_tailed | 1,452,076 | 6 | player×1, projectile×2, vehicle×3 | 53 | 4 | 5067 |
| 20_survivor | 895,867 | 2 | player×1, projectile×1 | 20 | 0 | 3874 |
| 21_saint | 1,634,168 | 3 | player×1, projectile×2 | 53 | 5 | 5757 |
| 22_elf | 1,507,739 | 2 | player×1, projectile×1 | 41 | 4 | 5062 |

## 三样本编译确定性对比

- `01_taisho_maid`：existing `813e25e85af91f1a8639c29a5f4ee24289ff1095a225e3b2645de8d55e5ff76e`；rebuilt `813e25e85af91f1a8639c29a5f4ee24289ff1095a225e3b2645de8d55e5ff76e`；**逐字节一致**
- `07_jk`：existing `2243781953181f924985567e171caafd5203964eae4bc8849f3c009af9c0c948`；rebuilt `2243781953181f924985567e171caafd5203964eae4bc8849f3c009af9c0c948`；**逐字节一致**
- `22_elf`：existing `cccff62080258d3e573a8d251d027eac7e3994c1c29b9d9faf195741e96feef4`；rebuilt `cccff62080258d3e573a8d251d027eac7e3994c1c29b9d9faf195741e96feef4`；**逐字节一致**
