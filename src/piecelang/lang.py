"""Lexer, parser and evaluator: source text -> Model (plain numbers, no geometry)."""
import difflib
import math
import re
from dataclasses import dataclass, field

from .diag import PieceError

UNITS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4}
FACES = {"top": (2, 1), "bottom": (2, -1), "right": (0, 1), "left": (0, -1), "back": (1, 1), "front": (1, -1)}
EDGE_OF = {"left": (0, -1), "right": (0, 1), "front": (1, -1), "back": (1, 1), "bottom": (2, -1), "top": (2, 1)}
# ISO 2306 tap drills, coarse pitch
TAP_DRILL = {"M3": 2.5, "M4": 3.3, "M5": 4.2, "M6": 5.0, "M8": 6.8, "M10": 8.5, "M12": 10.2, "M16": 14.0, "M20": 17.5, "M24": 21.0}
DENSITY = {"steel": 7.85, "stainless": 7.9, "aluminium": 2.7, "brass": 8.5, "copper": 8.96, "titanium": 4.5,
           "pom": 1.41, "pla": 1.24, "petg": 1.27, "abs": 1.04,
           "spruce": 0.45, "beech": 0.72, "oak": 0.69, "plywood": 0.68}   # g/cm3
PROCESSES = ("milling", "turning", "printing")
FUNCS = {"min": min, "max": max, "abs": abs, "floor": math.floor, "ceil": math.ceil, "sqrt": math.sqrt,
         "sin": lambda a: math.sin(math.radians(a)), "cos": lambda a: math.cos(math.radians(a)),
         "tan": lambda a: math.tan(math.radians(a))}

CLAUSES = {
    "block": ("size", "at", "on"),
    "cylinder": ("diameter", "height", "at", "on", "axis"),
    "hole": ("on", "at", "diameter", "thread", "through", "depth", "counterbore", "countersink", "pattern", "crosses"),
    "pocket": ("on", "at", "size", "through", "depth", "corner", "rotate", "pattern"),
    "slot": ("on", "at", "size", "through", "depth", "rotate", "pattern"),
    "trochoid": ("on", "at", "radius", "eccentricity", "through", "depth", "rotate"),
}
STATEMENTS = ("units", "material", "process", "min_wall", "let", "for", "expect", "fillet", "chamfer", *CLAUSES)

TOKEN = re.compile(r"""(?P<ws>[ \t\r]+|\#[^\n]*)|(?P<nl>\n)|(?P<num>\d+(?:\.\d+)?(?:(?:mm|cm|in|m)\b)?)
    |(?P<str>"[^"\n]*")|(?P<id>[A-Za-z_]\w*)|(?P<op>\.\.|[{}()=,.+\-*/])""", re.X)


@dataclass
class Tok:
    kind: str
    text: str
    a: int
    b: int


def lex(src):
    out, i = [], 0
    while i < len(src):
        # 200x100: an `x` glued behind a number or `)` is the size separator
        if src[i] == "x" and out and out[-1].b == i and (out[-1].kind == "num" or out[-1].text == ")") \
                and re.match(r"x[\d(]", src[i:]):
            out.append(Tok("id", "x", i, i + 1)); i += 1
            continue
        m = TOKEN.match(src, i)
        if not m:
            raise PieceError("E_PARSE", f"unexpected character {src[i]!r}", (i, i + 1))
        if m.lastgroup != "ws":
            out.append(Tok(m.lastgroup, m.group(), i, m.end()))
        i = m.end()
    out.append(Tok("eof", "end of file", i, i))
    return out


@dataclass
class Solid:
    id: str
    kind: str
    lo: tuple           # bounding box of the bare solid
    hi: tuple
    axis: int
    span: tuple
    edges: list = field(default_factory=list)   # (op, selector, value, span)


