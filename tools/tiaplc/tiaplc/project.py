"""Loads an TiaExport zip or folder, an SDBuild job file or folder, or single .scl/.s7dcl files."""
import io
import os
import posixpath
import re
import zipfile

from .ast import Block, Lit, Ref, walk_expr, walk_stmts
from .parser import Parser

TEXT_LIMIT = 40_000_000


class Tag:
    __slots__ = ("table", "name", "type", "address")

    def __init__(self, table, name, type_, address):
        self.table, self.name, self.type, self.address = table, name, type_, address

    @property
    def area(self):
        m = re.match(r"%?([A-Za-z])", self.address)
        return m.group(1).upper() if m else ""


class Hmi:
    def __init__(self, name):
        self.name = name
        self.connections = []        # dicts
        self.tags = {}               # lower name -> dict (Name, PlcTag, Connection, ...)
        self.screens = {}            # name -> {"props": {...}, "items": [...]}


class Plc:
    def __init__(self, name):
        self.name = name
        self.blocks = {}             # lower name -> Block
        self.types = {}              # lower name -> Block (UDT)
        self.tags = {}               # lower name -> Tag
        self.constants = {}          # lower name -> value expression (user constants, constants.txt)
        self.duplicates = []         # names declared twice
        self.missing_tags_file = True

    def block(self, name):
        return self.blocks.get(name.lower())

    def ordered(self, *kinds):
        order = {"OB": 0, "FB": 1, "FC": 2, "DB": 3, "IDB": 4}
        out = [b for b in self.blocks.values() if not kinds or b.kind in kinds]
        return sorted(out, key=lambda b: (order.get(b.kind, 9), b.name.lower()))


class Project:
    def __init__(self, name="project"):
        self.name = name
        self.info = {}
        self.plcs = {}
        self.hmis = {}
        self.hardware = []           # rows
        self.log = []
        self.file_errors = []        # (path, line, message)
        self.bom_missing = []
        self.extra = {}              # other text files TiaExport writes (security.txt, channels.txt...)
        self.sources = {}            # relative path -> text, as read

    def failed_exports(self):
        return [ln.strip() for ln in self.log if re.match(r"\s*(FAIL|SKIP)\b", ln)]


def read_files(path):
    """path -> {relative path: text}. Accepts a zip, a folder, a one-file job, or a source file."""
    files, no_bom = {}, []

    def add(rel, data):
        rel = rel.replace("\\", "/")
        if not rel.lower().endswith((".txt", ".s7dcl", ".s7res", ".scl", ".udt", ".db")):
            return
        if rel.lower().endswith((".s7dcl", ".s7res")) and not data.startswith(b"\xef\xbb\xbf"):
            no_bom.append(rel)
        try:
            files[rel] = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            files[rel] = data.decode("cp1252", "replace")

    if os.path.isdir(path):
        for root, dirs, names in os.walk(path):
            dirs.sort()
            for n in sorted(names):
                full = os.path.join(root, n)
                if os.path.getsize(full) < TEXT_LIMIT:
                    with open(full, "rb") as f:
                        add(os.path.relpath(full, path), f.read())
    elif zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            for info in sorted(z.infolist(), key=lambda x: x.filename):
                if not info.is_dir() and info.file_size < TEXT_LIMIT:
                    add(info.filename, z.read(info))
    else:
        with open(path, "rb") as f:
            data = f.read()
        text = data.decode("utf-8-sig", "replace")
        if re.search(r"^@@@ ", text, re.M):
            files.update(unpack_job(text))
        else:
            add(os.path.basename(path) if path.lower().endswith((".scl", ".s7dcl")) else os.path.basename(path) + ".scl", data)
    # a zip or folder often holds everything inside one folder
    tops = {f.split("/")[0] for f in files}
    if len(tops) == 1 and all("/" in f for f in files) and any(f.count("/") >= 1 and f.split("/")[1].lower() == "hardware.txt" for f in files):
        cut = len(next(iter(tops))) + 1
        files = {k[cut:]: v for k, v in files.items()}
        no_bom = [k[cut:] for k in no_bom]
    return files, no_bom


def unpack_job(text):
    files, name, buf = {}, None, []
    for line in io.StringIO(text):
        if line.startswith("@@@ "):
            if name:
                files[name] = "".join(buf)
            name, buf = line[4:].strip().replace("\\", "/"), []
        elif name:
            buf.append(line)
    if name:
        files[name] = "".join(buf)
    return files


def props(line):
    out = {}
    for part in line.split(" | "):
        k, sep, v = part.partition("=")
        if sep:
            out[k.strip()] = v.strip()
    return out


def load(path, *more):
    """path is a zip, folder, job or source file. Files in 'more' are laid on top, a later one wins."""
    files, no_bom = read_files(path)
    base = re.sub(r"\.(zip|txt|scl|s7dcl)$", "", os.path.basename(os.path.normpath(path)), flags=re.I)
    for p in more:
        extra, bom = read_files(p)
        for rel, text in extra.items():
            if rel.lower().endswith(".txt.scl"):                    # a loose .txt: screens or machine file
                rel = rel[:-4]
            files[rel] = text
        no_bom += bom
    return load_files(files, base, no_bom)


