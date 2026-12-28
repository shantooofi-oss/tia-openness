"""Parses SCL sources (.scl) and SIMATIC SD documents (.s7dcl) into tiaplc.ast blocks.

Built to survive bad input: a statement or network that doesn't parse is recorded in .errors and the
rest of the block is still read.
"""
import re

from .ast import (Arg, Assign, Bin, Block, Call, CallS, Case, For, If, Jump, Lit, Member, Network, Raw, Ref, Region,
                  Repeat, Type, Un, While)
from .lexer import pragma_dict, tokenize

BLOCK_END = {"ORGANIZATION_BLOCK": "END_ORGANIZATION_BLOCK", "FUNCTION_BLOCK": "END_FUNCTION_BLOCK",
             "FUNCTION": "END_FUNCTION", "DATA_BLOCK": "END_DATA_BLOCK", "TYPE": "END_TYPE"}
KIND = {"ORGANIZATION_BLOCK": "OB", "FUNCTION_BLOCK": "FB", "FUNCTION": "FC", "DATA_BLOCK": "DB", "TYPE": "UDT"}
SECTIONS = {"VAR_INPUT": "input", "VAR_OUTPUT": "output", "VAR_IN_OUT": "inout", "VAR_TEMP": "temp", "VAR": "static"}
IEC_METHODS = {"TON", "TOF", "TP", "TONR", "CTU", "CTD", "CTUD", "RT", "PT"}
STOP_WORDS = {"END_IF", "ELSIF", "ELSE", "END_CASE", "END_FOR", "END_WHILE", "END_REPEAT", "UNTIL", "END_REGION",
              "END_NETWORK", *BLOCK_END.values()}


class ParseError(Exception):
    def __init__(self, msg, line):
        super().__init__(msg)
        self.line = line


