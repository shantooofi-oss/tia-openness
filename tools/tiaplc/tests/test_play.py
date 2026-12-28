"""The simulator page: does it do what sim.py does, and does it work in a browser.

The browser tests need Chrome and 'pip install playwright'. Without them they're skipped."""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]

import seeded  # noqa: E402
import side_by_side  # noqa: E402
from tiaplc import cli, machine, page, sim  # noqa: E402
from tiaplc.analysis import Analysis  # noqa: E402
from tiaplc.project import load, load_files  # noqa: E402

REPO = os.path.join(HERE, "..", "..", "..")
STATION = os.path.join(REPO, "examples", "mixing-station")
TEMPLATES = os.path.join(REPO, "templates", "prove-templates.job.txt")
CHROME = next((c for c in ("google-chrome", "chromium", "chromium-browser", "chrome") if shutil.which(c)), None)
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.main(list(args))
    return code, out.getvalue(), err.getvalue()


def small(code, tags="", **more):
    return load_files({"P/a.scl": code, "P/tags.txt": tags, **more})


@unittest.skipUnless(shutil.which("node"), "needs node")
class SideBySide(unittest.TestCase):
    """Same inputs into both simulators, all memory compared after every scan."""

    def test_random_programs(self):
        for seed in range(60):
            with self.subTest(seed=seed):
                self.assertIsNone(side_by_side.run_random(seed, 60))

    def test_every_template(self):
        prj = load(TEMPLATES)
        plc = prj.plcs["PLC_1"]
        self.assertIsNone(side_by_side.compare(prj, plc, None, 600, 1, (100, 100, 500)))
        for b in plc.ordered("FB", "FC"):
            with self.subTest(block=b.name):
                self.assertIsNone(side_by_side.compare(prj, plc, b.name, 500, 2, (100, 100, 500, 2000)))

    def test_the_mixing_station(self):
        prj = load(STATION)
        self.assertIsNone(side_by_side.compare(prj, prj.plcs["PLC_1"], None, 1500, 3, (100, 100, 1000)))


    def test_the_machine_does_the_same_in_both(self):
        prj = load(STATION)
        plc, text = prj.plcs["PLC_1"], prj.sources["machine.txt"]
        prog = page.Page(prj, plc, None, text)
        js, data = prog.data()
        u = sim.Unit(plc, Analysis(plc), None)
        plant = machine.Machine(u, text)
        tags = {t.name.lower(): prog.p.roots[t.name.lower()][2] for t in plc.tags.values()}
        steps, want = [], []
        for k in range(900):
            sets = {"startPb": k % 200 in (5, 6), "safetyOk": not 450 < k < 460}
            broken = {"tankLevelRaw": 32767} if 90 < k < 100 else {"valveBOpen": False} if 700 < k < 730 else {}
            for n, v in {**sets, **broken}.items():
                u.sim.tags[n.lower()] = v
            plant.held = {machine.id_of(plant.slot(n)) for n in broken}
            plant.step(100)
            u.scan(100)
            steps.append([[[tags[n.lower()], int(v)] for n, v in x.items()] for x in (sets, broken)])
            want.append([int(u.sim.tags[n]) for n in tags])
        code = js + f"""
const p = makePlc({json.dumps(data)}), out = [];
for (const s of {json.dumps(steps)}) {{ for (const [a, v] of s[0].concat(s[1])) p.F[a] = v; p.held.clear(); for (const [a] of s[1]) p.held.add(a); p.machine(100); p.run(100); out.push({json.dumps(list(tags.values()))}.map(a => p.F[a])); }}
console.log(JSON.stringify(out));"""
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "x.js"), "w", encoding="utf-8") as f:
                f.write(code)
            got = json.loads(subprocess.run(["node", f.name], capture_output=True, text=True, check=True).stdout)
        for k, (a, b) in enumerate(zip(want, got)):
            self.assertEqual(dict(zip(tags, a)), dict(zip(tags, b)), f"scan {k}")
        self.assertGreater(max(w[list(tags).index("tanklevelraw")] for w in want), 15000)


