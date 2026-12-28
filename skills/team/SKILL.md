---
name: team
description: Build a whole Siemens TIA Portal machine program with several agents in one chat - one writes the code, one writes the tests from the plan without seeing the code, a fresh one reviews it. Use when asked to "build this with the team" or to use agents for a full machine. Not for one block or a small change.
---

# Build it with a team

One AI that writes the code and the tests makes the same mistake twice, and the test passes. Here the tester never sees the code.

**You are the lead.** You talk to the engineer, you hand out the work, you run everything. The agents never talk to the engineer or to each other. They don't know this chat, so what isn't in the files you give them, they don't have.

**When:** the engineer picked the team. It's worth it when the program runs in steps or its devices have to wait for each other. For one block or a small change use `skills/program-write/SKILL.md`. It uses a lot more of their plan, so say that once before you start.

**You can't start agents:** do the same jobs yourself, one after the other. Write the tests from `plan.md` before you write the code. Say in the result that one AI did both.

## 1. The plan (lead)

The plan comes from `skills/new-project/SKILL.md`, and the engineer has approved it. Put it in a folder with:

| File | What's in it |
|---|---|
| `plan.md` | The approved plan |
| `PLC_1/tags.txt` | Every signal, with its final name and address |
| `my-guidelines.md` | Their company's guidelines |

For a team it needs more detail than for one AI. `plan.md` has:

- **Normal run:** every step, what happens in it, what ends it.
- **What stops it,** what each stop does, and how it starts again.
- **Every fault:** what causes it, after how long, what the machine does, how it's cleared.
- **Power loss:** what's kept, and what state it comes back in.
- **What must never happen,** like both valves open at once.
- **The machine:** how long valves and motors take, how fast levels move, NO or NC. Mark every number that's a guess.
- **Names both sides use:** the data block with the commands, states, settings and alarms, with every member, its type and what each state number means.
- **Language** for each block, ladder or SCL.

**The names are what holds it together.** The tests can only use names in `tags.txt` and `plan.md`. If the writer calls a signal something else, the tests fail for no real reason.

**Read the plan as if you were the tester.** Could you write a test for every line without asking anything? If not, ask the engineer now. **Anything you add that changes what the machine does needs their OK.** Nobody starts before that.

## 2. Writer and tester, at the same time

| | Writer | Tester |
|---|---|---|
| **Gets** | `plan.md`, `tags.txt`, the guidelines | `plan.md`, `tags.txt` |
| **Reads** | `skills/program-write/SKILL.md` parts 3 and 4, `templates/` | `skills/simulate/SKILL.md`, `docs/plctest.md` |
| **Makes** | The blocks, and a `.plctest` for each block with logic | `machine.txt` and `machine.plctest` for the whole program |
| **Works in** | `job/` | `job_tests/` |
| **Never sees** | The tester's files | The code |
| **Done when** | `check` says READY and its own block tests pass | Every line in the plan has a test, or is on its list of what can't be tested |

Tell both: **don't guess.** If the plan doesn't say it, write it in your answer as a question and go on with the rest.

The tester writes at least: one whole cycle and a second one, a stop in every step, every fault, a power loss, a broken wire on every analog input, and a `fuzz` with an `always` for everything that must never happen.

**Questions come back:** answer from the plan, or ask the engineer. Put the answer in `plan.md`, so both sides get the same one.

## 3. Put it together and run it (lead)

Copy `job_tests/` into `job/`, then:

```
python tiaplc.pyz check job/ -g my-guidelines.md
python tiaplc.pyz test  job/ --show
```

Read the timeline, not only the ok. For every test that fails, **the plan decides who's wrong:**

- **The code doesn't do what the plan says:** back to the writer. Say what the machine did and which line of the plan it breaks. Don't send the test.
- **The test wants something the plan doesn't say:** back to the tester, with the line of the plan. Don't send the code.
- **The plan doesn't say, or says two things:** ask the engineer. Never pick one yourself.

A test only changes when it doesn't match the plan, never because the code fails it. The same failure three times: stop, and show the engineer what you see.

## 4. Review (a new agent)

Someone who hasn't worked on it. It gets `job/`, `plan.md` and the guidelines, and follows `skills/program-review/SKILL.md` parts 2 to 5. Give it only the files. Don't tell it what was hard or what you think of the code.

Check each finding yourself. Real ones go to the writer. Then run part 3 again, all of it.

## 5. Hand over (lead)

Pack it as in `skills/program-write/SKILL.md` part 5. Tell the engineer:

- what was tested, and what happened in the machine
- what the tester and the reviewer found, and what was changed
- which numbers are guesses
- what couldn't be tested, and what has to be checked on the machine

Then ask once if they want the manual. It comes last, because it's checked against the finished program. An agent can make it with `skills/manual/SKILL.md`.

End with the disclaimer from `AGENTS.md`.

## Rules for the team

- **Three agents are enough.** Two writers only when the plan has two machine parts that share nothing but names in the plan.
- **You run the final tests yourself.** An agent saying "all passed" isn't a result.
- **Fail-safe logic:** no agent writes or changes it.
- **TIA has the last word.** Passing here isn't compiled, and compiled isn't tested on the machine.
