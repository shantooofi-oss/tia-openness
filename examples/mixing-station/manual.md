---
title: Mixing station
subtitle: Operating manual
by: Your company
revision: 1.0
date: December 28, 2026
color: #005387
cover: MixingStation at batch/mixing
---

```run batch: a whole batch from Start to empty
moment ready
"StationData".page = 2
run 2 scans
moment recipe
"StationData".page = 1
run 1s
"startPb" = true
run 500ms
"startPb" = false
run 6s
moment filling
run until "mixerCmd" max 40s
run 2s
moment mixing
run until "StationData".batches = 1 max 60s
run 4s
expect not "runLamp" and not "alarmLamp"
```

```run hold: Hold in the middle, then Start
"startPb" = true
run 6s
"startPb" = false
"StationData".stopCmd = true
run 2s
expect "InstSequence".held and not "valveACmd" and not "alarmLamp"
moment held
"StationData".startCmd = true
run 1s
expect "valveACmd"
run until "StationData".batches = 1 max 2m
```

```run holdmix: a hold while it mixes keeps the time that is already mixed
"startPb" = true
run until "mixerCmd" max 60s
"startPb" = false
run 5s
"StationData".stopCmd = true
run 20s
expect "InstSequence".held and not "mixerCmd"
"StationData".startCmd = true
run 2500ms
expect "mixerCmd"
run 1s
expect "drainCmd"
```

```run stop: the stop button
"startPb" = true
run 3s
"startPb" = false
"stopOk" = false
run 500ms
expect "InstSequence".held and "alarmLamp" and not "valveACmd"
"stopOk" = true
run 1s
expect "alarmLamp"
"resetPb" = true
run 2 scans
"resetPb" = false
run 1s
expect not "alarmLamp" and "InstSequence".held
"startPb" = true
run until "StationData".batches = 1 max 2m
```

```run safety: the safety relay drops out
"startPb" = true
run 3s
"startPb" = false
"safetyOk" = false
run 500ms
expect "InstSequence".held and "alarmLamp" and not "valveACmd"
"startPb" = true
run 1s
expect not "valveACmd"
"startPb" = false
"safetyOk" = true
run 1s
expect not "valveACmd"
"startPb" = true
run 1s
expect "valveACmd"
```

```run stuckvalve: valve A doesn't open
"valveAOpen" = false
"startPb" = true
run until "InstValveA".fault max 5s
"startPb" = false
run 1s
moment stuck
expect "InstSequence".held and "alarmLamp" and not "valveACmd"
release "valveAOpen"
"resetPb" = true
run 1s
"resetPb" = false
"startPb" = true
run until "StationData".batches = 1 max 2m
```

```run mixerfault: the mixer gives no running signal
"startPb" = true
"mixerRunning" = false
run until "InstMixer".fault max 60s
"startPb" = false
run 1s
expect "InstSequence".held and "alarmLamp" and not "mixerCmd"
```

```run brokenwire: the level signal is broken
"startPb" = true
run 3s
"startPb" = false
"tankLevelRaw" = 32767
run 500ms
expect "InstSequence".held and "alarmLamp" and "StationData".level.badSignal
```

```run toofull: more than 190 liters in the tank
"startPb" = true
run 3s
"startPb" = false
"tankLevelRaw" = 26600
run 2s
expect "InstSequence".held and "alarmLamp" and not "valveACmd"
```

```run slow: a step takes longer than 90 s
"startPb" = true
run 3s
"startPb" = false
"tankLevelRaw" = 3000
run 80s
expect "valveACmd"
run 12s
expect "InstSequence".held and not "valveACmd" and not "alarmLamp"
```

```run notempty: Start with product in the tank
"tankLevelRaw" = 3000
run 1s
"startPb" = true
run 2s
expect not "valveACmd" and "InstSequence".state = 0
```

## What the station does

The station makes one batch at a time. It fills product A, then product B, mixes them, and drains the finished batch. You set the amounts and the mixing time. After you press Start it runs on its own until the tank is empty.

