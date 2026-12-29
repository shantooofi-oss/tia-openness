"""Command line of tiaplc. Runs anywhere Python 3.8+ runs, with nothing to install."""
import argparse
import glob
import json
import os
import re
import sys

from . import DISCLAIMER, __version__, checks, explain, guidelines
from .analysis import Analysis
from .project import all_members, load, read_files

HELP = """
examples:
  python tiaplc.pyz review  MyProject_20261214.zip -o review_draft.md
  python tiaplc.pyz explain MyProject_20261214.zip -o program_map.md
  python tiaplc.pyz why     MyProject_20261214.zip "ConveyorDb.runCmd"
  python tiaplc.pyz diff    old.zip new.zip
  python tiaplc.pyz check   MyNewBlocks/
  python tiaplc.pyz test    MyNewBlocks/
  python tiaplc.pyz play    MyProject_20261214.zip -o play.html
  python tiaplc.pyz manual  MyProject.zip manual.md -o manual.pdf
  python tiaplc.pyz pack    MyNewBlocks/ -o MyJob.txt --plc PLC_1
  python tiaplc.pyz guidelines --new -o my-guidelines.md
  python tiaplc.pyz guidelines my-guidelines.md
"""


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tiaplc", description="Review, explain and test Siemens PLC code outside TIA Portal.",
                                 epilog=HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"tiaplc {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="command")

    def cmd(name, text):
        p = sub.add_parser(name, help=text, description=text)
        p.add_argument("-o", "--out", help="write to this file instead of the screen")
        return p

    def rules_arg(p):
        p.add_argument("-g", "--guidelines", help="your company's guidelines file (default: finds my-guidelines.md, 'none' = only faults)")
    p = cmd("review", "find faults and breaks of your company's guidelines in an export")
    p.add_argument("input")
    rules_arg(p)
    p.add_argument("--only", help="only these checks, e.g. FLT,HMI-03")
    p.add_argument("--json", action="store_true", help="JSON instead of a report")
    p = cmd("explain", "map of the program: call tree, sequences, IO list, logic of every block")
    p.add_argument("input")
    p.add_argument("--short", action="store_true", help="leave out the logic of each network")
    p = cmd("why", "what turns a signal on or off, traced back to the inputs")
    p.add_argument("input")
    p.add_argument("signal", help='tag, Db.member, or Block/localName')
    p.add_argument("--depth", type=int, default=3)
    p = cmd("diff", "what changed between two exports")
    p.add_argument("input")
    p.add_argument("new")
    p = cmd("check", "check new code before it goes into TIA")
    p.add_argument("input")
    rules_arg(p)
    p.add_argument("--strict", action="store_true", help="fail on guideline recommendations too")
    p = cmd("test", "run .plctest files against the code in the simulator")
    p.add_argument("input")
    p.add_argument("tests", nargs="*", help="test files or folders (default: the ones next to the code)")
    p.add_argument("--seed", type=int, help="random seed for fuzz tests")
    p.add_argument("--show", action="store_true", help="print what happened in every test: inputs, outputs and sequence states over time")
    p.add_argument("--machine", help="what the machine does with the outputs, for tests that say 'machine' (default: machine.txt in the files)")
    p = cmd("play", "make a web page that runs the program: IO, screens, live ladder and SCL, why is it off")
    p.add_argument("input", nargs="+", help="an export, a job file or a folder. More files go on top, for example an SDBuild screen file")
    p.add_argument("--plc", help="which PLC, when there's more than one")
    p.add_argument("--block", help="run one FB or FC on its own")
    p.add_argument("--machine", help="what the machine does with the outputs (default: machine.txt in the files, else guessed from the tag names)")
    p.add_argument("--scan", type=int, default=100, help="scan time in ms (default 100)")
    p = cmd("manual", "make the customer's manual as a PDF: manual.md has the words, the pictures and numbers come from the program")
    p.add_argument("input", nargs="+", help="an export, a job file or a folder, and manual.md. More files go on top, for example an SDBuild screen file")
    p.add_argument("--draft", action="store_true", help="write a first manual.md with everything the program knows, and ??? where somebody has to write")
    p.add_argument("--machine", help="what the machine does with the outputs (default: machine.txt in the files)")
    p = cmd("pack", "bundle a folder of blocks into one SDBuild job file")
    p.add_argument("input")
    p.add_argument("--plc", default="PLC_1", help="PLC name for blocks that aren't in a PLC folder")
    p = cmd("guidelines", "check your company's guidelines file, or make an empty one")
    p.add_argument("input", nargs="?", help="the file (default: finds my-guidelines.md)")
    p.add_argument("--new", action="store_true", help="write an empty guidelines file to fill in")
    p = cmd("rules", "list every check")
    a = ap.parse_args(argv)
    try:
        code, text = globals()["do_" + a.cmd](a)
        if a.cmd in ("review", "explain", "why", "diff", "check", "test") and not getattr(a, "json", False) and code != 2:
            text = text.rstrip("\n") + "\n\n" + ("> " if a.cmd in ("review", "explain", "diff") else "") + DISCLAIMER + "\n"
    except FileNotFoundError as e:
        code, text = 2, f"Not found: {e.filename}\n"
    except (OSError, ValueError) as e:
        code, text = 2, f"Error: {e}\n"
    if a.out and code != 2:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"Wrote {a.out}")
    else:
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
        sys.stdout.write(text)
    return code


