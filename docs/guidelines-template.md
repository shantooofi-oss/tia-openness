# Programming guidelines

<!-- Your AI fills this in from your company's own document. Save it as my-guidelines.md. How: docs/guidelines.md -->

Company: <name>
Source: <document name, version, date>
Confirmed by: <engineer who compared this with the original, date>

| ID | Level | Check | What it says |
|---|---|---|---|

<!--
ID     The number in your own document (4.2.1). If it has none, make short ones (N1, N2...).
Level  Rule = must, a break is Major.   Rec = should, a break is Minor.
Check  An ID from docs/checks.md   the tool checks it. Some need a setting:
         TAG-01 = camelCase                        style of tags. Also PascalCase, snake_case, UPPER_SNAKE, Pascal_Snake, Capital
         TAG-01 = camelCase or UPPER_SNAKE         both are fine
         TAG-01 = camelCase, ask UPPER_SNAKE       the second one is a question, not a break
         TAG-01 = /[A-Z]{2}\d{3}_[A-Za-z]+/        your own pattern
         TAG-06 = input:i_ output:o_ inout:io_ static:stat temp:temp     prefixes, only the ones you have
         TAG-07 = UPPER_SNAKE                      constants
         TAG-08 = type                             how data types start
         TAG-10 = 24                               longest name
         BLK-01 = PascalCase                       style of block names, after the prefix
         BLK-02 = single:Inst multi:inst           how instances start
         BLK-04 = FB:FB_ FC:FC_ DB:DB_             how blocks start
         PRG-14 = 10                               most parameters on a block
       Two checks for one rule: PRG-03; PRG-12
       read   the tool can't check it, the AI reads the code for it.
       ask    it can't be seen in an export, the AI asks the engineer.
Write | inside a cell as \|
-->
