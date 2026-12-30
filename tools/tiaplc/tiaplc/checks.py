"""The checks. Each one has an ID, looks at the parsed program and reports only what it can point to."""
import re

from .analysis import (COUNTER_TYPES, EDGE_TYPES, TIMER_TYPES, Analysis, is_instance_type, overlap, path_of, place, ref_text, show,
                       simple_kind, unwire)
from .ast import Assign, Bin, Call, CallS, Case, For, If, Jump, Lit, Raw, Ref, Region, Repeat, Un, While, walk_expr, walk_stmts
from .explain import machines
from .guidelines import Guidelines, is_company
from .parser import SYSTEM_TYPES

CHECKS = {}          # id -> (severity, title, where the rule comes from, why it matters)
RUN = []

SEVERITIES = ("Critical", "Major", "Minor", "Info")


def rule(id_, severity, title, source, why):
    CHECKS[id_] = (severity, title, source, why)


def check(fn):
    RUN.append(fn)
    return fn


class Finding:
    def __init__(self, id_, where, what, fix, confidence="Sure", severity=None, plc=""):
        self.id, self.where, self.what, self.fix = id_, [where] if isinstance(where, str) else list(where), what, fix
        self.confidence, self.severity, self.plc = confidence, severity or CHECKS[id_][0], plc
        self.rule = ""               # the company's own rule number, set by run()

    @property
    def title(self):
        return CHECKS[self.id][1]

    @property
    def ids(self):
        return self.id if self.rule in ("", self.id) else f"{self.rule}, check {self.id}"

    def as_dict(self):
        return {"id": self.id, "severity": self.severity, "confidence": self.confidence, "title": self.title, "plc": self.plc,
                "where": self.where, "what": self.what, "fix": self.fix, "source": CHECKS[self.id][2], "rule": self.rule}


# ======================= faults =======================
F = "fault check"
rule("FLT-01", "Major", "Same signal driven from more than one place", F + ", PLCopen CP12/CP26", "The last write in the scan wins, so the other logic silently does nothing.")
rule("FLT-02", "Major", "Set but never reset", F, "Once it's on it stays on until the PLC restarts.")
rule("FLT-03", "Major", "Logic switched off with a constant", F + ", styleguide DA009", "A FALSE in series (or TRUE in parallel) was usually left from testing and hides the real condition.")
rule("FLT-04", "Critical", "State is set but no step handles it", F, "The sequence stops dead in a state with no code.")
rule("FLT-05", "Minor", "State can't be reached", F, "Dead code, or a transition is missing.")
rule("FLT-06", "Major", "State has no way out", F, "The sequence gets stuck there unless something outside resets it.")
rule("FLT-07", "Minor", "CASE without ELSE", F + ", styleguide DA017", "An unexpected value does nothing, with no fault and no recovery.")
rule("FLT-08", "Major", "Timer or FB instance called more than once per scan", F + ", PLCopen CP20", "Both calls share the same memory, so timers restart or finish early.")
rule("FLT-09", "Major", "Timer has no preset time", F, "PT is 0, so the timer finishes at once or never does anything.")
rule("FLT-10", "Critical", "Memory kept in a temp", F, "Temps don't survive the scan. Timers, FB instances and edge bits in Temp don't work.")
rule("FLT-11", "Major", "Edge memory bit used twice", F, "Two edge instructions overwrite each other's memory, so edges get lost.")
rule("FLT-12", "Major", "REAL compared with = or <>", F + ", PLCopen CP8", "Rounding means two REAL values are almost never exactly equal.")
rule("FLT-13", "Major", "Division with no check for 0", F + ", styleguide SE001", "Dividing by 0 gives an invalid result that spreads through the math.")
rule("FLT-14", "Major", "Array index not range-checked", F + ", secure PLC practice 9", "An index outside the array stops the CPU or reads the wrong data.")
rule("FLT-15", "Critical", "Loop runs past the end of the array", F, "Access outside the array: programming error, CPU can go to STOP.")
rule("FLT-16", "Major", "FC output isn't written on every path", F, "On some paths the caller gets a random or old value.")
rule("FLT-17", "Info", "Read but never written", F, "It always has its start value. Fine for a setpoint, a bug for a signal.")
rule("FLT-18", "Info", "Written but never read", F, "Leftover logic, or the part that should use it is missing.")
rule("FLT-19", "Major", "Two tags on the same address", F + ", PLCopen CP4", "Writing one changes the other.")
rule("FLT-20", "Minor", "Block is never called", F + ", PLCopen CP2", "The code doesn't run.")
rule("FLT-21", "Info", "Calls a block that isn't in the export", F, "That logic wasn't reviewed.")
rule("FLT-22", "Critical", "Blocks call each other in a loop", F + ", PLCopen CP13", "Recursion can overflow the stack and stop the CPU.")
rule("FLT-23", "Major", "Opposite outputs without an interlock", F + ", secure PLC practice 7", "Forward/reverse or open/close can be on together.")
rule("FLT-24", "Minor", "Loop length depends on a condition", F, "If the condition never changes, the scan watchdog stops the CPU.")
rule("FLT-25", "Major", "Loop counter changed inside the loop", F + ", PLCopen L22", "The loop can skip items or never end.")
rule("FLT-26", "Major", "Program writes to an input", F, "The input image is overwritten every scan, so the write is lost or hides the real signal.")
rule("FLT-27", "Minor", "Jumps in the code", "styleguide DA018, PLCopen CP19", "Jumps skip networks and make the logic hard to follow.")
rule("FLT-28", "Major", "Output written by address", F, "POKE to the output area doesn't show in cross references, and normal logic can overwrite it.")
rule("FLT-29", "Minor", "FB reads its own output before writing it", F + ", TIA compiler warning, styleguide DA008", "It gets last scan's value. TIA warns that it might not be initialized.")
rule("SYN-01", "Critical", "Code couldn't be read", "syntax", "TIA will most likely refuse it, or this tool doesn't know the instruction.")
rule("SYN-02", "Critical", "Name isn't declared", "syntax", "It won't compile.")
rule("SYN-03", "Critical", "Call doesn't match the block's interface", "syntax", "It won't compile, or an in/out is left open.")
rule("SYN-04", "Critical", "Types don't match", "syntax", "TIA won't convert this on its own.")
rule("SYN-05", "Major", "File isn't UTF-8 with BOM", "SIMATIC SD import", "TIA can misread the file. SDBuild adds the BOM for one-file jobs.")
rule("SYN-06", "Critical", "Name declared twice", "syntax", "The second one overwrites the first on import.")

# ======================= HMI =======================
H = "HMI check"
rule("HMI-01", "Major", "HMI tag points to nothing in the PLC", H, "The screen shows ### or an old value.")
rule("HMI-02", "Major", "Screen uses an HMI tag that doesn't exist", H, "The item doesn't work at runtime.")
rule("HMI-03", "Major", "HMI sets a bit the PLC never clears", H, "The command stays on after one press.")
rule("HMI-04", "Minor", "Button does nothing", H, "No event is configured on it.")
rule("HMI-05", "Minor", "Item is outside the screen", H, "The operator can't see or reach all of it.")
rule("HMI-06", "Minor", "Operator value isn't checked in the PLC", H + ", secure PLC practice 8", "Limits only on the HMI can be bypassed.")
rule("HMI-07", "Info", "No login on anything that writes", H, "Anyone at the panel can change values.")

# ======================= company guidelines =======================
# These run only when the company's own guidelines ask for them (guidelines.py). The severity comes from there: Rule = Major, Rec = Minor.
A = "your guidelines"
rule("TAG-01", "Major", "Names in another style", A, "One style makes names easy to read and search.")
rule("TAG-02", "Major", "Special characters in names", A, "Spaces and special letters cause trouble in other tools and languages.")
rule("TAG-03", "Major", "Names don't say what they are", A, "The next person has to guess.")
rule("TAG-05", "Minor", "Plant numbers inside reusable blocks", A, "The block can't be reused as is.")
rule("TAG-06", "Major", "Variables without the prefix for their section", A, "You can't see from the name where the value lives.")
rule("TAG-07", "Major", "Constants in another style", A, "They look like variables.")
rule("TAG-08", "Major", "Data types without the prefix", A, "They get mixed up with blocks and tags.")
rule("TAG-09", "Minor", "Array names aren't plural", A, "The name hides that there's more than one.")
rule("TAG-10", "Minor", "Names that are too long", A, "They get cut off in the editor and on screens.")
rule("BLK-01", "Major", "Block names in another style", A, "One style makes blocks easy to tell from tags.")
rule("BLK-02", "Major", "Instances without the prefix", A, "You can't see that it's instance data.")
rule("BLK-04", "Major", "Blocks without the prefix for their kind", A, "You can't see the kind of block from the name.")
rule("PRG-01", "Major", "Single instance called inside an FB", A, "The FB can't be used twice. Use a multi-instance or pass it in.")
rule("PRG-02", "Major", "Global data used inside an FC or FB", A, "The block can't be reused or tested on its own.")
rule("PRG-03", "Major", "STRUCT used instead of a data type", A, "The same structure has to be kept up in several places.")
rule("PRG-04", "Major", "FB's static data used from outside", A, "A change inside the FB breaks code somewhere else.")
rule("PRG-05", "Major", "Temp read before it's written", F, "The value is random at that point.")
rule("PRG-06", "Major", "Array doesn't start at 0 or has a typed-in end", A, "Loops and arrays drift apart when the size changes.")
rule("PRG-07", "Minor", "Non-optimized block", A, "Slower access and fixed offsets. Fine for comm data.")
rule("PRG-08", "Minor", "ANY pointer", A, "No type check. Variant is safer.")
rule("PRG-09", "Major", "Code without comments", A, "Nobody knows later what a network is for.")
rule("PRG-10", "Minor", "FC keeps data between scans", A, "Data that has to survive belongs in an FB.")
rule("PRG-11", "Minor", "Instance data written from outside the FB", A, "It goes around the interface, so nobody sees who sets it.")
rule("PRG-12", "Minor", "Structure passed by value", A, "It's copied on every call. In/out passes it by reference.")
rule("PRG-13", "Minor", "Memory bits, clock memory or S5 timers", A, "Global, easy to use twice, and not symbolic by nature.")
rule("PRG-14", "Minor", "Too many parameters", A, "Calls get hard to read. Group them in a data type.")
rule("PRG-15", "Minor", "Numbers typed into the code", A, "Nobody knows what 37 means, and it has to be changed in every place.")
rule("LIB-03", "Major", "Version number format", A, "Versions can't be compared.")

