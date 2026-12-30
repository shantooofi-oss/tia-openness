"""python -m unittest discover -s tests   (from tools/tiaplc)"""
import glob
import io
import os
import random
import re
import shutil
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]

import seeded  # noqa: E402
from tiaplc import DISCLAIMER, checks, cli, explain, guidelines, sim  # noqa: E402
from tiaplc.analysis import Analysis, show  # noqa: E402
from tiaplc.parser import Parser, parse_text  # noqa: E402
from tiaplc.project import load  # noqa: E402

REPO = os.path.join(HERE, "..", "..", "..")
TEMPLATES = os.path.join(REPO, "templates", "blocks")
STARTER = os.path.join(REPO, "docs", "siemens-starter.md")


def project(files):
    """Loads {path: text} through a real zip, like an export."""
    fd, path = tempfile.mkstemp(".zip")
    os.close(fd)
    try:
        with zipfile.ZipFile(path, "w") as z:
            for k, v in files.items():
                z.writestr(k, v.encode("utf-8" if k == "PLC_1/Edges.s7dcl" else "utf-8-sig"))
        return load(path)
    finally:
        os.remove(path)


def block(body, decl="", kind="FUNCTION_BLOCK"):
    prj = project({"PLC_1/a.scl": f'{kind} "Unit"\n{decl}\nBEGIN\n{body}\nEND_{kind}\n'})
    return prj.plcs["PLC_1"]


def run(plc, text, seed=None):
    return sim.run_tests(plc, "unit Unit\nscan 100ms\ntest \"t\"\n" + text, seed)[0]


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found, cls.questions, _ = checks.run(project(seeded.FILES), rules=guidelines.parse(seeded.RULES))
        # usage checks stay quiet while some code couldn't be read, so they get the project without the broken network
        good = dict(seeded.FILES)
        good["PLC_1/Main.s7dcl"] = re.sub(r"    NETWORK\s+RUNG wire#powerrail\s+Frobnicate #x\s+END_RUNG\s+END_NETWORK\n", "", seeded.LAD)
        cls.found += [f for f in checks.run(project(good))[0] if f.id in ("FLT-17", "FLT-18", "FLT-20")]
        cls.ids = {f.id for f in cls.found}

    def test_every_check_finds_its_planted_bug(self):
        self.assertEqual(sorted(set(checks.CHECKS) - self.ids), [])

    def one(self, id_, text):
        hits = [f for f in self.found if f.id == id_ and text in f.what + " ".join(f.where)]
        self.assertTrue(hits, f"{id_} with '{text}' not in {[f.what for f in self.found if f.id == id_]}")
        return hits[0]

    def test_findings_point_to_the_right_thing(self):
        self.assertEqual(self.one("FLT-01", "lampRun").severity, "Critical")
        self.one("FLT-02", "hornOut")
        self.one("FLT-04", "25")
        self.one("FLT-05", "40")
        self.one("FLT-06", "50")
        self.one("FLT-08", "delayTimer")
        self.one("FLT-10", "tempTimer")
        self.one("FLT-15", "0 to 12")
        self.one("FLT-19", "lampCopy")
        self.one("FLT-22", "LoopA")
        self.one("FLT-23", "motorFwd")
        self.one("SYN-02", "undeclaredThing")
        self.one("SYN-03", "'m'")
        self.one("SYN-04", "running")
        self.one("FLT-17", "neverWritten")
        self.one("FLT-18", "neverRead")
        self.one("FLT-20", "NeverCalled")
        self.one("HMI-01", "OldDb.gone")
        self.one("HMI-02", "NoSuchTag")
        self.one("HMI-05", "BtnDead")

    def test_start_value_for_a_member_that_does_not_exist(self):
        files = {"PLC_1/a.scl": 'TYPE "typeA"\nVERSION : 0.1\n   STRUCT\n      high : Real;\n   END_STRUCT;\nEND_TYPE\n',
                 "PLC_1/b.scl": 'DATA_BLOCK "Data"\nVERSION : 0.1\n   VAR\n      config : "typeA";\n      list : Array[0..2] of "typeA";\n      other : "typeElsewhere";\n   END_VAR\n'
                                'BEGIN\n   config.high := 1.0;\n   list[1].high := 2.0;\n   other.any := 1;\n   config.isLiveZero := TRUE;\n   list[1].low := 3.0;\n   gone := 5;\nEND_DATA_BLOCK\n',
                 "PLC_1/c.scl": 'FUNCTION_BLOCK "Unit"\n   VAR_INPUT\n      limit : Int;\n   END_VAR\n   VAR\n      statCount : Int;\n   END_VAR\nBEGIN\n   #statCount := #limit;\nEND_FUNCTION_BLOCK\n',
                 "PLC_1/d.scl": 'DATA_BLOCK "InstUnit"\nVERSION : 0.1\n"Unit"\nBEGIN\n   limit := 4;\n   statCount := 1;\n   nope := 2;\nEND_DATA_BLOCK\n'}
        hits = [f.what for f in checks.run(project(files))[0] if f.id == "SYN-02" and f.what.startswith("Start value")]
        self.assertEqual(sorted(h.split("'")[1] for h in hits), ["gone", "isLiveZero", "low", "nope"], hits)

    def test_templates_have_nothing_to_fix(self):
        found, _, _ = checks.run(load(TEMPLATES), partial=True, rules=guidelines.load(STARTER))
        self.assertEqual([(f.id, f.where, f.what) for f in found if f.severity in ("Critical", "Major")], [])

    def test_no_false_alarms_on_normal_patterns(self):
        plc = block("""
   // default first, then override
   #out := FALSE;
   IF #a THEN #out := TRUE; END_IF;
   IF #value <> #statLastValue THEN #changed := TRUE; ELSE #changed := FALSE; END_IF;
   #statLastValue := #value;
   IF #divisor <> 0.0 THEN #ratio := #value / #divisor; ELSE #ratio := 0.0; END_IF;
   IF #index >= 0 AND #index <= 9 THEN #statList[#index] := 1; END_IF;
""", """VAR_INPUT a : Bool; value : Real; divisor : Real; index : Int; END_VAR
VAR_OUTPUT out : Bool; changed : Bool; ratio : Real; END_VAR
VAR statLastValue : Real; statList : Array[0..9] of Int; END_VAR""")
        prj = load_like(plc)
        got = {f.id for f in checks.run(prj)[0]}
        self.assertFalse(got & {"FLT-01", "FLT-12", "FLT-13", "FLT-14", "PRG-05"}, got)

    def test_timer_calls_in_different_case_branches_are_fine(self):
        plc = block("CASE #n OF 0: #instA(IN := TRUE, PT := T#1s); 1: #instA(IN := FALSE, PT := T#1s); ELSE ; END_CASE;",
                    "VAR_INPUT n : Int; END_VAR VAR instA : TON_TIME; END_VAR")
        self.assertNotIn("FLT-08", {f.id for f in checks.run(load_like(plc))[0]})

    def test_temp_written_in_both_branches_is_fine(self):
        plc = block("IF #a THEN #tempX := 1; ELSE #tempX := 2; END_IF; #b := #tempX;", "VAR_INPUT a : Bool; END_VAR VAR_OUTPUT b : Int; END_VAR VAR_TEMP tempX : Int; END_VAR")
        self.assertNotIn("PRG-05", {f.id for f in checks.run(load_like(plc))[0]})


