"""Turns a program into something a person can read: call tree, sequences, IO list, and 'why is this on?'"""
import re

from .analysis import Analysis, ref_text, show, simple_kind, unwire, path_of, overlap, place
from .ast import Assign, Bin, Call, CallS, Case, If, Lit, Ref, Un, walk_expr, walk_stmts


class Transition:
    __slots__ = ("frm", "to", "cond", "line")

    def __init__(self, frm, to, cond, line):
        self.frm, self.to, self.cond, self.line = frm, to, cond, line


class Machine:
    """A sequence: one variable that a CASE (or ladder compares) looks at and the same block sets."""

    def __init__(self, plc, an, block, net, var, line, is_case):
        self.plc, self.an, self.block, self.net, self.var, self.line, self.is_case = plc, an, block, net, var, line, is_case
        self.handled, self.ranges, self.names = [], [], {}
        self.has_else = False
        self.transitions = []
        self.back = []               # states that go on to a remembered state, not to a fixed one
        self.targets = []
        self.open = False            # set from something other than a constant
        self.outside = False         # also written from another block
        self.initial = 0

    @property
    def is_state(self):
        return len(self.targets) > 1 and len(self.handled) > 1

    def in_range(self, v):
        return any(lo <= v <= hi for lo, hi in self.ranges)

    def label(self, v):
        return f"{self.names[v]} ({v})" if v in self.names else str(v)


def const(an, block, e, names):
    v = an.constant(block, e)
    if v is not None and isinstance(e, Ref):
        names[v] = e.name
    return v


def flat(e, wires):
    """AND-parts of an expression with ladder wires put back."""
    if isinstance(e, Ref) and e.scope == "W" and e.name in wires:
        yield from flat(wires[e.name], {k: v for k, v in wires.items() if k != e.name})
    elif isinstance(e, Bin) and e.op == "AND":
        yield from flat(e.a, wires)
        yield from flat(e.b, wires)
    else:
        yield e


def state_from(an, block, var, conds, wires, names):
    """(state the code is in or None, readable conditions)."""
    frm, rest = None, []
    for c in conds:
        if c[0] == "case":
            if path_of(c[1]) == var if isinstance(c[1], Ref) else False:
                if c[2] and len(c[2]) == 1 and not isinstance(c[2][0], tuple):
                    frm = const(an, block, c[2][0], names)
                elif c[2]:
                    frm = [const(an, block, x, names) for x in c[2] if not isinstance(x, tuple)]
                else:
                    rest.append(f"{show(c[1])} is any other number")
                continue
            rest.append(f"{show(c[1])} = " + ("other" if c[2] is None else "/".join(show(x) if not isinstance(x, tuple) else show(x[0]) + ".." + show(x[1]) for x in c[2])))
            continue
        cond, want = c
        for p in flat(cond, wires) if want else [cond]:
            if want and isinstance(p, Bin) and p.op == "=" and isinstance(p.a, Ref) and path_of(p.a) == var and const(an, block, p.b, names) is not None:
                frm = const(an, block, p.b, names)
            else:
                t = show(p, wires, 3)
                rest.append(t if want else f"NOT ({show(p, wires)})")
    return frm, rest


