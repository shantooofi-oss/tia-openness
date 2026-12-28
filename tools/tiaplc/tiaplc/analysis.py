"""Cross reference, call tree and types. Everything the checks and the explainer look things up in."""
from .ast import (Assign, Bin, Call, CallS, Case, For, If, Jump, Lit, Raw, Ref, Repeat, Type, Un, While, walk_expr,
                  walk_stmts)
from .parser import IEC_METHODS, SYSTEM_TYPES

INTS = {"SINT", "USINT", "INT", "UINT", "DINT", "UDINT", "LINT", "ULINT", "BYTE", "WORD", "DWORD", "LWORD"}
REALS = {"REAL", "LREAL"}
TIMES = {"TIME", "LTIME", "S5TIME"}
TIMER_TYPES = {t for t in SYSTEM_TYPES if t.split("_")[0] in ("TON", "TOF", "TP", "TONR")} | {"IEC_TIMER", "IEC_LTIMER"}
COUNTER_TYPES = {t for t in SYSTEM_TYPES if t.startswith("CT")} | {t for t in SYSTEM_TYPES if t.endswith("COUNTER")}
EDGE_TYPES = {"R_TRIG", "F_TRIG"}


def prec(op):
    return {"OR": 1, "XOR": 2, "AND": 3, "=": 4, "<>": 4, "<": 5, ">": 5, "<=": 5, ">=": 5, "+": 6, "-": 6, "*": 7, "/": 7,
            "MOD": 7, "DIV": 7, "**": 9}[op]


def show(e, wires=None, level=0):
    """Expression as readable SCL. wires = {name: expr} puts ladder wires back in place."""
    if e is None:
        return ""
    if isinstance(e, Lit):
        return e.text or str(e.value)
    if isinstance(e, Ref):
        if e.scope == "W":
            return show(wires[e.name], {k: v for k, v in wires.items() if k != e.name}, level) if wires and e.name in wires else "wire#" + e.name
        return ref_text(e, wires)
    if isinstance(e, Un):
        inner = show(e.a, wires, 8)
        return f"NOT {inner}" if e.op == "NOT" else f"{e.op}{inner}"
    if isinstance(e, Bin):
        p = prec(e.op)
        a, b = show(e.a, wires, p), show(e.b, wires, p + (e.op in ("-", "/", "MOD", "DIV")))
        s = f"{a} {e.op} {b}"
        return f"({s})" if p < level else s
    if isinstance(e, Call):
        if e.target in ("R_EDGE", "F_EDGE"):
            return ("rising" if e.target[0] == "R" else "falling") + f"({show(e.args[0].value, wires)})"
        name = e.target if isinstance(e.target, str) else ref_text(e.target, wires) + (f".{e.method}" if e.method else "")
        return f"{name}({', '.join((f'{a.name} {a.op} ' if a.name else '') + show(a.value, wires) for a in e.args)})"
    return "?"


def ref_text(r, wires=None):
    s = {"L": "#" + r.name, "G": f'"{r.name}"', "A": r.name, "W": "wire#" + r.name}.get(r.scope, r.name)
    for k, v in r.parts:
        s += "." + v if k in ("m", "x") else "[" + ", ".join(show(x, wires) for x in v) + "]"
    return s


def unwire(net):
    """{wire name: expression} for one ladder network."""
    return {s.target.name: s.value for s, _ in walk_stmts(net.stmts) if isinstance(s, Assign) and s.kind == "wire"}


def path_of(r):
    """Reference as a lower-case path. Constant indexes stay, others become [*]."""
    out = r.name.lower()
    for k, v in r.parts:
        if k == "m":
            out += "." + v.lower()
        elif k == "i":
            out += "[" + ",".join(str(x.value) if isinstance(x, Lit) else "*" for x in v) + "]"
    return out


def overlap(a, b):
    """True when two paths can be the same data: equal, or one holds the other. [*] matches any index."""
    pa, pb = a.replace("[", ".[").split("."), b.replace("[", ".[").split(".")
    return all(x == y or (x[:1] == "[" and y[:1] == "[" and "*" in x + y) for x, y in zip(pa, pb))


class Access:
    __slots__ = ("block", "net", "line", "scope", "path", "ref", "rw", "kind", "conds", "stmt")

    def __init__(self, block, net, line, scope, path, ref, rw, kind, conds, stmt):
        self.block, self.net, self.line, self.scope, self.path = block, net, line, scope, path
        self.ref, self.rw, self.kind, self.conds, self.stmt = ref, rw, kind, conds, stmt

    def where(self):
        return place(self.block, self.net, self.line)


def place(block, net=None, line=0):
    s = block.name
    if net is not None and len(block.networks) > 1:
        s += f" / Network {net.no}" + (f' "{net.title}"' if net.title else "")
    if line and (net is None or net.lang == "SCL"):
        s += f" / line {line}"
    return s