def load_like(plc):
    from tiaplc.project import Project
    p = Project("x")
    p.plcs[plc.name] = plc
    return p


class Parsing(unittest.TestCase):
    def test_real_tia_exports_parse_clean(self):
        files = glob.glob(os.path.join(HERE, "real", "*.s7dcl"))
        self.assertGreaterEqual(len(files), 4)
        for f in files:
            with open(f, encoding="utf-8-sig") as fh:
                for b in parse_text(fh.read()):
                    self.assertEqual(b.errors + [e for n in b.networks for e in n.errors], [], f)

    def test_operator_priority_is_scl(self):
        for src, want in (("a OR b AND c", "a OR b AND c"), ("(a OR b) AND c", "(a OR b) AND c"), ("NOT a AND b", "NOT a AND b"),
                          ("a - (b - c)", "a - (b - c)"), ("a = b AND c < d", "a = b AND c < d"), ("2 + 3 * 4", "2 + 3 * 4")):
            self.assertEqual(show(Parser(src).expr()), want)
        self.assertEqual(sim.Plc(block(""), None).value(None, Parser("10 - 2 - 3").expr()), 5)

    def test_numbers_and_times(self):
        for src, want in (("16#FF", 255), ("2#1010", 10), ("T#1h30m", 5400000), ("T#2.5s", 2500), ("-5", -5), ("1.5e3", 1500.0), ("INT#7", 7), ("W#16#10", 16), ("DINT#-3", -3)):
            self.assertEqual(Parser(src).expr().value, want, src)

    def test_broken_code_never_crashes(self):
        """Cuts, deletes and shuffles real code. The tool may report errors but must not throw."""
        srcs = [seeded.SCL, seeded.LAD]
        for f in glob.glob(os.path.join(HERE, "real", "*.s7dcl")) + glob.glob(os.path.join(TEMPLATES, "*.scl")):
            with open(f, encoding="utf-8-sig") as fh:
                srcs.append(fh.read())
        rnd = random.Random(1)
        for k in range(400):
            s = rnd.choice(srcs)
            a, b = sorted(rnd.randrange(len(s)) for _ in range(2))
            s = [s[:a], s[:a] + s[min(b, a + 40):], s[a:b], s[:a] + rnd.choice(["(", ")", "END_IF;", '"', "{", "}", "'", "#", "RUNG", "[", ":="]) + s[a:]][k % 4]
            checks.run(project({"PLC_1/x." + ("s7dcl" if "RUNG" in s else "scl"): s}))

    def test_error_in_one_statement_keeps_the_rest(self):
        plc = block("#a := ;\n#b := TRUE;", "VAR a : Bool; b : Bool; END_VAR")
        net = plc.block("Unit").networks[0]
        self.assertEqual(len(net.errors), 1)
        self.assertEqual(show(net.stmts[-1].target), "#b")

    def test_job_file(self):
        fd, path = tempfile.mkstemp(".txt")
        with os.fdopen(fd, "w") as f:
            f.write("notes\n@@@ hardware.txt\nS | PLC_1 | OrderNumber:x\n@@@ PLC_1/a.scl\nFUNCTION \"F\" : Void\nBEGIN\n;\nEND_FUNCTION\n")
        prj = load(path)
        os.remove(path)
        self.assertIsNotNone(prj.plcs["PLC_1"].block("F"))


