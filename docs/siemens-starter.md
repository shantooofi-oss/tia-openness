# Starter guidelines, based on the Siemens styleguide

This is not a Siemens document, it's the main points in our own words. Read the [original](https://support.industry.siemens.com/cs/ww/en/view/81318674) too.

<!-- For a company that has no guidelines of its own yet. Copy it to my-guidelines.md, put in your company's name, change what you do differently, and have an engineer confirm it. -->

Company: Siemens styleguide starter
Source: Siemens Programming Styleguide for S7-1200/S7-1500 (81318674), shortened
Confirmed by: 

## Names

| ID | Level | Check | What it says |
|---|---|---|---|
| N1 | Rule | TAG-01 = camelCase | Tags, parameters and members are written in camelCase. |
| N2 | Rule | TAG-02 | Only plain letters and digits in names. |
| N3 | Rule | TAG-03 | Names say what the thing is. |
| N4 | Rule | TAG-06 = static:stat temp:temp | Statics start with stat, temps with temp. Parameters have no prefix. |
| N5 | Rule | TAG-07 = UPPER_SNAKE | Constants are in capitals with underscores. |
| N6 | Rule | TAG-08 = type | Data types start with type. |
| N7 | Rec | TAG-09 | Array names are plural. |
| N8 | Rec | TAG-10 = 24 | Names have 24 characters at most. |
| N9 | Rule | BLK-01 = PascalCase | Block names are written in PascalCase. |
| N10 | Rule | BLK-02 = single:Inst multi:inst | Instance DBs start with Inst, multi-instances with inst. |

## Programming

| ID | Level | Check | What it says |
|---|---|---|---|
| P1 | Rule | PRG-02 | A block uses only its own data and its interface. |
| P2 | Rule | PRG-04 | Statics are used only inside their own FB. |
| P3 | Rule | PRG-01 | FBs inside an FB are multi-instances or passed in. |
| P4 | Rule | PRG-03 | Data types instead of structures. |
| P5 | Rule | PRG-06 | Arrays start at 0 and end with a constant. |
| P6 | Rule | PRG-09 | Code has comments that say what it does for the process. |
| P7 | Rec | PRG-15 | Constants instead of numbers typed into the code. |
| P8 | Rec | PRG-07 | Optimized blocks. |
| P9 | Rec | PRG-12 | Structures are passed as in/out. |
| P10 | Rec | PRG-13 | No memory bits, clock memory or S5 timers. |
| P11 | Rec | read | Error outputs of called blocks are looked at. |
| P12 | Rec | read | Blocks that run over several scans report busy, done and error. |
