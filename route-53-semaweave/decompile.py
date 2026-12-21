#!/usr/bin/env python3
"""
Independent Semaweave PortableProgram V1 decoder / Molang decompiler.

Wire format is taken from the official engine codec (dev.semaweave.program.
PortableProgramV1Codec / PortableProgramStream), verified against the bundled
semaweave-engine-0.1.0-SNAPSHOT.jar, not from third-party writeups.

Usage:
    python3 decompile.py decode results.json decompiled.json
        reads harness results.json, decodes every payload, writes per-case
        S-expression + Molang text to decompiled.json.
    python3 decompile.py hex <hex>
        decode a single payload hex string and print tree + Molang.
"""

from __future__ import annotations

import json
import struct
import sys
from dataclasses import dataclass, field
from typing import List, Optional


# ---------------------------------------------------------------------------
# Opcode / operator tables (official numeric ids, verified from engine jar)
# ---------------------------------------------------------------------------

OP_F32 = 1
OP_BOOL = 2
OP_STRING = 3
OP_UNSET = 4
OP_SYMBOL = 5
OP_MEMBER = 6
OP_INDEX = 7
OP_UNARY = 8
OP_BINARY = 9
OP_MATH = 18
OP_COALESCE = 10
OP_CONDITIONAL = 11
OP_ASSIGNMENT = 12
OP_BLOCK = 13
OP_CONTROL = 14
OP_LOOP = 15
OP_FOREACH = 16
OP_WITH_CONTEXT = 17

OP_NAMES = {
    OP_F32: "F32",
    OP_BOOL: "Bool",
    OP_STRING: "String",
    OP_UNSET: "Unset",
    OP_SYMBOL: "Symbol",
    OP_MEMBER: "Member",
    OP_INDEX: "Index",
    OP_UNARY: "Unary",
    OP_BINARY: "Binary",
    OP_MATH: "Math",
    OP_COALESCE: "Coalesce",
    OP_CONDITIONAL: "Conditional",
    OP_ASSIGNMENT: "Assignment",
    OP_BLOCK: "Block",
    OP_CONTROL: "Control",
    OP_LOOP: "Loop",
    OP_FOREACH: "ForEach",
    OP_WITH_CONTEXT: "WithContext",
}

BINARY_OPS = {
    1: ("&&", 6),
    2: ("||", 5),
    3: ("<", 8),
    4: ("<=", 8),
    5: (">", 8),
    6: (">=", 8),
    7: ("==", 7),
    8: ("!=", 7),
    9: ("+", 9),
    10: ("-", 9),
    11: ("*", 10),
    12: ("/", 10),
}

UNARY_OPS = {1: "!", 2: "-", 3: "+"}

MATH_OPS = {
    1: ("math.abs", 1),
    2: ("math.clamp", 3),
    3: ("math.cos", 1),
    4: ("math.exp", 1),
    5: ("math.floor", 1),
    6: ("math.lerp", 3),
    7: ("math.max", 2),
    8: ("math.wrap_degrees", 1),
    9: ("math.min", 2),
    10: ("math.mod", 2),
    11: ("math.pow", 2),
    12: ("math.round", 1),
    13: ("math.sin", 1),
    14: ("math.sqrt", 1),
}

CONTROL_OPS = {1: "return", 2: "break", 3: "continue"}

DOMAIN_NAMES = {1: "INSTANCE", 2: "LOCAL", 3: "EXTERNAL", 4: "USER_FUNCTION"}

# Precedence (article ordering, confirmed against MolangSourceParser operator table):
# 13 primary, 12 arrow, 11 unary, 10 mul/div, 9 add/sub, 8 comparison,
# 7 equality, 6 and, 5 or, 4 conditional, 2 coalesce, 1 assignment.
PREC_PRIMARY = 13
PREC_ARROW = 12
PREC_UNARY = 11
PREC_COND = 4
PREC_COALESCE = 2
PREC_ASSIGN = 1


# ---------------------------------------------------------------------------
# Reader
# ---------------------------------------------------------------------------


class DecodeError(Exception):
    pass


@dataclass
class Node:
    kind: int
    op: Optional[int] = None
    domain: Optional[int] = None
    name: Optional[str] = None
    invoke: bool = False
    bits: int = 0
    text: str = ""
    member: str = ""
    children: List["Node"] = field(default_factory=list)

    def kind_name(self) -> str:
        return OP_NAMES.get(self.kind, f"Unknown({self.kind})")


class Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def remaining(self) -> int:
        return len(self.data) - self.pos

    def byte(self) -> int:
        if self.pos >= len(self.data):
            raise DecodeError("truncated payload")
        v = self.data[self.pos]
        self.pos += 1
        return v

    def uvarint(self) -> int:
        value = 0
        for i in range(5):
            current = self.byte()
            value |= (current & 0x7F) << (i * 7)
            if not (current & 0x80):
                if i > 0 and value < (1 << (i * 7)):
                    raise DecodeError("non-minimal uvarint")
                return value
        raise DecodeError("uvarint overflow")

    def le_int32(self) -> int:
        b = [self.byte() for _ in range(4)]
        return b[0] | b[1] << 8 | b[2] << 16 | b[3] << 24

    def text(self) -> str:
        length = self.uvarint()
        if length > self.remaining():
            raise DecodeError("truncated string")
        raw = self.data[self.pos : self.pos + length]
        self.pos += length
        return raw.decode("utf-8")

    def symbol_ref(self) -> tuple[int, str]:
        domain = self.byte()
        if domain not in DOMAIN_NAMES:
            raise DecodeError(f"unknown domain {domain}")
        return domain, self.text()


def decode_node(r: Reader, depth: int = 0) -> Node:
    if depth > 2048:
        raise DecodeError("nesting too deep")
    tag = r.byte()
    node = Node(kind=tag)

    if tag == OP_F32:
        node.bits = r.le_int32()
    elif tag == OP_BOOL:
        node.bits = r.byte()
    elif tag == OP_STRING:
        node.text = r.text()
    elif tag == OP_UNSET:
        pass
    elif tag == OP_SYMBOL:
        node.domain, node.name = r.symbol_ref()
        form = r.byte()
        if form == 1:
            node.invoke = True
            argc = r.uvarint()
            node.children = [decode_node(r, depth + 1) for _ in range(argc)]
        elif form == 0:
            node.invoke = False
        else:
            raise DecodeError(f"unknown access form {form}")
    elif tag == OP_MEMBER:
        node.children = [decode_node(r, depth + 1)]
        node.member = r.text()
    elif tag == OP_INDEX:
        node.children = [decode_node(r, depth + 1), decode_node(r, depth + 1)]
    elif tag == OP_UNARY:
        node.op = r.byte()
        node.children = [decode_node(r, depth + 1)]
    elif tag == OP_BINARY:
        node.op = r.byte()
        node.children = [decode_node(r, depth + 1), decode_node(r, depth + 1)]
    elif tag == OP_MATH:
        node.op = r.byte()
        argc = r.uvarint()
        node.children = [decode_node(r, depth + 1) for _ in range(argc)]
    elif tag == OP_COALESCE:
        node.children = [decode_node(r, depth + 1), decode_node(r, depth + 1)]
    elif tag == OP_CONDITIONAL:
        node.children = [decode_node(r, depth + 1), decode_node(r, depth + 1), decode_node(r, depth + 1)]
    elif tag == OP_ASSIGNMENT:
        node.children = [decode_node(r, depth + 1), decode_node(r, depth + 1)]
    elif tag == OP_BLOCK:
        count = r.uvarint()
        node.children = [decode_node(r, depth + 1) for _ in range(count)]
    elif tag == OP_CONTROL:
        node.op = r.byte()
        if node.op == 1 and r.byte() != 0:
            node.children = [decode_node(r, depth + 1)]
    elif tag == OP_LOOP:
        node.children = [decode_node(r, depth + 1), decode_node(r, depth + 1)]
    elif tag == OP_FOREACH:
        node.domain, node.name = r.symbol_ref()
        node.children = [decode_node(r, depth + 1), decode_node(r, depth + 1)]
    elif tag == OP_WITH_CONTEXT:
        node.children = [decode_node(r, depth + 1), decode_node(r, depth + 1)]
    else:
        raise DecodeError(f"unknown opcode 0x{tag:02x}")
    return node


def decode_program(payload: bytes) -> List[Node]:
    r = Reader(payload)
    roots = r.uvarint()
    if roots == 0:
        raise DecodeError("program has no roots")
    nodes = [decode_node(r) for _ in range(roots)]
    if r.remaining() != 0:
        raise DecodeError(f"trailing bytes ({r.remaining()})")
    return nodes


# ---------------------------------------------------------------------------
# Name restoration
# ---------------------------------------------------------------------------

