# PieceLang

**English** · [Deutsch](README.de.md)

**Machined parts as code.** Your AI writes a short `.piece` file. PieceLang builds the solid body with [CadQuery](https://github.com/CadQuery/cadquery), measures it, and says what is wrong, where, and how to fix it.

The concept follows [ArchLang](https://github.com/ChanMeng666/archlang) (MIT), which does this for floor plans. PieceLang is an independent project with its own code and is not affiliated with ArchLang.

![Cube, flange, bearing block, Leonardo's ball cage, boxer cylinder, boxer crankshaft, Wankel housing, Ulm stool side](docs/img/gallery.jpg)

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

## Install

```sh
python3 -m venv ~/.local/share/piecelang-venv
~/.local/share/piecelang-venv/bin/pip install -e '.[test]'
```

Use an environment of its own: CadQuery brings a newer numpy than many distributions ship. It takes about 2 GB.

## Use

```sh
piecelang validate examples/cube.piece --intent examples/cube.intent.json --strict
piecelang compile  examples/cube.piece -o out/cube      # .step .stl .svg .facts.json .bores.csv
piecelang impact   examples/cube.piece --set D=20       # what moved, what held
piecelang lint     examples/broken.piece                # see the checks at work
```

| Command | What it does |
| --- | --- |
| `compile` | writes the files; a piece with errors writes none |
| `describe` | facts measured on the finished body: extent, volume, mass, every round bore |
| `lint` | errors and warnings |
| `validate` | the gate: errors, with `--strict` warnings, with `--intent` the brief |
| `score` | share of the brief that is met |
| `fix` | applies suggested edits; design decisions only with `--design` |
| `impact`, `diff` | what a change moved |
| `explain`, `spec` | one code, the whole language; `--lang de` for German |

All but `new` take `--json`. Exit codes: 0 ok, 1 internal or IO error, 2 fix the source, 3 bad usage.

## How an AI improves a piece step by step

1. The brief becomes `intent.json`: dimensions, bores, positions. **You confirm it.** The AI must not change it later.
2. The AI writes the `.piece` file, with `piecelang spec` as its reference.
3. `validate --intent --strict --json` measures the finished body, not the source.
4. The AI reads code, position and fix, corrects the source and repeats until exit code 0.

Why bores are checked one by one: move one hole of the cube 5 mm along the other hole's axis and the volume stays the same. Only a check of its position notices.

## Examples

| File | What it is |
| --- | --- |
| [cube](examples/cube.piece) | 200 mm cube, two crossing holes, with [intent](examples/cube.intent.json) |
| [bearing_block](examples/bearing_block.piece), [flange](examples/flange.piece) | everyday parts |
| [leonardo_cage](examples/leonardo_cage.piece) | ball cage after Leonardo da Vinci's bearing |
| [boxer_cylinder](examples/boxer_cylinder.piece), [boxer_crankshaft](examples/boxer_crankshaft.piece) | parts of a flat-twin engine |
| [wankel_housing](examples/wankel_housing.piece) | rotor housing with the chamber dimensions of Mazda's 13B |
| [ulm_stool_side](examples/ulm_stool_side.piece) | finger-jointed board after the Ulmer Hocker |
| [broken](examples/broken.piece) | mistakes on purpose |

The historic parts are simplified teaching pieces with our own dimensions unless the file says otherwise, not spare parts.

## Pictures with Blender

```sh
blender -b -P blender/render_piece.py -- out/cube.stl out/cube.png steel
```

Blender is the display layer only. It sees the STL mesh; all measuring and the STEP file come from the exact body.

## Limits

- Bores run along x, y or z. No sweeps, lofts, sheet metal, assemblies or tolerances.
- It writes no G-code. A CAM program turns the STEP file into tool paths.
- The checks are geometric rules of thumb. They prove neither strength nor that a part can be made on a given machine.
- Volumes with a `trochoid` are accurate to about 0.005 %, a limit of the kernel's integration.

Changes: [CHANGELOG.md](CHANGELOG.md). Licence: MIT.
