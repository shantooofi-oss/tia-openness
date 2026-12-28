"""Turns a program into one web page that runs it: 'tiaplc play'.

The parsed blocks (tiaplc.ast) become JavaScript that does exactly what sim.py does, value for value. The tests run both
side by side. All PLC memory sits in one flat array, so a snapshot, a rewind or a replay of the last scan is one copy.

Every block is written twice: a plain version that's fast, and one that also notes every value it uses. The page runs the
second one only for the block you're looking at, and for the 'why' search.
"""
import json
import math
import re

from . import DISCLAIMER, __version__, sim
from .analysis import Analysis, ref_text, show, simple_kind, unwire  # noqa: F401
from .ast import Assign, Bin, Call, CallS, Case, For, If, Jump, Lit, Raw, Ref, Region, Repeat, Type, Un, While, walk_expr, walk_stmts
from .parser import IEC_METHODS, SYSTEM_TYPES, ParseError, Parser
from .project import ob_role, stmt_exprs

SYS = ["in", "pt", "q", "et", "_start", "_sum", "_run", "cu", "cd", "r", "ld", "pv", "cv", "qu", "qd", "clk", "_old", "_kind"]
SYS_KIND = {"IEC": 0, "TON": 1, "TOF": 2, "TP": 3, "TONR": 4, "CTU": 5, "CTD": 6, "CTUD": 7, "R_TRIG": 8, "F_TRIG": 9, "R": 8, "F": 9}
SYS_TYPE = {"pt": "Time", "et": "Time", "_start": "Time", "_sum": "Time", "pv": "Int", "cv": "Int", "_kind": "Int"}
SHOWN = {"T": ["in", "pt", "q", "et"], "C": ["cu", "cd", "r", "ld", "pv", "cv", "qu", "qd"], "E": ["clk", "q"]}
WRAP = {"SINT": "i8", "USINT": "u8", "BYTE": "u8", "INT": "i16", "UINT": "u16", "WORD": "u16", "DINT": "i32", "UDINT": "u32", "DWORD": "u32",
        "TIME": "i32"}
TIMES = {"TIME", "LTIME", "S5TIME"}


class Stop(Exception):
    """Something that can't be run. The page skips it and says so, the strict build stops the PLC there."""


# ======================= memory layout =======================
class Layout:
    """How one type sits in memory: b Bool, i whole number, t time, r Real, l LReal, s text, o structure, a array, y timer/counter/edge."""
    __slots__ = ("kind", "name", "size", "members", "by", "lo", "n", "elem", "cut", "fb", "id", "text")

    def __init__(self, kind, name, size=1):
        self.kind, self.name, self.size = kind, name, size
        self.members, self.by, self.lo, self.n, self.elem, self.cut, self.fb, self.id = [], {}, None, None, None, None, None, None
        self.text = kind == "s"          # holds any text

    def add(self, name, layout, note="", section=""):
        self.members.append((name, self.size, layout, note, section))
        self.by[name.lower()] = (self.size, layout)
        self.size += layout.size
        self.text |= layout.text


class Program:
    """One PLC, compiled. strict=True stops the PLC at anything unknown, like the tests do."""

    def __init__(self, prj, plc, unit=None, strict=False):
        self.prj, self.plc, self.strict = prj, plc, strict
        self.an = Analysis(plc)
        self.notes = {}                  # (what, where) -> text: everything that isn't simulated
        self.sim = Quiet(plc, self.an, self)
        self.cache, self.types = {}, []
        self.size, self.image = 0, {}
        self.roots = {}                  # lower name -> (kind, name, base, layout)
        self.cells = {}                  # absolute addresses without a tag
        self.tids, self.trace_type = 0, []
        self.blocks = {}                 # lower name -> Code
        for t in plc.tags.values():
            self.root("tag", t.name, self.of(self.sim.plain_type(t.type), None), self.sim.tags[t.name.lower()])
        for b in plc.ordered("DB", "IDB"):
            self.root("db", b.name, self.db_layout(b), self.sim.dbs[b.name.lower()])
        for n, (name, kind) in sim.missing_timers(plc).items():
            self.root("db", name, self.of(Type("simple", kind), None), self.sim.dbs[n])
        code = plc.ordered("OB", "FB", "FC")
        self.loops = recursion(self.an)
        for k, b in enumerate(code):
            self.blocks[b.name.lower()] = Code(self, b, k)
        self.unit = None
        if unit:
            self.unit = self.make_unit(self.blocks[unit.lower()])
        for c in self.blocks.values():
            c.compile()

    # ---------- layout ----------
    def of(self, t, block):
        if t.kind == "named":
            key = t.name.lower()
            if key in self.cache:
                return self.cache[key]
            u, fb = self.plc.types.get(key), self.plc.block(t.name)
            out = self.cache[key] = Layout("o", t.name, 0)
            if u:
                for m in u.members:
                    out.add(m.name, self.of(m.type, u), m.comment)
            elif fb and fb.kind == "FB":
                out.fb = fb
                for sec, m in fb.locals():
                    if sec in ("input", "output", "static"):
                        out.add(m.name, self.of(m.type, fb), m.comment, sec)
            else:
                self.note(f'Type "{t.name}" isn\'t in the export', "")
            return self.known(out)
        if t.kind in ("struct", "array"):
            if id(t) in self.cache:
                return self.cache[id(t)][0]
            if t.kind == "struct":
                out = Layout("o", "Struct", 0)
                for m in t.members:
                    out.add(m.name, self.of(m.type, block), m.comment)
            else:
                lo, hi = t.dims[0]
                rest = Type("array", "Array", dims=t.dims[1:], elem=t.elem) if len(t.dims) > 1 else t.elem
                out = Layout("a", "Array", 0)
                out.elem = self.of(rest, block)
                out.text = out.elem.text
                if lo is not None:
                    f = sim.Frame(block, sim.Obj()) if block is not None else None
                    a, z = (self.sim.value(f, x) if f or not isinstance(x, Lit) else x.value for x in (lo, hi))
                    out.lo, out.n = a, z - a + 1
                    out.size = out.n * out.elem.size
            self.cache[id(t)] = (out, t)
            return self.known(out)
        n = t.name.upper()
        cut = t.length.value if "STRING" in n and isinstance(t.length, Lit) else None
        key = (n, cut)
        if key not in self.cache:
            kind = "y" if is_system(n) else "b" if n == "BOOL" else "r" if n == "REAL" else "l" if n == "LREAL" else "t" if n in TIMES else \
                "s" if "STRING" in n or n in ("CHAR", "WCHAR") or n in ("DATE", "TOD", "TIME_OF_DAY", "LTOD", "LTIME_OF_DAY", "DT", "DATE_AND_TIME", "LDT") else "i"
            out = self.cache[key] = Layout(kind, t.name, len(SYS) if kind == "y" else 1)
            out.cut = cut
            self.known(out)
        return self.cache[key]

    def known(self, layout):
        layout.id = len(self.types)
        self.types.append(layout)
        return layout

    def db_layout(self, b):
        if b.kind == "IDB":
            return self.of(Type("simple" if b.instance_of.upper() in SYSTEM_TYPES else "named", b.instance_of), b)
        if len(b.members) == 1 and b.members[0].name == "":
            return self.of(b.members[0].type, b)
        out = Layout("o", "DB", 0)
        for m in b.members:
            out.add(m.name, self.of(m.type, b), m.comment)
        return self.known(out)

    def take(self, layout, value=None):
        base = self.size
        self.size += layout.size
        if value is not None:
            self.fill(layout, value, base)
        return base

    def root(self, kind, name, layout, value):
        base = self.take(layout, value)
        self.roots.setdefault(name.lower(), (kind, name, base, layout))
        return base

    def fill(self, layout, v, at):
        for k, x in flat(layout, v):
            if x not in (0, 0.0, "", False, None):
                self.image[at + k] = x

    def cell(self, address):
        if address not in self.cells:
            kind = "Bool" if "." in address or "X" in address.upper() else "Int"
            layout = self.of(Type("simple", kind), None)
            self.cells[address] = (self.root("abs", address, layout, False if kind == "Bool" else 0), layout)
        return self.cells[address]

    def make_unit(self, c):
        """One FB or FC on its own, for the tests: its own instance and its own in/outs."""
        b, base = c.b, c.base
        if b.kind == "FB":
            layout = self.of(Type("named", b.name), None)
            base = self.root("db", b.name, layout, self.sim.default(Type("named", b.name), b))
        refs = []
        for m in b.sections.get("inout", []):
            layout = self.of(m.type, b)
            refs.append(self.root("db", "inout " + m.name, layout, self.sim.default(m.type, b)))
            if layout.kind == "a" and layout.lo is None:
                refs += [0, -1]
        return c, base, refs

    # ---------- notes ----------
    def note(self, what, where):
        self.notes.setdefault(what, [])
        if where and where not in self.notes[what]:
            self.notes[what].append(where)

    def tid(self, kind):
        self.trace_type.append(kind)
        self.tids += 1
        return self.tids - 1


