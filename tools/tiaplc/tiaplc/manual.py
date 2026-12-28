"""Makes the customer's manual. Somebody writes the words in manual.md. This takes the numbers, the pictures and the steps
from the program itself, runs the program with the simulated machine, and says where the words and the program don't agree."""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

from . import DISCLAIMER, __version__, draw, explain, sim
from .analysis import Analysis
from .ast import CallS, Lit, Ref, walk_expr, walk_stmts
from .draw import esc
from .machine import Machine
from .page import Page, is_machine, main_block
from .parser import ParseError, Parser
from .play import Stop, read_part

FONTS = (("Barlow Semi Condensed", 500, "normal", "barlow-semi-condensed-latin-500-normal"), ("Barlow Semi Condensed", 600, "normal", "barlow-semi-condensed-latin-600-normal"),
         ("Barlow Semi Condensed", 700, "normal", "barlow-semi-condensed-latin-700-normal"), ("Source Sans 3", 400, "normal", "source-sans-3-latin-400-normal"),
         ("Source Sans 3", 600, "normal", "source-sans-3-latin-600-normal"), ("Source Sans 3", 400, "italic", "source-sans-3-latin-400-italic"))
PAPER = {"letter": ("8.5in", "11in"), "a4": ("210mm", "297mm")}
HEAD_KEYS = {"title", "subtitle", "for", "by", "contact", "revision", "date", "logo", "color", "paper", "cover", "scan", "contents"}
FENCES = {"run", "screen", "steps", "trend", "alarms", "settings", "io", "warning", "caution", "notice"}


class Wrong(Exception):
    pass


def norm(s):
    return re.sub(r"\W+", " ", s.lower()).strip()


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else [c.strip() for c in line.split("|")]