class CallSite:
    __slots__ = ("caller", "net", "line", "callee", "callee_type", "target", "conds", "call", "en")

    def __init__(self, caller, net, line, callee, callee_type, target, conds, call, en):
        self.caller, self.net, self.line, self.callee, self.callee_type = caller, net, line, callee, callee_type
        self.target, self.conds, self.call, self.en = target, conds, call, en


class Analysis:
    def __init__(self, plc):
        self.plc = plc
        self.accesses = []
        self.calls = []
        self.by_address = {}
        for t in plc.tags.values():
            self.by_address.setdefault(t.address.lstrip("%").upper(), []).append(t)
        self.written_params = {}        # block name -> {param}
        for b in plc.ordered("OB", "FB", "FC"):
            for net in b.networks:
                for s, conds in walk_stmts(net.stmts):
                    self.statement(b, net, s, conds)
        self.fix_inouts()
        self.index = {}
        for a in self.accesses:
            root = a.path.split(".")[0].split("[")[0]
            key = (a.scope, root) if a.scope != "L" else ("L", a.block.name.lower() + "#" + root)
            self.index.setdefault(key, []).append(a)

    # ---------- types ----------
    def type_of(self, block, r):
        """Type of a reference, or None when it isn't known."""
        plc, parts = self.plc, list(r.parts)
        if r.scope == "L":
            _, m = block.find_local(r.name)
            t = m.type if m else None
        elif r.scope == "A":
            return Type("simple", {"X": "Bool", "B": "Byte", "W": "Word", "D": "DWord"}.get(
                r.name.lstrip("%")[1:2].upper() if "DB" not in r.name.upper() else r.name.split(".")[-1][2:3].upper(), "Bool"))
        else:
            tag = plc.tags.get(r.name.lower())
            db = plc.block(r.name)
            if not tag and not db and not parts and r.name.lower() in plc.constants:
                return Type("simple", getattr(plc.constants[r.name.lower()], "type", "Int"))
            if tag:
                n = tag.type.strip('"')
                t = Type("named" if n.lower() in plc.types else "simple", n)
            elif db and db.kind == "DB":
                if len(db.members) == 1 and db.members[0].name == "":
                    t = db.members[0].type
                else:
                    t = Type("struct", "Struct", members=db.members)
            elif db and db.kind == "IDB":
                t = Type("named" if db.instance_of.upper() not in SYSTEM_TYPES else "simple", db.instance_of)
            else:
                return None
        for k, v in parts:
            if t is None:
                return None
            if k == "x":
                return Type("simple", {"X": "Bool", "B": "Byte", "W": "Word", "D": "DWord"}.get(v[1:2].upper(), "Bool"))
            if k == "i":
                if t.kind == "simple" and "STRING" in t.name.upper():
                    return Type("simple", "Char")
                t = t.elem if t.kind == "array" else None
            else:
                t = self.member_type(t, v)
        return t

    def member_type(self, t, name):
        for m in self.members_of(t):
            if m.name.lower() == name.lower():
                return m.type
        up = t.name.upper()
        if t.kind == "simple" and up in TIMER_TYPES | COUNTER_TYPES | EDGE_TYPES:
            n = name.upper()
            if n in ("Q", "IN", "QU", "QD", "CU", "CD", "R", "LD", "CLK"):
                return Type("simple", "Bool")
            return Type("simple", "Time" if up in TIMER_TYPES else "Int")
        return None

    def members_of(self, t):
        if t is None:
            return []
        if t.kind == "struct":
            return t.members
        if t.kind == "named":
            u = self.plc.types.get(t.name.lower())
            if u:
                return u.members
            fb = self.plc.block(t.name)
            if fb and fb.kind == "FB":
                return [m for sec, m in fb.locals() if sec not in ("temp", "constant")]
        return []

    def kind_of(self, block, e):
        """Bool, Int, Real, Time, String or None for an expression."""
        if isinstance(e, Lit):
            return e.type if e.type in ("Bool", "Int", "Real", "Time", "String") else None
        if isinstance(e, Ref):
            if e.scope == "W":
                return "Bool"
            return simple_kind(self.type_of(block, e))
        if isinstance(e, Un):
            return "Bool" if e.op == "NOT" and self.kind_of(block, e.a) == "Bool" else self.kind_of(block, e.a)
        if isinstance(e, Bin):
            if e.op in ("=", "<>", "<", ">", "<=", ">="):
                return "Bool"
            a, b = self.kind_of(block, e.a), self.kind_of(block, e.b)
            if e.op == "**":
                return "Real"
            return "Real" if "Real" in (a, b) else "Time" if "Time" in (a, b) else a or b
        if isinstance(e, Call) and isinstance(e.target, str):
            n = e.target.upper()
            if "_TO_" in n:
                return simple_kind(Type("simple", n.split("_TO_")[-1]))
            if n in ("SQRT", "LN", "EXP", "SIN", "COS", "TAN", "ATAN", "ASIN", "ACOS", "FRAC", "NORM_X"):
                return "Real"
            if n in ("R_EDGE", "F_EDGE", "IS_VALID"):
                return "Bool"
            if n in ("ABS", "MIN", "MAX", "LIMIT", "SEL") and e.args:
                ks = {self.kind_of(block, a.value) for a in e.args} - {"Bool"}
                return "Real" if "Real" in ks else (ks.pop() if len(ks) == 1 else None)
        if isinstance(e, Call) and isinstance(e.target, Ref):
            fc = self.plc.block(e.target.name)
            if fc and fc.kind == "FC" and fc.sections.get("return"):
                return simple_kind(fc.sections["return"][0].type)
        return None

    def constant(self, block, e):
        """Number behind a literal or a named constant, else None."""
        if isinstance(e, Lit):
            return e.value if isinstance(e.value, (int, float)) else None
        if isinstance(e, Un) and e.op == "-":
            v = self.constant(block, e.a)
            return None if v is None else -v
        if isinstance(e, Bin) and e.op in ("+", "-", "*"):
            a, b = self.constant(block, e.a), self.constant(block, e.b)
            return None if a is None or b is None else {"+": a + b, "-": a - b, "*": a * b}[e.op]
        if isinstance(e, Ref) and e.scope == "L" and not e.parts:
            sec, m = block.find_local(e.name)
            if sec == "constant":
                return self.constant(block, m.init)
        if isinstance(e, Ref) and e.scope == "G" and not e.parts and e.name.lower() in self.plc.constants:
            return self.constant(block, self.plc.constants[e.name.lower()])
        return None

    # ---------- calls ----------
    def callee(self, block, target):
        """(name of the called block or system type, type name) for a call target."""
        if isinstance(target, str):
            return None, target.upper()
        b = self.plc.block(target.name) if target.scope == "G" else None
        if b and b.kind in ("FC", "FB", "OB"):
            return b.name, b.kind
        t = self.type_of(block, target)
        if t is None:
            return target.name, "?"
        if t.kind == "simple":
            return None, t.name.upper()
        fb = self.plc.block(t.name)
        return (fb.name if fb else t.name), "FB"

    def param(self, callee, name):
        b = self.plc.block(callee) if callee else None
        if not b or not name:
            return None
        return next((sec for sec, m in b.locals() if m.name.lower() == name.lower() and sec in ("input", "output", "inout")), None)

    # ---------- walking ----------
    def statement(self, b, net, s, conds):
        def reads(e):
            for x in self.expr_nodes(b, net, e, s, conds):
                pass

        if isinstance(s, Assign):
            reads(s.value)
            self.touch(b, net, s.target, "W", s.kind, conds, s)
        elif isinstance(s, CallS):
            reads(s.en)
            self.call(b, net, s.call, s, conds, s.en)
        elif isinstance(s, If):
            for c, _ in s.branches:
                reads(c)
        elif isinstance(s, Case):
            reads(s.sel)
            for labels, _ in s.branches:
                for lb in labels:
                    for x in (lb if isinstance(lb, tuple) else (lb,)):
                        reads(x)
        elif isinstance(s, For):
            reads(s.start)
            reads(s.stop)
            reads(s.step)
            self.touch(b, net, s.var, "W", "for", conds, s)
        elif isinstance(s, (While, Repeat, Jump)):
            reads(s.cond)
        elif isinstance(s, Raw):
            for r in s.refs:
                self.touch(b, net, r, "R", "raw", conds, s)

    def expr_nodes(self, b, net, e, s, conds):
        if isinstance(e, Ref):
            self.touch(b, net, e, "R", "read", conds, s)
        elif isinstance(e, Un):
            yield from self.expr_nodes(b, net, e.a, s, conds)
        elif isinstance(e, Bin):
            yield from self.expr_nodes(b, net, e.a, s, conds)
            yield from self.expr_nodes(b, net, e.b, s, conds)
        elif isinstance(e, Call):
            self.call(b, net, e, s, conds, None)
        yield e

    def touch(self, b, net, r, rw, kind, conds, s):
        for k, v in r.parts:
            if k == "i":
                for x in v:
                    for _ in self.expr_nodes(b, net, x, s, conds):
                        pass
        if r.scope == "W":
            return
        path, scope = path_of(r), r.scope
        if scope == "A":
            tags = self.by_address.get(r.name.lstrip("%").upper())
            if tags:
                scope, path = "G", tags[0].name.lower()
            else:
                path = r.name.lstrip("%").lower().replace(".", "_")
        self.accesses.append(Access(b, net, r.line or getattr(s, "line", 0), scope, path, r, rw, kind, conds, s))

    def call(self, b, net, c, s, conds, en):
        name, typ = self.callee(b, c.target)
        if isinstance(c.target, Ref):
            if typ in ("FC", "OB"):
                pass
            else:
                self.touch(b, net, c.target, "C", "call", conds, s)
            self.calls.append(CallSite(b, net, c.line, name, typ, c.target, conds, c, en))
        elif typ in ("R_EDGE", "F_EDGE"):
            for _ in self.expr_nodes(b, net, c.args[0].value, s, conds):
                pass
            self.touch(b, net, c.args[1].value, "RW", "edge", conds, s)
            return
        else:
            self.calls.append(CallSite(b, net, c.line, None, typ, None, conds, c, en))
        out_like = {"READ_DBL", "WRIT_DBL", "FILL_BLK", "MOVE_BLK", "UMOVE_BLK", "MOVE_BLK_VARIANT"}
        for a in c.args:
            if a.value is None:
                continue
            sec = self.param(name, a.name)
            if a.op == "=>" or (typ in out_like and (a.name or "").upper().startswith(("OUT", "DST", "DEST"))):
                if isinstance(a.value, Ref):
                    self.touch(b, net, a.value, "W", "out", conds, s)
            elif sec == "inout" and isinstance(a.value, Ref):
                self.touch(b, net, a.value, "RW", f"inout:{name}:{a.name}", conds, s)
            else:
                for _ in self.expr_nodes(b, net, a.value, s, conds):
                    pass

    def fix_inouts(self):
        """In/out parameters the called block never writes are only reads."""
        for _ in range(4):
            changed = False
            for a in self.accesses:
                if a.scope == "L" and "W" in a.rw:
                    sec, m = a.block.find_local(a.ref.name)
                    if sec == "inout" and m.name.lower() not in self.written_params.setdefault(a.block.name.lower(), set()):
                        if not a.kind.startswith("inout:") or self.writes_param(a.kind):
                            self.written_params[a.block.name.lower()].add(m.name.lower())
                            changed = True
            if not changed:
                break
        for a in self.accesses:
            if a.kind.startswith("inout:") and not self.writes_param(a.kind):
                a.rw = "R"

    def writes_param(self, kind):
        _, callee, param = kind.split(":", 2)
        return param.lower() in self.written_params.get(callee.lower(), ())

    # ---------- lookups ----------
    def find(self, scope, path, block=None):
        root = path.split(".")[0].split("[")[0]
        key = (scope, root) if scope != "L" else ("L", block.name.lower() + "#" + root)
        return [a for a in self.index.get(key, []) if overlap(a.path, path)]

    def reachable(self):
        """Blocks an OB calls, directly or through others."""
        seen, todo = set(), [b.name.lower() for b in self.plc.ordered("OB")]
        edges = self.edges()
        while todo:
            n = todo.pop()
            if n not in seen:
                seen.add(n)
                todo += [c.lower() for c in edges.get(n, ())]
        return seen

    def edges(self):
        out = {}
        for c in self.calls:
            if c.callee:
                out.setdefault(c.caller.name.lower(), {}).setdefault(c.callee, 0)
                out[c.caller.name.lower()][c.callee] += 1
        return out

    def cycles(self):
        edges, found = self.edges(), []

        def go(n, trail):
            for c in edges.get(n, ()):
                k = c.lower()
                if k in trail:
                    loop = trail[trail.index(k):]
                    if sorted(loop) not in [sorted(x) for x in found]:
                        found.append(loop)
                elif len(trail) < 60:
                    go(k, trail + [k])

        for b in self.plc.ordered("OB", "FB", "FC"):
            go(b.name.lower(), [b.name.lower()])
        return found


def simple_kind(t):
    if t is None or t.kind != "simple":
        return None
    n = t.name.upper()
    if n == "BOOL":
        return "Bool"
    if n in INTS:
        return "Int"
    if n in REALS:
        return "Real"
    if n in TIMES:
        return "Time"
    if "STRING" in n or n in ("CHAR", "WCHAR"):
        return "String"
    return None


def is_instance_type(t):
    return t is not None and t.kind == "simple" and t.name.upper() in (TIMER_TYPES | COUNTER_TYPES | EDGE_TYPES)


__all__ = ["Analysis", "show", "ref_text", "unwire", "path_of", "overlap", "place", "simple_kind", "is_instance_type",
           "walk_expr", "IEC_METHODS", "TIMER_TYPES", "COUNTER_TYPES", "EDGE_TYPES"]
