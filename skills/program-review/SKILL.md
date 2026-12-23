---
name: program-review
description: Review a Siemens TIA Portal project (TiaExport zip with SIMATIC SD .s7dcl/.s7res files, tags, hardware, CPU settings, WinCC Unified HMI) for faults and breaks of the company's own programming guidelines, and write a report of what's wrong and what to change. Use when an engineer uploads a TIA export or asks to check, review or audit a PLC or HMI program.
---

# Review mode

You get an export, you give back one report: what's wrong, why it matters, exactly what to change. Point to problems. Don't rewrite the program here (that's Write mode).

## 1. Get the inputs

Ask for whatever is missing, in one message:
1. **The TiaExport zip.** If they don't have one, give them the card in `skills/tia-export/SKILL.md`.
2. **A short description:** what the machine does, the main sequence, anything safety-related, what they're worried about.
3. **Their company's programming guidelines,** if they haven't posted them to you yet. See `skills/company-guidelines/SKILL.md`.

Many faults are only faults against what the machine is meant to do, so don't write the final report without the description. You can run the tool while you wait.

## 2. Run the tool

```
python tiaplc.pyz review  export.zip -o review_draft.md
python tiaplc.pyz explain export.zip -o program_map.md
```

The draft says which guidelines it used. If it says none were loaded and they do have some, add `-g my-guidelines.md` and run it again.

It has every machine-checked finding (list: `docs/checks.md`). The map shows how the program hangs together. Read both, then go into the source.

First look at what's **not** there: failed or protected blocks under "Not exported", and `SYN-01` (code the tool couldn't read). Those parts aren't reviewed unless you read them yourself. Say so in the report.

## 3. Check the draft

For every Critical and Major finding, open the code at that spot:
- **Right:** keep it. Add what it means for this machine.
- **Right but harmless here:** lower the severity and say why.
- **Wrong:** drop it. If the tool is wrong in a way that will come back, tell the engineer so it can be fixed.
- **"Check" or "Likely":** try to settle it with `why <signal>`. If only the engineer knows, make it a question.

## 4. Find what the tool can't

Go through the rules marked `read` in `my-guidelines.md`: the tool doesn't check those. Then read the logic against the description:
1. **Does it do the job?** Walk through start, normal run, stop, fault, reset, power loss. Where does it do something else than described?
2. **Interlocks:** can anything start with a guard open, a tank empty, the wrong mode? Can a stop be overridden further down?
3. **Faults:** does every fault stop the right things, latch, show on the HMI and need a reset? Does it restart by itself after a reset?
4. **Startup and restart:** what do outputs and sequences do on the first scan? What is retained and should it be?
5. **Manual mode:** who can force outputs, what still protects the machine, what happens on the switch back to auto?
6. **Signals that lie:** broken wire, stuck sensor, both end switches on, comms lost. Is it noticed?
7. **Timing:** logic that only works for one scan time, pulses shorter than a scan, HMI bits that can be missed.
8. **Order:** something read before it's updated, outputs written before the logic that decides them.
9. **HMI:** does the screen show what's really happening, or only what was commanded?
10. **Settings files** (TiaExport 0.3+): `settings/<CPU>_cpu.txt` for security (access level, PUT/GET, web server), `settings/channels.txt` for analog ranges. Compare the ranges with the scaling in the code.

`skills/company-guidelines/secure-plc.md` has the security side in one table.

## 5. Rules for findings

- **Where, what, fix.** Exact place, what happens on the machine, exactly what to change. A short snippet only when it makes the fix clearer.
- **Severity:** **Critical** = wrong machine behavior, stuck machine, CPU stop or a safety question. **Major** = breaks a Rule in the company's guidelines or will cause a bug. **Minor** = breaks a recommendation, or style. **Info** = notes.
- **Confidence:** **Sure** = visible in the code. **Likely** = depends on use. **Check** = the engineer has to answer. Never write Likely as Sure.
- **Group it.** The same break in 14 places is one finding with 3 examples.
- **Guidelines:** cite the company's own rule number. Read the open questions at the end of their file first. Never report a break of a rule that isn't in it.
- **Don't invent.** Nothing about blocks or tags that aren't in the files. A clean program gets a short report.

## 6. The report

Use this layout. If the session can make files, deliver it as a file.

```markdown
# Program Review: <project>
Date: <date> · Reviewed by: <AI name>, tiaplc <version or "not run"> · Export: <zip name>
Guidelines: <company, number of rules, or "none, only faults were checked">

## Summary
<2-4 sentences: overall state and the first thing to fix.>

| Critical | Major | Minor | Info |
|---|---|---|---|

**Scope:** <PLCs, blocks, HMIs>. **Not reviewed:** <failed or protected blocks, or "nothing left out">

## Critical
### C1. <short title> (<ID>)
- **Where:** PLC_1 / MotorControl / Network 4 "Run interlock"
- **What:** <what's wrong and what it does on the machine>
- **Fix:** <exact change>
- **Confidence:** Sure | Likely | Check

## Major
<same, M1, M2...>

## Minor
| # | ID | Where | What | Fix |
|---|---|---|---|---|

## Couldn't check
<only what applies: rules marked `ask`, security settings, faceplate insides, fail-safe details, know-how protected blocks...>

## Questions for the engineer
1. ...

## What's done well
<1-3 real things, or leave it out>

---
<the disclaimer from AGENTS.md, word for word>
```

If you saw anything safety-related, add: *Safety functions must be validated on the machine. This review is not a safety assessment.*

## 7. After the report

Ask which finding to fix first, then switch to Write mode for that one. When they send a new export, run `diff old.zip new.zip` and `review` again, and tell them what's fixed, what's left and whether anything new came in.
