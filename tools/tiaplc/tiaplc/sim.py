"""A small PLC. Runs parsed ladder and SCL scan by scan, with IEC timers, counters and edges.

It's for testing logic before TIA, not a replacement for PLCSIM: no real I/O, no comms, no safety,
and system instructions it doesn't know stop the test with a clear message (or can be stubbed).
"""
import math
import random
import struct

from .analysis import Analysis, show
from .ast import Assign, Bin, Call, CallS, Case, For, If, Jump, Lit, Raw, Ref, Region, Repeat, Type, Un, While, walk_expr, walk_stmts
from .parser import SYSTEM_TYPES
from .project import ob_role, stmt_exprs

INT_RANGE = {"SINT": (-128, 127), "USINT": (0, 255), "INT": (-32768, 32767), "UINT": (0, 65535), "DINT": (-2**31, 2**31 - 1),
             "UDINT": (0, 2**32 - 1), "LINT": (-2**63, 2**63 - 1), "ULINT": (0, 2**64 - 1), "BYTE": (0, 255), "WORD": (0, 65535),
             "DWORD": (0, 2**32 - 1), "LWORD": (0, 2**64 - 1), "TIME": (-2**31, 2**31 - 1), "LTIME": (-2**63, 2**63 - 1)}
MAX_LOOPS = 200_000


class SimError(Exception):
    pass


class Arr:
    __slots__ = ("lo", "items")

    def __init__(self, lo, items):
        self.lo, self.items = lo, items

    def pos(self, i, line=0):
        if not isinstance(i, int) or isinstance(i, bool):
            raise SimError(f"array index {i!r} isn't a whole number (line {line})")
        if not self.lo <= i < self.lo + len(self.items):
            raise SimError(f"array index {i} is outside {self.lo}..{self.lo + len(self.items) - 1} (line {line})")
        return i - self.lo


class Obj(dict):
    """Structure, DB or instance. Keys are lower case. .types holds the member types."""
    __slots__ = ("types", "fb", "sys")

    def __init__(self):
        super().__init__()
        self.types, self.fb, self.sys = {}, None, None


class Slot:
    """A place that can be read and written."""
    __slots__ = ("box", "key", "type", "bit")

    def __init__(self, box, key, type_, bit=None):
        self.box, self.key, self.type, self.bit = box, key, type_, bit

    def get(self):
        v = self.box.items[self.key] if isinstance(self.box, Arr) else self.box[self.key]
        if self.bit is not None:
            size, n = self.bit
            return bool(v >> n & 1) if size == 1 else v >> n * size & (1 << size) - 1
        return v

    def set(self, v):
        if self.bit is not None:
            size, n = self.bit
            whole = Slot(self.box, self.key, None).get()
            mask = (1 << size) - 1 << n * size
            v = coerce(whole & ~mask | (int(v) << n * size & mask), self.type)
        else:
            v = coerce(v, self.type)
        if isinstance(self.box, Arr):
            self.box.items[self.key] = v
        else:
            self.box[self.key] = v


def copy(v):
    if isinstance(v, Obj):
        o = Obj()
        o.types, o.fb, o.sys = v.types, v.fb, v.sys
        for k, x in v.items():
            dict.__setitem__(o, k, copy(x))
        return o
    if isinstance(v, Arr):
        return Arr(v.lo, [copy(x) for x in v.items])
    return v


def spread(e):
    """Values of an array literal without the inner brackets, with 8(0) written out."""
    for v in e.value:
        n, item = v.value if isinstance(v, Lit) and v.type == "Repeat" else (1, v)
        for _ in range(n):
            if isinstance(item, Lit) and item.type == "Array":
                yield from spread(item)
            else:
                yield item


def missing_timers(plc):
    """Timer and counter DBs that TIA makes by itself under 'System blocks'. TiaExport can't export those, so they're made here."""
    out = {}
    for b in plc.ordered("OB", "FB", "FC"):
        for net in b.networks:
            for s, _ in walk_stmts(net.stmts):
                for e in stmt_exprs(s):
                    for c in walk_expr(e):
                        if isinstance(c, Call) and c.method and isinstance(c.target, Ref) and c.target.scope == "G" and not c.target.parts:
                            n = c.target.name.lower()
                            if n not in plc.blocks and n not in plc.tags:
                                out[n] = (c.target.name, "IEC_COUNTER" if c.method.startswith("CT") else "IEC_TIMER")
    return out


def invert(v, t):
    """NOT on a number: every bit of its own size."""
    n = t.name.upper() if t is not None else "WORD"
    lo, hi = INT_RANGE.get(n, INT_RANGE["WORD"])
    return ~v if lo < 0 else ~v & hi


def single(v):
    try:
        return struct.unpack("f", struct.pack("f", v))[0]
    except OverflowError:
        return math.inf if v > 0 else -math.inf


def coerce(v, t):
    if t is None or isinstance(v, (Obj, Arr)):
        return copy(v)
    n = t.name.upper()
    if n == "BOOL":
        return bool(v)
    if n in INT_RANGE:
        if isinstance(v, float):
            if n not in ("TIME", "LTIME"):
                raise SimError(f"a REAL value ({v}) is written to {t.name} without a conversion")
            v = int(v)
        lo, hi = INT_RANGE[n]
        v = int(v)
        return v if lo <= v <= hi else (v - lo) % (hi - lo + 1) + lo
    if n == "REAL":
        return single(float(v))
    if n == "LREAL":
        return float(v)
    if "STRING" in n and t.length is not None and isinstance(t.length, Lit):
        return str(v)[:t.length.value]
    return v


