# Secure PLC practices, checked against a TIA export

The [Top 20 Secure PLC Coding Practices](https://plc-security.com/) (admeritia / ISA Global Cybersecurity Alliance), in short, with where to look. They're good practice, not your company's rules, so report a gap as **Info** or **Minor** unless it's a real risk on this machine.

| # | Practice (short) | How to check it here |
|---|---|---|
| 1 | Split the code into modules | Call tree in `explain`. PRG-02, PRG-04 |
| 2 | Watch the operating mode | Is there anything that reports the CPU leaving RUN? Ask |
| 3 | Keep the logic in the PLC, not the HMI | HMI scripts that calculate or decide (screen files, `event:` lines) |
| 4 | Count math errors | FLT-13, use of ENO/OK |
| 5 | Checksum over the program | Not in the export. Ask |
| 6 | Validate timer and counter values | HMI tags on PT or PV: HMI-06 |
| 7 | Paired signals can't both be on | FLT-23. Both limit switches on = fault |
| 8 | Validate HMI input in the PLC | HMI-06 |
| 9 | Validate indirect access | FLT-14, FLT-15 |
| 10 | Keep data areas for outside partners separate | Which DBs do HMI and other PLCs write? |
| 11 | Cross-check measurements | Level against flow, speed against current. Read the logic |
| 12 | Values must be physically possible | Range and rate checks on inputs. Timeouts on every movement |
| 13 | Turn off unused services | `settings/<CPU>_cpu.txt`: web server, PUT/GET, OPC UA. SEC-03, SEC-06 |
| 14 | Limit third-party access | Same file, SEC-02 |
| 15 | Safe state after a restart | Startup OB, retained data, latched outputs |
| 16 | Trend the cycle time | Is it on the HMI? Info only |
| 17 | Log uptime | Info only |
| 18 | Log hard stops | Info only |
| 19 | Watch memory use | Not in the export |
| 20 | Alarms on important alarms | Are critical alarms checked for being stuck on or off? |
