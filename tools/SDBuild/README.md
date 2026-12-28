# SDBuild

One tool for SIMATIC SD + TIA Openness (V21). It builds whole projects from text job files, builds Unified HMI screens from a spec, and has probing helpers. Details and file formats are in `skills/openness-ref/reference.md` (SIMATIC SD section).

**SDBuild changes projects** (`build`, `hmi`). For read-only exports, use `tools/TiaExport`.

## Build

```
cd tools\SDBuild
dotnet build -c Release
```
Or run straight from the folder with `dotnet run -- <mode> ...`.

## Modes

| Mode | What it does | Changes a project? |
|---|---|---|
| `export [folder]` | hardware.txt + tags.txt + every UDT and block of every PLC in the open project | No |
| `build <job file or folder>` | new project: hardware + network, tags, SCL sources, UDTs, blocks, compile, save | Creates a **new** project |
| `add <job> --dry` | show what would be added or replaced in the open project | No |
| `add <job>` | add a job's blocks, data types and tags to the open project, compile. Stops if a name already exists | **Yes, the open project. Never saves** |
| `add <job> --replace` | same, and overwrite blocks that exist. They're exported to `Openness\Backups` first | **Yes, the open project. Never saves** |
| `cards <file> [--dry]` | add IO cards to the CPU rack of the open project, with start addresses and 4-20 mA | **Yes, the open project. Never saves** |
| `probe [word]` | list Openness methods containing the word, from the DLLs (no TIA needed) | No |
| `catalog <text> [text..]` | search the hardware catalog (TIA without UI) and print TypeIdentifiers | No |
| `hmi <spec file>` | create HMI tags and rebuild the prefixed (`Gen_`) screen items in the open project, then save | **Yes, the open project** |
| `dump <screen> <item>` | print every property of one screen item | No |

## How `add` stays safe

It changes nothing until all of this is OK: exactly one project is open, no name exists already (or you said `--replace`), no fail-safe block is touched, existing tags have the same type and address, and every block that gets replaced has been backed up. After that it compiles and stops. **Ctrl+S keeps the change, closing without saving drops it.**

Ran in TIA V21 on 2026-12-23 on a test project: replaced a ladder and an SCL block, with backup and a new tag, 0 errors. The instance DB of a changed FB was updated by the compile. Blocks in folders, data types and projects with several PLCs are only tested against `tools/mock-tia`.

## Known gaps

- `add` puts new blocks in the root folder. Replaced ladder blocks and data types stay in their folder.

- `export` and `build` walk `project.Devices` and device folders only. IO stations in `UngroupedDevicesGroup` are not in hardware.txt (TiaExport includes them).
- `build` adds CPUs and HMIs only. IO cards have their own command, `cards` (file format at the top of that part in `Extras.cs`).
- `cards` ran in TIA V21 on 2026-12-23: 8 cards in free slots with the right addresses. 4-20 mA was refused there, most likely because the channels take their settings from the template. The tool now says to set it by hand.
- `constants.txt` ran in TIA V21 (6 constants accepted, 0 compile errors). An `hmi` spec with `rect` and `start` was built in TIA V21 on 2026-12-28 and used on a panel, no FAIL lines reported.
- `hmi` saves the open project at the end. Archive first if you're unsure.

## History

2026-12-23: `hmi` specs can have rectangles (`rect`) and set the start screen (`start`).

2026-12-23: `Extras.cs`. PLC user constants from `<PLC>/constants.txt` in `build` and `add` (if TIA refuses them, the numbers are typed into the arrays and the build goes on), and the `cards` command.

2026-12-23: `add` mode (`Add.cs`). `build` now also counts files that didn't import as errors, so it can't say BUILD OK with blocks missing.

2026-12-14: added to the repo from `%USERPROFILE%\Openness\SDBuild\Program.cs` (the version with catalog/hmi/dump). The only edits were two error messages that named a test project's devices; they're generic now.
