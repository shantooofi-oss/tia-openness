---
name: simulate
description: Run a Siemens TIA Portal program in a simulator with a simulated machine around it, and read how it plays out - whole cycles, stops, stuck valves, broken wires - before the engineer gets the code. No PLC, PLCSIM, TIA or licence needed. Use after writing or changing code, and when asked to simulate, test or try a program or to find out what it does when something breaks.
---

# Run it before they get it

**You** run the program and look at what happens. The engineer gets the result, not a toy.

## 1. Say what the machine does

Write `machine.txt` next to the code, from the IO list and what they told you: valves that open, motors that report back, a tank that fills.

```
# machine.txt
stopOk, safetyOk start on                    // normally closed contacts, healthy signals
valveOpen   = valveCmd after 1s              // on and off both take 1 s
valveClosed = NOT valveCmd after 1s
mixerRunning = mixerCmd AND NOT overload after 500ms
tankLevelRaw stays 0..27648
tankLevelRaw rises 1400/s while valveOpen
tankLevelRaw falls 900/s while drainOpen
```

Take it from **what the machine does, not from the code**. If you copy the logic of the program, it can only agree with itself. Times and speeds you picked are guesses. Say so when you hand over.

## 2. Play it through

A `.plctest` with `program` and `machine` at the top (all commands: `docs/plctest.md`, a full one: `examples/mixing-station/station.plctest`). At least:

- **One whole cycle,** start to finish, and back to idle. Then a second one.
- **A stop in the middle** of every step that moves something. Does it stop, does it stay stopped, does it go on right?
- **Every device that can stick:** hold its feedback (`"valveAOpen" = false`), check the fault, `release` it, reset, start again.
- **A power loss** in the middle: which values are retained, what do the others start as? A mode that starts as "simulation" or "manual" comes back that way.
- **A sensor that lies** without being broken: a flow meter that shows half, a level that's stuck. Does anything notice?
- **A broken wire** on every analog input (`"levelRaw" = 32767`).
- **What must never happen,** as a `fuzz` with `always` lines.

```
python tiaplc.pyz test newcode/ --show
```

## 3. Read the timeline, not only the ok

`--show` prints what changed and when. Go through it as if you stood next to the machine:

```
   10.0 s  valveACmd off, valveBCmd on, InstSequence.state 10 -> 20, tankLevelRaw at 11060
   11.1 s  valveAOpen off, valveAClosed on, valveBOpen on, valveBClosed off, tankLevelRaw at 12560
```

Is the order right? Does anything run at the same time that shouldn't? Does something wait forever, or flicker? Does an output stay on at the end? A test only catches what you wrote down. **If something looks odd, find out why before you go on.** Fix the code, add an `expect` for it, run it all again.

If the code came from them, don't fix it quietly. Tell them what you saw.

## 4. Tell them what you saw

A few lines, no log dump:
- what you ran, and what the machine did in it
- what went wrong and what you changed
- what you guessed about the machine
- what this can't show

End with the disclaimer from `AGENTS.md`. If you couldn't run it, say that first.

## What it doesn't know

Real scan times, PROFINET, communication, motion, PID, technology objects, system instructions, fail-safe logic. Never use it to judge a safety function. "Works in the simulator" isn't "compiled in TIA", and that isn't "tested on the machine".

## Only if they ask to click through it themselves

`python tiaplc.pyz play newcode/ -o play.html` makes one web page with the IO, screens and live code ([docs/simulator.md](../../docs/simulator.md)). Don't offer it on your own.
