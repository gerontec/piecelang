"""Lint: errors and warnings found by measuring the finished body."""
from itertools import combinations

import cadquery as cq
from OCP.BRepExtrema import BRepExtrema_DistShapeShape

from .diag import Diagnostic
from .facts import bores, inside, match
from .lang import DENSITY


def closest(a, b):
    """Smallest distance between two shapes and the points where it occurs."""
    d = BRepExtrema_DistShapeShape(a.wrapped, b.wrapped)
    if not d.IsDone() or d.NbSolution() < 1:
        return None
    p, q = d.PointOnShape1(1), d.PointOnShape2(1)
    return d.Value(), [(x + y) / 2 for x, y in zip((p.X(), p.Y(), p.Z()), (q.X(), q.Y(), q.Z()))]


def wall(a, b, body, limit):
    """Thickness of the material between two shapes when it is below `limit`, else None. A gap of air is no wall."""
    r = closest(a, b)
    if not r or not 1e-6 < r[0] < limit - 1e-6:
        return None
    d, mid = r
    if inside(body, mid):
        return d
    # Parallel faces report their closest points at an end, on the surface. Step into the body by one wall
    # thickness: a real wall is still as thin there, the corner beside a boss is not.
    for axis in range(3):
        for s in (-d, d):
            q = list(mid)
            q[axis] += s
            if inside(body, q):
                v = cq.Vertex.makeVertex(*q)
                if all(abs(closest(v, x)[0] - d / 2) < 0.05 * d for x in (a, b)):
                    return d
    return None


def crossings(part):
    """Pairs of hole instances whose bores share volume."""
    holes = [c for c in part.cuts if c.feature.kind == "hole"]
    boxes = {c.name: c.core.BoundingBox() for c in holes}
    out = []
    for a, b in combinations(holes, 2):
        p, q = boxes[a.name], boxes[b.name]
        if p.xmin < q.xmax and q.xmin < p.xmax and p.ymin < q.ymax and q.ymin < p.ymax and p.zmin < q.zmax and q.zmin < p.zmax:
            if a.core.intersect(b.core).Volume() > 1e-6:
                out.append((a, b))
    return out


def lint(part):
    m, out = part.model, []

    def add(code, message, cut=None, span=(0, 0), ids=()):
        out.append(Diagnostic(code, message, cut.feature.span if cut else span, [cut.name] if cut else list(ids)))

    body = part.body
    if not body.isValid():
        add("E_INVALID_BODY", "the kernel reports an invalid body")
    n = len(body.Solids())
    if n != 1:
        add("E_DISCONNECTED", f"the finished body consists of {n} pieces")
    if m.material and m.material not in DENSITY:
        add("W_UNKNOWN_MATERIAL", f"no density for `{m.material}` (known: {', '.join(DENSITY)})", span=m.material_span)

    pairs = crossings(part)
    met = {frozenset((a.feature.id, b.feature.id)) for a, b in pairs}
    declared = {frozenset((f.id, o)): f for f in m.features for o in f.crosses}
    for key, f in declared.items():
        if key not in met:
            add("E_NOT_CROSSING", f"`{f.id}` declares that it crosses `{next(iter(key - {f.id}), f.id)}`, but the two bores do not meet", span=f.span, ids=[f.id])
    for a, b in pairs:
        if frozenset((a.feature.id, b.feature.id)) not in declared:
            d = Diagnostic("W_UNDECLARED_CROSSING", f"`{b.name}` runs into `{a.name}`", b.feature.span, [b.name, a.name])
            if a.feature is not b.feature:
                end = b.feature.span[1]
                d.fixes.append({"title": f"declare the crossing with `{a.feature.id}`", "span": [end, end], "newText": f" crosses {a.feature.id}", "design": True})
            out.append(d)

    found = bores(body)
    outer = part.blank.Faces()
    trimmed = []
    for c in part.cuts:
        f = c.feature
        real = c.core.intersect(part.blank)
        removed = real.Volume()
        if f.kind == "hole":
            s = m.solids[f.host]
            axes = [a for a in range(3) if a != c.axis]
            r = f.diameter / 2
            if s.kind == "cylinder" and c.axis == s.axis:
                off = sum((c.point[a] - (s.lo[a] + s.hi[a]) / 2) ** 2 for a in axes) ** 0.5
                over = off + r - (s.hi[axes[0]] - s.lo[axes[0]]) / 2
            else:
                over = max(max(s.lo[a] - (c.point[a] - r), c.point[a] + r - s.hi[a]) for a in axes)
            b = match(c, found)
            if over > 1e-6:
                add("W_BREAKOUT", f"the rim of `{c.name}` reaches {over:.3g} mm past the edge of {f.host}.{f.face}", c)
            elif not b:
                add("E_FEATURE_LOST", f"no complete bore of diameter {f.diameter:g} is left where `{c.name}` was drilled", c)
            if b and f.depth is None and not b["through"]:
                add("E_HOLE_BLOCKED", f"`{c.name}` is declared `through` but is closed at one end", c)
            depth = b["length"] if b else 0
            if depth > 10 * f.diameter and m.process != "printing":
                add("W_DEEP_HOLE", f"`{c.name}` is {depth:g} deep, {depth / f.diameter:.1f} times its diameter", c)
            if b and f.thread and depth < float(f.thread[1:]):
                add("W_THREAD_SHORT", f"thread {f.thread} of `{c.name}` is only {depth:g} long", c)
        else:
            if removed < 1e-6:
                add("E_NO_CUT", f"`{c.name}` removes no material", c)
            if f.kind == "pocket" and m.process == "milling":
                if not f.corner:
                    add("W_SHARP_CORNER", f"pocket `{c.name}` has sharp inner corners", c)
                elif f.depth and f.depth > 8 * f.corner:
                    add("W_DEEP_POCKET", f"pocket `{c.name}` is {f.depth:g} deep with corner radius {f.corner:g}", c)
        if removed < 1e-6:
            continue
        trimmed.append((c, real))
        # wall to the outside: closest outer face the cut does not touch, with material in between
        best = None
        for face in outer:
            d = wall(real, face, body, m.min_wall)
            if d is not None and (best is None or d < best):
                best = d
        if best is not None:
            add("W_THIN_WALL", f"only {best:.3g} mm of material between `{c.name}` and an outer face (min_wall {m.min_wall:g})", c)
    for (a, ra), (b, rb) in combinations(trimmed, 2):
        d = wall(ra, rb, body, m.min_wall)
        if d is not None:
            out.append(Diagnostic("W_THIN_WALL", f"only {d:.3g} mm of material between `{a.name}` and `{b.name}` (min_wall {m.min_wall:g})", b.feature.span, [b.name, a.name]))

    for code, reason, span, target in m.expects:
        hits = [d for d in out if d.code == code and target and any(i == target or i.startswith(target + ".") for i in d.ids)]
        for d in hits:
            d.expected = reason
        if not hits:
            out.append(Diagnostic("W_EXPECT_UNUSED", f"`expect {code}` matches nothing on `{target}`", span, [target] if target else []))
    return out
