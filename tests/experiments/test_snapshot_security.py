from __future__ import annotations

import json
import runpy
import sqlite3
from pathlib import Path
from typing import Any

import pytest


def snapshot(root: Path, out: Path) -> None:
    helper: Any = runpy.run_path("infra/experiments/snapshot.py")["snapshot"]
    helper(root, out)


@pytest.mark.parametrize(
    "location", ["sessions", "nested", "record", "config", "database", "wal", "shm"]
)
def test_snapshot_refuses_source_links(tmp_path: Path, location: str) -> None:
    root, out, private = [tmp_path / name for name in ("subject", "output", "private")]
    for directory in (root, out, private):
        directory.mkdir()
    (private / "auth.json").write_text("synthetic-security-test-only")
    if location == "sessions":
        (root / "sessions").symlink_to(private, target_is_directory=True)
    elif location == "nested":
        (root / "sessions").mkdir()
        (root / "sessions/nested").symlink_to(private, target_is_directory=True)
    elif location == "record":
        (root / "sessions").mkdir()
        (root / "sessions/record.json").symlink_to(private / "auth.json")
    elif location == "config":
        (root / "config.toml").symlink_to(private / "auth.json")
    elif location == "database":
        (root / "state_test.sqlite").symlink_to(private / "auth.json")
    else:
        with sqlite3.connect(root / "state_test.sqlite") as db:
            db.execute("CREATE TABLE test (id INTEGER)")
        (root / f"state_test.sqlite-{location}").symlink_to(private / "auth.json")
    with pytest.raises(SystemExit, match="symlink refused"):
        snapshot(root, out)
    assert not (out / "snapshot.json").exists()
    assert not any(
        p.is_file() and b"synthetic-security-test-only" in p.read_bytes() for p in out.rglob("*")
    )


def test_snapshot_keeps_expected_records_excludes_auth(tmp_path: Path) -> None:
    root, out = tmp_path / "subject", tmp_path / "output"
    (root / "sessions").mkdir(parents=True)
    out.mkdir()
    (root / "sessions/record.jsonl").write_text('{"synthetic": true}\n')
    (root / "config.toml").write_text('model = "test"\n')
    (root / "auth.json").write_text("synthetic-security-test-only")
    with sqlite3.connect(root / "state_test.sqlite") as db:
        db.execute("CREATE TABLE test (id INTEGER)")
        db.execute("INSERT INTO test VALUES(1)")
    snapshot(root, out)
    records = json.loads((out / "snapshot.json").read_text())["records"]
    assert {r["path"] for r in records} == {
        "sessions/record.jsonl",
        "config.toml",
        "state_test.sqlite",
    }
    assert not (out / "auth.json").exists()
    with sqlite3.connect(out / "state_test.sqlite") as db:
        assert db.execute("SELECT id FROM test").fetchall() == [(1,)]


def test_snapshot_bounds_sqlite_sidecars(tmp_path: Path) -> None:
    root, out = tmp_path / "subject", tmp_path / "output"
    root.mkdir()
    out.mkdir()
    with sqlite3.connect(root / "state_test.sqlite") as db:
        db.execute("CREATE TABLE test (id INTEGER)")
    with (root / "state_test.sqlite-wal").open("wb") as stream:
        stream.truncate(64 * 1024 * 1024 + 1)
    with pytest.raises(SystemExit, match="64 MiB"):
        snapshot(root, out)
    assert not (out / "snapshot.json").exists()
