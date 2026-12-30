# Block templates

Ready blocks in the Siemens style (`docs/siemens-starter.md`), each with its own tests. Start from one of these when writing something new, and rename things to your company's style.

| Block | Language | What it does |
|---|---|---|
| `MotorStarter` | Ladder | Start/stop with seal-in, interlock, feedback fault |
| `MotorReversing` | Ladder | Forward/reverse with interlock and changeover delay |
| `AlarmLatch` | Ladder | Alarm with delay, latch, acknowledge, lamp |
| `ValveOnOff` | SCL | On/off valve, two limit switches, travel time fault, fails closed |
| `AnalogInput` | SCL | Scaling, broken wire check (0..10 V, 4..20 mA and ±10 V), HH/H/L/LL limits |
| `LimitAlarm` | SCL | One limit with deadband and delay (used by AnalogInput) |
| `ScaleLinear` | SCL (FC) | Raw value to engineering units (used by AnalogInput) |
| `PumpLeadLag` | SCL | Two pumps take turns, the second one helps |
| `BatchSequence` | SCL | Step sequence: fill, mix, drain. The pattern for any sequence |
| `typeAnalog` | SCL | Data types for AnalogInput |

**How far they're proven**

| Step | State |
|---|---|
| Faults and the Siemens starter guidelines (`tiaplc check`) | OK, nothing Critical or Major |
| Simulator (`tiaplc test`) | All tests pass, and the tests catch planted mistakes |
| Compile in TIA V21 | **OK, 2026-12-23**, CPU 1512C-1 PN FW V2.9: 0 errors. One warning (`ValveOnOff` read its own output) was fixed and compiled again with 0 warnings. `MotorStarter` changed on 2026-12-30 (a jammed start button no longer restarts it) and that version hasn't been compiled yet |
| On a real machine | Not done |

```
cd tools\SDBuild
dotnet run -- build ..\..\templates\prove-templates.job.txt
```

That makes a new test project with every template and a demo program that calls them all (`templates/demo`). `prove-templates.job.txt` is made by `python tools/tiaplc/build.py`, so don't edit it by hand.
