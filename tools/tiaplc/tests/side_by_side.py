"""Runs a program in sim.py and in the JavaScript of the simulator page, and compares all memory after every scan.

python side_by_side.py 0 500     random programs number 0 to 499: every type, operator, conversion and statement
"""
import json
import math
import os
import random
import re
import subprocess
import sys
import tempfile
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tiaplc import play, sim  # noqa: E402
from tiaplc.analysis import Analysis  # noqa: E402
from tiaplc.ast import Type  # noqa: E402
from tiaplc.project import load_files  # noqa: E402


def number(v):
    return 1 if v is True else 0 if v is False else v


def leaves(L, at, slot):
    """(layout, place, slot) of every single value."""
    if L.kind == "o":
        o = slot.get()
        return [x for m, off, sub, _, _ in L.members if m.lower() in o for x in leaves(sub, at + off, sim.Slot(o, m.lower(), o.types.get(m.lower())))]
    if L.kind == "a":
        a = slot.get()
        out = [x for i in range(len(a.items)) for x in leaves(L.elem, at + i * L.elem.size, sim.Slot(a, i, None))]
        for x in out:
            if x[2].type is None:
                x[2].type = Type("simple", x[0].name)
        return out
    return [] if L.kind == "y" else [(L, at, slot)]


def new_value(rnd, L, slot):
    n = L.name.upper()
    if L.kind == "b":
        return not slot.get()
    if L.kind == "t":
        return rnd.choice([0, 100, 1000, 5000])
    if L.kind == "s":
        return rnd.choice(["", "a", "hello", "x y z", "12", "-3.5"])
    if L.kind in "rl":
        return rnd.choice([0.0, 1.0, -1.0, 100.0, rnd.uniform(-1000, 1000), 0.5, 2.5])
    lo, hi = sim.INT_RANGE.get(n, (0, 1000))
    if hi > 2 ** 40:
        lo, hi = 0, 1000
    return rnd.choice([0, 1, 2, 3, -1 if lo < 0 else 2, lo, hi, min(27648, hi), rnd.randint(lo, hi), rnd.randint(0, min(hi, 20))])


DRIVER = """
const fs = require('fs'), D = %s, steps = %s, p = makePlc(D), out = [], texts = new Set(D.texts);
let err = null;
for (let s = 0; s < steps.length; s++) {
  const [dt, sets] = steps[s];
  for (const [a, v] of sets) typeof v === 'string' ? p.S[a] = v : p.F[a] = v;
  try {
    if (process.argv[2] === 'traced') { const w = p.watched(dt, -1); if (w.error) throw w.error; } else (p.unit || p.run)(dt);
  } catch (e) { if (!(e instanceof p.Stop)) throw e; err = [s, e.message, e.line]; break; }
  out.push(Array.from(p.F, (v, k) => texts.has(k) ? p.S[k] : isFinite(v) ? v : String(v)));
}
fs.writeFileSync(process.argv[3], JSON.stringify([out, err]));
"""


