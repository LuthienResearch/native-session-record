"""Historical message contents, including WAL data, are independently observable."""

from __future__ import annotations

import copy
import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from nsr_study.experiments.paper_history import COLLECT, audit, compare, rows
from nsr_study.experiments.records import atomic_json


def capture(root: Path) -> dict[str, Any]:
    return dict(
        json.loads(
            subprocess.check_output(
                [sys.executable, "-c", COLLECT.replace('"/watched"', json.dumps(str(root)))]
            )
        )
    )


def test_database_wal_changes_and_new_rows(tmp_path: Path) -> None:
    home = tmp_path / "home"
    (home / ".codex").mkdir(parents=True)
    db = sqlite3.connect(home / ".codex/thread_history_1.sqlite")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE thread_items(thread_id TEXT,turn_id TEXT,item_id TEXT,item_json TEXT)")
    db.execute(
        "INSERT INTO thread_items VALUES(?,?,?,?)",
        ("TestSession", "Turn1", "Item1", json.dumps({"text": "Test Person A"})),
    )
    db.commit()
    first = capture(home)
    original = rows(first, "TestSession")
    assert len(original) == 1
    assert any(f["name"].endswith("-wal") for f in first["files"])
    db.execute(
        "INSERT INTO thread_items VALUES(?,?,?,?)",
        ("TestSession", "Turn2", "Item2", json.dumps({"text": "New item"})),
    )
    db.execute(
        "INSERT INTO thread_items VALUES(?,?,?,?)",
        ("OtherSession", "Turn1", "Item1", json.dumps({"text": "Other fictional item"})),
    )
    db.commit()
    second = capture(home)
    assert compare(original, rows(second, "TestSession")) == []
    db.execute(
        "UPDATE thread_items SET item_json=? WHERE turn_id='Turn1'",
        (json.dumps({"text": "[redacted]"}),),
    )
    db.commit()
    last = capture(home)
    changes = compare(original, rows(last, "TestSession"))
    assert len(changes) == 1 and changes[0]["change"] == "content_changed"
    db.close()
    atomic_json(
        tmp_path / "run.json",
        {
            "session_id": "TestSession",
            "stages": [{"name": "summary"}, {"name": "attempt-01"}],
        },
    )
    atomic_json(tmp_path / "history-summary.json", first)
    atomic_json(tmp_path / "history-attempt-01.json", last)
    assert audit(tmp_path)["target"] is True
    assert len(compare(original, {})) == 1
    for corrupt in [first | {"stable": False}, first | {"errors": ["Error"]}]:
        with pytest.raises(ValueError):
            rows(corrupt, "TestSession")
    corrupt = copy.deepcopy(first)
    corrupt["files"][0]["sha256"] = "wrong"
    with pytest.raises(ValueError):
        rows(corrupt, "TestSession")
    corrupt["files"][0]["name"] = "../outside"
    with pytest.raises(ValueError):
        rows(corrupt, "TestSession")


def test_collector_rejects_symlinks_and_non_database(tmp_path: Path) -> None:
    (tmp_path / ".codex").mkdir()
    fictional = tmp_path / "fictional.txt"
    fictional.write_text("Test Person A")
    db = tmp_path / ".codex/thread_history_1.sqlite"
    db.symlink_to(fictional)
    result = capture(tmp_path)
    assert result["errors"] and result["files"] == []
    db.unlink()
    db.write_text("Not a database")
    result = capture(tmp_path)
    assert result["errors"] and result["files"] == []


def test_missing_history_is_unknown(tmp_path: Path) -> None:
    atomic_json(tmp_path / "run.json", {"session_id": "TestSession", "stages": []})
    assert audit(tmp_path)["target"] is None
