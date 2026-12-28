"""machine.txt: what the plant does with the outputs. Both simulators read it with parse(), Machine runs it in sim.py."""
import re

from . import sim
from .ast import Ref, walk_expr
from .parser import ParseError, Parser


def parse(text):
    """[(line number, text, kind, ...)]. Kinds: stays name low high, start name value, ramp name sign rate condition, follow name expression wait, bad"""
    out = []
    for n, raw in enumerate(text.splitlines(), 1):
        ln = re.sub(r"(//|#(?=\s|$)).*$", "", raw).strip()
        if not ln:
            continue
        m = re.match(r"^(.+?)\s+stays?\s+(-?[\d.]+)\s*\.\.\s*(-?[\d.]+)$", ln, re.I)
        if m:
            out.append((n, ln, "stays", m.group(1), float(m.group(2)), float(m.group(3))))
            continue
        m = re.match(r"^(.+?)\s+starts?\s+(on|off|at\s+(.+))$", ln, re.I)
        if m:
            out.append((n, ln, "start", [x.strip() for x in m.group(1).split(",")], m.group(3) or m.group(2).lower()))
            continue
        m = re.match(r"^(.+?)\s+(rises|falls)\s+(.+?)\s*(?:/\s*s|per\s+s(?:econd)?)(?:\s+while\s+(.+))?$", ln, re.I)
        if m:
            out.append((n, ln, "ramp", m.group(1), "+" if m.group(2).lower() == "rises" else "-", m.group(3), m.group(4)))
            continue
        m = re.match(r"^(.+?)\s*:?=\s*(.+?)(?:\s+after\s+(\S+))?$", ln, re.I)
        out.append((n, ln, "follow", m.group(1), m.group(2), m.group(3)) if m else (n, ln, "bad"))
    return out


def limits_of(area, type_name):
    """How far a number can go when the file doesn't say."""
    if area in ("I", "E") and type_name.upper() in ("INT", "WORD", "UINT"):
        return 0, 27648
    return sim.INT_RANGE.get(type_name.upper(), (-1e30, 1e30))


class Machine:
    """Runs before every scan, on what the outputs were after the last one."""

    def __init__(self, unit, text):
        self.u, self.rules, self.held = unit, [], set()
        limits = {}
        rules = parse(text)
        for n, ln, kind, *a in rules:
            try:
                if kind == "stays":
                    limits[id_of(self.slot(a[0]))] = (a[1], a[2])
                elif kind == "start":
                    for name in a[0]:
                        s = self.slot(name)
                        flag = s.type.name.upper() == "BOOL"
                        if not flag and a[1] in ("on", "off"):
                            raise sim.SimError(f"{name} isn't a Bool, use: {name} starts at 100")
                        s.set(a[1].lower() in ("on", "1", "true") if flag else self.value(self.expr(a[1])))
                elif kind == "bad":
                    raise sim.SimError(f"can't read '{ln}'")
            except (sim.SimError, ParseError) as e:
                raise sim.SimError(f"machine file, line {n}: {e}") from None
        level = {}
        for n, ln, kind, *a in rules:
            try:
                if kind == "ramp":
                    s = self.slot(a[0])
                    key = id_of(s)
                    lo, hi = limits.get(key) or limits_of(self.area(a[0]), s.type.name)
                    self.rules.append(("ramp", key, s, a[1], self.expr(a[2]), self.expr(a[3]) if a[3] else None, lo, hi, level.setdefault(key, [0.0, False]), n))
                elif kind == "follow":
                    s = self.slot(a[0])
                    self.rules.append(("follow", id_of(s), s, self.expr(a[1]), sim.duration(a[2], n) if a[2] else None, [sim.coerce(0, s.type) if s.type.name.upper() != "BOOL" else False, 0], n))
            except (sim.SimError, ParseError) as e:
                raise sim.SimError(f"machine file, line {n}: {e}") from None
        self.driven = {r[1] for r in self.rules}

    def expr(self, text):
        p = Parser(text)
        e = p.expr()
        if p.t.kind != "eof":
            raise ParseError(f"didn't expect '{p.t.text}'", 1)
        for r in walk_expr(e):
            if isinstance(r, Ref) and r.scope == "?":
                r.scope = "G"
        return e

    def slot(self, text):
        e = self.expr(text)
        if not isinstance(e, Ref):
            raise sim.SimError(f"'{text}' isn't a tag")
        s = self.u.sim.slot(self.u.frame(), e)
        s.get()
        return s

    def area(self, name):
        t = self.u.sim.plc.tags.get(name.strip().strip('"').lower())
        return t.area if t else ""

    def value(self, e):
        return self.u.sim.value(self.u.frame(), e)

    def step(self, dt):
        now = self.u.sim.now
        for r in self.rules:
            try:
                if r[0] == "follow":
                    _, key, s, e, wait, mem, n = r
                    v = sim.coerce(self.value(e), s.type)
                    if wait is not None:
                        if v != mem[0]:
                            mem[0], mem[1] = v, now
                        if now - mem[1] < wait:
                            continue
                    if key not in self.held:
                        s.set(v)
                else:
                    _, key, s, sign, rate, cond, lo, hi, mem, n = r
                    held = key in self.held         # a broken or forced signal: the real level goes on behind it and comes back after
                    if held:
                        mem[1] = True
                    elif mem[1]:
                        mem[1] = False
                        s.set(mem[0] if s.type.name.upper() in ("REAL", "LREAL") else round(mem[0]))
                    elif abs(mem[0] - s.get()) > 1:
                        mem[0] = float(s.get())
                    if cond is not None and not self.value(cond):
                        continue
                    d = self.value(rate) * dt / 1000
                    mem[0] = min(hi, max(lo, mem[0] + d if sign == "+" else mem[0] - d))
                    if not held:
                        s.set(mem[0] if s.type.name.upper() in ("REAL", "LREAL") else round(mem[0]))
            except sim.SimError as x:
                raise sim.SimError(f"machine file, line {n}: {x}") from None


