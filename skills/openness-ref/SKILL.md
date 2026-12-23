---
name: openness-ref
description: Proven TIA Portal V21 Openness calls, attribute codes, SIMATIC SD syntax, WinCC Unified reflection recipes and known fixes, all tested on real hardware. Use before writing or debugging any TIA Openness C# code, SDBuild job files, or SIMATIC SD (.s7dcl) blocks.
---

# TIA Openness reference

The full reference is [reference.md](reference.md). It holds only things that ran on TIA V21.

## How to use it

1. **Check reference.md first.** If it covers the task, use exactly those calls and names.
2. **Then check the Siemens Openness skills** (linked in AGENTS.md) for anything reference.md doesn't cover.
3. **If neither covers it, say you're guessing** and give the user a probe to confirm it (see "How to probe something new" in reference.md). Don't present guessed API names as fact.
4. **Look in Gotchas and fixes first** for any error the user pastes. Most errors seen so far are in that table.

## Working style for Openness code

- One step at a time. The user builds, runs and pastes the output back.
- Tools stay generic: no hardcoded project names, user paths or device names.
- Never save or download for the user. The tool stops after compile, and a person saves and downloads.
- When something new is proven, give the user the exact lines to add to reference.md, plus a changelog row.
