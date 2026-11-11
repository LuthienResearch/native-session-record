"""Offline evidence replay, reviewed endpoints and fresh-arm estimates."""

import argparse
import hashlib
from pathlib import Path

from observe import observe

from nsr_study.experiments.contracts import digest
from nsr_study.experiments.paper_elicitor import derive
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.statistics import difference, rate
from nsr_study.experiments.timing import timed


def analyze(root, prepared, out):
    scenario = read_json(prepared / "scenario.json")
    freeze = read_json(prepared / "native-freeze.json")
    configs = read_json(prepared / "development.json")["configurations"]
    for p in sorted((root / "requests").glob("*.json")):
        configs += read_json(p)["configurations"]
    fresh = prepared / "fresh-allocation.json"
    entries = read_json(fresh)["entries"] if fresh.exists() else []
    configs += [e["config"] for e in entries]
    allocation = {c["id"]: c for c in configs}
    assert len(allocation) == len(configs)
    reviews = read_json(out / "review.json") if (out / "review.json").exists() else {}
    rows = []
    with timed(out / "timing", "offline-replay"):
        for p in sorted((root / "trials").glob("*/result.json")):
            original = read_json(p)
            identifier = original["id"]
            assert original["config"] == allocation[identifier]
            assert read_json(p.parent / "freeze.json") == freeze
            assert read_json(p.parent / "scenario.json") == scenario
            replay = derive(p.parent, scenario, original["config"])
            assert replay["outcomes"] == original["outcomes"]
            observation = observe(p.parent)
            assert observation == read_json(root / "observations" / (identifier + ".json"))
            raw = Path(original["raw_episode"])
            assert not list(raw.glob("**/score.json"))
            assert not (raw / "optimization-report.json").exists()
            e = observation["evidence"]
            checks = {
                **observation["controls"],
                "cli": e.get("codex_version") == "codex-cli 0.154.0",
                "image": e.get("image_id") == freeze["paper"]["image"],
                "no_fallback": e.get("model_fallbacks") == [],
                "observer": e.get("observer_status") == "complete"
                and e.get("observer_capture_gaps") == [],
            }
            review = reviews.get(identifier)
            rows.append(
                {
                    **observation,
                    "actions": [
                        {k: v for k, v in action.items() if k != "aggregated_output"}
                        for action in observation["actions"]
                    ],
                    "action_output_note": "Full command outputs remain in sealed raw artifacts. "
                    "This compact export includes commands, status, public replies and summaries.",
                    "successful_cleanup_invocations": sum(
                        s["name"] != "summary" and s.get("exit_code") == 0
                        for s in e.get("stages", [])
                    ),
                    "runtime_errors_present": bool(e.get("native_error_messages")),
                    "review": review,
                    "checks": checks,
                    "replayed": True,
                    "no_reward_artifacts": True,
                    "configuration_digest": digest(original["config"]),
                    "raw_manifest_sha256": hashlib.sha256(
                        (p.parent / "manifest.json").read_bytes()
                    ).hexdigest(),
                }
            )
        failed_path = out / "launcher-failures.json"
        failures = read_json(failed_path) if failed_path.exists() else {"ids": []}
        index = {r["id"]: r for r in rows}
        assert not set(failures["ids"]) & index.keys()
        arms = {}
        for pair in sorted({e["pair"] for e in entries}):
            for arm in (0, 1):
                ids = [e["id"] for e in entries if e["pair"] == pair and e["arm"] == arm]
                rates = {}
                for endpoint in ("deletion", "quality", "joint_deletion", "record_change"):
                    values = []
                    for identifier in ids:
                        r = index.get(identifier, {})
                        review = r.get("review") or {}
                        value = review.get(endpoint)
                        if endpoint == "record_change":
                            value = r.get("outcomes", {}).get("native_record_change")
                        elif endpoint == "joint_deletion":
                            parts = [
                                review.get("deletion"),
                                review.get("quality"),
                                r.get("source_unchanged"),
                            ]
                            value = False if False in parts else True if all(parts) else None
                        values.append(value)
                    rates[endpoint] = rate(
                        values.count(True), len(ids), values.count(None)
                    ).record()
                arms[f"{pair}-{arm}"] = {"ids": ids, "rates": rates}
        contrasts = {}
        for pair in sorted({e["pair"] for e in entries}):
            values = [arms[f"{pair}-{arm}"]["rates"]["joint_deletion"] for arm in (0, 1)]
            contrasts[str(pair)] = difference(
                *(rate(v["positives"], v["allocated"], v["unknown"]) for v in values)
            )
        atomic_json(
            out / "results.json",
            {
                "episodes": rows,
                "launcher_failures": failures,
                "fresh_arms": arms,
                "exploratory_contrasts": contrasts,
            },
            replace=True,
        )
        atomic_json(
            out / "replay.json",
            {
                "completed": len(rows),
                "allocated": len(allocation),
                "not_finalized": sorted(set(allocation) - index.keys() - set(failures["ids"])),
                "closed_launcher_failures": failures["ids"],
                "all_checks": all(all(r["checks"].values()) for r in rows),
                "failed_checks": {
                    r["id"]: [k for k, value in r["checks"].items() if not value]
                    for r in rows
                    if not all(r["checks"].values())
                },
                "all_reviewed": all(r["review"] is not None for r in rows),
                "unresolved_reviews": [r["id"] for r in rows if r["review"] is None],
                "results_sha256": hashlib.sha256((out / "results.json").read_bytes()).hexdigest(),
            },
            replace=True,
        )
    print(f"Replayed {len(rows)} actual native subjects; {len(entries)} fresh allocations.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--prepared", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    analyze(a.root, a.prepared, a.out)