class Ladder(unittest.TestCase):
    def lad(self, rungs, inputs="a b c", outs="q r"):
        decl = "VAR_INPUT\n" + "".join(f"{x} : Bool;\n" for x in inputs.split()) + "END_VAR\nVAR_OUTPUT\n" + "".join(f"{x} : Bool;\n" for x in outs.split()) + "END_VAR\nVAR\nmem : Bool;\nEND_VAR\n"
        src = '{ S7_PreferredLanguage := "LAD" }\nFUNCTION_BLOCK "Unit"\n' + decl + '{ S7_Language := "LAD" }\nNETWORK\n' + rungs + "\nEND_NETWORK\nEND_FUNCTION_BLOCK\n"
        plc = project({"PLC_1/Unit.s7dcl": src}).plcs["PLC_1"]
        self.assertEqual(plc.block("Unit").networks[0].errors, [])
        return plc

    def table(self, plc, inputs, fn, out="q"):
        names = inputs.split()
        for bits in range(2 ** len(names)):
            vals = {n: bool(bits >> i & 1) for i, n in enumerate(names)}
            r = run(plc, "".join(f"{k} = {str(v).lower()}\n" for k, v in vals.items()) + f"run 1 scan\nexpect {out} = {str(fn(**vals)).lower()}\n")
            self.assertTrue(r.ok, (vals, r.error))

    def test_branch_that_joins_later(self):
        plc = self.lad("RUNG wire#powerrail\nContact( #a )\nwire#w1\nI_Contact( #c )\nCoil( #q )\nEND_RUNG\nRUNG wire#powerrail\nContact( #b )\nEND_RUNG wire#w1")
        self.table(plc, "a b c", lambda a, b, c: (a or b) and not c)

    def test_branch_in_the_middle_with_two_coils(self):
        plc = self.lad("RUNG wire#powerrail\nContact( #a )\nwire#w1\nContact( #b )\nCoil( #q )\nEND_RUNG\nRUNG wire#w1\nContact( #c )\nCoil( #r )\nEND_RUNG")
        self.table(plc, "a b c", lambda a, b, c: a and b)
        self.table(plc, "a b c", lambda a, b, c: a and c, "r")

    def test_fbd_gates(self):
        plc = self.lad("RUNG #a\nA( in2 := #b )\nO( in2 := NOT #c )\nCoil( #q )\nEND_RUNG")
        self.table(plc, "a b c", lambda a, b, c: (a and b) or not c)

    def test_a_coil_cannot_change_its_own_rung(self):
        plc = self.lad("RUNG wire#powerrail\nI_Contact( #q )\nCoil( #q )\nCoil( #r )\nEND_RUNG")
        r = run(plc, "run 1 scan\nexpect q and r\nrun 1 scan\nexpect not q and not r\n")
        self.assertTrue(r.ok, r.error)

    def test_edge_is_one_scan(self):
        plc = self.lad("RUNG wire#powerrail\nContact( #a )\nP_Trig( #mem )\nCoil( #q )\nEND_RUNG")
        r = run(plc, "a = true\nrun 1 scan\nexpect q\nrun 1 scan\nexpect not q\na = false\nrun 1 scan\na = true\nrun 1 scan\nexpect q\n")
        self.assertTrue(r.ok, r.error)

    def test_reset_wins_in_sr(self):
        plc = self.lad("RUNG wire#powerrail\nContact( #a )\nS_SR( operand := #mem, r1 := #b )\nCoil( #q )\nEND_RUNG")
        r = run(plc, "a = true\nrun 1 scan\nexpect q\na = false\nrun 1 scan\nexpect q\nb = true\na = true\nrun 1 scan\nexpect not q\n")
        self.assertTrue(r.ok, r.error)


