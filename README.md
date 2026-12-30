# TIA Openness

Gives any AI (Claude, Grok, ChatGPT...) what it needs to work on Siemens TIA Portal V21 programs, **by your own company's programming guidelines**. Tell your AI what you want:

| Mode | You get | Say |
|---|---|---|
| **Review** | A report: faults, breaks of your guidelines, exactly what to change | "Review this project" |
| **Explain** | What a program does, how the sequence runs, why an output won't come on, what changed | "Explain this project", "Why won't the pump start?" |
| **Manual** | A PDF for the customer or the operators | "Make the manual for this machine" |
| **Write** | New or changed PLC code in ladder or SCL, checked and tested before it goes into TIA | "Write a block that...", "Fix finding M2" |

**Before you get any code, the AI runs it.** It simulates your machine around the program (valves that open, a tank that fills), plays a whole cycle, breaks things on purpose, and fixes what goes wrong first. No PLC or PLCSIM needed.

**A new project starts with a plan, not with code.** The AI only asks what your job needs: a few things that turn on and off get no questions about valves or recipes. It writes a short plan, talks it through with you, and builds nothing before you approve. Then you choose: one AI does it, or a team, where the agent that writes the tests never sees the code.

**It gets better with every job.** Blocks that worked and mistakes that got fixed go into your own library, in your AI's project, never in here. The next job starts from those.

**It makes the manual for your customer.** A PDF with your real screens, how to run the machine, every step and what moves it on, and what each alarm means and how to clear it. The tool compares the steps, buttons, numbers and alarms with the program and won't make the PDF while one of them doesn't match. See [an example](examples/mixing-station/manual.pdf).

## Get your project out of TIA

Ask your AI **"how do I export?"** and it gives you this. Or do it now:

1. In TIA V21, open your project and compile it: right-click the PLC > **Compile > Software (rebuild all)**.
2. **First time:** open `cmd`, paste this, press Enter. It downloads the tool and exports right after:

```
cd /d "%USERPROFILE%" && curl -L -o tia-openness.zip https://github.com/shantooofi-oss/tia-openness/archive/refs/heads/main.zip && tar -xf tia-openness.zip && tia-openness-main\export.cmd
```

3. **Every time after that:** double-click `export.cmd` in the `tia-openness-main` folder in your user folder.
4. Click **Yes to all** if TIA asks. A folder opens with your zip. Give that zip to your AI.

It only reads. It never changes or saves your project. You need TIA V21 with Openness, the .NET SDK, and your Windows user in the group **Siemens TIA Openness**.

## Start

**1. Connect your AI to this repo**

| AI | How |
|---|---|
| Claude | In a Project: add this repo from GitHub to the project's context |
| Grok | Connect GitHub under Connectors, then make a project |
| Any other | Upload `AGENTS.md`, the `skills` folder and `tools/tiaplc/tiaplc.pyz` |

Then paste the prompt from [docs/project-prompt.md](docs/project-prompt.md) into the project's instructions. It tells the AI to read this repo first, so you don't have to say it in every chat.

**2. Post your company's programming guidelines to your AI** (once). In the project's files, or as an upload in the chat. PDF or Word is fine. They're **not** in this repo and never go in it, your AI works from what you gave it. If it can't find any, it asks. More: [docs/guidelines.md](docs/guidelines.md).

**3. Export your project** (for Review, Explain, and changes to an existing program). See above: `export.cmd`. You get one zip.

**4. Paste one of these**, with the zip:

```
Read AGENTS.md in the TIA Openness repo and REVIEW this project.
What the machine does:
Main sequence:
Safety-related parts:
What I'm worried about:
```

```
Read AGENTS.md in the TIA Openness repo and EXPLAIN this project.
It's for: engineer / technician / operator
What I want to understand:
```

```
Read AGENTS.md in the TIA Openness repo and WRITE this:
What it should do:
What stops it:
Signals (name, address, NO/NC):
New project, or into the one I have open:
```

The AI asks for the rest, including whether you want ladder or SCL.

**A whole new project?** Just say "new project" and what it should do. To go on later: "continue <job>".

**Got an IO list?** Just paste the file, any format, no message needed. The AI makes a clean list out of it, shows you how it read it, waits for your OK and then asks if you want the project built. No list yet: fill in [docs/io-list-template.csv](docs/io-list-template.csv).

**5. Code from Write mode** comes as one job file. In `tools\SDBuild`:

```
dotnet run -- add MyJob.txt --dry        shows what would happen
dotnet run -- add MyJob.txt              adds it to the open project, never saves
```

Check it in TIA, then Ctrl+S. To undo, close without saving. Want something changed? Tell the AI, or change it in TIA and send a new export.

