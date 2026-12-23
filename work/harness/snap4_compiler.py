#!/usr/bin/env python3
"""Build the reproducible snap4 raw-model compiler subset used by physics_case_snap4.

The public 3.0-snapshot1 / snap2 jar does not serialize Player ModelData.physics.
The local `dev/1.20` snap4 tree does, but a full Gradle build is blocked by upstream
Maven 503s. This script reproduces the proven hand-built subset:

  1. protoc 3.21.12 + quickbuf plugin -> generated protobuf Java classes
  2. relocate us.hebi.quickbuf -> com.elfmcys.quickbuf
  3. compile the raw format/expression subset against the snap2 jar's base classes
  4. compile work/driver/src/MxcCompile.java against that subset

Build output lives in work/snap4-build (gitignored); nothing binary is committed.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "work"
BUILD = WORK / "snap4-build"
SNAP4_SRC = ROOT / "recon/ysm-src"
JDK_JAVA = ROOT / "tools/jdk-21.0.13.1+2/bin/java"
JDK_JAVAC = ROOT / "tools/jdk-21.0.13.1+2/bin/javac"
YSM_JAR = ROOT / "samples/ysm-3.0-snap2-forge+mc1.20.1.jar"
LIBS = WORK / "libs"
PROTO_DIR = SNAP4_SRC / "src/main/proto"
PLUGIN_JAR = SNAP4_SRC / "libs/protoc-gen-quickbuf-1.4.1-ysm-shaded.jar"
PROTOC_URL = "https://repo1.maven.org/maven2/com/google/protobuf/protoc/3.21.12/protoc-3.21.12-linux-x86_64.exe"
MARKER = BUILD / "ready.json"

SUBSET_DIRS = (
    "com/elfmcys/ysm/format/parser",
    "com/elfmcys/ysm/format/schema",
    "com/elfmcys/ysm/format/vfs",
    "com/elfmcys/ysm/expression/frontend",
    "com/elfmcys/ysm/expression/inventory",
)
SUBSET_FILES = (
    "com/elfmcys/ysm/expression/EncodedProgramMapper.java",
    "com/elfmcys/ysm/util/ProtoUtil.java",
)

IMOD_FILE_INFO_STUB = """package net.minecraftforge.forgespi.language;
import java.util.Optional;
public interface IModFileInfo {
    Optional<String> getCodeSigningFingerprint();
}
"""
MOD_FILE_INFO_STUB = """package net.minecraftforge.fml.loading.moddiscovery;
import java.util.Optional;
import net.minecraftforge.forgespi.language.IModFileInfo;
public class ModFileInfo implements IModFileInfo {
    @Override public Optional<String> getCodeSigningFingerprint() { return Optional.empty(); }
}
"""
IMOD_INFO_STUB = """package net.minecraftforge.forgespi.language;
public interface IModInfo {
    IModFileInfo getOwningFile();
    String getDisplayName();
    String getModId();
    Object getVersion();
}
"""


def _classpath(parts) -> str:
    return os.pathsep.join(str(p) for p in parts)


def _libs() -> list[str]:
    return sorted(str(p) for p in LIBS.glob("*.jar"))


def _run(cmd: list[str], *, timeout: int = 300) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(
            "command failed (%d): %s\n%s\n%s"
            % (proc.returncode, " ".join(cmd[:6]), proc.stdout[-2000:], proc.stderr[-4000:])
        )


def _artifacts() -> dict[str, Path]:
    return {
        "build_dir": BUILD,
        "driver": BUILD / "driver",
        "all": BUILD / "all",
        "classes_r": BUILD / "classes_r",
        "protoc": BUILD / "tools/protoc",
    }


def _artifacts_ready() -> bool:
    a = _artifacts()
    return all(
        p.exists()
        for p in (
            a["protoc"],
            a["driver"] / "MxcCompile.class",
            a["all"] / "com/elfmcys/ysm/format/parser/PhysicsRawParser.class",
            a["classes_r"] / "com/elfmcys/ysm/proto/mixel/asset/model/data/PhysicsModelProto.class",
        )
    )


def _is_ready() -> bool:
    return MARKER.exists() and _artifacts_ready()


def _download_protoc(target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(PROTOC_URL, headers={"User-Agent": "MXCLift-snap4-builder/1"})
    with urllib.request.urlopen(req, timeout=120) as response, target.open("wb") as out:
        shutil.copyfileobj(response, out)
    target.chmod(0o755)


def build(*, force: bool = False, verbose: bool = False) -> dict[str, Path]:
    if not force and _is_ready():
        return _artifacts()
    if force and BUILD.exists():
        shutil.rmtree(BUILD)

    t0 = time.time()
    art = _artifacts()
    tools = BUILD / "tools"
    gen = BUILD / "gen"
    src = BUILD / "src"
    stubsrc = BUILD / "stubsrc"
    for d in (tools, gen, src, stubsrc, art["classes_r"], art["all"], art["driver"]):
        d.mkdir(parents=True, exist_ok=True)

    if verbose:
        print("[snap4] downloading protoc 3.21.12 ...")
    if not art["protoc"].exists() or art["protoc"].stat().st_size < 1_000_000:
        _download_protoc(art["protoc"])

    plugin = tools / "protoc-gen-quickbuf"
    plugin.write_text(
        "#!/bin/sh\n"
        f'exec "{JDK_JAVA}" -cp "{PLUGIN_JAR}" us.hebi.quickbuf.generator.QuickbufPlugin "$@"\n',
        encoding="utf-8",
    )
    plugin.chmod(0o755)

    protos = sorted(PROTO_DIR.rglob("*.proto"))
    if verbose:
        print(f"[snap4] generating protobuf Java ({len(protos)} proto files) ...")
    for old in gen.rglob("*.java"):
        old.unlink()
    _run(
        [
            str(art["protoc"]),
            f"-I{PROTO_DIR}",
            f"--plugin=protoc-gen-quickbuf={plugin}",
            f"--quickbuf_out={gen}",
            "--quickbuf_opt=replace_package=ysm=com.elfmcys.ysm.proto,"
            "replace_package=^mixel=com.elfmcys.ysm.proto.mixel,indent=4",
        ]
        + [str(p) for p in protos]
    )
    generated = sorted(gen.rglob("*.java"))
    if not generated:
        raise RuntimeError("protoc produced no Java sources")

    for p in generated:
        text = p.read_text(encoding="utf-8").replace("us.hebi.quickbuf", "com.elfmcys.quickbuf")
        p.write_text(text, encoding="utf-8")

    if verbose:
        print("[snap4] copying and relocating snap4 raw compiler subset ...")
    base = SNAP4_SRC / "src/main/java"
    subset_files: list[Path] = []
    for rel_dir in SUBSET_DIRS:
        subset_files.extend((base / rel_dir).rglob("*.java"))
    subset_files.extend(base / rel for rel in SUBSET_FILES)

    for p in subset_files:
        text = p.read_text(encoding="utf-8")
        text = text.replace("dev.semaweave", "com.elfmcys.ysm.internal.expression.semaweave")
        text = text.replace("us.hebi.quickbuf", "com.elfmcys.quickbuf")
        dst = src / p.relative_to(base)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text, encoding="utf-8")

    asset_writer = src / "com/elfmcys/ysm/format/schema/file/AssetFileWriter.java"
    text = asset_writer.read_text(encoding="utf-8")
    old = "new BlobEntry(0, image.format().name(), packImageSize(image), image.data()))"
    new = "new BlobEntry(0, image.format().name(), packImageSize(image), (NativeBuffer) image.data()))"
    if old not in text:
        raise RuntimeError("AssetFileWriter shim anchor not found")
    asset_writer.write_text(text.replace(old, new), encoding="utf-8")

    forge_stubs = {
        "net/minecraftforge/forgespi/language/IModFileInfo.java": IMOD_FILE_INFO_STUB,
        "net/minecraftforge/fml/loading/moddiscovery/ModFileInfo.java": MOD_FILE_INFO_STUB,
        "net/minecraftforge/forgespi/language/IModInfo.java": IMOD_INFO_STUB,
    }
    for rel, content in forge_stubs.items():
        dst = stubsrc / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(content, encoding="utf-8")
    string_util_dst = stubsrc / "net/minecraft/util/StringUtil.java"
    string_util_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(
        WORK / "driver/src/net/minecraft/util/StringUtil.java",
        string_util_dst,
    )

    base_cp = _classpath([YSM_JAR] + _libs())
    if verbose:
        print(f"[snap4] javac protobuf classes ({len(generated)} files) ...")
    gen_arg = BUILD / "gen_sources.txt"
    gen_arg.write_text("\n".join(str(p) for p in generated) + "\n", encoding="utf-8")
    _run(
        [
            str(JDK_JAVAC), "--release", "17", "-proc:none", "-encoding", "UTF-8",
            "-cp", base_cp, "-d", str(art["classes_r"]), f"@{gen_arg}",
        ]
    )

    if verbose:
        print("[snap4] javac raw compiler subset + stubs ...")
    all_sources = sorted(src.rglob("*.java")) + sorted(stubsrc.rglob("*.java"))
    all_arg = BUILD / "all_sources.txt"
    all_arg.write_text("\n".join(str(p) for p in all_sources) + "\n", encoding="utf-8")
    subset_cp = _classpath([art["classes_r"], YSM_JAR] + _libs())
    _run(
        [
            str(JDK_JAVAC), "--release", "17", "-proc:none", "-encoding", "UTF-8",
            "-cp", subset_cp, "-d", str(art["all"]), f"@{all_arg}",
        ]
    )

    if verbose:
        print("[snap4] javac MxcCompile driver ...")
    driver_cp = _classpath([art["all"], art["classes_r"], YSM_JAR] + _libs())
    _run(
        [
            str(JDK_JAVAC), "--release", "17", "-proc:none", "-encoding", "UTF-8",
            "-cp", driver_cp, "-d", str(art["driver"]), str(WORK / "driver/src/MxcCompile.java"),
        ]
    )

    if not _artifacts_ready():
        raise RuntimeError("snap4 compiler build finished but expected classes are missing")
    MARKER.write_text(
        json.dumps(
            {
                "built_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                "elapsed_s": round(time.time() - t0, 2),
                "protoc": "3.21.12",
                "quickbuf": "1.4.1-ysm",
                "snap4_head": subprocess.run(
                    ["git", "-C", str(SNAP4_SRC), "rev-parse", "--short", "HEAD"],
                    capture_output=True, text=True,
                ).stdout.strip(),
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    if verbose:
        print(f"[snap4] ready in {time.time() - t0:.1f}s -> {BUILD}")
    return _artifacts()


def ensure_built(*, verbose: bool = False) -> dict[str, Path]:
    return build(force=False, verbose=verbose)


def classpath_entries() -> list[Path]:
    art = ensure_built()
    return [art["driver"], art["all"], art["classes_r"]]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="rebuild from scratch")
    args = parser.parse_args()
    build(force=args.force, verbose=True)


if __name__ == "__main__":
    main()