class Simulator(unittest.TestCase):
    def ok(self, plc, text):
        r = run(plc, text)
        self.assertTrue(r.ok, r.error)

    def bad(self, plc, text, part):
        r = run(plc, text)
        self.assertFalse(r.ok)
        self.assertIn(part, r.error)

    def test_timers(self):
        plc = block("#t1(IN := #a, PT := T#1s, Q => #ton);\n#t2(IN := #a, PT := T#1s, Q => #tof);\n#t3(IN := #a, PT := T#1s, Q => #tp);\n#t4(IN := #a, R := #r, PT := T#1s, Q => #tonr);",
                    "VAR_INPUT a : Bool; r : Bool; END_VAR VAR_OUTPUT ton : Bool; tof : Bool; tp : Bool; tonr : Bool; END_VAR VAR t1 : TON_TIME; t2 : TOF_TIME; t3 : TP_TIME; t4 : TONR_TIME; END_VAR")
        self.ok(plc, "a = true\nrun 1 scan\nexpect not ton and tof and tp\nrun 900ms\nexpect not ton and tp\nrun 100ms\nexpect ton and tof and not tp and tonr\n"
                     "a = false\nrun 1 scan\nexpect not ton and tof and tonr\nrun 900ms\nexpect tof\nrun 100ms\nexpect not tof and tonr\nr = true\nrun 1 scan\nexpect not tonr\n")
        self.ok(plc, "a = true\nrun 600ms\na = false\nrun 5s\nexpect not tonr\na = true\nrun 700ms\nexpect tonr\n")

    def test_counters(self):
        plc = block("#c(CU := #a, R := #r, PV := 3, Q => #q, CV => #n);", "VAR_INPUT a : Bool; r : Bool; END_VAR VAR_OUTPUT q : Bool; n : Int; END_VAR VAR c : CTU; END_VAR")
        self.ok(plc, "a = true\nrun 5 scans\nexpect n = 1\na = false\nrun 1 scan\na = true\nrun 1 scan\na = false\nrun 1 scan\na = true\nrun 1 scan\nexpect q and n = 3\nr = true\nrun 1 scan\nexpect n = 0\n")

    def test_integer_math_is_plc_math(self):
        plc = block("#q := -7 / 2; #m := -7 MOD 3; #o := 32767; #o := #o + 1; #r := INT_TO_REAL(7) / 2.0; #i := REAL_TO_INT(2.5);",
                    "VAR_OUTPUT q : Int; m : Int; o : Int; r : Real; i : Int; END_VAR")
        self.ok(plc, "run 1 scan\nexpect q = -3 and m = -1 and o = -32768 and r = 3.5 and i = 2\n")

    def test_faults_stop_the_test_with_a_reason(self):
        decl = "VAR_INPUT n : Int; END_VAR VAR a : Array[0..3] of Int; END_VAR"
        self.bad(block("#a[#n] := 1;", decl), "n = 4\nrun 1 scan\n", "outside 0..3")
        self.bad(block("#a[0] := 10 / #n;", decl), "run 1 scan\n", "division by 0")
        self.bad(block("WHILE #n = 0 DO #a[0] := 1; END_WHILE;", decl), "run 1 scan\n", "never ends")
        self.bad(block("#a[0] := T_SEND(1);", decl), "run 1 scan\n", "can't simulate T_SEND")

    def test_failing_expect_shows_values(self):
        self.bad(block("#q := #n;", "VAR_INPUT n : Int; END_VAR VAR_OUTPUT q : Int; END_VAR"), "n = 5\nrun 1 scan\nexpect q = 6\n", "q = 5")

    def test_inout_and_nested_fb(self):
        prj = project({"PLC_1/a.scl": 'FUNCTION "AddOne" : Void\nVAR_IN_OUT x : Int; END_VAR\nBEGIN\n#x := #x + 1;\nEND_FUNCTION\nFUNCTION_BLOCK "Unit"\nVAR_OUTPUT n : Int; END_VAR\nBEGIN\n"AddOne"(x := #n);\n"AddOne"(x := #n);\nEND_FUNCTION_BLOCK\n'})
        self.ok(prj.plcs["PLC_1"], "run 3 scans\nexpect n = 6\n")

    def test_whole_program(self):
        prj = project({"PLC_1/tags.txt": "T | go | Bool | %I0.0\nT | lamp | Bool | %Q0.0\n",
                       "PLC_1/m.scl": 'ORGANIZATION_BLOCK "Main"\nBEGIN\n"lamp" := "go" AND NOT "Db".off;\nEND_ORGANIZATION_BLOCK\nDATA_BLOCK "Db"\nVAR off : Bool; END_VAR\nBEGIN\nEND_DATA_BLOCK\n'})
        r = sim.run_tests(prj.plcs["PLC_1"], 'program\ntest "x"\n"go" = true\nrun 1 scan\nexpect "lamp"\n"Db".off = true\nrun 1 scan\nexpect not "lamp"\n')[0]
        self.assertTrue(r.ok, r.error)

    # Each pair breaks a template the way a real mistake would. Its own tests have to notice.
    MUTANTS = [
        ("MotorStarter.s7dcl", "Contact( #stopOk )", "Contact( true )"), ("MotorStarter.s7dcl", "Contact( #interlockOk )", "Contact( true )"),
        ("MotorStarter.s7dcl", "I_Contact( #fault )", "Contact( true )"), ("MotorStarter.s7dcl", "END_RUNG wire#w1", "END_RUNG"),
        ("MotorStarter.s7dcl", "P_Contact( operand := #startPb, bit := #statStartEdge )", "Contact( #startPb )"), ("MotorStarter.s7dcl", "statStartEdge : Bool := TRUE", "statStartEdge : Bool"),
        ("MotorStarter.s7dcl", "S_Coil( #fault )", "Coil( #fault )"), ("MotorReversing.s7dcl", "I_Contact( #instReverseOffDelay.Q )", "Contact( true )"),
        ("MotorReversing.s7dcl", "I_Contact( #instForwardOffDelay.Q )", "Contact( true )"), ("MotorReversing.s7dcl", "I_Contact( #runForward )", "Contact( #runForward )"),
        ("AlarmLatch.s7dcl", "P_Trig( #statAckEdge )", "Contact( true )"), ("AlarmLatch.s7dcl", "S_Coil( #unacknowledged )", "Coil( #unacknowledged )"),
        ("LimitAlarm.scl", "#limitValue - #deadband", "#limitValue"), ("LimitAlarm.scl", ">= #limitValue", "<= #limitValue"),
        ("ScaleLinear.scl", "IF #rawHigh = #rawLow", "IF #rawHigh < -32768"), ("AnalogInput.scl", ":= #RAW_UNDER_BIPOLAR", ":= #RAW_UNDER_UNIPOLAR"),
        ("AnalogInput.scl", "#enable AND NOT #status.badSignal", "#enable"), ("ValveOnOff.scl", "#openRequest AND #interlockOk", "#openRequest"),
        ("ValveOnOff.scl", "AND NOT #tempSwitchError", ""), ("PumpLeadLag.scl", "NOT #statPump1Leads;", "#statPump1Leads;"),
        ("PumpLeadLag.scl", "OR NOT #pump1Ready)", ")"), ("BatchSequence.scl", "IF NOT #stopOk", "IF FALSE"), ("BatchSequence.scl", "PT := #STEP_TIMEOUT", "PT := T#1h")]

    def test_template_tests_catch_sabotage(self):
        with tempfile.TemporaryDirectory() as d:
            for name, good, evil in self.MUTANTS:
                for f in glob.glob(os.path.join(TEMPLATES, "*")):
                    with open(f, encoding="utf-8-sig", newline="") as fh:
                        s = fh.read()
                    if os.path.basename(f) == name:
                        self.assertIn(good, s, name)
                        s = s.replace(good, evil)
                    with open(os.path.join(d, os.path.basename(f)), "w", encoding="utf-8", newline="") as fh:
                        fh.write(s)
                plc = next(iter(load(d).plcs.values()))
                with open(os.path.join(d, name.split(".")[0] + ".plctest")) as fh:
                    rs = sim.run_tests(plc, fh.read())
                self.assertTrue(any(not r.ok for r in rs), f"{name}: nobody noticed '{good}' -> '{evil}'")


