"""Turns SIMATIC SD ladder and FBD networks into the same statements SCL gives.

    RUNG wire#powerrail            #w1 := #start;                       (wire = a node in the network)
        Contact( #start )          #w1 := #w1 OR #run;
        wire#w1            ---->   flow := #w1 AND NOT #stop;
        I_Contact( #stop )         #run := flow;
        Coil( #run )
    END_RUNG
    RUNG wire#powerrail
        Contact( #run )
    END_RUNG wire#w1
"""
from .ast import Arg, Assign, Bin, Call, CallS, If, Jump, Lit, Ref, Un, walk_expr

TRUE = Lit(True, "Bool", "TRUE")
COMPARE = {"EQ": "=", "NE": "<>", "GT": ">", "LT": "<", "GE": ">=", "LE": "<="}
MATH = {"ADD": "+", "SUB": "-", "MUL": "*", "DIV": "/", "MOD": "MOD"}
ONE_INPUT = {"ABS", "SQRT", "SQR", "LN", "EXP", "SIN", "COS", "TAN", "ASIN", "ACOS", "ATAN", "ROUND", "TRUNC", "CEIL", "FLOOR",
             "FRAC", "CONVERT", "NEG", "SWAP", "INV"}
MULTI_INPUT = {"MIN", "MAX", "LIMIT", "NORM_X", "SCALE_X", "SEL", "MUX", "SHL", "SHR", "ROL", "ROR", "CONCAT", "EXPT"}
TIMERS = {"TON", "TOF", "TP", "TONR"}
COUNTERS = {"CTU", "CTD", "CTUD"}


def and_(a, b, line=0):
    if a is TRUE:
        return b
    return Bin("AND", a, b, line)


def or_(a, b, line=0):
    return b if a is None else Bin("OR", a, b, line)


class Element:
    __slots__ = ("name", "args", "line", "call", "attrs", "flow")

    def __init__(self, name, args, line, call=None, attrs=None):
        self.name, self.args, self.line, self.call, self.attrs = name, args, line, call, attrs or {}
        self.flow = None         # power flow behind this element, set while building