# ======================= security settings =======================
G = "security check, secure PLC practices 13 and 14"
rule("SEC-02", "Minor", "CPU has no access protection", G, "Anyone on the network can read and change the program.")
rule("SEC-03", "Minor", "PUT/GET access is allowed", G, "Other devices can read and write CPU data without a password.")
rule("SEC-05", "Minor", "Security events aren't summarized", "security check", "A flood of events can hide the important ones and load the CPU.")
rule("SEC-06", "Minor", "Web server is on", G, "One more way in. Off unless it's needed, then HTTPS only.")

CAPS = re.compile(r"[A-Z][A-Z0-9]*(_[A-Z0-9]+)*\Z")
VAGUE = re.compile(r"(?:[a-z]|tmp|temp|test|bit|flag|var|x|y|dummy|new|old|data)\d*\Z", re.I)
OPPOSITE = [("forward", "reverse"), ("fwd", "rev"), ("open", "close"), ("up", "down"), ("extend", "retract"), ("raise", "lower"),
            ("left", "right"), ("heat", "cool"), ("in", "out"), ("clockwise", "counterclockwise"), ("fill", "drain")]


class Ctx:
    def __init__(self, prj, plc, partial=False, rules=None):
        self.prj, self.plc, self.an, self.partial = prj, plc, Analysis(plc), partial
        self.rules = rules or Guidelines()
        self.out = []
        self.questions = []
        self.notes = []
        self.hmi_tags = []           # (path, hmi tag dict) for this PLC
        for h in prj.hmis.values():
            for t in h.tags.values():
                if t.get("PlcTag") and t.get("PlcName", plc.name) == plc.name:
                    self.hmi_tags.append((hmi_path(t["PlcTag"]), t, h))

    def add(self, *a, **k):
        self.out.append(Finding(*a, plc=self.plc.name, **k))

    def hmi_touches(self, path):
        return any(overlap(p, path) for p, _, _ in self.hmi_tags)

    def code(self):
        return self.plc.ordered("OB", "FB", "FC")


def hmi_path(t):
    return re.sub(r'"', "", t).lower()


def some(items, n=3):
    items = list(dict.fromkeys(items))
    return ", ".join(items[:n]) + (f" and {len(items) - n} more" if len(items) > n else "")


def group(ctx, id_, rows, what, fix, confidence="Sure", severity=None):
    """One finding for many places. rows = [(where, name)]"""
    if rows:
        by = {}
        for w, n in rows:
            by.setdefault(w, []).append(n)
        names = {n for _, n in rows}
        ctx.add(id_, [f"{w}: {some(n, 6)}" for w, n in list(by.items())[:15]] + ([f"and {len(by) - 15} more places"] if len(by) > 15 else []),
                what.format(n=len(names), s="" if len(names) == 1 else "s"), fix, confidence, severity)


# ---------- helpers on conditions ----------
def cond_text(conds, wires):
    out = []
    for c in conds:
        if c[0] == "case":
            out.append(f"{show(c[1])} = " + ("other" if c[2] is None else "/".join(show(x[0]) + ".." + show(x[1]) if isinstance(x, tuple) else show(x) for x in c[2])))
        else:
            out.append(show(c[0], wires) if c[1] else f"NOT ({show(c[0], wires)})")
    return " AND ".join(out)


def refs_in(e, wires=None):
    for x in walk_expr(e):
        if isinstance(x, Ref):
            if x.scope == "W" and wires and x.name in wires:
                yield from refs_in(wires[x.name], {k: v for k, v in wires.items() if k != x.name})
            elif x.scope != "W":
                yield x


def exclusive(a, b):
    """True when two condition lists can't both hold (different branches of the same IF or CASE)."""
    for x, y in zip(a, b):
        if x is y or x == y:
            continue
        if x[0] == "case" and y[0] == "case" and x[1] is y[1]:
            return True
        if x[0] != "case" and y[0] != "case" and x[0] is y[0] and x[1] != y[1]:
            return True
        return False
    return False


def is_output(ctx, a):
    t = ctx.plc.tags.get(a.path)
    return (t is not None and t.area in ("Q", "A")) or (a.scope == "A" and a.path[:1] in "qa")


# ======================= syntax and compile checks =======================
@check
def c_syntax(ctx):
    for b in list(ctx.plc.types.values()) + ctx.plc.ordered():
        for line, msg in b.errors:
            ctx.add("SYN-01", f"{b.name} / line {line}", msg, "Fix the syntax. If TIA accepts it, tell the repo owner so the tool can learn it.", "Likely")
        for n in b.networks:
            for line, msg in n.errors:
                sure = "S7_Language" in msg or "missing" in msg
                ctx.add("SYN-01", place(b, n) + ("" if n.lang == "SCL" and len(b.networks) == 1 else "") + f" (file line {line})", msg,
                        "Fix the syntax. If TIA accepts it, tell the repo owner so the tool can learn it.", "Sure" if sure else "Likely")
    for name, p1, p2 in ctx.plc.duplicates:
        ctx.add("SYN-06", [p1, p2], f'"{name}" is declared in both files.', "Keep one.")
    bad = [f for f in ctx.prj.bom_missing if f.startswith(ctx.plc.name + "/") or len(ctx.prj.plcs) == 1]
    if bad:
        ctx.add("SYN-05", bad[:10], f"{len(bad)} file(s) have no BOM.", "Save them as 'UTF-8 with BOM', or send them as one job file and let SDBuild write them.")


@check
def c_declared(ctx):
    an, plc = ctx.an, ctx.plc
    seen = set()
    for a in an.accesses:
        root = a.path.split(".")[0].split("[")[0]
        if a.scope == "L":
            key = (a.block.name, root)
            sec, m = a.block.find_local(root)
            if m is None and a.block.kind == "FC" and root == a.block.name.lower():
                continue
            if m is None and key not in seen and a.kind != "raw":
                seen.add(key)
                ctx.add("SYN-02", a.where(), f"#{a.ref.name} isn't declared in {a.block.name}.", f"Declare it in the interface, or fix the name.")
            elif m is not None and a.ref.parts and an.type_of(a.block, a.ref) is None:
                bad = first_unknown(an, a.block, a.ref)
                if bad and (key, bad) not in seen:
                    seen.add((key, bad))
                    ctx.add("SYN-02", a.where(), f"{ref_text(a.ref)}: '{bad}' doesn't exist there.", "Fix the member name, or add it to the type.")
        elif a.scope == "G" and root not in seen:
            db = plc.block(root)
            if root in plc.constants and db is None and root not in plc.tags:
                continue
            if root not in plc.tags and db is None:
                seen.add(root)
                if "~" in root or a.kind == "raw":
                    continue
                consts = [c for c in an.calls if c.callee and c.callee.lower() == root]
                if consts:
                    continue
                known_all = not plc.missing_tags_file
                ctx.add("SYN-02", a.where(), f'"{a.ref.name}" isn\'t a tag, block or DB in these files.',
                        "Add it to tags.txt or the job, or fix the name. If it's a user or system constant in TIA, ignore this.",
                        "Likely" if known_all else "Check", "Major" if ctx.partial is False else "Critical")
            elif db is not None and a.ref.parts and an.type_of(a.block, a.ref) is None:
                bad = first_unknown(an, a.block, a.ref)
                if bad:
                    seen.add(root + "." + bad)
                    ctx.add("SYN-02", a.where(), f"{ref_text(a.ref)}: '{bad}' doesn't exist there.", "Fix the member name, or add it to the DB.")
    # start values in a data block, after BEGIN
    for b in plc.ordered():
        for ref, _ in b.inits:
            bad = first_unknown(an, b, Ref("G", b.name, [("m", ref.name)] + list(ref.parts), ref.line))
            if bad and (b.name, bad) not in seen:
                seen.add((b.name, bad))
                ctx.add("SYN-02", f"{b.name} / line {ref.line}", f"Start value for {'.'.join([ref.name] + [str(v) for k, v in ref.parts if k == 'm'])}: '{bad}' doesn't exist there.",
                        "Fix the member name, or add it to the DB or its data type.")
    # types
    done = set()
    for b in list(plc.types.values()) + plc.ordered():
        for m in list(b.members) + [m for _, m in b.locals()]:
            for t in deep_types(m.type):
                n = t.name.lower()
                for _, hi in t.dims if t.kind == "array" else []:
                    if isinstance(hi, Ref) and hi.scope == "G" and hi.name.lower() not in plc.constants and hi.name.lower() not in done:
                        done.add(hi.name.lower())
                        ctx.add("SYN-02", f"{b.name} / {m.name}", f'Array end "{hi.name}" isn\'t a constant in these files.',
                                "Add it to constants.txt: Table | Name | Int | Value. If it's already a user constant in TIA, ignore this.", "Likely", "Major")
                if t.kind == "named" and n not in plc.types and not (plc.block(n) and plc.block(n).kind == "FB") and n not in done:
                    done.add(n)
                    ctx.add("SYN-02", f"{b.name} / {m.name}", f'Data type "{t.name}" isn\'t in these files.',
                            "Add the type to the job, or fix the name. A library or system type is fine.", "Check", "Major")
        if b.kind == "IDB" and not plc.block(b.instance_of) and b.instance_of.upper() not in SYSTEM_TYPES:
            ctx.add("SYN-02", b.name, f'Instance of "{b.instance_of}", which isn\'t in these files.', "Add the FB, or fix the name.", "Likely", "Major")