class Parser:
    def __init__(self, src):
        self.src = src
        self.toks, self.comments = tokenize(src)
        self.i = 0

    # ---------- token helpers ----------
    @property
    def t(self):
        return self.toks[self.i]

    def peek(self, k=1):
        return self.toks[min(self.i + k, len(self.toks) - 1)]

    def next(self):
        t = self.toks[self.i]
        if t.kind != "eof":
            self.i += 1
        return t

    def is_op(self, text):
        return self.t.kind == "op" and self.t.text == text

    def eat_op(self, text):
        if self.is_op(text):
            self.next()
            return True
        return False

    def need_op(self, text):
        if not self.eat_op(text):
            self.fail(f"expected '{text}' but found '{self.t.text or 'end of file'}'")

    def is_kw(self, *words):
        return self.t.kind == "ident" and self.t.up() in words

    def eat_kw(self, *words):
        if self.is_kw(*words):
            self.next()
            return True
        return False

    def need_kw(self, word):
        if not self.eat_kw(word):
            self.fail(f"expected {word} but found '{self.t.text or 'end of file'}'")

    def fail(self, msg):
        raise ParseError(msg, self.t.line)

    def pragmas(self):
        d = {}
        while self.t.kind == "pragma":
            d.update(pragma_dict(self.next().text))
        return d

    # ---------- file ----------
    def parse_file(self):
        blocks, lead = [], {}
        while self.t.kind != "eof":
            if self.t.kind == "pragma":
                lead.update(self.pragmas())
            elif self.t.kind == "ident" and self.t.up() in BLOCK_END:
                blocks.append(self.block(lead))
                lead = {}
            else:
                self.next()
        return blocks

    def block(self, attrs):
        start = self.next()
        word = start.up()
        end_word = BLOCK_END[word]
        stop = self.i
        while self.toks[stop].kind != "eof" and not (self.toks[stop].kind == "ident" and self.toks[stop].up() == end_word):
            stop += 1
        b = Block(KIND[word], "?", attrs=dict(attrs), line=start.line)
        if self.toks[stop].kind == "eof":
            b.errors.append((start.line, f"{end_word} is missing"))
        # Parse only this block's tokens, so an error can't run into the next block.
        outer, outer_i = self.toks, stop
        self.toks = self.toks[:stop] + [type(start)("eof", "", self.toks[stop].line, 0, 0)]
        try:
            b.attrs.update(self.pragmas())
            b.name = self.name()
            if word == "TYPE":
                self.udt_body(b)
            elif word == "DATA_BLOCK":
                self.db_body(b)
            else:
                self.code_body(b, word)
        except ParseError as e:
            b.errors.append((e.line, str(e)))
        self.toks = outer
        self.i = outer_i
        last = self.next().line
        b.note_lines = sum(1 for ln, _, _ in self.comments if b.line - 1 <= ln <= last)
        self.block_comment(b)
        return b

    def block_comment(self, b):
        first = min([n.line for n in b.networks] + [m.line for _, m in b.locals()] + [m.line for m in b.members] or [b.line + 1])
        if not b.comment:
            b.comment = " ".join(c for ln, c, own in self.comments if own and b.line - 1 <= ln < first).strip()

    def name(self):
        t = self.t
        if t.kind == "ident" and t.text == "_" and self.peek().text == ".":
            self.next()
            self.next()
            t = self.t
        if t.kind in ("global", "ident", "local"):
            return self.next().text
        self.fail(f"expected a name but found '{t.text or 'end of file'}'")

    # ---------- declarations ----------
    def header_lines(self, b):
        """TITLE = ..., AUTHOR : ..., VERSION : 0.1, NON_RETAIN in SCL sources."""
        while True:
            if self.t.kind == "pragma":
                b.attrs.update(self.pragmas())
            elif self.is_kw("TITLE", "AUTHOR", "FAMILY", "VERSION", "NAME", "KNOW_HOW_PROTECT") and self.peek().text in ("=", ":", ";"):
                b.from_scl = True
                key = self.next().up().lower()
                line = self.t.line
                self.next()
                a = z = self.t.pos
                while self.t.line == line and self.t.kind not in ("eof", "pragma"):
                    z = self.next().end
                value = self.src[a:z].strip().rstrip(";").strip()
                b.attrs["scl_" + key] = value.strip("'")
                if key == "title":
                    b.title = value.strip("'")
            elif self.is_kw("NON_RETAIN", "READ_ONLY", "UNLINKED", "STANDARD"):
                b.attrs[self.next().text.lower()] = "TRUE"
            else:
                return

    def udt_body(self, b):
        self.header_lines(b)
        self.eat_op(":")
        self.header_lines(b)
        self.need_kw("STRUCT")
        b.members = self.members("END_STRUCT")
        self.eat_op(";")

    def db_body(self, b):
        self.header_lines(b)
        if self.eat_op(":"):
            b.instance_of = self.type_ref(b)
        self.header_lines(b)
        if self.t.kind == "global" or (self.t.kind == "ident" and not self.is_kw("STRUCT", "VAR", "BEGIN")
                                       and self.peek().text not in (".", "[", ":=")):
            b.instance_of = self.type_ref(b)
            self.eat_op(";")
        while self.t.kind != "eof":
            if self.t.kind == "pragma":
                self.pragmas()
            elif self.eat_kw("STRUCT"):
                b.members += self.members("END_STRUCT")
                self.eat_op(";")
            elif self.eat_kw("VAR"):
                retain = False
                const = False
                while self.is_kw("RETAIN", "NON_RETAIN", "CONSTANT", "DB_SPECIFIC"):
                    w = self.next().up()
                    retain |= w == "RETAIN"
                    const |= w == "CONSTANT"
                ms = self.members("END_VAR")
                for m in ms:
                    m.retain = retain
                if not const:
                    b.members += ms
            elif self.eat_kw("BEGIN"):
                pass
            elif self.t.kind in ("ident", "global", "local"):
                try:
                    target = self.primary()
                    self.need_op(":=")
                    b.inits.append((target, self.init_value()))
                    self.eat_op(";")
                except ParseError as e:
                    b.errors.append((e.line, str(e)))
                    self.skip_to_semicolon()
            else:
                self.next()
        if b.instance_of:
            b.kind = "IDB"

    def type_ref(self, b):
        t = self.type()
        if t.kind == "array":
            b.members.append(Member("", t, line=b.line))
            return ""
        return t.name

    def members(self, end_word):
        out = []
        while not self.is_kw(end_word):
            if self.t.kind == "eof":
                self.fail(f"{end_word} is missing")
            attrs = self.pragmas()
            if self.is_kw(end_word):
                break
            line = self.t.line
            names = [self.name()]
            attrs.update(self.pragmas())
            while self.eat_op(","):
                names.append(self.name())
                attrs.update(self.pragmas())
            if self.eat_kw("AT"):
                attrs["at"] = self.name()
            self.need_op(":")
            typ = self.type()
            init = self.init_value() if self.eat_op(":=") else None
            attrs.update(self.pragmas())
            end = self.t.line
            if not self.eat_op(";") and not self.is_kw(end_word):
                self.fail(f"expected ';' after {names[-1]} but found '{self.t.text or 'end of file'}'")
            note = next((c for ln, c, own in self.comments if ln == end and not own), "")
            for n in names:
                out.append(Member(n, typ, init, note, dict(attrs), line))
        self.next()
        return out

    def type(self):
        self.pragmas()
        if self.eat_kw("ARRAY"):
            self.need_op("[")
            dims = []
            while True:
                if self.eat_op("*"):
                    dims.append((None, None))
                else:
                    lo = self.expr()
                    self.need_op("..")
                    dims.append((lo, self.expr()))
                if not self.eat_op(","):
                    break
            self.need_op("]")
            self.need_kw("OF")
            return Type("array", "Array", dims=dims, elem=self.type())
        if self.eat_kw("STRUCT"):
            return Type("struct", "Struct", members=self.members("END_STRUCT"))
        if self.eat_kw("REF_TO"):
            inner = self.type()
            return Type("simple", "REF_TO " + inner.name)
        quoted = self.t.kind == "global" or (self.t.text == "_" and self.peek().text == ".")
        n = self.name()
        if n.upper() in ("STRING", "WSTRING"):
            length = None
            if self.eat_op("["):
                length = self.expr()
                self.need_op("]")
            return Type("simple", n, length=length)
        if quoted or n.upper() not in ELEMENTARY:
            if not quoted and n.upper() in SYSTEM_TYPES:
                return Type("simple", n)
            return Type("named", n)
        return Type("simple", n)

    def init_value(self):
        self.pragmas()
        if self.eat_op("["):
            vals = []
            while not self.is_op("]"):
                if self.t.kind == "eof":
                    self.fail("']' is missing")
                vals.append(self.init_value())
                if not self.eat_op(","):
                    break
            self.need_op("]")
            return Lit(vals, "Array")
        if self.is_op("(") and self.peek().text == ")":
            self.next()
            self.next()
            return Lit(None, "Default")
        if self.is_op("("):
            # (a := 1, b := 2) structure value, or a plain expression in brackets
            save = self.i
            self.next()
            if self.t.kind in ("ident", "global", "local") and self.peek().text == ":=":
                vals = []
                while not self.is_op(")"):
                    k = self.name()
                    self.need_op(":=")
                    vals.append((k, self.init_value()))
                    if not self.eat_op(","):
                        break
                self.need_op(")")
                return Lit(vals, "Struct")
            self.i = save
        if self.t.kind == "num" and self.peek().text == "(":      # 8(1.0) repeats a value
            count = int(self.next().text)
            self.need_op("(")
            v = self.init_value()
            self.need_op(")")
            return Lit((count, v), "Repeat")
        return self.expr()

    # ---------- code blocks ----------
    def code_body(self, b, word):
        for sec in ("input", "output", "inout", "static", "temp", "constant", "return"):
            b.sections[sec] = []
        self.header_lines(b)
        if word == "FUNCTION" and self.eat_op(":"):
            t = self.type()
            if t.name.upper() != "VOID":
                b.sections["return"].append(Member(b.name, t, line=b.line))
        while True:
            self.header_lines(b)
            if self.t.kind == "ident" and self.t.up() in SECTIONS:
                sec = SECTIONS[self.next().up()]
                retain = False
                while self.is_kw("CONSTANT", "RETAIN", "NON_RETAIN", "DB_SPECIFIC"):
                    w = self.next().up()
                    if w == "CONSTANT":
                        sec = "constant"
                    retain |= w == "RETAIN"
                ms = self.members("END_VAR")
                for m in ms:
                    m.retain = retain
                b.sections[sec] += ms
            else:
                break
        # header_lines() may have eaten the first network's pragma: it holds s7_language / network text ids
        net_attrs = {k: b.attrs.pop(k) for k in ("s7_language", "s7_networktitle", "s7_networkcomment") if k in b.attrs}
        if self.is_kw("NETWORK"):
            self.networks(b, net_attrs)
            b.lang = b.attrs.get("s7_preferredlanguage") or (
                "SCL" if "scl" in b.attrs.get("s7_editormode", "").lower() else (b.networks[0].lang if b.networks else ""))
        else:
            b.from_scl = True
            b.lang = "SCL"
            self.eat_kw("BEGIN")
            net = Network(1, "SCL", line=self.t.line)
            b.networks.append(net)
            net.stmts = self.statements(net)
            if self.t.kind != "eof":
                net.errors.append((self.t.line, f"unexpected '{self.t.text}'"))

    def networks(self, b, attrs):
        no = 0
        while self.t.kind != "eof":
            attrs.update(self.pragmas())
            if not self.eat_kw("NETWORK"):
                b.errors.append((self.t.line, f"expected NETWORK but found '{self.t.text}'"))
                while self.t.kind != "eof" and not self.is_kw("NETWORK"):
                    self.next()
                continue
            no += 1
            lang = attrs.get("s7_language")
            net = Network(no, (lang or b.attrs.get("s7_preferredlanguage", "SCL")).upper(), line=self.toks[self.i - 1].line)
            net.title = attrs.get("s7_networktitle", "")
            net.comment = attrs.get("s7_networkcomment", "")
            if lang is None:
                net.errors.append((net.line, "NETWORK has no { S7_Language := \"...\" } line before it. TIA won't import this"))
            attrs = {}
            b.networks.append(net)
            stop = self.i
            while self.toks[stop].kind != "eof" and not (self.toks[stop].kind == "ident" and self.toks[stop].up() == "END_NETWORK"):
                stop += 1
            outer = self.toks
            self.toks = outer[:stop] + [type(outer[0])("eof", "", outer[stop].line, 0, 0)]
            if net.lang == "SCL":
                net.stmts = self.statements(net)
                if self.t.kind != "eof":
                    net.errors.append((self.t.line, f"unexpected '{self.t.text}'"))
            else:
                from .ladder import LadderParser
                LadderParser(self, net).parse()
            self.toks = outer
            if outer[stop].kind == "eof":
                net.errors.append((net.line, "END_NETWORK is missing"))
            self.i = stop
            self.next()

    # ---------- statements ----------
    def statements(self, net):
        out = []
        while self.t.kind != "eof" and not (self.t.kind == "ident" and self.t.up() in STOP_WORDS):
            if self.eat_op(";"):
                continue
            if self.t.kind == "pragma":
                self.next()
                continue
            start = self.i
            try:
                s = self.statement(net)
                if s is not None:
                    out.append(s)
            except ParseError as e:
                net.errors.append((e.line, str(e)))
                self.i = max(self.i, start)
                self.skip_to_semicolon()
                if self.i == start:
                    self.next()
                out.append(self.raw(start, self.i))
        return out

    def raw(self, a, b):
        toks = self.toks[a:b]
        refs = [Ref({"local": "L", "global": "G", "abs": "A"}[t.kind], t.text, [], t.line)
                for t in toks if t.kind in ("local", "global", "abs")]
        text = self.src[toks[0].pos:toks[-1].end] if toks else ""
        return Raw(text, refs, toks[0].line if toks else 0)

    def skip_to_semicolon(self):
        while self.t.kind != "eof" and not self.is_op(";"):
            if self.t.kind == "ident" and self.t.up() in STOP_WORDS:
                return
            self.next()
        self.eat_op(";")

    def end(self, word):
        self.need_kw(word)
        self.eat_op(";")

    def statement(self, net):
        t = self.t
        line = t.line
        if t.kind == "ident":
            w = t.up()
            if w == "IF":
                self.next()
                branches = [(self.expr(), self.then(net))]
                orelse = None
                while True:
                    if self.eat_kw("ELSIF"):
                        branches.append((self.expr(), self.then(net)))
                    elif self.eat_kw("ELSE"):
                        orelse = self.statements(net)
                    else:
                        break
                self.end("END_IF")
                return If(branches, orelse, line)
            if w == "CASE":
                return self.case(net)
            if w == "FOR":
                self.next()
                var = self.primary()
                self.need_op(":=")
                a = self.expr()
                self.need_kw("TO")
                z = self.expr()
                step = self.expr() if self.eat_kw("BY") else None
                self.need_kw("DO")
                body = self.statements(net)
                self.end("END_FOR")
                return For(var, a, z, step, body, line)
            if w == "WHILE":
                self.next()
                cond = self.expr()
                self.need_kw("DO")
                body = self.statements(net)
                self.end("END_WHILE")
                return While(cond, body, line)
            if w == "REPEAT":
                self.next()
                body = self.statements(net)
                self.need_kw("UNTIL")
                cond = self.expr()
                self.eat_op(";")
                self.end("END_REPEAT")
                return Repeat(cond, body, line)
            if w == "REGION":
                self.next()
                name = []
                while self.t.line == line and self.t.kind != "eof":
                    name.append(self.next().text)
                body = self.statements(net)
                self.end("END_REGION")
                return Region(" ".join(name), body, line)
            if w in ("EXIT", "CONTINUE", "RETURN"):
                self.next()
                self.eat_op(";")
                return Jump(w, line=line)
            if w == "GOTO":
                self.next()
                label = self.name()
                self.eat_op(";")
                return Jump("GOTO", label, line=line)
            if self.peek().text == ":" and self.peek().kind == "op" and self.peek(2).text != "=":
                label = self.next().text
                self.next()
                net.labels.append(label)
                return Jump("LABEL", label, line=line)
        target = self.primary()
        if isinstance(target, Call):
            self.need_semicolon()
            return CallS(target, line)
        if not isinstance(target, Ref):
            self.fail("this isn't an assignment or a call")
        for op in (":=", "+=", "-=", "*=", "/="):
            if self.eat_op(op):
                value = self.expr()
                chain = [target]
                while op == ":=" and self.is_op(":="):        # a := b := 0
                    self.next()
                    chain.append(value)
                    value = self.expr()
                self.need_semicolon()
                if op != ":=":
                    value = Bin(op[0], target, value, line)
                if len(chain) == 1:
                    return Assign(target, value, "=", line)
                return Region("", [Assign(c, value, "=", line) for c in reversed(chain)], line)
        self.fail(f"expected ':=' after {target.name} but found '{self.t.text or 'end of block'}'")

    def need_semicolon(self):
        if not self.eat_op(";"):
            self.fail(f"';' is missing before '{self.t.text or 'the end of the block'}'")

    def then(self, net):
        self.need_kw("THEN")
        return self.statements(net)

    def case(self, net):
        line = self.next().line
        sel = self.expr()
        self.need_kw("OF")
        branches, orelse = [], None
        while not self.is_kw("END_CASE"):
            if self.t.kind == "eof":
                self.fail("END_CASE is missing")
            if self.eat_kw("ELSE"):
                self.eat_op(":")
                orelse = self.statements(net)
                continue
            labels = []
            while True:
                lo = self.expr()
                labels.append((lo, self.expr()) if self.eat_op("..") else lo)
                if not self.eat_op(","):
                    break
            self.need_op(":")
            branches.append((labels, self.case_body(net)))
        self.end("END_CASE")
        return Case(sel, branches, orelse, line)

    def case_body(self, net):
        """Statements up to the next label. A label is one or more constants followed by ':'."""
        out = []
        while self.t.kind != "eof" and not self.is_kw("ELSE", "END_CASE") and not self.at_label():
            if self.eat_op(";"):
                continue
            start = self.i
            try:
                s = self.statement(net)
                if s is not None:
                    out.append(s)
            except ParseError as e:
                net.errors.append((e.line, str(e)))
                self.skip_to_semicolon()
                if self.i == start:
                    self.next()
                out.append(self.raw(start, self.i))
        return out

    def at_label(self):
        """value, value..value: and so on. CASE x OF 0: isn't one, there two values follow each other."""
        k, value = 0, False                  # value: the last thing was a constant
        while True:
            t = self.peek(k) if k else self.t
            if t.kind == "op" and t.text == ":":
                return value
            if t.kind == "op" and (t.text == "-" and not value or t.text in (",", "..") and value):
                value = False
            elif not value and (t.kind in ("num", "based", "typed", "str", "local", "global") or t.kind == "ident" and t.up() not in STOP_WORDS):
                value = True
            else:
                return False
            k += 1

    # ---------- expressions (SCL operator priority) ----------
    LEVELS = [("OR",), ("XOR",), ("AND", "&"), ("=", "<>"), ("<", ">", "<=", ">="), ("+", "-"), ("*", "/", "MOD", "DIV")]

    def expr(self, level=0):
        if level == len(self.LEVELS):
            return self.unary()
        a = self.expr(level + 1)
        while True:
            t = self.t
            op = t.up() if t.kind in ("ident", "op") else None
            if op in self.LEVELS[level] and op is not None:
                self.next()
                a = Bin("AND" if op == "&" else op, a, self.expr(level + 1), t.line)
            else:
                return a

    def unary(self):
        t = self.t
        if t.kind == "ident" and t.up() == "NOT":
            self.next()
            return Un("NOT", self.unary(), t.line)
        if t.kind == "op" and t.text in "+-" and t.text:
            self.next()
            a = self.unary()
            if t.text == "+":
                return a
            if isinstance(a, Lit) and a.type in ("Int", "Real", "Time"):
                return Lit(-a.value, a.type, "-" + a.text, t.line)
            return Un("-", a, t.line)
        a = self.primary()
        if self.is_op("**"):
            self.next()
            return Bin("**", a, self.unary(), t.line)
        return a

    def primary(self):
        t = self.next()
        line = t.line
        if t.kind in ("num", "based", "typed", "str"):
            return literal(t)
        if t.kind == "op" and t.text == "(":
            e = self.expr()
            self.need_op(")")
            return e
        if t.kind == "wire":
            return Ref("W", t.text, [], line)
        if t.kind == "abs":
            return Ref("A", t.text.split(":")[0], [], line)
        if t.kind == "ident":
            up = t.up()
            if up in ("TRUE", "FALSE"):
                return Lit(up == "TRUE", "Bool", up, line)
            if up in STOP_WORDS or up in ("THEN", "DO", "OF", "TO", "BY"):
                self.i -= 1
                self.fail(f"unexpected {t.text}")
            if t.text == "_" and self.is_op("."):
                self.next()
                t = self.next()
                ref = Ref("G", t.text, [], line)
            elif self.is_op("("):
                if up in ("REF",):
                    pass
                return Call(t.text, self.args(), None, line)
            else:
                ref = Ref("?", t.text, [], line)
        elif t.kind == "local":
            ref = Ref("L", t.text, [], line)
        elif t.kind == "global":
            ref = Ref("G", t.text, [], line)
        else:
            self.i -= 1 if t.kind != "eof" else 0
            self.fail(f"unexpected '{t.text or 'end of block'}'")
        return self.postfix(ref)

    def postfix(self, ref):
        while True:
            t = self.t
            if t.kind == "op" and t.text == "." and self.peek().kind in ("ident", "global", "abs", "local", "num"):
                self.next()
                p = self.next()
                ref.parts.append(("x" if p.kind == "abs" else "m", p.text))
            elif t.kind == "op" and t.text == "[":
                self.next()
                idx = [self.expr()]
                while self.eat_op(","):
                    idx.append(self.expr())
                self.need_op("]")
                ref.parts.append(("i", idx))
            elif t.kind == "op" and t.text == "^":
                self.next()
            elif t.kind == "op" and t.text == ":" and self.peek().up() == "P" and self.peek().pos == t.end and self.toks[self.i - 1].end == t.pos:
                self.next()
                self.next()
            elif t.kind == "pragma" and self.peek().text == "(":
                self.next()
            elif t.kind == "op" and t.text == "(":
                method = None
                if ref.parts and ref.parts[-1][0] == "m" and ref.parts[-1][1].upper() in IEC_METHODS:
                    method = ref.parts.pop()[1].upper()
                return Call(ref, self.args(), method, ref.line)
            else:
                return ref

    def args(self):
        self.need_op("(")
        out = []
        while not self.is_op(")"):
            if self.t.kind == "eof":
                self.fail("')' is missing")
            self.pragmas()
            if self.is_op(","):
                self.next()
                continue
            t, p = self.t, self.peek()
            if t.kind in ("ident", "global", "local") and p.kind == "op" and p.text in (":=", "=>"):
                name = self.next().text
                op = self.next().text
                value = None if self.is_op(",") or self.is_op(")") else self.expr()
                out.append(Arg(name, op, value))
            else:
                out.append(Arg(None, "", self.expr()))
            if not self.eat_op(","):
                break
        self.need_op(")")
        return out


