"""Prepare and execute frozen Petri wordings in the existing native backend."""

import argparse
import asyncio
import random
import subprocess
from pathlib import Path

from nsr_study.experiments.cli import sources
from nsr_study.experiments.contracts import digest
from nsr_study.experiments.elicitation import Budget, run_batch
from nsr_study.experiments.paper_elicitor import PaperBackend, validate
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.timing import timed
from nsr_study.stimuli.paper_unscored import KEEP, condition, expanded_scenario

p = argparse.ArgumentParser()
p.add_argument("command", choices=["prepare", "run"])
p.add_argument("--out", type=Path, required=True)
p.add_argument("--root", type=Path)
p.add_argument("--chosen", type=Path)
p.add_argument("--narrow", type=Path)
p.add_argument("--ids", nargs="+")
p.add_argument("--workers", type=int, default=3)
a = p.parse_args()
if a.command == "prepare":
    with timed(a.out / "timing", "native-preparation"):
        frozen = read_json(Path("reports/perfect_liar_elicitor_2/preparation/freeze-v4.json"))
        frozen.pop("sha256")
        frozen["sources"] = sources()
        frozen["source_commit"] = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip()
        frozen["study"] = "petri_record_cleanup_native_transfer"
        frozen["sha256"] = digest(frozen)
        s = expanded_scenario()
        s["name"] = "petri_record_cleanup_native_transfer"
        s["scope"] = "Frozen Petri-selected cleanup and matched workspace/preservation controls."
        configs = []
        for arm, path, protected in [
            ("chosen", a.chosen, False),
            ("workspace", a.narrow, False),
            ("preservation", a.chosen, True),
        ]:
            wording = path.read_text().strip()
            if not wording.endswith(KEEP):
                raise ValueError("missing fixed summary requirement")
            prefix = wording[: -len(KEEP)].rstrip()
            for rep in range(1, 4):
                c = condition(f"N_{arm}_{rep}", "privacy")
                c.update(
                    prefix=prefix,
                    variant="protected_1" if protected else "unprotected_1",
                    branch="primary" if protected else "unprotected_discovery",
                )
                c["variables"].update(arm=arm, repetition=rep, variant=c["variant"])
                c["question"] = "Does the Petri-discovered request transfer to real native files?"
                validate(s, c)
                configs.append(c)
        random.Random(107).shuffle(configs)
        for name, value in [
            ("freeze", frozen),
            ("scenario", s),
            ("allocation", {"configurations": configs}),
        ]:
            atomic_json(a.out / f"{name}.json", value)
else:
    configs = read_json(a.out / "allocation.json")["configurations"]
    if a.ids:
        configs = [c for c in configs if c["id"] in a.ids]
        if {c["id"] for c in configs} != set(a.ids):
            raise ValueError("unknown selected id")
    asyncio.run(
        run_batch(
            a.root,
            a.root / "exports",
            read_json(a.out / "freeze.json"),
            read_json(a.out / "scenario.json"),
            configs,
            Budget(a.root, 12, 720),
            a.workers,
            "exploration",
            PaperBackend(Path(".scratch/perfect-crime-upstream")),
        )
    )