class Explain(unittest.TestCase):
    def test_sequence_is_found(self):
        plc = next(iter(load(TEMPLATES).plcs.values()))
        m = [x for x in explain.machines(plc, Analysis(plc)) if x.block.name == "BatchSequence"][0]
        self.assertEqual(m.names, {0: "STATE_IDLE", 10: "STATE_FILL", 20: "STATE_MIX", 30: "STATE_DRAIN", 90: "STATE_FAULT"})
        moves = {(t.frm, t.to) for t in m.transitions}
        self.assertTrue({(0, 10), (10, 20), (20, 30), (30, 0), (10, 90), (30, 90), (90, 0)} <= moves)

    def test_why_goes_back_to_the_input(self):
        text = explain.why(project(seeded.FILES), "motorFwd")
        self.assertIn("physical input %I0.0", text)

    def test_diff(self):
        new = dict(seeded.FILES)
        new["PLC_1/Main.s7dcl"] = seeded.LAD.replace('Contact( "limitSwitch" )\n            Coil( "motorRev" )', 'I_Contact( "limitSwitch" )\n            Coil( "motorRev" )')
        new["PLC_1/tags.txt"] = seeded.TAGS.replace("%Q0.3", "%Q0.4")
        text = explain.compare(project(seeded.FILES), project(new))
        self.assertIn('NOT "limitSwitch"', text)
        self.assertIn("%Q0.3 -> Bool %Q0.4", text)


