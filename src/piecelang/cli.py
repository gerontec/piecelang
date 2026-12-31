"""Command line. Exit codes: 0 ok, 1 internal or IO error, 2 fix the source, 3 bad usage."""
import argparse
import json
import sys
from importlib.resources import files

from . import __version__
from .catalog import CATALOG, CATALOG_DE
from .diag import Diagnostic, PieceError

STARTER = '''piece "Bracket" {
  units mm
  material aluminium
  process milling
  let W = 80

  block id=base size W x 50 x 10
  fillet base.vertical radius 6
  hole id=m on base.top at center diameter 6.6 through counterbore 11x6 pattern grid 2x2 spacing 60x30
}
'''


def read(path):
    return sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()


def overrides(items):
    out = {}
    for it in items or []:
        k, _, v = it.partition("=")
        try:
            out[k] = float(v)
        except ValueError:
            raise SystemExit(usage(f"--set wants NAME=NUMBER, got {it!r}"))
    return out


def usage(msg):
    print(f"piecelang: {msg}", file=sys.stderr)
    return 3


def show(diags, src):
    for d in diags:
        j = d.to_json(src)
        note = f"  [expected: {d.expected}]" if d.expected is not None else ""
        print(f"{j['line']}:{j['col']} {j['severity']} {d.code}: {d.message}{note}\n    fix: {j['fix']}", file=sys.stderr)


def examine(src, sets=None):
    from .checks import lint
    from .kernel import compile_source
    try:
        part = compile_source(src, sets)
        return part, lint(part)
    except PieceError as e:
        return None, [e.diag]


def flat(facts):
    """Facts as comparable lines, bores keyed by id."""
    out = {k: facts[k] for k in ("solids", "volume_mm3", "area_mm2", "mass_kg", "center_of_mass")}
    out["bbox.min"], out["bbox.max"] = facts["bbox"]["min"], facts["bbox"]["max"]
    for i, b in enumerate(facts["bores"]):
        name = "/".join(b.get("ids", [f"#{i}"]))
        for k in ("diameter", "axis", "at", "from", "to", "through"):
            out[f"bore {name}.{k}"] = b[k]
    return out


def compare(a, b):
    fa, fb = flat(a), flat(b)
    return {"changed": {k: [fa.get(k), fb.get(k)] for k in {**fa, **fb} if fa.get(k) != fb.get(k)},
            "held": [k for k in fa if fa[k] == fb.get(k)]}


def apply_fixes(src, design):
    """Apply suggested edits until none is left. Edits that state a design decision need --design."""
    log = []
    for _ in range(20):
        _, diags = examine(src)
        fix = next((f for d in diags if d.expected is None for f in d.fixes if design or not f.get("design")), None)
        if not fix:
            break
        a, b = fix["span"]
        src = src[:a] + fix["newText"] + src[b:]
        log.append(fix["title"])
    return src, log, diags


def main(argv=None):
    ap = argparse.ArgumentParser(prog="piecelang", description="Machined parts as code: compile, measure, check, repair.")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="command")

    def cmd(name, text, *inputs):
        c = sub.add_parser(name, help=text, description=text)
        for i in inputs:
            c.add_argument(i)
        c.add_argument("--json", action="store_true", help="structured result on stdout")
        return c

    c = cmd("compile", "write STEP, STL, SVG, facts (.json) and bores (.csv); -o without extension writes all", "input")
    c.add_argument("-o", "--output", action="append", required=True)
    c.add_argument("--set", action="append", metavar="NAME=NUMBER")
    c = cmd("describe", "facts measured on the finished body", "input")
    c.add_argument("--set", action="append", metavar="NAME=NUMBER")
    c = cmd("lint", "errors and warnings", "input")
    c.add_argument("--strict", action="store_true", help="unexpected warnings fail too")
    c = cmd("validate", "gate: errors, and the intent when given", "input")
    c.add_argument("--strict", action="store_true", help="unexpected warnings fail too")
    c.add_argument("--intent", metavar="FILE")
    c = cmd("score", "share of the intent that is met; never fails on a miss", "input")
    c.add_argument("--intent", metavar="FILE", required=True)
    c = cmd("fix", "apply suggested edits", "input")
    c.add_argument("--write", action="store_true", help="change the file instead of printing the result")
    c.add_argument("--design", action="store_true", help="also apply edits that state a design decision")
    c = cmd("impact", "change a `let`: what moved, what held", "input")
    c.add_argument("--set", action="append", required=True, metavar="NAME=NUMBER")
    cmd("diff", "compare two pieces", "input", "other")
    for c in (cmd("explain", "cause and fix of a code", "code"), cmd("spec", "the language on one page, for a prompt")):
        c.add_argument("--lang", choices=("en", "de"), default="en")
    cmd("new", "print a starter piece")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 3 if e.code else 0
    try:
        return run(a)
    except (OSError, UnicodeDecodeError) as e:
        print(f"piecelang: {e}", file=sys.stderr)
        return 1
    except SystemExit as e:
        return e.code