ROAMING_PREFIX = "__ysm_roaming_"
USER_FN_PREFIX = "ysm.user-function:"
BORROWED_FN_PREFIX = "ysm.borrowed-user-function:"


def restore_symbol(domain: int, name: str) -> str:
    if domain == 1:  # INSTANCE
        if name.startswith(ROAMING_PREFIX):
            return "v.roaming." + name[len(ROAMING_PREFIX) :]
        return "v." + name
    if domain == 2:  # LOCAL
        if name == "args":
            return "args"
        if name == "_this":
            return "this"
        return "t." + name
    if domain == 3:  # EXTERNAL
        if ":" not in name:
            return name
        ns, member = name.split(":", 1)
        if ns == "global":
            return member
        if ns == "query":
            return "q." + member
        if ns == "ysm.context":
            return "c." + member
        return ns + "." + member
    if domain == 4:  # USER_FUNCTION
        for prefix in (USER_FN_PREFIX, BORROWED_FN_PREFIX):
            if name.startswith(prefix):
                return "fn." + name[len(prefix) :]
        if ":" in name:
            return "fn." + name.split(":", 1)[1]
        return "fn." + name
    return name


# ---------------------------------------------------------------------------
# S-expression
# ---------------------------------------------------------------------------


def sexpr(node: Node) -> str:
    c = node.kind_name()
    if node.kind == OP_F32:
        return f"(F32 {fmt_float(float32(node.bits))})"
    if node.kind == OP_BOOL:
        return f"(Bool {'true' if node.bits else 'false'})"
    if node.kind == OP_STRING:
        return f'(String "{node.text}")'
    if node.kind == OP_UNSET:
        return "(Unset)"
    if node.kind == OP_SYMBOL:
        args = " ".join(sexpr(x) for x in node.children)
        form = "INVOKE" if node.invoke else "READ"
        return f"(Symbol {DOMAIN_NAMES[node.domain]} {node.name!r} {form}{(' ' + args) if args else ''})"
    if node.kind == OP_MEMBER:
        return f"(Member {sexpr(node.children[0])} {node.member!r})"
    if node.kind == OP_INDEX:
        return f"(Index {sexpr(node.children[0])} {sexpr(node.children[1])})"
    if node.kind == OP_UNARY:
        return f"(Unary {UNARY_OPS.get(node.op, node.op)} {sexpr(node.children[0])})"
    if node.kind == OP_BINARY:
        op, _ = BINARY_OPS[node.op]
        return f"(Binary {op} {sexpr(node.children[0])} {sexpr(node.children[1])})"
    if node.kind == OP_MATH:
        name, _ = MATH_OPS[node.op]
        args = " ".join(sexpr(x) for x in node.children)
        return f"(Math {name} {args})"
    if node.kind == OP_COALESCE:
        return f"(Coalesce {sexpr(node.children[0])} {sexpr(node.children[1])})"
    if node.kind == OP_CONDITIONAL:
        return f"(Conditional {sexpr(node.children[0])} {sexpr(node.children[1])} {sexpr(node.children[2])})"
    if node.kind == OP_ASSIGNMENT:
        return f"(Assignment {sexpr(node.children[0])} {sexpr(node.children[1])})"
    if node.kind == OP_BLOCK:
        return "(Block " + " ".join(sexpr(x) for x in node.children) + ")"
    if node.kind == OP_CONTROL:
        inner = sexpr(node.children[0]) if node.children else ""
        return f"(Control {CONTROL_OPS.get(node.op, node.op)}{(' ' + inner) if inner else ''})"
    if node.kind == OP_LOOP:
        return f"(Loop {sexpr(node.children[0])} {sexpr(node.children[1])})"
    if node.kind == OP_FOREACH:
        return f"(ForEach {DOMAIN_NAMES[node.domain]} {node.name!r} {sexpr(node.children[0])} {sexpr(node.children[1])})"
    if node.kind == OP_WITH_CONTEXT:
        return f"(WithContext {sexpr(node.children[0])} {sexpr(node.children[1])})"
    return f"(Unknown {c})"


# ---------------------------------------------------------------------------
# Molang printer
# ---------------------------------------------------------------------------


def float32(bits: int) -> float:
    return struct.unpack("<f", struct.pack("<I", bits & 0xFFFFFFFF))[0]


def fmt_float(value: float) -> str:
    import math

    if math.isnan(value):
        return "0"
    if math.isinf(value):
        return "3.4028235e38" if value > 0 else "-3.4028235e38"
    if value == int(value) and abs(value) < 1e15:
        return str(int(value))
    # shortest repr that round-trips to the same float32
    return repr(float(f"{value:.9g}"))


