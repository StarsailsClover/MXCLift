#!/usr/bin/env python3
"""Independent parser for Yes Steve Model 3.0 .mxc (Asset Container + baked model).

Written against the public spec (docs/standards/asset-container.md) and proto
files in YesSteveModel, without reusing YSM Java code. Used for the 5.3
collaborative reverse-engineering closed loop.

Usage:
    python3 mxc_tool.py <file.mxc> [--json out.json] [--dump-chunks DIR]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

import blake3
import zstandard as zstd

MAGIC = bytes.fromhex("EFBBBF") + b"YSGP2\n\n"
VERIFICATION = "verification"


class MxcError(Exception):
    pass


def shortstr(buf: bytes, off: int) -> tuple[str, int]:
    if off >= len(buf):
        raise MxcError("shortstr length out of range")
    n = buf[off]
    end = off + 1 + n
    if end > len(buf):
        raise MxcError("shortstr payload out of range")
    try:
        s = buf[off + 1 : end].decode("ascii")
    except UnicodeDecodeError as e:
        raise MxcError(f"shortstr is not ASCII: {e}")
    return s, end


def fixedstr(buf: bytes, off: int, n: int) -> str:
    raw = buf[off : off + n]
    if len(raw) != n:
        raise MxcError("fixedstr out of range")
    z = raw.find(b"\x00")
    head, tail = (raw, b"") if z < 0 else (raw[:z], raw[z:])
    if any(tail):
        raise MxcError("non-zero padding after fixed string NUL")
    try:
        return head.decode("ascii")
    except UnicodeDecodeError as e:
        raise MxcError(f"fixedstr is not ASCII: {e}")


# --------------------------------------------------------------------------
# Protobuf wire decoder (schema-free)
# --------------------------------------------------------------------------
def _varint(buf: bytes, off: int) -> tuple[int, int]:
    shift = 0
    val = 0
    while True:
        if off >= len(buf):
            raise MxcError("truncated varint")
        b = buf[off]
        off += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, off
        shift += 7
        if shift > 70:
            raise MxcError("varint too long")


def pb_fields(buf: bytes) -> list[tuple[int, int, object]]:
    """Decode a protobuf message into (field_no, wire_type, value)."""
    out = []
    off = 0
    n = len(buf)
    while off < n:
        key, off = _varint(buf, off)
        field, wire = key >> 3, key & 7
        if field == 0:
            raise MxcError("field number 0")
        if wire == 0:
            v, off = _varint(buf, off)
        elif wire == 1:
            v = struct.unpack_from("<Q", buf, off)[0]
            off += 8
        elif wire == 2:
            ln, off = _varint(buf, off)
            if off + ln > n:
                raise MxcError("length-delimited field out of range")
            v = buf[off : off + ln]
            off += ln
        elif wire == 5:
            v = struct.unpack_from("<I", buf, off)[0]
            off += 4
        else:
            raise MxcError(f"unsupported wire type {wire}")
        out.append((field, wire, v))
    return out


def pb_first(fields, no):
    for f, w, v in fields:
        if f == no:
            return v
    return None


def pb_all(fields, no):
    return [v for f, w, v in fields if f == no]


def pb_text(v) -> str:
    if v is None or isinstance(v, str):
        return v
    return v.decode("utf-8", errors="replace")


def pb_float(v) -> float:
    return struct.unpack("<f", struct.pack("<I", v))[0]


def pb_packed_f32(v: bytes) -> list[float]:
    return list(struct.unpack(f"<{len(v) // 4}f", v))


def pb_packed_varint(v: bytes) -> list[int]:
    out, off = [], 0
    while off < len(v):
        x, off = _varint(v, off)
        out.append(x)
    return out


def pb_map_entry(buf: bytes) -> tuple[str, bytes]:
    """map<string, bytes> entry: 1=key, 2=value."""
    f = pb_fields(buf)
    return pb_text(pb_first(f, 1)) or "", pb_first(f, 2) or b""


# --------------------------------------------------------------------------
# Container
# --------------------------------------------------------------------------
class Chunk:
    __slots__ = ("type", "encoding", "size", "decode_size", "flags", "align_shift", "hash", "offset", "stored", "data")

    def __init__(self, type, encoding, size, decode_size, flags, align_shift, hash_, offset):
        self.type = type
        self.encoding = encoding
        self.size = size
        self.decode_size = decode_size
        self.flags = flags
        self.align_shift = align_shift
        self.hash = hash_
        self.offset = offset
        self.stored = b""
        self.data = b""


def parse_container(raw: bytes) -> dict:
    if len(raw) > 134217728:
        raise MxcError("file larger than 128 MiB limit")
    if not raw.startswith(MAGIC):
        raise MxcError("bad magic")
    nul = raw.find(b"\x00", len(MAGIC))
    if nul < 0:
        raise MxcError("summary not NUL terminated")
    summary_raw = raw[len(MAGIC) : nul]
    if len(summary_raw) > 16384:
        raise MxcError("summary too long")
    summary = summary_raw.decode("utf-8", errors="replace")
    header_off = nul + 1
    if header_off + 2 > len(raw):
        raise MxcError("truncated header")
    header_size = struct.unpack_from("<H", raw, header_off)[0]
    if header_size < 64 or header_off + header_size > len(raw):
        raise MxcError("bad headerSize")
    (header_size, major, minor, patch, qualifier_raw, schema_raw, prop_count, chunk_count,
     prop_size, table_size) = struct.unpack_from("<HBHH13s32shhii", raw, header_off)
    if prop_count < 0 or not (1 <= chunk_count <= 32767) or prop_size < 0 or table_size < 0:
        raise MxcError("bad header counts")
    qualifier = fixedstr(raw, header_off + 7, 13)
    schema = fixedstr(raw, header_off + 20, 32)
    prop_off = header_off + header_size
    table_off = prop_off + prop_size
    chunk_data_off = table_off + table_size
    if chunk_data_off > len(raw):
        raise MxcError("metadata extends beyond file")

    # schema properties
    props = {}
    p = prop_off
    for _ in range(prop_count):
        if p + 2 > table_off:
            raise MxcError("property truncated")
        ptype = struct.unpack_from("<h", raw, p)[0]
        p += 2
        if ptype < 0 or ptype in props:
            raise MxcError(f"bad/duplicate property type {ptype}")
        val, p = shortstr(raw[:table_off], p)
        props[ptype] = val
    if p != table_off:
        raise MxcError("property region not exactly consumed")

    # chunk table
    chunks: list[Chunk] = []
    t = table_off
    for i in range(chunk_count):
        ctype, t = shortstr(raw[:chunk_data_off], t)
        enc, t = shortstr(raw[:chunk_data_off], t)
        if t + 4 + 4 + 4 + 1 + 32 > chunk_data_off:
            raise MxcError("chunk table entry truncated")
        size, decode_size, flags = struct.unpack_from("<iii", raw, t)
        t += 12
        align_shift = raw[t]
        t += 1
        h = raw[t : t + 32]
        t += 32
        if size < 0 or decode_size < 0 or align_shift > 8:
            raise MxcError("bad chunk descriptor")
        chunks.append(Chunk(ctype, enc, size, decode_size, flags, align_shift, h, 0))
    if t != chunk_data_off:
        raise MxcError("chunk table not exactly consumed")

    seen = set()
    for c in chunks:
        if c.type in seen:
            raise MxcError(f"duplicate chunk type {c.type}")
        seen.add(c.type)
    ver = chunks[0]
    if ver.type != VERIFICATION or ver.encoding != "BLAKE3":
        raise MxcError("first chunk is not BLAKE3 verification")
    if ver.size < 34 or ver.decode_size != 0 or ver.flags != 0 or ver.align_shift != 0 or any(ver.hash):
        raise MxcError("bad verification descriptor")

    # verification payload + BLAKE3 over [0, chunkDataOffset)
    if chunk_data_off + ver.size > len(raw):
        raise MxcError("verification payload truncated")
    ver.offset = chunk_data_off
    ver.stored = raw[chunk_data_off : chunk_data_off + ver.size]
    ver.data = ver.stored
    vhash, sign_len = struct.unpack_from("<32sH", ver.stored, 0)
    if ver.size != 34 + sign_len:
        raise MxcError("verification payload length mismatch")
    prefix_digest = blake3.blake3(raw[:chunk_data_off]).digest()
    if prefix_digest != vhash:
        raise MxcError("verification digest mismatch (metadata tampered)")
    container_id = vhash.hex()

    # ordinary chunks, in chunk-table order
    dctx = zstd.ZstdDecompressor()
    cursor = chunk_data_off + ver.size
    for c in chunks[1:]:
        align = 1 << c.align_shift
        pad = (-cursor) % align
        if cursor + pad > len(raw) or any(raw[cursor : cursor + pad]):
            raise MxcError(f"chunk {c.type}: non-zero or truncated padding")
        c.offset = cursor + pad
        if c.offset + c.size > len(raw):
            raise MxcError(f"chunk {c.type}: payload out of range")
        c.stored = raw[c.offset : c.offset + c.size]
        cursor = c.offset + c.size
        if c.encoding == "zstd":
            try:
                dobj = dctx.decompressobj()
                logical = dobj.decompress(c.stored)
                if not dobj.eof:
                    raise MxcError("zstd stream not terminated")
            except zstd.ZstdError as e:
                raise MxcError(f"chunk {c.type}: zstd error: {e}")
            if len(logical) != c.decode_size:
                raise MxcError(f"chunk {c.type}: decodeSize {len(logical)} != {c.decode_size}")
            c.data = logical
        else:
            c.data = c.stored
        if blake3.blake3(c.data).digest() != c.hash:
            raise MxcError(f"chunk {c.type}: hash mismatch")
    if cursor != len(raw):
        raise MxcError(f"trailing data after last chunk: {len(raw) - cursor} bytes")

    return {
        "summary": summary,
        "header": {
            "headerSize": header_size,
            "version": f"{major}.{minor}.{patch}" + (f"-{qualifier}" if qualifier else ""),
            "qualifier": qualifier,
            "schema": schema,
            "schemaPropertyCount": prop_count,
            "chunkCount": chunk_count,
            "propertyDataSize": prop_size,
            "chunkTableSize": table_size,
            "chunkDataOffset": chunk_data_off,
        },
        "properties": {str(k): v for k, v in props.items()},
        "verification": {
            "encoding": ver.encoding,
            "containerId": container_id,
            "signLength": sign_len,
            "ok": True,
        },
        "chunks": chunks,
        "size": len(raw),
    }


def find_chunk(container: dict, name: str) -> Chunk:
    for c in container["chunks"]:
        if c.type == name:
            return c
    raise KeyError(name)


# --------------------------------------------------------------------------
# Manifest / ModelData (schema-aware helpers)
# --------------------------------------------------------------------------
KIND = {0: "unspecified", 1: "player", 3: "projectile", 4: "vehicle"}


def parse_manifest(blob: bytes) -> dict:
    f = pb_fields(blob)
    out = {"render_targets": [], "common": {}, "info": {}}
    for rt_bytes in pb_all(f, 1):
        rf = pb_fields(rt_bytes)
        rt = {
            "target_id": pb_text(pb_first(rf, 1)),
            "kind": KIND.get(pb_first(rf, 2), str(pb_first(rf, 2))),
            "match": [pb_text(x) for x in pb_all(rf, 3)],
            "blob_id": pb_first(rf, 4),
            "textures": [pb_text(pb_map_entry(x)[0]) for x in pb_all(rf, 5)],
            "stats": None,
            "roaming_fields": [pb_text(x) for x in pb_all(rf, 8)],
        }
        st = pb_first(rf, 7)
        if st is not None:
            sf = pb_fields(st)
            rt["stats"] = {"bones": pb_first(sf, 1), "cubes": pb_first(sf, 2), "faces": pb_first(sf, 3)}
        out["render_targets"].append(rt)
    common = pb_first(f, 2)
    if common is not None:
        cf = pb_fields(common)
        out["common"] = {
            "sounds": len(pb_all(cf, 1)),
            "strings_blob_id": pb_first(cf, 2),
        }
    info = pb_first(f, 3)
    if info is not None:
        inf = pb_fields(info)
        meta = pb_first(inf, 4)
        if meta is not None:
            mf = pb_fields(meta)
            out["info"]["metadata"] = {"name": pb_text(pb_first(mf, 1)), "tip": pb_text(pb_first(mf, 2))}
        props = pb_first(inf, 2)
        if props is not None:
            out["info"]["properties"] = [pb_text(x) for x in pb_all(pb_fields(props), 1)]
        out["info"]["thumbnail_source"] = pb_first(inf, 6)
    return out


def parse_program(blob: bytes) -> dict:
    """common.Program: 1=format(uint32), 2=bytecode(bytes), 3=source(string)."""
    f = pb_fields(blob)
    fmt = pb_first(f, 1) or 0
    bc = pb_first(f, 2)
    src = pb_first(f, 3)
    return {"format": fmt, "bytecode": bc, "source": pb_text(src) if src is not None else None}


def parse_expression_value(blob: bytes) -> dict:
    """ExpressionValue: oneof { float num = 1; Program program = 2; }"""
    f = pb_fields(blob)
    num = pb_first(f, 1)
    prog = pb_first(f, 2)
    if prog is not None:
        return {"program": parse_program(prog)}
    return {"num": pb_float(num) if num is not None else None}


def parse_bone_animations(blob: bytes) -> dict:
    f = pb_fields(blob)
    out = {"bone_name": pb_text(pb_first(f, 1)) or ""}
    for name, no in (("rotation", 2), ("position", 3), ("scale", 4)):
        frames = []
        for kf in pb_all(f, no):
            k = pb_fields(kf)
            frames.append({
                "start_tick": pb_float(pb_first(k, 1) or 0),
                "easing_type": pb_first(k, 2) or 0,
                "pre": [parse_expression_value(x) for x in pb_all(k, 3)],
                "post": [parse_expression_value(x) for x in pb_all(k, 4)],
            })
        out[name] = frames
    return out


def parse_animation(blob: bytes) -> dict:
    f = pb_fields(blob)
    out = {"name": pb_text(pb_first(f, 1)) or "", "length": pb_float(pb_first(f, 2) or 0)}
    out["loop"] = pb_first(f, 3)
    bw = pb_first(f, 4)
    out["blend_weight"] = parse_expression_value(bw) if bw is not None else None
    out["bones"] = [parse_bone_animations(x) for x in pb_all(f, 5)]
    out["instruction_keyframes"] = []
    for kf in pb_all(f, 6):
        k = pb_fields(kf)
        out["instruction_keyframes"].append({
            "start_tick": pb_float(pb_first(k, 2) or 0),
            "programs": [parse_program(x) for x in pb_all(k, 1)],
        })
    out["sound_keyframes"] = len(pb_all(f, 7))
    return out


def parse_animation_file(blob: bytes) -> dict:
    return {"animations": [parse_animation(x) for x in pb_all(pb_fields(blob), 1)]}


def parse_controller_file(blob: bytes) -> dict:
    out = []
    for c in pb_all(pb_fields(blob), 1):
        cf = pb_fields(c)
        ctrl = {"name": pb_text(pb_first(cf, 1)) or "", "default_state": pb_text(pb_first(cf, 2)), "states": []}
        for st in pb_all(cf, 3):
            sf = pb_fields(st)
            state = {"name": pb_text(pb_first(sf, 1)) or "", "animations": [], "transitions": [],
                     "on_entry": [parse_program(x) for x in pb_all(sf, 4)],
                     "on_exit": [parse_program(x) for x in pb_all(sf, 5)]}
            for a in pb_all(sf, 2):
                af = pb_fields(a)
                state["animations"].append({"name": pb_text(pb_first(af, 1)) or "",
                                            "condition": parse_program(pb_first(af, 2) or b"")})
            for tr in pb_all(sf, 3):
                tf = pb_fields(tr)
                state["transitions"].append({"dst": pb_text(pb_first(tf, 1)) or "",
                                             "condition": parse_program(pb_first(tf, 2) or b"")})
            ctrl["states"].append(state)
        out.append(ctrl)
    return {"controllers": out}


def parse_user_function(blob: bytes) -> dict:
    f = pb_fields(blob)
    return {"name": pb_text(pb_first(f, 1)) or "", "body": parse_program(pb_first(f, 2) or b"")}


def parse_string_data(blob: bytes) -> dict:
    return {"user_functions": [parse_user_function(x) for x in pb_all(pb_fields(blob), 1)]}


PHYSICS_QUANTITIES = {
    0: "QUANTITY_UNSPECIFIED", 1: "ACTIVE", 2: "GRAVITY", 3: "GRAVITY_SCALE", 4: "GRAVITY_FALLOFF",
    5: "LINEAR_DAMPING", 6: "ANGULAR_DAMPING", 7: "IMMOBILE", 8: "FRICTION", 9: "RESTITUTION",
    10: "TARGET_POSE", 11: "CONE_HALF_ANGLE", 12: "LINEAR_FREQUENCY_HZ", 13: "ANGULAR_FREQUENCY_HZ",
    14: "LINEAR_DAMPING_RATIO", 15: "ANGULAR_DAMPING_RATIO", 16: "LINEAR_STIFFNESS", 17: "ANGULAR_STIFFNESS",
    18: "LINEAR_SPRING_DAMPING", 19: "ANGULAR_SPRING_DAMPING", 20: "MIN_DISTANCE", 21: "MAX_DISTANCE",
    22: "FREQUENCY_HZ", 23: "DAMPING_RATIO", 24: "STIFFNESS", 25: "DAMPING", 26: "CHAIN_PULL",
    27: "CHAIN_SPRING", 28: "STRETCH", 29: "COMPRESS", 30: "LINK_PULL", 31: "LINK_SPRING",
    32: "RADIUS", 33: "HALF_HEIGHT", 34: "HALF_EXTENTS", 35: "LOCAL_POSITION", 36: "MASS",
    37: "TWIST_MIN", 38: "TWIST_MAX", 39: "SWING_Y_MIN", 40: "SWING_Y_MAX", 41: "SWING_Z_MIN",
    42: "SWING_Z_MAX", 43: "CHAIN_RADIUS",
}
PHYSICS_MODES = {0: "MODE_0_BONE", 1: "MODE_1_PHYSICS", 2: "MODE_2_PHYSICS_BONE"}
PHYSICS_OBJECTS = {0: "OBJECT_UNSPECIFIED", 1: "MODEL", 2: "BODY", 3: "JOINT", 4: "DISTANCE"}


def _vec3(blob):
    if blob is None:
        return None
    vf = pb_fields(blob)
    return [pb_float(pb_first(vf, i)) if pb_first(vf, i) is not None else None for i in (1, 2, 3)]


def _opt_float(fields, no):
    v = pb_first(fields, no)
    return pb_float(v) if v is not None else None


def parse_physics(blob: bytes) -> dict:
    """PhysicsModel: 1 gravity, 2 rigid_bodies, 3 joints, 4 distance_joints, 5 sources."""
    f = pb_fields(blob)
    out = {"gravity": _vec3(pb_first(f, 1)), "rigid_bodies": [], "joints": [], "distance_joints": [],
           "sources": []}
    for b in pb_all(f, 2):
        bf = pb_fields(b)
        shape = None
        for no, name in ((4, "none"), (5, "sphere"), (6, "box"), (7, "capsule")):
            if pb_first(bf, no) is not None:
                shape = name
                break
        mode = pb_first(bf, 2) or 0
        out["rigid_bodies"].append({
            "name": pb_text(pb_first(bf, 1)), "mode": mode, "mode_name": PHYSICS_MODES.get(mode, str(mode)),
            "bone": pb_text(pb_first(bf, 3)), "shape": shape, "local_position": _vec3(pb_first(bf, 8)),
            "collision_group": pb_first(bf, 10), "mass": _opt_float(bf, 12),
            "linear_damping": _opt_float(bf, 13), "angular_damping": _opt_float(bf, 14),
            "friction": _opt_float(bf, 16), "gravity_scale": _opt_float(bf, 17),
        })
    for no, key in ((3, "joints"), (4, "distance_joints")):
        for j in pb_all(f, no):
            jf = pb_fields(j)
            out[key].append({"name": pb_text(pb_first(jf, 1)), "body_a": pb_first(jf, 2),
                             "body_b": pb_first(jf, 3)})
    for s in pb_all(f, 5):
        sf = pb_fields(s)
        prog = pb_first(sf, 1)
        qty = pb_first(sf, 2) or 0
        targets = []
        for t in pb_all(sf, 3):
            tf = pb_fields(t)
            kind = pb_first(tf, 1) or 0
            targets.append({
                "kind": kind, "kind_name": PHYSICS_OBJECTS.get(kind, str(kind)),
                "index": pb_first(tf, 2), "field": pb_first(tf, 3), "axis": pb_first(tf, 4),
                "base": _opt_float(tf, 5),
            })
        out["sources"].append({
            "quantity": qty, "quantity_name": PHYSICS_QUANTITIES.get(qty, str(qty)),
            "targets": targets, "program": parse_program(prog) if prog is not None else None,
        })
    return out


def parse_model_data(blob: bytes) -> dict:
    """ModelData: 1 geo_models, 2 animation_files, 3 animation_controllers, 4 physics."""
    out = {"geo_models": {}, "animation_files": {}, "animation_controllers": {}, "physics": {}}
    for k, v in map(pb_map_entry, pb_all(pb_fields(blob), 1)):
        gf = pb_fields(v)
        prop = pb_first(gf, 2)
        gprop = None
        if prop is not None:
            pf = pb_fields(prop)
            gprop = {"texture_width": pb_float(pb_first(pf, 2) or 0), "texture_height": pb_float(pb_first(pf, 1) or 0)}
        out["geo_models"][k] = {
            "bones": len(pb_all(gf, 1)),
            "raw_bones": pb_all(gf, 1),
            "properties": gprop,
            "cubes_bytes": len(pb_first(gf, 3) or b""),
        }
        out["geo_models"][k]["_cubes_blob"] = pb_first(gf, 3) or b""
    for k, v in map(pb_map_entry, pb_all(pb_fields(blob), 2)):
        out["animation_files"][k] = parse_animation_file(v)
    for k, v in map(pb_map_entry, pb_all(pb_fields(blob), 3)):
        out["animation_controllers"][k] = parse_controller_file(v)
    for k, v in map(pb_map_entry, pb_all(pb_fields(blob), 4)):
        out["physics"][k] = parse_physics(v)
    # JSON-safety: replace raw bytecode bytes with a length marker when the caller dumps to JSON
    return out


def strip_model_data_for_json(md: dict) -> dict:
    """Return a JSON-serialisable copy of ModelData without raw bone/cube/program byte arrays."""
    geo = {}
    for k, v in md.get("geo_models", {}).items():
        geo[k] = {kk: vv for kk, vv in v.items() if kk not in ("raw_bones", "_cubes_blob")}
    return {"geo_models": geo, "animation_files": md.get("animation_files", {}),
            "animation_controllers": md.get("animation_controllers", {}),
            "physics": {k: _strip_programs(v) for k, v in md.get("physics", {}).items()}}


def _strip_programs(obj):
    """Recursively replace Program.bytecode bytes with its length (JSON-safe)."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k == "bytecode" and isinstance(v, (bytes, bytearray)):
                out[k] = f"<{len(v)} bytes>"
            else:
                out[k] = _strip_programs(v)
        return out
    if isinstance(obj, list):
        return [_strip_programs(x) for x in obj]
    return obj