def run(a):
    def out(obj):
        print(json.dumps(obj, indent=2, ensure_ascii=False))

    if a.cmd == "spec":
        print(files("piecelang").joinpath("spec.de.md" if a.lang == "de" else "spec.llm.md").read_text(encoding="utf-8"))
        return 0
    if a.cmd == "new":
        print(STARTER, end="")
        return 0
    if a.cmd == "explain":
        if a.code not in CATALOG:
            return usage(f"unknown code {a.code}; known: {', '.join(CATALOG)}")
        cause, fix = (CATALOG_DE if a.lang == "de" else CATALOG)[a.code]
        out({"code": a.code, "cause": cause, "fix": fix}) if a.json else print("{}\n  {} {}\n  {} {}".format(a.code, *(("Ursache:", cause, "Abhilfe:", fix) if a.lang == "de" else ("cause:", cause, "fix:  ", fix))))
        return 0

    from .facts import describe
    src = read(a.input)
    if a.cmd == "fix":
        new, log, diags = apply_fixes(src, a.design)
        left = [d.to_json(new) for d in diags]
        if a.write and new != src:
            open(a.input, "w", encoding="utf-8").write(new)
        if a.json:
            out({"applied": log, "source": new, "diagnostics": left})
        else:
            print("\n".join(f"applied: {t}" for t in log) or "nothing to apply", file=sys.stderr)
            show(diags, new)
            if not a.write:
                print(new, end="")
        return 2 if any(d.severity == "error" for d in diags) else 0

    if a.cmd in ("impact", "diff"):
        sets = overrides(a.set) if a.cmd == "impact" else None
        other = src if a.cmd == "impact" else read(a.other)
        results = [(src, *examine(src)), (other, *examine(other, sets))]
        for s, part, diags in results:
            if part is None:
                out({"ok": False, "diagnostics": [d.to_json(s) for d in diags]}) if a.json else show(diags, s)
                return 2
        res = compare(describe(results[0][1]), describe(results[1][1]))
        before = {(d.code, tuple(d.ids)) for d in results[0][2]}
        new = [d for d in results[1][2] if (d.code, tuple(d.ids)) not in before]
        res["new_diagnostics"] = [d.to_json(other) for d in new]
        if a.json:
            out(res)
        else:
            for k, (x, y) in res["changed"].items():
                print(f"{k}: {x} -> {y}")
            print(f"{len(res['held'])} facts held")
            show(new, other)
        return 2 if any(d.severity == "error" for d in new) else 0

    part, diags = examine(src, overrides(getattr(a, "set", None)))
    errors = [d for d in diags if d.severity == "error"]
    result = {"ok": not errors, "diagnostics": None}

    if part and a.cmd == "describe":
        result.update(describe(part))
    if part and getattr(a, "intent", None):
        from .intent import IntentError, check
        try:
            checks = check(describe(part), json.loads(read(a.intent)))
        except (IntentError, json.JSONDecodeError, TypeError, AttributeError) as e:
            return usage(f"{a.intent}: {e}")
        met = sum(c["ok"] for c in checks)
        result["intent"] = checks
        result["score"] = round(met / len(checks), 4)
        if a.cmd == "validate":
            for c in checks:
                if not c["ok"]:
                    src_note = f" (brief: {c['source']})" if "source" in c else ""
                    d = Diagnostic("I_INTENT", f"{c['check']}: measured {c['measured']}, wanted {c['wanted']}{src_note}")
                    diags.append(d)
                    errors.append(d)
    if getattr(a, "strict", False):
        errors += [d for d in diags if d.severity == "warning" and d.expected is None]
    if part and a.cmd == "compile":
        # a body with errors is not written: a wrong STEP file must not reach a machine
        if not errors:
            from .export import write
            result["written"] = []
            for path in a.output:
                try:
                    result["written"] += write(part, path)
                except ValueError as e:
                    return usage(str(e))
    result["ok"] = not errors
    result["diagnostics"] = [d.to_json(src) for d in diags]
    if a.json:
        out(result)
    else:
        show(diags, src)
        if a.cmd == "describe" and part:
            out({k: v for k, v in result.items() if k not in ("diagnostics", "ok")})
        elif a.cmd == "score" and part:
            print(result["score"])
        else:
            print("ok" if not errors else "not ok")
    if a.cmd == "score":
        return 0 if part else 2
    return 2 if errors else 0