def company_rules(a):
    folder = a.input if os.path.isdir(a.input) else os.path.dirname(os.path.abspath(a.input))
    return guidelines.get(a.guidelines, near=folder)


def load_checked(path):
    if not os.path.exists(path):
        raise FileNotFoundError(2, "", path)
    prj = load(path)
    if not any(p.blocks or p.types for p in prj.plcs.values()) and not prj.hmis:
        raise ValueError(f"{path} has no .s7dcl or .scl files in it. Give the TiaExport zip, a job file or a folder with blocks.")
    return prj


# ---------- review ----------
def do_review(a):
    prj = load_checked(a.input)
    only = [x.strip().upper() for x in a.only.split(",")] if a.only else None
    g = company_rules(a)
    found, questions, notes = checks.run(prj, only=only, rules=g)
    if a.json:
        return 0, json.dumps({"project": prj.name, "tool": f"tiaplc {__version__}", "guidelines": g.company if g else None, "disclaimer": DISCLAIMER, "findings": [f.as_dict() for f in found], "questions": questions,
                              "notes": notes, "failed_exports": prj.failed_exports()}, indent=2) + "\n"
    return 0, report(prj, found, questions, notes, g)


def scope_line(prj):
    out = []
    for p in prj.plcs.values():
        n = {k: len(p.ordered(k)) for k in ("OB", "FB", "FC", "DB", "IDB")}
        out.append(f"{p.name}: " + explain.counts((n["OB"], "OB"), (n["FB"], "FB"), (n["FC"], "FC"), (n["DB"] + n["IDB"], "DB"), (len(p.types), "data type"), (len(p.tags), "tag")))
    for h in prj.hmis.values():
        out.append(f"HMI {h.name}: " + explain.counts((len(h.tags), "tag"), (len(h.screens), "screen"), (sum(len(s["items"]) for s in h.screens.values()), "item")))
    return ". ".join(out) + "."


def report(prj, found, questions, notes, g=None):
    n = {s: [f for f in found if f.severity == s] for s in checks.SEVERITIES}
    out = [f"# Review draft: {prj.name}", "",
           f"Made by tiaplc {__version__}. These are the machine-checked findings. The AI still has to confirm them, add what only a reader can see, and write the final report.", "",
           "| Critical | Major | Minor | Info |", "|---|---|---|---|", "| " + " | ".join(str(len(n[s])) for s in checks.SEVERITIES) + " |", "",
           f"**Scope:** {scope_line(prj)}", "",
           guidelines.used(g) + (f" {len(g.by_hand)} of them have to be read for by hand." if g.by_hand else "") if g else f"**{guidelines.MISSING}**", ""]
    bad = prj.failed_exports()
    if bad:
        out += ["**Not exported, so not reviewed:**", ""] + [f"- {x}" for x in bad] + [""]
    for sev in ("Critical", "Major"):
        if n[sev]:
            out += [f"## {sev}", ""]
            for k, f in enumerate(n[sev], 1):
                out += [f"### {sev[0]}{k}. {f.title} ({f.ids})"]
                out += [f"- **Where:** {f.where[0]}"] if len(f.where) == 1 else ["- **Where:**"] + [f"  - {w}" for w in f.where]
                out += [f"- **What:** {f.what} {checks.CHECKS[f.id][3]}", f"- **Fix:** {f.fix}", f"- **Confidence:** {f.confidence}", ""]
    for sev in ("Minor", "Info"):
        if n[sev]:
            out += [f"## {sev}", "", "| # | Check | Where | What | Fix | Confidence |", "|---|---|---|---|---|---|"]
            for k, f in enumerate(n[sev], 1):
                out.append(f"| {sev[0].lower()}{k} | {f.ids} | {explain.md('; '.join(f.where[:4]))} | {explain.md(f.what)} | {explain.md(f.fix)} | {f.confidence} |")
            out.append("")
    safe = [s for p in prj.plcs.values() for s in checks.safety_signals(p)]
    if safe:
        out += ["## Safety-related names in the program", "", ", ".join(safe[:40]), "",
                "> Safety functions must be validated on the machine. This review is not a safety assessment.", ""]
    if g and g.ask:
        out += ["## Rules that can't be seen in an export", "", "Ask the engineer about these:", ""] + [f"- {r.id}: {r.text}" for r in g.ask] + [""]
    if questions:
        out += ["## Questions", ""] + [f"{k}. {q}" for k, q in enumerate(questions, 1)] + [""]
    if notes:
        out += ["## Notes", ""] + [f"- {x}" for x in notes] + [""]
    analog = checks.analog_inputs(prj)
    if analog:
        out += ["## Analog input ranges set in the hardware", "", "Compare these with the scaling in the program (raw limits, broken wire limits).", "",
                "| Station | Module | Slot | Channels |", "|---|---|---|---|"]
        out += [f"| {explain.md(s)} | {explain.md(m)} | {slot} | " + ", ".join(f"{k}: {v}" for k, v in chs.items()) + " |" for s, m, slot, chs in analog] + [""]
    if prj.extra:
        out += ["## Extra files in the export", "", "Read these for the security and module settings: " + ", ".join(sorted(prj.extra)), ""]
    return "\n".join(out)


