"""Tree that both SCL and ladder/FBD are turned into. One tree = one set of checks, one simulator."""
from dataclasses import dataclass, field
from typing import Any, List, Optional, Tuple


# ---------- expressions ----------
@dataclass
class Lit:
    value: Any
    type: str            # Bool, Int, Real, Time, String, Date, Other
    text: str = ""
    line: int = 0


@dataclass
class Ref:
    scope: str           # L local, G global, A absolute address, W ladder wire, ? not resolved yet
    name: str
    parts: List[Tuple[str, Any]] = field(default_factory=list)   # ('m', name) ('i', [expr]) ('x', '%X0')
    line: int = 0


@dataclass
class Un:
    op: str
    a: Any
    line: int = 0


@dataclass
class Bin:
    op: str
    a: Any
    b: Any
    line: int = 0


@dataclass
class Arg:
    name: Optional[str]
    op: str              # ':=' in or in/out, '=>' out, '' positional
    value: Any           # expression or None when left empty


@dataclass
class Call:
    target: Any          # Ref for a block/instance, str for a built-in function
    args: List[Arg]
    method: Optional[str] = None      # TON, TOF, ... in  #t.TON( ... )
    line: int = 0


# ---------- statements ----------
@dataclass
class Assign:
    target: Ref
    value: Any
    kind: str = "="      # '=', 'coil', 'set', 'reset', 'move', 'wire'
    line: int = 0


@dataclass
class CallS:
    call: Call
    line: int = 0
    en: Any = None       # ladder: power flow into the box


@dataclass
class If:
    branches: List[Tuple[Any, List[Any]]]
    orelse: Optional[List[Any]] = None
    line: int = 0
    ladder: bool = False


@dataclass
class Case:
    sel: Any
    branches: List[Tuple[List[Any], List[Any]]]     # labels: expr or (lo, hi)
    orelse: Optional[List[Any]] = None
    line: int = 0


@dataclass
class For:
    var: Ref
    start: Any
    stop: Any
    step: Any
    body: List[Any]
    line: int = 0


@dataclass
class While:
    cond: Any
    body: List[Any]
    line: int = 0


@dataclass
class Repeat:
    cond: Any
    body: List[Any]
    line: int = 0


@dataclass
class Region:
    name: str
    body: List[Any]
    line: int = 0


@dataclass
class Jump:
    kind: str            # EXIT CONTINUE RETURN GOTO LABEL
    label: str = ""
    cond: Any = None
    line: int = 0


@dataclass
class Raw:
    """Code the parser didn't understand. Its operands are kept, so cross references stay complete."""
    text: str
    refs: List[Ref]
    line: int = 0


# ---------- declarations ----------
@dataclass
class Type:
    kind: str            # simple, array, struct, named
    name: str = ""       # Bool, Int, ... or the UDT/FB name
    dims: List[Tuple[Any, Any]] = field(default_factory=list)     # (None, None) for Array[*]
    elem: Optional["Type"] = None
    members: List["Member"] = field(default_factory=list)
    length: Any = None


@dataclass
class Member:
    name: str
    type: Type
    init: Any = None
    comment: str = ""
    attrs: dict = field(default_factory=dict)
    line: int = 0
    retain: bool = False


@dataclass
class Network:
    no: int
    lang: str
    title: str = ""
    comment: str = ""
    stmts: List[Any] = field(default_factory=list)
    errors: List[Tuple[int, str]] = field(default_factory=list)
    line: int = 0
    labels: List[str] = field(default_factory=list)
    rungs: List[Any] = field(default_factory=list)       # ladder/FBD as drawn: one list of segments per RUNG


@dataclass
class Block:
    kind: str            # OB FB FC DB IDB UDT
    name: str
    lang: str = ""
    attrs: dict = field(default_factory=dict)
    sections: dict = field(default_factory=dict)   # input output inout static temp constant return
    networks: List[Network] = field(default_factory=list)
    members: List[Member] = field(default_factory=list)            # DB and UDT content
    instance_of: str = ""
    inits: List[Tuple[Ref, Any]] = field(default_factory=list)
    title: str = ""
    comment: str = ""
    path: str = ""
    line: int = 0
    errors: List[Tuple[int, str]] = field(default_factory=list)
    from_scl: bool = False
    note_lines: int = 0

    def locals(self):
        for sec, ms in self.sections.items():
            for m in ms:
                yield sec, m

    def find_local(self, name):
        count = sum(map(len, self.sections.values()))
        known = self.__dict__.get("_known")
        if known is None or known[0] != count:           # the simulator asks this thousands of times a scan
            names = {}
            for sec, m in self.locals():
                names.setdefault(m.name.lower(), (sec, m))
            known = self.__dict__["_known"] = (count, names)
        return known[1].get(name.lower(), (None, None))


def walk_stmts(stmts, conds=()):
    """Yields (statement, conditions around it). A condition is (expr, wanted) or ('case', sel, labels)."""
    for s in stmts:
        yield s, conds
        if isinstance(s, If):
            before = []
            for cond, body in s.branches:
                here = conds + tuple((c, False) for c in before) + ((cond, True),)
                yield from walk_stmts(body, here)
                before.append(cond)
            if s.orelse:
                yield from walk_stmts(s.orelse, conds + tuple((c, False) for c in before))
        elif isinstance(s, Case):
            for labels, body in s.branches:
                yield from walk_stmts(body, conds + (("case", s.sel, labels),))
            if s.orelse:
                yield from walk_stmts(s.orelse, conds + (("case", s.sel, None),))
        elif isinstance(s, (For, While, Repeat, Region)):
            yield from walk_stmts(s.body, conds)


def walk_expr(e):
    """Yields every node of an expression, index expressions included."""
    if e is None or isinstance(e, str):
        return
    yield e
    if isinstance(e, Un):
        yield from walk_expr(e.a)
    elif isinstance(e, Bin):
        yield from walk_expr(e.a)
        yield from walk_expr(e.b)
    elif isinstance(e, Call):
        for a in e.args:
            yield from walk_expr(a.value)
    elif isinstance(e, Ref):
        for k, v in e.parts:
            if k == "i":
                for x in v:
                    yield from walk_expr(x)
