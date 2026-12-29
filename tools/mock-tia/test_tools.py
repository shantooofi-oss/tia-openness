"""Runs TiaExport and SDBuild against the mock TIA.   python3 test_tools.py   (Linux with dotnet and mono)"""
import glob
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = tempfile.mkdtemp()

NEW_FB = '@@@ PLC_1/01_New.scl\nTYPE "typeNew"\nSTRUCT\n a : Bool;\nEND_STRUCT;\nEND_TYPE\nFUNCTION_BLOCK "NewBlock"\nBEGIN\n;\nEND_FUNCTION_BLOCK\n'
OLD_FB = '@@@ PLC_1/MotorControl.s7dcl\n{\n    S7_Version := "0.2"\n}\nFUNCTION_BLOCK "MotorControl"\n// NEW\nEND_FUNCTION_BLOCK\n'


def setUpModule():
    subprocess.run([os.path.join(HERE, "build.sh"), BIN], check=True, stdout=subprocess.DEVNULL)


class Tools(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)

    def run_tool(self, exe, *args, mode="", job=None):
        if job is not None:
            path = os.path.join(self.home.name, "job.txt")
            with open(path, "w") as f:
                f.write(job)
            args = (args[0], path) + args[1:]
        r = subprocess.run(["mono", os.path.join(BIN, exe)] + list(args), capture_output=True, text=True, timeout=60,
                           env={**os.environ, "HOME": self.home.name, "MOCK_TIA": mode})
        return r.returncode, r.stdout + r.stderr

    def files(self, pattern):
        return glob.glob(os.path.join(self.home.name, "Openness", pattern), recursive=True)

    def untouched(self, text):
        self.assertIn("Nothing was changed", text)
        for word in ("[mock] created", "[mock] replaced", "[mock] type", "SAVED"):
            self.assertNotIn(word, text)

    # ---------- constants ----------
    CONST = '@@@ PLC_1/constants.txt\nSizes | TANK_LAST | Int | 9\n@@@ PLC_1/01_D.scl\nDATA_BLOCK "TankData"\nVAR\n a : Array[0.."TANK_LAST"] of Bool;\nEND_VAR\nBEGIN\nEND_DATA_BLOCK\n'
    HW = '@@@ hardware.txt\nStation | PLC_1 | OrderNumber:6ES7 512-1CK01-0AB0/V2.9\n'

    def test_constants_come_before_the_blocks(self):
        for job, how in ((self.CONST, "add"), (self.HW + self.CONST, "build")):
            code, text = self.run_tool("SDBuild.exe", how, job=job, mode="none" if how == "build" else "")
            self.assertEqual(code, 0, text)
            self.assertLess(text.index("[mock] const TANK_LAST = 9"), text.index("[mock] created TankData"))

    def test_refused_constants_become_numbers(self):
        code, text = self.run_tool("SDBuild.exe", "add", job=self.CONST, mode="noconst")
        self.assertEqual(code, 0, text)
        self.assertIn("not allowed here", text)
        self.assertIn("[mock] created TankData", text)
        with open(self.files("Jobs/*/PLC_1_numbers/01_D.scl")[0], encoding="utf-8-sig") as f:
            self.assertIn("Array[0..9]", f.read())

    # ---------- HMI screens ----------
    def test_hmi_builds_every_kind_of_item(self):
        spec = """prefix | Gen_
click | View_click
pagetag | View_page
tag | View_click | View.click
tag | View_page | View.page
screen | Plant | 1280 | 800
page | all
rect | Back | 0 | 0 | 1280 | 800 | #E6E9EC | 8
page | 2
button | Go | 10 | 10 | 100 | 50 | Go | 7 | 16
label | Name | 10 | 80 | 100 | 20 | View_page
set | Go | BackColor | #112233
dyn | Back | BackColor | View_page | 0..1=#FFFFFF ; 2..9=#000000
dyn | Back | Height | View_page
start | Plant
"""
        code, text = self.run_tool("SDBuild.exe", "hmi", job=spec)
        self.assertEqual(code, 0, text)
        self.assertIn("9 OK, 0 failed", text)
        code, text = self.run_tool("SDBuild.exe", "hmi", job=spec + "rect | Bad | 1 | 1 | 1 | 1 | nocolor\nset | Nope | Left | 3\n")
        self.assertEqual(code, 2)
        self.assertIn("2 failed", text)

    # ---------- cards ----------
    CARDS = "# comment\nPLC_1 | DI_1 | 6ES7 521-1BL00-0AB0 | 200 | -\nPLC_1 | DQ_1 | 6ES7 522-1BL01-0AB0 | - | 200\nPLC_1 | AI_1 | 6ES7 531-7MH00-0AB0 | 300 | - | 4-20mA\n"

    def test_cards_take_free_slots_and_the_newest_firmware(self):
        code, text = self.run_tool("SDBuild.exe", "cards", job=self.CARDS)
        self.assertEqual(code, 0, text)
        for want in ("0AB0/V2.10  slot 3", "slot 4", "slot 5", "input start address 200", "output start address 200", "input start address 300", "1 channels on 4..20 mA", "NOT saved"):
            self.assertIn(want, text)
        self.assertNotIn("SAVED", text)

    def test_cards_dry_run_and_problems(self):
        code, text = self.run_tool("SDBuild.exe", "cards", "--dry", job=self.CARDS)
        self.assertEqual(code, 0, text)
        self.assertIn("WOULD ADD  DI_1", text)
        self.assertNotIn("  added", text)
        code, text = self.run_tool("SDBuild.exe", "cards", job=self.CARDS, mode="fulladdr")
        self.assertEqual(code, 2)
        self.assertIn("stayed 0 instead of 200", text)
        code, text = self.run_tool("SDBuild.exe", "cards", job="PLC_1 | X | 6ES7 999-0AA00-0AA0 | - | -\n")
        self.assertEqual(code, 2)
        self.assertIn("isn't in this TIA's hardware catalog", text)

    # ---------- add ----------
    def test_new_blocks_go_in_and_nothing_is_saved(self):
        code, text = self.run_tool("SDBuild.exe", "add", job=NEW_FB + "@@@ PLC_1/tags.txt\nDefault tag table | startPb | Bool | %I0.0\nMotors | runCmd | Bool | %Q0.0\n")
        self.assertEqual(code, 0, text)
        for want in ("[mock] created NewBlock", "[mock] type typeNew", "tags: 1 created", "NOT saved"):
            self.assertIn(want, text)
        self.assertNotIn("SAVED", text)

    def test_dry_run_changes_nothing(self):
        code, text = self.run_tool("SDBuild.exe", "add", "--dry", job=NEW_FB)
        self.assertEqual(code, 0)
        self.assertIn("NEW      block NewBlock", text)
        self.untouched(text)

    def test_existing_block_stops_without_replace(self):
        code, text = self.run_tool("SDBuild.exe", "add", job=NEW_FB + OLD_FB)
        self.assertEqual(code, 3)
        self.assertIn("REPLACE  block MotorControl  (FB 5, folder Motors)", text)
        self.untouched(text)

    def test_replace_backs_up_and_keeps_the_folder(self):
        code, text = self.run_tool("SDBuild.exe", "add", "--replace", job=OLD_FB)
        self.assertEqual(code, 0, text)
        self.assertIn("[mock] replaced MotorControl in Motors", text)
        saved = self.files("Backups/**/MotorControl.s7dcl")
        self.assertEqual(len(saved), 1)
        with open(saved[0]) as f:
            self.assertIn("OLD", f.read())

    def test_no_backup_no_change(self):
        code, text = self.run_tool("SDBuild.exe", "add", "--replace", job=OLD_FB, mode="nobackup")
        self.assertEqual(code, 3)
        self.untouched(text)

    def test_failsafe_blocks_are_refused(self):
        code, text = self.run_tool("SDBuild.exe", "add", "--replace", job=OLD_FB, mode="failsafe")
        self.assertEqual(code, 3)
        self.assertIn("fail-safe", text)
        self.untouched(text)

    def test_two_open_projects_are_refused(self):
        code, text = self.run_tool("SDBuild.exe", "add", job=NEW_FB, mode="two")
        self.assertEqual(code, 1)
        self.assertNotIn("[mock]", text)

    def test_tag_with_another_address_stops(self):
        code, text = self.run_tool("SDBuild.exe", "add", job=NEW_FB + "@@@ PLC_1/tags.txt\nx | startPb | Bool | %I5.5\n")
        self.assertEqual(code, 3)
        self.assertIn("%I0.0 in the project but Bool %I5.5", text)
        self.untouched(text)

    def test_wrong_flag_and_path_escape(self):
        self.assertEqual(self.run_tool("SDBuild.exe", "add", "--replce", job=NEW_FB)[0], 1)
        code, text = self.run_tool("SDBuild.exe", "add", job="@@@ ../../evil.scl\nx\n")
        self.assertEqual(code, 1)
        self.assertIn("leaves the job folder", text)

    def test_the_template_library_goes_in(self):
        job = subprocess.run([sys.executable, "-m", "tiaplc", "pack", os.path.join(ROOT, "..", "templates", "blocks")], cwd=os.path.join(ROOT, "tiaplc"),
                             capture_output=True, text=True, check=True).stdout
        code, text = self.run_tool("SDBuild.exe", "add", job=job)
        self.assertEqual(code, 0, text)
        for b in ("MotorStarter", "MotorReversing", "AnalogInput", "BatchSequence"):
            self.assertIn("created " + b, text)

    def test_build_still_makes_a_new_project(self):
        code, text = self.run_tool("SDBuild.exe", "build", job="@@@ hardware.txt\nS | PLC_1 | OrderNumber:6ES7 512-1CK01-0AB0/V2.9\n" + NEW_FB, mode="none")
        self.assertEqual(code, 0, text)
        self.assertIn("BUILD OK", text)

    # ---------- export ----------
    def test_export_has_everything_and_changes_nothing(self):
        code, text = self.run_tool("TiaExport.exe")
        self.assertEqual(code, 0, text)
        self.assertNotIn("SAVED", text)
        for f in ("*/hardware.txt", "*/PLC_1/Motors/MotorControl.s7dcl", "*/PLC_1/Unit_Line/UnitBlock.s7dcl", "*/HMI_HMI_RT_1/screens/InGroup.txt",
                  "*/HMI_HMI_RT_1/DiscreteAlarms.txt", "*/settings/channels.txt"):
            self.assertTrue(self.files("Reviews/" + f), f)
        with open(self.files("Reviews/*/PLC_1/constants.txt")[0]) as f:
            self.assertEqual(f.read().strip(), "Default tag table | LINE_LAST | Int | 3")
        with open(self.files("Reviews/*/settings/PLC_1_cpu.txt")[0]) as f:
            cpu = f.read()
        self.assertIn("PutGetAllowed | False", cpu)
        self.assertIn("no protection is set", cpu)
        self.assertNotIn("hunter2", cpu)
        with open(self.files("Reviews/*/settings/channels.txt")[0]) as f:
            self.assertIn("OperatingRange=11", f.read())
        with open(self.files("Reviews/*/HMI_HMI_RT_1/screens/InGroup.txt")[0]) as f:
            self.assertIn("look: BackColor=#FF2E9E5B | ForeColor=#00000000 | BorderWidth=2 | Font.Size=18 | Font.Weight=Bold", f.read())
        zips = self.files("Reviews/*.zip")
        self.assertEqual(len(zips), 1)
        r = subprocess.run([sys.executable, "-m", "tiaplc", "review", zips[0]], cwd=os.path.join(ROOT, "tiaplc"), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("settings/channels.txt", r.stdout)
        page = os.path.join(self.home.name, "play.html")
        r = subprocess.run([sys.executable, "-m", "tiaplc", "play", zips[0], "-o", page], cwd=os.path.join(ROOT, "tiaplc"), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("2 screen(s)", r.stderr)


if __name__ == "__main__":
    unittest.main()
