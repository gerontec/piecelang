"""Model -> B-rep. All solids are joined first, then every feature is cut, in source order."""
from dataclasses import dataclass
import math

import cadquery as cq

from .diag import PieceError
from .lang import FACES, load

V = cq.Vector


@dataclass
class Cut:
    name: str
    feature: object
    index: int
    point: tuple      # centre on the face plane
    axis: int
    sign: int         # direction of the outward face normal along the axis
    length: float
    tool: object      # everything removed
    core: object      # the bore, pocket or slot without counterbore/countersink


@dataclass
class Part:
    model: object
    blank: object     # joined solids before cutting
    body: object
    cuts: list


def unit(axis, s=1.0):
    return V(*[s if a == axis else 0.0 for a in range(3)])


def build_solid(s):
    if s.kind == "block":
        shape = cq.Solid.makeBox(*[h - l for l, h in zip(s.lo, s.hi)], V(*s.lo))
    else:
        r = max(h - l for a, (l, h) in enumerate(zip(s.lo, s.hi)) if a != s.axis) / 2
        base = [(l + h) / 2 for l, h in zip(s.lo, s.hi)]
        base[s.axis] = s.lo[s.axis]
        shape = cq.Solid.makeCylinder(r, s.hi[s.axis] - s.lo[s.axis], V(*base), unit(s.axis))
    letter = "XYZ"[2 if s.kind == "block" else s.axis]
    for op, sel, val, span in s.edges:
        wp = cq.Workplane("XY").newObject([shape])
        try:
            edges = {"vertical": lambda: wp.edges("|Z"), "all": lambda: wp.edges("not %LINE") if s.kind == "cylinder" else wp.edges(),
                     "top": lambda: wp.faces(f">{letter}").edges(), "bottom": lambda: wp.faces(f"<{letter}").edges()}[sel]()
            shape = getattr(edges, op)(val).val()
            ok = shape.isValid() and shape.Volume() > 0
        except Exception:
            ok = False
        if not ok:
            raise PieceError("E_EDGE_TREATMENT", f"{op} {val:g} on {s.id}.{sel} cannot be built", span, [s.id])
    return shape


def prism(f, point, axis, sign, length):
    """Tool body of a pocket or slot: size runs along the two face axes, `rotate` turns the first towards the second."""
    u, v = [a for a in range(3) if a != axis]
    if f.kind == "trochoid":
        return turn(trochoid(f, point, axis, sign, length, u, v), f, point, axis)
    w, d = f.size
    lo = [0.0] * 3
    lo[u], lo[v] = point[u] - w / 2, point[v] - d / 2
    lo[axis] = min(point[axis], point[axis] - sign * length)
    ext = [0.0] * 3
    ext[u], ext[v], ext[axis] = w, d, length
    if f.kind == "pocket":
        shape = cq.Solid.makeBox(*ext, V(*lo))
        if f.corner:
            shape = cq.Workplane("XY").newObject([shape]).edges("|" + "XYZ"[axis]).fillet(f.corner).val()
    else:
        ext[u] = w - d
        lo[u] += d / 2
        shape = cq.Solid.makeBox(*ext, V(*lo))
        for du in (0, w - d):
            c = list(lo)
            c[u], c[v] = lo[u] + du, point[v]
            shape = shape.fuse(cq.Solid.makeCylinder(d / 2, length, V(*c), unit(axis)))
        shape = shape.clean()
    return turn(shape, f, point, axis)


def turn(shape, f, point, axis):
    return shape.rotate(V(*point), V(*point) + unit(axis, -1.0 if axis == 1 else 1.0), f.rotate) if f.rotate else shape


def trochoid(f, point, axis, sign, length, u, v, parts=16, n=12):
    """The two-lobed epitrochoid of a Wankel housing: splines through exact points with exact end tangents.

    One closed spline would be as exact, but the kernel integrates volume over such a long face
    0.05 % wrong; in 16 parts it is 0.005 %."""
    R, e = f.trochoid

    def at(t, d=False):
        c, s = (lambda x: -math.sin(x), math.cos) if d else (math.cos, math.sin)
        k = 3 if d else 1
        q = [0.0] * 3 if d else list(point)
        q[u] += R * c(t) + k * e * c(3 * t)
        q[v] += R * s(t) + k * e * s(3 * t)
        return V(*q)
    ts = [2 * math.pi * i / parts for i in range(parts + 1)]
    edges = [cq.Edge.makeSpline([at(a + (b - a) * i / n) for i in range(n + 1)], tangents=[at(a, True), at(b, True)])
             for a, b in zip(ts, ts[1:])]
    return cq.Solid.extrudeLinear(cq.Wire.assembleEdges(edges), [], unit(axis, -sign * length))


def build_cuts(m, bb):
    cuts = []
    for f in m.features:
        axis, sign = FACES[f.face]
        for i, p in enumerate(f.points):
            # through = to the far side of the whole part, plus 1 mm of overrun in the air
            far = (p[axis] - bb[0][axis]) if sign > 0 else (bb[1][axis] - p[axis])
            length = f.depth or far + 1.0
            inward = unit(axis, -sign)
            if f.kind == "hole":
                core = tool = cq.Solid.makeCylinder(f.diameter / 2, length, V(*p), inward)
                if f.counterbore:
                    tool = tool.fuse(cq.Solid.makeCylinder(f.counterbore[0] / 2, f.counterbore[1], V(*p), inward))
                if f.countersink:
                    d, ang = f.countersink
                    h = (d - f.diameter) / 2 / math.tan(math.radians(ang / 2))
                    tool = tool.fuse(cq.Solid.makeCone(d / 2, f.diameter / 2, h, V(*p), inward))
            else:
                core = tool = prism(f, p, axis, sign, length)
            cuts.append(Cut(f.name(i), f, i, p, axis, sign, length, tool, core))
    return cuts


def build(m):
    shapes = [build_solid(s) for s in m.solids.values()]
    blank = shapes[0].fuse(*shapes[1:]).clean() if len(shapes) > 1 else shapes[0]
    lo = [min(s.lo[a] for s in m.solids.values()) for a in range(3)]
    hi = [max(s.hi[a] for s in m.solids.values()) for a in range(3)]
    cuts = build_cuts(m, (lo, hi))
    body = blank.cut(*[c.tool for c in cuts]).clean() if cuts else blank
    return Part(m, blank, body, cuts)


def compile_source(src, overrides=None):
    return build(load(src, overrides))