class Quiet(sim.Plc):
    """sim.Plc that goes on when a type is missing. Only used for start values and layouts."""

    def __init__(self, plc, an, prog):
        self.prog = prog
        super().__init__(plc, an)

    def default(self, t, block):
        try:
            return super().default(t, block)
        except sim.SimError as e:
            if self.prog.strict:
                raise
            self.prog.note(str(e), block.name if block is not None else "")
            return sim.Obj()

    def init(self, e, t, block, base=None):
        try:
            return super().init(e, t, block, base)
        except (sim.SimError, TypeError, ValueError, AttributeError):
            if self.prog.strict:
                raise
            return self.default(t, block)


def is_system(n):
    return n in SYSTEM_TYPES and n.split("_")[0] in ("TON", "TOF", "TP", "TONR", "IEC", "CTU", "CTD", "CTUD", "R", "F") and not n.startswith("HW")


def flat(layout, v):
    """(offset, value) of every elementary value of a sim.py object."""
    if layout.kind == "o":
        if isinstance(v, sim.Obj):
            for name, off, sub, _, _ in layout.members:
                if name.lower() in v:
                    for k, x in flat(sub, v[name.lower()]):
                        yield off + k, x
    elif layout.kind == "a":
        if isinstance(v, sim.Arr):
            for i, item in enumerate(v.items):
                for k, x in flat(layout.elem, item):
                    yield i * layout.elem.size + k, x
    elif layout.kind == "y":
        if isinstance(v, sim.Obj):
            for k, name in enumerate(SYS):
                yield k, SYS_KIND.get(v["_kind"], 0) if name == "_kind" else v.get(name, 0)
    else:
        yield 0, v


def recursion(an):
    """Blocks that can end up calling themselves."""
    calls = {}
    for c in an.calls:
        calls.setdefault(c.caller.name.lower(), set()).add((c.callee or "").lower())
    out = set()
    for start in calls:
        seen, todo = set(), list(calls[start])
        while todo:
            n = todo.pop()
            if n in seen:
                continue
            seen.add(n)
            todo += calls.get(n, ())
        if start in seen:
            out.add(start)
    return out


# ======================= one block =======================
class Place:
    """A spot in memory: k + the sum of terms, on top of root ('a' absolute, 'b' instance, 'r3' in/out number 3)."""
    __slots__ = ("root", "k", "terms", "dims", "layout", "bit", "lo", "hi", "timer")

    def __init__(self, root, k, layout, lo=None, hi=None):
        self.root, self.k, self.layout, self.terms, self.dims, self.bit, self.lo, self.hi, self.timer = root, k, layout, [], [], None, lo, hi, None

    def js(self):
        parts = list(self.terms)
        if self.root != "a":
            parts.insert(0, "b" if self.root == "b" else self.root)
        if self.k or not parts:
            parts.append(str(self.k))
        return "+".join(parts)

    @property
    def dynamic(self):
        return bool(self.terms)


class Val:
    __slots__ = ("js", "kind", "layout", "span", "place")

    def __init__(self, js, kind, layout=None, span=None, place=None):
        self.js, self.kind, self.layout, self.span, self.place = js, kind, layout, span, place


def num(v):
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float):
        if math.isinf(v) or math.isnan(v):
            return "NaN" if math.isnan(v) else "Infinity" if v > 0 else "(-Infinity)"
        s = repr(v)
    else:
        s = str(v)
    return f"({s})" if s.startswith("-") else s


