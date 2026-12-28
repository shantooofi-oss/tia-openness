---
name: new-project
description: Start a new Siemens TIA Portal program from an idea, a description or an IO list - ask only the questions this job needs, write a plan, talk it through until the engineer fully approves, then build it normally or with a team of agents, and save it. Use when someone wants a new project, machine or program. Not for a change to a program that already exists.
---

# A new project

The engineer should never answer a question that has nothing to do with their job, and never find out later that something was forgotten. Nothing gets written before they approve the plan.

## 1. Let them talk first

They describe it in their own words, or give you an IO list (`skills/io-list/SKILL.md` first, then come back here). If all you have is "a new project", ask one thing: **"What should it do?"**

Then sort out what they already told you. Never ask for something they said, or that's in the list. If they have a library, read its index now (`skills/library/SKILL.md`): what's already proven saves questions.

## 2. Ask only what this job needs

**Every job, also the smallest:**

- What turns each thing on, and what turns it off
- What stops everything, and if anything can get hurt or break when it runs at the wrong time
- What should happen when something doesn't respond
- What it does after a power loss: stay off, or go on
- Signals: names, addresses, NO or NC
- CPU, and a new project or the one that's open in TIA
- Ladder or SCL
- Their company's guidelines, if you don't have them (`skills/company-guidelines/SKILL.md`)

**Only when the job has it:**

| You see | Then ask |
|---|---|
| It runs in steps | What each step does, what ends it, how long it may take. A stop in the middle: go on or start over? |
| Valves or cylinders | Is there feedback for open and closed? How long do they take? |
| Motors or pumps | Running feedback, overload, both directions? More than one: do they take turns? |
| Drives | Which one, how it's connected, where the speed comes from |
| Analog signals | Range and unit, the limits for warnings and stops, what to do with a broken wire |
| Tanks, heating, anything that rises and falls | How fast it moves. What must never overflow, run dry or get too hot |
| Recipes, amounts, counters | Which values, who may change them, which ones survive a power loss |
| A panel | Which one, what has to be on the screens, which alarms, who may press what |
| People work on it by hand, or it has setup work | Manual mode: what it may do, and what still protects the machine |
| It talks to something else | What it is, which signals, what happens when the connection is lost |
| E-stop, guards, light curtains | What they switch off. You don't write that logic, see `AGENTS.md` |

Nothing in the description points to a row: don't ask about it. It goes in the plan under "Not included", where they can see it.

**How to ask:**

- The ones that change the most first. At most five in one message, then the next ones.
- Give your suggestion with it: "If the pump doesn't start within 3 s: fault, and it stays off until reset. OK?" They only have to say yes.
- A small detail (a delay, a name): pick it yourself and put it in the plan as your choice.
- They don't know: put it down as open, with what depends on it.
- An answer brings up something new, like a tank that turns out to be heated: ask that row too.

## 3. Write the plan

One page for a small job. In the engineer's words, not in block names:

- **What it does,** step by step if it has steps
- **What stops it,** and how it starts again
- **What can go wrong,** and what happens then
- **After a power loss**
- **What must never happen**
- **Signals and names**
- **I chose this:** every value and detail you picked
- **Still open**
- **Not included:** what you didn't ask about, in one line. "No analog signals, no panel, no manual mode, no drives."

**"Not included" is there to catch what you got wrong.** It's how they notice that you left something out that they need.

Read it once more yourself before they do. Does anything contradict? Is there a moment where you don't know what the machine does? Ask that now.

## 4. Talk it through until they approve

Show the plan and ask:

> Is there anything else you want to add, change or talk about?

Then discuss it. If something they want doesn't add up or could cause trouble, say so and say why. Change the plan, and show only what changed.

Go round until they have nothing left. Then ask for the OK in plain words: **"Do you approve this plan? I'll start building after that."** "Looks good" about one point isn't approval of the plan. What's still open and changes how the machine behaves has to be answered first.

## 5. Normal or team

Ask this right after they approve, with your suggestion:

> How do you want it built?
> 1. **Normal:** I write it and test it myself. Faster.
> 2. **Team:** one agent writes it, another writes the tests without seeing the code, and a third checks it. More checks, but slower and it uses more of your AI plan.

- **Suggest normal** when things only turn on and off or get monitored, without steps.
- **Suggest team** when it runs in steps, when devices have to wait for each other, or when a mistake would cost a lot.

They decide. If you can't start agents, don't ask. Build it normally.

**Normal:** `skills/program-write/SKILL.md` from part 3 on. **Team:** `skills/team/SKILL.md` from part 2 on.

## 6. Check it against the plan

Before they get it, go through the plan line by line. Each line is one of these:

- **Tested in the simulator**
- **On the hardware checklist**
- **Not done,** and why

Something that's in none of the three was forgotten. If the plan changes while you're building, tell them and get an OK for that change.

**The hardware checklist** comes with every job, after the simulator run. It's for the person at the panel, made for this machine:

- **Before power:** what has to be safe, what mustn't move yet.
- **Every input,** one line each: do this, see that. "Press stop pump 1: `stopPump1Ok` goes off." NC contacts too.
- **Every output** on its own, and the direction every motor turns.
- **The normal run,** then every stop in the middle of it.
- **Every fault:** how to cause it for real, what should happen, how it's cleared.
- **Power off and on.**
- **Every number you guessed,** to measure.

Order it so nothing moves before its stop was checked. E-stop, guards and light curtains are on there as "checked by a qualified person". What the simulator already showed is still on it: the simulator doesn't know their wiring.

**You hand over a file. They put it into TIA themselves.** Then they paste back what TIA says.

**Status is one exact sentence.** "Passes 14 tests in the simulator. Not in TIA yet." "Compiled in TIA V21 on Jan 5 with 0 errors. Not on hardware yet." Never "done" or "works".

## 7. Save it

If this chat belongs to a project where you can save files, ask before you save: "Should I save this job in the project?" Ask at two moments: when they approve the plan, and when the job is done or they stop for the day. Never save without a yes. Everything goes in one folder, `projects/<job>/`:

| File | What's in it |
|---|---|
| `plan.md` | The approved plan |
| `status.md` | The status sentence, what's next, the hardware checklist with what's ticked off |
| `<job>.txt` | All the code in one file, from `tiaplc pack` |
| `screens.txt` | Only with a panel |

Write over the old version, never next to it. No drafts, no test output, no tools. If you can't save, give them the files and say that they have to keep them.

Good blocks and fixed mistakes: `skills/library/SKILL.md`.

## 8. "Continue <job>"

1. Read `plan.md` and `status.md`. Say in two lines where it stands.
2. **Ask: "Did you change anything in TIA since then?"** Not sure counts as yes.
3. **Yes:** get a new export (`skills/tia-export/SKILL.md`). `diff` it against the saved code, tell them what's different, and go on from **their** version. Their change stays. If it breaks a line of the plan or a test, say so and ask which one is right.
4. **No:** go on with the saved code.

Never send an update made from an old copy. It would take their changes back out.