# ---------- explain, why, diff ----------
def do_explain(a):
    return 0, explain.program_map(load_checked(a.input), full=not a.short)


def do_why(a):
    text = explain.why(load_checked(a.input), a.signal, a.depth)
    return (1 if "Not found in the program" in text else 0), text


def do_diff(a):
    return 0, explain.compare(load_checked(a.input), load_checked(a.new))


# ---------- check ----------
def do_check(a):
    prj = load_checked(a.input)
    g = company_rules(a)
    found, questions, notes = checks.run(prj, partial=True, rules=g)
    skip = {"FLT-20", "FLT-17", "FLT-18"}
    found = [f for f in found if f.id not in skip]
    stop = [f for f in found if f.severity in ("Critical", "Major") and f.confidence in ("Sure", "Likely")]
    out = [f"{f.severity.upper():8} {f.ids}  {'; '.join(f.where[:3])}\n         {f.what}\n         Fix: {f.fix}" for f in found]
    blocks = sum(len(p.blocks) + len(p.types) for p in prj.plcs.values())
    bad = stop or (a.strict and found)
    out.append(f"{blocks} block(s) and type(s) checked: " + ("NOT READY, " if bad else "READY, ") + f"{len(stop)} to fix, {len(found) - len(stop)} to look at.")
    out.append(guidelines.used(g) if g else "NOTE: " + guidelines.MISSING)
    out.append("This isn't a TIA compile. TIA has the last word.")
    return (1 if bad else 0), "\n".join(out) + "\n"


# ---------- test ----------
def do_test(a):
    from . import page, sim
    prj = load_checked(a.input)
    machine = next((t for k, t in prj.sources.items() if page.is_machine(k, t)), None)
    if a.machine:
        with open(a.machine, encoding="utf-8-sig") as f:
            machine = f.read()
    # a job file can carry its own tests (library blocks do). Otherwise they're files next to the code
    tests = [] if a.tests else [(k, t) for k, t in prj.sources.items() if k.lower().endswith(".plctest")]
    if not tests:
        files = []
        for t in a.tests or ([a.input] if os.path.isdir(a.input) else [os.path.dirname(os.path.abspath(a.input))]):
            if os.path.isdir(t):
                files += sorted(glob.glob(os.path.join(t, "**", "*.plctest"), recursive=True))
            elif os.path.exists(t):
                files.append(t)
            else:
                raise FileNotFoundError(2, "", t)
        for f in files:
            with open(f, encoding="utf-8-sig") as fh:
                tests.append((f, fh.read()))
    if not tests:
        return 1, "No .plctest files found. Write one next to the block, see docs/plctest.md.\n"
    out, good, total = [], 0, 0
    for f, text in tests:
        unit = re.search(r"^\s*unit\s+\"?([^\"#\s]+)", text, re.M)
        plc = next((p for p in prj.plcs.values() if unit and p.block(unit.group(1))), next(iter(prj.plcs.values())))
        out.append(os.path.basename(f))
        try:
            results = sim.run_tests(plc, text, a.seed, machine)
        except sim.SimError as e:
            out.append(f"  FAIL  {e}")
            total += 1
            continue
        for r in results:
            total += 1
            good += r.ok
            out.append(f"  {'ok  ' if r.ok else 'FAIL'}  {r.name}" + ("" if r.ok else f"\n        {r.error}"))
            log = getattr(r, "log", [])
            if a.show or not r.ok and log:
                most = 200 if a.show else 8
                out += [f"        ... {len(log) - most} earlier changes" if a.show else "        Before that:"] if len(log) > most or not a.show else []
                out += ["      " + x for x in log[-most:]]
    out.append(f"{good} of {total} tests passed." + ("" if good == total else " NOT READY."))
    return (0 if good == total else 1), "\n".join(out) + "\n"


