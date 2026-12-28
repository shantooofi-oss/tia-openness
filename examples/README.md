# Examples

**[mixing-station](mixing-station)**: a small plant to try the simulator page with. Download `play.html`, open it, press **Start** on the screen. It's made from the templates plus a sequence, with screens for a 1280 x 800 WinCC Unified panel, a `machine.txt` and tests. Put it into TIA with `SDBuild` if you like, it hasn't been compiled there yet.

```
python tools/tiaplc/tiaplc.pyz play examples/mixing-station -o play.html
python tools/tiaplc/tiaplc.pyz test examples/mixing-station
```

`demo_program_map.md` is what `tiaplc explain` gives for the template demo.

To see a review, run it on the demo:

```
python tools/tiaplc/tiaplc.pyz review templates/prove-templates.job.txt -g docs/siemens-starter.md
```

**Never put real projects, exports or reviews of them in this repo.** It's public.