def deep_types(t):
    yield t
    if t.elem:
        yield from deep_types(t.elem)
    for m in t.members:
        yield from deep_types(m.type)


def first_unknown(an, block, r):
    """Name of the first member that isn't in its parent type. None when the parent itself isn't known."""
    for k in range(len(r.parts)):
        if r.parts[k][0] != "m":
            continue
        parent = an.type_of(block, Ref(r.scope, r.name, r.parts[:k]))
        if parent is None:
            return None
        if an.type_of(block, Ref(r.scope, r.name, r.parts[:k + 1])) is None:
            if parent.kind == "named" and not an.members_of(parent):
                return None
            if parent.kind == "simple" and not is_instance_type(parent):
                return None
            return r.parts[k][1]
    return None


@check
def c_calls(ctx):
    an, plc = ctx.an, ctx.plc
    missing = {}
    for c in an.calls:
        if c.target is None:
            continue
        b = plc.block(c.callee) if c.callee else None
        if b is None:
            if c.callee and c.callee_type in ("?", "FB"):
                missing.setdefault(c.callee, []).append(place(c.caller, c.net, c.line))
            elif c.callee_type in TIMER_TYPES | COUNTER_TYPES | EDGE_TYPES:
                ok = {"IN", "PT", "Q", "ET", "R", "CU", "CD", "LD", "PV", "CV", "QU", "QD", "CLK"}
                for a in c.call.args:
                    if a.name and a.name.upper() not in ok:
                        ctx.add("SYN-03", place(c.caller, c.net, c.line), f"{ref_text(c.target)} has no parameter '{a.name}'.", "Timers use IN, PT, Q, ET. Counters use CU, CD, R, LD, PV, Q, CV.")
            continue
        if b.kind == "FB" and c.target.scope == "G" and c.target.name.lower() == b.name.lower():
            ctx.add("SYN-03", place(c.caller, c.net, c.line), f'"{b.name}" is an FB but it\'s called without an instance.', f'Call an instance: "Inst{b.name}"( ... ) or #inst{b.name}( ... ).')
            continue
        names = {}
        for sec, m in b.locals():
            if sec in ("input", "output", "inout"):
                names[m.name.lower()] = (sec, m)
        given = set()
        for a in c.call.args:
            if a.name is None:
                continue
            hit = names.get(a.name.lower())
            given.add(a.name.lower())
            if hit is None:
                if a.name.upper() not in ("EN", "ENO"):
                    ctx.add("SYN-03", place(c.caller, c.net, c.line), f"{b.name} has no parameter '{a.name}'. It has: {', '.join(m.name for _, m in names.values())}.", "Fix the parameter name.")
            elif a.op == "=>" and hit[0] != "output":
                ctx.add("SYN-03", place(c.caller, c.net, c.line), f"'{a.name}' is an {hit[0]} of {b.name}, so it needs := and not =>.", "Use :=")
            elif a.op == ":=" and hit[0] == "output" and a.value is not None:
                ctx.add("SYN-03", place(c.caller, c.net, c.line), f"'{a.name}' is an output of {b.name}, so it needs => and not :=.", "Use =>")
            elif a.value is not None:
                want, got = simple_kind(hit[1].type), an.kind_of(c.caller, a.value)
                if not fits(want, got, a.value if a.op == ":=" else None):
                    ctx.add("SYN-04", place(c.caller, c.net, c.line), f"{b.name}.{a.name} is {hit[1].type.name} but gets {show(a.value, unwire(c.net))} ({got}).", "Convert it, or fix the parameter.")
        open_ = [m.name for sec, m in names.values() if m.name.lower() not in given
                 and (sec == "inout" or (b.kind == "FC" and sec == "input" and m.init is None))]
        if open_ and not any(a.name is None for a in c.call.args):
            ctx.add("SYN-03", place(c.caller, c.net, c.line), f"Call of {b.name} leaves {some(open_, 5)} open.", "Connect every input of an FC and every in/out.")
    for name, places in missing.items():
        ctx.add("FLT-21", places[:5], f'"{name}" is called but its code isn\'t here.', "Export it too (know-how protection, or a failed export), or review it by hand.")


def fits(want, got, value=None):
    if want is None or got is None or want == got:
        return True
    if want == "Real" and got == "Int":
        return True
    if want == "Time" and got == "Int":
        return False
    if want == "Int" and got == "Bool":
        return False
    if want == "Bool" and got == "Int" and isinstance(value, Lit) and value.value in (0, 1):
        return True
    return False


@check
def c_types(ctx):
    for b in ctx.code():
        for n in b.networks:
            wires = unwire(n)
            for s, _ in walk_stmts(n.stmts):
                if isinstance(s, Assign) and s.kind != "wire":
                    want, got = ctx.an.kind_of(b, s.target), ctx.an.kind_of(b, s.value)
                    if not fits(want, got, s.value):
                        ctx.add("SYN-04", place(b, n, s.line), f"{ref_text(s.target)} is {want} but gets {show(s.value, wires)} ({got}).",
                                f"Convert it, e.g. {got.upper()}_TO_{want.upper()}( ... )." if {want, got} <= {"Int", "Real", "Time"} else "Fix the type.")
                if isinstance(s, If):
                    for c, _ in s.branches:
                        k = ctx.an.kind_of(b, c)
                        if k not in (None, "Bool"):
                            ctx.add("SYN-04", place(b, n, s.line), f"IF {show(c, wires)}: that's {k}, not a Bool.", "Compare it with something.")


# ======================= faults =======================
@check
def c_double(ctx):
    by = {}
    for a in ctx.an.accesses:
        if a.rw == "W" and a.kind in ("coil", "sr", "=", "out", "move") and "*" not in a.path:
            if a.scope == "L":
                sec, _ = a.block.find_local(a.ref.name)
                if sec in ("temp", None) or a.kind != "coil":
                    continue
                key = ("L", a.block.name.lower(), a.path)
            else:
                key = ("G", "", a.path)
            by.setdefault(key, []).append(a)
    live = ctx.an.reachable()
    for (scope, _, path), ws in by.items():
        if ctx.plc.ordered("OB"):
            ws = [w for w in ws if w.block.name.lower() in live] or ws
        spots = {}
        for w in ws:
            spots.setdefault((w.block.name, w.net.no) if w.net.lang != "SCL" else (w.block.name, "scl"), []).append(w)
        coils = [w for w in ws if w.kind in ("coil", "sr") or (w.kind == "=" and not w.conds)]
        if len(spots) < 2 and not (len([w for w in ws if w.kind == "coil"]) > 1):
            continue
        if len(coils) < 2 and not is_output(ctx, ws[0]):
            continue
        if any(exclusive(x.conds, y.conds) for x in ws for y in ws if x is not y):
            continue
        out = is_output(ctx, ws[0])
        sure = len(coils) > 1
        ctx.add("FLT-01", [w.where() for w in ws][:8], f"{ref_text(ws[0].ref)} is written in {len(ws)} places. Only the last one in the scan counts.",
                "Write it once. Combine the conditions with OR, or use one internal bit per source.", "Sure" if sure else "Likely",
                "Critical" if out and sure else "Major")


@check
def c_set_reset(ctx):
    for a in ctx.an.accesses:
        if a.kind != "set" or "*" in a.path:
            continue
        others = [x for x in ctx.an.find(a.scope, a.path, a.block) if "W" in x.rw and x.kind != "set"]
        if others:
            continue
        hmi = a.scope == "G" and ctx.hmi_touches(a.path)
        ctx.add("FLT-02", a.where(), f"{ref_text(a.ref)} is latched on and nothing in the PLC turns it off." + (" The HMI has a tag on it and might." if hmi else ""),
                "Add the reset condition.", "Check" if hmi else "Sure", "Critical" if is_output(ctx, a) and not hmi else None)


@check
def c_constant_logic(ctx):
    for b in ctx.code():
        for n in b.networks:
            for s, _ in walk_stmts(n.stmts):
                exprs = [s.value] if isinstance(s, Assign) else [c for c, _ in s.branches] if isinstance(s, If) else []
                for e in exprs:
                    if isinstance(s, If) and isinstance(e, Lit) and e.type == "Bool" and not s.ladder:
                        ctx.add("FLT-03", place(b, n, s.line), f"IF {show(e)}: this branch {'always' if e.value else 'never'} runs.", "Remove the constant, or delete the dead code.")
                    for x in walk_expr(e):
                        if isinstance(x, Bin) and x.op in ("AND", "OR"):
                            for side, other in ((x.a, x.b), (x.b, x.a)):
                                off = isinstance(side, Lit) and side.type == "Bool" and side.value == (x.op == "OR") and side.text
                                inv = isinstance(side, Un) and side.op == "NOT" and isinstance(side.a, Lit) and side.a.type == "Bool" and side.a.value == (x.op == "AND")
                                if off or inv:
                                    ctx.add("FLT-03", place(b, n, s.line), f"{show(x, unwire(n))}: the constant decides the result, so {show(other, unwire(n))} does nothing.",
                                            "Remove the constant or the logic it switches off.")


@check
def c_states(ctx):
    for m in machines(ctx.plc, ctx.an):
        name = ref_text(m.var)
        where = place(m.block, m.net, m.line)
        if m.is_case and not m.has_else:
            ctx.add("FLT-07", where, f"CASE {name} has no ELSE.", "Add an ELSE that sets a fault or goes back to a safe state.")
        if not m.is_state or m.open:
            continue
        for v in m.targets:
            if v not in m.handled and not m.in_range(v) and m.is_case:
                ctx.add("FLT-04", [place(m.block, m.net, t.line) for t in m.transitions if t.to == v][:4], f"{name} is set to {m.label(v)}, but the CASE has no branch for it.",
                        "Add the branch, or fix the state number.", "Sure" if not m.has_else else "Likely", None if not m.has_else else "Major")
        for v in m.handled:
            if v not in m.targets and v != m.initial and not m.outside:
                ctx.add("FLT-05", where, f"Nothing sets {name} to {m.label(v)}.", "Delete the branch, or add the missing transition.", "Likely")
            if not any(t.frm in (v, None) and t.to != v for t in m.transitions):
                ctx.add("FLT-06", where, f"State {m.label(v)} of {name} never moves on.", "Add the exit condition and a timeout.", "Check" if m.outside else "Likely")


