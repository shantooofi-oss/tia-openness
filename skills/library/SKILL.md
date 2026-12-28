---
name: library
description: Keep and reuse the engineer's own proven blocks and the mistakes already fixed, in their AI project's files. Use before writing new Siemens PLC code, after a job compiled in TIA or ran on hardware, when an error got fixed, and when someone asks which blocks they already have.
---

# Their own blocks and lessons

The more jobs they do, the more is already written and proven. It only works if every entry says honestly how far it was proven: a bad block in here ends up in every job after it.

It lives in the engineer's own AI project, never in this repo. Their blocks belong to their company.

| File | What's in it |
|---|---|
| `library/index.md` | One line per block. The only file you always read |
| `library/blocks/<Name>.txt` | One block with everything it needs: its data types, the blocks it calls, its tests |
| `library/lessons.md` | What went wrong once, and what fixed it |

## Before you write

1. Read `library/index.md` and `library/lessons.md`. Open a block only when you're going to use it.
2. Order: **their library, then `templates/`, then new.** In their library, the one that's proven furthest wins.
3. Say what you took: "MotorStarter from your library, tested on hardware on the paint farm."
4. Run its tests again in the new job. It worked there, with those signals and that CPU.
5. **You changed it for this job:** then it's a new version, and it starts at "Simulator" again.

No library yet: go on with the templates. Start one after the first job.

## How far it's proven

| Level | Means | Who says so |
|---|---|---|
| **Simulator** | Its tests pass in `tiaplc test` | You, when you ran them |
| **Compiled** | TIA compiled it with 0 errors | The output they pasted |
| **Hardware** | It ran on a real PLC with real signals and did what it should, faults too | Only the engineer |

Never move a block up on your own. "It works" can mean any of the three: ask which one.

## After a job

Ask once, when there's something worth keeping: "These two blocks compiled in TIA. Should I put them in your library?" Then, for each one:

- **General, not only for this machine.** Names from the job and fixed numbers go out, or become inputs. That's a change: run the tests again.
- **Already in there:** replace the old one if the new one is better, and say what's different. Never two versions next to each other.
- **One file:** `python tiaplc.pyz pack <folder> -o <Name>.txt`. Add a line `@@@ <Name>.plctest` at the end and paste the block's tests under it. `tiaplc test <Name>.txt` then runs them, and `SDBuild` leaves them out.

`library/index.md`:

```
| Block | What it does | Language | Proven | Where and when |
|---|---|---|---|---|
| MotorStarter | Start/stop with overload and feedback fault | Ladder | Hardware | Paint farm, 1512C-1 PN, 2027-01-05 |
```

## Lessons

Every error from TIA or the machine that took a fix goes in, after they said OK. One line, so it's quick to read:

```
| What happened | Why | What fixed it | Job, date |
```

- Only what's really fixed. "Try this" isn't a lesson.
- Already in `skills/openness-ref/reference.md`: leave it out.
- Something every engineer would run into, with nothing of their company in it: tell them it could go in this repo too. They decide.