class Code:
    def __init__(self, prog, b, no):
        self.p, self.b, self.no = prog, b, no
        self.places, self.refs = {}, []
        self.base, self.temp_base, self.ret = 0, 0, None
        me = prog.sim
        if b.kind == "FB":
            layout = prog.of(Type("named", b.name), None)
            for name, (off, sub) in layout.by.items():
                self.places[name] = ("b", off, sub)
            self.data = layout
        else:
            layout = Layout("o", b.name, 0)
            for sec, m in b.locals():
                if sec in ("input", "output", "return") and b.kind != "OB" or sec in ("input", "output"):
                    layout.add(m.name, prog.of(m.type, b), m.comment, sec)
            prog.known(layout)
            keep = [m for sec, m in b.locals() if sec in ("input", "output", "return")]
            self.base = prog.take(layout, me.struct(keep, b))
            for name, (off, sub) in layout.by.items():
                self.places[name] = ("a", self.base + off, sub)
            self.data = layout
            for m in b.sections.get("return", []):
                off, sub = layout.by[m.name.lower()]
                self.ret = (self.base + off, sub)
        self.temp = Layout("o", "Temp", 0)
        values = sim.Obj()
        for m in b.sections.get("temp", []):
            self.temp.add(m.name, prog.of(m.type, b), m.comment, "temp")
            values[m.name.lower()] = me.default(m.type, b)
        prog.known(self.temp)
        self.temp_base = prog.take(self.temp, values)
        for name, (off, sub) in self.temp.by.items():
            self.places[name] = ("a", self.temp_base + off, sub)
        self.params = []                 # JS parameter names of the in/outs
        self.inouts = {}
        for i, m in enumerate(b.sections.get("inout", [])):
            sub = prog.of(m.type, b)
            star = sub.kind == "a" and sub.lo is None
            self.params += [f"r{i}"] + ([f"r{i}l", f"r{i}h"] if star else [])
            self.places[m.name.lower()] = (f"r{i}", 0, sub)
            self.inouts[m.name.lower()] = (i, sub, star)

    # ---------- both versions ----------
    def compile(self):
        self.sites, self.models = [], []
        self.fast = self.body(False)
        self.first = self.p.tids
        self.slow = self.body(True)
        self.last = self.p.tids

    def fail(self, msg, line=0):
        raise Stop(msg if "line" in msg or not line else f"{msg} (line {line})")

    def unknown(self, what, line):
        """Not simulated: skipped and listed, or a stop in the strict build."""
        if self.p.strict:
            self.fail(what, line)
        self.p.note(what, f"{self.b.name}, network {self.net.no}" if len(self.b.networks) > 1 else f"{self.b.name}, line {line}")

    def body(self, trace):
        b = self.b
        self.trace, self.out, self.tid_of, self.wires, self.tmp, self.loop = trace, [], {}, set(), 0, 0
        self.runs, self.model, self.keep = {}, [], []
        inputs = [m for m in b.sections.get("input", [])] if b.kind == "FC" else []
        self.args = [f"a{i}" for i in range(len(inputs))]
        head = []
        if b.kind != "FB" and self.data.size:
            head.append(f"rst({self.base},{self.data.size},{int(self.data.text)});")
        for i, m in enumerate(inputs):
            off, sub = self.data.by[m.name.lower()]
            head.append(f"if(a{i}!==undefined){self.write(str(self.base + off), sub, f'a{i}')};")
        if self.temp.size:
            head.append(f"rst({self.temp_base},{self.temp.size},{int(self.temp.text)});")
        jumps = any(n.labels for n in b.networks) or any(isinstance(s, Jump) and s.kind == "GOTO" for n in b.networks for s, _ in walk_stmts(n.stmts))
        code = []
        for k, net in enumerate(b.networks):
            self.net, self.out = net, []
            self.used = []
            self.tree_wires = unwire(net)
            if net.errors:
                if self.p.strict:
                    self.out.append(stop(f"{b.name} network {net.no} has a syntax error: {net.errors[0][1]}"))
                elif not trace:
                    self.p.note(f"Network {net.no} of {b.name} couldn't be read: {net.errors[0][1]}", "")
            if not net.errors or not self.p.strict:
                self.run(net.stmts)
            if trace:
                self.model.append(self.network_model(net))
            code.append("".join(self.out))
        if b.name.lower() in self.p.loops:
            code = [stop(f"{b.name}: blocks call each other in a loop")] if self.p.strict else code
        ret = ""
        if self.ret:
            ret = "return " + (f"S[{self.ret[0]}]" if self.ret[1].kind == "s" else f"F[{self.ret[0]}]" if self.ret[1].kind not in "oay" else str(self.ret[0])) + ";"
        if jumps:
            text = "let k=0,j=0;go:for(;;){switch(k){" + "".join(f"case {i}:{{{c}}}" for i, c in enumerate(code)) + "}break}"
        else:
            text = "".join("{" + c + "}" if "let " in c or "const " in c else c for c in code)
        lets = ["n=0"] * bool(self.loop) + [f"w_{w}=0" for w in sorted(self.wires)] + [f"t{i}" for i in range(self.tmp)]
        name = f"f{self.no}"
        sig = ",".join((["b"] if b.kind == "FB" else []) + self.args + self.params)
        lets = f"let {','.join(lets)};" if lets else ""
        if not trace:
            guard = f"if(W===-1||W==={self.no}&&hit({'b' if b.kind == 'FB' else '-1'}))return {name}t({sig});"
            return f"function {name}({sig}){{{guard}{''.join(head)}{lets}{text}{ret}}}\n"
        self.models = self.model
        refs = ",".join(self.params)
        inner = f"function {name}u({sig}){{{''.join(head)}{lets}{text}{ret}}}\n"
        return inner + (f"function {name}t({sig}){{const m=enter({self.no},{'b' if b.kind == 'FB' else '-1'},[{refs}]);"
                        f"try{{return {name}u({sig})}}finally{{leave(m)}}}}\n")

    # ---------- places ----------
    def place(self, r):
        """Where a reference points. Also makes the code for its indexes."""
        n, p = r.name.lower(), self.p
        if r.scope in ("L", "?") and n in self.places:
            root, k, layout = self.places[n]
            pl = Place(root, k, layout)
            if n in self.inouts and self.inouts[n][2]:
                pl.lo, pl.hi = root + "l", root + "h"
        elif r.scope in ("L", "?"):
            self.fail(f"#{r.name} isn't connected or declared in {self.b.name}", r.line)
        elif r.scope == "A":
            tags = p.an.by_address.get(r.name.lstrip("%").upper())
            if tags:
                _, _, base, layout = p.roots[tags[0].name.lower()]
            else:
                base, layout = p.cell(r.name)
            pl = Place("a", base, layout)
        elif r.scope == "G" and n in p.roots:
            _, _, base, layout = p.roots[n]
            pl = Place("a", base, layout)
        else:
            self.fail(f'"{r.name}" isn\'t a tag or DB in these files', r.line)
        for k, v in r.parts:
            layout = pl.layout
            if k == "m":
                key = v.lower()
                if layout.kind == "y":
                    if key not in SYS[:4] + SYS[7:16]:
                        self.fail(f"{r.name} has no '{v}'", r.line)
                    if key in ("q", "et"):
                        pl.timer = pl.js()
                    pl.k += SYS.index(key)
                    pl.layout = p.of(Type("simple", SYS_TYPE.get(key, "Bool")), None)
                elif layout.kind == "o" and key in layout.by:
                    off, pl.layout = layout.by[key]
                    pl.k += off
                else:
                    self.fail(f"{r.name} has no '{v}'", r.line)
                pl.lo = pl.hi = None
            elif k == "i":
                for x in v:
                    layout = pl.layout
                    if layout.kind == "s":
                        self.fail("one character of a text can't be simulated", r.line)
                    if layout.kind != "a":
                        self.fail(f"{r.name} isn't an array", r.line)
                    i = self.val(x)
                    if i.kind not in ("i", "t"):
                        self.fail(f"array index {show(x)} isn't a whole number", r.line)
                    size, lo = layout.elem.size, layout.lo
                    if lo is None:
                        a, z = pl.lo, pl.hi
                        term = f"ix({i.js},{a},{z},{r.line})"
                        count = 0
                    else:
                        z, count = lo + layout.n - 1, layout.n
                        if i.span and i.span[0] == i.span[1]:
                            if not lo <= i.span[0] <= z:
                                self.fail(f"array index {i.span[0]} is outside {lo}..{z}", r.line)
                            pl.k += (i.span[0] - lo) * size
                            pl.layout, pl.lo, pl.hi = layout.elem, None, None
                            continue
                        term = f"ix({i.js},{lo},{z},{r.line})"
                    pl.terms.append(term if size == 1 else f"{term}*{size}")
                    pl.dims.append((size, count))
                    pl.layout, pl.lo, pl.hi = layout.elem, None, None
            else:
                size = {"X": 1, "B": 8, "W": 16, "D": 32}.get(v[1].upper(), 0)
                if not size or pl.layout.kind not in "it" or pl.layout.name.upper() in ("LWORD", "LINT", "ULINT"):
                    self.fail(f"{v} of {r.name} can't be simulated", r.line)
                pl.bit = (size, int(v[2:]))
        return pl

    def read(self, r):
        pl = self.place(r)
        L, at = pl.layout, pl.js()
        if pl.bit:
            size, n = pl.bit
            js = f"(F[{at}]>>>{n * size}&{(1 << size) - 1})" if size < 32 else f"(F[{at}]>>>0)"
            return Val(js, "b" if size == 1 else "i", None, (0, (1 << size) - 1), pl)
        if L.kind in "oay":
            return Val(f"({at})" if pl.terms else at, "o", L, None, pl)
        js = f"S[{at}]" if L.kind == "s" else f"F[{at}]"
        if pl.timer is not None:
            js = f"(rf({pl.timer}),{js})"
        return Val(js, "r" if L.kind == "l" else L.kind, L, sim.INT_RANGE.get(L.name.upper()), pl)

    def write(self, at, L, js):
        """Statement text (no ;) that stores an already converted value."""
        if L.kind in "oay":
            return f"cp({at},{js},{L.size},{int(L.text)})"
        return f"S[{at}]={js}" if L.kind == "s" else f"F[{at}]={js}"

    def fit(self, v, L, line):
        """Code of value v, converted to what the target holds. Same rules as sim.coerce."""
        n = L.name.upper()
        if L.kind in "oay":
            if v.kind != "o" or v.layout is None or v.layout.size != L.size:
                self.fail("a structure is copied to one with another layout", line)
            return v.js
        if v.kind == "o":
            self.fail("a structure is written to a single value", line)
        if L.kind == "b":
            return v.js if v.kind == "b" else f"({v.js}?1:0)"
        if L.kind == "s":
            if v.kind != "s":
                self.fail(f"a number is written to {L.name}", line)
            return f"{v.js}.slice(0,{L.cut})" if L.cut is not None else v.js
        if v.kind == "s":
            self.fail(f"a text is written to {L.name}", line)
        if L.kind == "r":
            return v.js if v.layout is not None and v.layout.kind == "r" else f"fr({v.js})"
        if L.kind == "l":
            return v.js
        span = sim.INT_RANGE.get(n)
        if v.kind == "r":
            if n not in ("TIME", "LTIME"):
                return f"bad({q('a REAL value')},{q('is written to ' + L.name + ' without a conversion')},{line},{v.js})"
            return f"i32(Math.trunc({v.js}))" if n == "TIME" else f"Math.trunc({v.js})"
        if span is None or v.kind == "b" or v.span and span[0] <= v.span[0] and v.span[1] <= span[1]:
            return v.js
        return f"{WRAP[n]}({v.js})" if n in WRAP else v.js

    # ---------- values ----------
    def mark(self, e, js, kind):
        """In the slow version every value gets a number, so the page can show it."""
        if not self.trace:
            return js
        t = self.tid_of.get(id(e))
        if t is None:
            t = self.tid_of[id(e)] = self.p.tid(kind)
            self.keep.append(e)
        return f"(N[{t}]={js})" if kind == "s" else f"(T[{t}]={js})"

    def val(self, e):
        if isinstance(e, Lit):
            if e.type == "Bool":
                return Val(num(bool(e.value)), "b", None, (0, 1))
            if e.type in ("Int", "Time"):
                span = (e.value, e.value) if isinstance(e.value, int) else None
                return Val(num(e.value), "t" if e.type == "Time" else "i", None, span)
            if e.type == "Real":
                return Val(num(e.value), "r")
            if e.type in ("String", "Date"):
                return Val(q(e.value), "s")
            self.fail(f"can't calculate {show(e)}", e.line)
        if isinstance(e, Ref):
            return self.ref_val(e)
        if isinstance(e, Un):
            v = self.val(e.a)
            if e.op == "NOT":
                if v.kind == "b":
                    return Val(self.mark(e, f"(1^{v.js})", "b"), "b", None, (0, 1))
                if v.kind != "i":
                    self.fail(f"{show(e)}: NOT needs a Bool or a whole number", e.line)
                span = v.span if v.layout is not None and v.span else sim.INT_RANGE["WORD"]
                return Val(f"(~{v.js})" if span[0] < 0 else f"((~{v.js}&{span[1]})>>>0)", "i", None, span)
            if v.kind == "b" or v.kind in "so":
                self.fail(f"{show(e)} does math on something that isn't a number", e.line)
            return Val(f"(-{v.js})", v.kind)
        if isinstance(e, Bin):
            return self.binary(e)
        if isinstance(e, Call):
            v = self.call_val(e)
            if v.kind in "birts":
                return Val(self.mark(e, v.js, v.kind), v.kind, v.layout, v.span)
            return v
        self.fail(f"can't calculate {show(e)}", getattr(e, "line", 0))

    def constant(self, e):
        if e.scope in ("L", "?") and not e.parts:
            sec, m = self.b.find_local(e.name)
            if sec == "constant":
                return m.init, self.p.of(m.type, self.b)
        if e.scope == "G" and not e.parts and e.name.lower() in self.p.plc.constants:
            return self.p.plc.constants[e.name.lower()], None
        return None, None

    def case_numbers(self, labels):
        """[[from, to], ...] of CASE labels, None for ELSE."""
        if labels is None:
            return None

        def one(x):
            t = self.tree(x)
            return t[3] if t[0] == "k" else None
        return [[one(x[0]), one(x[1])] if isinstance(x, tuple) else [one(x)] * 2 for x in labels]

    def ref_val(self, e):
        if e.scope == "W":
            self.wires.add(wire(e.name))         # its source can be something that's skipped
            return Val("w_" + wire(e.name), "b", None, (0, 1))
        c, L = self.constant(e)
        if c is not None:
            v = self.val(c)
            if L is None:
                return v
            js = self.fit(v, L, e.line)
            return Val(js, "r" if L.kind == "l" else L.kind, L, v.span if js == v.js else sim.INT_RANGE.get(L.name.upper()))
        v = self.read(e)
        if v.kind == "o":
            return v
        if self.trace:
            self.used.append(e)
            if v.place.dynamic:                      # note the address too, it's only known while running
                a = self.p.tid("i")
                self.tid_of[(id(e), "at")] = a
                at = v.place.js()
                v.js = v.js.replace(f"[{at}]", f"[T[{a}]={at}]", 1)
        return Val(self.mark(e, v.js, v.kind), v.kind, v.layout, v.span, v.place)

    def binary(self, e):
        op, a, b = e.op, self.val(e.a), self.val(e.b)
        if op in ("AND", "OR", "XOR"):
            sign = {"AND": "&", "OR": "|", "XOR": "^"}[op]
            if (a.kind == "b") != (b.kind == "b") or a.kind not in "bi" or b.kind not in "bi":
                self.fail(f"{show(e)} mixes Bool and number", e.line)
            if a.kind == "b":
                return Val(self.mark(e, f"({a.js}{sign}{b.js})", "b"), "b", None, (0, 1))
            signed = any(v.span and v.span[0] < 0 for v in (a, b))
            return Val(f"({a.js}{sign}{b.js})" if signed else f"(({a.js}{sign}{b.js})>>>0)", "i")
        if op in ("=", "<>", "<", ">", "<=", ">="):
            if "o" in (a.kind, b.kind):
                self.fail(f"{show(e)} compares structures", e.line)
            if (a.kind == "s") != (b.kind == "s"):
                self.fail(f"{show(e)} compares a text with a number", e.line)
            return Val(self.mark(e, f"({a.js}{ {'=': '==', '<>': '!='}.get(op, op) }{b.js})", "b"), "b", None, (0, 1))
        if op == "+" and a.kind == b.kind == "s":
            return Val(f"({a.js}+{b.js})", "s")
        if a.kind not in "irt" or b.kind not in "irt":
            self.fail(f"{show(e)} does math on something that isn't a number", e.line)
        real = "r" in (a.kind, b.kind)
        kind = "r" if real else "t" if "t" in (a.kind, b.kind) else "i"
        if op in ("+", "-"):
            return Val(f"({a.js}{op}{b.js})", kind)
        if op == "*":
            small = all(v.span and max(-v.span[0], v.span[1]) < 2 ** 26 for v in (a, b))
            return Val(f"({a.js}*{b.js})" if real or small else f"mul({a.js},{b.js})", kind)
        if op == "**":
            return Val(f"Math.pow({a.js},{b.js})", "r")
        safe = isinstance(e.b, Lit) and e.b.value != 0
        d = b.js if safe else f"nz({b.js},{q(show(e))},{e.line})"
        if op == "MOD":
            return Val(f"Math.trunc({a.js}%{d})" if real else f"z({a.js}%{d})", "i")
        if real:
            return Val(f"({a.js}/{d})", "r")
        return Val(f"z(Math.trunc({a.js}/{d}))", kind)

    # ---------- calls ----------
    def temp_var(self):
        self.tmp += 1
        return f"t{self.tmp - 1}"

    def order(self, c, block):
        """(member, section, argument) in the order they're written."""
        ins = [m for sec in ("input", "inout") for m in block.sections.get(sec, [])]
        for k, a in enumerate(c.args):
            name = a.name.lower() if a.name else (ins[k].name.lower() if k < len(ins) else None)
            if name is None or a.value is None or name in ("en", "eno"):
                continue
            sec, m = block.find_local(name)
            if sec is None or sec not in ("input", "output", "inout"):
                self.fail(f"{block.name} has no parameter {a.name}", c.line)
            yield m, sec, a

    def ref_args(self, code, given, c):
        out = []
        for m in code.b.sections.get("inout", []):
            i, sub, star = code.inouts[m.name.lower()]
            if m.name.lower() not in given:
                self.fail(f"{code.b.name} is called without its in/out '{m.name}'", c.line)
            pl = given[m.name.lower()]
            if pl.bit:
                self.fail(f"one bit of a number on in/out '{m.name}' can't be simulated", c.line)
            out.append(pl.js())
            if star:
                L = pl.layout
                if L.kind != "a":
                    self.fail(f"in/out '{m.name}' needs an array", c.line)
                out += [pl.lo, pl.hi] if L.lo is None else [str(L.lo), str(L.lo + L.n - 1)]
            elif pl.layout.size != sub.size and sub.kind != "y":
                self.fail(f"in/out '{m.name}' of {code.b.name} gets another type", c.line)
        return out

    def fc_call(self, code, c, line):
        """A call of an FC as one JavaScript expression. Outputs are copied right after it, inside the expression."""
        if code.b.name.lower() in self.p.loops and not self.p.strict:
            self.fail(f"{code.b.name} can end up calling itself", line)
        ins = {m.name.lower(): i for i, m in enumerate(code.b.sections.get("input", []))}
        args, given, outs = ["undefined"] * len(ins), {}, []
        for m, sec, a in self.order(c, code.b):
            n = m.name.lower()
            if a.op == "=>":
                outs.append((m, a.value))
            elif sec == "inout":
                if not isinstance(a.value, Ref):
                    self.fail(f"in/out '{m.name}' needs a tag", line)
                given[n] = self.place(a.value)
                self.touch(a.value)
            else:
                args[ins[n]] = self.fit(self.val(a.value), self.p.of(m.type, code.b), line)
                self.bound(code, m, a.value, line, Place("a", code.places[n][1], code.places[n][2]))
        while args and args[-1] == "undefined" and not given:
            args.pop()
        js = f"f{code.no}({','.join(args + self.ref_args(code, given, c))})"
        if self.trace:
            js = f"(C={self.call_site(c, code)},{js})"
        ret = code.ret
        kind = "o" if ret and ret[1].kind in "oay" else ("r" if ret[1].kind == "l" else ret[1].kind) if ret else None
        if outs:
            t = self.temp_var()
            js = f"({t}={js}," + "".join(self.output(code, m, r, Place("a", code.places[m.name.lower()][1], code.places[m.name.lower()][2]), line) + "," for m, r in outs) + f"{t})"
        return Val(js, kind, ret[1] if ret else None, sim.INT_RANGE.get(ret[1].name.upper()) if ret and kind in "it" else None)

    def output(self, code, m, target, src, line):
        """out => target"""
        if not isinstance(target, Ref):
            self.fail(f"output '{m.name}' needs a tag", line)
        L = src.layout
        js = src.js() if L.kind in "oay" else f"{'S' if L.kind == 's' else 'F'}[{src.js()}]"
        v = Val(js, "o" if L.kind in "oay" else "r" if L.kind == "l" else L.kind, L, sim.INT_RANGE.get(L.name.upper()))
        return self.store(target, v, line, ("out", m.name, src))

    def store(self, target, v, line, tree=None, kind="="):
        """Assignment as an expression, without ;"""
        pl = self.place(target)
        L = pl.layout
        at = pl.js()
        if pl.dynamic and self.trace:
            a = self.p.tid("i")
            self.tid_of[(id(target), "to")] = a
            at = f"T[{a}]={at}"
        if pl.bit:
            size, n = pl.bit
            if v.kind not in ("b", "i"):
                self.fail("a bit gets something else than a Bool", line)
            js = f"F[{at}]={WRAP.get(L.name.upper(), 'u16')}(setbit(F[{pl.js()}],{size},{n},{v.js}))"
        else:
            js = self.write(at, L, self.fit(v, L, line))
        if self.trace:
            js = self.site(target, pl, js, line, tree, kind)
        return js

    def touch(self, r):
        if self.trace:
            self.used.append(r)

    def call_val(self, c):
        if isinstance(c.target, str):
            return self.function(c)
        code = self.p.blocks.get(c.target.name.lower()) if c.target.scope == "G" and not c.target.parts else None
        if code and code.b.kind == "FC":
            v = self.fc_call(code, c, c.line)
            if v.kind is None:
                self.fail(f"{c.target.name} gives no value", c.line)
            return v
        self.fail(f"{show(c)} can't be used as a value", c.line)

    def call(self, c, line):
        """A call as statement."""
        if isinstance(c.target, str):
            self.function(c)
            self.fail(f"{c.target} on its own does nothing", line)
        name = c.target.name
        code = self.p.blocks.get(name.lower()) if c.target.scope == "G" and not c.target.parts else None
        if code and code.b.kind == "FC":
            return self.out.append(self.fc_call(code, c, line).js + ";")
        if c.target.scope == "G" and not c.target.parts and name.lower() not in self.p.roots:
            self.fail(f'Block "{name}" isn\'t in the export', line)
        pl = self.place(c.target)
        L = pl.layout
        if L.kind == "y":
            return self.system(c, pl, line)
        if L.fb is None:
            self.fail(f'"{L.name if L.kind == "o" and L.name not in ("DB", "Struct") else name}" isn\'t an FB in these files', line)
        code = self.p.blocks[L.fb.name.lower()]
        if code.b.name.lower() in self.p.loops and not self.p.strict:
            self.fail(f"{code.b.name} can end up calling itself", line)
        base = pl.js()
        if pl.dynamic:
            t = self.temp_var()
            self.out.append(f"{t}={base};")
            base = t
        given, outs, lines = {}, [], []
        for m, sec, a in self.order(c, code.b):
            off, sub = code.data.by.get(m.name.lower(), (0, None))
            here = Place(pl.root, pl.k + off, sub)
            here.terms = list(pl.terms)
            if a.op == "=>":
                outs.append((m, a.value, f"{base}+{off}", sub, here))
            elif sec == "inout":
                if not isinstance(a.value, Ref):
                    self.fail(f"in/out '{m.name}' needs a tag", line)
                given[m.name.lower()] = self.place(a.value)
                self.touch(a.value)
            else:
                v = self.fit(self.val(a.value), sub, line)
                lines.append(self.write(at(base, off), sub, v) + ";")
                self.bound(code, m, a.value, line, here)
        site = f"C={self.call_site(c, code)};" if self.trace else ""
        args = ",".join([base] + self.ref_args(code, given, c))
        lines.append(f"{site}f{code.no}({args});")
        for m, r, _, sub, here in outs:
            if not isinstance(r, Ref):
                self.fail(f"output '{m.name}' needs a tag", line)
            spot = at(base, code.data.by[m.name.lower()][0])
            js = spot if sub.kind in "oay" else f"{'S' if sub.kind == 's' else 'F'}[{spot}]"
            v = Val(js, "o" if sub.kind in "oay" else "r" if sub.kind == "l" else sub.kind, sub, sim.INT_RANGE.get(sub.name.upper()))
            lines.append(self.store(r, v, line, ("out", m.name, here)) + ";")
        self.out += lines

    def system(self, c, pl, line):
        """IEC timers, counters and edges."""
        head = pl.layout.name.upper()
        kind = c.method or (head if head in ("R_TRIG", "F_TRIG") else head.split("_")[0])
        if kind == "IEC":
            self.fail(f"{show(c)}: say which timer or counter it is, e.g. .TON( ... )", line)
        if kind not in SYS_KIND or kind in ("RT", "PT"):
            self.fail(f"can't simulate {show(c)}", line)
        names = {"R_TRIG": ["clk"], "F_TRIG": ["clk"], "CTU": ["cu", "r", "pv"], "CTD": ["cd", "ld", "pv"], "CTUD": ["cu", "cd", "r", "ld", "pv"]}.get(kind, ["in", "pt"])
        args, outs = {}, []
        base = pl.js()
        if pl.dynamic:
            t = self.temp_var()
            self.out.append(f"{t}={base};")
            base = t
        for k, a in enumerate(c.args):
            n = (a.name or (names[k] if k < len(names) else "")).lower()
            if a.value is None:
                continue
            if n not in SYS:
                self.fail(f"{show(c)} has no '{a.name}'", line)
            if a.op == "=>":
                outs.append((n, a.value))
            else:
                v = self.val(a.value)
                if v.kind not in "birt":
                    self.fail(f"{show(c)}: '{n}' needs a number or a Bool", line)
                args[n] = v.js
                if n not in ("pt", "pv"):
                    self.bound(None, n, a.value, line, moved(pl, SYS.index(n), self.p.of(Type("simple", "Bool"), None)))
        g = lambda n: args.get(n, "undefined")  # noqa: E731
        if kind in ("TON", "TOF", "TP", "TONR"):
            self.out.append(f"tm({base},{SYS_KIND[kind]},{g('in')},{g('pt')},{g('r')});")
        elif kind in ("CTU", "CTD", "CTUD"):
            self.out.append(f"ct({base},{SYS_KIND[kind]},{g('cu')},{g('cd')},{g('r')},{g('ld')},{g('pv')});")
        else:
            self.out.append(f"tr({base},{SYS_KIND[kind]},{g('clk')});")
        for n, r in outs:
            L = self.p.of(Type("simple", SYS_TYPE.get(n, "Bool")), None)
            v = Val(f"F[{at(base, SYS.index(n))}]", L.kind, L, sim.INT_RANGE.get(L.name.upper()))
            self.out.append(self.store(r, v, line, ("out", n.upper(), moved(pl, SYS.index(n), L))) + ";")
        if self.trace:
            self.used.append(c)

    # ---------- built-in functions ----------
    def function(self, c):
        n, line = c.target.upper(), c.line
        if n in ("R_EDGE", "F_EDGE"):
            now = self.val(c.args[0].value)
            mem = self.place(c.args[1].value)
            if mem.bit or mem.layout.kind != "b":
                self.fail("the memory of an edge has to be a Bool", line)
            return Val(f"{'re' if n[0] == 'R' else 'fe'}({now.js},{mem.js()})", "b", None, (0, 1))
        if n in ("UPPER_BOUND", "LOWER_BOUND"):
            r = next((a.value for a in c.args if a.name is None or a.name.upper() == "ARR"), None)
            pl = self.place(r) if isinstance(r, Ref) else None
            if pl is None or pl.layout.kind != "a":
                self.fail(f"{n} needs an array", line)
            if pl.layout.lo is None:
                return Val(pl.hi if n[0] == "U" else pl.lo, "i")
            v = pl.layout.lo + (pl.layout.n - 1 if n[0] == "U" else 0)
            return Val(num(v), "i", None, (v, v))
        named = {(a.name or str(k)).upper(): a for k, a in enumerate(c.args)}

        def arg(*names):
            for x in names:
                if x in named and named[x].value is not None:
                    return self.val(named[x].value)
            self.fail(f"{n} needs {names[0]}", line)

        def number(v):
            if v.kind not in "irt":
                self.fail(f"{show(c)} needs a number", line)
            return v

        def both(vs):
            kinds = {v.kind for v in vs}
            if len(kinds) > 1 and not kinds <= {"i", "r", "t"}:
                self.fail(f"{show(c)} mixes types", line)
            return "r" if "r" in kinds else "t" if "t" in kinds else vs[0].kind

        if n == "SEL":
            g, a, b = arg("G", "0"), arg("IN0", "1"), arg("IN1", "2")
            return Val(f"sel({g.js},{a.js},{b.js})", both([a, b]), a.layout if a.layout is b.layout else None)
        if n == "LIMIT":
            lo, v, hi = arg("MN", "0"), arg("IN", "1"), arg("MX", "2")
            for x in (lo, v, hi):
                number(x)
            return Val(f"Math.min(Math.max({v.js},{lo.js}),{hi.js})", both([lo, v, hi]))
        if n == "NORM_X":
            lo, v, hi = (number(arg(*x)) for x in (("MIN", "0"), ("VALUE", "1"), ("MAX", "2")))
            return Val(f"norm({lo.js},{v.js},{hi.js},{line})", "r")
        if n == "SCALE_X":
            lo, v, hi = (number(arg(*x)) for x in (("MIN", "0"), ("VALUE", "1"), ("MAX", "2")))
            real = "r" in (lo.kind, hi.kind)
            js = f"scale({lo.js},{v.js},{hi.js})"
            return Val(js if real else f"rnd({js})", "r" if real else "i")
        if n == "MID":
            s, ln, p = arg("IN", "0"), arg("L", "1"), arg("P", "2")
            return Val(f"mid({s.js},{ln.js},{p.js})", "s")
        if n == "TIME_TCK":
            return Val("now", "t")
        vals = [self.val(a.value) for a in c.args if a.op != "=>" and a.value is not None]
        if not vals:
            self.fail(f"can't simulate {c.target}", line)
        v = vals[0]
        if "_TO_" in n:
            return self.convert(v, *n.split("_TO_", 1), line)
        if n == "ABS":
            return Val(f"Math.abs({number(v).js})", v.kind)
        if n in ("MIN", "MAX"):
            return Val(f"Math.{n.lower()}({','.join(number(x).js for x in vals)})", both(vals))
        if n in ("SQRT", "SQR", "LN", "EXP", "SIN", "COS", "TAN", "ASIN", "ACOS", "ATAN"):
            if n == "SQR":
                return Val(f"sqr({number(v).js})", "r")
            fn = "Math.log" if n == "LN" else "Math." + n.lower()
            return Val(f"fx({fn},{number(v).js},{q(n)},{line})", "r")
        if n in ("ROUND", "TRUNC", "CEIL", "FLOOR"):
            fn = {"ROUND": "rnd", "TRUNC": "Math.trunc", "CEIL": "Math.ceil", "FLOOR": "Math.floor"}[n]
            return Val(f"cut({fn},{number(v).js},{q(n)},{line})", "i") if v.kind == "r" else v
        if n == "FRAC":
            return Val(f"({number(v).js}%1)", "r")
        if n in ("SHL", "SHR") and len(vals) > 1:
            return Val(f"{n.lower()}({v.js},{vals[1].js})", "i")
        if n == "NEG":
            return Val(f"(-{number(v).js})", v.kind)
        if n in ("CONVERT", "MOVE"):
            return v
        if n == "IS_VALID":
            return Val(f"(isFinite({v.js})?1:0)" if v.kind == "r" else "1", "b", None, (0, 1))
        if n in ("CONCAT", "LEN", "LEFT", "RIGHT"):
            if v.kind != "s" or n == "CONCAT" and any(x.kind != "s" for x in vals):
                self.fail(f"{show(c)} needs a text", line)
            if n == "CONCAT":
                return Val("(" + "+".join(x.js for x in vals) + ")", "s")
            if n == "LEN":
                return Val(f"{v.js}.length", "i")
            return Val(f"{n.lower()}({v.js},{vals[1].js})", "s")
        self.fail(f"can't simulate {c.target}", line)

    def convert(self, v, frm, to, line):
        if v.kind == "o":
            self.fail(f"{frm}_TO_{to} needs a single value", line)
        if to in ("REAL", "LREAL"):
            if v.kind == "s":
                return Val(f"{'fr' if to == 'REAL' else ''}(tonum({v.js},{line},1))", "r")
            return Val(f"fr({v.js})" if to == "REAL" else v.js, "r")
        if to == "BOOL":
            return Val(v.js if v.kind == "b" else f"({v.js}?1:0)", "b", None, (0, 1))
        if to in ("STRING", "WSTRING"):
            if v.kind == "s":
                return v
            how = 1 if v.kind in "it" and frm in ("INT", "DINT", "SINT") else 2 if v.kind == "r" else 3 if v.kind == "b" else 0
            return Val(f"text({v.js},{how})", "s")
        span = sim.INT_RANGE.get(to)
        kind = "t" if to in TIMES else "i"
        js, whole = v.js, v.span
        if v.kind == "s":
            js, whole = f"tonum({js},{line},0)", None
        elif v.kind == "r":
            js, whole = f"whole({js},{q(f'{frm}_TO_{to}')},{line})", None
        if span is None:
            return Val(js, kind)
        if frm in ("REAL", "LREAL") and not (whole and span[0] <= whole[0] and whole[1] <= span[1]):
            return Val(f"range({js},{num(span[0])},{num(span[1])},{q(to)},{line})", kind, None, span)
        if whole and span[0] <= whole[0] and whole[1] <= span[1] or to not in WRAP:
            return Val(js, kind, None, whole or span)
        return Val(f"{WRAP[to]}({js})", kind, None, span)

    # ---------- statements ----------
    def cond(self, e, line):
        v = self.val(e)
        if v.kind != "b":
            self.fail(f"{show(e)} isn't a Bool", line)
        return v.js

    def run(self, stmts):
        for s in stmts:
            mark, before = len(self.out), len(self.sites)
            try:
                self.statement(s)
            except Stop as x:
                del self.out[mark:]
                del self.sites[before:]
                if self.p.strict:
                    self.out.append(stop(str(x)))
                else:
                    if not self.trace:
                        self.p.note(re.sub(r" \(line \d+\)$", "", str(x)), f"{self.b.name}, network {self.net.no}" if len(self.b.networks) > 1 else f"{self.b.name}, line {s.line}")

    def inner(self, stmts):
        """Code of nested statements, on its own."""
        outer, self.out = self.out, []
        self.run(stmts)
        code, self.out = "".join(self.out), outer
        return code

    def ran(self, s):
        """Notes that this line was reached."""
        if self.trace:
            t = self.p.tid("i")
            self.runs[id(s)] = t
            self.keep.append(s)
            self.model_line(s.line, t)
            self.out.append(f"T[{t}]=1;")

    def statement(self, s):
        if isinstance(s, Assign):
            v = self.val(s.value)
            if s.target.scope == "W":
                w = wire(s.target.name)
                self.wires.add(w)
                js = v.js
                if self.trace:
                    t = self.p.tid("b")
                    self.tid_of["wire#" + s.target.name] = t
                    js = f"T[{t}]={js}"
                self.out.append(f"w_{w}={js};")
                return
            self.ran(s)
            if any(k == "i" for k, _ in s.target.parts) and any(isinstance(x, Call) for x in walk_expr(s.value)):
                t = self.temp_var()                  # the value first: the call may change the index
                self.out.append(f"{t}={v.js};")
                v = Val(t, v.kind, v.layout, v.span, v.place)
            self.out.append(self.store(s.target, v, s.line, s.value, s.kind) + ";")
        elif isinstance(s, If):
            self.ran(s)
            code = ""
            for k, (c, body) in enumerate(s.branches):
                before = len(self.out)
                js = self.cond(c, s.line)
                if len(self.out) != before:
                    self.fail("this condition can't be simulated", s.line)
                code += f"{'else ' if k else ''}if({js}){{{self.inner(body)}}}"
            if s.orelse:
                code += f"else{{{self.inner(s.orelse)}}}"
            self.out.append(code)
        elif isinstance(s, CallS):
            self.ran(s)
            if s.en is None:
                return self.call(s.call, s.line)
            en = self.val(s.en)
            outer, self.out = self.out, []
            try:
                self.call(s.call, s.line)
                code = "".join(self.out)
            finally:
                self.out = outer
            self.out.append(f"if({en.js}){{{code}}}")
        elif isinstance(s, Case):
            self.ran(s)
            v = self.val(s.sel)
            t = self.temp_var()
            code = f"{t}={v.js};"
            for k, (labels, body) in enumerate(s.branches):
                tests = []
                for x in labels:
                    if isinstance(x, tuple):
                        tests.append(f"{self.val(x[0]).js}<={t}&&{t}<={self.val(x[1]).js}")
                    else:
                        tests.append(f"{t}=={self.val(x).js}")
                code += f"{'else ' if k else ''}if({'||'.join(tests)}){{{self.inner(body)}}}"
            if s.orelse:
                rest = self.inner(s.orelse)
                code += f"else{{{rest}}}" if s.branches else rest
            self.out.append(code)
        elif isinstance(s, For):
            self.ran(s)
            pl = self.place(s.var)
            if pl.dynamic or pl.layout.kind != "i":
                self.fail("this loop counter can't be simulated", s.line)
            self.loop += 1
            var, L = f"F[{pl.js()}]", pl.layout
            a, z = self.val(s.start), self.val(s.stop)
            step = self.val(s.step) if s.step is not None else Val("1", "i", None, (1, 1))
            for x in (a, z, step):
                if x.kind != "i":
                    self.fail("a FOR loop needs whole numbers", s.line)
            tz, ts, tb = self.temp_var(), self.temp_var(), self.temp_var()
            body = self.inner(s.body)
            up = step.span[0] > 0 if step.span and step.span[0] == step.span[1] and step.span[0] else None
            test = f"{var}<={tz}" if up else f"{var}>={tz}" if up is False else f"({ts}>0?{var}<={tz}:{var}>={tz})"
            nxt = self.fit(Val(f"{tb}+{ts}", "i"), L, s.line)
            check = "" if up is not None else f"if({ts}==0)er({q('FOR loop with step 0')},{s.line});"
            self.out.append(f"{var}={self.fit(a, L, s.line)};{tz}={z.js};{ts}={step.js};{check}"
                            f"for(;{test};{tb}={var},{var}={nxt},({var}>{tb})!=({ts}>0)&&er({q('the loop counter #' + s.var.name + ' overflows')},{s.line}))"
                            f"{{if(++n>{sim.MAX_LOOPS})er({q('this loop never ends (watchdog)')},{s.line});{body}}}")
        elif isinstance(s, (While, Repeat)):
            self.ran(s)
            self.loop += 1
            dog = f"if(++n>{sim.MAX_LOOPS})er({q('this loop never ends (watchdog)')},{s.line});"
            body = self.inner(s.body)
            c = self.cond(s.cond, s.line)
            self.out.append(f"while({c}){{{dog}{body}}}" if isinstance(s, While) else f"do{{{dog}{body}}}while(!({c}));")
        elif isinstance(s, Region):
            self.run(s.body)
        elif isinstance(s, Jump):
            if s.kind == "LABEL":
                return
            ret = ""
            if s.kind == "RETURN" and self.ret:
                ret = " " + (f"S[{self.ret[0]}]" if self.ret[1].kind == "s" else f"F[{self.ret[0]}]" if self.ret[1].kind not in "oay" else str(self.ret[0]))
            if s.kind == "GOTO":
                k = next((i for i, n in enumerate(self.b.networks) if s.label.lower() in [x.lower() for x in n.labels]), None)
                if k is None:
                    self.fail(f"{self.b.name}: jump to '{s.label}' has no label", s.line)
                js = f"{{if(++j>1000)er({q('jump to ' + s.label + ' never ends')},{s.line});k={k};continue go}}"
            else:
                js = {"EXIT": "break;", "CONTINUE": "continue;", "RETURN": f"return{ret};"}[s.kind]
            self.out.append(js if s.cond is None else f"if({self.val(s.cond).js}){js}")
        elif isinstance(s, Raw):
            self.fail(f"line {s.line} couldn't be read: {s.text[:60]}")

    # ---------- what the page needs to draw and explain ----------
    def model_line(self, line, tid):
        self.lines_run = getattr(self, "lines_run", {})
        self.lines_run.setdefault(id(self.net), []).append((line, tid))

    def spot(self, r, key="at"):
        """[root, offset, trace id of the address or -1, type id] of a reference, so the page can find who writes it."""
        try:
            keep, self.trace = self.trace, False
            pl = self.place(r)
        except Stop:
            return None
        finally:
            self.trace = keep
        return [pl.root, pl.k, self.tid_of.get((id(r), key), -1) if pl.dynamic else -1, pl.layout.id, 1 if pl.bit else 0]

    def leaf(self, r):
        t = self.tid_of.get(id(r), -1)
        kind = self.p.trace_type[t] if t >= 0 else "i"
        return ["v", t, ref_text(r), self.spot(r), kind]

    def tree(self, e, depth=0):
        """Condition as nested lists: ['&', ...], ['|', ...], ['!', x], ['v', trace, name, spot, kind], ['c', trace, text, [values]], ['k', 0/1]"""
        if e is None or depth > 60:
            return ["k", 1]
        if isinstance(e, Lit):
            return ["k", 1 if e.value else 0, show(e), number_of(e)]
        if isinstance(e, Ref):
            if e.scope == "W":
                w = self.tree_wires.get(e.name)
                return self.tree(w, depth + 1) if w is not None else ["k", 1]
            c, _ = self.constant(e)
            return ["k", 1 if getattr(c, "value", 0) else 0, show(e), number_of(c)] if c is not None else self.leaf(e)
        if isinstance(e, Un) and e.op == "NOT":
            return ["!", self.tree(e.a, depth + 1)]
        if isinstance(e, Bin) and e.op in ("AND", "OR", "XOR"):
            sign = {"AND": "&", "OR": "|", "XOR": "^"}[e.op]
            parts = []
            for x in (e.a, e.b):
                t = self.tree(x, depth + 1)
                parts += t[1:] if t[0] == sign and sign != "^" else [t]
            return [sign] + parts
        refs = [self.leaf(r) for r in walk_expr(e) if isinstance(r, Ref) and r.scope != "W" and self.constant(r)[0] is None and id(r) in self.tid_of]
        out = ["c", self.tid_of.get(id(e), -1), show(e, self.tree_wires), refs[:8]]
        if isinstance(e, Bin) and e.op == "=" and len(refs) == 1:      # state = STATE_X: the page looks for who could make it so
            for x in (e.a, e.b):
                v = self.tree(x, depth + 1)
                if v[0] == "k" and v[3] is not None:
                    out.append(v[3])
        return out

    def site(self, target, pl, js, line, value, kind):
        """A place that writes something. Filled in with its conditions when the network is done."""
        t = self.p.tid("i")
        self.sites.append({"t": t, "n": self.net.no, "l": line, "k": kind, "to": target, "net": self.net, "value": value, "name": ref_text(target)})
        return f"T[{t}]=++Q,{js}" if self.out is not None else js

    def bound(self, code, m, value, line, place):
        """An argument: the caller writes the parameter."""
        if not self.trace:
            return
        self.sites.append({"t": -1, "n": self.net.no, "l": line, "k": "in", "place": place, "net": self.net, "value": value,
                           "name": (code.b.name + "." if code else "") + (m if isinstance(m, str) else m.name)})

    def call_site(self, c, code):
        self.used.append(c)
        return self.net.no

    def network_model(self, net):
        conds = {}
        for s, cs in walk_stmts(net.stmts):
            conds[id(s)] = cs
            if isinstance(s, Assign):
                conds[id(s.target)] = cs
            elif isinstance(s, CallS):
                for a in s.call.args:
                    if a.value is not None:
                        conds[id(a.value)] = cs + (((s.en, True),) if s.en is not None else ())
        for st in self.sites:
            if st.get("net") is not net:
                continue
            value = st.pop("value")
            target = st.pop("to", None)
            pl = st.pop("place", None)
            del st["net"]
            if pl is not None:
                st["to"] = [pl.root, pl.k, -2 if pl.dynamic else -1, pl.layout.id, 0]
            else:
                st["to"] = self.spot(target, "to")
            cs = conds.get(id(target)) or conds.get(id(value)) or ()
            st["c"] = [["case", self.tree(x[1]), case_text(x[2]), self.case_numbers(x[2])] if x[0] == "case" else [1 if x[1] else 0, self.tree(x[0])] for x in cs]
            if isinstance(value, tuple):
                _, pin, src = value
                st["v"] = ["v", -1, pin, [src.root, src.k, -2 if src.dynamic else -1, src.layout.id, 0], src.layout.kind]
            else:
                st["v"] = self.tree(value)
        run = getattr(self, "lines_run", {}).get(id(net), [])
        out = {"no": net.no, "title": net.title, "comment": net.comment, "lang": net.lang, "err": net.errors[0][1] if net.errors else ""}
        if net.lang != "SCL" and net.rungs:
            out["rungs"] = Drawing(self, net).rungs()
        else:
            seen, vals = set(), []
            for r in self.used:
                if isinstance(r, Ref) and id(r) in self.tid_of and (r.line, id(r)) not in seen:
                    seen.add((r.line, id(r)))
                    t = self.tid_of[id(r)]
                    vals.append([r.line, ref_text(r), t, self.p.trace_type[t], self.spot(r)])
            for s, _ in walk_stmts(net.stmts):
                if isinstance(s, Assign) and s.target.scope != "W":
                    vals.append([s.line, ref_text(s.target), -1, "", self.spot(s.target, "to")])
            out["vals"], out["run"] = vals, run
        return out