def span(ms):
    """2700000 -> 45 min"""
    if ms < 1000:
        return f"{ms:g} ms"
    h, m, s = int(ms // 3600000), int(ms % 3600000 // 60000), ms % 60000 / 1000
    return " ".join(x for x in (f"{h} h" if h else "", f"{m} min" if m else "", f"{s:g} s" if s else "") if x)


class Watch:
    """Sits in the simulator while a run plays: takes the pictures and writes down the curves."""

    def __init__(self, m, run):
        self.m, self.run, self.moments, self.curves, self.moves = m, run, {}, {}, {}
        self.texts = set()          # every text the screens showed
        self.paths = sorted({p for r, p in m.wanted if r == run})

    def start(self, u):
        self.u = u
        self.e = {p: self.m.ref(p) for p in self.paths + list(self.m.watched)}
        self.state = {}
        self.shows = [self.m.ref(t["n"]) for t in self.m.page.hmi_tags.values() if t["k"] == "s" and not t.get("own")] if self.m.page else []
        self.step()

    def value(self, e):
        return self.u.sim.value(self.u.frame(), e)

    def step(self):
        t = self.u.sim.now / 1000
        for p in self.paths:
            v, pts = self.value(self.e[p]), self.curves.setdefault(p, [])
            if isinstance(v, float) or not pts or pts[-1][1] != v:
                pts.append((t, v))
        for p in self.m.watched:
            v = self.value(self.e[p])
            if p in self.state and self.state[p] != v:
                self.moves.setdefault(p, set()).add((self.state[p], v))
            self.state[p] = v
        self.texts.update(self.value(e) for e in self.shows)
        self.end = t

    def moment(self, name):
        if name in self.moments:
            raise sim.SimError(f"moment '{name}' is there twice")
        vals = {}
        for path in {t["n"] for t in self.m.page.hmi_tags.values() if not t.get("own")} if self.m.page else ():
            vals[path] = self.value(self.m.ref(path))
        self.moments[name] = (self.u.sim.now / 1000, vals)


class Manual:
    def __init__(self, prj, text, folder=".", machine=None):
        self.prj, self.folder = prj, folder
        plcs = [p for p in prj.plcs.values() if p.blocks]
        if not plcs:
            raise ValueError("There's no PLC code in these files, so there's nothing to write a manual about.")
        self.plc = max(plcs, key=lambda x: (any(b.networks for b in x.ordered("OB")), len(x.blocks)))
        self.an = Analysis(self.plc)
        self.seqs = [m for m in explain.machines(self.plc, self.an) if m.is_state]
        self.machine = machine if machine is not None else next((t for k, t in prj.sources.items() if is_machine(k, t)), None)
        self.wrong, self.gaps, self.good = [], [], []
        self.refs, self.now = {}, None
        b = main_block(self.plc)
        try:
            self.page = Page(prj, self.plc, b.name if b else None, self.machine or "", 100)
        except (Stop, sim.SimError, ParseError) as e:
            self.page = None
            self.gaps.append(f"The screens can't be drawn: {e}")
        self.unit = b.name if b else None
        self.screens = self.page.screens if self.page else {}
        self.texts = self.program_texts()
        self.labels = {norm(i["T"]) for s in self.screens.values() for i in s["i"] if i.get("T")} | {norm(t) for t in self.texts}
        self.read(text)

    # ---------- the program ----------
    def ref(self, text):
        if text not in self.refs:
            try:
                p = Parser(text)
                e = p.expr()
            except ParseError as x:
                raise Wrong(f"'{text}': {x}") from None
            if p.t.kind != "eof":
                raise Wrong(f"can't read '{text}'")
            for r in walk_expr(e):
                if isinstance(r, Ref) and r.scope == "?":
                    r.scope = "G"
            self.refs[text] = e
        return self.refs[text]

    def program_texts(self):
        out = []
        for b in self.plc.ordered("OB", "FB", "FC"):
            for net in b.networks:
                for s, _ in walk_stmts(net.stmts):
                    for x in walk_expr(s.call if isinstance(s, CallS) else getattr(s, "value", None)):
                        if isinstance(x, Lit) and isinstance(x.value, str) and re.search(r"[A-Za-z]{3}", x.value) and x.value not in out:
                            out.append(x.value)
        return out

    def fresh(self):
        """The program after its first scans, as it starts."""
        if self.now is None:
            u = sim.Unit(self.plc, self.an, self.unit)
            plant = Machine(u, self.machine) if self.machine else None
            for _ in range(3):
                if plant:
                    plant.step(100)
                u.scan(100)
            self.now = u, plant
        return self.now

    def value(self, path):
        """A number out of the program: Block.CONSTANT, or anything that has a value after the start."""
        first, _, rest = path.partition(".")
        b = self.plc.block(first)
        if b is not None and rest and b.kind in ("FB", "FC", "OB"):
            sec, d = b.find_local(rest)
            if d is None or d.init is None:
                raise Wrong(f"{first} has no constant or start value '{rest}'")
            v = d.init.value if isinstance(d.init, Lit) else self.an.constant(b, d.init)
            t = d.type.name.upper()
        else:
            u, _ = self.fresh()
            try:
                e = self.ref(path)
                v = u.sim.value(u.frame(), e)
                t = u.sim.slot(u.frame(), e).type.name.upper() if isinstance(e, Ref) else ""
            except sim.SimError as x:
                raise Wrong(f"'{path}' isn't in the program: {x}") from None
        if isinstance(v, (sim.Obj, sim.Arr)) or v is None:
            raise Wrong(f"'{path}' isn't one value")
        return span(v) if "TIME" in t else draw.num(v) if isinstance(v, float) else str(v)

    # ---------- reading manual.md ----------
    def read(self, text):
        lines = text.replace("\r\n", "\n").lstrip("\ufeff").split("\n")
        self.meta, i = {"subtitle": "Operating manual", "paper": "letter", "color": "#005387", "scan": "100ms"}, 0
        if lines and lines[0].strip() == "---":
            i = 1
            while i < len(lines) and lines[i].strip() != "---":
                k, _, v = lines[i].partition(":")
                if k.strip():
                    if k.strip().lower() not in HEAD_KEYS:
                        self.wrong.append(f"line {i + 1}: '{k.strip()}' isn't known here. Use: {', '.join(sorted(HEAD_KEYS))}")
                    self.meta[k.strip().lower()] = v.strip()
                i += 1
            i += 1
        self.meta.setdefault("title", self.prj.name)
        self.parts = []                  # (line, kind, head, lines)
        while i < len(lines):
            ln = lines[i]
            m = re.match(r"^```\s*(\w+)?\s*(.*)$", ln)
            if m:
                j = i + 1
                while j < len(lines) and not lines[j].startswith("```"):
                    j += 1
                self.parts.append((i + 1, (m.group(1) or "text").lower(), m.group(2).strip(), lines[i + 1:j]))
                i = j + 1
                continue
            self.parts.append((i + 1, "md", "", [ln]))
            i += 1
        self.wanted, self.watched, self.names = set(), {}, {}
        for n, kind, head, body in self.parts:
            if kind == "trend":
                self.wanted |= {(head, cells(x)[1]) for x in body if x.count("|")}
            if kind == "steps":
                names = {}
                for x in body:
                    m = re.match(r"^(?:side\s+)?(-?\d+)\s*\|\s*([^|]+)", x.strip())
                    if m:
                        names[int(m.group(1))] = m.group(2).strip()
                    if x.lower().startswith("watch:"):
                        self.watched[x.partition(":")[2].strip()] = head
                self.names[head.lower()] = names
        self.plain = norm(text)

    # ---------- runs ----------
    def play(self):
        self.runs, self.used = {}, set()
        code = hashlib.sha256()
        for k in sorted(self.prj.sources):
            if not k.lower().endswith((".md", ".plctest")):
                code.update(f"{k}\0{self.prj.sources[k]}\0".encode())
        for n, kind, head, body in self.parts:
            if kind != "run":
                continue
            name, _, what = head.partition(":")
            name, what = name.strip(), what.strip()
            if name in self.runs:
                self.wrong.append(f"line {n}: run '{name}' is there twice")
                continue
            top = ["program" if self.unit is None else f"unit {self.unit}"] + (["machine"] if self.machine else []) + [f"scan {self.meta['scan']}"]
            pad = [""] * max(0, n - 1 - len(top))           # so the line numbers in a message are the ones of manual.md
            w = Watch(self, name)
            # the same run of the same program gives the same result, so changing words doesn't play everything again
            key = code.copy()
            key.update(json.dumps([__version__, top, body, self.machine, w.paths, sorted(self.watched)]).encode())
            keep = os.path.join(tempfile.gettempdir(), "tiaplc-manual", key.hexdigest() + ".json")
            try:
                with open(keep, encoding="utf-8") as f:
                    got = json.load(f)
            except (OSError, ValueError):
                res = sim.run_tests(self.plc, "\n".join(top + pad + [f'test "{name}"'] + body), machine=self.machine, watch=w)[0]
                got = {"error": res.error, "end": w.end, "moments": w.moments, "curves": w.curves, "moves": {k: sorted(v) for k, v in w.moves.items()}, "texts": sorted(w.texts)}
                if res.ok:
                    try:
                        os.makedirs(os.path.dirname(keep), exist_ok=True)
                        with open(keep, "w", encoding="utf-8") as f:
                            json.dump(got, f)
                    except OSError:
                        pass
            self.runs[name] = got
            if got["error"] is None:
                self.good.append(f"run {name}{', ' + what if what else ''}: {span(got['end'] * 1000)} of machine time")
            else:
                self.wrong.append(f"run '{name}': {got['error']}")

    def moment(self, text):
        run, _, name = text.partition("/")
        if run.strip() not in self.runs:
            raise Wrong(f"there's no run '{run.strip()}'")
        w = self.runs[run.strip()]
        if name.strip() not in w["moments"]:
            raise Wrong(f"run '{run.strip()}' has no moment '{name.strip()}'" + (", it stopped before that" if w["error"] else ""))
        return w["moments"][name.strip()][1]

    # ---------- words ----------
    def inline(self, s, line):
        keep = []

        def hold(x):
            keep.append(x)
            return f"\x00{len(keep) - 1}\x00"

        def val(m):
            try:
                return hold(esc(self.value(m.group(1).strip())).replace(" ", "&nbsp;"))
            except (Wrong, sim.SimError, ParseError) as e:
                self.wrong.append(f"line {line}: {e}")
                return hold(f'<mark>{esc(m.group(0))}</mark>')

        def key(m):
            if self.labels and norm(m.group(1)) not in self.labels:
                self.wrong.append(f"line {line}: there's no [{m.group(1)}] on the screens")
            return hold(f'<b class="key">{esc(m.group(1))}</b>')
        if re.search(r"(^|\s)\?\?\?", s):
            self.gaps.append(f"line {line}: still to write (???)")
        s = re.sub(r"\{\{(.+?)\}\}", val, s)
        s = re.sub(r"`([^`]+)`", lambda m: hold(f"<code>{esc(m.group(1))}</code>"), s)
        s = re.sub(r"\[([^\]]+)\]\(#([\w-]+)\)", lambda m: hold(f'<a class="to" href="#{m.group(2)}">{esc(m.group(1))}</a>'), s)
        s = re.sub(r"\[([^\]]+)\]\((https?:[^)\s]+|mailto:[^)\s]+)\)", lambda m: hold(f'<a href="{esc(m.group(2))}">{esc(m.group(1))}</a>'), s)
        s = re.sub(r"\[([^\]]+)\]", key, s)
        s = esc(s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"(?<![\w*])\*([^*\s][^*]*)\*(?!\w)", r"<i>\1</i>", s)
        return re.sub("\x00(\\d+)\x00", lambda m: keep[int(m.group(1))], s)

    def picture(self, path, line):
        full = os.path.join(self.folder, path)
        kind = {"png": "png", "jpg": "jpeg", "jpeg": "jpeg", "gif": "gif", "webp": "webp", "svg": "svg+xml"}.get(path.rsplit(".", 1)[-1].lower())
        if not kind or not os.path.exists(full):
            self.wrong.append(f"line {line}: there's no picture {path}")
            return None
        with open(full, "rb") as f:
            return f"data:image/{kind};base64," + base64.b64encode(f.read()).decode()

    # ---------- the pages ----------
    def body(self):
        out, toc, ch, sec, self.fig = [], [], 0, 0, 0
        md = []

        def flush():
            out.extend(self.markdown(md))
            md.clear()
        for n, kind, head, lines in self.parts:
            if kind == "md":
                m = re.match(r"^(#{2,4})\s+(.+?)(?:\s*\{#([\w-]+)\})?\s*$", lines[0])
                if m:
                    flush()
                    level, title = len(m.group(1)), m.group(2)
                    ident = m.group(3) or re.sub(r"\W+", "-", title.lower()).strip("-")
                    no = ""
                    if level == 2:
                        ch, sec = ch + 1, 0
                        no = str(ch)
                    elif level == 3:
                        sec += 1
                        no = f"{ch}.{sec}"
                    out.append(f'<h{level} id="{ident}">' + (f"<span>{no} </span>" if no else "") + f"{self.inline(title, n)}</h{level}>")
                    if level < 4:
                        toc.append((level, no, title, ident))
                elif re.match(r"^#\s", lines[0]):
                    self.wrong.append(f"line {n}: the title goes at the top (title: ...), chapters start with ##")
                else:
                    md.append((n, lines[0]))
                continue
            flush()
            if kind == "run":
                continue
            if kind not in FENCES:
                self.wrong.append(f"line {n}: a ``` part can be: {', '.join(sorted(FENCES))}. Not '{kind}'")
                continue
            try:
                out.append(getattr(self, "do_" + ("box" if kind in ("warning", "caution", "notice") else kind))(n, kind, head, lines))
            except Wrong as e:
                self.wrong.append(f"line {n}: {e}")
        flush()
        ids = {t[3] for t in toc}
        for n, kind, _, lines in self.parts:
            for x in lines:
                for to in re.findall(r"\]\(#([\w-]+)\)", x):
                    if to not in ids:
                        self.wrong.append(f"line {n}: it points to #{to}, that chapter isn't there")
        return "\n".join(out), toc

    def markdown(self, md):
        out, i = [], 0
        while i < len(md):
            n, s = md[i]
            if not s.strip():
                i += 1
                continue
            m = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)\s*$", s.strip())
            if m:
                data = self.picture(m.group(2), n)
                if data:
                    out.append(self.figure(f'<img alt="{esc(m.group(1))}" src="{data}">', self.inline(m.group(1), n)))
                i += 1
                continue
            if s.strip().startswith("|"):
                rows = []
                while i < len(md) and md[i][1].strip().startswith("|"):
                    rows.append(md[i])
                    i += 1
                rule = len(rows) > 1 and re.fullmatch(r"[|\s:-]+", rows[1][1].strip())
                head = [self.inline(c, rows[0][0]) for c in cells(rows[0][1])] if rule else None
                out.append(table(head, [[self.inline(c, k) for c in cells(r)] for k, r in rows[2 if rule else 0:]]))
                continue
            m = re.match(r"^(\d+)[.)]\s+|^[-*]\s+", s)
            if m:
                ordered, items = bool(m.group(1)), []
                while i < len(md):
                    k, x = md[i]
                    m2 = re.match(r"^(\d+)[.)]\s+(.*)$" if ordered else r"^([-*])\s+(.*)$", x)
                    if m2:
                        items.append([k, m2.group(2)])
                    elif x.startswith("  ") and x.strip() and items:
                        items[-1][1] += " " + x.strip()
                    else:
                        break
                    i += 1
                tag = "ol" if ordered else "ul"
                out.append(f"<{tag}>" + "".join(f"<li>{self.inline(x, k)}</li>" for k, x in items) + f"</{tag}>")
                continue
            para = []
            while i < len(md) and md[i][1].strip() and not re.match(r"^(\||!\[|[-*]\s|\d+[.)]\s)", md[i][1]):
                para.append(md[i][1].strip())
                i += 1
            out.append(f"<p>{self.inline(' '.join(para), n)}</p>")
        return out

    def figure(self, inner, caption="", extra="", cls=""):
        self.fig += 1
        cap = f"<figcaption><b>Figure {self.fig}</b>{' ' + caption if caption else ''}</figcaption>"
        return f'<figure class="{cls}">{inner}{extra}{cap}</figure>'

    @staticmethod
    def options(lines, *names):
        opts, rest = {}, []
        for x in lines:
            m = re.match(r"^(\w+):\s*(.*)$", x.strip())
            if m and m.group(1).lower() in names:
                opts[m.group(1).lower()] = m.group(2).strip()
            elif x.strip():
                rest.append(x.strip())
        return opts, rest

    def do_box(self, n, kind, head, lines):
        text = " ".join(x.strip() for x in lines if x.strip())
        return f'<aside class="{kind}"><b>{kind.capitalize()}</b><p>{self.inline(text, n)}</p></aside>'

    # ---------- screen ----------
    def draw_screen(self, head, calls=(), crop=None):
        m = re.match(r"^(.+?)\s+at\s+(.+)$", head)
        if not m:
            raise Wrong("write it as: screen <name> at <run>/<moment>")
        scr = next((s for k, s in self.screens.items() if k.lower() == m.group(1).strip().lower()), None)
        if scr is None:
            raise Wrong(f"no screen '{m.group(1)}'. Found: {', '.join(self.screens) or 'none'}")
        vals = self.moment(m.group(2))

        def get(t):
            if t.get("own"):
                return "" if t["k"] == "s" else 0
            v = vals[t["n"]]
            return v >> t["b"] & 1 if "b" in t else v
        self.get = get

        def item(name):
            keys = [i["n"] for i in scr["i"]]
            low = name.lower()
            found = [k for k in keys if k.lower() == low or k.lower() == "gen_" + low]
            if not found and low.startswith("["):
                found = [i["n"] for i in scr["i"] if norm(i.get("T") or "") == norm(name) and draw.shown(i, get)]
            if not found:
                raise Wrong(f"screen {scr['n']} has no item '{name}'")
            return found[0]
        if crop:
            c = crop.split()
            if len(c) != 4 or not all(re.fullmatch(r"\d+", x) for x in c):
                raise Wrong("part: takes left top width height, like  part: 0 0 640 400")
            crop = tuple(int(x) for x in c)
        try:
            return scr, draw.screen(scr, get, [(k, item(c)) for k, c in calls], crop)
        except KeyError as e:
            raise Wrong(f"item {e} can't be seen at that moment") from None

    def do_screen(self, n, kind, head, lines):
        opts, rows = self.options(lines, "caption", "part")
        calls = [cells(r) for r in rows]
        scr, (svg, seen) = self.draw_screen(head, [(k, c[0]) for k, c in enumerate(calls, 1)], opts.get("part"))
        self.used.add(scr["n"])
        self.on_screens = getattr(self, "on_screens", {})
        called = {c[0].lower().removeprefix("gen_") if hasattr(str, "removeprefix") else re.sub("^gen_", "", c[0].lower()) for c in calls}
        for name, (_, _, _, _, i, text) in seen.items():
            if i["e"] or i["y"] == "field" and not i["s"].get("readonly"):
                key = (scr["n"], i["n"])
                told = re.sub("^gen_", "", name) in called or text and f"[{norm(text)}]" in {f"[{norm(k)}]" for k in re.findall(r"\[([^\]]+)\]", "\n".join(x for p in self.parts for x in p[3]))}
                self.on_screens[key] = self.on_screens.get(key, False) or bool(told)
        legend = ""
        if calls:
            legend = "<ol class=\"calls\">" + "".join(f"<li><i>{k}</i><span>{self.inline(c[1] if len(c) > 1 else '', n)}</span></li>" for k, c in enumerate(calls, 1)) + "</ol>"
        return f'<div class="keep">{self.figure(svg, self.inline(opts.get("caption", ""), n), cls="shot")}{legend}</div>'

    # ---------- steps ----------
    def sequence(self, name):
        found = [m for m in self.seqs if m.block.name.lower() == name.lower()]
        if not found:
            raise Wrong(f"no sequence in a block '{name}'. Found: {', '.join(m.block.name for m in self.seqs) or 'none'}")
        return max(found, key=lambda m: len(m.transitions))

    def do_steps(self, n, kind, head, lines):
        m = self.sequence(head)
        opts, _ = self.options(lines, "caption", "watch")
        chain, side, moves, but, cur = [], [], [], {}, None
        for k, raw in enumerate(lines, n + 1):
            x = raw.strip()
            if not x or re.match(r"^(caption|watch):", x, re.I):
                continue
            a = re.match(r"^(any(?:\s+but\s+(-?\d+(?:\s*,\s*-?\d+)*))?\s*)?->\s*(-?\d+|back)\s*\|\s*(.+)$", x, re.I)
            s = re.match(r"^(side\s+)?(-?\d+)\s*\|\s*([^|]+?)\s*(?:\|\s*(.+))?$", x, re.I)
            if a:
                if not a.group(1) and cur is None:
                    raise Wrong(f"line {k}: '->' has to come after a step")
                to = None if a.group(3).lower() == "back" else int(a.group(3))
                if a.group(1):
                    but[to] = {int(v) for v in re.findall(r"-?\d+", a.group(2) or "")}
                moves.append((None if a.group(1) else cur["no"], to, a.group(4), k))
            elif s:
                cur = {"no": int(s.group(2)), "name": s.group(3), "text": s.group(4) or "", "line": k, "side": bool(s.group(1))}
                (side if s.group(1) else chain).append(cur)
            else:
                raise Wrong(f"line {k}: can't read '{x}'")
        rows = chain + side
        names = {r["no"]: r["name"] for r in rows}
        code = {(t.frm, t.to) for t in m.transitions if t.frm != t.to}
        states = set(m.handled) | set(m.targets)
        told = {(a, b) for a, b, _, _ in moves}
        for r in rows:
            if r["no"] not in states:
                self.wrong.append(f"line {r['line']}: {m.block.name} has no step {r['no']}")
        for s in sorted(states - set(names)):
            self.wrong.append(f"line {n}: step {m.label(s)} of {m.block.name} isn't in the manual")
        for a, b, _, k in moves:
            if b is None:
                if a not in m.back:
                    self.wrong.append(f"line {k}: step {a} of {m.block.name} doesn't go back to a remembered step")
            elif (a, b) not in code and (None, b) not in code and not (a is None and sum(t == b for _, t in code) > 1):
                self.wrong.append(f"line {k}: {m.block.name} never goes from {'any step' if a is None else a} to {b}")
        for a, b in sorted(code, key=str):
            if a in names or a is None:
                if (a, b) not in told and (None, b) not in told and not (a is None and any(t == b for _, t in told)):
                    line = next((t.line for t in m.transitions if (t.frm, t.to) == (a, b)), 0)
                    self.wrong.append(f"line {n}: {m.block.name} also goes from {'any step' if a is None else m.label(a)} to {m.label(b)} (line {line} of the block), the manual doesn't say so")
        for to, told_but in but.items():        # "from any step" that isn't true for some steps
            conds = [t.cond for t in m.transitions if t.frm is None and t.to == to and "any other number" not in t.cond]
            free = {v for v in states if v != to and conds and all(re.search(rf"<> #?({re.escape(m.names.get(v, 'x'))}|{v})\b", c) for c in conds)}
            if free != told_but:
                self.wrong.append(f"line {n}: {m.block.name} goes to {to} from any step" + (" but " + ", ".join(m.label(v) for v in sorted(free)) if free else "") + f". Write it as: any{' but ' + ', '.join(map(str, sorted(free))) if free else ''} -> {to}")
        for a in m.back:
            if (a, None) not in told:
                self.wrong.append(f"line {n}: step {m.label(a)} of {m.block.name} goes back to the step it came from, the manual doesn't say so")
        self.good.append(f"{m.block.name}: all {len(states)} steps and {len(code) + len(m.back)} ways between them compared with the code")
        if opts.get("watch"):
            seen = {tuple(m) for w in self.runs.values() for m in w["moves"].get(opts["watch"], ())}
            never = [f"{a} to {b}" for a, b in sorted(code, key=str) if a is not None and (a, b) not in seen]
            if never:
                self.gaps.append(f"{m.block.name}: no run goes from " + ", ".join(never))
        under = {r["no"] for r in side}
        ways_ = {(a, b) for a, b, _, _ in moves if a is not None} | {(r["no"], b) for a, b, _, _ in moves if a is None and b in under for r in chain if r["no"] not in but.get(b, ())}
        svg = draw.steps([(r["no"], r["name"]) for r in chain], [(r["no"], r["name"]) for r in side], ways_)

        def ways(no):
            out = []
            for a, b, text, k in moves:
                if a == no:
                    to = "Back to the step it was in" if b is None else f"<b>{b}</b> {esc(names.get(b, '?'))}"
                    out.append(f'<p class="way"><span>{to}</span>{self.inline(text, k)}</p>')
            return "".join(out)

        def row(r, cls=""):
            return f'<tr class="{cls}"><td class="no"><i>{r["no"]}</i></td><td><b>{esc(r["name"])}</b><p>{self.inline(r["text"], r["line"])}</p></td><td>{ways(r["no"])}</td></tr>'
        every = [(b, t, k) for a, b, t, k in moves if a is None]
        body = "".join(row(r, "last" if r is chain[-1] else "") for r in chain)
        body += "".join(f'<tr class="any"><td class="no"></td><td><b>From any step{" but " + ", ".join(esc(names.get(v, v)) for v in sorted(but[b])) if but.get(b) else ""}</b></td><td><p class="way"><span><b>{b}</b> {esc(names.get(b, "?"))}</span>{self.inline(t, k)}</p></td></tr>' for b, t, k in every)
        body += "".join(row(r, "side") for r in side)
        return self.figure(svg, self.inline(opts.get("caption", ""), n)) + \
            f'<table class="seq"><thead><tr><th>Step</th><th>What happens</th><th>Goes on to</th></tr></thead><tbody>{body}</tbody></table>'

    # ---------- trend ----------
    def do_trend(self, n, kind, head, lines):
        opts, rows = self.options(lines, "caption", "from", "to")
        if head not in self.runs:
            raise Wrong(f"there's no run '{head}'")
        w = self.runs[head]
        at = lambda k, d: w["moments"][opts[k]][0] if opts.get(k) in w["moments"] else d  # noqa: E731
        for k in ("from", "to"):
            if opts.get(k) and opts[k] not in w["moments"]:
                raise Wrong(f"run '{head}' has no moment '{opts[k]}'")
        a, b = at("from", 0), at("to", w["end"])
        lanes = []
        for x in rows:
            c = cells(x)
            if len(c) < 2 or not w["curves"].get(c[1]):
                raise Wrong(f"can't read '{x}', write it as: name | tag")
            pts = w["curves"][c[1]]
            before = [p for p in pts if p[0] <= a]
            pts = [(0, before[-1][1])] * bool(before) + [(t - a, v) for t, v in pts if a < t <= b]
            name, _, unit = c[0].partition(",")
            ln = {"name": name.strip(), "unit": unit.strip(), "points": pts}
            if len(c) > 2:
                ln.update(kind="state", names=self.names.get(c[2].lower(), {}), quiet=(self.sequence(c[2]).initial,))
            else:
                ln["kind"] = "bit" if isinstance(pts[0][1], bool) else "value"
            lanes.append(ln)
        return self.figure(draw.trend(lanes, b - a), self.inline(opts.get("caption", ""), n))

    # ---------- alarms, settings, IO ----------
    def do_alarms(self, n, kind, head, lines):
        rows, backed = [], 0
        for k, x in enumerate(lines, n + 1):
            if not x.strip():
                continue
            c = cells(x) + [""] * 5
            m = re.match(r'^"(.+)"$', c[0])
            run = re.sub(r"^run:\s*", "", c[4])
            if m:
                parts = [norm(p) for p in re.split(r"[:*]", m.group(1)) if norm(p)]
                if not all(any(p in t for t in self.labels) for p in parts):
                    self.wrong.append(f"line {k}: the program has no text '{m.group(1)}'")
                elif run in self.runs and self.runs[run]["error"] is None and self.runs[run]["texts"]:
                    rx = re.compile(".*".join(re.escape(p) for p in m.group(1).split("*")))
                    if not any(rx.fullmatch(t.strip()) for t in self.runs[run]["texts"]):
                        self.wrong.append(f"line {k}: '{m.group(1)}' never came up in run '{run}'")
            if run:
                if run not in self.runs:
                    self.wrong.append(f"line {k}: there's no run '{run}'")
                backed += run in self.runs and self.runs[run]["error"] is None
            else:
                self.gaps.append(f"line {k}: nothing was run to check this row: {c[0]}")
            rows.append([f'<b class="txt">{esc(m.group(1)).replace("*", "<i>n</i>")}</b>' if m else f"<b>{self.inline(c[0], k)}</b>"] + [self.inline(v, k) for v in c[1:4]])
        self.rows = tuple(x + y for x, y in zip(getattr(self, "rows", (0, 0)), (backed, len(rows))))
        return table(["What you see", "What it means", "What the machine does", "What to do"], rows, "alarms")

    def limits(self, path):
        """Writes far too much and far too little into it and looks what the program leaves there."""
        u, plant = self.fresh()
        slot = u.sim.slot(u.frame(), self.ref(path))
        was, t = slot.get(), slot.type.name.upper()
        lo, hi = sim.INT_RANGE.get(t, (-1e6, 1e6))
        got = []
        for v in (lo, hi):
            slot.set(sim.coerce(float(v), slot.type) if t in ("REAL", "LREAL") else v)
            for _ in range(3):
                if plant:
                    plant.step(100)
                u.scan(100)
            got.append(slot.get())
        slot.set(was)
        u.scan(100)
        return got[0] if got[0] != lo else None, got[1] if got[1] != hi else None, was, t

    def do_settings(self, n, kind, head, lines):
        rows = []
        for k, x in enumerate(lines, n + 1):
            if not x.strip():
                continue
            c = cells(x) + [""] * 5
            try:
                lo, hi, was, t = self.limits(c[1])
            except (sim.SimError, Wrong) as e:
                self.wrong.append(f"line {k}: {e}")
                continue
            say = lambda v: span(v) if "TIME" in t else draw.say(v)  # noqa: E731
            rng = c[4]
            if not rng:
                if lo is None or hi is None:
                    self.gaps.append(f"line {k}: the program doesn't limit {c[1]}, so the manual can't give its range. Add it as a 5th column if something else limits it")
                rng = " to ".join(say(v) for v in (lo, hi) if v is not None) if lo is not None and hi is not None else f"up to {say(hi)}" if hi is not None else f"from {say(lo)}" if lo is not None else "no limit"
            rows.append([f"<b>{self.inline(c[0], k)}</b>", self.inline(c[3], k), esc(f"{rng} {c[2]}".strip()), esc(f"{say(was)} {c[2]}".strip())])
        self.good.append(f"{len(rows)} settings: limits tried out in the simulator")
        return table(["Setting", "What it does", "Range", "At delivery"], rows, "settings")

    def do_io(self, n, kind, head, lines):
        area = {"inputs": "IE", "outputs": "QA"}.get(head.lower())
        if not area:
            raise Wrong("write it as: io inputs  or  io outputs")
        tags = sorted((t for t in self.plc.tags.values() if t.area in area and t.area), key=lambda t: self.spot(t))
        rows, done = [], set()
        for k, x in enumerate(lines, n + 1):
            if not x.strip():
                continue
            c = cells(x) + [""]
            rx = re.compile("".join(r"\d" if ch == "#" else re.escape(ch) for ch in c[0]), re.I)
            hit = [t for t in tags if rx.fullmatch(t.name)]
            if not hit:
                self.wrong.append(f"line {k}: there's no {head[:-1].lower()} {c[0]}")
                continue
            done |= {t.name for t in hit}
            rows.append((self.spot(hit[0]), hit, self.inline(c[1], k)))
        for t in tags:
            if t.name not in done:
                self.gaps.append(f"line {n}: {t.name} ({t.address}) isn't described")
                rows.append((self.spot(t), [t], esc(getattr(t, "comment", "") or "")))
        rows.sort(key=lambda r: r[0])
        code = lambda t: f"<code>{esc(t)}</code>"  # noqa: E731
        return table(["Address", "Signal", "What it is"], [[" to ".join(esc(t.address.lstrip("%")) for t in ([h[0], h[-1]] if len(h) > 1 else h)),
                                                          " to ".join(code(t.name) for t in ([h[0], h[-1]] if len(h) > 1 else h)) + (f" <small>({len(h)})</small>" if len(h) > 1 else ""), text] for _, h, text in rows], "io")

    @staticmethod
    def spot(t):
        m = re.match(r"%?[A-Z]+(\d+)(?:\.(\d))?", t.address.upper())
        analog = t.address.upper().lstrip("%")[1:2] in "WD"
        return (analog, int(m.group(1)), int(m.group(2) or 0)) if m else (2, 0, 0)

    # ---------- the whole thing ----------
    def html(self):
        self.play()
        body, toc = self.body()
        self.last_look()
        meta = self.meta
        try:
            accent, on = draw.color(meta["color"])
        except ValueError as e:
            self.wrong.append(str(e))
            accent, on = "#005387", "#ffffff"
        paper = PAPER.get(meta["paper"].lower())
        if paper is None:
            self.wrong.append("paper: has to be letter or A4")
            paper = PAPER["letter"]
        cover = ""
        if meta.get("cover"):
            if re.search(r"\.(png|jpe?g|webp|svg)$", meta["cover"], re.I):
                data = self.picture(meta["cover"], 1)
                cover = f'<img alt="" src="{data}">' if data else ""
            else:
                try:
                    cover = self.draw_screen(meta["cover"])[1][0]
                except Wrong as e:
                    self.wrong.append(f"cover: {e}")
        logo = self.picture(meta["logo"], 1) if meta.get("logo") else None
        facts = [(k, meta[v]) for k, v in (("For", "for"), ("Made by", "by"), ("Contact", "contact"), ("Revision", "revision"), ("Date", "date")) if meta.get(v) and (v != "by" or logo)]
        fonts = "".join(f"@font-face{{font-family:'{n}';font-weight:{w};font-style:{s};src:url(data:font/woff2;base64,{base64.b64encode(read_bytes('fonts/' + f + '.woff2')).decode()}) format('woff2')}}" for n, w, s, f in FONTS)
        parts = {
            "TITLE": esc(meta["title"]), "SUBTITLE": esc(meta["subtitle"]), "FONTS": fonts, "CSS": read_part("manual.css"), "JS": read_part("manual.js"),
            "VARS": f":root{{--accent:{accent};--on-accent:{on};--pw:{paper[0]};--ph:{paper[1]}}}@page{{size:{paper[0]} {paper[1]};margin:0}}",
            "LOGO": f'<img class="logo" alt="{esc(meta.get("by", ""))}" src="{logo}">' if logo else f'<p class="by">{esc(meta.get("by", ""))}</p>' if meta.get("by") else "",
            "COVER": cover, "FACTS": "".join(f"<div><dt>{k}</dt><dd>{esc(v)}</dd></div>" for k, v in facts),
            "TOC": "".join(f'<li class="l{lv}"><a href="#{i}"><span>{no}</span><span>{esc(re.sub(r"[*`]", "", t))}</span><b data-page="{i}"></b></a></li>' for lv, no, t, i in toc),
            "RUN": esc(", ".join(x for x in (meta["title"], f"revision {meta['revision']}" if meta.get("revision") else "") if x)), "BODY": body, "DISCLAIMER": esc(DISCLAIMER)}
        page = read_part("manual.html")
        return re.sub(r"\{\{([A-Z]+)\}\}", lambda m: parts[m.group(1)], page)

    def last_look(self):
        """What the program has and the manual doesn't talk about."""
        if hasattr(self, "rows"):
            self.good.append("{} of {} alarms and faults really came up in a run".format(*self.rows))
        for (scr, name), told in getattr(self, "on_screens", {}).items():
            if not told:
                self.gaps.append(f"screen {scr}: {re.sub('^Gen_', '', name)} can be pressed or changed, the manual doesn't explain it")
        for s in self.screens:
            if s not in self.used:
                self.gaps.append(f"screen {s} isn't in the manual")
        for m in self.seqs:
            if m.block.name.lower() not in self.names:
                self.gaps.append(f"the sequence in {m.block.name} isn't in the manual")
        quiet = [t for t in self.texts if norm(t) not in self.plain]
        if quiet:
            self.gaps.append(f"{len(quiet)} text{'s' if len(quiet) > 1 else ''} of the program not mentioned: " + "; ".join(quiet[:25]) + ("; ..." if len(quiet) > 25 else ""))

    def report(self):
        out = [f"Checked against {self.prj.name}, {self.plc.name}, with tiaplc {__version__}"]
        out += ["", "OK"] + ["  " + x for x in self.good] if self.good else []
        if self.wrong:
            out += ["", "DOESN'T MATCH THE PROGRAM, fix these"] + ["  " + x for x in self.wrong]
        if self.gaps:
            out += ["", "NOT COVERED, add it or tell the engineer why not"] + ["  " + x for x in dict.fromkeys(self.gaps)]
        return "\n".join(out) + "\n"


