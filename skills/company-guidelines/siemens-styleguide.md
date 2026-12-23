# More from the Siemens styleguide

Points from the Siemens "Programming Styleguide for S7-1200/S7-1500" (entry 81318674), V2.0 (05/2020), on top of `docs/siemens-starter.md`. **They're good practice, not your company's rules**, unless your guidelines say so. In a review, report them as Info at most, except where a fault check covers them.

| Siemens ID | In short | Check |
|---|---|---|
| ES006 | IEC check on for every block (SIMATIC SD imports lose it, so set it again) | by hand |
| ES007, SE004 | HMI/OPC UA access off by default, on only where it's needed | by hand |
| NF010 | Names up to 24 characters | read |
| RU005 | Local constants, no magic numbers | PRG-15 |
| SE001 | Check every actual value and report the implausible ones | FLT-13, FLT-14, read |
| SE002 | Give temps a value before use | PRG-05 |
| SE005 | Look at the error outputs of blocks you call | read |
| DA008 | Write each output once per cycle, best at the end, and don't read it back | FLT-01, read |
| DA009 | No dead code in a released program | FLT-03, FLT-20 |
| DA011, DA012 | Blocks that run over several scans: `enable` for continuous jobs, `execute` for one-shot jobs, with `busy`, `done`/`valid`, `error` that exclude each other | read |
| DA013, DA014 | `status` word: 16#0000 done, 16#7000 idle, 16#7001.. running, 16#8001.. errors | read |
| DA016, DA017 | CASE instead of long ELSIF chains, always with an ELSE that reports | FLT-07 |
| DA018 | No jumps | FLT-27 |
| AL003 | `Array[*]` parameters with `UPPER_BOUND` | read |

Siemens names blocks in PascalCase and code elements (tags, parameters, data types) in camelCase.
