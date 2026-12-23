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
        with open(self.files("Reviews/*/settings/PLC_1_cpu.txt")[0]) as f:
            cpu = f.read()
        self.assertIn("PutGetAllowed | False", cpu)
        self.assertIn("no protection is set", cpu)
        self.assertNotIn("hunter2", cpu)
        with open(self.files("Reviews/*/settings/channels.txt")[0]) as f:
            self.assertIn("OperatingRange=11", f.read())
        zips = self.files("Reviews/*.zip")
        self.assertEqual(len(zips), 1)
        r = subprocess.run([sys.executable, "-m", "tiaplc", "review", zips[0]], cwd=os.path.join(ROOT, "tiaplc"), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("settings/channels.txt", r.stdout)


if __name__ == "__main__":
    unittest.main()
