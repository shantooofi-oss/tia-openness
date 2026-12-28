# Examples

**[mixing-station](mixing-station)**: a small plant made from the templates plus a sequence, with a `machine.txt`, tests and HMI screens. It shows how a program is run with a simulated machine. Not compiled in TIA yet.

```
python tools/tiaplc/tiaplc.pyz test examples/mixing-station --show
```

`demo_program_map.md` is what `tiaplc explain` gives for the template demo.

To see a review, run it on the demo:

```
python tools/tiaplc/tiaplc.pyz review templates/prove-templates.job.txt -g docs/siemens-starter.md
```

**Never put real projects, exports or reviews of them in this repo.** It's public.