class _Exit(Exception):
    pass


class _Continue(Exception):
    pass


class _Return(Exception):
    pass


class _Goto(Exception):
    pass


class Frame:
    __slots__ = ("block", "data", "temp", "refs", "loops")

    def __init__(self, block, data):
        self.block, self.data, self.temp, self.refs, self.loops = block, data, Obj(), {}, 0


class Plc:
    def __init__(self, plc, an=None):
        self.plc, self.an = plc, an or Analysis(plc)
        self.now = 0
        self.stubs = {}
        self.tags, self.dbs = Obj(), {}
        self.absolute = {}
        for t in plc.tags.values():
            typ = self.plain_type(t.type)
            self.tags.types[t.name.lower()] = typ
            self.tags[t.name.lower()] = self.default(typ, None)
        for b in plc.ordered("DB", "IDB"):
            self.dbs[b.name.lower()] = self.make_db(b)
        for n, (_, kind) in missing_timers(plc).items():
            self.dbs[n] = self.default(Type("simple", kind), None)
        self.first = True
        self.depth = 0

    def plain_type(self, name):
        n = name.strip('"')
        return Type("named" if n.lower() in self.plc.types else "simple", n)

    # ---------- memory ----------
    def make_db(self, b):
        if b.kind == "IDB":
            o = self.default(Type("named" if b.instance_of.upper() not in SYSTEM_TYPES else "simple", b.instance_of), b)
        elif len(b.members) == 1 and b.members[0].name == "":
            return self.default(b.members[0].type, b)
        else:
            o = self.struct(b.members, b)
        f = Frame(b, o)
        for ref, v in b.inits:
            try:
                r = Ref("L", ref.name, ref.parts, ref.line)
                slot = self.slot(f, r)
                slot.set(self.init(v, slot.type, b))
            except SimError:
                pass
        return o

    def struct(self, members, block):
        o = Obj()
        for m in members:
            k = m.name.lower()
            o.types[k] = m.type
            v = self.default(m.type, block)
            o[k] = v if m.init is None else self.init(m.init, m.type, block, v)
        return o

    def default(self, t, block):
        n = t.name.upper()
        if t.kind == "array":
            lo, hi = t.dims[0]
            if lo is None:
                return Arr(0, [])
            f = Frame(block, Obj()) if block is not None else None
            a, z = (self.value(f, x) if f or not isinstance(x, Lit) else x.value for x in (lo, hi))
            rest = Type("array", "Array", dims=t.dims[1:], elem=t.elem) if len(t.dims) > 1 else t.elem
            if z - a > 100_000:
                raise SimError(f"array with {z - a + 1} elements is too big to simulate")
            return Arr(a, [self.default(rest, block) for _ in range(z - a + 1)])
        if t.kind == "struct":
            return self.struct(t.members, block)
        if t.kind == "named":
            u = self.plc.types.get(t.name.lower())
            if u:
                return self.struct(u.members, u)
            fb = self.plc.block(t.name)
            if fb and fb.kind == "FB":
                o = self.struct([m for sec, m in fb.locals() if sec in ("input", "output", "static")], fb)
                o.fb = fb
                for m in fb.sections.get("inout", []):
                    o.types[m.name.lower()] = m.type
                return o
            raise SimError(f'type "{t.name}" isn\'t in these files')
        if n in SYSTEM_TYPES and n.split("_")[0] in ("TON", "TOF", "TP", "TONR", "IEC", "CTU", "CTD", "CTUD", "R", "F") and not n.startswith("HW"):
            o = Obj()
            o.sys = n
            o.update({"in": False, "pt": 0, "q": False, "et": 0, "_start": 0, "_sum": 0, "_run": False, "cu": False, "cd": False, "r": False, "ld": False,
                      "pv": 0, "cv": 0, "qu": False, "qd": False, "clk": False, "_old": False, "_kind": n.split("_")[0]})
            return o
        if n == "BOOL":
            return False
        if n in ("REAL", "LREAL"):
            return 0.0
        if "STRING" in n or n in ("CHAR", "WCHAR"):
            return ""
        return 0

    def init(self, e, t, block, base=None):
        if isinstance(e, Lit) and e.type == "Default":
            return self.default(t, block)
        if isinstance(e, Lit) and e.type == "Array":
            out = base if isinstance(base, Arr) else self.default(t, block)
            if len(t.dims) > 1:                      # one flat list for all dimensions, or lists in lists
                cells, todo = [], [out]
                for _ in t.dims[1:]:
                    todo = [x for a in todo for x in a.items]
                for a in todo:
                    cells += [(a, i) for i in range(len(a.items))]
                for (a, i), v in zip(cells, spread(e)):
                    a.items[i] = self.init(v, t.elem, block)
                return out
            k = 0
            for v in e.value:
                n, item = v.value if isinstance(v, Lit) and v.type == "Repeat" else (1, v)
                for _ in range(n):
                    if k < len(out.items):
                        out.items[k] = self.init(item, t.elem, block)
                    k += 1
            return out
        if isinstance(e, Lit) and e.type == "Struct":
            out = base if isinstance(base, Obj) else self.default(t, block)
            for k, v in e.value:
                out[k.lower()] = self.init(v, out.types.get(k.lower()), block)
            return out
        return coerce(self.value(Frame(block, Obj()), e), t)

    # ---------- references ----------
    def slot(self, f, r):
        n = r.name.lower()
        if r.scope == "W":
            return Slot(f.temp, "wire#" + n, None)
        if r.scope == "L":
            if n in f.refs:
                s = f.refs[n]
            elif n in f.data:
                s = Slot(f.data, n, f.data.types.get(n))
            elif n in f.temp:
                s = Slot(f.temp, n, f.temp.types.get(n))
            else:
                raise SimError(f"#{r.name} isn't connected or declared in {f.block.name if f.block else 'the test'} (line {r.line})")
        elif r.scope == "A":
            tags = self.an.by_address.get(r.name.lstrip("%").upper())
            if tags:
                n = tags[0].name.lower()
                s = Slot(self.tags, n, self.tags.types[n])
            else:
                self.absolute.setdefault(r.name, False if "." in r.name or "X" in r.name.upper() else 0)
                s = Slot(self.absolute, r.name, None)
        else:
            if n in self.tags:
                s = Slot(self.tags, n, self.tags.types[n])
            elif n in self.dbs:
                s = Slot(self.dbs, n, None)
            else:
                raise SimError(f'"{r.name}" isn\'t a tag or DB in these files (line {r.line})')
        for k, v in r.parts:
            box = s.get()
            if k == "m":
                key = v.lower()
                if not isinstance(box, Obj) or key not in box and key not in ("q", "et"):
                    raise SimError(f"{r.name} has no '{v}' (line {r.line})")
                if box.sys:
                    self.refresh(box)
                s = Slot(box, key, box.types.get(key))
            elif k == "i":
                for x in v:
                    i = self.value(f, x)
                    if isinstance(box, str):
                        s = Slot({0: box[i - 1:i]}, 0, None)
                        break
                    if not isinstance(box, Arr):
                        raise SimError(f"{r.name} isn't an array (line {r.line})")
                    s = Slot(box, box.pos(i, r.line), None)
                    box = s.get()
                s.type = self.elem_type(f, r, s)
            else:
                size = {"X": 1, "B": 8, "W": 16, "D": 32}[v[1].upper()]
                s = Slot(s.box, s.key, s.type, (size, int(v[2:])))
        return s

    def elem_type(self, f, r, s):
        if f.block is None:
            return None
        k = max(i for i, p in enumerate(r.parts) if p[0] == "i")
        return self.an.type_of(f.block, Ref(r.scope, r.name, r.parts[:k + 1]))

    # ---------- expressions ----------
    def value(self, f, e):
        if isinstance(e, Lit):
            return e.value
        if isinstance(e, Ref):
            if f is not None and f.block is not None and e.scope in ("L", "?") and not e.parts:
                sec, m = f.block.find_local(e.name)
                if sec == "constant":
                    return coerce(self.value(f, m.init), m.type)
            if e.scope == "?":
                e = Ref("L", e.name, e.parts, e.line)
            if e.scope == "G" and not e.parts and e.name.lower() in self.plc.constants:
                return self.value(f, self.plc.constants[e.name.lower()])
            return self.slot(f, e).get()
        if isinstance(e, Un):
            v = self.value(f, e.a)
            if e.op == "NOT":
                return not v if isinstance(v, bool) else invert(v, self.an.type_of(f.block, e.a) if isinstance(e.a, Ref) and f.block is not None else None)
            return -v
        if isinstance(e, Bin):
            return self.binary(f, e)
        if isinstance(e, Call):
            return self.call(f, e)
        raise SimError(f"can't calculate {show(e)}")

    def binary(self, f, e):
        op = e.op
        a = self.value(f, e.a)
        b = self.value(f, e.b)
        if op in ("AND", "OR", "XOR"):
            if isinstance(a, bool) != isinstance(b, bool):
                raise SimError(f"{show(e)} mixes Bool and number (line {e.line})")
            return a & b if op == "AND" else a | b if op == "OR" else a ^ b
        if op in ("=", "<>"):
            return (a == b) == (op == "=")
        if op in ("<", ">", "<=", ">="):
            return {"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]
        if isinstance(a, bool) or isinstance(b, bool):
            raise SimError(f"{show(e)} does math on a Bool (line {e.line})")
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if op == "**":
            return float(a) ** b
        if b == 0:
            raise SimError(f"division by 0 in {show(e)} (line {e.line})")
        if op == "MOD":
            return int(math.fmod(a, b))
        if isinstance(a, float) or isinstance(b, float):
            return a / b
        q = abs(a) // abs(b)
        return q if (a < 0) == (b < 0) else -q

    # ---------- calls ----------
    def call(self, f, c, en=True):
        if isinstance(c.target, str):
            return self.function(f, c)
        name, typ = self.an.callee(f.block, c.target) if f.block is not None else (c.target.name, "?")
        if c.target.scope == "G" and self.plc.block(c.target.name) and self.plc.block(c.target.name).kind == "FC":
            return self.run_fc(f, self.plc.block(c.target.name), c)
        if name and name.lower() in self.stubs:
            return self.stubs[name.lower()]
        inst = self.slot(f, c.target).get()
        if not isinstance(inst, Obj):
            raise SimError(f"{show(c)} isn't a block call (line {c.line})")
        if inst.sys:
            return self.system(f, inst, c)
        if inst.fb is None:
            raise SimError(f"{c.target.name} isn't an instance of an FB (line {c.line})")
        self.run_block(inst.fb, inst, f, c)

    def bind(self, f, block, data, c):
        """Inputs in, in/outs by reference. Returns the output connections."""
        refs, outs = {}, []
        order = [m for sec in ("input", "inout") for m in block.sections.get(sec, [])]
        for k, a in enumerate(c.args):
            name = a.name.lower() if a.name else (order[k].name.lower() if k < len(order) else None)
            if name is None or a.value is None or name in ("en", "eno"):
                continue
            sec, m = block.find_local(name)
            if sec is None:
                raise SimError(f"{block.name} has no parameter {a.name} (line {c.line})")
            if a.op == "=>":
                outs.append((name, a.value))
            elif sec == "inout":
                refs[name] = self.slot(f, a.value)
            else:
                data[name] = coerce(self.value(f, a.value), m.type)
        for m in block.sections.get("inout", []):
            if m.name.lower() not in refs and c.args is not None and f is not None and f.block is not None:
                raise SimError(f"{block.name} is called without its in/out '{m.name}' (line {c.line})")
        return refs, outs

    def run_fc(self, f, fc, c):
        if fc.name.lower() in self.stubs:
            return self.stubs[fc.name.lower()]
        data = self.struct([m for sec, m in fc.locals() if sec in ("input", "output", "return")], fc)
        refs, outs = self.bind(f, fc, data, c)
        self.execute(fc, data, refs)
        for n, r in outs:
            self.slot(f, r).set(data[n])
        return data.get(fc.name.lower())

    def run_block(self, fb, inst, f, c, refs=None):
        refs, outs = self.bind(f, fb, inst, c) if c is not None else (refs or {}, [])
        self.execute(fb, inst, refs)
        for n, r in outs:
            self.slot(f, r).set(inst[n])

    def execute(self, block, data, refs):
        self.depth += 1
        if self.depth > 24:
            self.depth = 0
            raise SimError(f"{block.name}: blocks are nested more than 24 deep. Do they call each other?")
        fr = Frame(block, data)
        fr.refs = refs
        for m in block.sections.get("temp", []):
            k = m.name.lower()
            fr.temp.types[k] = m.type
            fr.temp[k] = self.default(m.type, block)
        try:
            k, jumps = 0, 0
            while k < len(block.networks):
                net = block.networks[k]
                if net.errors:
                    raise SimError(f"{block.name} network {net.no} has a syntax error: {net.errors[0][1]}")
                try:
                    self.run(fr, net.stmts)
                    k += 1
                except _Goto as g:
                    jumps += 1
                    label = str(g).lower()
                    k = next((i for i, n in enumerate(block.networks) if label in [x.lower() for x in n.labels]), None)
                    if k is None or jumps > 1000:
                        raise SimError(f"{block.name}: jump to '{g}' {'never ends' if k is not None else 'has no label'}") from None
        except _Return:
            pass
        finally:
            self.depth = max(0, self.depth - 1)

    # ---------- statements ----------
    def truth(self, f, e, line):
        v = self.value(f, e)
        if not isinstance(v, bool):
            raise SimError(f"{show(e)} isn't a Bool (line {line})")
        return v

    def run(self, f, stmts):
        for s in stmts:
            if isinstance(s, Assign):
                v = self.value(f, s.value)
                if s.target.scope == "W":
                    f.temp["wire#" + s.target.name.lower()] = v
                else:
                    try:
                        self.slot(f, s.target).set(v)
                    except SimError as e:
                        raise SimError(f"{e}" if "line" in str(e) else f"{e} (line {s.line})") from None
            elif isinstance(s, If):
                for c, body in s.branches:
                    if self.truth(f, c, s.line):
                        self.run(f, body)
                        break
                else:
                    if s.orelse:
                        self.run(f, s.orelse)
            elif isinstance(s, CallS):
                if s.en is None or self.value(f, s.en):
                    self.call(f, s.call)
            elif isinstance(s, Case):
                v = self.value(f, s.sel)
                for labels, body in s.branches:
                    if any(self.value(f, x[0]) <= v <= self.value(f, x[1]) if isinstance(x, tuple) else v == self.value(f, x) for x in labels):
                        self.run(f, body)
                        break
                else:
                    if s.orelse:
                        self.run(f, s.orelse)
            elif isinstance(s, For):
                var = self.slot(f, s.var)
                var.set(self.value(f, s.start))
                stop, step = self.value(f, s.stop), self.value(f, s.step) if s.step is not None else 1
                if step == 0:
                    raise SimError(f"FOR loop with step 0 (line {s.line})")
                while var.get() <= stop if step > 0 else var.get() >= stop:
                    if not self.loop(f, s):
                        break
                    before = var.get()
                    var.set(before + step)
                    if (var.get() > before) != (step > 0):
                        raise SimError(f"the loop counter #{s.var.name} overflows (line {s.line})")
            elif isinstance(s, While):
                while self.truth(f, s.cond, s.line):
                    if not self.loop(f, s):
                        break
            elif isinstance(s, Repeat):
                while self.loop(f, s) and not self.truth(f, s.cond, s.line):
                    pass
            elif isinstance(s, Region):
                self.run(f, s.body)
            elif isinstance(s, Jump):
                if s.kind == "LABEL" or s.cond is not None and not self.value(f, s.cond):
                    continue
                raise {"EXIT": _Exit, "CONTINUE": _Continue, "RETURN": _Return, "GOTO": _Goto}[s.kind](s.label)
            elif isinstance(s, Raw):
                raise SimError(f"line {s.line} couldn't be read: {s.text[:60]}")

    def loop(self, f, s):
        f.loops += 1
        if f.loops > MAX_LOOPS:
            raise SimError(f"the loop at line {s.line} never ends (watchdog)")
        try:
            self.run(f, s.body)
        except _Continue:
            pass
        except _Exit:
            return False
        return True

    # ---------- timers, counters, edges ----------
    def refresh(self, t):
        kind, el = t["_kind"], self.now - t["_start"]
        if kind == "TON":
            t["et"] = min(max(el, 0), t["pt"]) if t["in"] else 0
            t["q"] = t["in"] and el >= t["pt"]
        elif kind == "TOF":
            if t["_run"]:
                t["et"] = min(el, t["pt"])
                if el >= t["pt"]:
                    t["q"], t["_run"] = False, False
        elif kind == "TP":
            if t["_run"]:
                t["et"] = min(el, t["pt"])
                if el >= t["pt"]:
                    t["q"], t["_run"] = False, False
            if not t["_run"] and not t["in"]:
                t["et"] = 0
        elif kind == "TONR":
            if t["in"]:
                t["et"] = min(t["_sum"] + el, t["pt"])
            t["q"] = t["q"] or (t["et"] >= t["pt"] and t["in"])

    def system(self, f, t, c):
        kind = c.method or t.sys.split("_")[0]
        if kind == "IEC":
            raise SimError(f"{show(c)}: say which timer or counter it is, e.g. .TON( ... ) (line {c.line})")
        if kind in ("R", "F"):
            kind = t.sys
        t["_kind"] = kind
        self.refresh(t)
        args, outs = {}, []
        order = {"R_TRIG": ["clk"], "F_TRIG": ["clk"], "CTU": ["cu", "r", "pv"], "CTD": ["cd", "ld", "pv"], "CTUD": ["cu", "cd", "r", "ld", "pv"]}.get(kind, ["in", "pt"])
        for k, a in enumerate(c.args):
            n = (a.name or (order[k] if k < len(order) else "")).lower()
            if a.value is None:
                continue
            if a.op == "=>":
                outs.append((n, a.value))
            else:
                args[n] = self.value(f, a.value)
        for n in ("pt", "pv"):
            if n in args:
                t[n] = args[n]
        if kind in ("TON", "TOF", "TP", "TONR"):
            was, now = t["in"], bool(args.get("in", t["in"]))
            if kind == "TONR" and args.get("r"):
                t.update({"_sum": 0, "et": 0, "q": False, "_start": self.now})
            if now and not was:
                if kind != "TP" or not t["_run"]:
                    t["_start"] = self.now
                if kind == "TP" and not t["_run"]:
                    t["q"], t["_run"] = True, True
                if kind == "TOF":
                    t["q"], t["_run"], t["et"] = True, False, 0
            if was and not now:
                if kind == "TOF":
                    t["_start"], t["_run"] = self.now, True
                if kind == "TONR":
                    t["_sum"] = t["et"]
            t["in"] = now
            self.refresh(t)
        elif kind in ("CTU", "CTD", "CTUD"):
            up, down = bool(args.get("cu", False)), bool(args.get("cd", False))
            if args.get("r"):
                t["cv"] = 0
            elif args.get("ld"):
                t["cv"] = t["pv"]
            else:
                t["cv"] += (up and not t["cu"]) - (down and not t["cd"])
            t["cu"], t["cd"] = up, down
            t["qu"], t["qd"] = t["cv"] >= t["pv"], t["cv"] <= 0
            t["q"] = t["qd"] if kind == "CTD" else t["qu"]
        elif kind in ("R_TRIG", "F_TRIG"):
            clk = bool(args.get("clk", t["clk"]))
            t["q"] = clk and not t["_old"] if kind == "R_TRIG" else not clk and t["_old"]
            t["_old"], t["clk"] = clk, clk
        else:
            raise SimError(f"can't simulate {t.sys} (line {c.line})")
        for n, r in outs:
            self.slot(f, r).set(t[n])

    # ---------- built-in functions ----------
    def function(self, f, c):
        n = c.target.upper()
        if n in ("R_EDGE", "F_EDGE"):
            now = bool(self.value(f, c.args[0].value))
            mem = self.slot(f, c.args[1].value)
            old = mem.get()
            mem.set(now)
            return now and not old if n == "R_EDGE" else old and not now
        if n.lower() in self.stubs:
            return self.stubs[n.lower()]
        if n in ("UPPER_BOUND", "LOWER_BOUND"):
            arr = self.value(f, next(a.value for a in c.args if a.name is None or a.name.upper() == "ARR"))
            return arr.lo + (len(arr.items) - 1 if n[0] == "U" else 0)
        named = {(a.name or str(k)).upper(): a for k, a in enumerate(c.args)}
        vals = [self.value(f, a.value) for a in c.args if a.op != "=>" and a.value is not None]

        def arg(*names):
            for x in names:
                if x in named and named[x].value is not None:
                    return self.value(f, named[x].value)
            raise SimError(f"{n} needs {names[0]} (line {c.line})")

        if "_TO_" in n:
            return convert(vals[0], *n.split("_TO_", 1), c.line)
        if n in ("TIME_TCK",):
            return self.now
        if n == "ABS":
            return abs(vals[0])
        if n == "MIN":
            return min(vals)
        if n == "MAX":
            return max(vals)
        if n == "LIMIT":
            lo, v, hi = arg("MN", "0"), arg("IN", "1"), arg("MX", "2")
            return min(max(v, lo), hi)
        if n == "SEL":
            return arg("IN1", "2") if arg("G", "0") else arg("IN0", "1")
        if n == "NORM_X":
            lo, v, hi = arg("MIN", "0"), arg("VALUE", "1"), arg("MAX", "2")
            if hi == lo:
                raise SimError(f"NORM_X with MIN = MAX (line {c.line})")
            return (v - lo) / (hi - lo)
        if n == "SCALE_X":
            lo, v, hi = arg("MIN", "0"), arg("VALUE", "1"), arg("MAX", "2")
            r = v * (hi - lo) + lo
            return r if isinstance(lo, float) or isinstance(hi, float) else round(r)
        if n in ("SQRT", "SQR", "LN", "EXP", "SIN", "COS", "TAN", "ASIN", "ACOS", "ATAN"):
            v = float(vals[0])
            try:
                return {"SQRT": math.sqrt, "SQR": lambda x: x * x, "LN": math.log, "EXP": math.exp, "SIN": math.sin, "COS": math.cos, "TAN": math.tan,
                        "ASIN": math.asin, "ACOS": math.acos, "ATAN": math.atan}[n](v)
            except (ValueError, OverflowError):
                raise SimError(f"{n}({v}) has no valid result (line {c.line})") from None
        if n in ("ROUND", "TRUNC", "CEIL", "FLOOR"):
            if isinstance(vals[0], float) and not abs(vals[0]) < 2 ** 53:
                raise SimError(f"{n} got an invalid number (line {c.line})")
            return int({"ROUND": round, "TRUNC": math.trunc, "CEIL": math.ceil, "FLOOR": math.floor}[n](vals[0]))
        if n == "FRAC":
            return math.modf(vals[0])[0]
        if n in ("SHL", "SHR"):
            return vals[0] << vals[1] & 0xFFFFFFFF if n == "SHL" else vals[0] >> vals[1]
        if n == "NEG":
            return -vals[0]
        if n in ("CONVERT", "MOVE"):
            return vals[0]
        if n == "IS_VALID":
            return not (isinstance(vals[0], float) and (math.isnan(vals[0]) or math.isinf(vals[0])))
        if n == "CONCAT":
            return "".join(vals)
        if n == "LEN":
            return len(vals[0])
        if n in ("LEFT", "RIGHT"):
            k = max(0, vals[1])
            return vals[0][:k] if n == "LEFT" else vals[0][max(0, len(vals[0]) - k):]
        if n == "MID":
            s, ln, p = arg("IN", "0"), arg("L", "1"), arg("P", "2")
            return s[max(0, p - 1):max(0, p - 1 + ln)]
        raise SimError(f"can't simulate {c.target} (line {c.line}). Add  stub {c.target} = <value>  to the test if it doesn't matter here")

    # ---------- scan ----------
    def scan(self, dt):
        self.now += dt
        for b in cycle(self.plc, self.first):
            self.execute(b, self.struct([m for sec, m in b.locals() if sec in ("input", "output")], b), {})
        self.first = False


def cycle(plc, first):
    """The OBs one scan runs, in order."""
    obs = plc.ordered("OB")
    cyc = sorted((b for b in obs if ob_role(b) == "cyclic"), key=lambda b: (b.name.lower() != "main", b.name.lower()))
    return ([b for b in obs if ob_role(b) == "startup"] if first else []) + cyc


def convert(v, frm, to, line):
    if to in ("REAL", "LREAL"):
        return single(float(v)) if to == "REAL" else float(v)
    if to == "BOOL":
        return bool(v)
    if to in ("STRING", "WSTRING"):
        return f"{v:+d}" if isinstance(v, int) and frm in ("INT", "DINT", "SINT") else str(v)
    if isinstance(v, str):
        try:
            v = float(v) if "." in v else int(v)
        except ValueError:
            raise SimError(f"'{v}' isn't a number (line {line})") from None
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            raise SimError(f"{frm}_TO_{to} got an invalid number (line {line})")
        v = round(v)
    if to in INT_RANGE:
        lo, hi = INT_RANGE[to]
        if not lo <= int(v) <= hi and frm in ("REAL", "LREAL"):
            raise SimError(f"{v} doesn't fit in {to} (line {line})")
        return coerce(int(v), Type("simple", to))
    return v


# ======================= test files =======================
class Unit:
    """The block under test, or the whole program."""

    def __init__(self, plc, an, name):
        self.sim = Plc(plc, an)
        self.name = name
        self.block = None
        self.data = Obj()
        self.refs = {}
        self.store = Obj()
        if name:
            b = plc.block(name)
            if b is None or b.kind not in ("FB", "FC", "OB"):
                raise SimError(f'block "{name}" isn\'t in these files. Found: {", ".join(x.name for x in plc.ordered("FB", "FC"))}')
            self.block = b
            keep = ("input", "output", "static") if b.kind == "FB" else ("input", "output", "return")
            self.data = self.sim.struct([m for sec, m in b.locals() if sec in keep], b)
            self.data.fb = b
            for m in b.sections.get("inout", []):
                k = m.name.lower()
                self.store.types[k] = m.type
                self.store[k] = self.sim.default(m.type, b)
                self.refs[k] = Slot(self.store, k, m.type)

    def scan(self, dt):
        if self.block is None:
            return self.sim.scan(dt)
        self.sim.now += dt
        self.sim.execute(self.block, self.data, self.refs)

    def frame(self):
        f = Frame(self.block, self.data)
        f.refs = self.refs
        return f

    def fix(self, e):
        from .ast import walk_expr
        for r in walk_expr(e):
            if isinstance(r, Ref) and r.scope == "?":
                n = r.name.lower()
                r.scope = "L" if self.block is not None and (n in self.data or n in self.refs or self.block.find_local(n)[0] == "constant") else "G"
        return e

    def inputs(self):
        """(name, slot) of everything a fuzz test may change."""
        if self.block is not None:
            return [(m.name, Slot(self.data, m.name.lower(), m.type)) for m in self.block.sections.get("input", [])]
        return [(t.name, Slot(self.sim.tags, t.name.lower(), self.sim.tags.types[t.name.lower()])) for t in self.sim.plc.tags.values() if t.area in ("I", "E")]


class Result:
    def __init__(self, name, line):
        self.name, self.line, self.error, self.trace = name, line, None, []

    @property
    def ok(self):
        return self.error is None


def run_tests(plc, text, seed=None, machine=None, watch=None):
    """Runs one .plctest file. machine is the text of machine.txt, for files that say 'machine'. Returns a list of Result.

    watch: an object with start(unit), step() after every scan and moment(name). The manual takes its pictures with it."""
    from .machine import Machine, Timeline, id_of
    from .parser import ParseError, Parser
    an = Analysis(plc)
    unit_name, scan_ms, stubs, closed = None, 100, {}, False
    tests, cur = [], None
    for no, raw in enumerate(text.splitlines(), 1):
        line = strip_comment(raw).strip()
        if not line:
            continue
        word, _, rest = line.partition(" ")
        w = word.lower()
        if w == "unit":
            unit_name = rest.strip().strip('"')
        elif w == "program":
            unit_name = None
        elif w == "machine" and cur is None:
            if machine is None:
                raise SimError(f"line {no}: this test needs a machine.txt next to the code. It says what the machine does with the outputs, see docs/plctest.md")
            closed = True
        elif w == "scan" and cur is None:
            scan_ms = duration(rest, no)
        elif w == "stub":
            k, _, v = rest.partition("=")
            stubs[k.strip().strip('"').lower()] = Parser(v).expr().value
        elif w in ("test", "fuzz"):
            cur = (w, rest, no, [], unit_name, scan_ms)
            tests.append(cur)
        elif cur is None:
            raise SimError(f"line {no}: '{line}' comes before the first test")
        else:
            cur[3].append((no, line))
    out = []
    for kind, head, no, steps, uname, ms in tests:
        name = head.split('"')[1] if head.count('"') >= 2 else head
        res = Result(name, no)
        out.append(res)
        try:
            u = Unit(plc, an, uname)
            u.sim.stubs = stubs
            always, keep = [], []
            plant = u.machine = Machine(u, machine) if closed else None
            log = Timeline(u)
            res.log = log.lines
            if watch:
                watch.start(u)

            def expr(s, ln):
                try:
                    p = Parser(s)
                    e = p.expr()
                    if p.t.kind != "eof":
                        raise ParseError(f"didn't expect '{p.t.text}'", ln)
                    return u.fix(e)
                except ParseError as x:
                    raise SimError(f"line {ln}: {x}") from None

            def set_(s, ln):
                target, _, v = s.partition(":=") if ":=" in s else s.partition("=")
                t, e = expr(target, ln), expr(v, ln)
                if not isinstance(t, Ref):
                    raise SimError(f"line {ln}: can't set {target.strip()}")
                slot = u.sim.slot(u.frame(), t)
                slot.set(u.sim.value(u.frame(), e))
                if plant and id_of(slot) in plant.driven:       # you hold it, the machine doesn't get it back until 'release'
                    plant.held.add(id_of(slot))

            def check(e, s, ln):
                v = u.sim.value(u.frame(), e)
                if v is not True:
                    raise SimError(f"line {ln}: expected {s} but got {explain_values(u, e)} at t = {u.sim.now / 1000:g} s")

            def step(dt):
                if plant:
                    plant.step(dt)
                u.scan(dt)
                if kind == "test":
                    log.look()
                if watch:
                    watch.step()
                for ln, s, e in always:
                    v = u.sim.value(u.frame(), e)
                    if v is not True:
                        raise SimError(f"line {ln}: 'always {s}' broke at t = {u.sim.now / 1000:g} s: {explain_values(u, e)}")

            body = []
            for ln, s in steps:
                w, _, rest = s.partition(" ")
                if w.lower() == "always":
                    always.append((ln, rest, expr(rest, ln)))
                    if kind == "test":
                        body.append((ln, "always", rest))
                elif kind == "fuzz" and w.lower() == "keep":
                    keep.append((ln, rest))
                else:
                    body.append((ln, w.lower(), s if w.lower() not in ("run", "expect", "scan") else rest))
            for ln, w, s in body:
                if w == "always":
                    continue
                if w == "moment":
                    if watch:
                        watch.moment(s.partition(" ")[2].strip().strip('"'))
                elif w == "release":
                    slot = u.sim.slot(u.frame(), expr(s.partition(" ")[2], ln))
                    if plant is None or id_of(slot) not in plant.driven:
                        raise SimError(f"line {ln}: the machine doesn't move {s.partition(' ')[2]}")
                    plant.held.discard(id_of(slot))
                    log.note(s)
                elif w in ("run", "scan"):
                    n = s.lower().split()
                    if n and n[0] == "until":
                        goal, _, most = s.partition(" ")[2].partition(" max ")
                        goal, end = goal.strip(), u.sim.now + (duration(most, ln) if most else 600000)
                        e = expr(goal, ln)
                        while u.sim.value(u.frame(), e) is not True:
                            if u.sim.now >= end:
                                raise SimError(f"line {ln}: {goal} never happened in {(duration(most, ln) if most else 600000) / 1000:g} s: {explain_values(u, e)}")
                            step(ms)
                    elif not n or (n[0].isdigit() and (len(n) == 1 or n[1].startswith("scan"))):
                        for _ in range(int(n[0]) if n else 1):
                            step(ms)
                    else:
                        end = u.sim.now + duration(s, ln)
                        while u.sim.now < end:
                            step(min(ms, end - u.sim.now))
                elif w == "expect":
                    check(expr(s, ln), s, ln)
                else:
                    log.note(s)
                    set_(s, ln)
            if kind == "fuzz":
                fuzz(u, head, ms, keep, set_, step, res, seed, no)
        except SimError as e:
            res.error = str(e)
        except RecursionError:
            res.error = "the program calls itself too deep"
    return out


def fuzz(u, head, ms, keep, set_, step, res, seed, no):
    """Random inputs for many scans. Looks for any moment where an 'always' line isn't true."""
    words = head.split('"')[-1].lower().split()
    scans = next((int(w) for w in words if w.isdigit()), 2000)
    rnd = random.Random(seed if seed is not None else scans * 7919 + no)
    fixed = {s.split("=")[0].strip(": ").strip('"#').lower() for _, s in keep}
    from .machine import id_of
    plant = getattr(u, "machine", None)
    inputs = [(n, s) for n, s in u.inputs() if n.lower() not in fixed and not (plant and id_of(s) in plant.driven)]
    history = []
    for k in range(scans):
        for ln, s in keep:
            set_(s, ln)
        changed = {}
        for n, slot in inputs:
            t = slot.type.name.upper()
            if t == "BOOL":
                if rnd.random() < 0.15:
                    slot.set(not slot.get())
                    changed[n] = slot.get()
            elif t in INT_RANGE and rnd.random() < 0.1:
                lo, hi = INT_RANGE[t]
                if t in ("TIME", "LTIME"):
                    slot.set(rnd.choice([0, 100, 1000, 5000]))
                else:
                    slot.set(rnd.choice([0, 1, -1 if lo < 0 else 2, lo, hi, 27648 if hi >= 27648 else hi, rnd.randint(lo, hi)]))
                changed[n] = slot.get()
            elif t in ("REAL", "LREAL") and rnd.random() < 0.1:
                slot.set(rnd.choice([0.0, 1.0, -1.0, 100.0, rnd.uniform(-1000, 1000)]))
                changed[n] = slot.get()
        if changed:
            history.append(f"scan {k + 1}: " + ", ".join(f"{a} = {str(b).upper() if isinstance(b, bool) else b}" for a, b in changed.items()))
        try:
            step(ms * rnd.choice([1, 1, 1, 5, 20]))
        except SimError as e:
            res.trace = history[-6:]
            raise SimError(f"{e}\n      after {k + 1} random scans. Last changes: " + "; ".join(history[-4:])) from None


def explain_values(u, e):
    from .ast import walk_expr
    out = {}
    for r in walk_expr(e):
        if isinstance(r, Ref):
            v = u.sim.value(u.frame(), r)
            if not isinstance(v, (Obj, Arr)):
                out[show(r).lstrip("#")] = str(v).upper() if isinstance(v, bool) else v
    return ", ".join(f"{k} = {v}" for k, v in out.items()) or "FALSE"


def strip_comment(s):
    for mark in ("//", " # "):
        k = s.find(mark)
        if k >= 0 and s[:k].count('"') % 2 == 0:
            s = s[:k]
    return "" if s.lstrip().startswith("# ") or s.strip() == "#" else s


def duration(s, line):
    from .parser import time_ms
    v = time_ms(s.strip().lower().replace("t#", ""))
    if v <= 0:
        raise SimError(f"line {line}: '{s}' isn't a time. Use 500ms, 2s or 1m30s")
    return int(v)