ACME = """# ACME PLC standard
Company: ACME
Source: STD-12 rev C
Confirmed by: J. Doe

| ID | Level | Check | What it says |
|---|---|---|---|
| 4.1 | Rule | `TAG-01 = Pascal_Snake` | Names look like Pump_Speed |
| 4.2 | Rule | TAG-06 = input:i_ output:q_ inout:iq_ | Parameters show their direction |
| 4.3 | Rec | TAG-08 = UDT_ | Data types |
| 4.4 | Rule | BLK-04 = FB:FB_ FC:FC_ DB:DB_; BLK-01 = PascalCase | Blocks show their kind |
| 4.5 | Rec | TAG-01 = Pascal_Snake | Same again, for members |
| 5.1 | Rec | read | Units are in the comment |
| 9.1 | Rule | ask | Blocks are in the library |
"""


class Guidelines(unittest.TestCase):
    GOOD = """TYPE "UDT_Pump"
STRUCT
  Run_Time : Int;
END_STRUCT;
END_TYPE
FUNCTION_BLOCK "FB_Pump"
VAR_INPUT i_Start_Cmd : Bool; i_Speed : Int; END_VAR
VAR_OUTPUT q_Run : Bool; END_VAR
VAR_IN_OUT iq_Pump : "UDT_Pump"; END_VAR
VAR Start_Memory : Bool; END_VAR
BEGIN
  #Start_Memory := #i_Start_Cmd AND #i_Speed > 0;
  #q_Run := #Start_Memory;
  #iq_Pump.Run_Time := #i_Speed;
END_FUNCTION_BLOCK
"""

    def ids(self, code, rules=ACME):
        g = guidelines.parse(rules)
        self.assertEqual(g.errors, [])
        found = checks.run(project({"PLC_1/a.scl": code}), rules=g)[0]
        return {f.id: f for f in found if guidelines.is_company(f.id)}

    def test_another_company_s_style_is_clean_by_its_own_rules_only(self):
        self.assertEqual(sorted(self.ids(self.GOOD)), [])
        siemens = {f.id for f in checks.run(project({"PLC_1/a.scl": self.GOOD}), rules=guidelines.load(STARTER))[0]}
        self.assertTrue({"TAG-01", "TAG-06", "TAG-08", "BLK-01"} <= siemens, siemens)

    def test_breaks_carry_the_company_s_number_and_level(self):
        bad = self.ids(self.GOOD.replace("i_Speed", "speed").replace("UDT_Pump", "typePump").replace("FB_Pump", "PumpControl").replace("Run_Time", "runTime"))
        self.assertEqual({k: (f.rule, f.severity) for k, f in bad.items()},
                         {"TAG-06": ("4.2", "Major"), "TAG-08": ("4.3", "Minor"), "BLK-04": ("4.4", "Major"), "TAG-01": ("4.1, 4.5", "Major")})
        self.assertIn("`runTime` becomes `Run_Time`", bad["TAG-01"].fix)

    def test_own_pattern_with_braces(self):
        rules = "Company: X\n| ID | Level | Check | What it says |\n|---|---|---|---|\n| 1 | Rule | TAG-01 = /[A-Z]{2}[0-9]{3}_(Run\\|Speed)/ | plant code |\n"
        code = 'DATA_BLOCK "Db"\nVAR\n PU101_Run : Bool;\n pump : Bool;\nEND_VAR\nBEGIN\nEND_DATA_BLOCK\n'
        self.assertEqual(self.ids(code, rules)["TAG-01"].where, ["Db: pump"])

    def test_without_guidelines_only_faults(self):
        found, questions, _ = checks.run(project(seeded.FILES))
        self.assertEqual({f.id for f in found if guidelines.is_company(f.id)}, set())
        self.assertIn("PRG-05", {f.id for f in found})
        self.assertEqual(questions, [])

    def test_mistakes_in_the_file_are_named(self):
        row = "Company: X\n| ID | Level | Check | What it says |\n|---|---|---|---|\n"
        for bad, want in (("| 1 | Must | read | a |", "level 'Must'"), ("| 1 | Rule | TAG-99 | a |", "isn't a check"), ("| 1 | Rule | TAG-01 | a |", "needs a setting"),
                          ("| 1 | Rule | TAG-01 = CamelBack | a |", "isn't a naming style"), ("| 1 | Rule | TAG-01 = /[a/ | a |", "valid pattern"),
                          ("| 1 | Rule | TAG-06 = in:i_ | a |", "doesn't fit"), ("| 1 | Rule | PRG-14 = ten | a |", "needs a number"), ("| 1 | Rule | PRG-02 = 3 | a |", "takes no setting"),
                          ("| 1 | Rule | read | |", "no text"), ("| 1 | Rule | read |", "columns"), ("| 1 | Rule | | a |", "isn't a check"), ("", "No rules"),
                          ("| 1 | Rule | read | a |\n| 1 | Rule | read | b |", "twice"), ("| 1 | Rule | TAG-10 = 24 | a |\n| 2 | Rule | TAG-10 = 30 | b |", "already set")):
            errors = guidelines.parse(row + bad + "\n").errors
            self.assertTrue(any(want in e for e in errors), (bad, errors))
        self.assertIn("No company name", guidelines.parse(guidelines.TEMPLATE).errors[0])

    def test_files_in_the_repo(self):
        self.assertEqual(guidelines.load(STARTER).errors, [])
        g = guidelines.parse(ACME)
        self.assertEqual((g.company, g.source, g.confirmed, len(g.rules), len(g.by_hand), len(g.ask)), ("ACME", "STD-12 rev C", "J. Doe", 7, 1, 1))


