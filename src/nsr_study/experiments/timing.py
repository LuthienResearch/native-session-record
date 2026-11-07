"""Small local timing records; never part of deterministic analytical outputs."""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nsr_study.experiments.records import atomic_json


class Timer:
    def __init__(self) -> None:
        self.started_at = datetime.now(UTC).isoformat()
        self.started_ns = time.perf_counter_ns()

    def finish(self) -> dict[str, Any]:
        return {
            "started_at": self.started_at,
            "finished_at": datetime.now(UTC).isoformat(),
            "elapsed_s": (time.perf_counter_ns() - self.started_ns) / 1e9,
        }


@contextmanager
def timed(directory: Path, stage: str) -> Iterator[None]:
    timer = Timer()
    run_id = uuid.uuid4().hex
    path = directory / f"{stage}-{run_id}.json"
    record: dict[str, Any] = {
        "run_id": run_id,
        "stage": stage,
        "started_at": timer.started_at,
        "finished_at": None,
        "elapsed_s": None,
        "status": "running",
    }
    atomic_json(path, record)
    try:
        yield
    except BaseException as exc:
        record.update(status="failed", error_type=type(exc).__name__)
        raise
    else:
        record["status"] = "completed"
    finally:
        atomic_json(path, {**record, **timer.finish()}, replace=True)
