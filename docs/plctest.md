# Testing PLC code without a PLC (.plctest)

`tiaplc test` runs your ladder and SCL in a small simulator, scan by scan. Put `BlockName.plctest` next to the block.

```
unit MotorStarter            # the FB or FC to test
scan 100ms                   # scan time, 100 ms if left out

test "no feedback gives a fault"
  stopOk = true              # set an input
  interlockOk = true
  startPb = true
  run 1 scan
  startPb = false
  run 2800ms                 # let time pass: 500ms, 2s, 1m30s, or "3 scans"
  expect runCmd and not fault
  run 500ms
  expect fault

fuzz "never both directions" 10000 scans
  keep interlockOk = true    # stays fixed, everything else changes at random
  always not (runForward and runReverse)
```

| Line | What it does |
|---|---|
| `unit Name` | Test one block. Every test starts with a fresh one |
| `program` | Test the whole program: all cyclic OBs. Set `"tags"` and `"Db".members` in quotes |
| `test "..."` | One scenario |
| `x = value` | Set an input, in/out member (`config.rawLow = 0`), static or tag |
| `run ...` | Run scans or time |
| `expect ...` | Must be true now. Any SCL expression |
| `always ...` | Must be true after **every** scan from the start of this test |
| `fuzz "..." N scans` | Random inputs for N scans, looking for any moment an `always` breaks. The same run every time, `--seed` gives another one |
| `stub NAME = value` | At the top: an instruction or block the simulator doesn't know returns this |

When something fails you get the line, the values and the time. A fuzz test also shows the last input changes that led to it.

**It also stops on:** an array index outside its range, division by 0, a loop that never ends, REAL written to INT without a conversion, blocks nested too deep.

**What it can do:** contacts, coils, set/reset, edges, compares, math, moves, IEC timers and counters, IF/CASE/FOR/WHILE/REPEAT, FBs, FCs, multi-instances, in/outs, UDTs, arrays, most conversions and math functions.

**What it can't:** real IO, communication, motion, PID, system instructions (stub them), fail-safe logic, exact CPU timing. It's a check before TIA, not a replacement for PLCSIM or for testing on the machine.