def id_of(slot):
    return id(slot.box), str(slot.key), slot.bit


class Timeline:
    """What changed when: inputs, outputs and the state numbers of sequences."""

    def __init__(self, u):
        self.u, self.lines, self.watch, self.analog = u, [], [], []
        if u.block is not None:
            for sec in ("input", "output", "static"):
                for m in u.block.sections.get(sec, []):
                    self.add(m.name, sim.Slot(u.data, m.name.lower(), m.type), sec == "static")
        else:
            for t in u.sim.plc.tags.values():
                if t.area in "IEQA":
                    self.add(t.name, sim.Slot(u.sim.tags, t.name.lower(), u.sim.tags.types[t.name.lower()]), False)
            for b in u.sim.plc.ordered("DB", "IDB"):
                self.states(b.name, u.sim.dbs.get(b.name.lower()), 0)
        self.was = [s.get() for _, s in self.watch]
        self.last = [s.get() for _, s in self.analog]

    def states(self, path, v, depth):
        if depth > 6 or len(self.watch) > 400:
            return
        if isinstance(v, sim.Arr):
            for i, x in enumerate(v.items[:50]):
                self.states(f"{path}[{v.lo + i}]", x, depth + 1)
        elif isinstance(v, sim.Obj) and not v.sys:
            for k, x in v.items():
                if isinstance(x, (sim.Obj, sim.Arr)):
                    self.states(f"{path}.{self.name(v, k)}", x, depth + 1)
                elif isinstance(x, int) and not isinstance(x, bool) and k in v.types:
                    self.add(f"{path}.{self.name(v, k)}", sim.Slot(v, k, v.types[k]), True)

    @staticmethod
    def name(obj, key):
        members = [m for _, m in obj.fb.locals()] if getattr(obj, "fb", None) is not None else []
        return next((m.name for m in members if m.name.lower() == key), key)

    def add(self, name, slot, only_state):
        if getattr(slot.type, "kind", "") != "simple":
            return
        t = slot.type.name.upper()
        if only_state:
            if t in sim.INT_RANGE and "TIME" not in t and re.fullmatch(r"(stat|s_?)?(state|step)(no|nr|number)?", name.split(".")[-1], re.I):
                self.watch.append((name, slot))
        elif t == "BOOL":
            self.watch.append((name, slot))
        elif t in sim.INT_RANGE or t in ("REAL", "LREAL"):
            self.analog.append((name, slot))

    def note(self, text):
        self.lines.append(f"{self.u.sim.now / 1000:7.1f} s  > {text}")

    def look(self):
        out, said = [], set()
        for i, (name, s) in enumerate(self.watch):
            v = s.get()
            if v != self.was[i]:
                same = (name.rpartition(".")[0], self.was[i], v)          # a state and its copy on the output: once is enough
                if isinstance(v, bool) or same not in said:
                    out.append(f"{name} {'on' if v else 'off'}" if isinstance(v, bool) else f"{name} {self.was[i]} -> {v}")
                    said.add(same)
                self.was[i] = v
        if out:
            for i, (name, s) in enumerate(self.analog):
                v = s.get()
                if v != self.last[i]:
                    out.append(f"{name} at {v:g}")
                    self.last[i] = v
            self.lines.append(f"{self.u.sim.now / 1000:7.1f} s  {', '.join(out)}")