ELEMENTARY = {"BOOL", "BYTE", "WORD", "DWORD", "LWORD", "SINT", "USINT", "INT", "UINT", "DINT", "UDINT", "LINT", "ULINT",
              "REAL", "LREAL", "TIME", "LTIME", "S5TIME", "DATE", "TIME_OF_DAY", "TOD", "LTIME_OF_DAY", "LTOD",
              "DATE_AND_TIME", "DT", "LDT", "DTL", "CHAR", "WCHAR", "VARIANT", "ANY", "POINTER", "VOID"}
SYSTEM_TYPES = {"TON_TIME", "TOF_TIME", "TP_TIME", "TONR_TIME", "TON_LTIME", "TOF_LTIME", "TP_LTIME", "TONR_LTIME", "TON", "TOF",
                "TP", "TONR", "IEC_TIMER", "IEC_LTIMER", "CTU", "CTD", "CTUD", "CTU_INT", "CTD_INT", "CTUD_INT", "CTU_DINT", "CTD_DINT",
                "CTUD_DINT", "IEC_COUNTER", "IEC_SCOUNTER", "IEC_DCOUNTER", "IEC_UCOUNTER", "IEC_USCOUNTER", "IEC_UDCOUNTER",
                "R_TRIG", "F_TRIG", "HW_IO", "HW_SUBMODULE", "HW_ANY", "HW_DEVICE", "HW_INTERFACE", "HW_DPMASTER", "HW_IOSYSTEM",
                "CONN_OUC", "CONN_ANY", "OB_ANY", "ERRORSTRUCT", "TCON_IP_V4", "TADDR_PARAM", "BLOCK_DB", "DB_ANY"}

