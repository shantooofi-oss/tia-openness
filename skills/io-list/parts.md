# CPUs and IO cards

Only what we've had in a real TIA V21 project. "Proven" means TIA took the article number and the card got its address. It doesn't mean it was wired and tested. Anything else: look it up, and say it's not proven.

## CPU

| Article number | What | Built in | State |
|---|---|---|---|
| `6ES7 512-1CK01-0AB0` | CPU 1512C-1 PN | 32 DI, 32 DQ, 5 AI, 2 AQ | Proven, FW V2.9 |

Use the built-in IO first.

## IO cards for the CPU rack (S7-1500)

| Article number | What | Fits | Takes | State |
|---|---|---|---|---|
| `6ES7 521-1BL00-0AB0` | DI 32x24VDC HF | 24 VDC inputs | 4 input bytes | Proven 2026-12-23, V2.2 |
| `6ES7 522-1BL01-0AB0` | DQ 32x24VDC/0.5A HF | 24 VDC outputs up to 0.5 A | 4 output bytes | Proven 2026-12-23, V1.1 |
| `6ES7 531-7MH00-0AB0` | AI 16xI BA | Current only (4-20 mA). No voltage, no RTD | 32 input bytes | Proven 2026-12-23, V1.0. The 4-20 mA setting has to be done by hand, see below |

**Not in here yet:** analog output cards, voltage and RTD cards, 120 VAC and relay cards, ET200SP, S7-1200, F-cards.

## Adding them

`cards.txt`, one card per line:

```
PlcName | Card name | Article number | Input start or - | Output start or -
PLC_1 | DI32_1 | 6ES7 521-1BL00-0AB0 | 200 | -
PLC_1 | DQ32_1 | 6ES7 522-1BL01-0AB0 | - | 200
PLC_1 | AI16_1 | 6ES7 531-7MH00-0AB0 | 300 | -
```

In `tools\SDBuild`, with the project open in TIA: `dotnet run -- cards cards.txt --dry`, then without `--dry`. It never saves. In a dry run every card says the same slot, because nothing is placed yet.

**4-20 mA by hand:** device view > the AI card > Properties > Module parameters > Channel template > Inputs > Current, 4..20 mA.

## Adding a part to this list

After it worked in TIA: article number, firmware, what signals it fits, how many bytes it takes, date. No project or customer names.