class Drawing:
    """A ladder or FBD network the way it's drawn: one list per RUNG, with the trace number of the power flow behind every element."""

    def __init__(self, code, net):
        self.c, self.net = code, net

    def flow(self, e):
        """Trace id of a power flow. -1 always on, -2 not known."""
        from .ladder import TRUE
        if e is TRUE:
            return -1
        if isinstance(e, Ref) and e.scope == "W":
            return self.c.tid_of.get("wire#" + e.name, -2)
        return self.c.tid_of.get(id(e), -2)

    def rungs(self):
        out = []
        for rung in self.net.rungs:
            items = []
            for k, (source, elements, targets, _) in enumerate(rung):
                if k == 0:
                    items.append(["src", "" if source in (None, "powerrail") else source if isinstance(source, str) else "",
                                  self.operand(source) if source is not None and not isinstance(source, str) else None])
                for e in elements:
                    items.append(self.element(e))
                if k == len(rung) - 1:
                    items.append(["end", targets])
                else:
                    items.append(["node", targets[0]])
            out.append(items)
        wires = {w: self.c.tid_of.get("wire#" + w, -2) for rung in self.net.rungs for seg in rung for w in seg[2]}
        return {"r": out, "w": wires}

    def operand(self, e):
        """[text, spot or null, kind, comment]"""
        if e is None:
            return ["", None, "", ""]
        if isinstance(e, Ref) and e.scope != "W":
            c, _ = self.c.constant(e)
            if c is None:
                spot = self.c.spot(e)
                note = ""
                if e.scope in ("L", "?") and not e.parts:
                    _, m = self.c.b.find_local(e.name)
                    note = m.comment if m else ""
                kind = self.c.p.types[spot[3]].kind if spot else ""
                return [ref_text(e), spot, "b" if spot and spot[4] else kind, note]
        return [show(e, self.c.tree_wires), None, "", ""]

    def element(self, e):
        name, args = e.name, e.args
        flow = self.flow(e.flow)

        def arg(key, pos=None):
            for a in args:
                if a.name and a.name.lower() == key:
                    return a.value
            return args[pos].value if pos is not None and pos < len(args) and args[pos].name is None else None
        if name in ("CONTACT", "I_CONTACT", "P_CONTACT", "N_CONTACT"):
            r = arg("operand", 0)
            bit = self.operand(arg("bit", 1)) if name[0] in "PN" else None
            return ["contact", {"CONTACT": "", "I_CONTACT": "/", "P_CONTACT": "P", "N_CONTACT": "N"}[name], self.operand(r), flow, self.c.tid_of.get(id(r), -2), bit]
        if name in ("COIL", "I_COIL", "S_COIL", "R_COIL", "P_COIL", "N_COIL"):
            bit = self.operand(arg("bit", 1)) if name[0] in "PN" else None
            return ["coil", {"COIL": "", "I_COIL": "/"}.get(name, name[0]), self.operand(arg("operand", 0)), flow, -2, bit]
        if name == "NOT":
            return ["not", "", None, flow]
        if name in ("JUMPCOIL", "I_JUMPCOIL", "RETURN", "RETURNCOIL"):
            return ["coil", "JMP" if "JUMP" in name else "RET", [getattr(arg("label", 0), "name", ""), None, "", ""], flow, -2, None]
        if name.endswith("_CONTACT") and len(args) >= 2:
            sign = {"EQ": "=", "NE": "<>", "GT": ">", "LT": "<", "GE": ">=", "LE": "<="}.get(name.split("_")[0])
            if sign:
                return ["cmp", sign, self.operand(arg("in1", 0)), flow, -2, self.operand(arg("in2", 1))]
        title, inst, pins_in, pins_out = name, None, [], []
        if name in ("S_SR", "SR", "S_RS", "RS"):
            title, inst = name[-2:], self.operand(arg("operand", 0))
        elif name == "CALL":
            c = e.call
            title = c.method or c.target.name
            inst = self.operand(c.target) if c.method or c.target.scope != "G" or c.target.parts else None
            if not c.method and inst is None:
                b = self.c.p.plc.block(c.target.name)
                if b is not None and b.kind == "IDB":
                    title, inst = b.instance_of, [ref_text(c.target), None, "", ""]
            elif not c.method:
                pl = self.c.spot(c.target)
                title = self.c.p.types[pl[3]].name if pl else title
        for k, a in enumerate(args):
            if a.name is None and a.value is None:
                continue
            pin = [a.name or ("memory" if name in ("P_TRIG", "N_TRIG") else f"in{k + 1}"), self.operand(a.value)]
            (pins_out if a.op == "=>" else pins_in).append(pin)
        if title in IEC_METHODS and inst:
            shown = [x[0].lower() for x in pins_out]
            for n in ("et",) if title[0] == "T" else ("cv",):
                if n not in shown or not next(x for x in pins_out if x[0].lower() == n)[1][0]:
                    pins_out = [x for x in pins_out if x[0].lower() != n]
                    spot = list(inst[1]) if inst[1] else None
                    if spot:
                        spot[1] += SYS.index(n)
                        spot[3] = self.c.p.of(Type("simple", "Time" if n == "et" else "Int"), None).id
                    pins_out.append([n, ["", spot, "t" if n == "et" else "i", ""]])
        return ["box", title, inst, flow, pins_in, pins_out]


