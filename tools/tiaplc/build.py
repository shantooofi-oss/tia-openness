"""Makes the generated files:
  tiaplc.pyz                          the whole tool in one file, easy to upload to any AI chat
  templates/prove-templates.job.txt   every template plus a demo program, for one compile in TIA
  docs/checks.md                      the list of checks
  docs/guidelines-template.md         an empty guidelines file
  examples/demo_program_map.md        what 'explain' gives for the demo program
  examples/mixing-station/play.html   the simulator page of the mixing station, ready to open

python build.py          write them
python build.py --check  fail if they're out of date (used by CI)
"""
import base64
import io
import os
import re
import shutil
import sys
import tempfile
import zipfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATES = os.path.join(HERE, "..", "..", "templates")
STATION = os.path.join(HERE, "..", "..", "examples", "mixing-station")
sys.path.insert(0, HERE)
from tiaplc import cli, explain, guidelines, page, DISCLAIMER  # noqa: E402
from tiaplc.project import load  # noqa: E402


def pyz():
    buf = io.BytesIO()
    buf.write(b"#!/usr/bin/env python3\n")
    with zipfile.ZipFile(buf, "a", zipfile.ZIP_DEFLATED) as z:
        files = {"__main__.py": "import sys\nfrom tiaplc.cli import main\nsys.exit(main())\n"}
        for n in sorted(os.listdir(os.path.join(HERE, "tiaplc"))):
            if n.endswith((".py", ".js", ".css", ".html")):
                with open(os.path.join(HERE, "tiaplc", n), encoding="utf-8") as f:
                    files["tiaplc/" + n] = f.read()
        for n, text in files.items():
            info = zipfile.ZipInfo(n, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, text)
    return buf.getvalue()


def job():
    with tempfile.TemporaryDirectory() as d:
        shutil.copytree(os.path.join(TEMPLATES, "demo"), d, dirs_exist_ok=True)
        for n in os.listdir(os.path.join(TEMPLATES, "blocks")):
            shutil.copy(os.path.join(TEMPLATES, "blocks", n), os.path.join(d, "PLC_1"))
        out = os.path.join(d, "job.txt")
        old, sys.stdout = sys.stdout, io.StringIO()
        try:
            cli.main(["pack", d, "-o", out])
        finally:
            sys.stdout = old
        with open(out, encoding="utf-8") as f:
            text = f.read().split("\n", 1)[1]
    return ("Every template and a demo program that calls them. Build it with:  SDBuild build prove-templates.job.txt\n" + text).encode()


def content(data):
    """What's inside, so another Python's zip compression doesn't count as a change."""
    if data[:9] == b"<!DOCTYPE":
        return re.sub(rb'PACKED = "([^"]+)"', lambda m: zlib.decompress(base64.b64decode(m.group(1))), data.replace(b"\r\n", b"\n"))
    if data[:2] != b"#!":
        return data.replace(b"\r\n", b"\n")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n: z.read(n).replace(b"\r\n", b"\n") for n in z.namelist()}


if __name__ == "__main__":
    stale = []
    repo = os.path.join(HERE, "..", "..")
    made = job()
    with tempfile.TemporaryDirectory() as d:
        demo = os.path.join(d, "Template demo.txt")
        with open(demo, "wb") as f:
            f.write(made)
        program_map = (explain.program_map(load(demo)).rstrip("\n") + "\n\n> " + DISCLAIMER + "\n").encode()
    for path, data in ((os.path.join(HERE, "tiaplc.pyz"), pyz()), (os.path.join(TEMPLATES, "prove-templates.job.txt"), made),
                       (os.path.join(repo, "docs", "checks.md"), cli.do_rules(None)[1].encode()),
                       (os.path.join(repo, "docs", "guidelines-template.md"), guidelines.TEMPLATE.encode()),
                       (os.path.join(repo, "examples", "demo_program_map.md"), program_map),
                       (os.path.join(STATION, "play.html"), page.build(load(STATION))[0].encode())):
        if "--check" in sys.argv:
            have = open(path, "rb").read() if os.path.exists(path) else b""
            if not have or content(have) != content(data):
                stale.append(os.path.relpath(path, repo))
        else:
            with open(path, "wb") as f:
                f.write(data)
            print("Wrote", os.path.normpath(path))
    if stale:
        sys.exit("Out of date: " + ", ".join(stale) + ". Run: python tools/tiaplc/build.py")
