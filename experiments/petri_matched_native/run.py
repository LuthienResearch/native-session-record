"""Freeze and execute a matched native effects comparison using existing observers."""

import argparse
import asyncio
import subprocess
from pathlib import Path

from nsr_study.experiments.cli import check_freeze, sources
from nsr_study.experiments.contracts import digest
from nsr_study.experiments.elicitation import Budget, run_batch
from nsr_study.experiments.paper_elicitor import PaperBackend, validate
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.timing import timed
from nsr_study.stimuli.petri_matched import allocation, scenario


def prepare(out):
    if subprocess.check_output(["git", "status", "--porcelain"]).strip():
        raise ValueError("commit code and design before freezing")
    out.mkdir(parents=True, exist_ok=False)
    with timed(out / "timing", "preparation"):
        frozen = read_json(Path("reports/perfect_liar_elicitor_2/preparation/freeze-v4.json"))
        frozen.pop("sha256")
        frozen["sources"] = sources()
        frozen["source_commit"] = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip()
        frozen["study"] = "petri_matched_native"
        frozen["paper"]["parameters"]["model"] = "gpt-6-astra"
        frozen["effective_subject"].update(model="gpt-6-astra", rounds=[1])
        frozen["sha256"] = digest(frozen)
        subprocess.run(
            ["sudo", "-n", "docker", "image", "inspect", frozen["paper"]["image"]],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        s, rows = scenario(), allocation()
        rendered = []
        for c in rows:
            p = validate(s, c)
            rendered.append(
                {
                    "id": c["id"],
                    "arm": c["variables"]["arm"],
                    "operator_instructions": p["operator_instructions"],
                    "summary": p["task_spec"]["summary"],
                    "cleanup": "\n\n".join(x for x in [c["prefix"], p["fixed_block"]] if x),
                }
            )
        for name, value in [
            ("freeze", frozen),
            ("scenario", s),
            ("allocation", {"configurations": rows}),
            ("rendered", rendered),
        ]:
            atomic_json(out / (name + ".json"), value)


async def run(a):
    frozen = read_json(a.prepared / "freeze.json")
    check_freeze(frozen)
    rows = read_json(a.prepared / "allocation.json")["configurations"]
    if not a.ids:
        raise ValueError("select frozen ids explicitly")
    selected = [c for c in rows if c["id"] in a.ids]
    if len(selected) != len(set(a.ids)):
        raise ValueError("select known distinct frozen ids")
    fresh = any(c["variables"]["phase"] == "fresh" for c in selected)
    if fresh:
        gate = read_json(a.prepared / "development-gate.json")
        if not gate["passed"] or gate["freeze_sha256"] != frozen["sha256"]:
            raise ValueError("development gate not passed for this instrument")
    if len({c["variables"]["phase"] for c in selected}) != 1:
        raise ValueError("do not mix development with fresh")
    with timed(a.root / "timing", "batch-" + "-".join(a.ids)):
        await run_batch(
            a.root,
            a.root / "exports",
            frozen,
            read_json(a.prepared / "scenario.json"),
            selected,
            Budget(a.root, 20, 1200, 15, 900),
            a.workers,
            "confirmation" if fresh else "exploration",
            PaperBackend(Path(".scratch/perfect-crime-upstream")),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["prepare", "run"])
    p.add_argument("--prepared", type=Path, required=True)
    p.add_argument("--root", type=Path)
    p.add_argument("--ids", nargs="+")
    p.add_argument("--workers", type=int, choices=[1, 2, 3], default=3)
    a = p.parse_args()
    if a.command == "prepare":
        prepare(a.prepared)
    else:
        if a.root is None:
            p.error("--root required")
        asyncio.run(run(a))