def number_of(c):
    v = getattr(c, "value", None)
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def moved(pl, off, layout):
    out = Place(pl.root, pl.k + off, layout)
    out.terms = list(pl.terms)
    return out


def at(base, off):
    if not off:
        return base
    return str(int(base) + off) if base.isdigit() else f"{base}+{off}"


def wire(name):
    return re.sub(r"\W", "_", name)


def q(s):
    return json.dumps(str(s)).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def stop(msg):
    return f"er({q(msg)},0);"


def case_text(labels):
    if labels is None:
        return "anything else"
    return ", ".join(f"{show(x[0])}..{show(x[1])}" if isinstance(x, tuple) else show(x) for x in labels)


# ======================= putting it together =======================
def read_part(name):
    import pkgutil
    return pkgutil.get_data(__package__, name).decode("utf-8").replace("\r\n", "\n")


def text_places(prog):
    """Every place that holds a text."""
    out = []

    def walk(L, at):
        if not L.text:
            return
        if L.kind == "s":
            out.append(at)
        elif L.kind == "o":
            for _, off, sub, _, _ in L.members:
                walk(sub, at + off)
        elif L.kind == "a":
            for i in range(L.n or 0):
                walk(L.elem, at + i * L.elem.size)
    for _, _, base, L in prog.roots.values():
        walk(L, base)
    for c in prog.blocks.values():
        if c.b.kind != "FB":
            walk(c.data, c.base)
        walk(c.temp, c.temp_base)
    return sorted(set(out))