```trend batch
caption: One batch with {{StationData.litersA}} liters of A, {{StationData.litersB}} liters of B and {{StationData.mixSeconds}} seconds of mixing. The times come from a simulation. On your station they depend on the flow.
Step | InstSequence.statState | MixSequence
Level, liters | StationData.level.value
Valve A | valveACmd
Valve B | valveBCmd
Mixer | mixerCmd
Drain valve | drainCmd
```

## Running a batch

### The station screen

```screen MixingStation at batch/filling
caption: Product A is running into the tank.
StateBox | What the station is doing. Green means a batch is running, red means it's held.
AlarmDot | Red together with the alarm lamp.
ValveA | Valve A. The colors are explained in the box below it.
Motor | The mixer.
Level | How much is in the tank.
SafeDot | Safety relay, stop button and level signal. All three have to be green.
[Start] | Starts a batch, or goes on after a hold.
[Hold] | Holds the batch where it is.
[Reset] | Clears faults and the alarm lamp.
```

### Set the recipe

1. Press [Recipe].
2. Tap a number to change it. The station only takes amounts it can handle and corrects anything outside the range.
3. Press [Station] to go back.

```screen MixingStation at batch/recipe
caption: The recipe page.
LitersA | Liters of product A.
LitersB | Liters of product B.
MixSeconds | How long it mixes, in seconds.
Done | Batches since the controller was last switched on.
```

```notice
Don't change the recipe while a batch is running. The new numbers count right away.
```

### Start and stop

1. Check that the three dots on the right are green and the tank is empty.
2. Press [Start] on the screen or the start button on the panel. The run lamp comes on.
3. Wait until the screen says *Ready for a batch* again. The run lamp goes off and the counter goes up by one.

To stop in the middle, press [Hold]. The valves close and the mixer stops. [Start] goes on where it left off.

```warning
[Hold] and the stop button are not an emergency stop. The station can start again when somebody presses Start. Lock out the power before you work on it.
```

## How a batch runs

The station goes through the steps below in this order. Each one ends when its condition is met, not after a fixed time. Only mixing runs on a timer.

```steps MixSequence
caption: The steps of a batch. The numbers are the ones a technician sees in the controller.
watch: InstSequence.statState
0 | Ready | Everything is closed and off. The screen says *Ready for a batch*.
-> 10 | Start is pressed, the tank holds less than {{MixSequence.EMPTY_LITERS}} liter and nothing blocks the station.
10 | Fill A | Valve A is open. The screen says *Filling product A*.
-> 20 | The amount of product A is in the tank.
20 | Fill B | Valve B is open. The screen says *Filling product B*.
-> 30 | The amounts of A and B together are in the tank.
30 | Mix | The mixer runs. The screen says *Mixing*.
-> 40 | The mixing time is over. Time from before a hold counts.
40 | Drain | The drain valve is open. The screen says *Draining*.
-> 0 | The tank holds less than {{MixSequence.EMPTY_LITERS}} liter. The batch is counted.
side 90 | Held | All valves are closed and the mixer is off. What's in the tank stays there. The screen says *Held. Fix it, reset, start again*.
-> back | Start is pressed and nothing blocks the station any more.
any but 0 -> 90 | Somebody presses Hold or the stop button, something in chapter 4 blocks the station, or filling or draining takes longer than {{MixSequence.STEP_TIMEOUT}}.
```

## When it stops

### Start again after a hold

1. Look at the station screen. A red valve, a red mixer or a red dot shows where the problem is.
2. Fix it. The table below says how.
3. Press [Reset]. The alarm lamp goes off.
4. Press [Start]. The batch goes on in the step it was in.

```screen MixingStation at stuckvalve/stuck
caption: Valve A didn't open in time. The batch is held and valve A is red.
StateBox | The batch is held.
ValveA | This valve has the fault.
AlarmDot | The alarm stays on until somebody presses [Reset].
```

### Faults {#faults}