# ---------- play ----------
def do_play(a):
    from . import page
    for p in a.input:
        if not os.path.exists(p):
            raise FileNotFoundError(2, "", p)
    if not 1 <= a.scan <= 1000:
        raise ValueError("--scan has to be 1 to 1000 ms")
    machine = None
    if a.machine:
        with open(a.machine, encoding="utf-8-sig") as f:
            machine = f.read()
    html, d = page.build(load(*a.input), a.plc, a.block, machine, a.scan)
    a.out = a.out or "play.html"
    say = [f"{d['name']}: {len(d['blocks'])} block(s), {len(d['io'])} input(s) and output(s), {len(d['screens'])} screen(s). Open {a.out} in a browser, on a computer or a phone. It works offline."]
    if d["unit"]:
        say.append(f"It runs {d['unit']} on its own.")
    if d["guessed"]:
        say.append("No machine.txt, so these rules were guessed from the tag names. Check them: " + "; ".join(r["t"] for r in d["rules"]))
    say += [f"Not simulated: {what}" + (f" ({'; '.join(where[:4])})" if where else "") for what, where in d["notes"]] + d["warn"]
    sys.stderr.write("\n".join(say) + "\n")
    return 0, html


# ---------- manual ----------
def do_manual(a):
    from . import manual
    for p in a.input:
        if not os.path.exists(p):
            raise FileNotFoundError(2, "", p)
    words = [p for p in a.input if p.lower().endswith(".md")]
    code = [p for p in a.input if p not in words]
    if not code:
        code = [os.path.dirname(os.path.abspath(words[0]))]
    prj = load(*code)
    if a.draft:
        return 0, manual.draft(prj)
    if len(words) != 1:
        raise ValueError("Give it one manual.md with the words. To start one:  tiaplc manual export.zip --draft -o manual.md")
    machine = None
    if a.machine:
        with open(a.machine, encoding="utf-8-sig") as f:
            machine = f.read()
    with open(words[0], encoding="utf-8-sig") as f:
        m = manual.Manual(prj, f.read(), os.path.dirname(os.path.abspath(words[0])), machine)
    page, out = m.html(), a.out or "manual.pdf"
    a.out = None
    text = m.report()
    if m.wrong:
        return 1, text + "\nNo manual made. Fix what doesn't match first.\n"
    if out.lower().endswith(".pdf") and not manual.pdf(page, out):
        out = out[:-4] + ".html"
        text += "\nNo Chrome or Edge here to make the PDF. Open the HTML file in one and print it to PDF: no margins, background graphics on.\n"
    if not out.lower().endswith(".pdf"):
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(page)
    return 0, text + f"\nWrote {out}\n"


