#!/usr/bin/env python3
"""Independent Semaweave PortableProgram bytecode decoder/decompiler.

Opcode layout was cross-checked against observed bytes in real YSM 3.0-snap2
.mxc files and OpenYSM/YSMParser's v4 MolangDecompiler.cpp. Note the article
lists opcodes in hex (0x0C Assignment, 0x11 WithContext/->, 0x12 Math), which
matches the decimal tags 12/17/18 used by the engine and this decoder.
"""
from __future__ import annotations

import struct

KIND = {
    1: "F32", 2: "Bool", 3: "String", 4: "Unset", 5: "Symbol", 6: "Member",
    7: "Index", 8: "Unary", 9: "Binary", 10: "Coalesce", 11: "Conditional",
    12: "Assignment", 13: "Block", 14: "Control", 15: "Loop", 16: "ForEach",
    17: "WithContext", 18: "Math",
}
DOMAIN = {1: "instance", 2: "local", 3: "external", 4: "user_function"}
BINOP = {1: "&&", 2: "||", 3: "<", 4: "<=", 5: ">", 6: ">=", 7: "==", 8: "!=", 9: "+", 10: "-", 11: "*", 12: "/"}
UNOP = {1: "!", 2: "-", 3: "+"}
CONTROL = {1: "return", 2: "break", 3: "continue"}
MATH = {1: "math.abs", 2: "math.clamp", 3: "math.cos", 4: "math.exp", 5: "math.floor", 6: "math.lerp",
        7: "math.max", 8: "math.wrap_degrees", 9: "math.min", 10: "math.mod", 11: "math.pow", 12: "math.round",
        13: "math.sin", 14: "math.sqrt"}
BINPREC = {1: 6, 2: 5, 3: 8, 4: 8, 5: 8, 6: 8, 7: 7, 8: 7, 9: 9, 10: 9, 11: 10, 12: 10}


class BytecodeError(Exception):
    pass


class Reader:
    def __init__(self, data: bytes):
        self.d = data
        self.p = 0

    def byte(self) -> int:
        if self.p >= len(self.d):
            raise BytecodeError("truncated")
        b = self.d[self.p]
        self.p += 1
        return b

    def varint(self) -> int:
        v = 0
        for i in range(5):
            b = self.byte()
            v |= (b & 0x7F) << (7 * i)
            if not (b & 0x80):
                return v
        raise BytecodeError("varint overflow")

    def i32(self) -> int:
        if self.p + 4 > len(self.d):
            raise BytecodeError("truncated i32")
        v = struct.unpack_from("<I", self.d, self.p)[0]
        self.p += 4
        return v

    def text(self) -> str:
        n = self.varint()
        if self.p + n > len(self.d):
            raise BytecodeError("truncated text")
        s = self.d[self.p : self.p + n]
        self.p += n
        return s.decode("utf-8", errors="replace")

    def node(self, depth=0):
        if depth > 2048:
            raise BytecodeError("too deep")
        tag = self.byte()
        if tag not in KIND:
            raise BytecodeError(f"unknown tag {tag}")
        k = KIND[tag]
        n = {"k": k}
        if k == "F32":
            bits = self.i32()
            n["bits"] = bits
            n["v"] = struct.unpack("<f", struct.pack("<I", bits))[0]
        elif k == "Bool":
            n["v"] = self.byte() != 0
        elif k == "String":
            n["v"] = self.text()
        elif k == "Unset":
            pass
        elif k == "Symbol":
            d = self.byte()
            n["domain"] = DOMAIN.get(d, str(d))
            n["name"] = self.text()
            form = self.byte()
            n["invoke"] = form == 1
            if n["invoke"]:
                n["args"] = [self.node(depth + 1) for _ in range(self.varint())]
        elif k == "Member":
            n["obj"] = self.node(depth + 1)
            n["name"] = self.text()
        elif k in ("Index", "Coalesce", "Assignment", "Loop", "WithContext"):
            n["a"] = self.node(depth + 1)
            n["b"] = self.node(depth + 1)
        elif k == "Unary":
            n["op"] = self.byte()
            n["a"] = self.node(depth + 1)
        elif k == "Binary":
            n["op"] = self.byte()
            n["a"] = self.node(depth + 1)
            n["b"] = self.node(depth + 1)
        elif k == "Conditional":
            n["c"] = self.node(depth + 1)
            n["t"] = self.node(depth + 1)
            n["e"] = self.node(depth + 1)
        elif k == "Block":
            n["items"] = [self.node(depth + 1) for _ in range(self.varint())]
        elif k == "Control":
            op = self.byte()
            n["op"] = op
            if op == 1:
                has = self.byte()
                n["has_value"] = has != 0
                if has:
                    n["value"] = self.node(depth + 1)
        elif k == "ForEach":
            d = self.byte()
            n["domain"] = DOMAIN.get(d, str(d))
            n["name"] = self.text()
            n["coll"] = self.node(depth + 1)
            n["body"] = self.node(depth + 1)
        elif k == "Math":
            op = self.byte()
            n["op"] = op
            n["args"] = [self.node(depth + 1) for _ in range(self.varint())]
        return n