## What's in here

```
AGENTS.md                    what every AI reads first
export.cmd                   double-click it to export the project that's open in TIA
skills/
  tia-export/                the quick answer to "how do I export?"
  new-project/               questions, plan, approval, hardware checklist, going on later
  team/                      several agents: one writes, one tests without seeing the code, one reviews
  library/                   your own proven blocks and fixed mistakes, kept in your AI's project
  program-review/            Review mode
  program-explain/           Explain mode
  program-write/             Write mode, ladder and SCL syntax
  simulate/                  how the AI runs a program with a simulated machine
  manual/                    the customer's manual, as a PDF
  io-list/                   from an IO list in any format to tags and IO cards
  company-guidelines/        how the AI uses the guidelines you post to it
  openness-ref/              proven TIA Openness calls and fixes
tools/
  TiaExport/                 read-only export of the open project (C#)
  SDBuild/                   builds projects, adds blocks, makes HMI screens (C#, changes projects)
  tiaplc/                    analyzer and PLC simulator (Python)
  mock-tia/                  pretend TIA for testing the tools
templates/                   ready blocks with tests
examples/                    a mixing station with its simulated machine and its manual, and what the output looks like
docs/                        your guidelines, list of checks, how to write tests and manuals, sources
```

## What's proven

| Part | State |
|---|---|
| TiaExport 0.2.0 | Ran in TIA V21 on two test projects |
| TiaExport 0.3 | CPU settings, module channels and HMI bindings ran in TIA V21 (2026-12-23). Software units, screen groups and HMI alarms are only tested against the mock. Version 0.5 exported a practice plant with 30 tanks on 2026-12-29: 161 blocks and data types, one screen with its colors and fonts, 0 failed. Version 0.6 added the PLC constants, on the same project |
| `export.cmd` | Ran on a real PC with TIA V21 (2026-12-29): downloaded, built and exported an empty project and a practice plant with 30 tanks. Updating, errors and folders with spaces are only tested in a Windows emulator |
| SDBuild `build`, `export`, `hmi` | Ran in TIA V21. The newest `build` made the template project on 2026-12-23 |
| SDBuild `add` | Ran in TIA V21 on a test project (2026-12-23): dry run, replacing a ladder and an SCL block, backup, new tag. New data types and constants ran on 2026-12-28. Not tried yet: replacing blocks in folders or data types, more than one PLC. Use `--dry` first |
| SDBuild `cards` | Ran in TIA V21 (2026-12-23): 8 cards in free slots with the right addresses. 4-20 mA had to be set by hand |
| tiaplc | Tested on a real export, real TIA ladder and FBD files, and a planted bug for every check |
| Simulated machine | New (2026-12-28). Ran the mixing station and a practice plant with 30 tanks through whole batches and faults, and found real mistakes in the second one. Not used on a real job, and not compared with PLCSIM or a real CPU yet |
| Optional page to click through a program | Same results as the simulator on the templates, the mixing station and 1,400 random programs. Tried in Chrome |
| Mixing station demo | Passes the check and its tests in the simulator. Not compiled in TIA yet |
| Manual | New (2026-12-28). Made one for the mixing station and one for a practice plant with 30 tanks (all 37 alarms and messages in it came up in a run). No customer has used one yet |
| New project, library | New (2026-12-28). Saving a block with its tests in one file and comparing a saved job with a newer copy both work in the tool. The steps haven't been used on a real job yet |
| Team of agents | New (2026-12-28). Not used on a real job yet |
| IO list | New (2026-12-28). The IO cards in the parts list went into a TIA V21 project. The steps haven't been used on a real job's list yet |
| Company guidelines | Tested with one real company's guidelines on a real project, with the Siemens starter, and with a made-up company that names everything differently. No other company has used it yet |
| Templates | Pass the check with the Siemens starter and the simulator, and compiled in TIA V21 with 0 errors (2026-12-23). `MotorStarter` changed after that and has to be compiled again. Not run on a machine |

## Rules for this repo

- **It's public. No customer or company data, ever:** no project files, exports, names, IP addresses, passwords, site details or company guidelines.
- **Only proven content** goes into `openness-ref`. Mark everything else.
- **Changes go through a pull request.** The tests have to pass.

## Disclaimer

Not a Siemens product, and not connected to Siemens. TIA Portal and SIMATIC are Siemens' trademarks.

This is only here to save time. It doesn't replace an engineer. Check and test everything yourself before using it. The authors and the companies they work for are not responsible for errors, damage or losses that come from using it. Full text: [DISCLAIMER.md](DISCLAIMER.md).