def ends_with_open_conditional(node: Node) -> bool:
    if node.kind != OP_CONDITIONAL:
        return False
    if node.children[2].kind == OP_UNSET:
        return True
    return ends_with_open_conditional(node.children[2])


@dataclass
class Printed:
    text: str
    prec: int


class Printer:
    def print(self, node: Node) -> Printed:
        k = node.kind
        if k == OP_F32:
            v = float32(node.bits)
            text = fmt_float(v)
            return Printed(text, PREC_UNARY if text.startswith("-") else PREC_PRIMARY)
        if k == OP_BOOL:
            return Printed("true" if node.bits else "false", PREC_PRIMARY)
        if k == OP_STRING:
            return Printed("'" + node.text.replace("\\", "\\\\").replace("'", "\\'") + "'", PREC_PRIMARY)
        if k == OP_UNSET:
            return Printed("null", PREC_PRIMARY)
        if k == OP_SYMBOL:
            text = restore_symbol(node.domain, node.name)
            if node.invoke:
                text += "(" + ", ".join(self.print(a).text for a in node.children) + ")"
            return Printed(text, PREC_PRIMARY)
        if k == OP_MEMBER:
            return Printed(self.wrap(node.children[0], PREC_PRIMARY) + "." + node.member, PREC_PRIMARY)
        if k == OP_INDEX:
            return Printed(
                self.wrap(node.children[0], PREC_PRIMARY) + "[" + self.print(node.children[1]).text + "]",
                PREC_PRIMARY,
            )
        if k == OP_UNARY:
            op = UNARY_OPS[node.op]
            operand = self.wrap(node.children[0], PREC_UNARY)
            if operand[:1] in ("-", "+", "!"):
                operand = "(" + operand + ")"
            return Printed(op + operand, PREC_UNARY)
        if k == OP_BINARY:
            op, prec = BINARY_OPS[node.op]
            left = self.wrap(node.children[0], prec)
            right = self.wrap(node.children[1], prec + 1)
            return Printed(f"{left} {op} {right}", prec)
        if k == OP_MATH:
            name, _ = MATH_OPS[node.op]
            return Printed(name + "(" + ", ".join(self.print(a).text for a in node.children) + ")", PREC_PRIMARY)
        if k == OP_COALESCE:
            left = self.wrap(node.children[0], PREC_COALESCE)
            right = self.wrap(node.children[1], PREC_COALESCE + 1)
            return Printed(f"{left} ?? {right}", PREC_COALESCE)
        if k == OP_CONDITIONAL:
            cond, then, otherwise = node.children
            has_else = otherwise.kind != OP_UNSET
            then_text = self.wrap(then, PREC_COND)
            if has_else and ends_with_open_conditional(then):
                then_text = "(" + then_text + ")"
            text = self.wrap(cond, PREC_COND + 1) + " ? " + then_text
            if has_else:
                text += " : " + self.wrap(otherwise, PREC_COND)
            return Printed(text, PREC_COND)
        if k == OP_ASSIGNMENT:
            return Printed(
                self.wrap(node.children[0], PREC_PRIMARY) + " = " + self.wrap(node.children[1], PREC_ASSIGN),
                PREC_ASSIGN,
            )
        if k == OP_BLOCK:
            body = self.statements(node.children, " ")
            return Printed("{" + body + "}" if body else "{}", PREC_PRIMARY)
        if k == OP_CONTROL:
            if node.op == 2:
                return Printed("break", PREC_PRIMARY)
            if node.op == 3:
                return Printed("continue", PREC_PRIMARY)
            if not node.children:
                return Printed("return", PREC_PRIMARY)
            return Printed("return " + self.print(node.children[0]).text, PREC_PRIMARY)
        if k == OP_LOOP:
            return Printed(
                "loop(" + self.print(node.children[0]).text + ", " + self.print(node.children[1]).text + ")",
                PREC_PRIMARY,
            )
        if k == OP_FOREACH:
            local = restore_symbol(node.domain, node.name)
            return Printed(
                "for_each(" + local + ", " + self.print(node.children[0]).text + ", " + self.print(node.children[1]).text + ")",
                PREC_PRIMARY,
            )
        if k == OP_WITH_CONTEXT:
            return Printed(
                self.wrap(node.children[0], PREC_ARROW) + "->" + self.wrap(node.children[1], PREC_ARROW + 1),
                PREC_ARROW,
            )
        raise DecodeError(f"cannot print opcode {k}")

    def wrap(self, node: Node, required: int) -> str:
        p = self.print(node)
        if p.prec < required:
            return "(" + p.text + ")"
        return p.text

    def statements(self, nodes: List[Node], separator: str) -> str:
        parts: List[str] = []
        for node in nodes:
            if node.kind == OP_UNSET and len(nodes) > 1:
                continue
            parts.append(self.print(node).text + ";")
        return separator.join(parts)


