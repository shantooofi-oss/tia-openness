# TiaExport

Read-only export of an open TIA Portal V21 project, made for AI program review.

**It never saves, compiles, imports, deletes or changes anything in your project.** It only reads the project and writes files to your user folder.

**Quickest way:** double-click `export.cmd` in the main folder. It builds this tool when needed, runs it and opens the folder with the zip. The rest of this page is what it does, by hand.

## One-time setup

You need:
- TIA Portal V21 with the Openness option
- Your Windows user in the local group **Siemens TIA Openness**
- .NET SDK (for `dotnet build`)

Build it once:
```
cd tools\TiaExport
dotnet build -c Release
```
The exe is at `tools\TiaExport\bin\Release\net48\TiaExport.exe`.

## Every review

1. Open the project in TIA Portal and **compile the PLC software (rebuild all)**. Inconsistent blocks won't export.
2. Run it:
   ```
   TiaExport.exe
   ```
   If more than one project is open, add part of the name: `TiaExport.exe "Line2"`.
3. Click **Yes to all** if TIA asks for Openness access (the prompt can hide behind other windows).
4. It prints the zip path, e.g. `C:\Users\<you>\Openness\Reviews\MyProject_20261214_101500.zip`.
5. Upload the zip to your AI with a short description of the project (see the main README).

## What's in the zip

| File | What |
|---|---|
| `project_info.txt` | project name, path, export time |
| `hardware.txt` | `Device \| Item \| TypeIdentifier [\| IP]`: PLC stations and IO stations |
| `export_log.txt` | everything printed on screen, including every FAIL |
| `<PLC>/tags.txt` | `Table \| Name \| DataType \| Address` |
| `<PLC>/constants.txt` | PLC user constants, only when there are any: `Table \| Name \| DataType \| Value` |
| `<PLC>/**/*.s7dcl` | UDTs and blocks as SIMATIC SD text, in the same folders as in TIA |
| `<PLC>/**/*.s7res` | network titles and comments |
| `<PLC>/Unit_<name>/...` | blocks and data types of software units |
| `settings/<CPU>_cpu.txt` | every readable CPU setting: access level, web server, PUT/GET, cycle time... Anything named like a password is never read |
| `settings/channels.txt` | every module channel with its settings (analog range, smoothing, diagnostics) |
| `HMI_<name>/connections.txt` | WinCC Unified HMI connections |
| `HMI_<name>/tags.txt` | one line per HMI tag: name, connection, PLC tag, data type, etc. |
| `HMI_<name>/screens/<screen>.txt` | every screen item: type, name, position/size, text, dynamizations (property → tag, range tables), events (script code), faceplate interface bindings. Screens in screen groups too |
| `HMI_<name>/DiscreteAlarms.txt`, `AnalogAlarms.txt` | HMI alarms, one per line |

## Not exported (yet)

- WinCC **Comfort/Advanced** (classic) HMIs. Only WinCC Unified is exported
- What's inside faceplate types, and HMI global scripts
- Single-instance IEC timer DBs under System blocks > Program resources
- Know-how protected blocks (they show as SKIP)

## Status

v0.6.0.
- 0.1.0: PLC export from SDBuild (proven on V21) + IO stations, log, zip, project pick. First run on a test project (2026-12-14) OK.
- 0.1.1: know-how protected blocks show as SKIP with a clear message.
- 0.2.0: WinCC Unified HMI export (connections, tags, screens). Read-only, uses only property getters. First run on a test project (2026-12-14) OK: 125 tags, 1 screen, 81 items.
- 0.2.1: range tables now show From/To/Value, and faceplate interface lines show what each property is bound to (both were missing in 0.2.0).
- 0.3.0: CPU settings, module channels, software units, HMI screen groups and alarms. First run on a test project (2026-12-23) OK: 297 settings, 349 channels, and faceplate bindings and range values are there now. Software units, screen groups and HMI alarms weren't in that project, so those are only tested against `tools/mock-tia`. If one of the new parts fails, it logs that and the rest of the export still works.
- 0.3.1: leaves out settings that only print a type name.
- 0.3.2: prints the disclaimer at the end.
- 0.4.0: new name, TiaExport. Same tool.
- 0.5.0: colors, borders and fonts of screen items. Ran in TIA V21 on 2026-12-29 through `export.cmd`: 161 blocks and data types, 305 channels, 232 HMI tags and 1 screen with 356 items, 0 failed. The main program matched the job file it was built from.
- 0.6.0: PLC user constants, they were missing before. Ran in TIA V21 on 2026-12-29: 6 constants, 0 failed.