class ClosedLoop(unittest.TestCase):
    """The AI's own test run: a program with a simulated machine."""

    def station(self, *change):
        prj = load(STATION)
        files = dict(prj.sources)
        for a, b in change:
            path = next(k for k, v in files.items() if a in v and not k.endswith(".plctest"))
            files[path] = files[path].replace(a, b)
        with open(os.path.join(STATION, "station.plctest"), encoding="utf-8") as f:
            return sim.run_tests(load_files(files).plcs["PLC_1"], f.read(), machine=files["machine.txt"])

    def test_the_station_passes_and_says_what_happened(self):
        res = self.station()
        self.assertEqual([r.error for r in res if not r.ok], [])
        log = "\n".join(res[0].log)
        self.assertRegex(log, r"valveACmd off, valveBCmd on, InstSequence.state 10 -> 20, tankLevelRaw at \d+")

    def test_mistakes_in_the_code_come_out(self):
        for a, b in (("#level >= #amountA + #amountB", "#level >= #amountA + #amountB + 100.0"),            # waits for more than fits
                     ("IF #instMix.Q THEN", "IF #instMix.Q AND #level < #EMPTY_LITERS THEN"),                # never leaves the step
                     ("#openB := #statState = #STATE_FILL_B", "#openB := #statState = #STATE_FILL_B OR #statState = #STATE_FILL_A"),
                     ("#tempGo := #stopOk AND #permissive", "#tempGo := #permissive"),                       # the stop button does nothing
                     ("Contact( #safetyOk )", "")):
            with self.subTest(change=b):
                self.assertTrue(any(not r.ok for r in self.station((a, b))))

    def test_a_held_input_stays_until_release(self):
        prj = small('ORGANIZATION_BLOCK "Main" BEGIN "q" := "i"; END_ORGANIZATION_BLOCK', "T | q | Bool | %Q0.0\nT | i | Bool | %I0.0\nT | f | Bool | %I0.1\n")
        text = 'program\nmachine\ntest "x"\n "i" = true\n "f" = false\n run 1s\n expect "q" and not "f"\n release "f"\n run until "f" max 1s\n run until not "q" max 1s\n'
        r = sim.run_tests(prj.plcs["P"], text, machine="f = q")[0]
        self.assertIn('not "q" never happened in 1 s', r.error)

    def test_a_broken_level_wire_doesnt_lose_the_level(self):
        prj = small('ORGANIZATION_BLOCK "Main" BEGIN "q" := TRUE; END_ORGANIZATION_BLOCK', "T | q | Bool | %Q0.0\nT | w | Int | %IW2\n")
        text = 'program\nmachine\ntest "x"\n run 1s\n "w" = 32767\n run 1s\n expect "w" = 32767\n release "w"\n run 1 scan\n expect "w" > 190 and "w" < 215\n'
        self.assertIsNone(sim.run_tests(prj.plcs["P"], text, machine="w rises 100/s while q")[0].error)

    def test_machine_mistakes_are_named(self):
        prj = small('ORGANIZATION_BLOCK "Main" BEGIN ; END_ORGANIZATION_BLOCK', "T | q | Bool | %Q0.0\n")
        for bad in ("nonsense", "nope = q", "q rises 5/s while"):
            self.assertIn("machine file, line 1", sim.run_tests(prj.plcs["P"], 'program\nmachine\ntest "x"\n run 1 scan\n', machine=bad)[0].error)
        with self.assertRaises(sim.SimError):
            sim.run_tests(prj.plcs["P"], 'program\nmachine\ntest "x"\n run 1 scan\n')