@dataclass
class Feature:
    id: str
    kind: str
    host: str
    face: str
    points: list        # global centre points on the face plane, one per pattern instance
    span: tuple
    diameter: float = 0
    size: tuple = ()
    trochoid: tuple = ()          # generating radius R, eccentricity e
    depth: float | None = None    # None = through
    corner: float = 0
    rotate: float = 0
    thread: str | None = None
    counterbore: tuple | None = None
    countersink: tuple | None = None
    crosses: list = field(default_factory=list)

    def name(self, i):
        return self.id if len(self.points) == 1 else f"{self.id}.{i + 1}"


@dataclass
class Model:
    title: str = ""
    material: str | None = None
    material_span: tuple = (0, 0)
    process: str = "milling"
    min_wall: float = 1.0
    solids: dict = field(default_factory=dict)
    features: list = field(default_factory=list)
    expects: list = field(default_factory=list)   # [code, reason, span, target id]
    params: dict = field(default_factory=dict)


class Parser:
    """Parses and evaluates in one walk; a `for` body is replayed from its token index."""

    def __init__(self, src, overrides=None):
        self.toks = lex(src)
        self.p = 0
        self.env = {}
        self.overrides = dict(overrides or {})
        self.m = Model()
        self.ids = {}
        self.auto = {}
        self.pending = []
        self.iterations = 0

    # -- token helpers
    @property
    def t(self):
        return self.toks[self.p]

    def next(self):
        t = self.t
        self.p += 1
        return t

    def skip_nl(self):
        while self.t.kind == "nl":
            self.p += 1

    def fail(self, want, t=None):
        t = t or self.t
        got = "end of line" if t.kind == "nl" else t.text
        raise PieceError("E_PARSE", f"expected {want}, found {got!r}", (t.a, t.b))

    def expect(self, text):
        if self.t.text != text:
            self.fail(f"`{text}`")
        return self.next()

    def accept(self, text):
        if self.t.text == text and self.t.kind != "str":
            return self.next()

    def word(self, choices, what):
        t = self.t
        if t.kind == "id" and t.text in choices:
            return self.next().text
        self.spelling(t, choices, what)

    def spelling(self, t, choices, what):
        near = difflib.get_close_matches(t.text, choices, 1, 0.6) if t.kind == "id" else []
        fixes = [{"title": f"write `{near[0]}`", "span": [t.a, t.b], "newText": near[0]}] if near else []
        got = "end of line" if t.kind == "nl" else t.text
        hint = f"; did you mean `{near[0]}`?" if near else ""
        raise PieceError("E_PARSE", f"unknown {what} {got!r}{hint} (one of: {', '.join(choices)})", (t.a, t.b), fixes=fixes)

    # -- expressions
    def expr(self):
        v = self.term()
        while self.t.text in ("+", "-") and self.t.kind == "op":
            v = v + self.term() if self.next().text == "+" else v - self.term()
        return v

    def term(self):
        v = self.factor()
        while self.t.text in ("*", "/") and self.t.kind == "op":
            op = self.next()
            r = self.factor()
            if op.text == "/" and r == 0:
                raise PieceError("E_VALUE", "division by zero", (op.a, op.b))
            v = v * r if op.text == "*" else v / r
        return v

    def factor(self):
        t = self.t
        if self.accept("-"):
            return -self.factor()
        if self.accept("("):
            v = self.expr()
            self.expect(")")
            return v
        if t.kind == "num":
            self.next()
            n, u = re.fullmatch(r"([\d.]+)(\w*)", t.text).groups()
            return float(n) * UNITS.get(u, 1.0)
        if t.kind == "id":
            self.next()
            if t.text in FUNCS and self.accept("("):
                args = [self.expr()]
                while self.accept(","):
                    args.append(self.expr())
                self.expect(")")
                try:
                    return float(FUNCS[t.text](*args) if t.text not in ("min", "max") else FUNCS[t.text](args))
                except (ValueError, TypeError) as e:
                    raise PieceError("E_VALUE", f"{t.text}(): {e}", (t.a, t.b))
            if t.text in self.env:
                return self.env[t.text]
            near = difflib.get_close_matches(t.text, list(self.env), 1, 0.6)
            raise PieceError("E_NAME", f"`{t.text}` is not defined" + (f"; did you mean `{near[0]}`?" if near else ""), (t.a, t.b),
                             fixes=[{"title": f"write `{near[0]}`", "span": [t.a, t.b], "newText": near[0]}] if near else [])
        self.fail("a number")

    def positive(self, what):
        a = self.t.a
        v = self.expr()
        if not v > 0:
            raise PieceError("E_VALUE", f"{what} must be greater than 0, is {v:g}", (a, self.toks[self.p - 1].b))
        return v

    def dims(self, n, what):
        out = [self.positive(what)]
        for _ in range(n - 1):
            self.expect("x")
            out.append(self.positive(what))
        return tuple(out)

    def count(self, what):
        a = self.t.a
        v = self.expr()
        if v != int(v) or not 1 <= v <= 1000:
            raise PieceError("E_VALUE", f"{what} must be a whole number from 1 to 1000, is {v:g}", (a, self.toks[self.p - 1].b))
        return int(v)

    def tuple_(self, n):
        self.expect("(")
        out = [self.expr()]
        for _ in range(n - 1):
            self.expect(",")
            out.append(self.expr())
        self.expect(")")
        return tuple(out)

    def ref(self):
        t = self.next()
        if t.kind not in ("id", "str"):
            self.fail("an id", t)
        return self.interp(t), t

    def interp(self, t):
        if t.kind != "str":
            return t.text

        def sub(m):
            if m.group(1) not in self.env:
                raise PieceError("E_NAME", f"`{m.group(1)}` is not defined", (t.a, t.b))
            return f"{self.env[m.group(1)]:g}"
        return re.sub(r"\{(\w+)\}", sub, t.text[1:-1])

    # -- statements
    def parse(self):
        self.skip_nl()
        self.expect("piece")
        if self.t.kind != "str":
            self.fail("a title in quotes")
        self.m.title = self.next().text[1:-1]
        self.expect("{")
        self.body()
        self.skip_nl()
        if self.t.kind != "eof":
            self.fail("end of file")
        for name in self.overrides:
            raise PieceError("E_NAME", f"--set {name}: no top-level `let {name}` in the source")
        for e in self.pending:
            self.m.expects.append([*e, None])
        if not self.m.solids:
            raise PieceError("E_NO_SOLID", "the piece has no solid")
        return self.m

    def body(self):
        while True:
            self.skip_nl()
            if self.accept("}"):
                return
            if self.t.kind == "eof":
                self.fail("`}`")
            self.statement()
            if self.t.kind != "nl" and self.t.text != "}":
                self.fail("end of line")

    def statement(self):
        start = self.t
        kw = self.word(STATEMENTS, "statement")
        if kw == "units":
            self.word(("mm",), "unit")
        elif kw == "material":
            t = self.next()
            if t.kind != "id":
                self.fail("a material", t)
            self.m.material, self.m.material_span = t.text, (t.a, t.b)
        elif kw == "process":
            self.m.process = self.word(PROCESSES, "process")
        elif kw == "min_wall":
            self.m.min_wall = self.positive("min_wall")
        elif kw == "let":
            self.let()
        elif kw == "for":
            self.loop()
        elif kw == "expect":
            t = self.next()
            if not t.text.startswith("W_"):
                self.fail("a warning code (W_...)", t)
            self.expect("reason")
            if self.t.kind != "str":
                self.fail("a reason in quotes")
            self.pending.append([t.text, self.next().text[1:-1], (start.a, t.b)])
        elif kw in ("fillet", "chamfer"):
            self.edge(kw, start)
        else:
            self.element(kw, start)

    def let(self):
        t = self.next()
        if t.kind != "id" or t.text == "x" or t.text in FUNCS:
            self.fail("a name (`x` and function names are reserved)", t)
        self.expect("=")
        v = self.expr()
        if t.text in self.overrides:
            v = self.overrides.pop(t.text)
        self.env[t.text] = self.m.params[t.text] = v

    def loop(self):
        t = self.next()
        if t.kind != "id" or t.text == "x":
            self.fail("a loop name", t)
        self.expect("in")
        lo = self.expr()
        self.expect("..")
        hi = self.expr()
        self.expect("{")
        start, saved = self.p, dict(self.env)
        if lo != int(lo) or hi != int(hi) or hi <= lo:
            raise PieceError("E_VALUE", f"loop range {lo:g}..{hi:g} is empty or not whole (the end is not included)", (t.a, t.b))
        for i in range(int(lo), int(hi)):
            self.iterations += 1
            if self.iterations > 5000:
                raise PieceError("E_VALUE", "more than 5000 loop iterations", (t.a, t.b))
            self.p, self.env = start, {**saved, t.text: float(i)}
            self.body()
        self.env = saved

    def new_id(self, kw):
        if self.accept("id"):
            self.expect("=")
            name, t = self.ref()
        else:
            self.auto[kw] = self.auto.get(kw, 0) + 1
            name, t = f"{kw}_{self.auto[kw]}", self.toks[self.p - 1]
        if name in self.ids:
            raise PieceError("E_DUP_ID", f"id `{name}` is already used", (t.a, t.b), [name])
        self.ids[name] = kw
        return name

    def face_ref(self):
        name, t = self.ref()
        if name not in self.m.solids:
            near = difflib.get_close_matches(name, list(self.m.solids), 1, 0.6)
            raise PieceError("E_UNKNOWN_REF", f"no solid `{name}` above" + (f"; did you mean `{near[0]}`?" if near else ""), (t.a, t.b),
                             fixes=[{"title": f"write `{near[0]}`", "span": [t.a, t.b], "newText": near[0]}] if near else [])
        self.expect(".")
        return name, self.word(tuple(FACES), "face")

    def edge(self, op, start):
        name, t = self.ref()
        if name not in self.m.solids:
            raise PieceError("E_UNKNOWN_REF", f"no solid `{name}` above", (t.a, t.b))
        self.expect(".")
        s = self.m.solids[name]
        sel = self.word(("vertical", "top", "bottom", "all") if s.kind == "block" else ("top", "bottom", "all"), "edge group")
        self.accept("radius" if op == "fillet" else "size")
        s.edges.append((op, sel, self.positive(op), (start.a, self.toks[self.p - 1].b)))

    def position(self):
        """`center`, `(u,v[,w])` or `20 from left 15 from front` -> a function of the face."""
        if self.accept("center"):
            return ("tuple", (0.0, 0.0))
        if self.t.text == "(":
            save = self.p
            self.next()
            vals = [self.expr()]
            while self.accept(","):
                vals.append(self.expr())
            self.expect(")")
            if len(vals) > 1:
                return ("tuple", tuple(vals))
            self.p = save    # a parenthesised distance: (A/2) from left
        out = []
        for _ in range(2):
            d = self.expr()
            self.expect("from")
            t = self.t
            out.append((d, self.word(tuple(EDGE_OF), "edge"), (t.a, t.b)))
        return ("from", out)

    def element(self, kw, start):
        eid, c = self.new_id(kw), {}
        while self.t.kind not in ("nl", "eof") and self.t.text != "}":
            t = self.t
            name = self.word(CLAUSES[kw], f"clause of `{kw}`")
            if name in c and name != "crosses":
                raise PieceError("E_DUP_CLAUSE", f"`{name}` is written twice", (t.a, t.b), [eid])
            c[name] = c.get(name, []) + [self.ref()] if name == "crosses" else self.clause(kw, name)
        span = (start.a, self.toks[self.p - 1].b)
        for e in self.pending:
            self.m.expects.append([*e, eid])
        self.pending = []

        def need(*names):
            have = [n for n in names if n in c]
            if not have:
                raise PieceError("E_MISSING_CLAUSE", f"`{kw}` needs {' or '.join(f'`{n}`' for n in names)}", span, [eid])
            if len(have) > 1:
                raise PieceError("E_CLAUSE_CONFLICT", f"write only one of {', '.join(f'`{n}`' for n in have)}", span, [eid])

        (self.solid if kw in ("block", "cylinder") else self.feature)(kw, eid, c, span, need)

    def clause(self, kw, name):
        if name == "size":
            return self.dims(3 if kw == "block" else 2, "size")
        if name in ("diameter", "height", "depth", "corner", "radius", "eccentricity"):
            return self.positive(name)
        if name == "at":
            return self.position()
        if name == "on":
            return self.face_ref()
        if name == "axis":
            return "xyz".index(self.word(("x", "y", "z"), "axis"))
        if name == "through":
            return True
        if name == "rotate":
            return self.expr()
        if name == "thread":
            return self.word(tuple(TAP_DRILL), "thread")
        if name == "counterbore":
            return self.dims(2, "counterbore")
        if name == "countersink":
            d = self.positive("countersink")
            return d, self.positive("angle") if self.accept("angle") else 90.0
        if self.word(("circle", "grid"), "pattern") == "circle":
            self.expect("diameter")
            d = self.positive("diameter")
            self.expect("count")
            n = self.count("count")
            return "circle", d, n, self.expr() if self.accept("start") else 0.0
        nu = self.count("count")
        self.expect("x")
        nv = self.count("count")
        self.expect("spacing")
        return "grid", (nu, nv), self.dims(2, "spacing")

    def on_face(self, on, at, span, eid):
        """Global centre point on a face. u and v are the two global axes the face spans, never mirrored."""
        s = self.m.solids[on[0]]
        n, sign = FACES[on[1]]
        axes = [a for a in range(3) if a != n]
        pt = [(lo + hi) / 2 for lo, hi in zip(s.lo, s.hi)]
        pt[n] = s.hi[n] if sign > 0 else s.lo[n]
        kind, val = at
        if kind == "tuple":
            if len(val) != 2:
                raise PieceError("E_PARSE", "a position on a face is (u, v): two numbers", span, [eid])
            for a, d in zip(axes, val):
                pt[a] += d
        else:
            seen = set()
            for d, edge, sp in val:
                a, side = EDGE_OF[edge]
                if a not in axes or a in seen:
                    raise PieceError("E_PARSE", f"`from {edge}` does not fit face `{on[1]}`; give one distance along "
                                     f"{'xyz'[axes[0]]} and one along {'xyz'[axes[1]]}", sp, [eid])
                seen.add(a)
                pt[a] = s.lo[a] + d if side < 0 else s.hi[a] - d
        return s, n, sign, axes, pt

    def solid(self, kw, eid, c, span, need):
        for n in ("size",) if kw == "block" else ("diameter", "height"):
            need(n)
        axis = c.get("axis", 2)
        if "on" in c:
            if "axis" in c:
                raise PieceError("E_CLAUSE_CONFLICT", "`axis` comes from the face when `on` is used", span, [eid])
            _, axis, sign, axes, base = self.on_face(c["on"], c.get("at", ("tuple", (0, 0))), span, eid)
        else:
            kind, val = c.get("at", ("tuple", (0.0, 0.0, 0.0)))
            if kind != "tuple" or len(val) != 3:
                raise PieceError("E_PARSE", "a free solid is placed `at (x, y, z)`", span, [eid])
            base, sign, axes = list(val), 1, [a for a in range(3) if a != axis]
        w, d, h = c["size"] if kw == "block" else (c["diameter"], c["diameter"], c["height"])
        lo, hi = list(base), list(base)
        for a, e in zip(axes, (w, d)):
            lo[a], hi[a] = base[a] - e / 2, base[a] + e / 2
        lo[axis], hi[axis] = sorted((base[axis], base[axis] + sign * h))
        self.m.solids[eid] = Solid(eid, kw, tuple(lo), tuple(hi), axis, span)

    def feature(self, kw, eid, c, span, need):
        need("on")
        need("through", "depth")
        if kw == "hole":
            need("diameter", "thread")
        elif kw == "trochoid":
            need("radius")
            need("eccentricity")
            if c["radius"] <= 3 * c["eccentricity"]:
                raise PieceError("E_VALUE", "trochoid radius must be more than 3 times the eccentricity", span, [eid])
        else:
            need("size")
        s, n, sign, (u, v), centre = self.on_face(c["on"], c.get("at", ("tuple", (0, 0))), span, eid)
        offs = [(0.0, 0.0)]
        if "pattern" in c:
            p = c["pattern"]
            if p[0] == "circle":
                offs = [(p[1] / 2 * math.cos(math.radians(p[3] + 360 * i / p[2])),
                         p[1] / 2 * math.sin(math.radians(p[3] + 360 * i / p[2]))) for i in range(p[2])]
            else:
                (nu, nv), (su, sv) = p[1], p[2]
                offs = [((i - (nu - 1) / 2) * su, (j - (nv - 1) / 2) * sv) for j in range(nv) for i in range(nu)]
        points = []
        for du, dv in offs:
            pt = list(centre)
            pt[u] += du
            pt[v] += dv
            points.append(tuple(pt))
        f = Feature(eid, kw, c["on"][0], c["on"][1], points, span, depth=c.get("depth"),
                    diameter=c.get("diameter") or TAP_DRILL.get(c.get("thread"), 0), size=c.get("size", ()),
                    trochoid=(c["radius"], c["eccentricity"]) if kw == "trochoid" else (),
                    corner=c.get("corner", 0), rotate=c.get("rotate", 0), thread=c.get("thread"),
                    counterbore=c.get("counterbore"), countersink=c.get("countersink"))
        for i, pt in enumerate(points):
            off = any(not s.lo[a] < pt[a] < s.hi[a] for a in (u, v))
            if s.kind == "cylinder" and n == s.axis:
                r = (s.hi[u] - s.lo[u]) / 2
                off = math.hypot(pt[u] - (s.lo[u] + r), pt[v] - (s.lo[v] + r)) >= r
            if off:
                raise PieceError("E_OFF_FACE", f"centre of `{f.name(i)}` ({', '.join(f'{x:g}' for x in pt)}) is outside {f.host}.{f.face}", span, [f.name(i)])
        for (d, what) in ((f.counterbore, "counterbore"), (f.countersink, "countersink")):
            if d and d[0] <= f.diameter:
                raise PieceError("E_VALUE", f"{what} diameter must be larger than the hole ({f.diameter:g})", span, [eid])
        if f.countersink and not f.countersink[1] < 180:
            raise PieceError("E_VALUE", "countersink angle must be below 180", span, [eid])
        if f.counterbore and f.depth and f.counterbore[1] >= f.depth:
            raise PieceError("E_VALUE", "counterbore is as deep as the hole", span, [eid])
        if kw == "slot" and f.size[0] <= f.size[1]:
            raise PieceError("E_VALUE", "slot size is length x width, length greater than width", span, [eid])
        if f.corner and 2 * f.corner >= min(f.size):
            raise PieceError("E_VALUE", "corner radius must be below half the smaller side", span, [eid])
        for name, t in c.get("crosses", []):
            if not any(g.kind == "hole" and g.id == name for g in self.m.features):
                raise PieceError("E_UNKNOWN_REF", f"no hole `{name}` above", (t.a, t.b), [eid])
            f.crosses.append(name)
        self.m.features.append(f)


def load(src, overrides=None):
    return Parser(src, overrides).parse()