def machines(plc, an):
    out = []
    for b in plc.ordered("OB", "FB", "FC"):
        seen = {}
        for net in b.networks:
            for s, _ in walk_stmts(net.stmts):
                if isinstance(s, Case) and isinstance(s.sel, Ref) and simple_kind(an.type_of(b, s.sel)) in ("Int", None):
                    var = path_of(s.sel)
                    m = seen.get(var)
                    if m is None:
                        m = seen[var] = Machine(plc, an, b, net, s.sel, s.line, True)
                        out.append(m)
                    m.has_else |= s.orelse is not None
                    for labels, _ in s.branches:
                        for lb in labels:
                            if isinstance(lb, tuple):
                                m.ranges.append((an.constant(b, lb[0]) or 0, an.constant(b, lb[1]) or 0))
                            else:
                                v = const(an, b, lb, m.names)
                                if v is None:
                                    m.open = True
                                elif v not in m.handled:
                                    m.handled.append(v)
        # ladder sequences: state compared with constants and moved to constants
        compares = {}
        for net in b.networks:
            if net.lang == "SCL":
                continue
            for s, _ in walk_stmts(net.stmts):
                exprs = [s.value] if isinstance(s, Assign) else [c for c, _ in s.branches] if isinstance(s, If) else []
                for e in exprs:
                    for x in walk_expr(e):
                        if isinstance(x, Bin) and x.op == "=" and isinstance(x.a, Ref) and simple_kind(an.type_of(b, x.a)) == "Int":
                            v = an.constant(b, x.b)
                            if v is not None:
                                compares.setdefault(path_of(x.a), (net, x.a, []))[2].append((v, x.b))
        for var, (net, ref, vals) in compares.items():
            if var in seen or len({v for v, _ in vals}) < 2:
                continue
            m = seen[var] = Machine(plc, an, b, net, ref, net.line, False)
            for v, e in vals:
                const(an, b, e, m.names)
                if v not in m.handled:
                    m.handled.append(v)
            out.append(m)
        for var, m in seen.items():
            for net in b.networks:
                wires = unwire(net)
                for s, conds in walk_stmts(net.stmts):
                    if isinstance(s, Assign) and s.kind != "wire" and path_of(s.target) == var:
                        v = const(an, b, s.value, m.names)
                        if v is None:
                            if not (isinstance(s.value, Ref) and path_of(s.value) == var):
                                m.open = True
                                frm, _ = state_from(an, b, var, conds, wires, m.names)
                                m.back += [f for f in (frm if isinstance(frm, list) else [frm]) if f is not None and f not in m.back]
                            continue
                        frm, rest = state_from(an, b, var, conds, wires, m.names)
                        for f in frm if isinstance(frm, list) else [frm]:
                            m.transitions.append(Transition(f, v, " AND ".join(rest) or "always", s.line))
                        if v not in m.targets:
                            m.targets.append(v)
            scope = m.var.scope
            m.outside = any("W" in a.rw and a.block is not b for a in an.find(scope, var, b)) if scope == "G" else \
                b.find_local(m.var.name)[0] in ("inout", "input")
            if scope == "L":
                _, d = b.find_local(m.var.name)
                if d is not None and d.init is not None and not m.var.parts:
                    m.initial = an.constant(b, d.init) or 0
            for v in list(m.names):
                pass
    return out


def counts(*pairs):
    return ", ".join(f"{n} {name}{'' if n == 1 else 's'}" for n, name in pairs)