class LadderParser:
    def __init__(self, parser, net):
        self.p, self.net = parser, net
        self.temp = 0

    # ---------- reading ----------
    def parse(self):
        from .parser import ParseError
        p, net = self.p, self.net
        segments = []             # (source, [Element], [target wires], line)
        while p.t.kind != "eof":
            start = p.i
            try:
                if p.t.kind == "pragma":
                    p.next()
                elif p.is_kw("LABEL") and p.peek().text == "(":
                    p.next()
                    p.next()
                    net.labels.append(p.name())
                    p.need_op(")")
                elif p.is_kw("RUNG"):
                    self.rung(segments)
                else:
                    p.fail(f"expected RUNG but found '{p.t.text}'")
            except ParseError as e:
                net.errors.append((e.line, str(e)))
                while p.t.kind != "eof" and not p.is_kw("RUNG"):
                    p.next()
                    if p.t.kind == "ident" and p.t.up() == "RUNG" and p.i > start:
                        break
                net.stmts.append(p.raw(start, p.i))
        try:
            self.build(segments)
        except ParseError as e:
            net.errors.append((e.line, str(e)))

    def rung(self, segments):
        p = self.p
        line = p.next().line
        source = None
        if p.t.kind == "wire":
            source = p.next().text
        elif p.t.line == line and not p.is_kw("END_RUNG") and not self.at_element():
            source = p.expr()                     # FBD: RUNG #start
        elements = []
        found = []
        while not p.is_kw("END_RUNG"):
            if p.t.kind == "eof":
                p.fail("END_RUNG is missing")
            if p.t.kind == "wire":
                w = p.next()
                found.append((source, elements, [w.text], line))
                source, elements, line = w.text, [], w.line
                continue
            attrs = p.pragmas()
            if p.is_kw("END_RUNG") or p.t.kind == "wire":
                continue
            elements.append(self.element(attrs))
        end = p.next()
        targets = []
        while p.t.kind == "wire" and p.t.line == end.line:
            targets.append(p.next().text)
        found.append((source, elements, targets, line))
        segments += found
        self.net.rungs.append(found)

    def at_element(self):
        p = self.p
        if p.t.kind == "pragma":
            return True
        if p.t.kind == "ident" and p.t.up() == "NOT":
            return False
        k, toks = p.i, p.toks
        if toks[k].kind not in ("ident", "global", "local"):
            return False
        k += 1
        while toks[k].kind == "op" and toks[k].text in (".", "["):
            if toks[k].text == ".":
                k += 2
                continue
            while toks[k].kind != "eof" and toks[k].text != "]":
                k += 1
            k += 1
        while toks[k].kind == "pragma":
            k += 1
        return toks[k].kind == "op" and toks[k].text == "("

    def element(self, attrs):
        p = self.p
        t = p.t
        if t.kind == "ident" and t.up() == "NOT" and p.peek().text == "(":
            p.next()
            p.args()
            return Element("NOT", [], t.line)
        if t.kind == "ident" and t.up() == "NOT":        # FBD: NOT A( ... ) = inverted output
            p.next()
            e = self.element(attrs)
            e.attrs["negated"] = True
            return e
        if t.kind == "ident" and t.text != "_" and p.peek().kind == "pragma" and p.peek(2).text == "(":
            p.next()
            p.next()
            return Element(t.up(), p.args(), t.line, attrs=attrs)
        x = p.primary()
        if not isinstance(x, Call):
            p.fail(f"expected an instruction with brackets but found '{t.text}'")
        if isinstance(x.target, str):
            return Element(x.target.upper(), x.args, t.line, attrs=attrs)
        return Element("CALL", x.args, t.line, x, attrs)

    # ---------- building statements ----------
    def build(self, segments):
        """Runs segments in order, but only after everything that feeds their source wire is done."""
        from .parser import ParseError
        feeds = {}
        for n, (_, _, targets, _) in enumerate(segments):
            for w in targets:
                feeds.setdefault(w, []).append(n)
        needs = []
        for source, elements, _, line in segments:
            wires = {source} if isinstance(source, str) else set()
            if source is not None and not isinstance(source, str):
                wires |= {r.name for r in walk_expr(source) if isinstance(r, Ref) and r.scope == "W"}
            for e in elements:
                for a in e.args:
                    wires |= {r.name for r in walk_expr(a.value) if isinstance(r, Ref) and r.scope == "W"}
            wires.discard("powerrail")
            for w in wires:
                if w not in feeds:
                    raise ParseError(f"wire#{w} is used but nothing feeds it", line)
            needs.append(wires)
        done, node, total = set(), {}, len(segments)
        while len(done) < total:
            ready = next((n for n in range(total) if n not in done
                          and all(f in done for w in needs[n] for f in feeds[w])), None)
            if ready is None:
                raise ParseError("the wires in this network form a loop", self.net.line)
            source, elements, targets, line = segments[ready]
            if source is None or source == "powerrail":
                flow = TRUE
            elif isinstance(source, str):
                flow = Ref("W", source, [], line)
            else:
                flow = source
            flow = self.run(flow, elements)
            for w in targets:
                node[w] = or_(node.get(w), flow, line)
                if all(f in done or f == ready for f in feeds[w]):
                    self.net.stmts.append(Assign(Ref("W", w, [], line), node[w], "wire", line))
            done.add(ready)

    def hold(self, flow, line):
        """Freezes the power flow before something is written, so a coil can't change its own rung."""
        if flow is TRUE or (isinstance(flow, Ref) and flow.scope == "W"):
            return flow
        self.temp += 1
        w = Ref("W", f"f{self.temp}", [], line)
        self.net.stmts.append(Assign(w, flow, "wire", line))
        return w

    def when(self, flow, stmts, line):
        if flow is TRUE:
            self.net.stmts += stmts
        else:
            self.net.stmts.append(If([(flow, stmts)], None, line, ladder=True))

    def run(self, flow, elements):
        from .parser import ParseError
        for e in elements:
            name, args, line = e.name, e.args, e.line

            def arg(key, pos=None, required=True):
                for a in args:
                    if a.name and a.name.lower() == key:
                        return a.value
                if pos is not None and pos < len(args) and args[pos].name is None:
                    return args[pos].value
                if required:
                    raise ParseError(f"{e.name} needs '{key}'", line)
                return None

            def target(key, pos=None):
                r = arg(key, pos)
                if not isinstance(r, Ref):
                    raise ParseError(f"{e.name} needs a tag to write to", line)
                return r

            if name == "CONTACT":
                flow = and_(flow, arg("operand", 0), line)
            elif name == "I_CONTACT":
                flow = and_(flow, Un("NOT", arg("operand", 0), line), line)
            elif name == "NOT":
                flow = Un("NOT", flow, line)
            elif name in ("A", "O", "X"):
                op = {"A": "AND", "O": "OR", "X": "XOR"}[name]
                for a in args:
                    if a.value is not None:
                        flow = a.value if flow is TRUE and a.name and a.name.lower() == "in1" else Bin(op, flow, a.value, line)
            elif name in ("COIL", "I_COIL"):
                flow = self.hold(flow, line)
                value = flow if name == "COIL" else Un("NOT", flow, line)
                self.net.stmts.append(Assign(target("operand", 0), value, "coil", line))
            elif name in ("S_COIL", "R_COIL"):
                flow = self.hold(flow, line)
                on = name == "S_COIL"
                self.when(flow, [Assign(target("operand", 0), Lit(on, "Bool", str(on).upper()), "set" if on else "reset", line)], line)
            elif name in ("P_CONTACT", "N_CONTACT"):
                edge = Call("R_EDGE" if name[0] == "P" else "F_EDGE", [Arg(None, "", arg("operand", 0)), Arg(None, "", target("bit", 1))], None, line)
                flow = self.hold(and_(flow, self.hold(edge, line), line), line)
            elif name in ("P_TRIG", "N_TRIG"):
                edge = Call("R_EDGE" if name[0] == "P" else "F_EDGE", [Arg(None, "", flow), Arg(None, "", target("bit", 0))], None, line)
                flow = self.hold(edge, line)
            elif name in ("P_COIL", "N_COIL"):
                flow = self.hold(flow, line)
                edge = Call("R_EDGE" if name[0] == "P" else "F_EDGE", [Arg(None, "", flow), Arg(None, "", target("bit", 1))], None, line)
                self.net.stmts.append(Assign(target("operand", 0), edge, "coil", line))
            elif name.endswith("_CONTACT") and name.split("_")[0] in COMPARE:
                flow = and_(flow, Bin(COMPARE[name.split("_")[0]], arg("in1", 0), arg("in2", 1), line), line)
            elif name in ("INRANGE", "OUTRANGE", "IN_RANGE", "OUT_RANGE"):
                lo, v, hi = arg("min", 0), arg("in", 1, False) or arg("val", 1), arg("max", 2)
                inside = Bin("AND", Bin(">=", v, lo, line), Bin("<=", v, hi, line), line)
                flow = and_(flow, Un("NOT", inside, line) if name[0] == "O" else inside, line)
            elif name in ("OK_CONTACT", "NOTOK_CONTACT", "NOT_OK_CONTACT"):
                ok = Call("IS_VALID", [Arg(None, "", arg("operand", 0))], None, line)
                flow = and_(flow, ok if name[0] == "O" else Un("NOT", ok, line), line)
            elif name == "MOVE":
                flow = self.hold(flow, line)
                src = arg("in", 0)
                outs = [a.value for a in args if a.op == "=>" and a.value is not None]
                self.when(flow, [Assign(o, src, "move", line) for o in outs], line)
            elif name in MATH:
                flow = self.hold(flow, line)
                ins = [a.value for a in args if a.op != "=>" and a.value is not None]
                if len(ins) < 2:
                    raise ParseError(f"{name} needs at least 2 inputs", line)
                v = ins[0]
                for x in ins[1:]:
                    v = Bin(MATH[name], v, x, line)
                self.when(flow, [Assign(a.value, v, "move", line) for a in args if a.op == "=>" and a.value is not None], line)
            elif name in ("INC", "DEC"):
                flow = self.hold(flow, line)
                r = next((a.value for a in args if isinstance(a.value, Ref)), None)
                if r is None:
                    raise ParseError(f"{name} needs a tag", line)
                self.when(flow, [Assign(r, Bin("+" if name == "INC" else "-", r, Lit(1, "Int", "1"), line), "move", line)], line)
            elif name in ONE_INPUT or name in MULTI_INPUT:
                flow = self.hold(flow, line)
                ins = [Arg(a.name, a.op, a.value) for a in args if a.op != "=>" and a.value is not None]
                self.when(flow, [Assign(a.value, Call(name, ins, None, line), "move", line)
                                 for a in args if a.op == "=>" and a.value is not None], line)
            elif name in ("S_SR", "SR", "S_RS", "RS"):
                flow = self.hold(flow, line)
                q = target("operand", 0)
                other = arg("r1", None, False) or arg("s1", None, False) or arg("r", None, False) or arg("s", None, False)
                if other is None:
                    raise ParseError(f"{name} needs its second input", line)
                if name.endswith("SR"):           # reset wins
                    v = Bin("AND", Bin("OR", q, flow, line), Un("NOT", other, line), line)
                else:                              # set wins, power flow is the reset input
                    v = Bin("OR", Bin("AND", q, Un("NOT", flow, line), line), other, line)
                self.net.stmts.append(Assign(q, v, "sr", line))
                flow = q
            elif name in ("JUMPCOIL", "I_JUMPCOIL"):
                label = arg("label", 0)
                cond = Un("NOT", flow, line) if name[0] == "I" else flow
                self.net.stmts.append(Jump("GOTO", getattr(label, "name", str(label)), None if cond is TRUE else cond, line))
            elif name in ("RETURN", "RETURNCOIL"):
                self.net.stmts.append(Jump("RETURN", "", None if flow is TRUE else flow, line))
            elif name == "CALL":
                flow = self.call(flow, e)
            else:
                flow = self.hold(flow, line)
                self.net.stmts.append(CallS(Call(name, args, None, line), line, None if flow is TRUE else flow))
            if e.attrs.get("negated"):
                flow = Un("NOT", flow, line)
            e.flow = flow
        return flow

    def call(self, flow, e):
        c = e.call
        line = e.line
        if c.method in TIMERS or c.method in COUNTERS:
            flow = self.hold(flow, line)
            pin = "IN" if c.method in TIMERS else "CU" if c.method in ("CTU", "CTUD") else "CD"
            call = Call(c.target, [Arg(pin, ":=", flow)] + [a for a in c.args if (a.name or "").upper() != pin], c.method, line)
            self.net.stmts.append(CallS(call, line))
            out = "QU" if c.method == "CTUD" else "Q"
            return Ref(c.target.scope, c.target.name, c.target.parts + [("m", out)], line)
        flow = self.hold(flow, line)
        self.net.stmts.append(CallS(c, line, None if flow is TRUE else flow))
        return flow
