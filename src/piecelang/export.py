"""STEP, STL, a four-view SVG sheet, facts and a bore table. The same source gives the same bytes."""
import csv
import json
import os
import re
import tempfile
from xml.sax.saxutils import escape

import cadquery as cq
from cadquery.occ_impl.exporters.svg import getSVG

from .facts import describe

# Each view turns the body so that the viewer looks down on it, x to the right and y up on the sheet.
VIEWS = (("top (x right, y up)", ()), ("front (x right, z up)", (((1, 0, 0), -90),)),
         ("right (y right, z up)", (((1, 1, 1), -120),)), ("from front right", (((0, 0, 1), -35), ((1, 0, 0), -60))))


def step(part, path):
    cq.exporters.export(cq.Workplane(obj=part.body), path, "STEP")
    t = open(path, encoding="latin-1").read()
    t = re.sub(r"(FILE_NAME\('[^']*',\s*)'[^']*'", r"\1'1970-01-01T00:00:00'", t, count=1)
    t = re.sub(r"FILE_NAME\('[^']*'", "FILE_NAME('piece'", t, count=1)
    t = re.sub(r"'Open CASCADE STEP translator [^']*'", "'piece'", t)      # carries a per-process counter
    open(path, "w", encoding="latin-1").write(t)


def stl(part, path):
    cq.exporters.export(cq.Workplane(obj=part.body), path, "STL", tolerance=0.05, angularTolerance=0.1)


def svg_text(part):
    f, w, h = describe(part), 420, 320
    cells = []
    for i, (name, turns) in enumerate(VIEWS):
        body = part.body
        for axis, angle in turns:
            body = body.rotate(cq.Vector(0, 0, 0), cq.Vector(*axis), angle)
        s = getSVG(body, {"width": w, "height": h, "marginLeft": 30, "marginTop": 30, "projectionDir": (0, 0, 1),
                               "showAxes": False, "showHidden": i < 3, "strokeWidth": -1.0})
        s = re.sub(r"^.*?<svg", f'<svg x="{(i % 2) * w}" y="{40 + (i // 2) * h}"', s, count=1, flags=re.S)
        cells.append(s + f'<text x="{(i % 2) * w + 12}" y="{58 + (i // 2) * h}" font-size="12" fill="#555">{name}</text>')
    x, y, z = f["bbox"]["size"]
    rows = ["Views are not to a common scale."]
    rows += [f"{x:g} x {y:g} x {z:g} mm, {f['volume_mm3']:.0f} mm3" + (f", {f['mass_kg']:.4g} kg {f['material']}" if f["mass_kg"] else "")]
    rows += [f"{'/'.join(b.get('ids', ['-']))}: dia {b['diameter']:g} along {b['axis']} at ({b['at'][0]:g}, {b['at'][1]:g}), "
             f"{b['from']:g} to {b['to']:g}, {'through' if b['through'] else 'blind'}" + (f", {b['thread']}" if "thread" in b else "") for b in f["bores"]]
    H = 60 + 2 * h + 16 * len(rows)
    text = "".join(f'<text x="12" y="{62 + 2 * h + 16 * i}" font-size="12">{escape(r)}</text>' for i, r in enumerate(rows))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{2 * w}" height="{H}" viewBox="0 0 {2 * w} {H}" font-family="sans-serif">'
            f'<rect width="100%" height="100%" fill="#fff"/><text x="12" y="26" font-size="18">{escape(part.model.title)}</text>'
            + "\n".join(cells) + text + "</svg>\n")


def bore_csv(part, path):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["ids", "diameter", "thread", "axis", "x", "y", "z", "from", "to", "length", "through"])
        for b in describe(part)["bores"]:
            at = list(b["at"])
            at.insert("xyz".index(b["axis"]), "")
            w.writerow(["/".join(b.get("ids", [])), b["diameter"], b.get("thread", ""), b["axis"], *at, b["from"], b["to"], b["length"], b["through"]])


FULL_SET = (".step", ".stl", ".svg", ".facts.json", ".bores.csv")


def write(part, path):
    """Write one file by its extension, or the full set when the path has none. Returns the files written."""
    if not os.path.splitext(path)[1]:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        return [write_one(part, path + e) for e in FULL_SET]
    return [write_one(part, path)]


def write_one(part, path):
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".step", ".stp", ".stl", ".svg", ".json", ".csv"):
        raise ValueError(f"unknown output format {ext!r}: use .step, .stl, .svg, .json, .csv, or no extension for all")
    # write next to the target, then swap, so a failed export never leaves half a file
    fd, tmp = tempfile.mkstemp(suffix=ext, dir=os.path.dirname(os.path.abspath(path)))
    os.close(fd)
    try:
        if ext == ".svg":
            open(tmp, "w", encoding="utf-8").write(svg_text(part))
        elif ext == ".json":
            open(tmp, "w", encoding="utf-8").write(json.dumps(describe(part), indent=2, ensure_ascii=False) + "\n")
        elif ext == ".csv":
            bore_csv(part, tmp)
        else:
            (stl if ext == ".stl" else step)(part, tmp)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return path