def md(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def type_text(t):
    if t.kind == "array":
        dims = ", ".join("*" if lo is None else f"{show(lo)}..{show(hi)}" for lo, hi in t.dims)
        return f"Array[{dims}] of {type_text(t.elem)}"
    if t.length is not None:
        return f"{t.name}[{show(t.length)}]"
    return t.name


def call_tree(plc, an):
    lines, edges = [], an.edges()

    def go(name, depth, trail):
        b = plc.block(name)
        note = f" - {b.title or first_words(b.comment)}" if b and (b.title or b.comment) else "" if b else " (not in the export)"
        lines.append("  " * depth + f"- **{b.name if b else name}**{note}")
        if name.lower() in trail:
            lines.append("  " * (depth + 1) + "- (calls itself, stopped here)")
            return
        for c, n in edges.get(name.lower(), {}).items():
            go(c, depth + 1, trail | {name.lower()})
            if n > 1:
                k = next(i for i in range(len(lines) - 1, -1, -1) if lines[i].startswith("  " * (depth + 1) + "- **" + (plc.block(c).name if plc.block(c) else c)))
                lines[k] = lines[k].replace("**", "**", 1) + f" ({n} calls)"
    for ob in plc.ordered("OB"):
        go(ob.name, 0, frozenset())
    return lines


def first_words(s, n=110):
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + "..."


def mermaid_calls(plc, an):
    ids, out = {}, ["```mermaid", "flowchart LR"]

    def node(n):
        if n.lower() not in ids:
            ids[n.lower()] = f"b{len(ids)}"
            b = plc.block(n)
            shape = ("([", "])") if b and b.kind == "OB" else ("[", "]")
            out.append(f'  {ids[n.lower()]}{shape[0]}"{b.name if b else n}"{shape[1]}')
        return ids[n.lower()]
    for frm, tos in an.edges().items():
        for to in tos:
            out.append(f"  {node(frm)} --> {node(to)}")
    return out + ["```"] if len(out) > 2 else []


def mermaid_states(m):
    out = ["```mermaid", "stateDiagram-v2"]
    states = sorted(set(m.handled) | set(m.targets))
    for v in states:
        out.append(f'  s{str(v).replace("-", "n")}: {m.names.get(v, "State")} ({v})')
    if m.initial in states:
        out.append(f'  [*] --> s{str(m.initial).replace("-", "n")}')
    seen = set()
    for t in m.transitions:
        if t.frm is None or t.frm == t.to:
            continue
        line = f'  s{str(t.frm).replace("-", "n")} --> s{str(t.to).replace("-", "n")}: {first_words(t.cond, 60).replace(":=", "=").replace(":", " ").replace(";", " ").replace("#", "")}'
        if line not in seen:
            seen.add(line)
            out.append(line)
    return out + ["```"]


def logic_lines(plc, an, b, net):
    """One readable line for everything a network writes or calls."""
    wires = unwire(net)
    for s, conds in walk_stmts(net.stmts):
        when = cond_words(conds, wires)
        if isinstance(s, Assign) and s.kind != "wire":
            value = show(s.value, wires)
            if s.kind == "coil":
                yield f"{ref_text(s.target)} is on when {value}"
            elif s.kind in ("set", "reset"):
                yield f"{ref_text(s.target)} is {'latched on' if s.kind == 'set' else 'switched off'} when {when or 'always'}"
            else:
                yield f"{ref_text(s.target)} := {value}" + (f"   (when {when})" if when else "")
        elif isinstance(s, CallS):
            en = show(s.en, wires) if s.en is not None else ""
            yield f"calls {show(s.call, wires)}" + (f"   (when {' AND '.join(x for x in (when, en) if x)})" if when or en else "")


def cond_words(conds, wires):
    out = []
    for c in conds:
        if c[0] == "case":
            vals = "other" if c[2] is None else "/".join(show(x) if not isinstance(x, tuple) else show(x[0]) + ".." + show(x[1]) for x in c[2])
            out.append(f"{show(c[1], wires)} = {vals}")
        else:
            out.append(show(c[0], wires, 3) if c[1] else f"NOT ({show(c[0], wires)})")
    return " AND ".join(out)


def program_map(prj, full=True):
    out = [f"# Program map: {prj.name}", "",
           "Made by tiaplc from the export. Facts only, nothing here is a guess. The AI turns this into the explanation.", ""]
    if prj.hardware:
        out += ["## Hardware", "", "| Station | Item | Order number |", "|---|---|---|"]
        out += [f"| {md(c[0])} | {md(c[1])} | {md(c[2].replace('OrderNumber:', ''))} |" for c in prj.hardware if "6ES7 590" not in c[2]]
        out.append("")
    for plc in prj.plcs.values():
        an = Analysis(plc)
        n = {k: len(plc.ordered(k)) for k in ("OB", "FB", "FC", "DB", "IDB")}
        out += [f"## PLC {plc.name}", "",
                counts((n["OB"], "OB"), (n["FB"], "FB"), (n["FC"], "FC"), (n["DB"], "global DB"), (n["IDB"], "instance DB"), (len(plc.types), "data type"),
                       (len(plc.tags), "tag")) + ".", ""]
        tree = call_tree(plc, an)
        if tree:
            out += ["### Call tree", ""] + tree + [""] + mermaid_calls(plc, an) + [""]
        live = an.reachable()
        idle = [b.name for b in plc.ordered("FB", "FC") if b.name.lower() not in live]
        if idle and plc.ordered("OB"):
            out += [f"Never called: {', '.join(idle)}", ""]
        io = [t for t in plc.tags.values() if t.area in ("I", "E", "Q", "A")]
        if io:
            out += ["### IO list", "", "| Tag | Address | Type | Used in |", "|---|---|---|---|"]
            for t in sorted(io, key=lambda t: (t.area not in "IE", t.address)):
                xs = an.find("G", t.name.lower())
                used = sorted({("writes: " if "W" in x.rw else "reads: ") + x.block.name for x in xs}, reverse=True)
                out.append(f"| {md(t.name)} | {t.address} | {t.type} | {md('; '.join(used) or 'not used')} |")
            out.append("")
        ms = [m for m in machines(plc, an) if m.is_state]
        if ms:
            out += ["### Sequences", ""]
            for m in ms:
                out += [f"**{m.block.name}, {ref_text(m.var)}**", ""] + mermaid_states(m) + ["", "| From | To | When |", "|---|---|---|"]
                out += [f"| {'any' if t.frm is None else md(m.label(t.frm))} | {md(m.label(t.to))} | {md(t.cond)} |" for t in m.transitions]
                out.append("")
        out += ["### Blocks", ""]
        for b in plc.ordered("OB", "FB", "FC"):
            out += [f"#### {b.kind} {b.name}", ""]
            if b.title or b.comment:
                out += [f"{b.title} {first_words(b.comment, 400)}".strip(), ""]
            rows = [(sec, m) for sec, m in b.locals() if sec in ("input", "output", "inout", "return")]
            if rows:
                out += ["| Parameter | Direction | Type | Comment |", "|---|---|---|---|"]
                out += [f"| {md(m.name)} | {sec} | {md(type_text(m.type))} | {md(m.comment)} |" for sec, m in rows] + [""]
            g = {}
            for a in an.accesses:
                if a.block is b and a.scope != "L" and a.kind != "call":
                    root = a.ref.name
                    g.setdefault(root, set()).update({"W" if "W" in a.rw else "", "R" if "R" in a.rw else ""} - {""})
            if g:
                out += ["Global data: " + ", ".join(f"{k} ({'/'.join(sorted(v))})" for k, v in sorted(g.items())), ""]
            if full:
                for net in b.networks:
                    head = f"Network {net.no}" + (f": {net.title}" if net.title else "")
                    lines = list(logic_lines(plc, an, b, net))
                    if len(b.networks) > 1 or net.title:
                        out.append(f"- {head}")
                    cap = 60
                    out += ["  - " + ln for ln in lines[:cap]]
                    if len(lines) > cap:
                        out.append(f"  - ... {len(lines) - cap} more statements, see {b.path}")
                out.append("")
    for h in prj.hmis.values():
        out += [f"## HMI {h.name}", "", counts((len(h.tags), "tag"), (len(h.screens), "screen")) + "."]
        for name, sc in h.screens.items():
            kinds = {}
            for it in sc["items"]:
                kinds[it["type"]] = kinds.get(it["type"], 0) + 1
            out.append(f"- **{name}**: " + ", ".join(f"{v} {k}" for k, v in kinds.items()))
        out.append("")
    return "\n".join(out) + "\n"


# ---------- why ----------
def why(prj, name, depth=3):
    """Everything that decides a signal, step by step back to the inputs."""
    out = [f"# What controls {name}", ""]
    found = False
    for plc in prj.plcs.values():
        an = Analysis(plc)
        want = name.strip().strip('"#').replace('"', "").replace("#", "").lower()
        block = None
        if "/" in want:                                  # Block/localName
            bn, want = want.split("/", 1)
            block = plc.block(bn)
        hits = {}
        for a in an.accesses:
            if block is not None and a.block is not block:
                continue
            if block is not None and a.scope != "L":
                continue
            if overlap(a.path, want) and a.path.count(".") <= want.count(".") + 2:
                hits.setdefault((a.scope, a.block.name if a.scope == "L" else "", want if a.scope != "L" else a.path), a)
        for (scope, bn, path), a in hits.items():
            found = True
            out += [f"## {'#' if scope == 'L' else ''}{path}" + (f" in {bn}" if bn else "") + (f" ({plc.name})" if len(prj.plcs) > 1 else ""), ""]
            trace(plc, an, prj, scope, path, a.block, depth, 0, out, set())
            readers = sorted({x.block.name for x in an.find(scope, path, a.block) if x.rw != "W"})
            out += ["", "Used in: " + (", ".join(readers) or "nothing"), ""]
    if not found:
        out.append("Not found in the program. Check the spelling, or give Block/name for a local variable.")
    return "\n".join(out) + "\n"


def trace(plc, an, prj, scope, path, block, depth, level, out, seen):
    pad = "  " * level
    key = (scope, path, block.name if scope == "L" else "")
    if key in seen:
        out.append(f"{pad}- (already shown above)")
        return
    seen.add(key)
    writes = [a for a in an.find(scope, path, block) if "W" in a.rw]
    tag = plc.tags.get(path)
    if tag and tag.area in ("I", "E"):
        out.append(f"{pad}- physical input {tag.address}")
        return
    if not writes:
        sec = block.find_local(path.split(".")[0].split("[")[0])[0] if scope == "L" else None
        if sec in ("input", "inout"):
            for c in an.calls:
                if c.callee and c.callee.lower() == block.name.lower():
                    v = next((a.value for a in c.call.args if a.name and a.name.lower() == path.split(".")[0]), None)
                    if v is not None:
                        out.append(f"{pad}- parameter, comes from {show(v, unwire(c.net))} in {place(c.caller, c.net, c.line)}")
                        if level < depth:
                            for r in refs(v, unwire(c.net)):
                                trace(plc, an, prj, r.scope, path_of(r), c.caller, depth, level + 1, out, seen)
            return
        hmi = [t["Name"] for h in prj.hmis.values() for t in h.tags.values() if t.get("PlcTag") and overlap(t["PlcTag"].replace('"', "").lower(), path)]
        out.append(f"{pad}- nothing in the PLC writes it" + (f". HMI tag: {', '.join(hmi[:3])}" if hmi else ". It keeps its start value"))
        return
    for a in writes[:12]:
        wires = unwire(a.net)
        conds = cond_words(a.conds, wires)
        s = a.stmt
        if isinstance(s, Assign):
            verb = {"set": "latched on", "reset": "switched off"}.get(s.kind)
            text = f"{verb} when {conds or 'always'}" if verb else f"= {show(s.value, wires)}" + (f", when {conds}" if conds else "")
            deps = list(refs(s.value, wires))
        else:
            text = f"written by {show(s.call, wires) if isinstance(s, CallS) else a.kind}" + (f", when {conds}" if conds else "")
            deps = []
        out.append(f"{pad}- **{a.where()}**: {text}")
        for c in a.conds:
            deps += list(refs(c[1] if c[0] == "case" else c[0], wires))
        if level + 1 < depth:
            shown = set()
            for r in deps:
                p = path_of(r)
                sec = a.block.find_local(r.name)[0] if r.scope == "L" else None
                if p == path or p in shown or sec == "constant":
                    continue
                shown.add(p)
                out.append(f"{pad}  - {ref_text(r)}")
                trace(plc, an, prj, r.scope, p, a.block, depth, level + 2, out, seen)
    if len(writes) > 12:
        out.append(f"{pad}- ... {len(writes) - 12} more writes")


def refs(e, wires):
    for x in walk_expr(e):
        if isinstance(x, Ref):
            if x.scope == "W" and x.name in wires:
                yield from refs(wires[x.name], {k: v for k, v in wires.items() if k != x.name})
            elif x.scope != "W":
                yield x


# ---------- compare two versions ----------
TIME_TEXT = re.compile(r"(?<![\w\"#])(?:LTIME|TIME|LT|T|S5TIME|S5T)#[\w.]+", re.I)


def start_value(e):
    """What a start value is, not how it's written: TIA turns T#5s into T#5S and 1.0E1 into 10.0."""
    if isinstance(e, Lit) and isinstance(e.value, (bool, int, float, str)):
        return e.value
    return show(e).lower()


def start_values(plc, b):
    """Start values a data block sets itself: path -> (path as written, value as text, value)"""
    return {path_of(r): (ref_text(r), show(v), start_value(v), r) for r, v in b.inits if not (isinstance(v, Lit) and isinstance(v.value, (list, tuple, dict)))}


def default_of(plc, b, r):
    """Start value from the data type, for a member the data block doesn't set. None if it can't be found."""
    an = Analysis(plc)
    members = b.members
    if not members and b.instance_of:
        owner = plc.block(b.instance_of) or plc.types.get(b.instance_of.lower())
        members = [m for _, m in owner.locals()] + list(owner.members) if owner else []
    typ, init = None, None
    for kind, n in [("m", r.name)] + list(r.parts):
        if kind == "i":
            typ, init = typ.elem if typ else None, None
            continue
        m = next((m for m in (members if typ is None else an.members_of(typ)) if m.name.lower() == str(n).lower()), None)
        if m is None:
            return None
        typ, init = m.type, m.init
    if init is not None:
        return show(init), start_value(init)
    name = typ.name.upper() if typ else ""
    if name == "BOOL":
        return "FALSE", False
    if name.startswith(("STRING", "WSTRING", "CHAR", "WCHAR")):
        return "''", ""
    return "0", 0


def value_diff(old_plc, new_plc, x, y):
    p, q = start_values(old_plc, x), start_values(new_plc, y)
    rows = []
    for k in sorted(p.keys() | q.keys()):
        ref = (q.get(k) or p.get(k))
        s = p[k][1:3] if k in p else default_of(old_plc, x, ref[3]) or ("default", None)
        t = q[k][1:3] if k in q else default_of(new_plc, y, ref[3]) or ("default", None)
        if s[1] != t[1]:
            rows.append(f"start value {ref[0]}: {s[0]} -> {t[0]}")
    return rows if len(rows) <= 30 else rows[:30] + [f"... {len(rows) - 30} more start values"]


def compare(old, new):
    out = [f"# What changed: {old.name} -> {new.name}", ""]
    before = len(out)
    for pn in sorted(set(old.plcs) | set(new.plcs)):
        a, b = old.plcs.get(pn), new.plcs.get(pn)
        if not a or not b:
            out += [f"- PLC {pn} was {'added' if b else 'removed'}", ""]
            continue
        rows = []
        for label, x, y in (("Block", a.blocks, b.blocks), ("Data type", a.types, b.types)):
            for k in sorted(set(x) | set(y)):
                if k not in x or k not in y:
                    rows.append(f"- {label} **{(y.get(k) or x.get(k)).name}**: {'added' if k in y else 'removed'}")
                    continue
                d = block_diff(b, x[k], y[k]) + value_diff(a, b, x[k], y[k])
                if d:
                    rows += [f"- {label} **{y[k].name}**"] + ["  - " + r for r in d]
        for k in sorted(set(a.tags) | set(b.tags)):
            s, t = a.tags.get(k), b.tags.get(k)
            if not s or not t:
                u = t or s
                rows.append(f"- Tag **{u.name}** ({u.type}, {u.address}): {'added' if t else 'removed'}")
            elif (s.type, s.address) != (t.type, t.address):
                rows.append(f"- Tag **{t.name}**: {s.type} {s.address} -> {t.type} {t.address}")
        if a.constants and b.constants:
            for k in sorted(set(a.constants) | set(b.constants)):
                s, t = a.constants.get(k), b.constants.get(k)
                if s is None or t is None:
                    rows.append(f"- Constant **{k.upper()}** ({show(t if s is None else s)}): {'added' if s is None else 'removed'}")
                elif start_value(s) != start_value(t):
                    rows.append(f"- Constant **{k.upper()}**: {show(s)} -> {show(t)}")
        elif a.constants or b.constants:
            rows.append(f"- PLC constants aren't in {(new if a.constants else old).name}, so they weren't compared. Exports have them since TiaExport 0.6.0.")
        if rows:
            out += [f"## {pn}", ""] + rows + [""]
    hw_a, hw_b = {" / ".join(r[:3]) for r in old.hardware}, {" / ".join(r[:3]) for r in new.hardware}
    if hw_a != hw_b:
        out += ["## Hardware", ""] + [f"- added {x}" for x in sorted(hw_b - hw_a)] + [f"- removed {x}" for x in sorted(hw_a - hw_b)] + [""]
    for hn in sorted(set(old.hmis) | set(new.hmis)):
        a, b = old.hmis.get(hn), new.hmis.get(hn)
        ta, tb = set(a.tags) if a else set(), set(b.tags) if b else set()
        if ta != tb:
            out += [f"## {hn}", "", f"- {len(tb - ta)} HMI tags added, {len(ta - tb)} removed", ""]
    if len(out) == before:
        out.append("No difference in blocks, types, tags, hardware or HMI tags.")
    return "\n".join(out) + "\n"


def block_diff(plc, x, y):
    rows = []

    def iface(b):
        rows_ = [("member", m) for m in b.members] + list(b.locals())
        return {(sec, m.name): (type_text(m.type), show(m.init) if m.init is not None and not isinstance(getattr(m.init, "value", None), list) else "",
                                start_value(m.init)) for sec, m in rows_}
    p, q = iface(x), iface(y)
    for k in p.keys() | q.keys():
        same = k in p and k in q and p[k][0] == q[k][0] and (p[k][1] == q[k][1] or p[k][1] and q[k][1] and p[k][2] == q[k][2])
        if not same:
            sec, n = k
            rows.append(f"{sec} {n}: " + ("added " + q[k][0] if k not in p else "removed" if k not in q else f"{' '.join(p[k][:2]).strip()} -> {' '.join(q[k][:2]).strip()}"))
    rows.sort()

    def logic(b):
        return [[TIME_TEXT.sub(lambda m: m.group().upper(), ln) for ln in logic_lines(plc, None, b, n)] for n in b.networks]
    lx, ly = logic(x), logic(y)
    if lx != ly:
        import difflib
        sx, sy = [ln for n in lx for ln in n], [ln for n in ly for ln in n]
        d = [ln for ln in difflib.unified_diff(sx, sy, lineterm="", n=0) if ln[:1] in "+-" and ln[:3] not in ("+++", "---")]
        rows += [("new: `" if ln[0] == "+" else "old: `") + ln[1:] + "`" for ln in d[:30]]
        if len(d) > 30:
            rows.append(f"... {len(d) - 30} more changed lines")
        if not d:
            rows.append("statements moved between networks")
    return rows