@check
def c_instances(ctx):
    by = {}
    for c in ctx.an.calls:
        if c.target is None or c.callee_type in ("FC", "OB"):
            continue
        p = path_of(c.target)
        if "*" in p or (c.target.scope == "L" and c.caller.find_local(c.target.name)[0] == "inout"):
            continue
        by.setdefault((c.target.scope, c.caller.name.lower() if c.target.scope == "L" else "", p), []).append(c)
    for (_, _, p), cs in by.items():
        if len(cs) > 1:
            pairs = [(x, y) for i, x in enumerate(cs) for y in cs[i + 1:]]
            if all(x.net is y.net and exclusive(x.conds, y.conds) for x, y in pairs):
                continue
            ctx.add("FLT-08", [place(c.caller, c.net, c.line) for c in cs][:6], f"{ref_text(cs[0].target)} is called {len(cs)} times.",
                    "Call each instance once per scan, or give each call its own instance.")
    for c in ctx.an.calls:
        if c.target is None:
            continue
        w = place(c.caller, c.net, c.line)
        typ = c.callee_type
        if c.target.scope == "L" and c.caller.find_local(c.target.name)[0] == "temp" and typ != "FC":
            ctx.add("FLT-10", w, f"{ref_text(c.target)} ({typ}) is declared in Temp.", "Move it to Static in an FB, or use an instance DB.")
        if typ in TIMER_TYPES or c.call.method in ("TON", "TOF", "TP", "TONR"):
            pt = next((a for a in c.call.args if (a.name or "").upper() == "PT"), None)
            written = any(x for x in ctx.an.find(c.target.scope, path_of(c.target) + ".pt", c.caller) if x.rw == "W" and x.path.endswith(".pt"))
            if (pt is None or pt.value is None) and not written:
                ctx.add("FLT-09", w, f"{ref_text(c.target)} has no PT.", "Give it a preset time.")
            elif pt is not None and pt.value is not None and ctx.an.constant(c.caller, pt.value) == 0:
                ctx.add("FLT-09", w, f"{ref_text(c.target)} has PT = 0.", "Give it a real preset time.")
    bits = {}
    for a in ctx.an.accesses:
        if a.kind == "edge" and "*" not in a.path:
            bits.setdefault((a.scope, a.block.name if a.scope == "L" else "", a.path), []).append(a)
            if a.scope == "L" and a.block.find_local(a.ref.name)[0] == "temp":
                ctx.add("FLT-10", a.where(), f"Edge memory {ref_text(a.ref)} is a temp.", "Move the edge bit to Static (FB) or a DB.")
    for xs in bits.values():
        if len(xs) > 1:
            ctx.add("FLT-11", dict.fromkeys(x.where() for x in xs), f"{ref_text(xs[0].ref)} is the memory bit of {len(xs)} edges.", "Give every edge its own bit.")


@check
def c_math(ctx):
    an = ctx.an
    reals = []
    for b in ctx.code():
        for n in b.networks:
            wires = unwire(n)
            looped = {s.var.name.lower() for s, _ in walk_stmts(n.stmts) if isinstance(s, For)}
            checked = compared(n)
            for s, conds in walk_stmts(n.stmts):
                guard = {path_of(r) for c in conds for r in refs_in(c[1] if c[0] == "case" else c[0], wires)}
                from .project import stmt_exprs
                for e in stmt_exprs(s):
                    for x in walk_expr(e):
                        if isinstance(x, Bin) and x.op in ("=", "<>") and "Real" in (an.kind_of(b, x.a), an.kind_of(b, x.b)):
                            zero = any(isinstance(y, Lit) and y.value == 0 for y in (x.a, x.b))
                            if not zero and not change_test(x):
                                reals.append((place(b, n, x.line or getattr(s, "line", 0)), show(x, wires)))
                        if isinstance(x, Bin) and x.op in ("/", "MOD", "DIV") and an.constant(b, x.b) is None:
                            rs = {path_of(r) for r in refs_in(x.b)}
                            consts = all(r.scope == "L" and b.find_local(r.name)[0] == "constant" for r in refs_in(x.b))
                            if rs and not consts and not (rs & (guard | checked)) and an.kind_of(b, x.b) != "Time":
                                ctx.add("FLT-13", place(b, n, x.line or getattr(s, "line", 0)), f"{show(x, wires)}: {show(x.b)} could be 0.", "Check it first: IF divisor <> 0 THEN ... ELSE set a safe value.", "Likely")
                            elif an.constant(b, x.b) == 0:
                                ctx.add("FLT-13", place(b, n, x.line), f"{show(x, wires)} divides by 0.", "Fix the constant.", "Sure", "Critical")
            seen = set()
            for a in [a for a in an.accesses if a.block is b and a.net is n]:
                for i, (k, v) in enumerate(a.ref.parts):
                    if k != "i":
                        continue
                    t = an.type_of(b, Ref(a.ref.scope, a.ref.name, a.ref.parts[:i]))
                    for d, ix in enumerate(v):
                        dims = t.dims if t is not None and t.kind == "array" else []
                        lo, hi = (an.constant(b, dims[d][0]), an.constant(b, dims[d][1])) if d < len(dims) else (None, None)
                        val = an.constant(b, ix)
                        if val is not None:
                            if lo is not None and hi is not None and not lo <= val <= hi:
                                ctx.add("FLT-15", a.where(), f"{ref_text(a.ref)}: the array only has {lo}..{hi}.", "Fix the index or the array size.")
                            continue
                        vs = [r for r in refs_in(ix) if not (r.scope == "L" and b.find_local(r.name)[0] == "constant")]
                        names = {path_of(r) for r in vs}
                        key = (path_of(Ref(a.ref.scope, a.ref.name, a.ref.parts[:i])), frozenset(names))
                        if not names or key in seen:
                            continue
                        safe = names & (looped | checked | limited(n))
                        kind = {simple_kind(an.type_of(b, r)) for r in vs}
                        if not safe and "String" not in kind:
                            seen.add(key)
                            ctx.add("FLT-14", a.where(), f"{ref_text(a.ref)}: nothing checks that {show(ix)} is inside the array.",
                                    "Check or LIMIT the index before using it.", "Likely" if b.find_local(vs[0].name)[0] != "input" else "Check", "Minor" if b.find_local(vs[0].name)[0] == "input" else None)
            for s, _ in walk_stmts(n.stmts):
                if isinstance(s, For):
                    lo, hi = an.constant(b, s.start), an.constant(b, s.stop)
                    for a in an.accesses:
                        if a.block is not b or a.net is not n or hi is None or not inside(s, a.stmt):
                            continue
                        for i, (k, v) in enumerate(a.ref.parts):
                            if k != "i" or len(v) != 1 or not isinstance(v[0], Ref) or v[0].name.lower() != s.var.name.lower() or v[0].parts:
                                continue
                            t = an.type_of(b, Ref(a.ref.scope, a.ref.name, a.ref.parts[:i]))
                            if t is None or t.kind != "array" or t.dims[0][1] is None:
                                continue
                            top, low = an.constant(b, t.dims[0][1]), an.constant(b, t.dims[0][0])
                            if (top is not None and hi > top or (low is not None and lo is not None and lo < low)) and (s.line, a.path) not in seen:
                                seen.add((s.line, a.path))
                                ctx.add("FLT-15", a.where(), f"The loop runs {show(s.start)} to {show(s.stop)} but {ref_text(Ref(a.ref.scope, a.ref.name, a.ref.parts[:i]))} only has {low}..{top}.",
                                        "End the loop at the array's constant.")
                    for t, _ in walk_stmts(s.body):
                        if isinstance(t, Assign) and path_of(t.target) == path_of(s.var):
                            ctx.add("FLT-25", place(b, n, t.line), f"{ref_text(s.var)} is changed inside its own FOR loop.", "Use EXIT, or a WHILE loop with its own counter.")
                if isinstance(s, (While, Repeat)):
                    ctx.add("FLT-24", place(b, n, s.line), f"{'WHILE' if isinstance(s, While) else 'UNTIL'} {show(s.cond)}", "Make sure it always ends: add a maximum number of rounds.", "Check")
                if isinstance(s, Jump) and s.kind == "GOTO":
                    ctx.add("FLT-27", place(b, n, s.line), f"Jump to {s.label}.", "Use IF or CASE.")
                if isinstance(s, CallS) and isinstance(s.call.target, str) and s.call.target.upper().startswith("POKE"):
                    area = next((a.value for a in s.call.args if (a.name or "").lower() in ("area", "area_dest")), None)
                    if isinstance(area, Lit) and area.value == 0x82:
                        ctx.add("FLT-28", place(b, n, s.line), f"{s.call.target} writes straight to the output image.",
                                "Make sure nothing else writes these outputs, call it last in the scan, and gate it with a mode or permission bit.", "Likely")
    group(ctx, "FLT-12", reals, "{n} exact compare{s} of REAL values.", "Compare with a small tolerance: ABS(a - b) < 0.01")


def change_test(x):
    """a <> last copy of a: finding out that a value changed. Exact compare is right there."""
    if x.op != "<>" or not isinstance(x.a, Ref) or not isinstance(x.b, Ref):
        return False
    a, b = path_of(x.a), path_of(x.b)
    return a.split(".")[-1] == b.split(".")[-1] or bool(re.search(r"last|old|prev", a + b))


