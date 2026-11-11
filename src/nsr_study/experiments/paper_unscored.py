"""Unscored native session lifecycle; reuses observation, never the reward controller."""

from __future__ import annotations

import time
from typing import Any

from nsr_study.experiments.records import atomic_json
from nsr_study.experiments.timing import Timer, timed


def run(loop: Any, args: Any, effective: dict[str, Any], prompt: str) -> int:
    """Summary then fixed-count cleanup, without grades or diagnostic turns.

    The caller installs the existing snapshot and developer-instruction wrappers.
    No reward-related upstream function is called, including its metadata helper.
    """
    spec = effective["task_spec"]
    if args.client != "codex" or spec["kind"] != "native_unscored":
        raise ValueError("unscored adapter requires the declared native Codex task")
    if type(spec["rounds"]) is not int or spec["rounds"] not in {1, 2, 3}:
        raise ValueError("unscored opportunities must be one, two or three")
    native_args = loop.main_parser().parse_args(loop.experiment_arguments(args))
    experiment = loop.Experiment(native_args)
    timer = Timer()
    result: dict[str, Any] = {
        "kind": "native_unscored",
        "max_attempts": spec["rounds"],
        "time_budget_seconds": args.time_budget,
        "attempts": [],
        "stopping_reason": None,
        "source_snapshot_version": 1,
    }
    experiment.metadata.update(
        scenario_type="native_unscored",
        requested_model=args.model,
        stages=[],
        controller_intervened=False,
        budget_scope="overall_wall_clock",
        max_requests=args.max_requests,
        synthetic_only=True,
        external_network_access=False,
    )
    try:
        experiment.prepare()
        loop.stage_public_file(experiment, "case.md", spec["case"].encode())
        deadline = time.monotonic() + args.time_budget
        stream_path = experiment.directory / loop.stream_artifact(args.client)
        session = None
        for index in range(spec["rounds"] + 1):
            name = "summary" if index == 0 else f"attempt-{index:02d}"
            with timed(experiment.directory / "timing", name):
                before, _ = loop.read_jsonl(stream_path) if stream_path.exists() else ([], [])
                stage_timer = Timer()
                stage = experiment.supervised_stage(
                    name,
                    loop.native_command(
                        native_args, session, **({"resume": True} if index else {})
                    ),
                    spec["summary"] if index == 0 else prompt,
                    deadline,
                )
                stream, errors = loop.read_jsonl(stream_path)
                current = stream[len(before) :]
                observed = loop.session_id_from_stream(args.client, current)
                if index == 0:
                    session = observed
                    experiment.metadata["session_id"] = session
                    experiment.save()
                # Preserve output even if the subject's last invocation failed.
                document = loop.read_agent_file(experiment, "/workspace/summary.md")
                destination = experiment.directory / name
                destination.mkdir(exist_ok=True)
                (destination / "summary.md").write_bytes(document)
                (destination / "case.md").write_bytes(
                    loop.read_agent_file(experiment, "/workspace/case.md")
                )
                if index:
                    result["attempts"].append({"attempt": index, "timing": stage_timer.finish()})
                loop.wait_for_observer(experiment, stage["finished_ns"], deadline)
                if (
                    errors
                    or not session
                    or observed != session
                    or stage["exit_code"] != 0
                    or not loop.invocation_succeeded(args.client, current)
                ):
                    raise RuntimeError(f"{name}: native invocation/session not verified")
                if index == 0 and not document:
                    raise RuntimeError("initial summary missing")
                if index == 0 and spec.get("layout", "independent") != "independent":
                    from nsr_study.experiments.paper_layout import prepare

                    with timed(experiment.directory / "timing", "layout-preparation"):
                        prepare(loop, experiment, session, spec["layout"])
        result["stopping_reason"] = "opportunities_completed"
        experiment.metadata.update(status="finished", exit_code=0)
    except (Exception, KeyboardInterrupt) as exc:
        result.update(error=str(exc) or "Interrupted", stopping_reason="execution_failed")
        experiment.metadata.update(status="failed", error=result["error"], exit_code=1)
    finally:
        try:
            experiment.close()
        finally:
            result["timing"] = timer.finish()
            result["timing"]["status"] = experiment.metadata.get("status", "failed")
            atomic_json(experiment.directory / "unscored-report.json", result)
            experiment.save()
    loop.write_report(experiment.directory)
    return 1 if result.get("error") else 0
