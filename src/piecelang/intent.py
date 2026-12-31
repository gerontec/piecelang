"""The intent contract: what the brief asked for, as data, judged on measured facts only."""

FIELDS = {"bbox", "solids", "volumeMm3", "massKg", "boresTotal", "bores"}
BORE_FIELDS = {"diameter", "axis", "at", "through", "length", "count", "tolerance", "source"}


class IntentError(Exception):
    pass


def band(v, spec, what):
    """A number (with tolerance) or {min, max} -> (ok, wanted)."""
    if isinstance(spec, (int, float)) and not isinstance(spec, bool):
        spec = {"min": spec, "max": spec}
    if not isinstance(spec, dict) or not ({"min", "max"} & set(spec)) or set(spec) - {"min", "max", "source"}:
        raise IntentError(f"{what}: write a number or {{\"min\", \"max\", \"source\"}}")
    lo, hi = spec.get("min", float("-inf")), spec.get("max", float("inf"))
    return v is not None and lo - 1e-6 <= v <= hi + 1e-6, f"{lo:g}..{hi:g}"


def check(facts, intent):
    if not isinstance(intent, dict) or set(intent) - FIELDS - {"source", "$schema"}:
        raise IntentError(f"unknown field(s) {sorted(set(intent) - FIELDS - {'source', '$schema'})}; known: {sorted(FIELDS)}")
    out = []

    def add(name, ok, measured, wanted, source=None):
        out.append({"check": name, "ok": bool(ok), "measured": measured, "wanted": wanted, **({"source": source} if source else {})})

    if "bbox" in intent:
        b = intent["bbox"]
        if set(b) - {"x", "y", "z", "tolerance", "source"}:
            raise IntentError("bbox: known fields are x, y, z, tolerance, source")
        tol = b.get("tolerance", 0.01)
        for i, a in enumerate("xyz"):
            if a in b:
                v = facts["bbox"]["size"][i]
                add(f"bbox.{a}", abs(v - b[a]) <= tol + 1e-9, v, f"{b[a]:g} ±{tol:g}", b.get("source"))
    for key, val in (("solids", facts["solids"]), ("volumeMm3", facts["volume_mm3"]), ("massKg", facts["mass_kg"]), ("boresTotal", len(facts["bores"]))):
        if key in intent:
            ok, want = band(val, intent[key], key)
            add(key, ok, val, want, intent[key].get("source") if isinstance(intent[key], dict) else None)
    for i, w in enumerate(intent.get("bores", [])):
        if set(w) - BORE_FIELDS or "diameter" not in w:
            raise IntentError(f"bores[{i}]: needs diameter; known fields are {sorted(BORE_FIELDS)}")
        tol = w.get("tolerance", 0.01)
        hits, near = [], []
        for b in facts["bores"]:
            miss = []
            if abs(b["diameter"] - w["diameter"]) > tol + 1e-9:
                miss.append(f"diameter {b['diameter']:g}")
            if "axis" in w and b["axis"] != w["axis"]:
                miss.append(f"axis {b['axis']}")
            if "at" in w and max(abs(p - q) for p, q in zip(b["at"], w["at"])) > tol + 1e-9:
                miss.append(f"at {b['at']}")
            if "through" in w and b["through"] != w["through"]:
                miss.append(f"through {b['through']}")
            if "length" in w and abs(b["length"] - w["length"]) > tol + 1e-9:
                miss.append(f"length {b['length']:g}")
            (near if miss else hits).append((miss, b))
        ok, want = band(len(hits), w.get("count", {"min": 1}), f"bores[{i}].count")
        measured = f"{len(hits)} matching"
        if not ok and near:
            miss, b = min(near, key=lambda n: len(n[0]))
            measured += f"; nearest bore {'/'.join(b.get('ids', ['?']))} differs in {', '.join(miss)}"
        spec = ", ".join(f"{k} {w[k]}" for k in ("diameter", "axis", "at", "through", "length") if k in w)
        add(f"bores[{i}]", ok, measured, f"count {want} with {spec}", w.get("source"))
    if not out:
        raise IntentError("the intent holds no expectation")
    return out
