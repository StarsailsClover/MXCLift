<p style="font-size:28px;text-align:center;"><b>MXCLift</b></p>

![License: MIT](https://img.shields.io/badge/License-MIT-3DA639?style=flat-square)
![Status: v26.0-Alpha 1](https://img.shields.io/badge/Status-v26.0--Alpha%201-2ea44f?style=flat-square)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![JDK 21](https://img.shields.io/badge/JDK-21-ED8B00?style=flat-square&logo=openjdk&logoColor=white)

> **MXL** | Empirical reverse-engineering of the Yes Steve Model 3.0 `.mxc` (Mixed Asset Container) format — a four-route survey, a Semaweave bytecode decompiler, a 30-model bake → restore → score harness, a 34-model `.mxc` roundtrip fidelity matrix, live Minecraft runtime tracing, and a full restore → recolor → repack → live-render round-trip.

> [!NOTE]
> This repository stands on cubk's article [*Lifting the Yes Steve Model 3.0 MXC Format*](https://cubk.cn/articles/lifting-ysm-mxc-format) and the parser repository [OpenYSM/YSMParser](https://github.com/OpenYSM/YSMParser). Every number below comes from runs recorded here — cross-validated against both.

[中文文档](README_zh.md)

---

## 1 Introduction

`MXCLift` is a research snapshot: an empirical reverse-engineering pre-survey of the **Yes Steve Model 3.0 `.mxc`** format. It covers four candidate routes plus a collaborative "route 5.3" reverse-engineering loop, with reproducible outputs from both a headless Linux workspace and a live Windows Minecraft session.

The starting point is cubk's article [*Lifting the Yes Steve Model 3.0 MXC Format*](https://cubk.cn/articles/lifting-ysm-mxc-format) (cubk.cn, 2026-12-07) and cubk's parser repository [**OpenYSM/YSMParser**](https://github.com/OpenYSM/YSMParser). This repository cross-validates and extends that work: it measures the `.mxc` container, Semaweave bytecode, geometry restoration and the runtime evaluation chain end to end, and turns "source → bake → lift back → reconcile" into a repeatable harness.

**Status:** `v26.0-Alpha 1` — research snapshot, not a supported product.

## 2 Findings at a glance

### 2.1 Layer-by-layer conclusions

<!-- GitH  ub  @S   ta   rsa   i   lsClo   v   er -->

| Layer | One-line conclusion |
|---|---|
| Container | `EF BB BF` + `YSGP2\n\n` + little-endian fixed header + property table + chunk table (with BLAKE3-256 verification); the manifest is protobuf (Info / RenderTarget / CommonAssets / Settings). An independent Python parser passes the container layer on all 4 baseline samples, including the verification chunk's BLAKE3 check. |
| Semaweave bytecode | `PortableProgram` is an AST-style syntax tree (18 opcodes, not a stack instruction set). Official-engine round-trip on 48 cases: 44 byte-identical, 0 AST mismatches, 4 Math-only IR; **29,259 programs across 30 models decoded with 0 failures**; opcode coverage is 17/18: real compiled artifacts cover every node except Math (the frontend lowers `math.*` to EXTERNAL calls; Math is covered by synthesized IR), and `work/cases/opcode_case` adds real-chain coverage for Loop / ForEach / WithContext. The article's sample `v.roaming.a == 0 ? (v.wa == 2 ? 1) : 1` decompiles byte-identically to the original text. |
| Geometry | **Bone-level `name / parent / pivot / rotation` is 100% exact** (5,962 / 5,962 bones) — a measured refinement of the article's "origin / size / pivot / rotation / UV erased": only the **cube level** is erased. Cube-level 0.1-rounding multiset hit rates: `size` 81.3%, `rotation` 82.9%, `origin` 32.0%, per-face `uv` 79.1% (16,583 / 20,955; see §2.3). |
| Four routes | ① Pre-export interception works only on the author's side; ③ render-side reverse engineering is the main line (**visually equivalent approximate reconstruction**, not a field-exact original); ② dynamic tracing verifies semantics / evaluation; ④ statistical priors only score ambiguity. See §2.2. |
| Windows live run | Blockbench 5.2.4 imported the YSMParser-restored projects **4/4**; MC 1.20.1 + Forge 47.3.0 + BCDebugJavaAgent v26.1 showed the in-game evaluation hot path runs entirely through **AOT-generated classes** (`generated/v5/*.executeFloat`) and the `semaweave/interpreter` subpackage adds **0** calls in-game; 4 real `.mxc` files placed in `ysm/model/` were rejected by `DirectContainerAdmission` with *no embedded preview*; root cause is the missing `properties.thumbnail` → `manifest.info.thumbnail_source` / `thumb-button` chunk, and `preview_case.mxc` (source + thumbnail, official snap2 chain) passes the local admission probe and was accepted by a Windows live YSM Catalog Scan (`catalog.sqlite` lists `models/preview_case.mxc` + its `direct-inline-2/...` entry); it was then selected in `New World` (`PlayerModelScreen.selectModel=1`, `ClientSelectionOwner.selectModel=1`, `CurrentSelection.<init>=2`), triggered 17 `generated/v5/*` AOT class loads, and its installed player render ran through `CustomPlayerRenderer.renderReplacement -> AnimatableEntity.updatePose -> EntityExpressionRuntime.animationPassProjected` (counts `80100` / `80100` / `231912`; Render-thread jstack stack captured; final screenshot stayed on `PlayerModelScreen` and appearance matches Default, so runtime counters/stack are the evidence; `work/cases/CASES-preview.md`). |
| Windows roundtrip closure | `roundtrip_case` v2 closes the full loop: YSMParser 0.4.1 restored the real `default.mxc` into a 44-file YSM source project (9 models / 15 animations / 11 textures / 6 avatars / 2 lang); the prepare script recolored `default.png` + `blue.png` to a vivid lime ramp (alpha preserved), added a 256×256 custom thumbnail, and rewrote `ysm.json` plus `lang/en_us.json` / `lang/zh_cn.json` (`metadata.name=RoundtripCase`, custom `metadata.tips`). The official headless `MxcCompile` repacked it (`diagnostics=0`, `ms=2394`, modelId `hash:061daba6...bbc68`, 387,789 B, `thumbnail_source=1`, 29 chunks). Local admission and Windows Catalog both accept it (`sources=29`, `directories=3` including earlier caches; new v2 directory blob 7,307 B contains `YSGP2 ... RoundtripCase ... thumb-button`; the four old controls stay rejected). In `New World`, the card, normal tooltip and Shift tooltip all show `RoundtripCase` + the custom tips (the v1 `Default` fallback caused by lang translations is fixed); Shift tooltip also shows `File: local:roundtrip_case.mxc` + the matching hash. After selection and Esc back to the night-time world (no cheats, world time untouched), both the HUD player model and first-person arm render bright lime green in `screenshots/runtime/roundtrip_case_world.png`, clearly distinct from Default/preview_case. Runtime evidence: `renderReplacement=12071`, `updatePose=12071`, `animationPassProjected=33721`, 17 `generated/v5/*` AOT class loads at selection, and a Render-thread jstack showing `AnimationParallelTicker.renderWorld` (no active `renderReplacement` frame or active YSM Worker frame was sampled; counters prove execution); the game saved and exited cleanly (`work/cases/CASES-roundtrip.md`). |
| physics | The public `3.0-snapshot1` build does not serialise physics (no related proto class in the jar). `dev/1.20` (`9f11443`, `3.0-snap4`) does: a hand-assembled snap4 compiler subset (Gradle blocked by the `maven.neoforged.net` 503 on `neoform-runtime:2.0.31`; reproducible via `work/harness/snap4_compiler.py`) re-ran `physics_case` and landed `ModelData` field 4 `physics.main` — 3 rigid bodies, 2 joints, 1 distance joint, 3 Molang sources (`samples/mxc-cases/physics_case_snap4.mxc`, 368,555 B; `work/cases/CASES-physics-snap4.md`). The official snap4 `PhysicsParameterPlan.bind` + `PhysicsSpecCompiler.compileSpec` probe then compiles that `physics.main` into a 3,128 B `CompiledPhysicsSpecProto`: 64 bones, 2 dynamic bones, 3 bodies, 2 joints, 1 distance joint, 3 parameter slots (`LINEAR_DECAY_RATE#1:0`, `MIN_DISTANCE#0:0`, `MAX_DISTANCE#0:0`), gravity `[0, -9.81, 0]`, 0 unanchored Mode-2 bodies (`work/cases/CASES-physics-jolt-spec.md`; `work/harness/physics_spec_probe.py`). Native Jolt execution is not yet run because the public snapshot1 delivery has no snap4 `NativePhysics*` Java/JNI layer. |

### 2.2 The four routes

| Route | Feasibility here | Measured extent | Hard limits / blockers | Role |
|---|---|---|---|---|
| ① Pre-export interception | Feasible (headless compile chain working) | Compiled 4 real `.mxc` files headlessly with the official compiler chain; located `RawModelSource.readFile/readJson` and similar interception seams | Only works before / during export; useless against already published `.mxc` files | The only deterministic route to the original fields (needs the author's environment / authorised source) |
| ② Dynamic runtime tracing | Partially feasible (offline interpreter runs) | Engine jar decodes / encodes standalone; a synthetic environment evaluates `1+2=3.0` | No MC host registry → no real query values; does not recover source text | Semantic verification / controlled-evaluation cross-check |
| ③ Render-side reverse engineering | Feasible (YSMParser 0.4.1 compiled from source, 4/4 samples parsed) | Bone level 100% exact; cube-level size / rotation mostly recoverable; origin / pivot not unique | Cube-level pivot / inflate / mirror / per-face uv_rotation are information-theoretically unrecoverable | **Main line** |
| ④ Statistics and prediction | Feasible, limited value | Statistics over 83 built-in geometries + 181 bbmodels, ≈144k cubes | Priors (grid / 15° angles / UV layout) are not strict; only for disambiguation and candidate scoring | Supporting route |
| ⑤ 5.3 collaborative reverse engineering | Closed loop demonstrated | 4 real `.mxc`, 4,515 programs decompiled, 48 engine round-trips, YSMParser 4/4 re-check; round 2 scales to 30 models | Samples are compiled from official built-in models (not wild author exports) | Main deliverable of this round |

### 2.3 30-model reconciliation

| Metric | Result |
|---|---:|
| Models (default + wine_fox 22 + misc 4 + cases 3) | 30 |
| Semaweave program slots decoded | **29,259 / 29,259 (0 failures)** |
| Bones (`parent` / `pivot ≤0.02` / `rot ≤0.5°` / cubes per bone) | 5,962 / 5,962 (100% on every criterion) |
| Cubes (restored / source) | 23,921 / 23,921 |
| Cube `size` hit | 19,451 / 23,921 = 81.3% |
| Cube `rotation` hit | 19,822 / 23,921 = 82.9% |
| Cube `origin` hit | 7,648 / 23,921 = 32.0% |
| Cube per-face `uv` hit | 16,583 / 20,955 = 79.1% (2,966 box-uv cubes carry no per-face data and are excluded from the denominator) |

> Method: cube-level hits are "0.1-rounding multiset hits", a conservative lower bound — **not** a visual-equivalence rate (no GUI on Linux, no pixel-level comparison). Per-model details: [`work/harness/out/summary.md`](work/harness/out/summary.md); totals JSON: [`work/harness/out/summary.json`](work/harness/out/summary.json).

### 2.4 Windows live run highlights

<!-- Git  Hu b@ Stars  ailsClov er -->
- Blockbench 5.2.4: default 172 cubes / 64 groups, taisho 490 / 195, 07_jk 335 / 113, 22_elf 513 / 226 — all bedrock geometry 1.12.0 with per-face UV; textures had to be bound manually by script.
- Runtime (45 s delta after entering the world): `EntityExpressionRuntime$Evaluation.evaluate` 1,082,150 calls; a single `generated/v5/<hash>` class reached 608,269 calls (`Root.executeFloat` 145,440); `semaweave/interpreter` = **0**.
- 4 real `.mxc` files in `ysm/model/` were rejected by `YSM Catalog Scan` — `java.io.IOException: Direct model container has no embedded preview`. Adding `properties.thumbnail` gives `preview_case.mxc`, which passes local admission and the Windows live Catalog Scan (`catalog.sqlite`; the four controls stay rejected). It was then selected from `PlayerModelScreen` and entered the real player render chain: 17 `generated/v5/*` AOT classes loaded right after the click, `CustomPlayerRenderer.renderReplacement=80100`, `AnimatableEntity.updatePose=80100`, `EntityExpressionRuntime.animationPassProjected=231912` (45 min later), with a Render-thread jstack stack `renderReplacement -> updatePose -> tickAnimationNow -> animationPassProjected -> AnimationProcessor.tickAnimation`. Boundary: the window capture stayed on the selection screen (foreground locked by the host terminal) and the clone looks identical to Default, so the proof is runtime counters/log/stack, not a distinct screenshot.
- **Round-trip closure (`roundtrip_case` v2)**: started from the real `default.mxc` → YSMParser 0.4.1 restored a 44-file YSM source project → `textures/default.png` + `textures/blue.png` recolored to a vivid lime ramp (alpha kept), a 256×256 `avatar/roundtrip.png` thumbnail added, and `ysm.json` + `lang/en_us.json` + `lang/zh_cn.json` rewritten to `RoundtripCase` / custom tips → official headless `MxcCompile` repacked `samples/mxc-cases/roundtrip_case.mxc` (`diagnostics=0`, `ms=2394`, 387,789 B, modelId `hash:061daba6...bbc68`, `thumbnail_source=1`, 29 chunks). Local admission says `ADMITTED`; Windows `ysm-trace-1201` Catalog now has `sources=29` / `directories=3` (old caches retained) and lists `models/roundtrip_case.mxc` + v2 directory blob 7,307 B (`YSGP2 ... RoundtripCase ... thumb-button`), while the four thumbnail-less controls remain rejected and no `roundtrip_case` error appears. In `New World`, `PlayerModelScreen` search `roundtrip` shows one lime-thumbnail card; normal tooltip displays `RoundtripCase` + `YSMParser 0.4.1 restored project, recolored and repacked via MxcCompile`; Shift tooltip adds `File: local:roundtrip_case.mxc` + matching `Hash`; clicking selects it (`selectModel=1`, `CurrentSelection.<init>=2`) and Esc back to the world shows both the HUD player model and first-person arm in bright lime green (`screenshots/runtime/roundtrip_case_world.png`, natural night, world time untouched). Runtime evidence: 17 new `generated/v5/*` AOT class loads at selection, `CustomPlayerRenderer.renderReplacement=12071`, `AnimatableEntity.updatePose=12071`, `EntityExpressionRuntime.animationPassProjected=33721`, and a Render-thread jstack at `AnimationParallelTicker.renderWorld` (no `renderReplacement`/active Worker stack was sampled; counters prove execution). The v1 UI boundary (card/tooltip still reading `Default` because restored lang files translated `metadata.name`/`metadata.tips`) is fixed in v2 and verified in-game.
- **External legacy boundary (`sekka_ysm_q`, Nopsil v1.4)**: the author-exported 1,522,592 B `.mxc` (sha256 `961cb562...`, CC-BY-NC-SA-4.0) is `0.1.0-unstable`; placing it directly in `ysm/model/` makes Windows YSM 3.0-snap2 Catalog Scan reject it with `Container version is not supported: 0.1.0-unstable`. MXCLift `restore` (YSMParser 0.4.1, 12 files, 0.42 s) + official snap2 `MxcCompile` (`diagnostics=0`, `ms=5612`) repacks it into a 1,464,974 B `0.1.2-unstable` container (sha256 `f77fb263...`, modelId `hash:aea231...`, `thumbnail_source=1`, validate 199/199 programs, 0 failed). In the same Windows instance this repacked copy is catalogued (`sources=30`; `models/sekka_ysm_q.mxc` → matching model/container), its `影之诗·雪华` card and Nopsil/CC-BY-NC-SA-4.0 tooltip appear in `PlayerModelScreen`, selection switches the left preview to the full model, and returning to `New World` shows it on the HUD and in third-person view (`renderReplacement=19776`, `updatePose=19776`, `animationPassProjected=37554`). Boundary: conversion path proven; direct snap2 acceptance of the original `0.1.0-unstable` binary is not. Private sample/restored project/recompiled binary were removed after verification (`work/cases/CASES-external-legacy.md`). The same path is packaged as `mxclift migrate`; on the private Nopsil v1.4 / v1.3 / v1.2b releases all three `0.1.0-unstable` samples convert to `0.1.2-unstable` with `diagnostics=0` and validation 199/199, 179/179 and 143/143 programs decoded (0 legacy-source, 0 failed); the v1.4 output SHA-256 matches the Windows-verified binary exactly.

### 2.5 34-model `.mxc` roundtrip fidelity matrix

A second regression closes the **original `.mxc` (A) → YSMParser 0.4.1 restore → `MxcCompile` repack (B)** loop on all 34 unique `.mxc` samples (default + wine_fox 22 + misc 4 + cases 7). A and B are independently decoded and compared per render target: container/chunk layout, image chunks/thumbnails, manifest metadata/targets/texture layers/stats and full `info.settings` (button `config_forms` read/write/label programs, extra animations, classify, GUI images), bones, cube corner+UV signatures, effective Semaweave programs, animations, controllers, physics and user functions.

| Metric | Result |
|---|---:|
| Restored → repacked → decoded | **34 / 34** |
| Clean `MxcCompile` (`diagnostics=0`) | **34 / 34** (after the local YSMParser radio-value + physics-restore + WEBP-avatar fixes) |
| Strict semantic parity (raw slots / raw animation layout / raw audio streams) | **17 / 34** |
| Normalized semantic parity (empty instruction placeholders collapsed) | **34 / 34** |
| Program slots A → B / effective programs after stripping placeholders | **34,823 → 34,431** / **34,431 → 34,431** |
| Effective programs with equal decompiled text / S-expr / bytecode | **34,431 / 34,431** each |
| Empty instruction placeholders (`format=1`, bytecode `01 04`, decoded `(unset)`) | **392 → 0** (16 wine_fox models; semantically neutral) |
| Bones equal / cube semantic hits (corner + UV, tolerance `1e-3`, order-insensitive) | **6,665 / 6,665** / **29,517 / 29,517** |
| Manifest `info.settings` equal | **34 / 34** (includes `config_forms` read/write/label programs) |
| Audio Ogg/Opus streams `SoundProto` | **54** tracks in **11** models; **34 / 54** byte-identical, **20 / 54** (9 models) compatible after MxcCompile lossy Opus transcode |
| Audio PCM validation after transcode | **20 / 20** equal decoded frame count; min SNR **24.18 dB**, min corr **0.99809**; YSMParser restored `sounds/*.ogg` byte-identical to A |
| Remaining non-parity | **none** after normalized semantic parity (strict failures are stripped empty placeholders + expected MxcCompile Opus lossy transcode) |

<!-- Gi t   H u   b@St a r s  a   i   l   s   C   lo  v e  r -->
> YSMParser strips 392 empty `(unset)` instruction-keyframe placeholders and MxcCompile writes them back densely; the effective program sequence, animations, geometry and manifest remain equal. The local YSMParser 0.4.1 radio-value fix ([`work/harness/patches/ysmp-radio-value.patch`](work/harness/patches/ysmp-radio-value.patch)) emits `value: ""` for action-only radio `config_forms` instead of `"0"`, eliminating `wine_fox_08_sta`'s 2 `MOLANG_SYNTAX_DEGRADED` diagnostics and restoring its `return;` write program. The physics-restore fix ([`work/harness/patches/ysmp-physics-restore.patch`](work/harness/patches/ysmp-physics-restore.patch)) exports `Player ModelData.physics` to `physics/main.json` + `files.player.physics`; `physics_case_snap4` is repacked by the local snap4 raw compiler subset (`work/harness/snap4_compiler.py`, because the public snap2 jar does not serialise `physics`) and its physics model, 3 physics source programs and all 1,391 player programs are identical to A. The WEBP-avatar fix ([`work/harness/patches/ysmp-webp-avatar.patch`](work/harness/patches/ysmp-webp-avatar.patch)) keeps author avatars in their original WEBP bytes instead of decoding them to PNG, so MxcCompile no longer re-encodes them to AVIF; the 3 affected models (`wine_fox_13_matured`, `wine_fox_21_saint`, `wine_fox_22_elf`) now have byte-identical image chunks. The audio audit reconstructs each Ogg/Opus stream from `SoundProto.first_page + ordered chunk_ids`, validates Ogg pages/EOS, and decodes changed streams with `ffmpeg`; MxcCompile keeps low-bitrate Opus bytes intact and replaces higher-bitrate tracks with a smaller lossy transcode candidate (target ~70 kbps), which passes only with equal names/metadata, equal decoded frame count, SNR >= 15 dB and correlation >= 0.95. Full per-model table and drift details: [`work/harness/roundtrip-matrix/roundtrip_matrix.md`](work/harness/roundtrip-matrix/roundtrip_matrix.md); machine-readable totals: [`work/harness/roundtrip-matrix/roundtrip_matrix.json`](work/harness/roundtrip-matrix/roundtrip_matrix.json).

<!-- GitH  u   b@   Star  s a   ilsCl o ve   r -->

## 3 Repository map

```
MXCLift/
├── REPORT.md                     Consolidated report (four routes + 5.3 overview; read first)
├── REPORT-5.3.md                 Round 1: the 5.3 loop in detail (container, bytecode, cross-validation)
├── REPORT-round2.md              Round 2: wine_fox full compile, complex cases, automatic harness
├── mxclift/                      Installable CLI package (inspect / validate / diff / matrix / external / restore / repack / migrate)
├── pyproject.toml                Package metadata and `mxclift` console-script entry point
├── tests/                        Standard-library CLI tests (`python3 -m unittest discover -s tests -v`)
├── REPORT-windows.md             Windows side: Blockbench verification + MC runtime tracing
├── route-1-pre-intercept.md      Route ① pre-export interception
├── route-2-dynamic-tracing.md    Route ② dynamic runtime tracing
├── route-3-render-reverse.md     Route ③ render-side reverse engineering
├── route-4-statistics.md         Route ④ statistics and prediction
├── route-53-semaweave/           5.3 branch: decompile.py / verify.py / SemaweaveHarness.java / result JSON
├── route-{1,2,3,4}-artifacts/    Evidence per route (probes, logs, statistics, comparison JSON)
├── work/                         Toolchain and reconciliation results
│   ├── mxc_tool.py               Standalone Python container / protobuf / physics / controller parser
│   ├── semaw_dec.py              Semaweave bytecode decoder / decompiler
│   ├── batch_decode.py           Batch decode (all program slots)
│   ├── compare_*.py              Source ↔ decompiled / source ↔ restored geometry reconciliation
│   ├── compile_all.py            wine_fox full headless compile script
│   ├── driver/                   Official headless compile driver MxcCompile.java (+ StringUtil stub)
│   ├── harness/                  One command: compile → decode → YSMParser restore → reconcile (with summary); `roundtrip_matrix.py` for 34-model A→B fidelity; `snap4_compiler.py` builds snap4 raw subset for physics
│   ├── cases/                    Complex cases (functions / controller / physics / opcode / preview / roundtrip), CASES.md + CASES-physics-snap4.md + CASES-preview.md + CASES-roundtrip.md + CASES-external-legacy.md
│   ├── roundtrip-matrix/        34-model A→B fidelity records (`models/*.json`)
│   ├── patches/                  YSMParser v0.4.1 radio-value + physics-restore + WEBP-avatar fixes (`ysmp-radio-value.patch`, `ysmp-physics-restore.patch`, `ysmp-webp-avatar.patch`)
│   └── out/                      Round 1 decode report, compile statistics
├── windows/                      Raw Windows-side data and scripts
│   ├── data/                     4 method-stats snapshots + 2 run logs
│   └── scripts/                  cdp.mjs, winauto.ps1, sysshot.ps1, stats*.py, …
├── screenshots/                  blockbench/ ×5 + runtime/ ×9
└── samples/                      SHA256SUMS + MANIFEST.md (.mxc and official jar are not committed)
```

<!-- Git  Hu b@ Stars  ailsClov er -->
### 3.1 Key data files

| File | Contents |
|---|---|
| `work/harness/out/summary.md` / `summary.json` | 30-model totals and per-model table |
| `work/harness/out/<name>.json` | Full compile / decode / ysmp / compare results for one model (30 files) |
| `work/harness/roundtrip-matrix/roundtrip_matrix.md` / `roundtrip_matrix.json` | 34-model A→B roundtrip fidelity matrix: strict/normalized parity, placeholders, drift details, image pixel stats |
| `work/harness/roundtrip-matrix/models/<name>.json` | Per-model A/B decode + parity record (34 files) |
| `work/harness/patches/ysmp-radio-value.patch` | YSMParser v4 writer fix: empty `value` for action-only radio forms (fixes `wine_fox_08_sta`) |
| `work/harness/patches/ysmp-physics-restore.patch` | YSMParser v4 physics restore: `ModelData.physics` → `physics/main.json` + `files.player.physics` (fixes `physics_case_snap4`) |
| `work/harness/patches/ysmp-webp-avatar.patch` | YSMParser v4 image restore: keep `avatar/` WEBP bytes as `.webp` instead of decoding to PNG (fixes 3 wine_fox avatar drifts) |
| `work/harness/snap4_compiler.py` | Reproducible build of the snap4 raw compiler subset (`dev/1.20 9f11443`) used to repack `physics_case_snap4` |
| `work/harness/physics_spec_probe.py`, `work/cases/physics_spec_probe.json` | snap4 `PhysicsSpecCompiler` probe: compiles `physics_case_snap4` physics.main into a Jolt `CompiledPhysicsSpecProto` (3,128 B) and checks parameter slot mapping |
| `work/out/decode_report.json`, `work/out/compile_all_winefox.md` | Round-1 4-sample decode report; wine_fox 22 compile statistics |
| `route-53-semaweave/verify-report.json`, `results.json` | 48 engine round-trip verdicts; real-case compile results |
| `route-3-artifacts/cube_compare.json`, `route-4-artifacts/stats.json` | Per-cube geometry comparison; corpus statistics |
| `windows/data/stats-*.json` | Raw method-stats snapshots (startup / in-game / after restart) |

<!-- G  i t   H ub@   S   t   a  r s  a   i  l  s   C   l   o  ve   r -->
## 4 Reproducing the results

<!-- Git  H  ub   @Sta   rs a   il   s Clover -->

Environment: Linux + JDK 21 + Python 3.12 + cmake / g++ (needed to build YSMParser). The following assets are **not committed** and must be supplied locally:

- Official jar `ysm-3.0-snap2-forge+mc1.20.1.jar` (SHA-256 in [`samples/MANIFEST.md`](samples/MANIFEST.md))
- Official built-in source models (from `src/main/resources/assets/ysm/builtin/` in the YesSteveModel source)
- `work/libs/*.jar`, the extracted `libysm.so`, and a locally built YSMParser v0.4.1 (see the "reproduction commands" subsections in each report)
- `recon/ysm-src` at `dev/1.20` `9f11443` for the snap4 raw compiler subset; `work/harness/snap4_compiler.py` builds it on demand (downloads `protoc` 3.21.12 on first run)

```text
# 1) Official source models → headless compile to .mxc
#    (workspace laid out as in the original rounds: samples/, work/libs, work/native)
python3 work/compile_all.py

# 2) Automatic harness: encode → decode → YSMParser restore → reconcile → summarise
python3 work/harness/harness.py corpus --corpus work/harness/corpus_winefox.json --out work/harness/out
python3 work/harness/harness.py summary --out work/harness/out

# 2b) 34-model .mxc roundtrip fidelity matrix (A = original; B = YSMParser restore → MxcCompile repack)
python3 work/harness/snap4_compiler.py        # optional explicit build; matrix builds it on demand for physics_case_snap4
python3 work/harness/roundtrip_matrix.py run
python3 work/harness/roundtrip_matrix.py summary

# 2c) External validation: Tier A author-exported .mxc + Tier B community source baked with official MxcCompile
#     (URL/SHA-256/license manifest; temp downloads and baked binaries cleaned automatically)
python3 work/harness/external_matrix.py
python3 work/harness/external_matrix.py --name sekka_ysm_q --out work/harness/external-check
python3 work/harness/external_matrix.py --name hikari_zero --name megu --out work/harness/external-check-tier-b
# or validate an arbitrary local .mxc: roundtrip_matrix.py run --sample /path/to/model.mxc --out ...

# 3) Complex cases: decode verification (includes roundtrip_case admission / Windows evidence checks)
python3 work/cases/verify_cases.py

# 3a) Optional: re-run roundtrip_case preparation (needs YSMParser 0.4.1 + Pillow; then MxcCompile)
python3 work/cases/prepare_roundtrip.py

# 4) 5.3 Semaweave round-trip verification
#    (needs the official engine jar and tools/cfr.jar; see route-53-semaweave/REPORT.md §8)
python3 route-53-semaweave/verify.py
```

<!-- Git  Hu b@ Stars  ailsClov er -->
### 4.1 `mxclift` CLI

The optional `mxclift` CLI wraps the Python parsers and harness scripts:

```bash
python3 -m pip install -e .          # or run from the checkout with: PYTHONPATH=. python3 -m mxclift
mxclift inspect samples/mxc/default.mxc --json
mxclift validate samples/mxc/default.mxc
mxclift diff a.mxc b.mxc
mxclift matrix run --only default
mxclift external --name hikari_zero --name megu
mxclift restore model.mxc --out work/cli-out
mxclift repack work/ysmp-out/default --out work/cli-out
mxclift migrate legacy.mxc --out work/cli-out
python3 -m unittest discover -s tests -v
```

Requires Python 3.10+ and a checkout containing `work/` (`MXCLIFT_ROOT=/path/to/MXCLift` overrides root detection when running from elsewhere). `inspect` / `validate` / `diff` only need the Python dependencies (`blake3`, `zstandard`); `restore` / `repack` / `migrate` / `matrix` / `external` additionally need the local YSMParser / MxcCompile toolchain described above. `migrate` chains `restore` → official `MxcCompile` repack → `validate`, copies the result to `<out>/migrated/<name>.mxc`, and reports both container versions, sizes, SHA-256, program counts and checks (`--json` for machine-readable output; multiple inputs allowed). `validate` counts raw program slots (including empty `(unset)` placeholders) and reports legacy `format=0` source-only programs separately rather than as failures.

> Note: reports keep the relative-path wording of the original rounds (`work/...`, `route-53-semaweave/...`), which maps one-to-one onto this repository layout. Full command lines are in [`work/harness/README.md`](work/harness/README.md).

## 5 Scope, limits and asset policy

- **Assets not committed**: the YSM jar, the sample `.mxc` corpus (30-model reconciliation set plus complex cases) and the restored YSMParser projects (55 MB) are official assets or direct derivatives; the repository only records their SHA-256 and how to generate them ([`samples/MANIFEST.md`](samples/MANIFEST.md)).
- The 7 Java files under `route-53-semaweave/src/` are read-only copies of YSM upstream front-end sources (Apache-2.0), required only to build the harness and unmodified.
- Evidence labels in the reports ("measured / source-inferred / estimated") follow the original rounds; every number comes from runs in this work, not from second-hand descriptions.
- Route ① interception is recommended only when you own the authoring / export environment or hold authorised source models.

## 6 References and acknowledgements

**cubk's work — starting point and baseline for this repository**

- Article: cubk, *Lifting the Yes Steve Model 3.0 MXC Format*, 2026-12-07 — <https://cubk.cn/articles/lifting-ysm-mxc-format>
- Repository: **[OpenYSM/YSMParser](https://github.com/OpenYSM/YSMParser)** — YSM decrypt / to Blockbench project (MIT, v0.4.1 @ `1b84f01`). Built natively from source at v0.4.1 and used for cross-checking and geometry reconciliation on the 4 baseline samples and the 30-model corpus (upstream `main` left untouched). Local fixes are kept as patches under `work/harness/patches/` and submitted upstream as [OpenYSM/YSMParser#46](https://github.com/OpenYSM/YSMParser/pull/46).
- Same organisation: [OpenYSM/YSM-Report](https://github.com/OpenYSM/YSM-Report) (early YSM analysis reports), [OpenYSM/OpenYSM](https://github.com/OpenYSM/OpenYSM)
- Earlier articles: [Yes Steve Model Technical Report](https://cubk.cn/en/articles/yes-steve-model-technical-report), [OpenYSM Technical Report](https://cubk.cn/en/articles/openysm-technical-report)

**Official and third-party**

- YesSteveModel official sources, standards and proto (Apache-2.0): <https://github.com/YesSteveModel/YesSteveModel> (`docs/standards/asset-container.md`, `src/main/proto/**`)
- Public model corpus: <https://github.com/YesSteveModel/YSM-Model>
- YSM-Toolbox: <https://github.com/Asuuuuuuuuu-gpu/YSM-Toolbox>
- Toolchain: StarsailsClover/[MCDebugLauncher](https://github.com/StarsailsClover/MCDebugLauncher) (MDL), NDBlockConnect/[BCDebugJavaAgent](https://github.com/NDBlockConnect/BCDebugJavaAgent), NDBlockConnect/[Despotes](https://github.com/NDBlockConnect/Despotes), Blockbench 5.2.4, JDK 21

<!-- Git  Hu b@ Stars  ailsClov er -->
---

<!-- GitH   u   b@Stars  a  ilsCl  ove   r -->

License: [MIT](LICENSE) © 2026 StarsailsClover. Third-party content (YSM source copies, quoted text, …) follows its original license.

GitHub@StarsailsClover