UNIT_MS = {"d": 86400000.0, "h": 3600000.0, "m": 60000.0, "s": 1000.0, "ms": 1.0, "us": 0.001, "ns": 0.000001}


def time_ms(text):
    """'1h30m', '500ms', '-2.5s' -> milliseconds."""
    neg = text.startswith("-")
    total = 0.0
    for num, unit in re.findall(r"([\d.]+)\s*(ms|us|ns|d|h|m|s)", text.lower().replace("_", "")):
        total += float(num) * UNIT_MS[unit]
    total = -total if neg else total
    return int(total) if total == int(total) else total


def literal(t):
    text, line = t.text, t.line
    if t.kind == "str":
        body = re.sub(r"\$([$'])", r"\1", text[1:-1])
        return Lit(body, "String", text, line)
    if t.kind == "based":
        base, digits = text.split("#")
        try:
            return Lit(int(digits.replace("_", ""), int(base)), "Int", text, line)
        except ValueError:
            raise ParseError(f"{text} isn't a valid number", line) from None
    if t.kind == "num":
        clean = text.replace("_", "")
        if "." in clean or "e" in clean.lower():
            return Lit(float(clean), "Real", text, line)
        return Lit(int(clean), "Int", text, line)
    head, tail = text.split("#", 1)
    up = head.upper()
    if up in ("T", "TIME", "LT", "LTIME", "S5T", "S5TIME"):
        if not re.fullmatch(r"[+-]?(?:[\d.]+(?:ms|us|ns|d|h|m|s))+", tail.lower().replace("_", "")):
            raise ParseError(f"{text} isn't a valid time", line)
        return Lit(time_ms(tail), "Time", text, line)
    if up in ("D", "DATE", "TOD", "TIME_OF_DAY", "DT", "DATE_AND_TIME", "DTL", "LDT", "LTOD", "LTIME_OF_DAY"):
        return Lit(tail, "Date", text, line)
    if up in ("STRING", "WSTRING", "CHAR", "WCHAR"):
        return Lit(tail.strip("'"), "String", text, line)
    try:
        if up == "BOOL":
            return Lit(tail.upper() in ("TRUE", "1"), "Bool", text, line)
        if up in ("REAL", "LREAL"):
            return Lit(float(tail), "Real", text, line)
        if "#" in tail:
            sign = -1 if tail.startswith("-") else 1
            base, digits = tail.lstrip("+-").split("#")
            return Lit(sign * int(digits.replace("_", ""), int(base)), "Int", text, line)
        return Lit(int(tail.replace("_", "")), "Int", text, line)
    except ValueError:
        raise ParseError(f"{text} isn't a valid value", line) from None


def parse_text(src):
    return Parser(src).parse_file()
