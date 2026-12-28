# The simulator page

`tiaplc play` turns a program into one web page that runs it. No PLC, no PLCSIM, no TIA, no licence, nothing to install. It works on a phone, offline, and nothing leaves your device.

**Try it:** download [examples/mixing-station/play.html](../examples/mixing-station/play.html) (the button with the arrow, top right on GitHub), open it, press **Start** on the screen and set the speed to 5x.

**Your own program:** give your AI the export and say "simulate this". Or do it yourself:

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

## machine.txt

What your machine does with the outputs. Put it next to the code, or use `--machine file`. Without one, feedback signals and normally closed contacts are guessed from the tag names, and the page says so.

| Line | Means |
|---|---|
| `stopOk, doorClosed start on` | On from the beginning |
| `level starts at 5000` | Start value |
| `valveOpen = valveCmd after 1s` | Follows 1 s later, on and off |
| `running = cmd AND NOT overload` | Any SCL expression |
| `level rises 1400/s while valveOpen` | Goes up. `falls` goes down. The rate can be a tag |
| `level stays 0..27648` | Its limits |

On the page you can switch each rule off. An input you change yourself is forced (yellow) until you give it back.

## More than one file, one block, other scan times

```
python tiaplc.pyz play job.txt screens.txt -o play.html     files on top of each other, the last one wins
python tiaplc.pyz play export.zip --block MotorStarter      one FB or FC on its own
python tiaplc.pyz play export.zip --plc PLC_2 --scan 20     another PLC, 20 ms per scan
```

## How far you can trust it

The page and `tiaplc test` are two separate simulators. The tests in this repo run the same programs with the same inputs through both and compare all memory after every scan: the templates, the mixing station and random programs with every data type, operator and statement. That shows they agree with each other. It doesn't show they agree with a real CPU in every detail.

It doesn't know real scan times, communication, motion, PID, technology objects or fail-safe logic. **Never use it to judge a safety function.** Use it before PLCSIM and the machine, not instead of them.