def program_to_molang(roots: List[Node]) -> str:
    if len(roots) == 1 and roots[0].kind == OP_UNSET:
        return ""
    printer = Printer()
    if len(roots) == 1:
        return printer.print(roots[0]).text
    return " " + printer.statements(roots, " ")


# ---------------------------------------------------------------------------
# Structural equivalence (normalized AST compare)
# ---------------------------------------------------------------------------


def normalize(node: Node):
    """Normalize tree to a plain JSON-able structure for equivalence comparison."""
    k = node.kind
    if k == OP_F32:
        return ["f32", node.bits]
    if k == OP_BOOL:
        return ["bool", node.bits]
    if k == OP_STRING:
        return ["string", node.text]
    if k == OP_UNSET:
        return ["unset"]
    if k == OP_SYMBOL:
        return ["symbol", node.domain, node.name, node.invoke, [normalize(a) for a in node.children]]
    if k == OP_MEMBER:
        return ["member", normalize(node.children[0]), node.member]
    if k == OP_INDEX:
        return ["index", normalize(node.children[0]), normalize(node.children[1])]
    if k == OP_UNARY:
        return ["unary", node.op, normalize(node.children[0])]
    if k == OP_BINARY:
        return ["binary", node.op, normalize(node.children[0]), normalize(node.children[1])]
    if k == OP_MATH:
        return ["math", node.op, [normalize(a) for a in node.children]]
    if k == OP_COALESCE:
        return ["coalesce", normalize(node.children[0]), normalize(node.children[1])]
    if k == OP_CONDITIONAL:
        return ["cond", normalize(node.children[0]), normalize(node.children[1]), normalize(node.children[2])]
    if k == OP_ASSIGNMENT:
        return ["assign", normalize(node.children[0]), normalize(node.children[1])]
    if k == OP_BLOCK:
        return ["block", [normalize(a) for a in node.children]]
    if k == OP_CONTROL:
        return ["control", node.op, [normalize(a) for a in node.children]]
    if k == OP_LOOP:
        return ["loop", normalize(node.children[0]), normalize(node.children[1])]
    if k == OP_FOREACH:
        return ["foreach", node.domain, node.name, normalize(node.children[0]), normalize(node.children[1])]
    if k == OP_WITH_CONTEXT:
        return ["with", normalize(node.children[0]), normalize(node.children[1])]
    return ["unknown", k]


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def decode_hex(hex_str: str) -> List[Node]:
    return decode_program(bytes.fromhex(hex_str.strip()))


def cmd_decode(results_path: str, out_path: str) -> None:
    data = json.load(open(results_path, encoding="utf-8"))
    out = []
    for r in data["results"]:
        entry = {
            "id": r["id"],
            "source": r.get("source", ""),
            "mode": r.get("mode", ""),
            "ok": r["ok"],
            "hex": r.get("hex", ""),
        }
        if not r["ok"]:
            entry["error"] = r.get("error", "")
            out.append(entry)
            continue
        try:
            roots = decode_program(bytes.fromhex(r["hex"]))
            entry["sexpr"] = " ".join(sexpr(n) for n in roots)
            entry["molang"] = program_to_molang(roots)
            entry["ast"] = [normalize(n) for n in roots]
        except DecodeError as e:
            entry["ok"] = False
            entry["error"] = "decode: " + str(e)
        out.append(entry)
    json.dump({"results": out}, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    ok = sum(1 for e in out if e["ok"])
    print(f"decoded {ok}/{len(out)} -> {out_path}")


def cmd_hex(hex_str: str) -> None:
    roots = decode_hex(hex_str)
    for n in roots:
        print(sexpr(n))
    print("molang:", program_to_molang(roots))


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "decode":
        cmd_decode(sys.argv[2], sys.argv[3])
    elif len(sys.argv) >= 3 and sys.argv[1] == "hex":
        cmd_hex(sys.argv[2])
    else:
        print(__doc__)
        sys.exit(2)