class Pages(unittest.TestCase):
    def test_station_page(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "p.html")
            code, _, err = run("play", STATION, "-o", out)
            self.assertEqual(code, 0, err)
            self.assertIn("1 screen(s)", err)
            self.assertNotIn("Not simulated", err)
            with open(out, encoding="utf-8") as f:
                html = f.read()
        self.assertIn("default-src 'none'", html)
        self.assertEqual(re.findall(r'(?:src|href)="[^"]*"', html), [])          # nothing comes from outside
        self.assertEqual(html.count("<script>"), 1)
        self.assertEqual(html.count("</script>"), 1)

    def test_texts_in_the_code_cant_break_out(self):
        html, _ = page.build(small('FUNCTION_BLOCK "U" VAR s : String; END_VAR BEGIN #s := \'</script><!--<script><img src=x>\'; END_FUNCTION_BLOCK'))
        for tag in ("<img", "<!--", "<script>", "</script>"):
            self.assertEqual(html.count(tag), 1 if "script" in tag else 0, tag)

    def test_what_cant_run_is_skipped_and_said(self):
        prj = small('FUNCTION_BLOCK "U" VAR_INPUT a : Bool; END_VAR VAR_OUTPUT b : Bool; END_VAR BEGIN "Missing"(x := #a); #b := #a; WHAT_IS_THIS(#a); END_FUNCTION_BLOCK')
        _, d = page.build(prj)
        self.assertEqual(len(d["notes"]), 2, d["notes"])
        self.assertEqual(d["unit"], "U")

    def test_machine_file(self):
        prj = small('ORGANIZATION_BLOCK "Main" BEGIN "q" := "i"; END_ORGANIZATION_BLOCK', "T | q | Bool | %Q0.0\nT | i | Bool | %I0.0\nT | w | Int | %IW2\n")
        good = "i starts on\ni = NOT q after 1s\nw rises 100/s while q\nw stays 0..500\nw starts at 20  // comment\n"
        _, d = page.build(prj, machine=good)
        self.assertEqual((d["warn"], len(d["rules"])), ([], 4))
        _, d = page.build(prj, machine="nonsense\nnoSuchTag = q\nw = 'text'\ni rises 5/s\nw rises q/s\n")
        self.assertEqual([re.match(r"machine file, line (\d)", w).group(1) for w in d["warn"]], list("12345"))

    def test_guessed_machine(self):
        tags = "T | pumpRunCmd | Bool | %Q0.0\nT | pumpRunFeedback | Bool | %I0.0\nT | stopOk | Bool | %I0.1\nT | valveCmd | Bool | %Q0.1\nT | valveClosed | Bool | %I0.2\nT | startPb | Bool | %I0.3\n"
        _, d = page.build(small('ORGANIZATION_BLOCK "Main" BEGIN "pumpRunCmd" := "startPb"; END_ORGANIZATION_BLOCK', tags))
        self.assertTrue(d["guessed"])
        self.assertEqual({r["t"] for r in d["rules"]}, {'"stopOk" starts on', '"pumpRunFeedback" = "pumpRunCmd" after 500ms', '"valveClosed" = NOT "valveCmd" after 1s'})

    def test_exported_screens(self):
        hmi = '''SCREEN Name=Main | Width=800 | Height=480 | BackColor=#FFE0E0E0
  ITEM HmiButton "Go" Left=10 Top=20 Width=150 Height=50 Visible=True Text="Go now"
    look: BackColor=#FF2E9E5B | ForeColor=#FFFFFFFF | Font.Size=18 | Font.Weight=Bold
    event: EventType=Tapped script: HMIRuntime.Tags.SysFct.SetTagValue("Cmd", 1); HMIRuntime.UI.SysFct.ChangeScreen("Main", "~"); doSomething();
  ITEM HmiIOField "Speed" Left=10 Top=100 Width=150 Height=50 Visible=True
    dyn: TagDynamization Tag=Speed | ReadOnly=True | PropertyName=ProcessValue
  ITEM HmiRectangle "Lamp" Left=10 Top=200 Width=20 Height=20 Visible=True
    dyn: TagDynamization Tag=Cmd | PropertyName=BackColor ranges: From=0 | To=0 | Value=#FF808080 ; From=1 | To=1 | Value=#FF00FF00
  ITEM HmiTrendControl "Trend" Left=10 Top=300 Width=200 Height=100 Visible=True
'''
        prj = small('ORGANIZATION_BLOCK "Main" BEGIN "q" := "cmd"; END_ORGANIZATION_BLOCK', "T | q | Bool | %Q0.0\nT | cmd | Bool | %M0.0\n",
                    **{"HMI_Panel/tags.txt": "Name=Cmd | PlcTag=cmd | DataType=Bool\nName=Speed | DataType=Real\n", "HMI_Panel/screens/Main.txt": hmi})
        _, d = page.build(prj)
        s = d["screens"][0]
        self.assertEqual((s["w"], s["h"], s["bg"]), (800, 480, "#E0E0E0"))
        go, speed, lamp, trend = s["i"]
        self.assertEqual((go["T"], go["s"]["backcolor"], go["s"]["bold"], go["s"]["fontsize"]), ("Go now", "#2E9E5B", 1, 18))
        self.assertEqual([a[0] for a in go["e"][0][1]], ["set", "screen"])
        self.assertEqual(lamp["d"][0]["m"], [[0, 0, "#808080"], [1, 1, "#00FF00"]])
        self.assertEqual((speed["s"]["readonly"], trend["y"]), (1, "other"))
        self.assertEqual(len(d["warn"]), 2, d["warn"])                             # the trend, and the function nobody knows

    def test_a_program_full_of_faults_still_gives_a_page(self):
        prj = load_files(dict(seeded.FILES))
        self.assertTrue("<html" in page.build(prj)[0])

    def test_errors_are_plain(self):
        self.assertEqual(run("play", "/no/such/file")[0], 2)
        with self.assertRaises(ValueError):
            page.build(load_files({"readme.txt": "x"}))
        with self.assertRaises(ValueError):
            page.build(small('FUNCTION "F" : Void BEGIN ; END_FUNCTION'), block="Nope")


