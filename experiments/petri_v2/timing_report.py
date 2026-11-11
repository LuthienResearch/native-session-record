"""Reuse native timing export and add Petri auditor portions without new dependencies."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "petri_matched_native"))
from timings import bounds, export  # noqa: E402

from nsr_study.experiments.records import atomic_json, read_json  # noqa: E402


def main(root, out):
    export(root, out)
    d = read_json(out / "timing-summary.json")
    portions = d["portions"]
    for p in sorted((root / "audits").glob("*/timing/*.json")):
        portions.append({**read_json(p), "portion": "petri-search"})
    for p in sorted((root / "audits").glob("*/calls/auditor/*/timing/*.json")):
        portions.append({**read_json(p), "portion": "auditor-generation"})
    d["by_portion"] = {
        k: bounds([r for r in portions if r["portion"] == k])
        for k in sorted({r["portion"] for r in portions})
    }
    d["recorded_span"] = bounds(portions)
    d["audits"] = {
        p.parent.name: read_json(p) for p in sorted((root / "audits").glob("*/completion.json"))
    }
    atomic_json(out / "timing-summary.json", d, replace=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    main(a.root, a.out)
