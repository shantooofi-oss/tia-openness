---
name: tia-export
description: Give the quick steps and the ready command for getting a project out of TIA Portal V21 into one zip an AI can read. Use when someone asks how to export, extract, pull or get their program, blocks, tags or HMI out of TIA, or when a review, explanation or change needs an export and there isn't one.
---

# Getting a project out of TIA

They want it fast. **Answer right away with the card below, word for word.** No questions first, no background. Leave out the "First time" part if they've done it before.

---

**Get your project out of TIA**

In TIA: open the project, right-click the PLC > **Compile > Software (rebuild all)**.

**First time:** open `cmd`, paste this, press Enter. It downloads the tool and exports right after:

```
cd /d "%USERPROFILE%" && curl -L -o tia-openness.zip https://github.com/shantooofi-oss/tia-openness/archive/refs/heads/main.zip && tar -xf tia-openness.zip && tia-openness-main\export.cmd
```

**Every time after that:** double-click `export.cmd` in the `tia-openness-main` folder in your user folder, or paste:

```
"%USERPROFILE%\tia-openness-main\export.cmd"
```

Click **Yes to all** if TIA asks. A folder opens with your zip. Upload that zip here and tell me what you want: **review**, **explain** or **write**.

It only reads your project, it never changes or saves anything.

---

## After the card

- **They upload the zip:** go on with the mode they asked for. Don't make them ask twice.
- **They only want one block, the tags or the HMI:** same export, it takes everything. Pull out the part they want and give it to them.
- **They want it as text or a list** (all tags, all blocks, the IO list): make it from the zip. `explain` has the IO list and call tree.
- **Something went wrong:** ask for everything in the window, then use the table.

| They see | Do |
|---|---|
| No TIA Portal with an open project | Open the project in TIA V21, then run it again |
| More than one open project | `export.cmd "part of the name"` |
| It hangs at "Connecting to TIA Portal" | TIA is asking for permission. The question hides behind other windows: click **Yes to all** |
| Access or security error | Their Windows user has to be in the local group **Siemens TIA Openness**. IT may have to add them. Log off and on after |
| FAIL on some blocks | Compile > Software (rebuild all), then run it again |
| SKIP, know-how protected | Can't be exported without the password. Say those blocks weren't reviewed |
| The .NET SDK isn't installed | https://dotnet.microsoft.com/download, any current SDK |
| The export tool didn't build | TIA V21 with the Openness option has to be on that PC |
| Downloads from GitHub are blocked | Download the repo as a zip in the browser (**Code > Download ZIP**), unzip it, run `export.cmd` inside |

**They aren't allowed to run tools on that PC:** don't look for a way around it. They can ask IT, run it on another PC with TIA V21, or export blocks by hand in TIA: set **Extras > Settings > Version Control Interface > Export formats** to **SIMATIC SD**, then drag the blocks into a version control workspace. That's from Siemens' help, we haven't tried it, and it leaves out hardware, settings and the HMI.

The zip holds their company's program. It goes to their own AI, never into this repo.