# ---------- pack ----------
def do_pack(a):
    """Puts types first, then blocks in calling order, because SDBuild generates .scl files by name."""
    prj = load_checked(a.input)
    files, _ = read_files(a.input)
    out, warn = [], []
    for k in ("hardware.txt",):
        if k in files:
            out.append((k, files[k]))
    done = {f for f, _ in out}
    for plc in prj.plcs.values():
        folder = plc.name if any(f.startswith(plc.name + "/") for f in files) else a.plc
        if f"{plc.name}/tags.txt" in files:
            out.append((f"{folder}/tags.txt", files[f"{plc.name}/tags.txt"]))
            done.add(f"{plc.name}/tags.txt")
        elif "tags.txt" in files:
            out.append((f"{folder}/tags.txt", files["tags.txt"]))
            done.add("tags.txt")
        if f"{plc.name}/constants.txt" in files:
            out.append((f"{folder}/constants.txt", files[f"{plc.name}/constants.txt"]))
        homes = {}
        for b in list(plc.types.values()) + plc.ordered():
            homes.setdefault(b.path, []).append(b)
        an = Analysis(plc)
        needs = {f: set() for f in homes}
        names = {b.name.lower(): f for f, bs in homes.items() for b in bs}
        for f, bs in homes.items():
            for b in bs:
                used = {t.name.lower() for m in all_members(b) for t in checks.deep_types(m.type) if t.kind == "named"}
                used |= {b.instance_of.lower()} | {x.path.split(".")[0].split("[")[0] for x in an.accesses if x.block is b and x.scope == "G"}
                used |= {c.callee.lower() for c in an.calls if c.caller is b and c.callee}
                needs[f] |= {names[u] for u in used if u in names} - {f}
        order = []

        def visit(f, trail=()):
            if f in order or f in trail:
                return
            for d in sorted(needs[f]):
                visit(d, trail + (f,))
            order.append(f)
        rank = {"UDT": 0, "FC": 1, "FB": 1, "DB": 2, "IDB": 3, "OB": 4}
        for f in sorted(homes, key=lambda f: (min(rank[b.kind] for b in homes[f]), f)):
            visit(f)
        k = 0
        for f in order:
            base = os.path.basename(f)
            if f.lower().endswith(".scl"):
                k += 1
                late = [d for d in needs[f] if d.lower().endswith(".s7dcl")]
                if late:
                    warn.append(f"{base} (SCL) uses {', '.join(os.path.basename(x) for x in late)} (SIMATIC SD). SDBuild makes SCL blocks first, so this can fail. Use SCL for both, or add the .s7dcl block first.")
                out.append((f"{folder}/{k:02d}_{base}", files[f]))
            else:
                out.append((f"{folder}/{base}", files[f]))
                res = f[:-6] + ".s7res"
                if res in files:
                    out.append((f"{folder}/{os.path.basename(res)}", files[res]))
    text = [f"Job made by tiaplc {__version__} from {prj.name}. Text above the first section is ignored."]
    for name, body in out:
        text += ["@@@ " + name, body.replace("\r\n", "\n").rstrip("\n")]
    if warn:
        sys.stderr.write("\n".join("WARNING: " + w for w in warn) + "\n")
    if "hardware.txt" not in files:
        sys.stderr.write("No hardware.txt, so this job is for 'SDBuild add' (into an open project), not 'build'.\n")
    return 0, "\n".join(text) + "\n"


def do_guidelines(a):
    if a.new:
        return 0, guidelines.TEMPLATE
    path = a.input or guidelines.find()
    if not path:
        return 1, guidelines.MISSING + "\nMake an empty one:  tiaplc guidelines --new -o my-guidelines.md\n"
    g = guidelines.load(path)
    return (1 if g.errors else 0), guidelines.summary(g)


def do_rules(a):
    out = ["# Every check tiaplc runs", "", "Made with `tiaplc rules`. Severity is the default, a finding can be higher or lower.", "",
           "**Faults** always run. **Your guidelines** only run when your company's file asks for them, and the level comes from there "
           "(Rule = Major, Rec = Minor). The ID goes in the Check column of that file, see [guidelines.md](guidelines.md).", ""]
    heads = {"FLT": "Faults", "SYN": "Syntax and compile errors", "HMI": "HMI (WinCC Unified)", "SEC": "Security settings (needs TiaExport 0.3+)", "TAG": "Your guidelines: names",
             "BLK": "Your guidelines: block names", "PRG": "Your guidelines: programming", "LIB": "Your guidelines: libraries"}
    for h, title in heads.items():
        rows = [(k, v) for k, v in sorted(checks.CHECKS.items()) if k.startswith(h)]
        if h in guidelines.COMPANY:
            out += [f"## {title}", "", "| ID | What | Why it matters | Setting |", "|---|---|---|---|"]
            out += [f"| {k} | {v[1]} | {v[3]} | " + (f"`{guidelines.SETTINGS[k][1]}`" if k in guidelines.SETTINGS else "always runs" if k in guidelines.ALWAYS else "") + " |" for k, v in rows] + [""]
        else:
            out += [f"## {title}", "", "| ID | Severity | What | Why it matters | Source |", "|---|---|---|---|---|"]
            out += [f"| {k} | {v[0]} | {v[1]} | {v[3]} | {v[2]} |" for k, v in rows] + [""]
    return 0, "\n".join(out)