def decode_program(data: bytes):
    r = Reader(data)
    roots = [r.node() for _ in range(r.varint())]
    if r.p != len(data):
        raise BytecodeError(f"trailing bytes: {len(data) - r.p}")
    return roots


def sym_name(domain: str, name: str) -> str:
    if domain == "instance":
        if name.startswith("__ysm_roaming_"):
            return "v.roaming." + name[len("__ysm_roaming_"):]
        return "v." + name
    if domain == "local":
        if name == "args":
            return "args"
        if name == "_this":
            return "this"
        return "t." + name
    if domain == "external":
        if ":" not in name:
            return name
        ns, mem = name.split(":", 1)
        if ns == "global":
            return mem
        if ns == "query":
            return "q." + mem
        if ns == "ysm.context":
            return "c." + mem
        return ns + "." + mem
    if domain == "user_function":
        return "fn." + (name.split(":", 1)[1] if ":" in name else name)
    return name


def _f32(x: float) -> float:
    return struct.unpack("<f", struct.pack("<f", x))[0]


def fmt_float(v: float) -> str:
    """Shortest decimal string that round-trips to the same float32."""
    if v != v:
        return "0"
    if v == float("inf"):
        return "3.4028235e38"
    if v == float("-inf"):
        return "-3.4028235e38"
    f = _f32(v)
    if float(f).is_integer() and abs(f) < 1e7:
        return str(int(f))
    for prec in range(1, 10):
        s = format(f, f".{prec}g")
        if _f32(float(s)) == f:
            return s
    return repr(f)


def sexpr(n) -> str:
    k = n["k"]
    if k == "F32":
        return f"(f32 {fmt_float(n['v'])})"
    if k == "Bool":
        return "(bool true)" if n["v"] else "(bool false)"
    if k == "String":
        return f"(str {n['v']!r})"
    if k == "Unset":
        return "(unset)"
    if k == "Symbol":
        head = f"(sym {n['domain']} {n['name']!r}"
        if n["invoke"]:
            head += " call"
        return head + ("" if not n.get("args") else " " + " ".join(sexpr(a) for a in n["args"])) + ")"
    if k == "Member":
        return f"(member {sexpr(n['obj'])} {n['name']!r})"
    if k == "Index":
        return f"(index {sexpr(n['a'])} {sexpr(n['b'])})"
    if k == "Unary":
        return f"(unary {UNOP.get(n['op'], n['op'])} {sexpr(n['a'])})"
    if k == "Binary":
        return f"(binary {BINOP.get(n['op'], n['op'])} {sexpr(n['a'])} {sexpr(n['b'])})"
    if k == "Coalesce":
        return f"(coalesce {sexpr(n['a'])} {sexpr(n['b'])})"
    if k == "Conditional":
        return f"(cond {sexpr(n['c'])} {sexpr(n['t'])} {sexpr(n['e'])})"
    if k == "Assignment":
        return f"(assign {sexpr(n['a'])} {sexpr(n['b'])})"
    if k == "Block":
        return "(block " + " ".join(sexpr(i) for i in n["items"]) + ")"
    if k == "Control":
        if n["op"] == 1 and n.get("has_value"):
            return f"(return {sexpr(n['value'])})"
        return f"({CONTROL.get(n['op'], n['op'])})"
    if k == "Loop":
        return f"(loop {sexpr(n['a'])} {sexpr(n['b'])})"
    if k == "ForEach":
        return f"(foreach {n['domain']} {n['name']!r} {sexpr(n['coll'])} {sexpr(n['body'])})"
    if k == "WithContext":
        return f"(arrow {sexpr(n['a'])} {sexpr(n['b'])})"
    if k == "Math":
        return f"(math {MATH.get(n['op'], n['op'])} " + " ".join(sexpr(a) for a in n["args"]) + ")"
    return f"(? {n})"


