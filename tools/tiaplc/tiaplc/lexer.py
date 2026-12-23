"""Splits SCL source and SIMATIC SD text into tokens."""
import re

KEYWORD_TYPES = ("T", "TIME", "LT", "LTIME", "S5T", "S5TIME")
DATE_TYPES = ("D", "DATE", "TOD", "TIME_OF_DAY", "DT", "DATE_AND_TIME", "DTL", "LDT", "LTOD", "LTIME_OF_DAY")
VALUE_TYPES = ("BOOL", "BYTE", "WORD", "DWORD", "LWORD", "SINT", "USINT", "INT", "UINT", "DINT", "UDINT",
               "LINT", "ULINT", "REAL", "LREAL", "CHAR", "WCHAR", "STRING", "WSTRING", "B", "W", "DW", "LW")

TOKEN = re.compile(r"""
    (?P<ws>[ \t\r\f\ufeff\u00a0]+)
  | (?P<nl>\n)
  | (?P<lc>//[^\n]*)
  | (?P<bc>\(\*.*?\*\)|\(/\*.*?\*/\)|/\*.*?\*/)
  | (?P<str>'(?:\$.|[^'$\n])*')
  | (?P<global>"(?:[^"\n])*")
  | (?P<local>\#(?:"[^"\n]*"|\w+))
  | (?P<abs>%[A-Za-z]+\d+(?:\.[A-Za-z]*\d+(?:\.\d+)?)?(?::P\b)?)
  | (?P<typed>[A-Za-z_][A-Za-z_0-9]*\#(?:[+-]?\d+\#[0-9A-Fa-f_]+|'(?:\$.|[^'$\n])*'|[+-]?[0-9][\w.]*|"[^"\n]*"|\w+))
  | (?P<based>\d+\#[0-9A-Fa-f_]+)
  | (?P<num>\d[\d_]*(?:\.\d[\d_]*)?(?:[eE][+-]?\d+)?)
  | (?P<ident>[^\W\d]\w*)
  | (?P<op>:=|=>|\+=|-=|\*=|/=|<>|<=|>=|\*\*|\.\.|[-+*/=<>&()\[\]{},;:.^?~@$!|\\])
""", re.X | re.S)


class Tok:
    __slots__ = ("kind", "text", "line", "pos", "end")

    def __init__(self, kind, text, line, pos, end):
        self.kind, self.text, self.line, self.pos, self.end = kind, text, line, pos, end

    def up(self):
        return self.text.upper()

    def __repr__(self):
        return f"{self.kind}:{self.text!r}@{self.line}"


def tokenize(src):
    """Returns (tokens, comments). Pragmas { ... } become one token. comments = [(line, text, own_line)]."""
    toks, comments = [], []
    pos, line, n = 0, 1, len(src)
    fresh = True                     # nothing but blanks on this line so far
    while pos < n:
        if src[pos] == "{":
            end = _pragma_end(src, pos)
            toks.append(Tok("pragma", src[pos:end], line, pos, end))
            line += src.count("\n", pos, end)
            pos, fresh = end, False
            continue
        m = TOKEN.match(src, pos)
        if not m:
            toks.append(Tok("bad", src[pos], line, pos, pos + 1))
            pos += 1
            continue
        kind, text, end = m.lastgroup, m.group(), m.end()
        if kind == "nl":
            line += 1
            fresh = True
        elif kind == "ws":
            pass
        elif kind in ("lc", "bc"):
            clean = text[2:] if kind == "lc" else text.strip("()*/")
            comments.append((line, clean.strip(), fresh))
            line += text.count("\n")
        else:
            if kind == "typed":
                head, tail = text.split("#", 1)
                up = head.upper()
                if up == "WIRE":
                    kind, text = "wire", tail
                elif up in DATE_TYPES and tail[:1].isdigit():
                    # dates hold '-' and ':' which the general rule stops at
                    d = re.compile(r"[\d:\-._]+").match(src, m.start() + len(head) + 1)
                    end = d.end()
                    text = src[m.start():end]
                elif up not in KEYWORD_TYPES and up not in VALUE_TYPES and up not in DATE_TYPES:
                    kind, text, end = "ident", head, m.start() + len(head)
            elif kind == "local":
                text = text[1:].strip('"')
            elif kind == "global":
                text = text[1:-1]
            toks.append(Tok(kind, text, line, m.start(), end))
            fresh = False
        pos = end
    toks.append(Tok("eof", "", line, n, n))
    return toks, comments


def _pragma_end(src, pos):
    i, n, q = pos + 1, len(src), None
    while i < n:
        c = src[i]
        if q:
            if c == q or c == "\n":
                q = None
        elif c in "\"'":
            q = c
        elif c == "}":
            return i + 1
        i += 1
    return n


PRAGMA_ITEM = re.compile(r"""([A-Za-z_]\w*)\s*:?=\s*(?:"([^"]*)"|'([^']*)'|([^;}\s]+))""")


def pragma_dict(text):
    return {m.group(1).lower(): next(g for g in m.groups()[1:] if g is not None) for m in PRAGMA_ITEM.finditer(text)}