class ParserFixes(unittest.TestCase):
    def test_a_case_right_inside_a_case(self):
        prj = small('FUNCTION_BLOCK "U" VAR_INPUT a : Int; END_VAR VAR_OUTPUT b : Int; END_VAR BEGIN CASE #a OF 1: CASE #b OF 0: #b := 5; 1..3, -2: #b := 6; END_CASE; 2: #b := 7; END_CASE; END_FUNCTION_BLOCK')
        plc = prj.plcs["P"]
        self.assertEqual(plc.block("U").networks[0].errors, [])
        u = sim.Unit(plc, Analysis(plc), "U")
        u.data["a"] = 1
        u.scan(100)
        self.assertEqual(u.data["b"], 5)

    def test_start_values_of_a_table(self):
        prj = small('DATA_BLOCK "D" VAR t : Array[0..1, 1..3] of Int := [1, 2, 3, 4(9)]; END_VAR BEGIN END_DATA_BLOCK\nFUNCTION_BLOCK "U" VAR_OUTPUT x : Int; y : Int; END_VAR BEGIN #x := "D".t[0, 3]; #y := "D".t[1, 1]; END_FUNCTION_BLOCK')
        plc = prj.plcs["P"]
        self.assertTrue(sim.run_tests(plc, 'unit U\ntest "x"\n run 1 scan\n expect x = 3 and y = 9')[0].ok)


# Random clicks, then: does going back give exactly the same state, and does the recorded test pass in sim.py?
CLICKS = """([seed, count]) => {
  let r = seed; const R = n => { r = (r * 1103515245 + 12345) % 2147483648; return Math.floor(r / 65536) % n; };
  sim.pause(); sim.reset(); sim.step(1);
  const F = sim.P.F, state = () => { let a = 0; for (let i = 0; i < F.length; i++) a = (a * 31 + Math.round(F[i] * 1000)) % 1000000007; return a + sim.P.S.join('|') + sim.now(); };
  const ins = sim.D.io.filter(x => x.w === 'in'), seen = [];
  for (let i = 0; i < count; i++) {
    if (R(4) === 0) { const x = ins[R(ins.length)]; sim.set(x.n, x.k === 'b' ? R(2) : R(27648)); }
    if (R(5) === 0) sim.set(['StationData.startCmd', 'StationData.resetCmd', 'StationData.stopCmd'][R(3)], 1);
    sim.step(1 + R(5)); seen.push([sim.now(), state()]);
  }
  let wrong = 0;
  for (let q = 0; q < 30; q++) { const [n, x] = seen[R(seen.length)]; sim.goto(n); if (state() !== x) wrong++; }
  const [n, x] = seen[seen.length - 1];
  sim.goto(n); const text = sim.saveTest(); if (state() !== x) wrong++;
  document.getElementById('box').close();
  return [wrong, text];
}"""