def load_files(files, base="project", no_bom=()):
    prj = Project(base)
    prj.sources = files
    prj.bom_missing = list(no_bom)
    for k, v in props(" | ".join(ln.replace(": ", "=", 1) for ln in files.get("project_info.txt", "").splitlines())).items():
        prj.info[k] = v
    prj.name = prj.info.get("Project", prj.name)
    prj.log = files.get("export_log.txt", "").splitlines()
    for line in files.get("hardware.txt", "").splitlines():
        cells = [c.strip() for c in line.split("|")]
        if len(cells) >= 3 and not line.startswith("#"):
            prj.hardware.append(cells)
    for rel in sorted(files):
        parts = rel.split("/")
        ext = posixpath.splitext(rel)[1].lower()
        top = parts[0] if len(parts) > 1 else ""
        if top.startswith("HMI_"):
            load_hmi(prj, top, parts, files[rel])
        elif ext in (".s7dcl", ".scl", ".udt", ".db"):
            load_source(prj, rel, files, top or "PLC")
        elif len(parts) == 2 and parts[1].lower() == "tags.txt":
            load_tags(prj, top, files[rel])
        elif len(parts) == 2 and parts[1].lower() == "constants.txt":
            load_constants(prj, top, files[rel])
        elif rel not in ("hardware.txt", "export_log.txt", "project_info.txt") and ext == ".txt":
            prj.extra[rel] = files[rel]
    for plc in prj.plcs.values():
        for b in list(plc.blocks.values()):
            # DATA_BLOCK x : Name is an instance DB, or a DB made from a UDT
            if b.kind == "IDB" and b.instance_of.lower() in plc.types and not plc.block(b.instance_of):
                b.kind = "DB"
                b.members = plc.types[b.instance_of.lower()].members + b.members
            resolve(plc, b)
    return prj


def plc_of(prj, name):
    if name not in prj.plcs:
        prj.plcs[name] = Plc(name)
    return prj.plcs[name]


def load_tags(prj, plc_name, text):
    plc = plc_of(prj, plc_name)
    plc.missing_tags_file = False
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        c = [x.strip() for x in line.split("|")]
        if len(c) >= 4:
            plc.tags[c[1].lower()] = Tag(*c[:4])


def load_constants(prj, plc_name, text):
    """PLC user constants: Table | Name | DataType | Value"""
    plc = plc_of(prj, plc_name)
    for line in text.splitlines():
        c = [x.strip() for x in line.split("|")]
        if len(c) >= 4 and not line.startswith("#"):
            v = Parser(c[3]).expr()
            plc.constants[c[1].lower()] = v


def load_source(prj, rel, files, plc_name):
    plc = plc_of(prj, plc_name)
    text = files[rel]
    texts = res_texts(files.get(posixpath.splitext(rel)[0] + ".s7res", ""))
    try:
        blocks = Parser(text).parse_file()
    except RecursionError:
        prj.file_errors.append((rel, 1, "code is nested too deep to read"))
        return
    if not blocks:
        prj.file_errors.append((rel, 1, "no block or type found in this file"))
    for b in blocks:
        b.path = rel
        a = b.attrs
        b.title = texts.get(a.get("s7_blocktitle", ""), b.title)
        b.comment = texts.get(a.get("s7_blockcomment", ""), b.comment)
        for n in b.networks:
            n.title = texts.get(n.title, "" if n.title.startswith("MLC_") else n.title)
            n.comment = texts.get(n.comment, "" if n.comment.startswith("MLC_") else n.comment)
        for m in all_members(b):
            m.comment = texts.get(m.attrs.get("s7_mlc", ""), m.comment)
        home = plc.types if b.kind == "UDT" else plc.blocks
        # the same name in two software units is allowed
        if b.name.lower() in home and "/Unit_" not in rel + home[b.name.lower()].path:
            plc.duplicates.append((b.name, home[b.name.lower()].path, rel))
        home[b.name.lower()] = b


OTHER_OBS = re.compile(r"diag|error|fail|pull|plug|hardware|time[ _]?of[ _]?day|time[ _]?delay|synchron|status|update|profile|servo|interpolat|^mc|transition", re.I)
OTHER_OB_NAMES = {"diagnostic error interrupt", "pull or plug of modules", "rack or station failure", "programming error", "io access error",
                  "i/o access error", "time error interrupt", "hardware interrupt", "time delay interrupt", "time of day", "status", "update", "profile",
                  "mc-interpolator", "mc-servo", "mc-preservo", "mc-postservo", "mc-preinterpolator", "mc-lookahead", "mc-transformation"}