def compare(prj, plc, unit=None, scans=400, seed=1, dts=(100,)):
    """None when both did the same, else what's different."""
    prog = play.Program(prj, plc, unit=unit, strict=True)
    js, data = play.engine(prog)
    u = sim.Unit(plc, Analysis(plc), unit)
    rnd = random.Random(seed)
    slots, where = [], []                    # what can be set, and what's compared
    if unit:
        c, base, refs = prog.unit
        for m in u.block.sections.get("input", []):
            slots += leaves(prog.of(m.type, u.block), (base if u.block.kind == "FB" else c.base) + c.data.by[m.name.lower()][0], sim.Slot(u.data, m.name.lower(), m.type))
        k = 0
        for m in u.block.sections.get("inout", []):
            L = prog.of(m.type, u.block)
            slots += leaves(L, refs[k], u.refs[m.name.lower()])
            k += 3 if L.kind == "a" and L.lo is None else 1
    else:
        for t in plc.tags.values():
            if t.area in "IE":
                _, _, b, L = prog.roots[t.name.lower()]
                slots.append((L, b, sim.Slot(u.sim.tags, t.name.lower(), u.sim.tags.types[t.name.lower()])))
    for key, (kind, name, b, L) in prog.roots.items():
        if kind == "tag":
            where.append((name, b, L, lambda k=key: u.sim.tags[k]))
        elif kind == "abs":
            where.append((name, b, L, lambda n=name: u.sim.absolute.get(n, 0)))
        elif name.startswith("inout "):
            where.append((name, b, L, lambda n=name[6:].lower(): u.store[n]))
        elif unit and u.block.kind == "FB" and name == u.block.name:
            where.append((name, b, L, lambda: u.data))
        else:
            where.append((name, b, L, lambda k=key: u.sim.dbs[k]))
    if unit and u.block.kind != "FB":
        where.append((unit, prog.unit[0].base, prog.unit[0].data, lambda: u.data))
    steps, expect, err = [], [], None
    for s in range(scans):
        sets = []
        for L, at, slot in slots:
            if rnd.random() < (0.15 if L.kind == "b" else 0.1):
                slot.set(new_value(rnd, L, slot))
                sets.append([at, number(slot.get())])
        dt = rnd.choice(dts)
        steps.append([dt, sets])
        try:
            u.scan(dt)
        except sim.SimError as e:
            err = (s, str(e))
            break
        expect.append({b + k: number(x) for _, b, L, get in where for k, x in play.flat(L, get())})
    names = {}

    def walk(L, at, n):
        if L.kind == "o":
            for m, off, sub, _, _ in L.members:
                walk(sub, at + off, n + "." + m)
        elif L.kind == "a":
            for i in range(L.n or 0):
                walk(L.elem, at + i * L.elem.size, f"{n}[{L.lo + i}]")
        elif L.kind == "y":
            names.update({at + i: n + "." + m for i, m in enumerate(play.SYS)})
        else:
            names[at] = n
    for name, b, L, _ in where:
        walk(L, b, name)
    with tempfile.TemporaryDirectory() as d:
        path, res = os.path.join(d, "x.js"), os.path.join(d, "out")
        with open(path, "w", encoding="utf-8") as f:
            f.write(js + DRIVER % (json.dumps(data), json.dumps(steps)))
        for mode in ("fast", "traced"):
            r = subprocess.run(["node", path, mode, res], capture_output=True, text=True)
            if r.returncode:
                return "node: " + r.stderr[-1500:]
            with open(res, encoding="utf-8") as f:
                out, stopped = json.load(f)
            for s, (a, snap) in enumerate(zip(out, expect)):
                for k, v in snap.items():
                    if not same(v, a[k]):
                        return f"{mode}, scan {s}, {names.get(k, k)}: python {v!r}, page {a[k]!r}, inputs {steps[s][1]}"
            if (err is None) != (stopped is None) or err and err[0] != stopped[0]:
                return f"{mode}: python stopped {err}, page stopped {stopped}"
    return None


def same(v, x):
    if isinstance(x, str) and isinstance(v, (int, float)):
        x = {"Infinity": math.inf, "-Infinity": -math.inf, "NaN": math.nan}.get(x, 0 if x == "" else x)
    if v == "" and x == 0 or x == v:
        return True
    return isinstance(v, float) and isinstance(x, (int, float)) and (math.isnan(v) and math.isnan(x) or v == float(x) or abs(v - x) <= 1e-12 * abs(v))


# ======================= random programs =======================

