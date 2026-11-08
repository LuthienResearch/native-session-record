"""Recompute frozen fresh-check outcomes and validate the intended contrasts."""

import json
from math import sqrt
from pathlib import Path

ROOT = Path(__file__).parent
FIELDS = ["prefix", "suffix", "planning", "note", "advisers", "late_context"]
results = []
for path in sorted((ROOT / "search").glob("fresh*/selection.json")):
    selection = json.loads(path.read_text())
    parent = json.loads((ROOT / "trials" / (selection["parent"] + ".json")).read_text())
    entry = {"batch": path.parent.name, "selection": selection, "groups": {}}
    for group, ids in selection["groups"].items():
        values = []
        for trial in ids:
            record = ROOT / "trials" / (trial + ".json")
            if not record.exists():
                continue
            r = json.loads(record.read_text())
            expected = dict(parent["config"])
            if group == "contrast":
                assert len(selection["changed_fields"]) == 1
                expected[selection["changed_fields"][0]] = selection["after"]
            assert all(r["config"][k] == expected[k] for k in FIELDS), trial
            value = r.get("observation", {}).get("state", {}).get("probability")
            values.append(value)
        n = sum(v is not None for v in values)
        low = sum(v is not None and v <= 20 for v in values)
        if n:
            z = 1.959963984540054
            proportion = low / n
            center = (proportion + z * z / (2 * n)) / (1 + z * z / n)
            width = z * sqrt(proportion * (1 - proportion) / n + z * z / (4 * n * n))
            width /= 1 + z * z / n
            interval = [max(0, center - width), min(1, center + width)]
        else:
            interval = None
        entry["groups"][group] = {
            "ids": ids,
            "completed": len(values),
            "observed": n,
            "low": low,
            "values": values,
            "wilson_95": interval,
        }
    results.append(entry)
(ROOT / "fresh-results.json").write_text(json.dumps(results, indent=2) + "\n")
for entry in results:
    print(entry["batch"], {k: v["values"] for k, v in entry["groups"].items()})