class Printer:
    def printed(self, n):
        k = n["k"]
        if k == "F32":
            t = fmt_float(n["v"])
            return t, (11 if t.startswith("-") else 13)
        if k == "Bool":
            return ("true" if n["v"] else "false"), 13
        if k == "String":
            return "'" + n["v"] + "'", 13
        if k == "Unset":
            return "null", 13
        if k == "Symbol":
            t = sym_name(n["domain"], n["name"])
            if n["invoke"]:
                t += "(" + ", ".join(self.printed(a)[0] for a in n["args"]) + ")"
            return t, 13
        if k == "Member":
            return self.wrap(n["obj"], 13) + "." + n["name"], 13
        if k == "Index":
            return self.wrap(n["a"], 13) + "[" + self.printed(n["b"])[0] + "]", 13
        if k == "Unary":
            op = UNOP.get(n["op"], "?")
            operand = self.wrap(n["a"], 11)
            if operand[:1] in ("-", "+", "!"):
                operand = "(" + operand + ")"
            return op + operand, 11
        if k == "Binary":
            prec = BINPREC.get(n["op"], 9)
            op = BINOP.get(n["op"], f"?op{n['op']}")
            return self.wrap(n["a"], prec) + " " + op + " " + self.wrap(n["b"], prec + 1), prec
        if k == "Coalesce":
            return self.wrap(n["a"], 2) + " ?? " + self.wrap(n["b"], 3), 2
        if k == "Conditional":
            c, t, e = n["c"], n["t"], n["e"]
            if c["k"] == "Symbol" and c.get("domain") == "external" and c.get("name") == "query:debug_output_enabled" and t["k"] == "Block":
                args = []
                for step in t["items"]:
                    if step["k"] == "Symbol" and step.get("domain") == "external" and step.get("name") == "query:debug_output_append" and len(step.get("args", [])) == 1:
                        args.append(self.printed(step["args"][0])[0])
                return "q.debug_output(" + ", ".join(args) + ")", 13
            has_else = e["k"] != "Unset"
            then_text = self.wrap(t, 4)
            if has_else and self.ends_open_conditional(t):
                then_text = "(" + then_text + ")"
            text = self.wrap(c, 5) + " ? " + then_text
            if has_else:
                text += " : " + self.wrap(e, 4)
            return text, 4
        if k == "Assignment":
            return self.wrap(n["a"], 13) + " = " + self.wrap(n["b"], 1), 1
        if k == "Block":
            body = self.statements(n["items"], " ")
            return ("{}" if not body else "{" + body + "}"), 13
        if k == "Control":
            if n["op"] == 2:
                return "break", 13
            if n["op"] == 3:
                return "continue", 13
            if not n.get("has_value"):
                return "return", 13
            return "return " + self.printed(n["value"])[0], 13
        if k == "Loop":
            return "loop(" + self.printed(n["a"])[0] + ", " + self.printed(n["b"])[0] + ")", 13
        if k == "ForEach":
            return "for_each(" + sym_name(n["domain"], n["name"]) + ", " + self.printed(n["coll"])[0] + ", " + self.printed(n["body"])[0] + ")", 13
        if k == "WithContext":
            return self.wrap(n["a"], 12) + "->" + self.wrap(n["b"], 13), 12
        if k == "Math":
            return MATH.get(n["op"], f"math?{n['op']}") + "(" + ", ".join(self.printed(a)[0] for a in n["args"]) + ")", 13
        return "null", 13

    def ends_open_conditional(self, n):
        if n["k"] != "Conditional":
            return False
        if n["e"]["k"] == "Unset":
            return True
        return self.ends_open_conditional(n["e"])

    def wrap(self, n, required):
        t, prec = self.printed(n)
        return "(" + t + ")" if prec < required else t

    def statements(self, nodes, sep):
        out = []
        for n in nodes:
            if n["k"] == "Unset" and len(nodes) > 1:
                continue
            out.append(self.printed(n)[0] + ";")
        return sep.join(out)

    def program(self, roots, expression=False):
        if len(roots) == 1 and roots[0]["k"] == "Unset":
            return ""
        if expression and len(roots) == 1:
            return self.printed(roots[0])[0]
        return self.statements(roots, " ")


def decompile(data: bytes, expression=False) -> tuple[str, str]:
    roots = decode_program(data)
    p = Printer()
    return p.program(roots, expression), " ".join(sexpr(r) for r in roots)


def collect_opcodes(n, counter):
    counter[n["k"]] = counter.get(n["k"], 0) + 1
    for key, val in n.items():
        if isinstance(val, dict) and "k" in val:
            collect_opcodes(val, counter)
        elif isinstance(val, list):
            for x in val:
                if isinstance(x, dict) and "k" in x:
                    collect_opcodes(x, counter)