---
name: manual
description: Make the manual of a machine for the customer as a finished PDF, from a Siemens TIA Portal program - what the machine does, how to operate it with pictures of the real screens, every step of the sequence and what moves it on, what each alarm means and how to clear it, settings, IO list. The tool checks the text against the program. Use when asked for a manual, operating instructions, a handover document, a sequence of operation or a description of how the machine runs.
---

# A manual the customer can use

**You write the words. The tool checks them.** You write `manual.md`. The tool draws the real screens, takes the numbers out of the program, plays your test runs, and refuses to make the PDF while something doesn't match.

## 1. What you need

- The export (`skills/tia-export/SKILL.md`). With the HMI, or there are no screens to show.
- `machine.txt`, what the machine does with the outputs (`skills/simulate/SKILL.md`). Without it nothing can be run.
- From the engineer, in one go: **what the machine makes or does**, the machine's name, who the manual is for, company name, logo and color, revision. Photos of the machine if they have them.

What the machine does physically isn't in the program. Ask, don't make it up.

## 2. Read the program, then write

```
python tiaplc.pyz manual export.zip --draft -o manual.md
```

The draft has every screen, step, alarm text, setting and signal in it, and `???` where you have to write. The conditions from the code are next to it, for you. Put them into words and take the code out. How each part is written: `docs/manual.md`. A finished one: `examples/mixing-station/manual.md`.

**Order:** what the machine does, the screens, making a product step by step, how it runs (the steps), when it stops, settings, for the technician, what isn't covered. Leave out a chapter that has nothing in it.

**Write for the person standing at the machine:**

- Operator chapters have no tag names, block names or addresses. Those go under "For the technician".
- Say what to do, in the order it's done. "Press [Reset]. The alarm lamp goes off."
- Use the words that are on the screen, exactly.
- Every fault answers four things: what you see, what it means, what the machine does, what to do. "Contact service" only when there really is nothing they can do.
- Short sentences. No introduction about the manual, no "ensure optimal performance", no sentence that would fit any machine. If a sentence tells the reader nothing, delete it.
- Numbers never by hand. `{{MixSequence.STEP_TIMEOUT}}` puts in what the program really has.

## 3. Prove it

Every claim about what the machine does gets a run: the normal cycle, a hold and restart, and **every alarm in the tables**. Break the thing, look at what happens, then write it down.

```
python tiaplc.pyz manual export.zip machine.txt manual.md -o manual.pdf
```

- **Doesn't match the program:** fix your text. If you think the program is wrong, don't write around it. Tell the engineer.
- **Not covered:** add it, or tell the engineer why it's left out.

What you find on the way (a fault that doesn't switch the alarm lamp on, a mode that comes back after a power failure) goes in the manual as it is, and to the engineer as a question.

## 4. Look at every page

Open the PDF and look at it, page by page. Are the numbers on the right buttons? Does a table make sense without the page before it? Would someone on night shift find their alarm? Fix it and make it again. That takes seconds, finished runs aren't played twice.

## 5. Hand it over

Give them the PDF and `manual.md`, and say in a few lines:

- what was run and what you couldn't run
- what you guessed about the machine
- what they have to add: photos, risk assessment, maintenance, drawings

**It's a draft until an engineer has checked it on the machine.** It covers the control program, so it's one part of what a machine has to be delivered with. Never write safety instructions, a safety function description or a risk assessment as if they were checked. Put a `warning` where the program can start something by itself, and leave the rest to the qualified person.

The disclaimer from `AGENTS.md` is already on the last page. Company names, logos and finished manuals never go in this repo.
