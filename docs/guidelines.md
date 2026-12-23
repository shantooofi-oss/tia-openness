# Your company's programming guidelines

There are no company guidelines in this repo, on purpose. You post yours to **your AI**, and it works from them. They never go on GitHub.

## Set it up (once)

1. Add your company's programming guidelines to your AI: in the project's files if it has projects, or as an upload in the chat. PDF, Word, a web page or photos all work.
2. That's it. The AI looks for them before it reviews or writes code. If it can't find any, it asks.

The first time, the AI makes a short version, `my-guidelines.md`, that the checking tool can read. **Compare it with your own document**, put your name in "Confirmed by", and add it to your AI's project files too, so it doesn't have to be made again.

No guidelines at your company? The AI can start from [siemens-starter.md](siemens-starter.md), and you change what you do differently.

## Keep them private

Your guidelines belong to your company. Don't put them in this repo or in a fork of it. Git ignores `my-guidelines.md` here in case it ends up in the folder.

## What the short version looks like

One table. [guidelines-template.md](guidelines-template.md) is an empty one with every setting explained.

| ID | Level | Check | What it says |
|---|---|---|---|
| 4.2.1 | Rule | `TAG-01 = PascalCase` | Tag names are written in PascalCase. |
| 4.2.7 | Rec | `read` | Units are part of the comment. |
| 9.1 | Rule | `ask` | Blocks are released in the company library. |

- **ID:** the number from your own document, so a finding points back to it.
- **Level:** `Rule` = must (Major). `Rec` = should (Minor).
- **Check:** an ID from [checks.md](checks.md) and the tool checks it. `read` = the AI reads the code for it. `ask` = can't be seen in an export, so it asks you.

```
python tiaplc.pyz guidelines my-guidelines.md      is the file OK, and what does it check
```
