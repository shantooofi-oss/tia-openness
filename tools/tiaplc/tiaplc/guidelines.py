"""The company's own programming guidelines: one markdown file, read by people, by the AI and by this tool.

The rules come from the company, never from this tool. Without a file, only the fault checks run.
"""
import os
import re

FILE = "my-guidelines.md"
STYLES = {
    "camelCase": r"[a-z][a-zA-Z0-9]*",
    "PascalCase": r"[A-Z][a-zA-Z0-9]*",
    "snake_case": r"[a-z][a-z0-9]*(_[a-z0-9]+)*",
    "UPPER_SNAKE": r"[A-Z][A-Z0-9]*(_[A-Z0-9]+)*",
    "Pascal_Snake": r"[A-Z][a-zA-Z0-9]*(_[A-Z0-9][a-zA-Z0-9]*)*",
    "Capital": r"[A-Z].*",
}
# What a check needs after "=", with an example. Checks that aren't here take no setting.
SETTINGS = {
    "TAG-01": ("style", "TAG-01 = camelCase"), "TAG-07": ("style", "TAG-07 = UPPER_SNAKE"), "BLK-01": ("style", "BLK-01 = PascalCase"),
    "TAG-06": (("input", "output", "inout", "static", "temp"), "TAG-06 = static:stat temp:temp"),
    "BLK-02": (("single", "multi"), "BLK-02 = single:Inst multi:inst"),
    "BLK-04": (("OB", "FB", "FC", "DB"), "BLK-04 = FB:FB_ FC:FC_ DB:DB_"),
    "TAG-08": ("text", "TAG-08 = type"), "TAG-10": ("number", "TAG-10 = 24"), "PRG-14": ("number", "PRG-14 = 10"),
}
COMPANY = ("TAG", "BLK", "PRG", "LIB")      # only run when the company's file asks for them
ALWAYS = ("PRG-05",)                        # a fault in any company


def is_company(id_):
    return id_[:3] in COMPANY and id_ not in ALWAYS


class Style:
    """One or more naming styles. 'ask' styles aren't a break, they become a question."""
    def __init__(self, text):
        self.ok, self.ask = [], []
        parts = [p.strip() for p in text.split(", ask ")]
        for names, out in ((parts[0], self.ok), (parts[1] if len(parts) > 1 else "", self.ask)):
            for n in filter(None, (x.strip() for x in (re.split(r"\s+or\s+", names) if not names.startswith("/") else [names]))):
                if n.startswith("/") and n.endswith("/") and len(n) > 2:
                    try:
                        out.append((n, re.compile(n[1:-1] + r"\Z")))
                    except re.error as e:
                        raise ValueError(f"{n} isn't a valid pattern ({e})")
                elif n in STYLES:
                    out.append((n, re.compile(STYLES[n] + r"\Z")))
                else:
                    raise ValueError(f"'{n}' isn't a naming style. Use {', '.join(STYLES)}, or a pattern like /[a-z]+_[0-9]+/")
        if not self.ok:
            raise ValueError("no naming style given")

    def match(self, name):
        return any(r.match(name) for _, r in self.ok)

    def asks(self, name):
        """UPPER_SNAKE is only an open question with an underscore in it. AI or DI is just capitals."""
        return any(r.match(name) and ("_" in name or n != "UPPER_SNAKE") for n, r in self.ask)

    def __str__(self):
        return " or ".join(n for n, _ in self.ok)

    def example(self, name):
        """The same name in the wanted style, or '' when there's no way to know."""
        words = [w for w in re.split(r"[^A-Za-z0-9]+|(?<=[a-z0-9])(?=[A-Z])", name) if w]
        if not words:
            return ""
        cap = [w[:1].upper() + w[1:].lower() for w in words]
        new = {"camelCase": words[0].lower() + "".join(cap[1:]), "PascalCase": "".join(cap), "snake_case": "_".join(words).lower(),
               "UPPER_SNAKE": "_".join(words).upper(), "Pascal_Snake": "_".join(cap), "Capital": name[:1].upper() + name[1:]}.get(self.ok[0][0], "")
        return new if new != name and self.match(new) else ""


class Rule:
    def __init__(self, id_, level, text, checks, how):
        self.id, self.level, self.text, self.checks, self.how = id_, level, text, checks, how


class Guidelines:
    def __init__(self, path=""):
        self.path, self.company, self.source, self.confirmed = path, "", "", ""
        self.rules, self.errors, self.set = [], [], {}

    def on(self, check):
        return any(check in r.checks for r in self.rules)

    def severity(self, check):
        return "Major" if any(check in r.checks and r.level == "Rule" for r in self.rules) else "Minor"

    def ids(self, check):
        return ", ".join(r.id for r in self.rules if check in r.checks)

    @property
    def by_hand(self):
        return [r for r in self.rules if r.how == "read"]

    @property
    def ask(self):
        return [r for r in self.rules if r.how == "ask"]


def cells(line):
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def setting(check, text):
    kind, example = SETTINGS.get(check, (None, ""))
    text = text.strip()
    if kind is None:
        if text:
            raise ValueError(f"{check} takes no setting")
        return True
    if not text:
        raise ValueError(f"{check} needs a setting, like: {example}")
    if kind == "style":
        return Style(text)
    if kind == "number":
        if not text.isdigit():
            raise ValueError(f"{check} needs a number, like: {example}")
        return int(text)
    if kind == "text":
        return text
    out = {}
    for part in text.split():
        k, _, v = part.partition(":")
        if k not in kind or not v:
            raise ValueError(f"'{part}' doesn't fit {check}. Like: {example}. Names: {', '.join(kind)}")
        out[k] = v
    return out


