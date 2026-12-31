# PieceLang

[English](README.md) · **Deutsch**

**Werkstücke als Code.** Deine KI schreibt eine kurze `.piece`-Datei. PieceLang baut daraus mit [CadQuery](https://github.com/CadQuery/cadquery) den Volumenkörper, misst ihn und sagt, was falsch ist, wo, und wie man es behebt.

Das Konzept folgt [ArchLang](https://github.com/ChanMeng666/archlang) (MIT), das dies für Grundrisse leistet. PieceLang ist ein unabhängiges Projekt mit eigenem Code und steht in keiner Verbindung zu ArchLang.

![Würfel, Flansch, Lagerbock, Leonardos Kugelkäfig, Boxer-Zylinder, Boxer-Kurbelwelle, Wankel-Gehäuse, Seitenwange des Ulmer Hockers](docs/img/gallery.jpg)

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

## Installation

```sh
python3 -m venv ~/.local/share/piecelang-venv
~/.local/share/piecelang-venv/bin/pip install -e '.[test]'
```

Eine eigene Umgebung ist nötig, weil CadQuery ein neueres numpy mitbringt als viele Distributionen. Sie belegt etwa 2 GB.

## Benutzung

```sh
piecelang validate examples/cube.piece --intent examples/cube.intent.json --strict
piecelang compile  examples/cube.piece -o out/cube      # .step .stl .svg .facts.json .bores.csv
piecelang impact   examples/cube.piece --set D=20       # was sich bewegt, was bleibt
piecelang lint     examples/broken.piece                # die Prüfungen bei der Arbeit
```

| Befehl | Was er tut |
| --- | --- |
| `compile` | schreibt die Dateien; ein Teil mit Fehlern schreibt keine |
| `describe` | am fertigen Körper gemessene Fakten: Hüllmaße, Volumen, Masse, jede runde Bohrung |
| `lint` | Fehler und Warnungen |
| `validate` | das Tor: Fehler, mit `--strict` auch Warnungen, mit `--intent` der Auftrag |
| `score` | erfüllter Anteil des Auftrags |
| `fix` | übernimmt vorgeschlagene Korrekturen; Konstruktionsentscheidungen nur mit `--design` |
| `impact`, `diff` | was eine Änderung bewegt hat |
| `explain`, `spec` | ein Code, die ganze Sprache; deutsch mit `--lang de` |

Alle außer `new` kennen `--json`. Exit-Codes: 0 in Ordnung, 1 interner oder Dateifehler, 2 Quelle berichtigen, 3 falscher Aufruf. Schlüsselwörter und Meldungen sind englisch.

## Wie eine KI ein Werkstück schrittweise verbessert

1. Aus dem Auftrag wird `intent.json`: Maße, Bohrungen, Lagen. **Du bestätigst sie.** Die KI darf sie danach nicht mehr ändern.
2. Die KI schreibt die `.piece`-Datei, mit `piecelang spec` als Nachschlagewerk.
3. `validate --intent --strict --json` misst den fertigen Körper, nicht die Quelle.
4. Die KI liest Code, Fundstelle und Abhilfe, berichtigt die Quelle und wiederholt das bis Exit-Code 0.

Warum jede Bohrung einzeln geprüft wird: Verschiebt man eine Bohrung des Würfels um 5 mm entlang der Achse der anderen, bleibt das Volumen gleich. Nur eine Prüfung der Lage bemerkt es.

## Beispiele

| Datei | Was es ist |
| --- | --- |
| [cube](examples/cube.piece) | Würfel 200 mm mit zwei Kreuzbohrungen, samt [Auftrag](examples/cube.intent.json) |
| [bearing_block](examples/bearing_block.piece), [flange](examples/flange.piece) | Alltagsteile: Lagerbock und Flansch |
| [leonardo_cage](examples/leonardo_cage.piece) | Kugelkäfig nach Leonardo da Vincis Lager |
| [boxer_cylinder](examples/boxer_cylinder.piece), [boxer_crankshaft](examples/boxer_crankshaft.piece) | Zylinder und Kurbelwelle eines Zweizylinder-Boxers |
| [wankel_housing](examples/wankel_housing.piece) | Läufergehäuse mit den Kammermaßen des Mazda 13B |
| [ulm_stool_side](examples/ulm_stool_side.piece) | gezinkte Seitenwange nach dem Ulmer Hocker |
| [broken](examples/broken.piece) | absichtliche Fehler |

Die historischen Teile sind vereinfachte Lehrstücke mit eigenen Maßen, sofern die Datei nichts anderes sagt, keine Ersatzteile.

## Bilder mit Blender

```sh
blender -b -P blender/render_piece.py -- out/cube.stl out/cube.png steel
```

Blender dient nur der Anzeige. Es sieht das STL-Netz; gemessen wird am exakten Körper, aus dem auch die STEP-Datei stammt.

## Grenzen

- Bohrungen nur entlang x, y oder z. Keine Sweeps, Lofts, Blechteile, Baugruppen oder Toleranzen.
- Es entsteht kein G-Code. Die Werkzeugwege macht ein CAM-Programm aus der STEP-Datei.
- Die Prüfungen sind geometrische Faustregeln. Sie belegen weder Festigkeit noch, dass ein Teil auf einer bestimmten Maschine herstellbar ist.
- Volumen mit einer `trochoid` sind auf etwa 0,005 % genau; das ist eine Grenze der Integration im Geometriekern.

Änderungen: [CHANGELOG.md](CHANGELOG.md) (englisch). Lizenz: MIT.