```alarms
Screen says held, no alarm lamp | Somebody pressed Hold on the screen. | Holds the batch. | Press [Start]. | run: hold
Screen says held, no alarm lamp, and nobody pressed Hold | Filling or draining took longer than {{MixSequence.STEP_TIMEOUT}}. | Holds the batch. | Check the supply, the hand valves and the outlet. Then press [Start]. The {{MixSequence.STEP_TIMEOUT}} start over. | run: slow
Alarm lamp, dot *Stop button* red | The stop button is pressed in or its wire is broken. | Holds the batch right away. | Release the button. Press [Reset], then [Start]. | run: stop
Alarm lamp, dot *Safety relay* red | The safety relay is off. | Closes all valves and stops the mixer right away. | Clear the cause and switch the relay back on. Press [Reset], then [Start]. | run: safety
Alarm lamp, dot *Level signal* red | The level sensor or its wire is broken. The level on the screen is the last good one. | Holds the batch right away. | Repair the sensor or the wire. Press [Reset], then [Start]. | run: brokenwire
Alarm lamp, all dots green, level over 190 liters | The tank is too full. | Holds the batch. | Lower the level by hand to under 189 liters. Find out why it got too full before you go on. | run: toofull
A valve is red | The valve wasn't open or closed {{InstValveA.travelTime}} after its command, or both of its switches are on. | Closes all valves and holds the batch. | Check the air, the valve and its two switches. Press [Reset], then [Start]. | run: stuckvalve
The mixer is red | The mixer gave no running signal {{MotorStarter.feedbackTime}} after it was switched on. | Stops the mixer and holds the batch. | Check the motor protection and the contactor. Press [Reset], then [Start]. | run: mixerfault
Start does nothing, screen says ready | There's still product in the tank. | Waits. | Empty the tank by hand, to under {{MixSequence.EMPTY_LITERS}} liter. | run: notempty
```

### After a power failure

The controller forgets the batch, the counter and any changed recipe. It comes back with the screen on *Ready for a batch* and the amounts from the table in [Settings](#settings). If there's product left in the tank, empty it by hand before you start again.

## Settings

The station corrects a number outside its range to the nearest one it takes.

```settings
Product A | StationData.litersA | liters | How much of product A goes into a batch.
Product B | StationData.litersB | liters | How much of product B goes into a batch.
Mixing time | StationData.mixSeconds | seconds | How long the mixer runs in a batch.
```

## For the technician

### Inputs

```io inputs
startPb | Start button on the panel, normally open
stopOk | Stop button on the panel, normally closed. On means not pressed.
resetPb | Reset button on the panel, normally open
safetyOk | Safety relay. On means healthy.
valveAOpen | Valve A, limit switch open
valveAClosed | Valve A, limit switch closed
valveBOpen | Valve B, limit switch open
valveBClosed | Valve B, limit switch closed
drainOpen | Drain valve, limit switch open
drainClosed | Drain valve, limit switch closed
mixerRunning | Mixer contactor feedback
tankLevelRaw | Tank level, 0 to {{StationData.levelConfig.scaledHigh}} liters over 0 to {{StationData.levelConfig.rawHigh}}
```

### Outputs

```io outputs
valveACmd | Opens valve A. It closes when the output is off.
valveBCmd | Opens valve B. It closes when the output is off.
drainCmd | Opens the drain valve. It closes when the output is off.
mixerCmd | Mixer contactor
runLamp | Run lamp, on while a batch is running
alarmLamp | Alarm lamp, on until somebody resets the alarm
```

### Times and limits in the program

| What | Value | Where |
|---|---|---|
| Longest travel of a valve | {{InstValveA.travelTime}} | `ValveOnOff`, travelTime |
| Longest wait for the mixer's running signal | {{MotorStarter.feedbackTime}} | `MotorStarter`, feedbackTime |
| Longest time for filling or draining | {{MixSequence.STEP_TIMEOUT}} | `MixSequence`, STEP_TIMEOUT |
| Tank counts as empty below | {{MixSequence.EMPTY_LITERS}} liter | `MixSequence`, EMPTY_LITERS |
| Tank is too full from | {{StationData.levelConfig.limitHighHigh}} liters for {{StationData.levelConfig.delayTime}} | `StationData`, levelConfig |

## What this manual doesn't cover

This manual describes what the control program does. It isn't a risk assessment, and it doesn't replace the electrical drawings or the manuals of the valves, the mixer, the level sensor and the safety relay.
