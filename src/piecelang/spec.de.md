# PieceLang auf einer Seite

PieceLang übersetzt eine beschreibende `.piece`-Datei in einen Volumenkörper (STEP, STL, SVG), misst diesen Körper und meldet Fehler mit Code, Fundstelle und Abhilfe. Schlüsselwörter und Meldungen sind englisch.

## Regeln

1. Längen in Millimeter. `2cm`, `0.1m`, `1in` werden umgerechnet. Winkel in Grad.
2. Rechtshändige Achsen, **z nach oben**. Flächen: `top` +z, `bottom` -z, `right` +x, `left` -x, `back` +y, `front` -y.
3. Ein freier Körper steht mit der Mitte seiner Grundfläche auf `at (x,y,z)`, Vorgabe `(0,0,0)`. Ein 200 hoher Block reicht also von z 0 bis 200.
4. Auf einer Fläche zählt `at (u,v)` ab der **Flächenmitte entlang der globalen Achsen**, nie gespiegelt: top/bottom (x,y), front/back (x,z), left/right (y,z).
5. Erst werden alle Körper vereinigt, dann alle Bearbeitungen geschnitten, egal wo sie in der Datei stehen. Ein Schnitt wird nie wieder aufgefüllt.
6. `through` reicht bis zur gegenüberliegenden Seite des ganzen Teils. `depth` zählt ab der Fläche.
7. Eine Anweisung je Zeile. Die Angaben stehen in beliebiger Reihenfolge, jede einmal. `#` beginnt einen Kommentar.
8. Ein Verweis muss auf etwas zeigen, das weiter oben steht.

## Anweisungen

```text
piece "Title" { ... }
units mm
material steel|stainless|aluminium|brass|copper|titanium|pom|pla|petg|abs|spruce|beech|oak|plywood
process milling|turning|printing      # Vorgabe milling; bestimmt, welche Prüfungen gelten
min_wall <mm>                         # Vorgabe 1; Schwelle für W_THIN_WALL
let NAME = <expr>                     # + - * / ( ) min max abs floor ceil sqrt sin cos tan
for i in 0..6 { ... }                 # 0 bis 5, das Ende zählt nicht mit; ids: id="h{i}"
expect W_CODE reason "..."            # nimmt diese Warnung an, nur beim nächsten Element

block    [id=b] size WxDxH            [at (x,y,z) | on <solid>.<face> [at <pos>]]
cylinder [id=c] diameter D height H   [at (x,y,z) [axis x|y|z] | on <solid>.<face> [at <pos>]]
fillet   <solid>.<edges> radius R     # Block: vertical|top|bottom|all, Zylinder: top|bottom|all
chamfer  <solid>.<edges> size C

hole   [id=h] on <solid>.<face> [at <pos>] (diameter D | thread M8) (through | depth N)
       [counterbore DxDEPTH] [countersink D [angle 90]] [crosses <hole>] [pattern ...]
pocket [id=p] on <solid>.<face> [at <pos>] size UxV (through | depth N) [corner R] [rotate A] [pattern ...]
slot   [id=s] on <solid>.<face> [at <pos>] size LENGTHxWIDTH (through | depth N) [rotate A] [pattern ...]
trochoid [id=t] on <solid>.<face> [at <pos>] radius R eccentricity E (through | depth N) [rotate A]

<pos>    = center | (u,v) | 20 from left 15 from front
pattern  = circle diameter D count N [start A] | grid NxM spacing UxV
```

- `size` eines Körpers `on` einer Fläche: Die ersten beiden Maße laufen entlang der Flächenachsen, das dritte ist die Höhe von der Fläche weg.
- `rotate` dreht die erste Flächenachse zur zweiten. Die Länge eines Langlochs läuft entlang der ersten Achse.
- `thread` bohrt das ISO-Regelgewinde-Kernloch (M8 = 6,8) und vermerkt das Gewinde; eine Wendel wird nicht modelliert.
- An der Mantelfläche eines stehenden Zylinders `front`, `back`, `left` oder `right` benutzen. Die Fläche ist die Ebene, die den Zylinder dort berührt; `depth` zählt ab ihr.
- `trochoid` ist die Kammer eines Wankelmotors: x = R cos t + E cos 3t, y = R sin t + E sin 3t. Ihre lange Seite läuft entlang der ersten Achse.
- Zwei Bohrungen, die sich absichtlich treffen, brauchen `crosses`. Es wird geprüft: E_NOT_CROSSING, wenn sie sich verfehlen.

## Beispiel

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

## Intent-Datei

Was der Auftrag verlangt, als JSON. Beurteilt wird der gemessene Körper. `at` enthält die beiden globalen Koordinaten quer zur Bohrungsachse (Achse x: [y,z], Achse y: [x,z], Achse z: [x,y]).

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

Dazu `volumeMm3` und `massKg`; beide nehmen eine Zahl oder `{"min", "max", "source"}`. Eine Senkung mit `counterbore` ist in `bores` eine eigene Bohrung.

## Arbeitsschleife

1. `intent.json` aus dem Auftrag schreiben und vom Menschen bestätigen lassen. Danach nicht mehr ändern, damit ein Teil besteht.
2. `teil.piece` schreiben.
3. `piecelang validate teil.piece --intent intent.json --strict --json`. Exit 0: fertig. Exit 2: Quelle berichtigen.
4. `code`, `message` und `fix` jeder Meldung lesen, Quelle ändern, zurück zu 3. `piecelang impact teil.piece --set NAME=WERT` zeigt, was eine Zahl bewegt.
5. `piecelang compile teil.piece -o out/teil` schreibt `.step .stl .svg .facts.json .bores.csv`; die Ansichten ansehen. Mit Endung entsteht nur diese eine Datei.

Grenzen: Bohrungen nur entlang x, y oder z. Keine Sweeps, Lofts, Blechteile, Baugruppen oder Toleranzen. Die Prüfungen sind geometrische Faustregeln, kein Festigkeitsnachweis.
