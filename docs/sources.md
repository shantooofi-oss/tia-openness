# Where this comes from

| Source | Used for | License |
|---|---|---|
| Our own Openness work, tested on real hardware | `skills/openness-ref`, `tools/` | this repo |
| [Siemens TIA Portal AI extensions](https://github.com/siemens/tia-portal-ai-extensions) | Openness and SIMATIC SD facts, linked, not copied | MIT, Siemens AG |
| [STEP 7 V21 help, SIMATIC SD format](https://docs.tia.siemens.cloud/r/en-us/v21/creating-and-managing-blocks/exporting-and-importing-blocks-in-simatic-sd-format-s7-1200-s7-1500-s7-1200-g2/exporting-and-importing-blocks-in-simatic-sd-format-s7-1200-s7-1500-s7-1200-g2) and [V20 update readme](https://cache.industry.siemens.com/dl/files/851/109963851/att_1373990/v2/ReadMe_TIA_V20_UPD7_enUS.pdf) | SIMATIC SD limits | facts only |
| [Siemens Programming Styleguide, 81318674](https://support.industry.siemens.com/cs/ww/en/view/81318674) | `siemens-starter.md`, `siemens-styleguide.md` | facts only |
| [Top 20 Secure PLC Coding Practices](https://plc-security.com/) | `secure-plc.md` | free to use, admeritia GmbH |
| [PLCopen Coding Guidelines](https://plcopen.org/), through the [iec-checker overview](https://iec-checker.github.io/docs/detectors/plcopen-overview) | ideas for the fault checks | facts only |
| [bulaofen0036-coder/TIA_Portal_Openness_MCP](https://github.com/bulaofen0036-coder/TIA_Portal_Openness_MCP) | `tools/tiaplc/tests/real/MCPVerify_*.s7dcl`: ladder exported from TIA, used as test files | MIT |
| [heilingbrunner/vscode-tiaportal-language-support](https://github.com/heilingbrunner/vscode-tiaportal-language-support) | `tools/tiaplc/tests/real/function-block-fbd.s7dcl`: FBD test file | MIT |
| [yh01010/dsh-mcp-tia](https://github.com/yh01010/dsh-mcp-tia) | Ladder instruction names marked "Community" in `ladder.md` | MIT |

The MIT license texts for the copied test files are in `tools/tiaplc/tests/real/LICENSES.md`.
