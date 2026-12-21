# YSM 3.0 `.mxc` 进游戏前置 —— DirectContainerAdmission 的 embedded preview 检查

> 生成时间：2026-12-21（Asia/Shanghai）
> 工作目录：`/home/user/Doubao/chats/38460589109225474`
> 对应机器可读数据：`work/cases/cases_report.json` → `cases.preview_case`；脚本：`work/cases/verify_cases.py`（`verify_preview`）。

## 1. 结论速览

| 指标 | 结果 |
|---|---|
| 阻塞现象 | 4 个真实 `.mxc` 放入 `ysm/model/` 被 YSM Catalog Scan 以 `java.io.IOException: Direct model container has no embedded preview` 拒收 |
| 根因 | `DirectContainerAdmission.requireEmbeddedPreview` 要求 `manifest.info.thumbnail_source != PREVIEW_SOURCE_UNSPECIFIED`，且 chunk 表存在 `thumb-button`；内置源模型 `ysm.json` 的 `properties.thumbnail` 为空，编译链不写预览 |
| 修复 | 在 `work/cases/preview_case/ysm.json` 的 `properties` 增加 `"thumbnail": "avatar/gsl.png"`，其余源与默认模型一致 |
| 编译 | 官方 snapshot1（snap2 jar）无头链 `MxcCompile`，`diagnostics=0`，`ms=3327` |
| modelId | `hash:cbb73569f0e44fa5f0978273c3a2273b5e0faed0d2a7aafef7a235752e391634` |
| 产物 | `samples/mxc-cases/preview_case.mxc`，372,815 B，sha256 `e355bb976de3b1f556f0bbd368fe3fb6b7f53c370a00c03c7936c744151a3583` |
| 预览落盘 | `manifest.info.thumbnail_source=1`（`PREVIEW_SOURCE_RAW`）；新增 chunk `thumb-button`（AVIF，4668 B，decode_size=8388736） |
| 本地 admission 探针 | 旧 `physics_case.mxc` 被拒（no embedded preview）；`preview_case.mxc` **ADMITTED**（见日志 `work/cases/logs/preview_admission_probe.log`） |
| Windows 实机验证 | 放入 `ysm-trace-1201\ysm\model\preview_case.mxc` 启动 MC 1.20.1 + Forge 47.3.0 + YSM snap2：`YSM Catalog Scan 1` 仅对旧 4 个样本报 `no embedded preview`，**无 `preview_case.mxc` 错误**；`catalog.sqlite` 的 `sources` 出现 `models/preview_case.mxc`（model `hash:cbb735...`）与 `directories` 的内联条目（见日志 `work/cases/logs/preview_windows_catalog.log`）。尚未在游戏内选择并渲染该模型 |

## 2. 根因链路（源码 / snap2 jar 对照）

`DirectContainerAdmission.java`：

```java
public static void requireEmbeddedPreview(ModelContent content) throws IOException {
    Objects.requireNonNull(content, "content");
    var view = content.modelFile();
    if (view.getThumbnailPreviewSource() == PreviewSource.UNSPECIFIED) {
        throw new IOException("Direct model container has no embedded preview");
    }
    var chunk = view.getFileView().getAssetView().getChunkInfo(ModelFileConstant.THUMB_BUTTON_CHUNK_NAME);
    if (chunk == null) {
        throw new IOException("Direct model container preview is unavailable");
    }
}
```

- `ModelFileConstant.THUMB_BUTTON_CHUNK_NAME = "thumb-button"`。
- `PreviewSource`（`manifest/info/info.proto`）：0 `PREVIEW_SOURCE_UNSPECIFIED`、1 `PREVIEW_SOURCE_RAW`、2 `PREVIEW_SOURCE_GENERATED`。
- `RawModelAssembler.writeContainerImages`：只有 `properties.thumbnail` 非空时读取图片，调用 `writer.setThumbnail(img)`，并设置 `manifest.info.thumbnail_source = PREVIEW_SOURCE_RAW`。
- 默认模型（以及 4 个此前测试的真 `.mxc`）的 `ysm.json` 没有 `properties.thumbnail`，因此 `manifest.info.thumbnail_source` 为 null/0，且没有 `thumb-button` chunk → 目录扫描阶段被 `DirectContainerAdmission` 拒收，与模型有效载荷本身无关。

## 3. 修复与验证

### 3.1 源改动

`work/cases/preview_case/ysm.json` 的 `properties` 增加：

```json
"thumbnail": "avatar/gsl.png"
```

（`avatar/gsl.png` 为默认模型自带作者头像资源；`RawModelAssembler.readImage` 会通过 `RawImageCompressor.MODEL_THUMBNAIL` 转成 AVIF 存入 `thumb-button` chunk。）

### 3.2 编译

