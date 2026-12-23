# SCL sources (.scl)

## Block frame

```
FUNCTION_BLOCK "ValveOnOff"
TITLE = On/off valve with travel time check
{ S7_Optimized_Access := 'TRUE' }
VERSION : 0.1
   VAR_INPUT
      openRequest : Bool;                 // comment for the interface
      travelTime : Time := T#10s;
   END_VAR
   VAR_OUTPUT
      openCmd : Bool;
   END_VAR
   VAR
      instTravel : TON_TIME;
   END_VAR
   VAR_TEMP
      tempInPlace : Bool;
   END_VAR
   VAR CONSTANT
      STATE_IDLE : Int := 0;
   END_VAR
BEGIN
   // what this part does for the process
   #openCmd := #openRequest;
END_FUNCTION_BLOCK
```

Data type: `TYPE "typeName"` / `VERSION : 0.1` / `STRUCT ... END_STRUCT;` / `END_TYPE`. Global DB: `DATA_BLOCK "Name"` with `VAR ... END_VAR`, `BEGIN`, start values, `END_DATA_BLOCK`.

## Order

One file can hold several blocks: types first, then blocks that get called, then the callers. `tiaplc pack` sorts separate files for you. SDBuild makes SCL blocks **before** it imports ladder, so an SCL block can't call a new ladder block in the same job. Put that call in an OB written as `.s7dcl` (see `templates/demo`).

## Traps

| Trap | Do this |
|---|---|
| A FC keeps nothing between scans | Timers, edges and latches go in an FB's Static |
| Timer in Temp | Static, type `TON_TIME` |
| Timer only called inside an IF | Call it every scan and put the condition on `IN`. It doesn't run while it isn't called |
| `7 / 2` is 3 | `INT_TO_REAL(#a) / 2.0` |
| Int runs over at 32767 | `DInt` for totals |
| REAL compared with `=` | `ABS(#a - #b) < 0.01` |
| Divide | Check the divisor first |
| Array index from a variable | Check or `LIMIT` it first. An index outside the array can stop the CPU |
| `NOT #a = #b` | NOT goes first in SCL. Write `NOT (#a = #b)` or `#a <> #b` |
| Output only written in an IF | Give it a value at the top of an FC |
| `FOR` limit typed in | Use the array's constant, or `UPPER_BOUND` for `Array[*]` |
| FB reads its own output first | Keep the value in a static, write the output at the end. TIA warns otherwise |
| Struct passed as input | In/out, so it isn't copied |
| Member called `Name` or `Title` | Use quotes for `"Name"`, rename `Title` |
| Numbers as states | `VAR CONSTANT` with STATE_ names |

## Sequence pattern

`templates/blocks/BatchSequence.scl` is the pattern to copy: constants for the states, one CASE with an ELSE that goes to the fault state, a step timer that restarts on every state change, stop handled after the CASE so it works from every step, and outputs written from the state in one place at the end.