def read_bytes(name):
    import pkgutil
    return pkgutil.get_data(__package__, name)


def table(head, rows, cls=""):
    wide_ = max((len(r) for r in rows), default=0)
    return f'<table class="{cls}">' + ("<thead><tr>" + "".join(f"<th>{c}</th>" for c in head) + "</tr></thead>" if head else "") + "<tbody>" + \
        "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r + [""] * (wide_ - len(r))) + "</tr>" for r in rows) + "</tbody></table>"


# ---------- the first draft ----------
def draft(prj):
    """A manual.md with everything the program knows, and ??? where somebody has to write."""
    m = Manual(prj, "")
    out = ["---", f"title: {prj.name}", "subtitle: Operating manual", "revision: 1.0", "date: ???", "for: ???", "by: ???", "color: #005387", "---", "",
           "## What the machine does", "", "???", "", "## Operating", ""]
    out += ["```run normal: one whole cycle", "moment ready", "???", "```", ""]
    for s in m.screens.values():
        out += [f"```screen {s['n']} at normal/ready", "caption: ???"]
        for i in s["i"]:
            if i["e"] or i["y"] == "field" and not i["s"].get("readonly"):
                out.append(f"{re.sub('^Gen_', '', i['n'])} | ???" + (f" ({i['T']})" if i.get("T") else ""))
        out += ["```", ""]
    if m.seqs:
        out += ["## How it runs", ""]
    for q in m.seqs:
        start = q.initial if q.initial in q.handled else min(q.handled)
        every = [t.to for t in q.transitions if t.frm is None]
        last = {s for s in every if s != start and s == max(q.handled)}
        out += [f"### {q.block.title or q.block.name}", "", f"```steps {q.block.name}", "caption: ???"]
        for s in sorted(set(q.handled) | set(q.targets), key=lambda v: (v != start, v in last, v)):
            out.append(f"{'side ' if s in last else ''}{s} | {q.names.get(s, '???')} | ???")
            seen = set()
            for t in q.transitions:
                if t.frm == s and t.to not in seen and t.to != s:
                    seen.add(t.to)
                    out.append(f"-> {t.to} | ??? code: {t.cond}")
            if s in q.back:
                out.append("-> back | ???")
        for to in dict.fromkeys(every):
            out.append(f"any -> {to} | ??? code: " + " / ".join(t.cond for t in q.transitions if t.frm is None and t.to == to))
        out += ["```", ""]
    out += ["## When it stops", "", "```alarms"] + [f'"{t}" | ??? | ??? | ??? | run: ???' for t in m.texts if " " in t.strip()] + ["```", "", "## Settings", "", "```settings"]
    for s in m.screens.values():
        for i in s["i"]:
            t = next((d["t"] for d in i["d"] if d["p"] == "processvalue"), None)
            if t and not i["s"].get("readonly") and t["k"] in "irlt":
                out.append(f"??? | {t['n']} | ??? | ???")
    out += ["```", "", "## For the technician", ""]
    for head, area in (("inputs", "IE"), ("outputs", "QA")):
        groups = {}
        for t in sorted((t for t in m.plc.tags.values() if t.area and t.area in area), key=m.spot):
            groups.setdefault(re.sub(r"\d", "#", t.name), []).append(t)
        out += [f"```io {head}"] + [f"{k if len(v) > 1 else v[0].name} | {getattr(v[0], 'comment', '') or '???'}" for k, v in groups.items()] + ["```", ""]
    return "\n".join(out)


