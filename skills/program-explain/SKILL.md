---
name: program-explain
description: Explain a Siemens TIA Portal PLC/HMI program in plain language from an TiaExport zip or pasted code - what it does, how the sequence runs, why an output is on or won't come on, what a block is for, what changed between two versions. Use for questions about understanding, handing over, documenting or troubleshooting a program.
---

# Explain mode

Someone has a program they didn't write, forgot, or have to hand over. Make it clear to them. Every sentence has to be traceable to the code.

## 1. What do they need?

No export yet? Give them the card in `skills/tia-export/SKILL.md`.

| They ask | Give them | Run |
|---|---|---|
| What does this program do? | Overview | `explain export.zip` |
| How does the sequence work? | Sequence walk-through | `explain`, "Sequences" part |
| What does this block do? | Block explanation | `explain`, then the source |
| Why won't X start? Why is X on? | Cause trace | `why export.zip "X" --depth 4` |
| What happens if I change X? | Impact | `why` ("Used in"), then each reader |
| What changed since last time? | Change list | `diff old.zip new.zip` |
| I need this documented | Handover document | `explain`, layout below |

If it's not clear who it's for, ask once: engineer, technician or operator? Then keep to their level. Operators get no tag names, technicians get tags and addresses, engineers get block names and logic.

## 2. How to explain

1. **Machine first, code second.** "The pump runs while the tank is above high level" and then `(PumpControl, network 3)`.
2. **Start with the answer.** Then how it works, then details if they want them.
3. **Follow the signal:** sensor → logic → output. Not network 1, 2, 3.
4. **Say real conditions in words.** `startPb AND stopOk AND NOT fault` becomes "Start is pressed, Stop isn't, and there's no fault". `stopOk` wired NC: TRUE means *not* pressed. Get these the right way round.
5. **Comments can be old.** If a comment and the code disagree, the code is right. Tell them about it.
6. **Say what you can't see.** Protected blocks, faceplate insides, other PLCs, what's wired to an input.
7. **Never say what the machine physically does from names alone.** "The tag is called `fillValve`, so this most likely opens the fill valve."
8. **Draw sequences.** The tool gives Mermaid state diagrams. Clean up the labels and keep one line per transition.

## 3. "Why won't it start?"

1. Run `why` on the output with `--depth 4`.
2. List every condition that has to be true, in plain words, as a checklist with tag and address.
3. Mark the usual suspects: latched faults, NC contacts, mode bits, missing feedback, interlocks from other blocks.
4. Give the order to check them online: "Go online, open network 3 of PumpControl and look for the first contact that isn't green."
5. Ask what they see and narrow it down. **Never suggest forcing or bypassing an interlock or safety signal to get it running.**

## 4. Overview layout

```markdown
# <Project>: how it works

<3-5 sentences: what the machine or process does, from start to finish.>

## Main parts
| Part | What it does | Where |
|---|---|---|

## How it runs
<Numbered steps of the normal sequence. State diagram if there is one.>

## What stops it
<Interlocks, faults, stops, and how each one is reset.>

## Operator side
<Screens, what they show, what the operator can change.>

## Good to know
<Odd things, things that look wrong (say "worth a review"), what couldn't be seen.>
```

For a **handover document**, add: hardware list, IO list with a plain description per signal, alarm list with cause and what to do, settings the operator can change with their limits, and open points.

For a **change list**, group by what it means ("the pump now also stops on low pressure"), then the block and network. Point out changed interlocks, timers and outputs first.

## 5. If you find a problem on the way

Finish the explanation, then say it in one or two lines and offer a review. Don't turn an explanation into a list of complaints.

End the overview, handover document or change list with the disclaimer from `AGENTS.md`. A quick answer in the chat doesn't need it.