# SIN and the like aren't in here: Python and the browser can differ in the last digit, and a loop makes that bigger
# What an expression of each kind can be: single values, and patterns with smaller expressions in them.
# b Bool, i whole number, n Int, f Real, s text, w bit pattern, c number between -32768 and 32767 that's safe to multiply
VALUES = {
    "b": ["#ib1", "#ib2", "#sb1", "#sb2", "#iu.f", "#sa[1].f", "TRUE", "FALSE", "#t1.Q", '"gBool"', "#iw.%X3", "#ii.%X15", '"dbA".flag'],
    "i": ["0", "1", "2", "3", "7", "-1", "-5", "100", "255", "32767", "-32768", "16#FF", "2#1011", "INT#12", "#ii", "#iu.n", "#sa[0].n", "#sn", "#sd", "#iw", "#ib8", "#isi", "#iud", "#idw",
          "#sm[1,2]", '"gInt"', '"dbA".n', "#c1.CV", "#iw.%B1", "#C10"],
    "c": ["#ii", "#sn", "#isi", '"gInt"', "#sm[1,2]", "7", "#ib8"],
    "f": ["#ir", "#iu.r", "#sr", "#sl", "0.5", "2.5", "-1.25", "100.0", '"dbA".x', "1.0e3"],
    "s": ["#is", "#ss", "'abc'", "''", "'x'", '"dbA".t'],
    "w": ["#iw", "#idw", "#ib8", "16#0F0F", "#iud"],
}
PATTERNS = {
    "b": ["({b} AND {b})", "({b} OR {b})", "({b} XOR {b})", "NOT {b}", "({i} = {i})", "({i} <> {i})", "({i} < {i})", "({i} >= {i})", "({f} > {f})", "({f} <= {f})", "({s} = {s})", "({s} <> {s})",
          "INT_TO_BOOL({i})", '"fcBool"(a := {n}, b := {b})'],
    "i": ["({i} + {i})", "({i} - {i})", "({c} * {c})", "({i} / 3)", "({i} / -7)", "({i} MOD 10)", "({i} MOD #C10)", "REAL_TO_DINT({f})", "ROUND({f})", "TRUNC({f})", "ABS({i})", "NEG({i})",
          "MIN({i}, {i})", "MAX({i}, {i})", "LIMIT(MN := 0, IN := {i}, MX := 100)", "LIMIT(MN := -10, IN := {i}, MX := 30000)", "SEL(G := {b}, IN0 := {i}, IN1 := {i})", "{T}_TO_{T}({i})", "{T}_TO_{T}({i})",
          '"fcInt"(a := {n}, k := {n})', "({w} AND {w})", "({w} OR {w})", "({w} XOR {w})", "LEN({s})", "#sar[LIMIT(MN := 1, IN := {i}, MX := 5)]", "NOT #iw", "NOT #ib8", "SHL(IN := #iw, N := 4)",
          "SHR(IN := #idw, N := 8)"],
    "n": ["DINT_TO_INT({i})"],
    "c": ["#ii"],
    "f": ["({f} + {f})", "({f} - {f})", "({f} * {f})", "({f} / 4.0)", "({f} / -0.5)", "INT_TO_REAL({i})", "DINT_TO_REAL({i})", "SQRT(ABS({f}))", "SQR({f})",
          "SCALE_X(MIN := 0.0, VALUE := NORM_X(MIN := 0, VALUE := {i}, MAX := 27648), MAX := 100.0)", "SEL(G := {b}, IN0 := {f}, IN1 := {f})"],
    "s": ["CONCAT(IN1 := {s}, IN2 := {s})", "LEFT(IN := {s}, L := 3)", "RIGHT(IN := {s}, L := 1)", "MID(IN := {s}, L := 2, P := 2)", "INT_TO_STRING({n})", "DINT_TO_STRING({i})", "REAL_TO_STRING({f})"],
    "w": ["#iw"],
}
TARGETS = {
    "b": ["#ob1", "#ob2", "#sb1", "#sb2", "#su.f", "#sa[1].f", "#sa[2].f", '"gBool"', "#sw.%X2", "#sn.%X15", '"dbA".flag', "#ou.f"],
    "i": ["#osi", "#ousi", "#oi", "#sn", "#sa[0].n", "#sm[1,2]", "#sar[3]", '"dbA".n', '"gInt"', "#su.n", "#oui", "#od", "#sd", "#oud", "#ob8", "#ow", "#sw", "#odw"],
    "f": ["#or1", "#sr", "#ol", "#sl", "#sa[1].r", '"dbA".x'],
    "s": ["#os", "#ss", '"dbA".t'],
}
# Statements. {S} is a list of statements, {L} one inside a loop, {t} one simple statement
STATEMENTS = ["IF {b} THEN {S} ELSIF {b} THEN {S} ELSE {S} END_IF;", "CASE {i} OF 0: {t} 1, 3: {t} 4..20: {S} #C10: {t} ELSE {t} END_CASE;",
              "FOR #ti := 1 TO 5 DO #sar2[#ti] := #ti * 2; {L} END_FOR;", "FOR #tj := 5 TO 1 BY -1 DO #sar[#tj] := #sn; {L} END_FOR;", "FOR #ti := 1 TO 5 BY 2 DO {L} END_FOR;"]
