# tiaplc

Reviews, explains and tests Siemens PLC code outside TIA. Python 3.8+, nothing to install, works on Windows, Linux and in AI chats that can run code.

It reads TiaExport zips, SDBuild job files, and folders or single files with `.s7dcl` (ladder, FBD, SCL) and `.scl`.

| Command | What you get |
|---|---|
| `review export.zip` | Findings: faults, HMI problems, breaks of your company's guidelines. `--json` for machines, `--only FLT,HMI` to narrow it |
| `explain export.zip` | Program map: call tree, sequences with diagrams, IO list, logic of every block. `--short` without the logic |
| `why export.zip "Db.signal"` | What turns a signal on or off, back to the inputs. Local variable: `Block/name` |
| `diff old.zip new.zip` | What changed in blocks, start values, types, tags, constants, hardware |
| `check folder` | Checks new code before TIA: names, types, calls, faults, guidelines. Exit code 1 if something has to be fixed |
| `test folder` | Runs `.plctest` files in the simulator (a one-file job can have its tests inside), with a simulated machine if there's a `machine.txt`. `--show` prints what happened over time ([how to write them](../../docs/plctest.md)) |
| `play export.zip -o play.html` | Optional: a web page to click through the program yourself ([how](../../docs/simulator.md)) |
| `pack folder -o job.txt` | One SDBuild job file, in the right order |
| `guidelines my-guidelines.md` | Is your company's file OK, and which rules the tool checks. `--new` makes an empty one ([how](../../docs/guidelines.md)) |
| `rules` | Every check ([list](../../docs/checks.md)) |

Run it as `python tiaplc.pyz <command>` (one file, easy to upload) or `python -m tiaplc <command>` from this folder.

**Good to know**
- It never crashes on code it doesn't know. It reports `SYN-01` and reads the rest.
- A finding is a hint with a location, not a verdict. Someone has to confirm it.
- `review` and `check` find `my-guidelines.md` by themselves (next to the input or in the current folder), or take `-g file`. Without one they check only faults and say so. A broken file stops them.
- `check` is not a TIA compile. TIA has the last word.
- Two software units with the same block name: only one of them is read.

**Working on it**

```
python -m unittest discover -s tests      planted bugs, real exports, sabotaged templates, broken files, the page in Chrome
python tests/side_by_side.py 0 500        500 random programs through both simulators, all memory compared (needs node)
python build.py                           remakes tiaplc.pyz, docs/checks.md and the template job
```

The simulator is written twice: `sim.py` runs the tests, `play.py` turns the same parsed blocks into the JavaScript of the page. Change one, change the other. `side_by_side.py` finds out if you didn't.

A new check needs: a `rule(...)` line, the check, and a planted bug in `tests/seeded.py`. The tests fail if any check doesn't find its bug.
