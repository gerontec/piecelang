# PieceLang in one prompt

PieceLang compiles a declarative `.piece` file to a solid body (STEP, STL, SVG), measures that body, and reports mistakes with a code, a position and a fix.

## Rules

1. Lengths are millimetres. `2cm`, `0.1m`, `1in` are converted. Angles are degrees.
2. Right-handed axes, **z up**. Faces: `top` +z, `bottom` -z, `right` +x, `left` -x, `back` +y, `front` -y.
3. A free solid stands with the centre of its base at `at (x,y,z)`, default `(0,0,0)`. So a block 200 high spans z 0 to 200.
4. On a face, `at (u,v)` counts from the **face centre along the global axes**, never mirrored: top/bottom (x,y), front/back (x,z), left/right (y,z).
5. All solids are joined first, then all features are cut, wherever they stand in the file. A cut never gets filled again.
6. `through` goes to the far side of the whole part. `depth` counts from the face.
7. One statement per line. Clauses come in any order, each once. `#` starts a comment.
8. A reference must point to something declared above it.

## Statements

```text
piece "Title" { ... }
units mm
material steel|stainless|aluminium|brass|copper|titanium|pom|pla|petg|abs|spruce|beech|oak|plywood
process milling|turning|printing      # default milling; selects which checks apply
min_wall <mm>                         # default 1; threshold of W_THIN_WALL
let NAME = <expr>                     # + - * / ( ) min max abs floor ceil sqrt sin cos tan
for i in 0..6 { ... }                 # 0 to 5, the end is not included; ids: id="h{i}"
expect W_CODE reason "..."            # accepts that warning on the next element only

block    [id=b] size WxDxH            [at (x,y,z) | on <solid>.<face> [at <pos>]]
cylinder [id=c] diameter D height H   [at (x,y,z) [axis x|y|z] | on <solid>.<face> [at <pos>]]
fillet   <solid>.<edges> radius R     # block: vertical|top|bottom|all, cylinder: top|bottom|all
chamfer  <solid>.<edges> size C

hole   [id=h] on <solid>.<face> [at <pos>] (diameter D | thread M8) (through | depth N)
       [counterbore DxDEPTH] [countersink D [angle 90]] [crosses <hole>] [pattern ...]
pocket [id=p] on <solid>.<face> [at <pos>] size UxV (through | depth N) [corner R] [rotate A] [pattern ...]
slot   [id=s] on <solid>.<face> [at <pos>] size LENGTHxWIDTH (through | depth N) [rotate A] [pattern ...]
trochoid [id=t] on <solid>.<face> [at <pos>] radius R eccentricity E (through | depth N) [rotate A]

<pos>    = center | (u,v) | 20 from left 15 from front
pattern  = circle diameter D count N [start A] | grid NxM spacing UxV
```

- `size` of a solid `on` a face: the first two run along the face's axes, the third is its height away from the face.
- `rotate` turns the first face axis towards the second. A slot's length runs along the first axis.
- `thread` cuts the ISO coarse tap drill (M8 = 6.8) and records the thread; no helix is modelled.
- On the side of a standing cylinder use `front`, `back`, `left` or `right`. The face is the plane that touches the cylinder there, and `depth` counts from it.
- `trochoid` is the chamber of a Wankel engine: x = R cos t + E cos 3t, y = R sin t + E sin 3t. Its long side runs along the first axis.
- Two holes that meet on purpose need `crosses`. It is checked: E_NOT_CROSSING if they miss.

## Example

```piece
piece "Cross-drilled cube" {
  units mm
  material steel
  let A = 200
  let D = 18
  block id=cube size A x A x A
  expect W_DEEP_HOLE reason "drilled from both sides"
  hole id=h1 on cube.top at center diameter D through
  expect W_DEEP_HOLE reason "drilled from both sides"
  hole id=h2 on cube.right at center diameter D through crosses h1
}
```

## Intent file

What the brief asks for, as JSON. It is judged on the measured body. `at` holds the two coordinates across the bore axis, in global coordinates (axis x: [y,z], axis y: [x,z], axis z: [x,y]).

```json
{
  "bbox": {"x": 200, "y": 200, "z": 200, "tolerance": 0.1, "source": "cube 200 mm"},
  "solids": 1,
  "boresTotal": 2,
  "bores": [
    {"diameter": 18, "axis": "z", "at": [0, 0], "through": true, "count": 1, "source": "two 18 mm cross holes"},
    {"diameter": 18, "axis": "x", "at": [0, 100], "through": true, "count": 1, "source": "two 18 mm cross holes"}
  ]
}
```

Also `volumeMm3` and `massKg`; each takes a number or `{"min", "max", "source"}`. A counterbore is a bore of its own in `bores`.

## Work loop

1. Write `intent.json` from the brief. Have the person confirm it. Do not change it afterwards to make a piece pass.
2. Write `part.piece`.
3. `piecelang validate part.piece --intent intent.json --strict --json`. Exit 0 is done, exit 2 means fix the source.
4. Read `code`, `message` and `fix` of each diagnostic, change the source, go to 3. `piecelang impact part.piece --set NAME=VALUE` shows what one number moves.
5. `piecelang compile part.piece -o out/part` writes `.step .stl .svg .facts.json .bores.csv`; look at the views. With an extension it writes that one file.

Limits: bores run along x, y or z only. No sweeps, lofts, sheet metal, assemblies or tolerances. The checks are geometric rules of thumb, not a strength calculation.
