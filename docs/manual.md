# Writing manual.md

`manual.md` is a text file next to the program. The tool makes the PDF from it and checks it against the program.

```
python tiaplc.pyz manual export.zip --draft -o manual.md                a first version, with ??? where you write
python tiaplc.pyz manual export.zip machine.txt manual.md -o manual.pdf
```

Give it as many files as you need: the export, an SDBuild screen file, `machine.txt`, a folder. The PDF is printed with Chrome or Edge. If neither is there you get an HTML file to open and print.

## The top

```
---
title: Mixing station
subtitle: Operating manual
for: Example Foods, line 3
by: Your company
contact: service@example.com
revision: 1.0
date: December 28, 2026
logo: logo.png
color: #005387
cover: MixingStation at batch/mixing
paper: letter
---
```

`cover` is a screen at a moment (see below) or a photo. `paper` is `letter` or `A4`. `scan: 200ms` makes long runs faster. Leave out what you don't have.

## Text

`##` is a chapter, `###` a section. They get their numbers and page numbers by themselves. Lists, tables, **bold**, *italic*, `code` and `![A photo](photo.jpg)` work as usual.

| Write | You get | Checked |
|---|---|---|
| `[Start]` | A button | Is there one on the screens? |
| `{{MixSequence.STEP_TIMEOUT}}` | `1 min 30 s`, a constant or start value of a block | Is it in the program? |
| `{{StationData.litersA}}` | The value after the start | Is it in the program? |
| `[Faults](#faults)` | "Faults, page 8" | Is the chapter there? `### Faults {#faults}` names it |

## Parts

Each one starts with three backticks and its name.

**`run`** plays the program with the simulated machine. It isn't printed. The lines are the ones of a [.plctest](plctest.md), and `moment` keeps a picture. A run that fails stops the manual.

````
```run stuckvalve: valve A doesn't open
"valveAOpen" = false
"startPb" = true
run until "InstValveA".fault max 5s
moment stuck
expect "alarmLamp" and not "valveACmd"
```
````

**`screen`** draws a screen as it was at that moment, with numbers and what they mean. Name an item, or a button by its text. `part: 0 0 640 400` shows only a piece of it.

````
```screen MixingStation at stuckvalve/stuck
caption: Valve A didn't open in time.
ValveA | This valve has the fault.
[Reset] | Press it when the valve is fixed.
```
````

**`trend`** draws what happened in a run: steps, levels, outputs. `from:` and `to:` take moments.

````
```trend batch
caption: One batch.
Step | InstSequence.statState | MixSequence
Level, liters | StationData.level.value
Valve A | valveACmd
```
````

**`steps`** is the sequence, as a picture and a table. The name is the block. Every step and every way from one to another is compared with the code, both directions. `side` puts a step like Held or Fault under the others. `watch` tells you which ways no run has taken.

````
```steps MixSequence
caption: The steps of a batch.
watch: InstSequence.statState
0 | Ready | Everything is closed and off.
-> 10 | Start is pressed and the tank is empty.
10 | Fill A | Valve A is open.
-> 20 | The amount of product A is in the tank.
side 90 | Held | All valves are closed.
-> back | Start is pressed again.
any but 0 -> 90 | Somebody presses Hold.
```
````

**`alarms`** has what you see, what it means, what the machine does, what to do, and the run that proves it. In quotes it's a text on the screen, `*` stands for a number or name, and it has to come up in that run.

````
```alarms
"Mixer *: agitator fault" | It gave no running signal in {{MotorOnOff.feedbackTime}}. | Holds the batch. | Check the motor protection. Press [Reset]. | run: agitator
A valve is red | It didn't open in time. | Closes all valves. | Check the air. | run: stuckvalve
```
````

**`settings`** has the name, the tag, the unit and what it does. The tool finds the limits by writing far too much and far too little into the tag and looking at what the program leaves there. Limits from somewhere else, like the panel, go in a 5th column.

````
```settings
Product A | StationData.litersA | liters | How much of product A goes into a batch.
```
````

**`io inputs`** and **`io outputs`** have the tag and what it is. The address comes from the tag table. `#` stands for a digit, so one line can cover many tanks.

````
```io inputs
storage##LevelRaw | Storage tank level
```
````

**`warning`**, **`caution`** and **`notice`** are boxes: people can get badly hurt, people can get hurt, only things can break.

## What the checks can't see

Whether a sentence is true if it isn't tied to a run, a number or a step. Whether the machine is built the way `machine.txt` says. Read it like a customer would, and check it on the machine.