def parse_bones(raw_bones: list[bytes]) -> list[dict]:
    bones = []
    for b in raw_bones:
        f = pb_fields(b)
        piv = pb_first(f, 3)
        rot = pb_first(f, 4)
        bones.append({
            "name": pb_text(pb_first(f, 1)),
            "parent": pb_text(pb_first(f, 2)),
            "pivot": pb_packed_f32(piv) if piv else None,
            "rotate": pb_packed_f32(rot) if rot else None,
            "debug": pb_first(f, 5),
            "cubeCount": pb_first(f, 6),
        })
    return bones


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--json")
    ap.add_argument("--dump-chunks")
    args = ap.parse_args()
    raw = Path(args.file).read_bytes()
    c = parse_container(raw)
    print(f"file: {args.file}")
    print(f"size: {c['size']}")
    print(f"summary: {c['summary']!r}")
    print(f"header: {c['header']}")
    print(f"properties: {c['properties']}")
    print(f"verification: {c['verification']}")
    print("chunks:")
    for ch in c["chunks"]:
        print(f"  {ch.type:28s} enc={ch.encoding or '-':6s} size={ch.size:8d} decode={ch.decode_size:8d} flags={ch.flags:2d} align={ch.align_shift} off={ch.offset}")
    manifest = parse_manifest(find_chunk(c, "manifest").data)
    print("manifest:", json.dumps(manifest, ensure_ascii=False))
    if args.dump_chunks:
        d = Path(args.dump_chunks)
        d.mkdir(parents=True, exist_ok=True)
        for ch in c["chunks"]:
            (d / f"{ch.type}.bin").write_bytes(ch.data)
    if args.json:
        Path(args.json).write_text(json.dumps({
            "container": {k: v for k, v in c.items() if k != "chunks"},
            "chunks": [{"type": ch.type, "encoding": ch.encoding, "size": ch.size, "decodeSize": ch.decode_size,
                        "flags": ch.flags, "alignShift": ch.align_shift, "offset": ch.offset, "hash": ch.hash.hex()}
                       for ch in c["chunks"]],
            "manifest": manifest,
        }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except MxcError as e:
        print(f"MXC-ERROR: {e}", file=sys.stderr)
        sys.exit(2)