# Clicking through a program (optional)

The AI tests programs by itself with `tiaplc test` ([how](plctest.md)). This is for when **you** want to click through one: `tiaplc play` makes one web page that runs it. No PLC, PLCSIM, TIA or licence. It works offline and on a phone.

```
python tiaplc.pyz play MyProject.zip -o play.html
```

## What's on it

| Part | What it does |
|---|---|
| **Inputs and outputs** | Every %I and %Q tag. Buttons work while you hold them, switches stay, analog inputs have a slider |
| **Screen** | The WinCC Unified screens, with working buttons and fields |
| **Program** | Ladder with live power flow, SCL with the value of everything on each line. Pick a block and an instance |
| **Trend** | Everything in the watch table over time |
| **Why?** | Pick a signal, and it says what holds it on or off, back to the inputs. Click a location to jump to the code |
| **Watch** | Find any value in the program, change it, force it, or pause the PLC when it changes |
| **Slider on top** | Goes back in time to any scan. Change something there and it goes on from that point |
| **Copy as test** | Everything you did as a `.plctest`: a test that repeats it scan by scan ([how tests work](plctest.md)) |
| **Limits** | What isn't simulated in this program |

Keys: space runs and pauses, `.` does one scan. If the PLC would go to STOP (array index outside its range, division by 0, endless loop), it stops there and shows the line.

## The machine around it

It reads the same `machine.txt` as the tests ([how to write one](plctest.md#with-a-simulated-machine)). Without one, feedback signals and normally closed contacts are guessed from the tag names, and the page says so. On the page you can switch each rule off. An input you change yourself is forced (yellow) until you give it back.

## More than one file, one block, other scan times

```
python tiaplc.pyz play job.txt screens.txt -o play.html     files on top of each other, the last one wins
python tiaplc.pyz play export.zip --block MotorStarter      one FB or FC on its own
python tiaplc.pyz play export.zip --plc PLC_2 --scan 20     another PLC, 20 ms per scan
```

## How far you can trust it

The page and `tiaplc test` are two separate simulators. The tests in this repo run the same programs with the same inputs through both and compare all memory after every scan: the templates, the mixing station and random programs with every data type, operator and statement. That shows they agree with each other. It doesn't show they agree with a real CPU in every detail.

It doesn't know real scan times, communication, motion, PID, technology objects or fail-safe logic. **Never use it to judge a safety function.** Use it before PLCSIM and the machine, not instead of them.