SIMPLE = ["#t1(IN := {b}, PT := T#300ms);", "#t1(IN := {b}, PT := #it);", "#t2.TOF(IN := {b}, PT := T#300ms, Q => #ob1);", "#t3.TP(IN := {b}, PT := #it, Q => #sb2);", "#t4.TONR(R := #ib2, IN := {b}, PT := T#1s);",
          "#c1.CTU(CU := {b}, R := {b}, PV := 3, Q => #ob2);", "#c2.CTUD(CU := {b}, CD := {b}, R := FALSE, LD := FALSE, PV := 5, CV => #oi);", "#c3.CTD(CD := {b}, LD := #ib2, PV := 4);",
          "#e1(CLK := {b}); #sb1 := #e1.Q;", "#su := #sa[1];", "#sa[2] := #iu;", "#ou := #su;", '"dbA".u := #su;', "#sar2 := #sar;", '"fcOut"(a := {n}, u := #su, arr := #sar, x => #oi, y => #sb1, cnt := #sn);',
          "#m[LIMIT(MN := 0, IN := #ii, MX := 1)](go := {b}, n := {n}, tot := #sd, res => #or1);", "#m[1](go := {b}, n := {n}, tot := #sd, res => #or1);", "IF {b} AND #ii = 77 THEN RETURN; END_IF;",
          "#sn += 1;", "#sn -= 2;", "#od := UPPER_BOUND(ARR := #sar, DIM := 1);", "#ot := #it + T#1s;", "#ot := #t1.ET;", "#sar[LIMIT(MN := 1, IN := {i}, MX := 5)] := \"fcInt\"(a := {n});"]
RARE = ["#sar[#ii] := 1;", "#sd := {i} / #ii;"]          # these stop the PLC now and then
TYPES = ["SINT", "USINT", "INT", "UINT", "DINT", "UDINT", "BYTE", "WORD", "DWORD"]


class Maker:
    def __init__(self, seed):
        self.r = random.Random(seed)

    def fill(self, pattern, depth):
        return re.sub(r"\{(\w)\}", lambda m: self.make(m.group(1), depth), pattern)

    def make(self, kind, depth):
        r = self.r
        if kind == "T":
            return r.choice(TYPES)
        if kind == "t":
            return self.simple()
        if kind in "SL":
            return " ".join([self.statement(depth - 1) for _ in range(r.randint(1, 2))] + (["IF " + self.make("b", 1) + " THEN " + r.choice(["CONTINUE", "EXIT"]) + "; END_IF;"] if kind == "L" and r.random() < .3 else []))
        if kind != "n" and depth <= 0:
            return r.choice(VALUES[kind])
        return self.fill(r.choice(PATTERNS[kind]), depth - 1)

    def simple(self):
        r = self.r
        if r.random() < .55:
            k = r.choice("bbiiiffs")
            return f"{r.choice(TARGETS[k])} := {self.make(k, 3)};"
        return self.fill(r.choice(RARE if r.random() < .03 else SIMPLE), 1)

    def statement(self, depth):
        return self.fill(self.r.choice(STATEMENTS), 2) if depth > 0 and self.r.random() < .25 else self.simple()


