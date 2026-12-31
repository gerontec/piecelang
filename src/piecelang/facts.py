"""Facts measured on the finished B-rep. Nothing here reads a declared dimension."""
import math

import cadquery as cq
from OCP.Bnd import Bnd_Box
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepBndLib import BRepBndLib
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_State

from .lang import DENSITY

EPS = 1e-4


def bbox(shape):
    """Exact extent: from the surfaces, without mesh or shape tolerance (Shape.BoundingBox is a few hundredths too big)."""
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape.wrapped, box, False, False)
    g = box.GetGap()
    lo, hi = box.CornerMin(), box.CornerMax()
    return [lo.X() + g, lo.Y() + g, lo.Z() + g], [hi.X() - g, hi.Y() - g, hi.Z() - g]


def inside(body, p):
    """Strictly inside the material; a point on the surface is outside."""
    return any(BRepClass3d_SolidClassifier(s.wrapped, gp_Pnt(*p), 1e-7).State() == TopAbs_State.TopAbs_IN for s in body.Solids())


def bores(body):
    """Complete round bores along x, y or z: material must surround the full circle at some station."""
    groups = {}
    for f in body.Faces():
        if f.geomType() != "CYLINDER":
            continue
        cyl = BRepAdaptor_Surface(f.wrapped).Cylinder()   # also reads trimmed surfaces
        d, o, r = cyl.Axis().Direction(), cyl.Axis().Location(), cyl.Radius()
        dv, ov = (d.X(), d.Y(), d.Z()), (o.X(), o.Y(), o.Z())
        axis = max(range(3), key=lambda a: abs(dv[a]))
        if abs(dv[axis]) < 1 - 1e-9:
            continue
        _, _, v0, v1 = f._uvBounds()
        ends = sorted(ov[axis] + dv[axis] * v for v in (v0, v1))
        at = tuple(ov[a] for a in range(3) if a != axis)
        key = next((k for k in groups if k[1] == axis and abs(k[0] - r) < EPS and math.dist(k[2], at) < EPS), None)
        groups.setdefault(key or (r, axis, at), []).append(ends)

    out = []
    for (r, axis, at), spans in groups.items():
        def pt(along, radius=0.0, ang=0.0):
            q = [at[0] + radius * math.cos(ang), at[1] + radius * math.sin(ang)]
            q.insert(axis, along)
            return q
        merged = []
        for lo, hi in sorted(spans):
            # coaxial faces belong to one bore unless there is material between them on the axis
            if merged and (lo <= merged[-1][1] + EPS or not inside(body, pt((lo + merged[-1][1]) / 2))):
                merged[-1][1] = max(hi, merged[-1][1])
            else:
                merged.append([lo, hi])
        for lo, hi in merged:
            stations = [lo + (hi - lo) * (i + 0.5) / 15 for i in range(15)]
            if any(inside(body, pt(z)) for z in stations):
                continue        # solid on the axis: a shaft, not a bore
            if not any(all(inside(body, pt(z, r + 0.01, 0.1 + k * math.pi / 8)) for k in range(16)) for z in stations):
                continue        # rounded corner, slot end or a hole broken out over its length
            out.append({"diameter": round(2 * r, 4), "axis": "xyz"[axis], "at": [round(c, 4) + 0.0 for c in at],
                        "from": round(lo, 3) + 0.0, "to": round(hi, 3) + 0.0, "length": round(hi - lo, 3),
                        "open": [not inside(body, pt(lo - 0.01)), not inside(body, pt(hi + 0.01))]})
    # a step that ends in a narrower coaxial bore is open only if that bore is
    for end, near, far in ((0, "from", "to"), (1, "to", "from")):
        for b in sorted(out, key=lambda b: b[near], reverse=bool(end)):
            for n in out:
                if n is not b and n["axis"] == b["axis"] and math.dist(n["at"], b["at"]) < EPS and abs(n[far] - b[near]) < 2e-3:
                    b["open"][end] = b["open"][end] and n["open"][end]
    for b in out:
        b["through"] = all(b.pop("open"))
    return sorted(out, key=lambda b: (b["axis"], b["at"], b["from"], b["diameter"]))


def match(cut, measured, diameter=None):
    """The measured bore that belongs to a declared hole (or, given its diameter, to its counterbore), or None."""
    at = [c for a, c in enumerate(cut.point) if a != cut.axis]
    lo, hi = sorted((cut.point[cut.axis], cut.point[cut.axis] - cut.sign * cut.length))
    for b in measured:
        if b["axis"] == "xyz"[cut.axis] and abs(b["diameter"] - (diameter or cut.feature.diameter)) < 1e-3 \
                and math.dist(b["at"], at) < 1e-3 and b["from"] < hi and b["to"] > lo:
            return b


def describe(part):
    m, body = part.model, part.body
    lo, hi = bbox(body)
    vol, c = body.Volume(), cq.Shape.centerOfMass(body)
    found = bores(body)
    for cut in part.cuts:
        if cut.feature.kind == "hole" and (b := match(cut, found)):
            b.setdefault("ids", []).append(cut.name)
            if cut.feature.thread:
                b["thread"] = cut.feature.thread
        if cut.feature.counterbore and (b := match(cut, found, cut.feature.counterbore[0])):
            b.setdefault("ids", []).append(cut.name + ":counterbore")
    rho = DENSITY.get(m.material)
    return {
        "piece": m.title, "units": "mm", "material": m.material, "process": m.process,
        "bbox": {"size": [round(h - l, 4) for l, h in zip(lo, hi)], "min": [round(x, 4) + 0.0 for x in lo], "max": [round(x, 4) + 0.0 for x in hi]},
        "solids": len(body.Solids()), "valid": body.isValid(),
        "volume_mm3": round(vol, 2), "area_mm2": round(body.Area(), 2),
        "mass_kg": round(vol * rho / 1e6, 5) if rho else None,
        "center_of_mass": [round(x, 4) + 0.0 for x in c.toTuple()],
        "bores": found,
        "params": m.params,
    }