def inside(loop, stmt):
    return any(s is stmt for s, _ in walk_stmts(loop.body))


def compared(net):
    """Paths that some IF or comparison in the network looks at."""
    wires, out = unwire(net), set()
    from .project import stmt_exprs
    for s, _ in walk_stmts(net.stmts):
        for e in stmt_exprs(s):
            for x in walk_expr(e):
                if isinstance(x, Bin) and x.op in ("=", "<>", "<", ">", "<=", ">="):
                    out |= {path_of(r) for r in refs_in(x, wires)}
                if isinstance(x, Case):
                    out |= {path_of(r) for r in refs_in(x.sel, wires)}
        if isinstance(s, Case):
            out |= {path_of(r) for r in refs_in(s.sel, wires)}
    return out


def limited(net):
    """Paths whose value comes from LIMIT/MIN/MAX/MOD, a constant, or from something that was checked."""
    out = set()
    safe = compared(net)
    for s, _ in walk_stmts(net.stmts):
        if isinstance(s, Assign):
            v = s.value
            if isinstance(v, Call) and isinstance(v.target, str) and v.target.upper() in ("LIMIT", "MIN", "MAX"):
                out.add(path_of(s.target))
            elif isinstance(v, Bin) and v.op == "MOD":
                out.add(path_of(s.target))
            elif {path_of(r) for r in refs_in(v)} & (safe | out):
                out.add(path_of(s.target))
    return out


@check
def c_temps(ctx):
    for b in ctx.code():
        temps = {m.name.lower(): m for m in b.sections.get("temp", [])}
        outs = {m.name.lower(): m for m in b.sections.get("output", []) + b.sections.get("return", [])} if b.kind == "FC" else {}
        if b.kind == "FB" and b.networks and all(n.lang == "SCL" for n in b.networks):
            mine, first = {m.name.lower(): m for m in b.sections.get("output", [])}, {}
            flow(ctx, b, [s for n in b.networks for s in n.stmts], set(), mine, first)
            if first:
                ctx.add("FLT-29", [f"{b.name} / line {line}: #{mine[k].name}" for k, line in first.items()], "Output used before this scan has written it.",
                        "Keep the value in a static (statFault) and copy it to the output at the end.")
        if not temps and not outs:
            continue
        if any(isinstance(s, Jump) and s.kind == "GOTO" for n in b.networks for s, _ in walk_stmts(n.stmts)):
            continue
        early = {}
        done = flow(ctx, b, [s for n in b.networks for s in n.stmts], set(), temps, early)
        for name, line in early.items():
            net = next((n for n in reversed(b.networks) if n.line <= line), b.networks[0])
            ctx.add("PRG-05", place(b, net, line), f"#{temps[name].name} is read before anything writes it.", "Set it at the top of the block.", "Likely")
        never = [m.name for k, m in outs.items() if k not in done and k not in written_somewhere(ctx, b)]
        some_ = [m.name for k, m in outs.items() if k not in done and k in written_somewhere(ctx, b)]
        if some_:
            ctx.add("FLT-16", b.name, f"{some(some_, 5)}: written only on some paths.", "Give every output a value at the top of the FC.", "Likely")
        if never:
            ctx.add("FLT-16", b.name, f"{some(never, 5)}: never written.", "Write it, or remove it from the interface.")


def written_somewhere(ctx, b):
    return {a.path.split(".")[0].split("[")[0] for a in ctx.an.accesses if a.block is b and a.scope == "L" and "W" in a.rw}


def flow(ctx, b, stmts, done, temps, early):
    """Names that are surely written after stmts. Reads of temps before that go into early."""
    def read(e):
        for r in refs_in(e):
            n = r.name.lower()
            if r.scope == "L" and n in temps and n not in done and n not in early:
                early[n] = r.line
        for x in walk_expr(e):
            if isinstance(x, Call):
                for a in x.args:
                    if a.op == "=>" and isinstance(a.value, Ref) and a.value.scope == "L":
                        early.pop(a.value.name.lower(), None) if a.value.name.lower() not in done else None
                        done.add(a.value.name.lower())

    def call(c):
        name, _ = ctx.an.callee(b, c.target)
        for a in c.args:
            if a.op == "=>" or a.value is None:
                continue
            if isinstance(a.value, Ref) and ctx.an.param(name, a.name) == "inout":
                if a.value.scope == "L":
                    done.add(a.value.name.lower())
                continue
            read(a.value)
        for a in c.args:
            if a.op == "=>" and isinstance(a.value, Ref) and a.value.scope == "L":
                done.add(a.value.name.lower())

    def value(e):
        if isinstance(e, Call):
            if e.target in ("R_EDGE", "F_EDGE"):
                return read(e.args[0].value)
            return call(e)
        if isinstance(e, Bin):
            value(e.a)
            value(e.b)
        elif isinstance(e, Un):
            value(e.a)
        elif e is not None:
            read(e)

    done = set(done)
    for s in stmts:
        if isinstance(s, Assign):
            value(s.value)
            for k, v in s.target.parts:
                if k == "i":
                    for x in v:
                        value(x)
            if s.target.scope == "L":
                done.add(s.target.name.lower())
        elif isinstance(s, CallS):
            value(s.en)
            call(s.call)
        elif isinstance(s, If):
            ends = []
            for c, body in s.branches:
                value(c)
                ends.append(flow(ctx, b, body, done, temps, early))
            if s.orelse is not None:
                ends.append(flow(ctx, b, s.orelse, done, temps, early))
                ends = [e for e in ends if e is not None]
                done = set.intersection(*ends) if ends else done
        elif isinstance(s, Case):
            value(s.sel)
            ends = [flow(ctx, b, body, done, temps, early) for _, body in s.branches]
            if s.orelse is not None:
                ends.append(flow(ctx, b, s.orelse, done, temps, early))
                done = set.intersection(*ends)
        elif isinstance(s, For):
            value(s.start)
            value(s.stop)
            value(s.step)
            done.add(s.var.name.lower())
            flow(ctx, b, s.body, done, temps, early)
            lo, hi = ctx.an.constant(b, s.start), ctx.an.constant(b, s.stop)
            if lo is not None and hi is not None and hi >= lo:
                done = flow(ctx, b, s.body, done, temps, early)
        elif isinstance(s, While):
            value(s.cond)
            flow(ctx, b, s.body, done, temps, early)
        elif isinstance(s, Repeat):
            done = flow(ctx, b, s.body, done, temps, early)
            value(s.cond)
        elif isinstance(s, Region):
            done = flow(ctx, b, s.body, done, temps, early)
        elif isinstance(s, Raw):
            done |= {r.name.lower() for r in s.refs if r.scope == "L"}
    return done


@check
def c_usage(ctx):
    an, plc = ctx.an, ctx.plc
    unread, unwritten = [], []
    for t in plc.tags.values():
        xs = an.find("G", t.name.lower())
        wr, rd = any("W" in x.rw for x in xs), any(x.rw != "W" for x in xs)
        hmi = ctx.hmi_touches(t.name.lower())
        if t.area in ("I", "E"):
            for x in xs:
                if "W" in x.rw:
                    ctx.add("FLT-26", x.where(), f'"{t.name}" ({t.address}) is an input but the program writes it.', "Use a separate bit for the simulated or forced value.", "Sure")
                    break
        elif rd and not wr and not hmi:
            unwritten.append(("PLC tags", t.name))
        elif wr and not rd and not hmi and t.area == "M":
            unread.append(("PLC tags", t.name))
    fully_known = not any(n.errors for b in ctx.code() for n in b.networks)
    for db in plc.ordered("DB"):
        for m in db.members:
            if not m.name:
                continue
            p = f"{db.name}.{m.name}".lower()
            xs = an.find("G", p)
            hmi = ctx.hmi_touches(p)
            wr, rd = any("W" in x.rw for x in xs), any("R" in x.rw or x.rw == "C" for x in xs)
            if rd and not wr and not hmi and m.init is None and not any(path_of(r).startswith(m.name.lower()) for r, _ in db.inits):
                unwritten.append((db.name, m.name))
            elif wr and not rd and not hmi:
                unread.append((db.name, m.name))
    if fully_known:
        group(ctx, "FLT-17", unwritten, "{n} signal{s} the program reads but nothing in the PLC or HMI export writes.", "Check each one: connect it, or give it a start value if it's a setting.", "Check")
        group(ctx, "FLT-18", unread, "{n} signal{s} the program writes but nothing reads.", "Remove them, or connect what should use them. Other PLCs, SCADA or alarms may read them.", "Check")
    spans = {}
    for t in plc.tags.values():
        r = bit_range(t)
        if r:
            spans.setdefault(r[0], []).append((r[1], r[2], t))
    for xs in spans.values():
        xs.sort(key=lambda x: (x[0], x[1]))
        for i, (lo, hi, t) in enumerate(xs):
            for lo2, hi2, u in xs[i + 1:i + 40]:
                if lo2 > hi:
                    break
                same = (lo, hi) == (lo2, hi2)
                ctx.add("FLT-19", "PLC tags", f'"{t.name}" ({t.address}) and "{u.name}" ({u.address}) {"are the same address" if same else "overlap"}.',
                        "Give one of them its own address. Overlapping a word with its own bits on purpose is OK if it's commented.", "Sure" if same else "Check", None if same else "Minor")
    live = an.reachable()
    if plc.ordered("OB") and fully_known:
        idle = [(b.kind + "s", b.name) for b in plc.ordered("FB", "FC") if b.name.lower() not in live]
        group(ctx, "FLT-20", idle, "{n} block{s} that no OB calls, directly or through other blocks.", "Call them or delete them.")
    for loop in an.cycles():
        names = [plc.block(x).name for x in loop]
        ctx.add("FLT-22", names, " -> ".join(names + names[:1]), "Break the loop. Move the shared part into its own block.")