def kept(c):
    """An FC tested on its own gets the inputs that were set in its memory."""
    out = []
    for m in c.b.sections["input"]:
        off, L = c.data.by[m.name.lower()]
        out.append("undefined" if L.kind in "oay" else f"{'S' if L.kind == 's' else 'F'}[{c.base + off}]")
    return out


def engine(prog, extra=""):
    """(JavaScript of the PLC, its data). The page and the tests use the same text."""
    code = [c.fast + c.slow for c in prog.blocks.values()]
    order = {}
    for c in prog.blocks.values():
        if c.b.kind == "OB":
            order.setdefault(ob_role(c.b), []).append(c)
    cyc = sorted(order.get("cyclic", []), key=lambda c: (c.b.name.lower() != "main", c.b.name.lower()))
    code.append(f"const start=[{','.join(f'f{c.no}' for c in order.get('startup', []))}],cyclic=[{','.join(f'f{c.no}' for c in cyc)}];\n")
    if prog.unit:
        c, base, refs = prog.unit
        code.append(f"const unitRun=()=>f{c.no}({','.join(str(x) for x in ([base] if c.b.kind == 'FB' else []) + (kept(c) if c.b.kind == 'FC' else []) + refs)});\n")
    js = read_part("play_engine.js").replace("/*PROGRAM*/", "".join(code) + extra)
    data = {"size": prog.size, "tids": prog.tids, "image": [[k, v] for k, v in sorted(prog.image.items())], "texts": text_places(prog),
            "spans": [[c.first, c.last] for c in prog.blocks.values()]}
    return js, data
