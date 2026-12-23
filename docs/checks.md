# Every check tiaplc runs

Made with `tiaplc rules`. Severity is the default, a finding can be higher or lower.

**Faults** always run. **Your guidelines** only run when your company's file asks for them, and the level comes from there (Rule = Major, Rec = Minor). The ID goes in the Check column of that file, see [guidelines.md](guidelines.md).

## Faults

| ID | Severity | What | Why it matters | Source |
|---|---|---|---|---|
| FLT-01 | Major | Same signal driven from more than one place | The last write in the scan wins, so the other logic silently does nothing. | fault check, PLCopen CP12/CP26 |
| FLT-02 | Major | Set but never reset | Once it's on it stays on until the PLC restarts. | fault check |
| FLT-03 | Major | Logic switched off with a constant | A FALSE in series (or TRUE in parallel) was usually left from testing and hides the real condition. | fault check, styleguide DA009 |
| FLT-04 | Critical | State is set but no step handles it | The sequence stops dead in a state with no code. | fault check |
| FLT-05 | Minor | State can't be reached | Dead code, or a transition is missing. | fault check |
| FLT-06 | Major | State has no way out | The sequence gets stuck there unless something outside resets it. | fault check |
| FLT-07 | Minor | CASE without ELSE | An unexpected value does nothing, with no fault and no recovery. | fault check, styleguide DA017 |
| FLT-08 | Major | Timer or FB instance called more than once per scan | Both calls share the same memory, so timers restart or finish early. | fault check, PLCopen CP20 |
| FLT-09 | Major | Timer has no preset time | PT is 0, so the timer finishes at once or never does anything. | fault check |
| FLT-10 | Critical | Memory kept in a temp | Temps don't survive the scan. Timers, FB instances and edge bits in Temp don't work. | fault check |
| FLT-11 | Major | Edge memory bit used twice | Two edge instructions overwrite each other's memory, so edges get lost. | fault check |
| FLT-12 | Major | REAL compared with = or <> | Rounding means two REAL values are almost never exactly equal. | fault check, PLCopen CP8 |
| FLT-13 | Major | Division with no check for 0 | Dividing by 0 gives an invalid result that spreads through the math. | fault check, styleguide SE001 |
| FLT-14 | Major | Array index not range-checked | An index outside the array stops the CPU or reads the wrong data. | fault check, secure PLC practice 9 |
| FLT-15 | Critical | Loop runs past the end of the array | Access outside the array: programming error, CPU can go to STOP. | fault check |
| FLT-16 | Major | FC output isn't written on every path | On some paths the caller gets a random or old value. | fault check |
| FLT-17 | Info | Read but never written | It always has its start value. Fine for a setpoint, a bug for a signal. | fault check |
| FLT-18 | Info | Written but never read | Leftover logic, or the part that should use it is missing. | fault check |
| FLT-19 | Major | Two tags on the same address | Writing one changes the other. | fault check, PLCopen CP4 |
| FLT-20 | Minor | Block is never called | The code doesn't run. | fault check, PLCopen CP2 |
| FLT-21 | Info | Calls a block that isn't in the export | That logic wasn't reviewed. | fault check |
| FLT-22 | Critical | Blocks call each other in a loop | Recursion can overflow the stack and stop the CPU. | fault check, PLCopen CP13 |
| FLT-23 | Major | Opposite outputs without an interlock | Forward/reverse or open/close can be on together. | fault check, secure PLC practice 7 |
| FLT-24 | Minor | Loop length depends on a condition | If the condition never changes, the scan watchdog stops the CPU. | fault check |
| FLT-25 | Major | Loop counter changed inside the loop | The loop can skip items or never end. | fault check, PLCopen L22 |
| FLT-26 | Major | Program writes to an input | The input image is overwritten every scan, so the write is lost or hides the real signal. | fault check |
| FLT-27 | Minor | Jumps in the code | Jumps skip networks and make the logic hard to follow. | styleguide DA018, PLCopen CP19 |
| FLT-28 | Major | Output written by address | POKE to the output area doesn't show in cross references, and normal logic can overwrite it. | fault check |
| FLT-29 | Minor | FB reads its own output before writing it | It gets last scan's value. TIA warns that it might not be initialized. | fault check, TIA compiler warning, styleguide DA008 |

## Syntax and compile errors

| ID | Severity | What | Why it matters | Source |
|---|---|---|---|---|
| SYN-01 | Critical | Code couldn't be read | TIA will most likely refuse it, or this tool doesn't know the instruction. | syntax |
| SYN-02 | Critical | Name isn't declared | It won't compile. | syntax |
| SYN-03 | Critical | Call doesn't match the block's interface | It won't compile, or an in/out is left open. | syntax |
| SYN-04 | Critical | Types don't match | TIA won't convert this on its own. | syntax |
| SYN-05 | Major | File isn't UTF-8 with BOM | TIA can misread the file. SDBuild adds the BOM for one-file jobs. | SIMATIC SD import |
| SYN-06 | Critical | Name declared twice | The second one overwrites the first on import. | syntax |

