# Ladder as text (SIMATIC SD, .s7dcl)

How to write ladder that TIA V21 imports. The last column says how sure each line is:
**Proven** = compiled in TIA V21 by the authors. **Export** = seen in a real TIA export or in Siemens' documentation. **Community** = others report it works. **Unproven** = test it first.

## Block frame

```
{
    S7_BlockTitle := "BLOCK_TITLE";
    S7_Optimized := "TRUE";
    S7_PreferredLanguage := "LAD";
    S7_Version := "0.1"
}
FUNCTION_BLOCK "MotorStarter"
    VAR_INPUT
        startPb : Bool;
        feedbackTime : Time := T#3s;
    END_VAR
    VAR_OUTPUT
        runCmd : Bool;
    END_VAR
    VAR
        instFeedbackDelay : TON_TIME;
    END_VAR

    {
        S7_Language := "LAD";
        S7_NetworkComment := "NW1_COMMENT";
        S7_NetworkTitle := "NW1_TITLE"
    }
    NETWORK
        RUNG wire#powerrail
            Contact( #startPb )
            Coil( #runCmd )
        END_RUNG
    END_NETWORK
END_FUNCTION_BLOCK
```

- **Every NETWORK needs its own `{ S7_Language := ... }` right before it.** Without it the import fails with "expecting END_FUNCTION_BLOCK".
- The last entry in a `{ }` has no `;`.
- `#name` is local, `"name"` is global, `"Db".member` is a DB value.
- `FUNCTION "Name" : Void` and `ORGANIZATION_BLOCK "Name"` work the same way.
- A ladder block can hold SCL networks: `{ S7_Language := "SCL" }` and plain SCL lines between NETWORK and END_NETWORK. A block that's all SCL uses `S7_EditorMode := "SCL"` instead of `S7_PreferredLanguage`.
- Instance DB: `DATA_BLOCK InstPump1 : MotorStarter` + `END_DATA_BLOCK`.
- Save as **UTF-8 with BOM**. SDBuild does it for job files.

## Texts (.s7res, same name as the block)

```yaml
MultiLingualTexts:
  - id: NW1_TITLE
    en-US: Run command
  - id: NW1_COMMENT
    en-US: Start latches it. Stop drops it.
```

Put quotes around a text that has `#` or `: ` in it, or the import fails or cuts it off.

## Branches

```
RUNG wire#powerrail
    Contact( #startPb )
    wire#w1                      <- the point where the branch joins
    Contact( #stopOk )
    Coil( #runCmd )
END_RUNG
RUNG wire#powerrail
    Contact( #runCmd )
END_RUNG wire#w1                 <- this branch ends at w1: startPb OR runCmd
```

- 3 or more in parallel: one more `RUNG ... END_RUNG wire#w1` for each.
- A branch can also start at a wire: `RUNG wire#w1 ... END_RUNG` gives a second output from that point.
- Number the wires w1, w2, ... inside a network.

## Instructions

| What | Text | Proof |
|---|---|---|
| NO / NC contact | `Contact( #a )` / `I_Contact( #a )` | Proven |
| Invert the power flow | `Not()` | Export |
| Coil / set / reset | `Coil( #a )` / `S_Coil( #a )` / `R_Coil( #a )` | Proven |
| Inverted coil | `I_Coil( #a )` | Export |
| Edge of a tag | `P_Contact( operand := #a, bit := #statEdge )`, `N_Contact` | Proven |
| Edge of the power flow | `P_Trig( #statEdge )`, `N_Trig( #statEdge )` | Proven (P_Trig), Community (N_Trig) |
| Compare | `{ S7_Templates := "SrcType := Int" }` then `GT_Contact( in1 := #a, in2 := 100 )`. Also `EQ_ NE_ LT_ GE_ LE_` | Proven (GT, EQ), Export (LT), Community (rest) |
| In range / outside | `InRange( min := 0, in := #a, max := 10 )`, `OutRange` | Community |
| Move | `Move( in := 100, out1 => #a )` | Proven |
| Add | `{ S7_Templates := "SrcType := Int" }` then `Add( in1 := #a, in2 := #b, out => #c )` | Proven |
| Sub, Mul, Div | same shape as Add | Community |
| On-delay timer | `{ S7_Templates := "time_type := Time" }` then `#instDelay.TON( pt := T#5s, et => )` | Proven |
| Off-delay, pulse | `.TOF(`, `.TP(` the same way, with `TOF_TIME`, `TP_TIME` | Proven (TOF), Unproven (TP) |
| Timer output later | `Contact( #instDelay.Q )` | Proven |
| Counter | `{ S7_Templates := "value_type := Int" }` then `"CountDb".CTU( r := #reset, pv := 5, cv => #count )` | Proven |
| Set/reset box, reset wins | `S_SR( operand := #a, r1 := wire#w2 )` | Export |
| FB call | `"InstPump1"( startPb := "startPb", runCmd => "pumpRun" )` | Proven |
| Multi-instance call | `#instPump1( startPb := #start )` | Export |
| FC call | `"FcName"( in1 := #a )` | Export |
| Jump, label, return | `JumpCoil( LABEL )`, `Label( LABEL )`, `Return()` | Export. Avoid jumps |

- A static edge bit must be in **Static or a DB, never in Temp**. A temp forgets it every scan, so the edge fires all the time.
- Wrong `S7_Templates` name? The import error lists the allowed names. Copy from there.
- Not sure how something is written? Build it by hand in TIA, export it, copy the text.

## What SIMATIC SD can't do

- No STL, no GRAPH, no `AT`. Know-how protected blocks don't export.
- **"IEC check" isn't exported.** Set it again after an import.
- **Every OB comes in as a program cycle OB** with a new number. For other OB types, create the OB by hand and paste the code in.
- Block numbers only stay when they were set by hand.
- PLC supervisions and alarms aren't exported.
- Importing replaces the **whole** block. To change a block, start from its export.

Sources: our own tests (`skills/openness-ref/reference.md`), Siemens STEP 7 V21 documentation and V20 update readmes, see `docs/sources.md`.