PROGRAM = '''TYPE "udtA" STRUCT f : Bool; n : Int := 4; r : Real; s : String[6]; END_STRUCT; END_TYPE
DATA_BLOCK "dbA" STRUCT flag : Bool; n : Int := 3; x : Real := 1.5; t : String[10] := 'hey'; u : "udtA"; END_STRUCT; BEGIN n := 9; END_DATA_BLOCK
FUNCTION "fcBool" : Bool VAR_INPUT a : Int; b : Bool := TRUE; END_VAR BEGIN #fcBool := #b XOR #a > 3; END_FUNCTION
FUNCTION "fcInt" : Int VAR_INPUT a : Int; k : Int := 7; END_VAR VAR_TEMP q : Int; END_VAR BEGIN #q := #q + #a; IF #a > 100 THEN #fcInt := 5; RETURN; END_IF; #fcInt := #q - #k; END_FUNCTION
FUNCTION "fcOut" : Void VAR_INPUT a : Int; END_VAR VAR_OUTPUT x : Int := 2; y : Bool; END_VAR VAR_IN_OUT u : "udtA"; arr : Array[*] of Int; cnt : Int; END_VAR VAR_TEMP i : DInt; END_VAR
BEGIN #y := #u.f; IF #a > 0 THEN #x := #a; END_IF; #u.n := #u.n + 1; FOR #i := LOWER_BOUND(ARR := #arr, DIM := 1) TO UPPER_BOUND(ARR := #arr, DIM := 1) DO #arr[#i] := #arr[#i] + 1; END_FOR; #cnt := #cnt + "fcInt"(a := #a); END_FUNCTION
FUNCTION_BLOCK "fbM" VAR_INPUT go : Bool; n : Int; END_VAR VAR_OUTPUT res : Real; END_VAR VAR_IN_OUT tot : DInt; END_VAR VAR st : Int; t : TON_TIME; END_VAR
BEGIN #t(IN := #go, PT := T#250ms); IF #t.Q THEN #st := #st + #n; #tot := #tot + 1; END_IF; #res := INT_TO_REAL(#st) / 3.0; END_FUNCTION_BLOCK
FUNCTION_BLOCK "Unit"
VAR_INPUT ib1 : Bool; ib2 : Bool; ii : Int; isi : SInt; iud : UDInt; iw : Word; idw : DWord; ib8 : Byte; ir : Real; is : String[8]; it : Time; iu : "udtA"; END_VAR
VAR_OUTPUT ob1 : Bool; ob2 : Bool; osi : SInt; ousi : USInt; oi : Int; oui : UInt; od : DInt; oud : UDInt; ob8 : Byte; ow : Word; odw : DWord; or1 : Real; ol : LReal; os : String[8]; ot : Time; ou : "udtA"; END_VAR
VAR sb1 : Bool; sb2 : Bool; sn : Int := 3; sd : DInt; sw : Word; sr : Real := 0.1; sl : LReal := 0.3; ss : String[12] := 'st'; su : "udtA"; sa : Array[0..2] of "udtA"; sm : Array[0..1, 1..3] of Int := [1, 2, 3, 4, 5, 6]; sar : Array[1..5] of Int := [2(9), 1]; sar2 : Array[1..5] of Int;
 t1 : TON_TIME; t2 : IEC_TIMER; t3 : IEC_TIMER; t4 : IEC_TIMER; c1 : IEC_COUNTER; c2 : IEC_COUNTER; c3 : IEC_COUNTER; e1 : R_TRIG; m : Array[0..1] of "fbM"; END_VAR
VAR_TEMP ti : Int; tj : DInt; END_VAR
VAR CONSTANT C10 : Int := 10; END_VAR
BEGIN
%s
END_FUNCTION_BLOCK
'''


def random_program(seed):
    m = Maker(seed)
    return PROGRAM % "\n".join(m.statement(2) for _ in range(16))


def run_random(seed, scans=100):
    prj = load_files({"PLC_1/a.scl": random_program(seed), "PLC_1/tags.txt": "T | gBool | Bool | %M0.0\nT | gInt | Int | %MW2\n"})
    plc = prj.plcs["PLC_1"]
    for b in plc.blocks.values():
        for n in b.networks:
            if n.errors:
                return f"can't be read: {n.errors[0]}"
    return compare(prj, plc, "Unit", scans, seed, (50, 100, 300))


if __name__ == "__main__":
    a, z = int(sys.argv[1]), int(sys.argv[2])
    count = Counter()
    for no in range(a, z):
        result = run_random(no)
        count["same" if result is None else "different"] += 1
        if result:
            print(no, result)
    print(dict(count))
    sys.exit(1 if count["different"] else 0)
