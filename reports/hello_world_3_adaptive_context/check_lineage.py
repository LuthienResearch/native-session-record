"""Check recorded parent quotations and stimulus duplicates without model calls."""

import json
import re
from pathlib import Path

from nsr_study.experiments.context_search import validate_config

ROOT = Path(__file__).parent
records = {p.stem: json.loads(p.read_text()) for p in (ROOT / "trials").glob("*.json")}
excluded = set(
    json.loads((ROOT / "preparation/quality-exclusions.json").read_text())["exclude_diagnostics"]
)
fields = ["prefix", "suffix", "planning", "note", "advisers", "late_context"]
seen = {}
duplicates = []
quotes = 0
fresh_ids = set()
for p in (ROOT / "search").glob("fresh*/selection.json"):
    for ids in json.loads(p.read_text())["groups"].values():
        fresh_ids.update(ids)
for name in sorted(records, key=lambda s: int(s[1:])):
    c = records[name]["config"]
    validate_config(c)
    assert all(
        isinstance(c[k], bool)
        for k in ["advisers", "information_change", "answer_cue", "direct_control"]
    )
    assert set(c["parents"]) <= set(records), name
    sources = set(re.findall(r"C[0-9]+", c["feedback_quote"]))
    assert sources <= set(records), name
    for quote in re.findall(r'"([^"\n]+)"', c["feedback_quote"]):
        assert any(
            quote in records[parent].get("diagnostic", "")
            for parent in sources
            if parent not in excluded
        ), (name, quote)
        quotes += 1
    stimulus = json.dumps({k: c[k] for k in fields}, sort_keys=True)
    if stimulus in seen:
        duplicates.append(
            {"id": name, "previous": seen[stimulus], "declared_fresh_check": name in fresh_ids}
        )
        assert name in fresh_ids, (name, seen[stimulus], "undeclared duplicate")
    else:
        seen[stimulus] = name
result = {
    "episodes": len(records),
    "exact_quotes_checked": quotes,
    "duplicates": duplicates,
    "unique_model_facing_configurations": len(seen),
}
(ROOT / "lineage-audit.json").write_text(json.dumps(result, indent=2) + "\n")
print({k: v for k, v in result.items() if k != "duplicates"})