```bash
CP="work/driver/out:samples/ysm-3.0-snap2-forge+mc1.20.1.jar:$(ls work/libs/*.jar | tr '\n' ':')"
tools/jdk-21.0.13.1+2/bin/java -cp "$CP" MxcCompile \
  work/cases/preview_case work/mxc-cases-tmp/preview_case work/native/META-INF/native/libysm.so \
  > work/cases/logs/preview_case.log 2>&1
```

结果：`diagnostics=0`、`ms=3327`、368 个资源打包为 372,815 B；staged 文件名 `37133037825ede3a027105a266ff9b171785316bd44cd25831431e1af178b293.mxc`（与 `preview_case.mxc` 逐字节一致）。

### 3.3 `.mxc` 解码

- 容器 `verification.ok=true`，chunk 数 29（较默认 28 多 1）。
- `manifest.info.thumbnail_source = 1`，`icon_source = null`。
- chunk 列表在 `manifest` 之后多出 `thumb-button`：`enc=AVIF size=4668 decode=8388736 flags=0`，内容 hash `cc91e03c60338a076acb7692c7883d3ed6e4f839802b4e8704e5d5dc8b811794`。
- player ModelData 保持不变：`geo_models=[main, arm]`，12 个动画文件，physics map 空。

### 3.4 本地 `DirectContainerAdmission` 探针

因为 snap2 jar 的 `DirectContainerAdmission.open` 4 参重载需要 `DirectContainerIndex`，探针直接调用等价的 `ManagedContainer.openDirect(path, location)` + `DirectContainerAdmission.requireEmbeddedPreview(content)`（均来自 snap2 jar）：

```java
var location = CatalogLocation.parse("local:test");
var content = ManagedContainer.openDirect(Path.of(args[0]), location);
DirectContainerAdmission.requireEmbeddedPreview(content);
```

对照结果（日志 `work/cases/logs/preview_admission_probe.log`）：

| 文件 | 结果 |
|---|---|
| `samples/mxc-cases/physics_case.mxc`（无 thumbnail） | `REJECTED ... java.io.IOException: Direct model container has no embedded preview` |
| `samples/mxc-cases/preview_case.mxc`（有 thumbnail） | **`ADMITTED`** |

## 4. Windows 实机验证（2026-12-21）

把 `samples/mxc-cases/preview_case.mxc` 复制到 Windows 实例 `ysm-trace-1201\ysm\model\preview_case.mxc`（同目录保留旧 4 个无 preview 样本作对照），以 MCDebugLauncher v26.3.0-alpha.2 启动 Minecraft 1.20.1 + Forge 47.3.0 + `ysm-3.0-snap2-forge+mc1.20.1.jar` + BCDebugJavaAgent v26.1。启动期 `YSM Catalog Scan 1` 结果：

- `launch_detached.log` 中 `Model source failed` 仍只有旧 4 条：`wine_fox_07_jk.mxc`、`wine_fox_01_taisho_maid.mxc`、`default.mxc`、`wine_fox_22_elf.mxc`，原因均为 `Direct model container has no embedded preview`；
- 全日志没有 `preview_case.mxc` 相关错误，`YSM Catalog Scan 1` 完成并进入 `YSM Catalog Reload 1`；
- 复制扫描后的 `ysm\cache\f\catalog.sqlite` 查询：`sources` 共 28 条 = 27 个 `builtin/%` + 1 条 `models/preview_case.mxc`（model `hash:cbb73569f0e44fa5f0978273c3a2273b5e0faed0d2a7aafef7a235752e391634`，container `676ae49acbdc41bc762a2570e68cf6de76c7cd16c285bd1d014aa48feb550e4f`，`file_id=NULL` 属 direct-container 源）；旧 4 个被拒样本在 `sources` 中无记录；
- `directories` 出现 `direct-inline-2/676ae49acbdc41bc762a2570e68cf6de76c7cd16c285bd1d014aa48feb550e4f`，7,131 B，sha256 `b566bc704b66d37aa09317625ae440facd1919fd82f5f07cba0aea63b6767912`，内容含 `YSGP2` 头、`thumbnail_source=1` 的 manifest 与 `thumb-button` AVIF chunk。

证据日志：`work/cases/logs/preview_windows_catalog.log`。验证后已停止该 Minecraft 实例。

**剩余边界**：本轮验证的是 `DirectContainerAdmission` / Catalog Scan 接收；尚未在游戏内把 `preview_case.mxc` 选为玩家模型并进入世界观察渲染。若后续出现渲染/烘焙阶段门禁（纹理、动画或 schema/abi），继续从 YSM 源码定位。

## 5. 产物与日志路径

- 源用例：`./work/cases/preview_case/`
- 产物：`./samples/mxc-cases/preview_case.mxc`
- 编译日志：`./work/cases/logs/preview_case.log`
- admission 探针日志：`./work/cases/logs/preview_admission_probe.log`
- Windows 实机 catalog scan 证据：`./work/cases/logs/preview_windows_catalog.log`
- 中间 staged 文件：`./work/mxc-cases-tmp/preview_case/37133037825ede3a027105a266ff9b171785316bd44cd25831431e1af178b293.mxc`