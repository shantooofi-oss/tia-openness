# Mock TIA

A pretend TIA with one small project in memory. It lets us build and run TiaExport and SDBuild without TIA, to test what they do: what gets added, replaced, backed up and refused.

```
python3 test_tools.py        needs Linux with dotnet-sdk-8.0 and mono-devel
```

It does **not** prove that the real TIA accepts a call. New Openness calls still need one run in TIA V21 before they go into the reference as proven.
