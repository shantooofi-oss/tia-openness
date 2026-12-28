"""The manual: does it catch text that doesn't match the program, and does it come out right on paper."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from test_play import CHROME, STATION, run, sync_playwright
from tiaplc import draw, manual
from tiaplc.project import load

with open(os.path.join(STATION, "manual.md"), encoding="utf-8") as f:
    TEXT = f.read()


def made(text):
    m = manual.Manual(load(STATION), text, STATION)
    return m, m.html()


def short(*parts):
    return "---\ntitle: Test\n---\n\n" + "\n".join(parts) + "\n"


STEPS = re.search(r"```steps MixSequence\n.*?```", TEXT, re.S).group(0)


class Checks(unittest.TestCase):
    def wrong(self, *parts):
        return "\n".join(made(short(*parts))[0].wrong)

    def test_the_example_matches_its_program(self):
        m, page = made(TEXT)
        self.assertEqual(m.wrong, [])
        self.assertNotIn("???", page)
        self.assertIn("9 of 9 alarms", m.report())
        self.assertNotIn("nobody", "".join(m.gaps))
        self.assertIn("1&nbsp;min&nbsp;30&nbsp;s", page)

    def test_steps_are_compared_both_ways(self):
        self.assertEqual(self.wrong(STEPS), "")
        self.assertIn("also goes from STATE_FILL_A (10) to STATE_FILL_B (20)", self.wrong(re.sub(r"-> 20 .*\n", "", STEPS)))
        self.assertIn("never goes from 10 to 30", self.wrong(STEPS.replace("-> 20 |", "-> 30 |")))
        self.assertIn("step STATE_MIX (30) of MixSequence isn't in the manual", self.wrong(re.sub(r"30 \| Mix .*\n-> 40.*\n", "", STEPS)))
        self.assertIn("has no step 50", self.wrong(STEPS.replace("\n40 | Drain", "\n50 | Rinse | Water runs.\n40 | Drain")))
        self.assertIn("any but 0 -> 90", self.wrong(STEPS.replace("any but 0 ->", "any ->")))
        self.assertIn("goes back to the step it came from", self.wrong(re.sub(r"-> back.*\n", "", STEPS)))

    def test_names_and_numbers_have_to_exist(self):
        self.assertIn("no [Go] on the screens", self.wrong("Press [Go]."))
        self.assertIn("NOPE", self.wrong("It takes {{MixSequence.NOPE}}."))
        self.assertIn("nothing.here", self.wrong("It takes {{nothing.here}}."))
        self.assertIn("points to #nowhere", self.wrong("## A", "See [B](#nowhere)."))
        self.assertIn("no output wrongTag", self.wrong("```io outputs", "wrongTag | x", "```"))
        self.assertEqual(self.wrong("Press [Start]. It takes {{InstValveA.travelTime}} and {{StationData.levelConfig.limitHighHigh}} liters."), "")

    def test_a_run_that_fails_stops_it_and_names_the_line(self):
        w = self.wrong("## A", "```run x", '"startPb" = true', "run 1s", 'expect "drainCmd"', "```")
        self.assertIn("line 9: expected", w)

    def test_an_alarm_text_has_to_come_up_in_its_run(self):
        go = ("```run idle", "run 1s", "```", "```alarms")
        self.assertIn("never came up in run 'idle'", self.wrong(*go, '"Draining" | a | b | c | run: idle', "```"))
        self.assertIn("has no text 'Exploding'", self.wrong(*go, '"Exploding" | a | b | c | run: idle', "```"))
        self.assertEqual(self.wrong(*go, '"Ready for a *" | a | b | c | run: idle', "```"), "")

    def test_limits_are_tried_out(self):
        _, page = made(short("```settings", "A | StationData.litersA | liters | x", "B | StationData.levelConfig.limitHigh | liters | x", "```"))
        self.assertIn("10 to 90 liters", page)
        self.assertIn("no limit", page)

    def test_what_is_missing_is_said(self):
        m, _ = made(short("```run idle", "moment now", "```", "```screen MixingStation at idle/now", "Tank | The tank.", "```", "???"))
        gaps = "\n".join(m.gaps)
        for x in ("Start can be pressed", "sequence in MixSequence isn't", "still to write", "texts of the program not mentioned"):
            self.assertIn(x, gaps)

    def test_text_is_only_text(self):
        _, page = made(short('A <script>alert(1)</script> & <b>"x"</b>'))
        self.assertIn("&lt;script&gt;alert(1)", page)

    def test_draft_can_be_filled_in(self):
        code, text, _ = run("manual", STATION, "--draft")
        self.assertEqual(code, 0)
        for x in ("```steps MixSequence", "side 90 | STATE_HELD", "-> back", "any -> 90", "tankLevelRaw |", "StationData.litersA"):
            self.assertIn(x, text)

    def test_command_makes_nothing_from_a_wrong_text(self):
        with tempfile.TemporaryDirectory() as d:
            src, out = os.path.join(d, "manual.md"), os.path.join(d, "m.html")
            with open(src, "w", encoding="utf-8") as f:
                f.write(short("Press [Nothing]."))
            code, text, _ = run("manual", STATION, src, "-o", out)
            self.assertEqual((code, os.path.exists(out)), (1, False))
            self.assertIn("No manual made", text)

    def test_last_time_stays_on_the_picture(self):
        svg = draw.trend([{"kind": "bit", "name": "x", "points": [(0, True)]}], 182)
        self.assertRegex(svg, r'<text x="699"[^>]*text-anchor:end[^>]*>180 s<')

    def test_readable_on_any_color(self):
        self.assertEqual([draw.color(c)[1] for c in ("#005387", "#ffcc00", "#000000", "#ffffff")], ["#ffffff", "#000000", "#ffffff", "#000000"])


LAYOUT = """() => [...document.querySelectorAll('.sheet:not(.cover)')].map((s, k) => {
  const m = s.querySelector('main'), box = m.getBoundingClientRect(), last = m.lastElementChild;
  return { no: +s.querySelector('footer b').textContent, over: [...m.querySelectorAll('*')].filter(e => { const r = e.getBoundingClientRect(); return r.bottom > box.bottom + 1 || r.right > box.right + 1.5; }).length,
           empty: !m.children.length, ends: last ? last.tagName : '' } })"""


@unittest.skipUnless(CHROME and sync_playwright, "needs Chrome and playwright")
class Pages(unittest.TestCase):
    def open(self, text):
        with tempfile.TemporaryDirectory() as d, sync_playwright() as p:
            path = os.path.join(d, "m.html")
            with open(path, "w", encoding="utf-8") as f:
                f.write(made(text)[1])
            b = p.chromium.launch(executable_path=shutil.which(CHROME), args=["--no-sandbox"])
            page = b.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto("file://" + path)
            page.wait_for_selector("html[data-ready]", timeout=20000)
            out = page.evaluate(LAYOUT), page.evaluate("() => [...document.querySelectorAll('.toc a')].map(a => [a.querySelector('b').textContent, document.querySelector(a.hash).closest('.sheet').querySelector('footer b').textContent])"), \
                page.evaluate("() => document.body.innerText")
            b.close()
        self.assertEqual(errors, [])
        return out

    def good(self, pages):
        self.assertEqual([p["no"] for p in pages], list(range(2, len(pages) + 2)))
        for p in pages:
            self.assertEqual((p["over"], p["empty"]), (0, False), p)
            self.assertNotIn(p["ends"], ("H2", "H3", "H4"), p)

    def test_nothing_runs_off_a_page_and_the_contents_are_right(self):
        pages, toc, _ = self.open(TEXT)
        self.good(pages)
        self.assertGreater(len(toc), 10)
        for says, is_ in toc:
            self.assertEqual(says, is_)

    def test_long_tables_and_lists_go_on_over_pages(self):
        rows = [f"| {k} | " + "word " * (k % 40) + "|" for k in range(150)]
        pages, _, text = self.open(short("## A", "| No | Text |", "|---|---|", *rows, "", *[f"{k}. item{k}x" for k in range(1, 120)], "", "### B", "", *["a paragraph " * 60 + "\n"] * 12))
        self.good(pages)
        self.assertEqual([k for k in range(1, 120) if f"item{k}x" not in text], [])
        self.assertEqual(len(re.findall(r"^No\tText", text, re.M)) + len(re.findall(r"^No\s*$", text, re.M)) > 1, True)

    def test_pdf(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "m.pdf")
            code, text, _ = run("manual", STATION, os.path.join(STATION, "manual.md"), "-o", out)
            self.assertEqual(code, 0, text)
            if not os.path.exists(out):
                self.skipTest("no browser to print with")
            with open(out, "rb") as f:
                self.assertEqual(f.read(5), b"%PDF-")
            if shutil.which("pdfinfo"):
                info = subprocess.run(["pdfinfo", out], capture_output=True, text=True).stdout
                self.assertRegex(info, r"Pages:\s+1\d\b")
                self.assertIn("612 x 792", info)


if __name__ == "__main__":
    unittest.main()