# ---------- PDF ----------
def browser():
    names = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "msedge", "microsoft-edge"]
    places = [os.path.join(os.environ.get(v, ""), p) for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA") if os.environ.get(v)
              for p in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe")]
    places += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    root = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or os.path.expanduser("~/.cache/ms-playwright")
    if os.path.isdir(root):
        places += [os.path.join(root, d, s, x) for d in sorted(os.listdir(root), reverse=True) for s in ("chrome-linux", "chrome-linux64", "chrome-headless-shell-linux64") for x in ("chrome", "chrome-headless-shell")]
    return os.environ.get("TIAPLC_BROWSER") or next((shutil.which(n) for n in names if shutil.which(n)), None) or next((p for p in places if os.path.isfile(p)), None)


def pdf(page, out):
    """Prints it with the browser that's there. False when there's none."""
    exe = browser()
    if not exe:
        return False
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) if sys.version_info >= (3, 10) else tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "manual.html")
        with open(src, "w", encoding="utf-8") as f:
            f.write(page)
        made = os.path.join(d, "manual.pdf")
        args = [exe, "--headless", "--disable-gpu", f"--user-data-dir={os.path.join(d, 'profile')}", "--no-first-run", "--no-pdf-header-footer", "--generate-pdf-document-outline",
                "--virtual-time-budget=20000", f"--print-to-pdf={made}"] + (["--no-sandbox"] if hasattr(os, "geteuid") and os.geteuid() == 0 else []) + ["file:///" + src.replace("\\", "/").lstrip("/")]
        try:
            r = subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=180)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ValueError(f"The browser couldn't print it: {e}") from None
        if not os.path.exists(made):
            raise ValueError(f"The browser couldn't print it: {r.stderr.decode(errors='replace')[-300:]}")
        shutil.copyfile(made, out)
    return True