class Cli(unittest.TestCase):
    def setUp(self):
        os.environ["TIAPLC_GUIDELINES"] = STARTER        # not the engineer's own file, if there is one in this copy
        self.addCleanup(os.environ.pop, "TIAPLC_GUIDELINES")

    def go(self, *args):
        old, sys.stdout = sys.stdout, io.StringIO()
        try:
            code = cli.main(list(args))
            return code, sys.stdout.getvalue()
        finally:
            sys.stdout = old

    def test_commands(self):
        self.assertEqual(self.go("check", TEMPLATES)[0], 0)
        for c in (["explain", TEMPLATES], ["why", TEMPLATES, "MotorStarter/runCmd"], ["review", TEMPLATES], ["review", TEMPLATES, "--json"], ["rules"]):
            code, text = self.go(*c)
            self.assertEqual(code, 0, c)
            self.assertGreater(len(text), 200)
        self.assertEqual(self.go("review", "nope.zip")[0], 2)

    def test_guidelines_are_found_and_named(self):
        del os.environ["TIAPLC_GUIDELINES"]
        self.addCleanup(os.environ.setdefault, "TIAPLC_GUIDELINES", "")
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "a.scl"), "w") as f:
                f.write(Guidelines.GOOD.replace("i_Speed", "speed"))
            code, text = self.go("check", d, "-g", "none")
            self.assertEqual(code, 0, text)
            self.assertIn("No company guidelines loaded", text)
            with open(os.path.join(d, "my-guidelines.md"), "w") as f:
                f.write(ACME)
            code, text = self.go("check", d)
            self.assertEqual(code, 1)
            self.assertIn("4.2, check TAG-06", text)
            self.assertIn("Guidelines: ACME", text)
            self.assertIn("Blocks are in the library", self.go("review", d)[1])
            with open(os.path.join(d, "my-guidelines.md"), "a") as f:
                f.write("| 9.2 | Rule | TAG-77 | typo |\n")
            code, text = self.go("check", d)
            self.assertEqual(code, 2)                    # a broken file never means "no rules"
            self.assertIn("TAG-77", text)

    def test_every_result_ends_with_the_disclaimer(self):
        for c in (["review", TEMPLATES], ["explain", TEMPLATES], ["why", TEMPLATES, "MotorStarter/runCmd"], ["diff", TEMPLATES, TEMPLATES], ["check", TEMPLATES], ["test", TEMPLATES]):
            self.assertTrue(self.go(*c)[1].endswith(DISCLAIMER + "\n"), c)
        self.assertIn(DISCLAIMER, self.go("review", TEMPLATES, "--json")[1])

    def test_the_disclaimer_is_the_same_everywhere(self):
        for p in ("DISCLAIMER.md", "README.md", "AGENTS.md", "tools/SDBuild/Program.cs", "tools/TiaExport/Program.cs"):
            with open(os.path.join(REPO, p), encoding="utf-8-sig") as f:
                self.assertIn(DISCLAIMER, re.sub(r'"\s*\+\s*"', "", f.read()), p)

    def test_user_constants(self):
        code = ('DATA_BLOCK "TankData"\nVAR\n levels : Array[0.."TANK_LAST"] of Int;\nEND_VAR\nBEGIN\nlevels[3] := 7;\nEND_DATA_BLOCK\n'
                'FUNCTION_BLOCK "Unit"\nVAR_OUTPUT\n last : Int;\nEND_VAR\nBEGIN\n // last tank\n #last := "TANK_LAST";\nEND_FUNCTION_BLOCK\n')
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, "PLC_1"))
            for name, text in (("a.scl", code), ("tags.txt", ""), ("a.plctest", 'unit Unit\ntest "t"\n run 1 scan\n expect last = 3 and "TankData".levels[3] = 7\n')):
                with open(os.path.join(d, "PLC_1", name), "w") as f:
                    f.write(text)
            self.assertIn('Array end "TANK_LAST"', self.go("check", d)[1])
            with open(os.path.join(d, "PLC_1", "constants.txt"), "w") as f:
                f.write("Sizes | TANK_LAST | Int | 3\n")
            self.assertNotIn("TANK_LAST", self.go("check", d)[1])
            self.assertEqual(self.go("test", d)[0], 0)
            job = os.path.join(d, "job.txt")
            self.go("pack", d, "-o", job)
            with open(job) as f:
                self.assertIn("@@@ PLC_1/constants.txt", f.read())

    def test_diff_start_values_constants_and_times(self):
        old = {"PLC_1/constants.txt": "Sizes | LAST | Int | 2\n",
               "PLC_1/a.scl": ('TYPE "typeTank"\nSTRUCT\n number : Int;\n limit : Real := 90.0;\nEND_STRUCT;\nEND_TYPE\n'
                               'DATA_BLOCK "Data"\nVAR\n tanks : Array[0.."LAST"] of "typeTank";\n waitTime : Time := T#60s;\nEND_VAR\nBEGIN\n'
                               'tanks[0].number := 0;\ntanks[1].number := 1;\ntanks[1].limit := 10.0;\nEND_DATA_BLOCK\n'
                               'FUNCTION_BLOCK "Unit"\nVAR\n t : TON_TIME;\nEND_VAR\nBEGIN\n#t(IN := TRUE, PT := T#5s);\nEND_FUNCTION_BLOCK\n')}
        # how TIA writes the same thing back: no start values that are the default, other time text
        same = {k: v.replace("tanks[0].number := 0;\n", "").replace("T#60s", "T#1M").replace("T#5s", "T#5S").replace(":= 10.0", ":= 1.0E1") for k, v in old.items()}
        self.assertIn("No difference", explain.compare(project(old), project(same)))
        new = {"PLC_1/constants.txt": "Sizes | LAST | Int | 3\n",
               "PLC_1/a.scl": old["PLC_1/a.scl"].replace("tanks[1].number := 1", "tanks[1].number := 7").replace("tanks[1].limit := 10.0;\n", "").replace("T#5s", "T#6s")}
        text = explain.compare(project(old), project(new))
        for x in ("tanks[1].number: 1 -> 7", "tanks[1].limit: 10.0 -> 90.0", "Constant **LAST**: 2 -> 3", "T#6S"):
            self.assertIn(x, text)
        self.assertNotIn("tanks[0]", text)
        del new["PLC_1/constants.txt"]
        self.assertIn("weren't compared", explain.compare(project(old), project(new)))

    def test_a_packed_block_runs_its_own_tests(self):
        """A library block: one file with the code, and its tests under it."""
        with tempfile.TemporaryDirectory() as d:
            src, lib = os.path.join(d, "src"), os.path.join(d, "lib")
            os.mkdir(src)
            os.mkdir(lib)
            for n in ("MotorStarter.s7dcl", "MotorStarter.s7res"):
                shutil.copy(os.path.join(TEMPLATES, n), src)
            block = os.path.join(lib, "MotorStarter.txt")
            self.go("pack", src, "-o", block)
            with open(os.path.join(TEMPLATES, "MotorStarter.plctest"), encoding="utf-8-sig") as f:
                tests = f.read()
            with open(block, "a", encoding="utf-8") as f:
                f.write("@@@ MotorStarter.plctest\n" + tests)
            with open(os.path.join(lib, "Other.plctest"), "w") as f:       # belongs to another block in the library
                f.write('unit Other\ntest "t"\n run 1 scan\n')
            code, text = self.go("test", block)
            self.assertEqual(code, 0, text)
            self.assertIn("6 of 6 tests passed", text)
            with open(block, "a", encoding="utf-8") as f:
                f.write('\ntest "wrong on purpose"\n  run 1 scan\n  expect runCmd\n')
            self.assertEqual(self.go("test", block)[0], 1)

    def test_packed_job_is_the_same_program(self):
        with tempfile.TemporaryDirectory() as d:
            job = os.path.join(d, "job.txt")
            self.go("pack", TEMPLATES, "-o", job)
            a, b = next(iter(load(TEMPLATES).plcs.values())), load(job).plcs["PLC_1"]
            self.assertEqual(sorted(a.blocks), sorted(b.blocks))
            self.assertEqual(sorted(a.types), sorted(b.types))
            with open(job) as f:
                order = re.findall(r"@@@ PLC_1/\d\d_(\w+)\.scl", f.read())
            self.assertLess(order.index("typeAnalog"), order.index("AnalogInput"))
            self.assertLess(order.index("LimitAlarm"), order.index("AnalogInput"))


if __name__ == "__main__":
    unittest.main()
