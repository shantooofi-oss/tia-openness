"""Builds the page of 'tiaplc play': one HTML file with the program, its screens, its IO and the simulated machine in it."""
import base64
import json
import re
import zlib

from . import DISCLAIMER, __version__, sim
from .analysis import Analysis
from .ast import Block, Lit, Network, Ref, Type, walk_expr
from .parser import ParseError, Parser
from .play import SHOWN, SYS, Code, Layout, Program, Stop, Val, engine, q, read_part

HMI_KEYS = {"prefix", "connection", "click", "pagetag", "tag", "screen", "page", "button", "text", "label", "field", "rect", "dyn", "set", "start"}
PROPS = {"backcolor", "forecolor", "bordercolor", "borderwidth", "visible", "enabled", "left", "top", "width", "height", "text", "processvalue", "alternatebackcolor", "opacity"}
DRAWN = ("Rectangle", "Text", "Button", "IOField", "Circle", "Ellipse", "Line", "Bar", "Slider", "ToggleSwitch", "TextBox", "Gauge", "SymbolicIOField", "CheckBoxGroup")
SINGLE = "birlts"


class Page:
    def __init__(self, prj, plc, block=None, machine=None, dt=100):
        self.prj, self.plc, self.dt = prj, plc, dt
        self.warn = []                   # what the page can't do, shown on it
        self.p = Program(prj, plc, unit=block)
        self.block = self.p.blocks[block.lower()].b if block else None
        self.look = Code(self.p, Block("FC", "Machine", sections={}), len(self.p.blocks))
        self.look.trace, self.look.net, self.look.tid_of = False, Network(0, "SCL"), {}
        self.look.wires, self.look.tmp, self.look.loop, self.look.out, self.look.used = set(), 0, 0, [], []
        self.fresh_names = {}
        self.io = self.io_list()
        self.guessed = machine is None and not block
        self.rules, self.rule_js = [], ""
        text = machine if machine is not None else self.guess() if not block else ""
        self.machine(text)
        self.screens, self.start, self.hmi_tags = {}, None, {}
        self.hmi()

    # ---------- finding things by name ----------
    def ref(self, text):
        """Parses a name like Db.member[2].x with or without quotes."""
        p = Parser(text)
        e = p.expr()
        if p.t.kind != "eof":
            raise ParseError(f"didn't expect '{p.t.text}'", 1)
        for r in walk_expr(e):
            if isinstance(r, Ref) and r.scope == "?":
                r.scope = "G"
        return e

    def spot(self, text):
        """(place in memory, layout, bit or None) of one value."""
        e = self.ref(text)
        if not isinstance(e, Ref):
            raise Stop(f"'{text}' isn't a tag")
        pl = self.look.place(e)
        if pl.dynamic:
            raise Stop(f"'{text}' has an index that changes")
        bit = None
        if pl.bit:
            m = re.match(r"%?X?(\d+)$", str(e.parts[-1][1]), re.I)
            bit = int(m.group(1)) if m else None
        return pl.k, pl.layout, bit

    # ---------- IO ----------
    def io_list(self):
        out = []
        if self.block:
            c, base, refs = self.p.unit
            for sec, way in (("input", "in"), ("inout", "in"), ("output", "out"), ("return", "out")):
                for i, m in enumerate(self.block.sections.get(sec, [])):
                    if sec == "inout":
                        _, _, at, L = self.p.roots["inout " + m.name.lower()]
                    else:
                        off, L = c.data.by[m.name.lower()]
                        at = base + off if self.block.kind == "FB" else c.base + off
                    self.leaves(out, L, at, m.name, way, "", m.comment, {"input": "Inputs", "inout": "In/outs"}.get(sec, "Outputs"))
            return out
        for t in self.plc.tags.values():
            if t.area not in ("I", "E", "Q", "A"):
                continue
            _, _, at, L = self.p.roots[t.name.lower()]
            m = re.match(r"%?[A-Z]+(\d+)(?:\.(\d))?", t.address.upper().lstrip("%"))
            byte, bit = (int(m.group(1)), int(m.group(2) or 0)) if m else (0, 0)
            way = "in" if t.area in ("I", "E") else "out"
            self.leaves(out, L, at, t.name, way, t.address, getattr(t, "comment", "") or "", None, (byte, bit))
        out.sort(key=lambda x: (x["w"] != "in", x.pop("s", (0, 0)), 0)) if not self.block else None
        for x in out:
            byte = re.search(r"\d+", x["a"])
            x["g"] = x["g"] or (("Digital" if x["k"] == "b" else "Analog") + (" inputs" if x["w"] == "in" else " outputs") + (f" {'%I' if x['w'] == 'in' else '%Q'}{byte.group()}" if x["k"] == "b" and byte else ""))
        return out

    def leaves(self, out, L, at, name, way, address, note, group, order=(0, 0), depth=0):
        if L.kind in SINGLE:
            x = {"n": name, "p": at, "k": L.kind, "w": way, "a": address, "c": note, "g": group, "s": order, "t": L.id}
            if L.name.upper() in ("INT", "WORD", "UINT") and way == "in" and address:
                x["r"] = [0, 27648]
            out.append(x)
        elif L.kind == "o" and depth < 4:
            for n, off, sub, c, _ in L.members:
                self.leaves(out, sub, at + off, f"{name}.{n}", way, address, c, group, order, depth + 1)

    # ---------- the machine around the PLC ----------
    def machine(self, text):
        """machine.txt: what the plant does with the outputs. One rule per line."""
        code, start, acc, limits = [], [], {}, {}
        lines = [(n, re.sub(r"(//|#(?=\s|$)).*$", "", ln).strip()) for n, ln in enumerate(text.splitlines(), 1)]

        def number(L, at, js, line):
            return f"F[{at}]={self.look.fit(Val(js, 'r'), L, line)}" if L.kind in "rl" else f"F[{at}]=rnd({js})"
        for n, ln in lines:
            m = re.match(r"^(.+?)\s+stays?\s+(-?[\d.]+)\s*\.\.\s*(-?[\d.]+)$", ln, re.I)
            if m:
                try:
                    limits[self.spot(m.group(1))[0]] = (float(m.group(2)), float(m.group(3)))
                except (Stop, ParseError) as e:
                    self.warn.append(f"machine file, line {n}: {e}")
        for n, ln in lines:
            if not ln or re.search(r"\sstays?\s+-?[\d.]", ln, re.I):
                continue
            try:
                self.look.out, before = [], self.look.tmp
                m = re.match(r"^(.+?)\s+starts?\s+(on|off|at\s+(.+))$", ln, re.I)
                if m:
                    for name in m.group(1).split(","):
                        at, L, bit = self.spot(name.strip())
                        v = m.group(2).lower() == "on"
                        if m.group(3):
                            v = Parser(m.group(3)).expr().value if L.kind != "b" else m.group(3).strip().lower() in ("1", "true")
                        elif L.kind != "b":
                            raise Stop(f"{name.strip()} isn't a Bool, use: {name.strip()} starts at 100")
                        self.p.image[at] = v
                        start.append(at)
                    self.rules.append({"t": ln, "on": 1, "w": start[-len(m.group(1).split(",")):], "s": 1})
                    continue
                i = len(self.rules)
                m = re.match(r"^(.+?)\s+(rises|falls)\s+(.+?)\s*(?:/\s*s|per\s+s(?:econd)?)(?:\s+while\s+(.+))?$", ln, re.I)
                if m:
                    at, L, bit = self.spot(m.group(1))
                    if L.kind not in "irl":
                        raise Stop(f"{m.group(1)} isn't a number")
                    rate = self.look.val(self.ref(m.group(3)))
                    cond = self.look.val(self.ref(m.group(4))) if m.group(4) else None
                    if rate.kind not in "ir" or cond and cond.kind != "b" or self.look.out or self.look.tmp != before:
                        raise Stop("the rate has to be a number and the condition a Bool")
                    if at not in acc:
                        acc[at] = self.p.take(Layout("l", "LReal"))
                        code.append(f"if(Math.abs(F[{acc[at]}]-F[{at}])>1)F[{acc[at]}]=F[{at}];")
                    lo, hi = limits.get(at, (0, 27648) if any(x["p"] == at and "r" in x for x in self.io) else sim.INT_RANGE.get(L.name.upper(), (-1e30, 1e30)))
                    sign = "+" if m.group(2).lower() == "rises" else "-"
                    code.append(f"if(!off[{i}]{'&&(' + cond.js + ')' if cond else ''}){{F[{acc[at]}]=Math.min({hi},Math.max({lo},F[{acc[at]}]{sign}({rate.js})*dt/1000));{number(L, at, f'F[{acc[at]}]', n)};}}")
                    self.rules.append({"t": ln, "on": 1, "w": [at]})
                    continue
                m = re.match(r"^(.+?)\s*:?=\s*(.+?)(?:\s+after\s+(\S+))?$", ln, re.I)
                if not m:
                    raise Stop(f"can't read '{ln}'")
                at, L, bit = self.spot(m.group(1))
                v = self.look.val(self.ref(m.group(2)))
                js = self.look.fit(v, L, n)
                if self.look.out or self.look.tmp != before or L.kind not in "birltS" or bit is not None:
                    raise Stop(f"can't do '{ln}'")
                if m.group(3):
                    wait = sim.duration(m.group(3), n)
                    x = self.p.take(Layout("l", "LReal", 2))
                    code.append(f"{{const v={js};if(v!==F[{x}]){{F[{x}]=v;F[{x + 1}]=now}}if(!off[{i}]&&now-F[{x + 1}]>={wait})F[{at}]=v;}}")
                else:
                    code.append(f"if(!off[{i}])F[{at}]={js};")
                self.rules.append({"t": ln, "on": 1, "w": [at]})
            except (Stop, ParseError, sim.SimError, AttributeError, ValueError) as e:
                self.warn.append(f"machine file, line {n}: {e}")
        self.rule_js = "const off=[];function machine(dt){" + "".join(code) + "}\n"

    def guess(self):
        """Without a machine file: inputs that are normally on, and feedback that follows its output."""
        ins = [x for x in self.io if x["w"] == "in" and x["k"] == "b"]
        outs = [x for x in self.io if x["w"] == "out" and x["k"] == "b"]

        def words(name):
            return [w.lower() for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", name.replace("_", " "))]
        drop_out = {"cmd", "run", "out", "on", "start", "contactor", "output", "do", "q", "command"}
        drop_in = {"feedback", "fbk", "fb", "running", "run", "is", "aux", "di", "i"}
        fb_words = {"feedback", "fbk", "fb", "running", "aux"}
        keys = {}
        for o in outs:
            keys.setdefault(tuple(w for w in words(o["n"]) if w not in drop_out), []).append(o)
        out, healthy = [], []
        for x in ins:
            w = words(x["n"])
            nc = re.search(r"\bNC\b", x["c"]) is not None
            if w and (w[-1] in ("ok", "nc", "healthy") or nc or w[0] in ("estop",) or w[:2] == ["e", "stop"]):
                healthy.append(x["n"])
                continue
            moved = [k for k in w if k in ("open", "opened", "closed", "close")]
            if fb_words & set(w) and not moved:
                match = keys.get(tuple(k for k in w if k not in drop_in), [])
                if len(match) == 1:
                    out.append(f'"{x["n"]}" = "{match[0]["n"]}" after 500ms')
            elif moved:
                stem = [k for k in w if k not in ("open", "opened", "closed", "close", "is", "ls", "limit", "switch", "sw", "feedback", "fbk", "fb", "end")]
                match = [o for key, os in keys.items() for o in os if [k for k in key if k != "open"] == stem]
                if len(match) == 1:
                    no = "NOT " if moved[-1].startswith("close") else ""
                    out.append(f'"{x["n"]}" = {no}"{match[0]["n"]}" after 1s')
        return ("\n".join(f'"{n}" starts on' for n in healthy) + "\n" + "\n".join(out)).strip()

    # ---------- screens ----------
    def hmi_tag(self, name):
        """Where an HMI tag lives: at its PLC tag, or in its own place when it's internal or unknown."""
        key = name.lower()
        if key not in self.hmi_tags:
            info = self.tag_info.get(key, {})
            path, at = info.get("PlcTag", ""), None
            if path and path.lower() not in ("<undefined>", "none"):
                try:
                    k, L, bit = self.spot(path)
                    if L.kind in SINGLE:
                        at = {"p": k, "k": L.kind, "t": L.id, "n": path}
                        if bit is not None:
                            at["b"] = bit
                    else:
                        self.warn.append(f"HMI tag {name} is a whole structure, that isn't simulated")
                except (Stop, ParseError) as e:
                    self.warn.append(f"HMI tag {name} points to {path}: {e}")
            if at is None:
                if key not in self.tag_info:
                    self.warn.append(f"HMI tag {name} isn't in the tag list, so the page only keeps its value itself")
                kind = info.get("DataType", "") if info.get("DataType", "").upper() in sim.INT_RANGE or info.get("DataType", "").upper() in ("BOOL", "REAL", "LREAL", "STRING", "WSTRING") else "LReal"
                L = self.p.of(Type("simple", kind), None)
                value = "" if L.kind == "s" else 0
                at = {"p": self.p.root("hmi", "HMI tag " + name, L, value), "k": L.kind, "t": L.id, "n": name, "own": 1}
            self.hmi_tags[key] = at
        return self.hmi_tags[key]

    def hmi(self):
        self.tag_info = {}
        for h in self.prj.hmis.values():
            self.tag_info.update(h.tags)
        specs = {k: v for k, v in self.prj.sources.items() if is_spec(v) and not k.upper().startswith("HMI_")}
        for text in specs.values():
            for ln in text.splitlines():
                c = [x.strip() for x in ln.split("|")]
                if c[0].lower() == "tag" and len(c) > 2:
                    self.tag_info[c[1].lower()] = {"Name": c[1], "PlcTag": c[2]}
        for h in self.prj.hmis.values():
            for name, s in h.screens.items():
                self.screens[name] = self.exported(name, s)
        for text in specs.values():
            self.spec(text)

    def note_item(self, screen, item, what):
        self.warn.append(f"Screen {screen}, {item}: {what}")

    def dyn(self, item, prop, tag, table):
        p = prop.split(".")[-1].lower()
        if p not in PROPS and p != "fontsize":
            return
        d = {"p": p, "t": self.hmi_tag(tag)}
        if table:
            d["m"] = table
        item["d"] = [x for x in item["d"] if x["p"] != p] + [d]

    def spec(self, text):
        """The screen file of SDBuild (hmi)."""
        prefix, click, pagetag, page, scr = "Gen_", None, None, None, None
        for n, raw in enumerate(text.splitlines(), 1):
            ln = raw.strip()
            if not ln or ln.startswith("#"):
                continue
            c = [x.strip() for x in ln.split("|")]
            c += [""] * (10 - len(c))
            w = c[0].lower()
            try:
                if w == "prefix":
                    prefix = c[1]
                elif w == "click":
                    click = c[1]
                elif w == "pagetag":
                    pagetag = c[1]
                elif w == "page":
                    page = None if c[1].lower() == "all" else c[1]
                elif w == "start":
                    self.start = c[1]
                elif w == "screen":
                    old = self.screens.get(c[1])
                    scr = {"n": c[1], "w": int(c[2] or 1280), "h": int(c[3] or 800), "bg": "#ffffff", "i": [i for i in old["i"] if not i["n"].startswith(prefix)] if old else []}
                    self.screens[c[1]] = scr
                elif w in ("button", "text", "label", "field", "rect"):
                    kind = {"label": "text"}.get(w, w)
                    x, y, wd, hg = (int(v) for v in c[2:6])
                    it = {"y": kind, "n": prefix + c[1], "x": x, "Y": y, "w": wd, "h": hg, "s": {}, "d": [], "e": []}
                    if w in ("button", "text"):
                        it["T"] = c[6]
                    size = c[8] if w == "button" else "" if w == "rect" else c[7]
                    if size:
                        it["s"]["fontsize"] = float(size)
                    if w == "rect":
                        it["s"]["backcolor"] = c[6]
                        if c[7]:
                            it["s"]["radius"] = float(c[7])
                    if w == "label":
                        self.dyn(it, "Text", c[6], None)
                    if w == "field":
                        self.dyn(it, "ProcessValue", c[6], None)
                    if w == "button" and c[7]:
                        it["e"].append(["Tapped", [["set", self.hmi_tag(click), float(c[7])]]])
                    if page is not None and pagetag:
                        it["s"]["visible"] = 0
                        self.dyn(it, "Visible", pagetag, [[float(page), float(page), 1]])
                    scr["i"].append(it)
                elif w in ("dyn", "set"):
                    it = next(i for i in scr["i"] if i["n"] == prefix + c[1])
                    if w == "set":
                        self.fixed(it, c[2], c[3])
                    else:
                        table = [[float(m.group(1)), float(m.group(2)), value(m.group(3))] for m in re.finditer(r"(-?\d+)\.\.(-?\d+)=([^;]+)", c[4])]
                        self.dyn(it, c[2], c[3], table)
            except (StopIteration, TypeError, ValueError, KeyError) as e:
                self.warn.append(f"Screen file, line {n} can't be shown: {ln[:80]}" + (f" ({e})" if str(e) else ""))

    @staticmethod
    def fixed(it, prop, v):
        p = prop.lower()
        if p == "forecolor" and v == "#00000000":
            return
        key = {"font.size": "fontsize", "font.weight": "bold", "font.italic": "italic"}.get(p, "radius" if "radius" in p else p)
        if key == "bold":
            it["s"]["bold"] = 1 if "bold" in v.lower() else 0
        elif key in ("left", "top", "width", "height"):
            it[{"left": "x", "top": "Y", "width": "w", "height": "h"}[key]] = float(v)
        else:
            it["s"][key] = value(v)

    def exported(self, name, s):
        pr = s["props"]
        out = {"n": name, "w": int(float(pr.get("Width", 1280))), "h": int(float(pr.get("Height", 800))), "bg": value(pr.get("BackColor", "#FFFFFF")), "i": []}
        for i in s["items"]:
            kind = re.sub(r"^Hmi", "", i["type"])
            p = i["props"]
            y = {"Rectangle": "rect", "Text": "text", "TextBox": "text", "Button": "button", "IOField": "field", "SymbolicIOField": "field", "Circle": "circle", "Ellipse": "circle",
                 "Bar": "bar", "Slider": "slider", "ToggleSwitch": "switch", "Gauge": "bar", "Line": "line"}.get(kind, "other")
            f = lambda k: float(re.sub(r"[^\d.\-]", "", p.get(k, "0")) or 0)  # noqa: E731
            it = {"y": y, "n": i["name"], "x": f("Left"), "Y": f("Top"), "w": f("Width"), "h": f("Height"), "s": {}, "d": [], "e": []}
            if y == "other":
                it["T"] = kind
                self.note_item(name, i["name"], f"{kind} isn't simulated, the page shows an empty box")
            elif "text" in i:
                it["T"] = i["text"].replace(" ⏎ ", "\n")
            if p.get("Visible") == "False":
                it["s"]["visible"] = 0
            for line in i.get("look", []):
                for k, v in re.findall(r"([\w.]+)=([^|]+)", line):
                    self.fixed(it, k, v.strip())
            for d in i["dyn"]:
                head, _, ranges = d.partition(" ranges: ")
                info = dict(re.findall(r"(\w+)=([^|]*[^|\s])", head))
                if not d.startswith("TagDynamization") or "Tag" not in info:
                    self.note_item(name, i["name"], f"{info.get('PropertyName', 'a property')} follows a {d.split(' ')[0]}, that isn't simulated")
                    continue
                table = []
                for r in ranges.split(" ; ") if ranges else []:
                    e = dict(re.findall(r"(\w+)=([^|]*[^|\s])", r))
                    try:
                        a = float(e.get("From", e.get("Value", 0)))
                        table.append([a, float(e.get("To", a)), value(e.get("Value", ""))])
                    except ValueError:
                        self.note_item(name, i["name"], "one range of its table can't be read")
                if y == "field" and info.get("PropertyName") == "ProcessValue" and info.get("ReadOnly") == "True":
                    it["s"]["readonly"] = 1
                self.dyn(it, info.get("PropertyName", ""), info["Tag"], table)
            for e in i["events"]:
                m = re.search(r"EventType=(\w+)", e)
                acts, rest = self.script(e.partition(" script: ")[2])
                if rest:
                    self.note_item(name, i["name"], f"part of its script isn't simulated: {rest[:80]}")
                if acts:
                    it["e"].append([m.group(1) if m else "Tapped", acts])
            out["i"].append(it)
        return out

    def script(self, code):
        """The calls of a button script the page can do. Returns them and what's left over."""
        acts = []

        def val(s):
            s = s.strip()
            if s.lower() in ("true", "false"):
                return 1 if s.lower() == "true" else 0
            if re.fullmatch(r"-?[\d.]+", s):
                return float(s)
            return s[1:-1] if len(s) > 1 and s[0] in "\"'" and s[-1] == s[0] else None

        def sysfct(m):
            fn, args = m.group(1), [x.strip() for x in re.findall(r'"[^"]*"|\'[^\']*\'|[^,]+', m.group(2))]
            name = args[0].strip("\"'") if args else ""
            x = val(args[1]) if len(args) > 1 else None
            if fn == "ChangeScreen":
                acts.append(["screen", name])
            elif fn in ("SetTagValue", "IncreaseTag", "DecreaseTag") and x is not None or fn in ("SetBitInTag", "ResetBitInTag", "InvertBitInTag", "SetBit", "ResetBit", "InvertBit"):
                acts.append([{"SetTagValue": "set", "IncreaseTag": "add", "DecreaseTag": "sub", "SetBitInTag": "bit1", "ResetBitInTag": "bit0", "InvertBitInTag": "bitx",
                              "SetBit": "on", "ResetBit": "off", "InvertBit": "flip"}[fn], self.hmi_tag(name), x or 0])
            else:
                return m.group(0)
            return ""

        def write(m):
            x = val(m.group(2))
            if x is None:
                return m.group(0)
            acts.append(["set", self.hmi_tag(m.group(1)), x])
            return ""
        code = re.sub(r"//[^⏎]*", "", re.sub(r"/\*.*?\*/", "", code))
        code = re.sub(r"(?:await\s+)?(?:HMIRuntime\.)?(?:\w+\.)*(?:SysFct\.)?\b(SetTagValue|SetBitInTag|ResetBitInTag|InvertBitInTag|IncreaseTag|DecreaseTag|ChangeScreen|SetBit|ResetBit|InvertBit)\(([^()]*)\)\s*;?", sysfct, code)
        code = re.sub(r"(?:HMIRuntime\.)?Tags\(\s*[\"']([^\"']+)[\"']\s*\)\.Write\(([^()]*)\)\s*;?", write, code)
        code = re.sub(r"export\s+(?:async\s+)?function\s+\w+\([^)]*\)|[{}⏎;\s…]+", " ", code).strip()
        return acts, code

    # ---------- all the data the page needs ----------
    def data(self):
        p = self.p
        js, d = engine(p, self.rule_js)
        types = []
        for L in p.types:
            if L.kind == "o":
                block = p.blocks.get(L.fb.name.lower()) if L.fb else None
                types.append(["o", L.name, [[n, off, sub.id, note, sec] for n, off, sub, note, sec in L.members], block.no if block else -1])
            elif L.kind == "a":
                types.append(["a", "", L.lo, L.n, L.elem.id, L.elem.size])
            elif L.kind == "y":
                show_ = SHOWN["C" if L.name.upper().startswith(("CT", "IEC_COUNTER", "IEC_UCOUNTER", "IEC_DCOUNTER")) or "COUNTER" in L.name.upper() else "E" if "TRIG" in L.name.upper() else "T"]
                types.append(["y", L.name, [SYS.index(x) for x in show_]])
            else:
                types.append([L.kind, L.name, list(sim.INT_RANGE.get(L.name.upper(), ())), L.cut])
        blocks, sources = [], {}
        for c in p.blocks.values():
            b = c.b
            text = self.prj.sources.get(b.path, "").replace("\r\n", "\n").split("\n")
            end = next((i for i in range(b.line, len(text)) if re.match(r"\s*END_(FUNCTION|FUNCTION_BLOCK|ORGANIZATION_BLOCK)\b", text[i], re.I)), len(text))
            for k, m in enumerate(c.models):
                if "vals" in m:
                    a = b.networks[k].line
                    if b.from_scl and a > 0 and not re.match(r"\s*BEGIN\s*$", text[a - 1], re.I):
                        a -= 1
                    z = b.networks[k + 1].line - 1 if k + 1 < len(b.networks) else end
                    if not b.from_scl:
                        lines = [i for i in range(a, z) if re.match(r"\s*(END_NETWORK|NETWORK|\{.*\}\s*$)", text[i], re.I)]
                        z = min([i for i in lines if re.match(r"\s*END_NETWORK", text[i], re.I)] + [z])
                    rows = text[a:z]
                    while rows and not rows[-1].strip():
                        rows.pop()
                    while rows and (not rows[0].strip() or re.match(r"\s*(\{.*\}|NETWORK.*)\s*$", rows[0])):
                        rows.pop(0)
                        a += 1
                    m["src"], m["at"] = rows, a + 1
            blocks.append({"n": b.name, "k": b.kind, "c": b.title, "o": b.comment, "p": c.params, "m": c.models, "s": c.sites, "d": c.data.id, "db": c.base, "t": c.temp.id, "tb": c.temp_base, "f": c.first})
        roots = [[kind, name, at, L.id] for kind, name, at, L in p.roots.values()]
        tests = {k.rsplit("/", 1)[-1]: v for k, v in self.prj.sources.items() if k.lower().endswith(".plctest")}
        name = self.block.name if self.block else self.prj.name
        d.update({"name": name, "plc": self.plc.name, "version": __version__, "dt": self.dt, "types": types, "blocks": blocks, "roots": roots, "io": self.io, "kinds": "".join(p.trace_type),
                  "unit": self.block.name if self.block else None, "unitBase": p.unit[1] if p.unit else -1, "unitRefs": p.unit[2] if p.unit else [], "rules": self.rules, "guessed": self.guessed and bool(self.rules),
                  "screens": list(self.screens.values()), "start": self.start, "warn": self.warn, "notes": [[k, v] for k, v in p.notes.items()],
                  "tags": [[t.name, t.address, p.roots[t.name.lower()][2]] for t in self.plc.tags.values()], "tests": tests, "disclaimer": DISCLAIMER,
                  "sys": SYS})
        return js, d

    def html(self):
        js, d = self.data()
        d["warn"] = list(dict.fromkeys(d["warn"]))
        packed = base64.b64encode(zlib.compress(json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)).decode()
        code = safe(js) + safe(read_part("play_ui.js"))
        out = read_part("play.html")
        for k, v in (("NAME", esc(d["name"])), ("CSS", read_part("play.css")), ("DATA", packed), ("CODE", code), ("DISCLAIMER", esc(DISCLAIMER))):
            out = out.replace("{{" + k + "}}", v, 1)
        return out, d


def safe(js):
    return js.replace("</", "<\\/")


def is_spec(text):
    """An SDBuild screen file."""
    words = [ln.split("|")[0].strip().lower() for ln in text.splitlines() if "|" in ln and not ln.lstrip().startswith("#")]
    return "screen" in words and sum(w in HMI_KEYS for w in words) > len(words) * 0.8


def is_machine(name, text):
    return name.rsplit("/", 1)[-1].lower() in ("machine.txt",) or text.lstrip().lower().startswith("# machine")


def value(v):
    v = v.strip()
    m = re.fullmatch(r"#([0-9A-Fa-f]{8})", v)
    if m:
        a, rgb = int(m.group(1)[:2], 16), m.group(1)[2:]
        return "#" + rgb if a == 255 else f"rgba({int(rgb[:2], 16)},{int(rgb[2:4], 16)},{int(rgb[4:], 16)},{a / 255:.3g})"
    if v.lower() in ("true", "false"):
        return 1 if v.lower() == "true" else 0
    try:
        return float(v)
    except ValueError:
        return v


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def main_block(plc):
    """Without a program that calls things: the block to run on its own."""
    if any(b.networks for b in plc.ordered("OB")):
        return None
    called = {c.callee.lower() for c in calls_of(plc) if c.callee}
    own = [b for b in plc.ordered("FB", "FC") if b.name.lower() not in called]
    return (own or plc.ordered("FB", "FC") or [None])[0]


def calls_of(plc):
    return Analysis(plc).calls


def build(prj, plc=None, block=None, machine=None, dt=100):
    """(html, data) of the page."""
    plcs = [p for p in prj.plcs.values() if p.blocks]
    if not plcs:
        raise ValueError("There's no PLC code in these files, so there's nothing to run.")
    if plc:
        found = [p for p in plcs if p.name.lower() == plc.lower()]
        if not found:
            raise ValueError(f"No PLC '{plc}'. Found: {', '.join(p.name for p in plcs)}")
        p = found[0]
    else:
        p = max(plcs, key=lambda x: (any(b.networks for b in x.ordered("OB")), len(x.blocks)))
    if block:
        b = p.block(block)
        if b is None or b.kind not in ("FB", "FC"):
            raise ValueError(f"No FB or FC '{block}'. Found: {', '.join(x.name for x in p.ordered('FB', 'FC'))}")
        block = b.name
    else:
        b = main_block(p)
        block = b.name if b else None
    if machine is None:
        machine = next((t for k, t in prj.sources.items() if is_machine(k, t)), None)
    page = Page(prj, p, block, machine, dt)
    return page.html()