def parse(text, path=""):
    from .checks import CHECKS
    g, head = Guidelines(path), None
    text = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group().count("\n"), text.lstrip("\ufeff"), flags=re.S)
    for no, line in enumerate(text.splitlines(), 1):
        m = re.match(r"[-*\s]*\**(Company|Source|Confirmed by)\**\s*:\**\s*(.*)", line)
        if m and not g.rules:
            setattr(g, {"Company": "company", "Source": "source", "Confirmed by": "confirmed"}[m.group(1)], m.group(2).strip())
            continue
        if not line.strip().startswith("|"):
            head = None
            continue
        c = cells(line)
        low = [x.lower() for x in c]
        if "id" in low and "level" in low and "check" in low:
            head = {x: k for k, x in enumerate(low)}
            continue
        if head is None or all(re.fullmatch(r":?-+:?", x) for x in c):
            continue
        if len(c) < len(head):
            g.errors.append(f"Line {no}: this row has {len(c)} columns, the table has {len(head)}.")
            continue
        id_, level, how = c[head["id"]], c[head["level"]], c[head["check"]].strip("`")
        said = next((c[k] for x, k in head.items() if x in ("rule", "what it says")), "")
        if not id_:
            continue
        if any(r.id == id_ for r in g.rules):
            g.errors.append(f"Line {no}: {id_} is in the list twice.")
        if level not in ("Rule", "Rec"):
            g.errors.append(f"Line {no}: {id_} has level '{level}'. Use Rule (must) or Rec (should).")
        if not said:
            g.errors.append(f"Line {no}: {id_} has no text.")
        r = Rule(id_, level, said, {}, how.lower() if how.lower() in ("read", "ask") else "tool")
        if r.how == "tool":
            for part in re.split(r";\s*(?=[A-Z]{3}-\d\d)", how):
                check, _, value = part.partition("=")
                check = check.strip()
                try:
                    if check not in CHECKS:
                        raise ValueError(f"'{check or 'empty'}' isn't a check. Use read, ask, or an ID from docs/checks.md")
                    value = setting(check, value)
                    if check in g.set and SETTINGS.get(check) and str(g.set[check]) != str(value):
                        if not isinstance(value, dict) or any(g.set[check].get(k, v) != v for k, v in value.items()):
                            raise ValueError(f"{check} is already set to something else by another rule")
                        value = {**g.set[check], **value}
                    r.checks[check] = g.set[check] = value
                except ValueError as e:
                    g.errors.append(f"Line {no}: {id_}: {e}.")
        g.rules.append(r)
    if not g.company or g.company.startswith("<"):
        g.errors.insert(0, "No company name. Fill in the line 'Company:'.")
    if not g.rules:
        g.errors.append("No rules. The table needs the columns ID, Level, Check and What it says.")
    return g


def find(*near):
    """my-guidelines.md: next to the program, in the current folder, or next to this tool. Never in the repo itself."""
    env = os.environ.get("TIAPLC_GUIDELINES")
    if env:
        return env
    tool = os.path.dirname(os.path.abspath(__file__))
    # normpath first: inside tiaplc.pyz the path goes through a file, and Linux won't follow ".." there
    for d in list(near) + [os.getcwd(), os.path.normpath(os.path.join(tool, "..", ".."))]:
        if os.path.isfile(os.path.join(d, FILE)):
            return os.path.normpath(os.path.join(d, FILE))
    return None


def load(path):
    with open(path, encoding="utf-8-sig") as f:
        return parse(f.read(), path)


def get(path=None, near=""):
    """The guidelines to use, or None. A broken file is an error, so nobody thinks their rules were checked."""
    if path == "none":
        return None
    path = path or find(*([near] if near else []))
    if not path:
        return None
    g = load(path)
    if g.errors:
        raise ValueError(f"{path} has problems:\n  " + "\n  ".join(g.errors))
    return g


MISSING = ("No company guidelines loaded. Only faults were checked, not naming, structure or comments. "
           "Post your company's programming guidelines to your AI and it works from them, see docs/guidelines.md.")


def used(g):
    return f"Guidelines: {g.company}, {len(g.rules)} rules" + (f" (source: {g.source})" if g.source else "") + "."


def summary(g):
    out = [f"{g.path or 'Guidelines'}: {g.company or 'no company'}, {len(g.rules)} rules"]
    if g.errors:
        return "\n".join(out + [""] + ["PROBLEM  " + e for e in g.errors] + ["", "NOT READY. Fix these first."]) + "\n"
    auto = [r for r in g.rules if r.how == "tool"]
    out += ["", f"Checked by the tool ({len(auto)}):"]
    for r in auto:
        out.append(f"  {r.id:10} {r.level:4} {'; '.join(k + (' = ' + show(v) if v is not True else '') for k, v in r.checks.items()):40} {r.text[:90]}")
    out += ["", f"Read by the AI ({len(g.by_hand)}):"] + [f"  {r.id:10} {r.level:4} {r.text[:110]}" for r in g.by_hand]
    out += ["", f"Can't be seen in an export, ask the engineer ({len(g.ask)}):"] + [f"  {r.id:10} {r.level:4} {r.text[:110]}" for r in g.ask]
    out += ["", "READY." + ("" if g.confirmed and not g.confirmed.startswith("<") else " But nobody has confirmed it: an engineer should read it against the original and fill in 'Confirmed by'.")]
    return "\n".join(out) + "\n"


def show(v):
    if isinstance(v, dict):
        return " ".join(f"{k}:{x}" for k, x in v.items())
    if isinstance(v, Style):
        return str(v) + (", ask " + " or ".join(n for n, _ in v.ask) if v.ask else "")
    return str(v)


TEMPLATE = """# Programming guidelines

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
         TAG-01 = /[A-Z]{2}\\d{3}_[A-Za-z]+/        your own pattern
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
Write | inside a cell as \\|
-->
"""
