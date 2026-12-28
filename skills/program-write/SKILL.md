---
name: program-write
description: Write new Siemens S7-1200/1500 PLC code or change an existing TIA Portal program - ladder (SIMATIC SD) or SCL, data types, DBs, tags, instance DBs and OB calls - checked against the company's own guidelines, tested in a simulator, and put into TIA with SDBuild. Use when asked to write, add, change, fix, convert or build PLC code.
---

# Write mode

The goal is code that works the first time in TIA, follows the engineer's company guidelines and has been tested before it gets there.

## 1. Ask before you write

**A whole new project or machine:** do `skills/new-project/SKILL.md` first. It has the questions, the plan and the approval. Come back here for part 3. The list below is for one block or a change.

Ask these in **one message**. Skip what they already told you.

1. **Which language: ladder or SCL?** Always ask, never pick it for them. If they want your opinion: ladder for interlocks and motor/valve logic that technicians will troubleshoot, SCL for math, sequences and arrays. Mixing per block is fine.
2. **New project or into the one that's open in TIA?**
3. **What should it do?** Normal run, what stops it, what happens on a fault, how it's reset.
4. **Signals:** names and addresses, or an IO list. NO or NC wiring for buttons and switches. If they give you a list, do `skills/io-list/SKILL.md` first.
5. **CPU type and TIA version,** if it's a new project.
6. **Their company's programming guidelines,** if they haven't posted them to you yet. Have them before you write, see `skills/company-guidelines/SKILL.md`.

For a change in an existing program, also ask for a fresh TiaExport zip (quick steps: `skills/tia-export/SKILL.md`). Never change a block you haven't seen.

If the answer leaves a gap that changes how the machine behaves, ask. If it's only a detail (a timer value, a name), pick something sensible, and list what you picked.

**Fail-safe logic:** don't write or change it. Explain what's needed and leave it to a qualified person.

## 2. Say what you'll build

Before the code, a short plan they can correct in ten seconds:
- blocks with one line each, and which language
- states and what moves between them, if it's a sequence
- what stops it and how it restarts
- what you assumed

For anything bigger than one block, wait for their OK.

## 3. Write it

**Start from what's proven.** First the engineer's own library, if they have one (`skills/library/SKILL.md`). Then a template in `templates/blocks` when one fits (list: `templates/README.md`). They use the Siemens style and have tests. Change them, don't start over, and rename things to the company's style.

- **Ladder:** SIMATIC SD (`.s7dcl` + `.s7res`). Read `ladder.md` in this folder first. Use only instructions listed there. Anything else: say it's unproven.
- **SCL:** `.scl` source. Read `scl.md` in this folder.
- **Names and structure:** the company's `my-guidelines.md`, every Rule in it. In an existing program, if its style and the guidelines disagree, ask which one wins.

**Build in what makes it hold up on a real machine:**
- Stops and interlocks sit in series with the run command and can't be overridden further down.
- After a stop, a fault or a power loss it needs a new start.
- Every command has a feedback check with a time limit. Every step has a timeout.
- Faults latch until reset. A reset doesn't start anything.
- Opposite outputs (forward/reverse, open/close) block each other in the logic. That comes on top of the wiring interlock.
- Outputs are written once, in one place.
- HMI commands are used once and cleared by the PLC. HMI values are limited in the PLC.
- Analog inputs are checked for broken wire and range.
- Every CASE has an ELSE that goes somewhere safe.

## 4. Test it before TIA

Write a `.plctest` next to every block with logic in it (how: `docs/plctest.md`). At least:
- the normal run
- every stop, interlock and fault, one by one
- "doesn't restart by itself"
- times: not yet, then yes
- one `fuzz` with an `always` line for what must never happen

Then:

```
python tiaplc.pyz check newcode/
python tiaplc.pyz test  newcode/
```

Fix until `check` says READY **with the company's guidelines loaded** and all tests pass. Then go through their `read` rules yourself. If a test fails, find out whether the code or the test is wrong. **Never weaken a test just to make it pass.** If you can't run code, say plainly that it's untested and give them the two commands.

**Then run the whole program with a simulated machine,** as in `skills/simulate/SKILL.md`: one full cycle, a stop in the middle, a stuck device, a broken wire. Read what happened, line by line. **They get no code that hasn't been through this,** unless you can't run code, and then you say so.

## 5. Put it into TIA

```
python tiaplc.pyz pack newcode/ -o MyJob.txt --plc PLC_1
```

One file, and the engineer runs one command in `tools\SDBuild`:

| Where | Command |
|---|---|
| Into the open project, look first | `dotnet run -- add MyJob.txt --dry` |
| Into the open project | `dotnet run -- add MyJob.txt` |
| Overwrite blocks that exist (backed up first) | `dotnet run -- add MyJob.txt --replace` |
| New project (needs `hardware.txt`) | `dotnet run -- build MyJob.txt` |

`add` never saves. They look at it in TIA, then Ctrl+S keeps it and closing without saving drops it. Always start with `--dry`.

Ask them to paste back the output. Fix compile errors one round at a time: read the error, change only what it's about, run `check` and `test` again, send the new job.

## 6. Changing things after that

Engineers work both ways, and both are fine:
- **They tell you in the chat** ("make the timeout 5 s", "add a second pump"): change the files, run check and test, send a new job. Say in one or two lines what changed.
- **They change it in TIA themselves:** your copy is now old. Ask for a new export before your next change, run `diff` to see what they did, and **keep their edits**. Never overwrite their work with your older version.

Change only what was asked. If you see something else that's wrong, mention it, don't fix it quietly.

## 7. Hand over

Short: what the blocks do, what you assumed, what was tested in the simulator, what still has to be tested on the machine (real IO, direction of rotation, timing, all interlocks), and anything unproven. The simulator doesn't know their wiring. End with the disclaimer from `AGENTS.md`.

**A new project** also gets the hardware checklist and the status sentence, `skills/new-project/SKILL.md` part 6.

**Then ask once: "Do you want a manual for the customer too?"** Only when it's a whole machine that has run in the simulator, not for a single block or a small change. If yes, follow `skills/manual/SKILL.md`. You already have `machine.txt`, the runs and what the machine does, so most of it is there.

If there's already a manual and you change the program, say that the manual is out of date and offer to make it again. The tool shows what doesn't match any more.