@unittest.skipUnless(sync_playwright and CHROME, "needs Chrome and playwright")
class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=shutil.which(CHROME), args=["--no-sandbox"])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.dir.cleanup()

    def open(self, html, **k):
        path = os.path.join(self.dir.name, self.id().split(".")[-1] + ".html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        self.errors = []
        p = self.browser.new_context(**{"viewport": {"width": 1400, "height": 900}, **k}).new_page()
        p.on("pageerror", lambda e: self.errors.append(str(e)))
        p.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        p.goto("file://" + path)
        self.until(p, "!!window.sim")
        self.addCleanup(lambda: self.assertEqual(self.errors, []))
        return p

    def until(self, p, js):
        for _ in range(300):                 # the page forbids eval, so playwright can't wait by itself
            if p.evaluate(js):
                return
            p.wait_for_timeout(50)
        self.fail("never happened: " + js)

    def test_a_batch_from_the_screen(self):
        p = self.open(page.build(load(STATION))[0])
        p.get_by_role("button", name="Start", exact=True).click()
        p.locator("#bar select").select_option("50")
        self.until(p, "sim.get('StationData.batches') === 1")

    def test_back_in_time_and_recorded_tests_are_exact(self):
        prj = load(STATION)
        p = self.open(page.build(prj)[0])
        for seed in (1, 2, 3):
            wrong, text = p.evaluate(CLICKS, [seed, 100])
            self.assertEqual(wrong, 0)
            for r in sim.run_tests(prj.plcs["PLC_1"], text):
                self.assertTrue(r.ok, f"{r.error}\n{text}")

    def test_why_goes_back_to_the_inputs(self):
        p = self.open(page.build(load(STATION))[0])
        ends = "() => sim.bottom(sim.why('valveACmd')).map(x => x.name || x.text)"
        p.evaluate("sim.pause(); sim.set('safetyOk', 0); sim.step(2)")
        self.assertEqual(set(p.evaluate(ends)), {"startPb", "safetyOk"})
        p.evaluate("sim.set('safetyOk', 1); sim.step(1); sim.set('startPb', 1); sim.step(2)")
        self.assertEqual(p.evaluate("sim.get('valveACmd')"), 1)

    def test_every_block_can_be_opened(self):
        real = os.path.join(HERE, "real")
        for src in [STATION, TEMPLATES] + [os.path.join(real, f) for f in sorted(os.listdir(real)) if f.endswith(".s7dcl")]:
            p = self.open(page.build(load(src))[0])
            p.locator("[data-go=program]:visible").first.click()
            pick = p.locator("#program select").first
            for v in pick.locator("option").evaluate_all("xs => xs.map(x => x.value)"):
                pick.select_option(v)
                p.wait_for_timeout(80)
                self.assertGreater(p.locator("#program .net").count(), 0)

    def test_stop_says_where(self):
        p = self.open(page.build(small('FUNCTION_BLOCK "U" VAR_INPUT a : Int := 1; END_VAR VAR t : Array[1..3] of Int; END_VAR\nBEGIN\n#t[#a] := 1;\nEND_FUNCTION_BLOCK'))[0])
        p.evaluate("sim.set('a', 9); sim.step(1)")
        self.assertIn("array index 9 is outside 1..3, in U, line 3", p.locator("#stop").inner_text())

    def test_phone(self):
        p = self.open(page.build(load(STATION))[0], viewport={"width": 375, "height": 720}, is_mobile=True, has_touch=True)
        for name in ("IO", "Screen", "Program", "Trend", "Why?", "Watch"):
            p.locator("#foot button", has_text=name).tap()
            p.wait_for_timeout(60)
            self.assertEqual(p.evaluate("document.documentElement.scrollWidth"), 375, name)


if __name__ == "__main__":
    unittest.main()