def ob_role(b):
    """'startup', 'cyclic', or 'other' for OBs the CPU only calls on an event (diagnostics, errors, hardware interrupts)."""
    kind = b.attrs.get("s7_obtype", "")
    if "startup" in b.name.lower() or "startup" in kind.lower():
        return "startup"
    if OTHER_OBS.search(kind) or re.sub(r"_\d+$", "", b.name.lower()) in OTHER_OB_NAMES:
        return "other"
    return "cyclic"


def all_members(b):
    def deep(ms):
        for m in ms:
            yield m
            t = m.type
            while t.kind == "array":
                t = t.elem
            if t.kind == "struct":
                yield from deep(t.members)
    yield from deep(b.members)
    for ms in b.sections.values():
        yield from deep(ms)


def res_texts(text):
    """The few YAML shapes .s7res uses. First language of each entry wins."""
    out, cur, block, indent = {}, None, None, 0
    for line in text.splitlines():
        m = re.match(r"\s*-\s*id:\s*(\S+)", line)
        if m:
            cur, block = m.group(1).strip("'\""), None
            continue
        if cur is None:
            continue
        m = re.match(r"(\s+)([a-z]{2,3}-[A-Za-z]+):\s?(.*)$", line)
        if m and (block is None or len(m.group(1)) <= indent):
            block = None
            if cur in out:
                continue
            v = m.group(3).strip()
            if v in ("|", "|-", ">", ">-", "|+"):
                block, indent, out[cur] = cur, len(m.group(1)), ""
            elif v[:1] == "'" and v[-1:] == "'" and len(v) > 1:
                out[cur] = v[1:-1].replace("''", "'")
            elif v[:1] == '"' and v[-1:] == '"' and len(v) > 1:
                out[cur] = v[1:-1].replace('\\"', '"')
            else:
                out[cur] = v
        elif block:
            out[block] = (out[block] + "\n" + line.strip()).strip()
    return out


def load_hmi(prj, top, parts, text):
    hmi = prj.hmis.setdefault(top, Hmi(top[4:]))
    leaf = "/".join(parts[1:]).lower()
    if leaf == "connections.txt":
        hmi.connections = [props(ln) for ln in text.splitlines() if ln.strip()]
    elif leaf == "tags.txt":
        for ln in text.splitlines():
            p = props(ln)
            if p.get("Name"):
                hmi.tags[p["Name"].lower()] = p
    elif leaf.startswith("screens/"):
        screen = {"props": {}, "items": []}
        for ln in text.splitlines():
            s = ln.strip()
            if s.startswith("SCREEN "):
                screen["props"] = props(s[7:])
            elif s.startswith("ITEM "):
                m = re.match(r'ITEM (\S+) "([^"]*)" ?(.*)$', s)
                if not m:
                    continue
                item = {"type": m.group(1), "name": m.group(2), "props": {}, "dyn": [], "events": [], "iface": []}
                rest = m.group(3)
                t = re.search(r'Text="(.*)"\s*$', rest)
                if t:
                    item["text"] = t.group(1)
                    rest = rest[:t.start()]
                item["props"] = dict(re.findall(r"(\w+)=(\S+)", rest))
                screen["items"].append(item)
            elif screen["items"]:
                key, _, rest = s.partition(": ")
                if key in ("dyn", "event", "iface", "look"):
                    screen["items"][-1].setdefault({"event": "events"}.get(key, key), []).append(rest)
        hmi.screens[screen["props"].get("Name") or posixpath.splitext(parts[-1])[0]] = screen


def resolve(plc, b: Block):
    """Names written without # or quotes: local if declared in the block, else global."""
    names = {m.name.lower() for _, m in b.locals()}

    def fix(e):
        for r in walk_expr(e):
            if isinstance(r, Ref):
                if r.scope == "?":
                    r.scope = "L" if r.name.lower() in names else "G"
            elif hasattr(r, "target") and isinstance(r.target, Ref):
                fix(r.target)
            elif hasattr(r, "target") and isinstance(r.target, str) and r.target.lower() in names:
                r.target = Ref("L", r.target, [], r.line)
            elif hasattr(r, "target") and isinstance(r.target, str) and r.target.lower() in plc.blocks:
                r.target = Ref("G", r.target, [], r.line)

    for net in b.networks:
        for s, _ in walk_stmts(net.stmts):
            for e in stmt_exprs(s):
                fix(e)
    for ref, v in b.inits:
        if isinstance(v, Lit):
            continue
        fix(v)


def stmt_exprs(s):
    """The expressions held directly by one statement (not the ones in nested statements)."""
    n = type(s).__name__
    if n == "Assign":
        return [s.target, s.value]
    if n == "CallS":
        return [s.call, s.en]
    if n == "If":
        return [c for c, _ in s.branches]
    if n == "Case":
        out = [s.sel]
        for labels, _ in s.branches:
            for lb in labels:
                out += list(lb) if isinstance(lb, tuple) else [lb]
        return out
    if n == "For":
        return [s.var, s.start, s.stop, s.step]
    if n in ("While", "Repeat"):
        return [s.cond]
    if n == "Jump":
        return [s.cond]
    if n == "Raw":
        return list(s.refs)
    return []
