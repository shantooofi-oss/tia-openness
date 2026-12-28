---
name: simulate
description: Turn a Siemens TIA Portal program into a web page that runs it, with its IO, HMI screens, live ladder and SCL, trends and "why is this off?". No PLC, PLCSIM, TIA or licence needed. Use when asked to simulate, run, try, demo or play with a program, to test it by clicking, to show it to someone, or to find out why an output won't come on.
---

# Simulator page

`tiaplc play` makes **one HTML file**. It opens on a computer or a phone, works offline and sends nothing anywhere. You need code execution to make it. Without it, say so and give them the command.

```
python tiaplc.pyz play export.zip -o play.html
python tiaplc.pyz play job.txt screens.txt -o play.html      an SDBuild job and its screen file
python tiaplc.pyz play newcode/ --block MotorStarter         one FB or FC on its own
```

## 1. Say what the machine does

The program needs something that answers it: valves that open, motors that report back, a tank that fills. That goes in `machine.txt`, next to the code (or `--machine file`). One rule per line:

```
# machine.txt
stopOk, safetyOk start on                    // normally closed contacts, healthy signals
tankLevelRaw starts at 5000
valveOpen   = valveCmd after 1s              // on and off both take 1 s
valveClosed = NOT valveCmd after 1s
mixerRunning = mixerCmd AND NOT overload after 500ms
tankLevelRaw stays 0..27648
tankLevelRaw rises 1400/s while valveOpen
tankLevelRaw falls 900/s while drainOpen
```

Names are PLC tags or `Db.member`. The part after `=` and `while` is an SCL expression.

- **Write it yourself** from the IO list and the program, then show it to the engineer: "this is how I think your machine behaves, is that right?" Speeds and times you picked are guesses. Say so.
- **Without the file** the tool guesses feedback and normally closed signals from the tag names. The command prints what it guessed. Check it, don't pass it on blindly.

## 2. Make the page and read what the command says

It lists everything it can't simulate: blocks missing from the export, system instructions, HMI items. If something on that list matters for what they want to see, say it **before** they try the page. The page shows the same list under **Limits**, and marks the networks.

Then try it yourself before you hand it over: write the normal run as a `.plctest` with `program` at the top (`docs/plctest.md`) and run it. The page and the tests do exactly the same thing with the code.

## 3. Hand it over

Send the file, and three lines at most:
- what to press first ("Start on the screen, then set speed to 10x")
- what the simulated machine does and what you guessed
- what isn't simulated

End with the disclaimer from `AGENTS.md`.

## 4. When they come back

**Copy as test** on the page gives them a `.plctest` with everything they did, scan by scan. If they say "it does something wrong", ask for that text. Run it, then change its `expect` lines to what **should** happen, so it fails, fix the code, and keep the test.

**"Why won't it start?"** On the page: click any signal, then **Why is it off?** It goes back to the inputs that are missing. The page only knows the simulated inputs. On the real machine they have to look at the real ones.

## What it doesn't know

Real scan times, PROFINET, communication, motion, PID, technology objects, system instructions, fail-safe logic. Never use it to judge a safety function. "Works in the simulator" isn't "compiled in TIA", and that isn't "tested on the machine".