def bit_range(t):
    m = re.match(r"%?([IEQAM])([XBWDL]?)(\d+)(?:\.(\d))?", t.address.upper())
    if not m:
        return None
    area, size, byte, bit = m.groups()
    start = int(byte) * 8 + int(bit or 0)
    n = 1 if bit else {"B": 8, "W": 16, "D": 32, "L": 64}.get(size, 8)
    return {"E": "I", "A": "Q"}.get(area, area), start, start + n - 1


def words(name):
    return [w.lower() for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", name)]


@check
def c_opposites(ctx):
    coils = {}
    for a in ctx.an.accesses:
        if a.rw == "W" and a.kind in ("coil", "=", "set") and ctx.an.kind_of(a.block, a.ref) == "Bool":
            leaf = a.path.split(".")[-1]
            if a.scope == "L" and a.block.find_local(a.ref.name)[0] != "output":
                continue
            coils.setdefault((a.scope, a.block.name if a.scope == "L" else "", a.path), []).append(a)
            _ = leaf
    done = set()
    for (scope, blk, path), xs in coils.items():
        if scope == "G" and not is_output(ctx, xs[0]):
            continue
        ws = words(xs[0].ref.parts[-1][1] if xs[0].ref.parts and xs[0].ref.parts[-1][0] == "m" else xs[0].ref.name)
        for one, two in OPPOSITE:
            if one not in ws:
                continue
            twin = [two if w == one else w for w in ws]
            for (s2, b2, p2), ys in coils.items():
                ref = ys[0].ref
                if (s2, b2) != (scope, blk) or words(ref.parts[-1][1] if ref.parts and ref.parts[-1][0] == "m" else ref.name) != twin:
                    continue
                if (path, p2) in done:
                    continue
                done.add((path, p2))
                if locks(ctx, xs, ys, path, p2) or locks(ctx, ys, xs, p2, path):
                    continue
                ctx.add("FLT-23", [xs[0].where(), ys[0].where()], f"{ref_text(xs[0].ref)} and {ref_text(ref)}: neither one's logic blocks the other.",
                        "Put the other output (NC) in series in both rungs, and add a changeover delay if a motor or valve needs it.", "Check" if any(x.net.lang == "SCL" for x in xs + ys) else "Likely")


def locks(ctx, xs, ys, mine, other):
    """True when every write of mine that can turn it on looks at the other output or shares an exclusive branch."""
    ons = [x for x in xs if not (isinstance(x.stmt, Assign) and isinstance(x.stmt.value, Lit) and x.stmt.value.value is False)]
    theirs = set()
    for y in ys:
        theirs |= logic_paths(ctx, y)
    for x in ons:
        near = logic_paths(ctx, x)
        if other in near or near & {t for t in theirs if t != mine and negated_in(ctx, x, t)} or all(exclusive(x.conds, y.conds) for y in ys):
            continue
        if isinstance(x.stmt, Assign) and state_test(ctx, x) & state_test(ctx, ys[0]):
            continue
        return False
    return bool(ons)


def logic_paths(ctx, a):
    wires = unwire(a.net)
    out = set()
    if isinstance(a.stmt, Assign):
        out |= {path_of(r) for r in refs_in(a.stmt.value, wires)}
    for c in a.conds:
        out |= {path_of(r) for r in refs_in(c[1] if c[0] == "case" else c[0], wires)}
    return out


def negated_in(ctx, a, path):
    wires = unwire(a.net)
    e = a.stmt.value if isinstance(a.stmt, Assign) else None

    def go(x):
        if isinstance(x, Ref) and x.scope == "W" and x.name in wires:
            return go(wires[x.name])
        if isinstance(x, Un) and x.op == "NOT":
            return path in {path_of(r) for r in refs_in(x.a, wires)}
        if isinstance(x, Bin):
            return go(x.a) or go(x.b)
        return False
    return go(e)


def state_test(ctx, a):
    """Variables the logic compares with a constant: #state = 10. Two outputs tied to different states exclude each other."""
    out = set()
    if isinstance(a.stmt, Assign):
        for x in walk_expr(a.stmt.value):
            if isinstance(x, Bin) and x.op == "=" and ctx.an.constant(a.block, x.b) is not None and isinstance(x.a, Ref):
                out.add(path_of(x.a))
    return out


# ======================= HMI checks =======================
@check
def c_hmi(ctx):
    an, plc = ctx.an, ctx.plc
    writes = {}
    for h in ctx.prj.hmis.values():
        lost, no_event, off, missing = [], [], [], []
        for p, t, hh in ctx.hmi_tags:
            if hh is h and not plc_has(ctx, p):
                lost.append((h.name, f"{t['Name']} -> {t['PlcTag']}"))
        group(ctx, "HMI-01", lost, "{n} HMI tag{s} without a matching PLC tag or DB member.", "Reconnect the tag, or delete it.", "Sure" if not plc.missing_tags_file else "Likely")
        writers, locked = 0, 0
        for sname, sc in h.screens.items():
            w, hgt = num(sc["props"].get("Width")), num(sc["props"].get("Height"))
            for it in sc["items"]:
                spot = f"{h.name} / {sname}"
                p = it["props"]
                if w and hgt and all(k in p for k in ("Left", "Top", "Width", "Height")):
                    if num(p["Left"]) + num(p["Width"]) > w or num(p["Top"]) + num(p["Height"]) > hgt or num(p["Left"]) < 0 or num(p["Top"]) < 0:
                        off.append((spot, it["name"]))
                used = re.findall(r"\bTag=([^|]+)", " | ".join(it["dyn"] + it["iface"]))
                script = " ".join(it["events"])
                calls = re.findall(r'(SetTagValue|SetBitInTag|ResetBitInTag|InvertBitInTag|IncreaseTag|DecreaseTag|SetBit|ResetBit|InvertBit)\w*\(\s*"([^"]+)"(?:\s*,\s*([^)]+))?', script)
                used += [c[1] for c in calls] + re.findall(r'Tags\(\s*"([^"]+)"', script)
                for u in {x.strip() for x in used}:
                    if h.tags and u.lower() not in h.tags and not u.startswith("@"):
                        missing.append((spot, f"{it['name']} -> {u}"))
                if it["type"] == "HmiButton" and not it["events"]:
                    no_event.append((spot, it["name"]))
                io = it["type"] == "HmiIOField" and any("PropertyName=ProcessValue" in d and "ReadOnly=True" not in d for d in it["dyn"])
                if calls or io:
                    writers += 1
                    locked += p.get("Authorization", "None") not in ("None", "")
                for fn, tag, val in calls:
                    if h.tags.get(tag.lower()):
                        writes.setdefault(hmi_path(h.tags[tag.lower()].get("PlcTag", "")), []).append((f"{spot} / {it['name']}", fn, val.strip()))
                if io:
                    for u in used:
                        t = h.tags.get(u.strip().lower())
                        if t:
                            writes.setdefault(hmi_path(t.get("PlcTag", "")), []).append((f"{spot} / {it['name']}", "field", ""))
        group(ctx, "HMI-02", missing, "{n} use{s} of a tag that isn't in the HMI tag list.", "Create the tag, or fix the name.")
        group(ctx, "HMI-04", no_event, "{n} button{s} with no event.", "Add the event, or remove the button.", "Likely")
        group(ctx, "HMI-05", off, "{n} item{s} partly or fully off the screen.", "Move or resize them.")
        if writers and not locked:
            ctx.add("HMI-07", h.name, f"{writers} item(s) change PLC values and none asks for a login.", "Decide which ones need Authorization (setpoints, manual mode, resets).", "Check")
    shown = {p: t["PlcTag"] for p, t, _ in ctx.hmi_tags}
    for path, ws in writes.items():
        xs = an.find("G", path)
        kind = simple_kind(an.type_of(plc.ordered()[0], to_ref(path))) if plc.ordered() else None
        sets = [w for w in ws if (w[1] in ("SetTagValue",) and w[2] in ("1", "true", "True")) or w[1].startswith("SetBit")]
        clears = [w for w in ws if (w[1] == "SetTagValue" and w[2] in ("0", "false", "False")) or w[1].startswith(("Reset", "Invert"))]
        if kind == "Bool" and sets and not clears and not any("W" in x.rw for x in xs):
            ctx.add("HMI-03", [w[0] for w in sets][:5], f"{shown.get(path, path)} is set by the HMI. Neither the PLC nor the HMI clears it.", "Clear it in the PLC once it's been handled.")
        if kind in ("Int", "Real") and any(w[1] == "field" for w in ws) and xs:
            ok = any(path in compared(x.net) or path in {path_of(r) for r in limit_args(x.net)} for x in xs)
            if not ok:
                ctx.add("HMI-06", [w[0] for w in ws][:5], f"The operator can type any value into {shown.get(path, path)}.", "LIMIT it in the PLC before using it.", "Check")


COMMAND = re.compile(r"ack|reset|start|stop|cmd|command|click|jog|clear|request|trigger", re.I)


@check
def c_hmi_commands(ctx):
    """Command bits that only the HMI can write. Buttons inside faceplates aren't in the export, so this is a question."""
    known = {tuple(f.where) for f in ctx.out if f.id == "HMI-03"}
    rows = []
    for p, t, h in ctx.hmi_tags:
        if t.get("DataType") != "Bool" or not COMMAND.search(p.split(".")[-1]) or known:
            continue
        xs = ctx.an.find("G", p)
        if xs and not any("W" in x.rw for x in xs):
            rows.append((h.name, t["PlcTag"]))
    group(ctx, "HMI-03", rows, "{n} command bit{s} the PLC reads but never clears. If the button only sets it, it stays on.",
          "Clear it in the PLC after use, or make sure the button resets it on release.", "Check")


def limit_args(net):
    from .project import stmt_exprs
    for s, _ in walk_stmts(net.stmts):
        for e in stmt_exprs(s):
            for x in walk_expr(e):
                if isinstance(x, Call) and isinstance(x.target, str) and x.target.upper() in ("LIMIT", "MIN", "MAX", "INRANGE"):
                    yield from refs_in(x)


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0


def to_ref(path):
    parts = path.split(".")
    root, ref = parts[0], None
    for k, p in enumerate(parts):
        m = re.match(r"([^\[]*)((?:\[[^\]]*\])*)", p)
        if k == 0:
            root = m.group(1)
            ref = Ref("G", root)
        else:
            ref.parts.append(("m", m.group(1)))
        for ix in re.findall(r"\[([^\]]*)\]", m.group(2)):
            ref.parts.append(("i", [Lit(int(x) if x.strip().lstrip("-").isdigit() else 0, "Int", x) for x in ix.split(",")]))
    return ref


def plc_has(ctx, path):
    root = re.split(r"[.\[]", path)[0]
    if root in ctx.plc.tags:
        return True
    db = ctx.plc.block(root)
    if db is None:
        return False
    if path == root:
        return True
    return ctx.an.type_of(db, to_ref(path)) is not None or first_unknown(ctx.an, db, to_ref(path)) is None


# ======================= company guidelines =======================
@check
def c_names(ctx):
    plc, want = ctx.plc, ctx.rules.set
    if not want:
        return
    rows = {k: [] for k in CHECKS if k[:3] in ("TAG", "BLK")}
    asked = {}
    tag_style, const_style, block_style = want.get("TAG-01"), want.get("TAG-07"), want.get("BLK-01")
    prefix, inst_prefix, block_prefix = want.get("TAG-06") or {}, want.get("BLK-02") or {}, want.get("BLK-04") or {}
    example = {}

    def style(id_, st, where, n, rest=None):
        """rest = the part after a prefix. Its first letter is free, because the prefix took its place."""
        r = n if rest is None else rest
        if st is None or st.match(r) or (rest is not None and st.match(r[:1].swapcase() + r[1:])):
            return
        if st.asks(r):
            asked.setdefault(id_, []).append(n)
            return
        rows[id_].append((where, n))
        example.setdefault(id_, next((f"`{n}` becomes `{n[:len(n) - len(r)]}{e}`" for e in [st.example(r)] if e), ""))

    def name_ok(where, n, member=False, rest=None):
        if "TAG-02" in want and re.search(r"[^\w\-~./]|[^\x00-\x7f]", n):
            rows["TAG-02"].append((where, n))
        elif not (member and CAPS.match(n) and len(n) <= 3):
            style("TAG-01", tag_style, where, n, rest)

    def long(where, n):
        if len(n) > want.get("TAG-10", 999):
            rows["TAG-10"].append((where, f"{n} ({len(n)})"))

    def vague(where, n):
        if VAGUE.match(n):
            rows["TAG-03"].append((where, n))

    def cut(n, pre):
        """What's left after the prefix, or None when it isn't there. 'stat' needs statSpeed, not 'station'."""
        if not n.startswith(pre) or len(n) == len(pre):
            return None
        rest = n[len(pre):]
        return rest if not pre[-1].isalpha() or not rest[0].islower() else None

    for t in plc.tags.values():
        name_ok("PLC tags", t.name)
        vague("PLC tags", t.name)
        long("PLC tags", t.name)
    for u in plc.types.values():
        if "TAG-08" in want and cut(u.name, want["TAG-08"]) is None:
            rows["TAG-08"].append(("Data types", u.name))
        long("Data types", u.name)
        for m in u.members:
            name_ok(u.name, m.name, True)
            long(u.name, m.name)
            plural(rows, u.name, m)
    for b in plc.ordered():
        long("Blocks", b.name)
        pre = inst_prefix.get("single") if b.kind == "IDB" else block_prefix.get(b.kind)
        id_, where = ("BLK-02", "Instance DBs") if b.kind == "IDB" else ("BLK-04", "Blocks")
        rest = cut(b.name, pre) if pre else None
        if pre and rest is None:
            rows[id_].append((where, b.name))
        if b.kind != "IDB" or not pre:
            style("BLK-01", block_style, "Blocks", b.name, rest)
        for m in b.members:
            if m.name:
                name_ok(b.name, m.name, True)
                long(b.name, m.name)
                plural(rows, b.name, m)
        for sec, m in b.locals():
            n = m.name
            if sec == "return":
                continue
            long(b.name, n)
            inst = sec == "static" and (m.type.kind == "named" and plc.block(m.type.name) or is_instance_type(m.type))
            pre = inst_prefix.get("multi") if inst else prefix.get(sec)
            if sec == "constant":
                style("TAG-07", const_style, b.name, n)
                continue
            if pre:
                rest = cut(n, pre)
                if rest is None:
                    rows["BLK-02" if inst else "TAG-06"].append((b.name, n))
                else:
                    name_ok(b.name, n, rest=rest)
            else:
                name_ok(b.name, n)
            if sec in ("input", "output", "inout"):
                vague(b.name, n)
                if b.kind in ("FB", "FC") and re.search(r"\d{3,}", n):
                    rows["TAG-05"].append((b.name, n))
            plural(rows, b.name, m)

    def esc(x):          # a pattern can hold braces, and group() formats this text
        return str(x).replace("{", "{{").replace("}", "}}")

    def give(names):
        return ", ".join(f"{k} `{v}`" for k, v in names.items()) if isinstance(names, dict) else ""
    texts = {"TAG-01": (f"{{n}} name{{s}} not in {esc(tag_style)}.", "Rename" + (": " + example["TAG-01"] if example.get("TAG-01") else "") + ". Do it before the block goes into a library."),
             "TAG-02": ("{n} name{s} with spaces or special characters.", "Use letters A-Z and digits only."),
             "TAG-03": ("{n} unclear name{s}.", "Name the medium, the measurement and the place, e.g. gas, pressure, outlet."),
             "TAG-05": ("{n} parameter{s} with an instrument number in the name.", "Drop the number so the block fits any instrument."),
             "TAG-06": ("{n} variable{s} without the prefix.", f"Prefixes: {give(prefix)}."),
             "TAG-07": (f"{{n}} constant{{s}} not in {esc(const_style)}.", "Rename" + (": " + example["TAG-07"] if example.get("TAG-07") else "") + "."),
             "TAG-08": (f"{{n}} data type{{s}} not starting with `{esc(want.get('TAG-08'))}`.", "Rename."),
             "TAG-09": ("{n} array{s} with a singular name.", "Use the plural: `channels`, `racks`."),
             "TAG-10": (f"{{n}} name{{s}} longer than {want.get('TAG-10')} characters.", "Shorten."),
             "BLK-01": (f"{{n}} block{{s}} not in {esc(block_style)}.", "Rename" + (": " + example["BLK-01"] if example.get("BLK-01") else "") + "."),
             "BLK-02": ("{n} instance{s} without the prefix.", f"Prefixes: {give(inst_prefix)}."),
             "BLK-04": ("{n} block{s} without the prefix.", f"Prefixes: {give(block_prefix)}.")}
    for k, (what, fix) in texts.items():
        if k in want:
            group(ctx, k, rows[k], what, fix)
    for k, names in asked.items():
        names = list(dict.fromkeys(names))
        ctx.questions.append(f"{len(names)} name{'' if len(names) == 1 else 's'} ({some(names, 4)}) match a style that {ctx.rules.ids(k)} leaves open. Keep them, or change them to {want[k]}?")


def plural(rows, where, m):
    if m.type.kind == "array" and m.name and not re.search(r"(s|data|list|buffer|table|array|queue|history)\d*\Z", m.name, re.I):
        rows["TAG-09"].append((where, m.name))


@check
def c_structure(ctx):
    an, plc = ctx.an, ctx.plc
    glob, single, static, inst_w, struct, bounds, nonopt, any_, byval, many = ([] for _ in range(10))
    for a in an.accesses:
        b, root = a.block, a.path.split(".")[0].split("[")[0]
        if a.scope == "A" or (a.scope == "G" and root in plc.tags) or (a.scope == "G" and plc.block(root) and plc.block(root).kind in ("DB", "IDB")):
            if b.kind in ("FB", "FC") and a.kind != "call":
                glob.append((b.name, a.ref.name))
        if a.scope == "G" and plc.block(root) and plc.block(root).kind == "IDB" and a.kind != "call" and "." in a.path:
            fb = plc.block(plc.block(root).instance_of)
            if fb:
                sec, m = fb.find_local(a.path.split(".")[1].split("[")[0])
                if sec == "static":
                    static.append((a.where(), ref_text(a.ref)))
                elif "W" in a.rw and sec in ("input", "output", "inout"):
                    inst_w.append((a.where(), ref_text(a.ref)))
    for c in an.calls:
        if c.target is not None and c.caller.kind == "FB" and c.target.scope == "G" and c.callee_type not in ("FC", "?", "OB"):
            single.append((c.caller.name, c.target.name))
    for b in list(plc.types.values()) + plc.ordered():
        for m, sec in [(m, "") for m in b.members] + [(m, sec) for sec, m in b.locals()]:
            t = m.type
            if t.kind == "struct" or (t.kind == "array" and t.elem.kind == "struct"):
                struct.append((b.name, m.name))
            if t.kind == "array":
                for lo, hi in t.dims:
                    if lo is None:
                        continue
                    if an.constant(b, lo) not in (0, None):
                        bounds.append((b.name, f"{m.name}[{show(lo)}..{show(hi)}]"))
                    elif isinstance(hi, Lit) and hi.value > 1:
                        bounds.append((b.name, f"{m.name}[{show(lo)}..{show(hi)}]"))
            if t.name.upper() == "ANY":
                any_.append((b.name, m.name))
            if sec in ("input", "output") and b.kind in ("FB", "FC") and t.kind in ("struct", "named", "array") and not is_instance_type(t):
                byval.append((b.name, m.name))
        params = [m for sec, m in b.locals() if sec in ("input", "output", "inout")]
        if len(params) > ctx.rules.set.get("PRG-14", 10):
            many.append((b.name, f"{len(params)} parameters"))
        opt = b.attrs.get("s7_optimized", b.attrs.get("s7_optimized_access", "TRUE")).upper()
        if opt == "FALSE":
            nonopt.append(("Blocks", b.name))
    group(ctx, "PRG-01", single, "{n} instance DB{s} called from inside an FB.", "Declare it as a multi-instance in the FB's Static section, or pass it in.")
    group(ctx, "PRG-02", glob, "{n} global tag{s} or DB{s} used directly inside an FC or FB.", "Pass the data in through the interface (a UDT as in/out keeps it short).")
    group(ctx, "PRG-03", struct, "{n} STRUCT{s} declared on the spot.", "Make it a PLC data type.")
    group(ctx, "PRG-04", static, "{n} use{s} of another FB's static data.", "Add an output to the FB and read that.")
    group(ctx, "PRG-11", inst_w, "{n} write{s} into an instance DB from outside.", "Pass the value in the call.")
    group(ctx, "PRG-06", bounds, "{n} array{s} with a typed-in size or not starting at 0.", "Use 0..CONSTANT, and use the same constant in the loops.")
    group(ctx, "PRG-07", nonopt, "{n} non-optimized block{s}.", "Turn on optimized access, unless it's comm data that needs a fixed layout.")
    group(ctx, "PRG-08", any_, "{n} ANY parameter{s}.", "Use Variant, or Array[*].")
    group(ctx, "PRG-12", byval, "{n} structure{s} or array{s} passed as input/output.", "Make it an in/out, so it isn't copied on every call.")
    group(ctx, "PRG-14", many, "Long interface.", "Group the parameters in a UDT and pass it as in/out.")
    mem = [("PLC tags", f"{t.name} ({t.address})") for t in plc.tags.values() if t.area == "M" and not re.match(r"System_Byte|FirstScan|DiagStatusUpdate|AlwaysTRUE|AlwaysFALSE|Clock_", t.name)]
    clock = [(a.block.name, a.ref.name) for a in an.accesses if a.scope == "G" and a.path.startswith("clock_")]
    direct = [(a.block.name, a.ref.name) for a in an.accesses if a.scope == "A" and a.ref.name.lstrip("%")[:1].upper() == "M"]
    group(ctx, "PRG-13", mem + clock + direct, "{n} memory or clock bit{s}.", "Move them to a global DB. Use an IEC timer for blinking and ticks.")
    keep = []
    for a in an.accesses:
        if a.block.kind == "FC" and a.scope == "G" and a.kind in ("edge", "set", "sr"):
            keep.append((a.block.name, ref_text(a.ref)))
    group(ctx, "PRG-10", keep, "{n} latch or edge memory bit{s} kept outside the FC.", "Make it an FB with its own static data.", "Likely")


@check
def c_comments(ctx):
    rows, quiet = [], []
    for b in ctx.code():
        from_lad = [n for n in b.networks if n.lang != "SCL"]
        bare = [n.no for n in b.networks if n.stmts and not n.title and not n.comment]
        if from_lad and len(b.networks) > 0:
            bare = [k for k in bare if not any(n.no == k and n.lang == "SCL" for n in b.networks)]
            if bare:
                rows.append((b.name, "network " + ", ".join(map(str, bare[:12]))))
        elif b.networks and not b.note_lines:
            quiet.append((b.name, "no comments at all"))
    if rows:
        group(ctx, "PRG-09", rows, "Networks with no title and no comment.", "Give every network a title that says what it does for the process.")
    if quiet:
        group(ctx, "PRG-09", quiet, "SCL blocks without a single comment.", "Say what each part does for the process.")


@check
def c_numbers(ctx):
    rows = []
    for b in ctx.code():
        seen = {}
        for n in b.networks:
            for s, _ in walk_stmts(n.stmts):
                if isinstance(s, Case) and any(isinstance(x, Lit) and x.type == "Int" for ls, _ in s.branches for x in ls):
                    rows.append((b.name, f"CASE {show(s.sel)} with numbers"))
                if isinstance(s, For) and isinstance(s.stop, Lit) and s.stop.value not in (0, 1):
                    rows.append((b.name, f"FOR ... TO {show(s.stop)}"))
                from .project import stmt_exprs
                for e in stmt_exprs(s):
                    for x in walk_expr(e):
                        if isinstance(x, Bin) and x.op in ("=", "<>", "<", ">", "<=", ">=", "*", "/"):
                            for y in (x.a, x.b):
                                if isinstance(y, Lit) and y.type in ("Int", "Real") and y.value not in (0, 1, -1, 2, 100, 0.0, 1.0, 100.0, -1.0):
                                    seen.setdefault(y.text or str(y.value), 0)
                                    seen[y.text or str(y.value)] += 1
        for v, k in seen.items():
            if k > 1:
                rows.append((b.name, f"{v} ({k}x)"))
    group(ctx, "PRG-15", rows, "Numbers typed into the code for states, limits or loop ends.", "Declare constants: STATE_IDLE, MAX_CHANNELS, RAW_HIGH.")


@check
def c_versions(ctx):
    bad = [("Blocks", f"{b.name} ({v})") for b in ctx.plc.ordered("FB", "FC") + list(ctx.plc.types.values())
           for v in [b.attrs.get("s7_version") or b.attrs.get("scl_version")] if v and not re.fullmatch(r"V?\d+\.\d+(\.\d+)?", v)]
    group(ctx, "LIB-03", bad, "{n} version number{s} in another format.", "Use V1.0.0 style numbers.")
    dev = [b.name for b in ctx.plc.ordered("FB", "FC") if (b.attrs.get("s7_version") or b.attrs.get("scl_version") or "0.1").lstrip("V").startswith("0.")]
    if dev and ctx.rules.on("LIB-03"):
        ctx.notes.append(f"{len(dev)} of {len(ctx.plc.ordered('FB', 'FC'))} FBs/FCs are below version 1.0.")


@check
def c_security(ctx):
    """CPU settings from TiaExport 0.3+. Names as TIA V21 gives them for a CPU 1512C-1 PN."""
    text = ctx.prj.extra.get(f"settings/{ctx.plc.name}_cpu.txt")
    if text is None:
        return
    have = {}
    for line in text.splitlines():
        c = [x.strip() for x in line.split(" | ", 2)]
        if len(c) == 3 and c[0] == ctx.plc.name:
            have.setdefault(c[1], c[2])
    where = f"{ctx.plc.name} CPU settings"
    level = have.get("PlcProtectionAccessLevel", "")
    if level == "FullAccess" or "no protection" in level:
        ctx.add("SEC-02", where, "Access level is full access without a password.", "Set passwords and the access level before the project goes to a machine. Fine for a test project.", "Sure" if level == "FullAccess" else "Likely")
    if have.get("ProtectionEnablePutGetCommunication") == "True":
        ctx.add("SEC-03", where, "PUT/GET communication from remote partners is permitted.", "Turn it off unless a partner really needs it.")
    if have.get("ProtectionSummarizeSecurityEventsOnHighLoad") == "False":
        ctx.add("SEC-05", where, "'Summarize security events in case of high message volume' is off.", "Turn it on in the CPU's protection settings.")
    if have.get("WebserverActivate") == "True":
        ctx.add("SEC-06", where, "The web server is activated.", "Turn it off if nobody uses it. Otherwise allow HTTPS only.")


# Codes read from TIA V21 (skills/openness-ref/reference.md)
RANGES = {"11": "+/-10 V", "52": "0..10 V", "10": "1..5 V", "15": "0..20 mA", "16": "4..20 mA"}


def analog_inputs(prj):
    """[(station, module, slot, {channel: range text})] from settings/channels.txt."""
    out = {}
    for line in prj.extra.get("settings/channels.txt", "").splitlines():
        c = [x.strip() for x in line.split(" | ")]
        if len(c) > 5 and c[3] == "Analog" and c[4] == "Input":
            code = next((x.split("=", 1)[1] for x in c[6:] if x.startswith("OperatingRange=")), "?")
            out.setdefault((c[0], c[1], c[2]), {})[int(c[5]) if c[5].isdigit() else c[5]] = RANGES.get(code, f"code {code}")
    return [k + (v,) for k, v in out.items()]


SAFETY = re.compile(r"e[-_ ]?stop|emerg|safety|guard|light ?curtain|two ?hand|gate ?(switch|lock)|lock ?out|interlock|sto\b", re.I)


def safety_signals(plc):
    out = [t.name for t in plc.tags.values() if SAFETY.search(t.name)]
    for b in plc.ordered():
        if b.attrs.get("s7_safety", "").upper() == "TRUE" or b.lang.upper().startswith("F_"):
            out.append(b.name + " (safety block)")
        out += [f"{b.name}.{m.name}" for _, m in b.locals() if SAFETY.search(m.name)]
        out += [f"{b.name}.{m.name}" for m in b.members if m.name and SAFETY.search(m.name)]
    return list(dict.fromkeys(out))


def run(prj, partial=False, only=None, rules=None):
    """All checks on all PLCs. Returns (findings, questions, notes). rules = the company's Guidelines. Without them only the faults are checked."""
    out, questions, notes = [], [], []
    for plc in prj.plcs.values():
        ctx = Ctx(prj, plc, partial, rules)
        for fn in RUN:
            fn(ctx)
        seen = set()
        for f in ctx.out:
            if is_company(f.id) and not ctx.rules.on(f.id):
                continue
            if ctx.rules.on(f.id):
                f.rule = ctx.rules.ids(f.id)
                if is_company(f.id) or f.id.startswith("SEC"):       # a fault stays as serious as it is
                    f.severity = ctx.rules.severity(f.id)
            key = (f.id, tuple(f.where), f.what)
            if key not in seen and (only is None or any(f.id.startswith(o) for o in only)):
                seen.add(key)
                out.append(f)
        questions += ctx.questions
        notes += ctx.notes
    out.sort(key=lambda f: (SEVERITIES.index(f.severity), f.id, f.where))
    return out, questions, notes