## HMI (WinCC Unified)

| ID | Severity | What | Why it matters | Source |
|---|---|---|---|---|
| HMI-01 | Major | HMI tag points to nothing in the PLC | The screen shows ### or an old value. | HMI check |
| HMI-02 | Major | Screen uses an HMI tag that doesn't exist | The item doesn't work at runtime. | HMI check |
| HMI-03 | Major | HMI sets a bit the PLC never clears | The command stays on after one press. | HMI check |
| HMI-04 | Minor | Button does nothing | No event is configured on it. | HMI check |
| HMI-05 | Minor | Item is outside the screen | The operator can't see or reach all of it. | HMI check |
| HMI-06 | Minor | Operator value isn't checked in the PLC | Limits only on the HMI can be bypassed. | HMI check, secure PLC practice 8 |
| HMI-07 | Info | No login on anything that writes | Anyone at the panel can change values. | HMI check |

## Security settings (needs TiaExport 0.3+)

| ID | Severity | What | Why it matters | Source |
|---|---|---|---|---|
| SEC-02 | Minor | CPU has no access protection | Anyone on the network can read and change the program. | security check, secure PLC practices 13 and 14 |
| SEC-03 | Minor | PUT/GET access is allowed | Other devices can read and write CPU data without a password. | security check, secure PLC practices 13 and 14 |
| SEC-05 | Minor | Security events aren't summarized | A flood of events can hide the important ones and load the CPU. | security check |
| SEC-06 | Minor | Web server is on | One more way in. Off unless it's needed, then HTTPS only. | security check, secure PLC practices 13 and 14 |

## Your guidelines: names

| ID | What | Why it matters | Setting |
|---|---|---|---|
| TAG-01 | Names in another style | One style makes names easy to read and search. | `TAG-01 = camelCase` |
| TAG-02 | Special characters in names | Spaces and special letters cause trouble in other tools and languages. |  |
| TAG-03 | Names don't say what they are | The next person has to guess. |  |
| TAG-05 | Plant numbers inside reusable blocks | The block can't be reused as is. |  |
| TAG-06 | Variables without the prefix for their section | You can't see from the name where the value lives. | `TAG-06 = static:stat temp:temp` |
| TAG-07 | Constants in another style | They look like variables. | `TAG-07 = UPPER_SNAKE` |
| TAG-08 | Data types without the prefix | They get mixed up with blocks and tags. | `TAG-08 = type` |
| TAG-09 | Array names aren't plural | The name hides that there's more than one. |  |
| TAG-10 | Names that are too long | They get cut off in the editor and on screens. | `TAG-10 = 24` |

## Your guidelines: block names

| ID | What | Why it matters | Setting |
|---|---|---|---|
| BLK-01 | Block names in another style | One style makes blocks easy to tell from tags. | `BLK-01 = PascalCase` |
| BLK-02 | Instances without the prefix | You can't see that it's instance data. | `BLK-02 = single:Inst multi:inst` |
| BLK-04 | Blocks without the prefix for their kind | You can't see the kind of block from the name. | `BLK-04 = FB:FB_ FC:FC_ DB:DB_` |

## Your guidelines: programming

| ID | What | Why it matters | Setting |
|---|---|---|---|
| PRG-01 | Single instance called inside an FB | The FB can't be used twice. Use a multi-instance or pass it in. |  |
| PRG-02 | Global data used inside an FC or FB | The block can't be reused or tested on its own. |  |
| PRG-03 | STRUCT used instead of a data type | The same structure has to be kept up in several places. |  |
| PRG-04 | FB's static data used from outside | A change inside the FB breaks code somewhere else. |  |
| PRG-05 | Temp read before it's written | The value is random at that point. | always runs |
| PRG-06 | Array doesn't start at 0 or has a typed-in end | Loops and arrays drift apart when the size changes. |  |
| PRG-07 | Non-optimized block | Slower access and fixed offsets. Fine for comm data. |  |
| PRG-08 | ANY pointer | No type check. Variant is safer. |  |
| PRG-09 | Code without comments | Nobody knows later what a network is for. |  |
| PRG-10 | FC keeps data between scans | Data that has to survive belongs in an FB. |  |
| PRG-11 | Instance data written from outside the FB | It goes around the interface, so nobody sees who sets it. |  |
| PRG-12 | Structure passed by value | It's copied on every call. In/out passes it by reference. |  |
| PRG-13 | Memory bits, clock memory or S5 timers | Global, easy to use twice, and not symbolic by nature. |  |
| PRG-14 | Too many parameters | Calls get hard to read. Group them in a data type. | `PRG-14 = 10` |
| PRG-15 | Numbers typed into the code | Nobody knows what 37 means, and it has to be changed in every place. |  |

## Your guidelines: libraries

| ID | What | Why it matters | Setting |
|---|---|---|---|
| LIB-03 | Version number format | Versions can't be compared. |  |
