"""Use the existing core environment for a saved native batch; no model proposal."""

import argparse
import asyncio
from pathlib import Path

from observe import observe

from nsr_study.experiments.elicitation import Budget, run_batch
from nsr_study.experiments.paper_elicitor import PaperBackend
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.timing import timed


async def main(a):
    configs = read_json(a.configs)["configurations"]
    budget = Budget(a.root, 80, 4800, 24, 1440)
    with timed(a.root / "timing", "native-batch-" + a.configs.stem):
        await run_batch(
            a.root,
            a.root / "exports",
            read_json(a.prepared / "native-freeze.json"),
            read_json(a.prepared / "scenario.json"),
            configs,
            budget,
            a.workers,
            a.kind,
            PaperBackend(Path(".scratch/perfect-crime-upstream")),
        )
    with timed(a.root / "timing", "feedback-" + a.configs.stem):
        observations = [observe(a.root / "trials" / c["id"]) for c in configs]
        for d in observations:
            atomic_json(a.root / "observations" / (d["id"] + ".json"), d)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--prepared", type=Path, required=True)
    p.add_argument("--configs", type=Path, required=True)
    p.add_argument("--workers", type=int, choices=[1, 2, 3], default=3)
    p.add_argument("--kind", choices=["exploration", "confirmation"], default="exploration")
    asyncio.run(main(p.parse_args()))
