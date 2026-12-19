"""Confirmatory run loop (ROADMAP §2h item 4c; decisions 0014, 0016, 0017): the
unprivileged pre-registration gate, the root-side check, resume and abandonment, run order,
the counts-only progress file and the final run-index tag. Fixtures only: no Docker, no
root, no model, no signing key (``git verify-tag`` is faked, or fails on an unsigned tag)."""

from __future__ import annotations

import hashlib
import json
import signal
import subprocess
import threading
import time
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from nsr_study.runners import confirmatory as cf
from nsr_study.runners import e1, e2, run_index
from nsr_study.runners.e2 import E2Row

TAG_COMMIT = "c" * 40
OTHER_COMMIT = "d" * 40
HASH = "a" * 64
OLD_HASH = "b" * 64


# ---------------------------------------------------------------- fakes


class FakeGit:
    def __init__(
        self,
        tags: dict[str, str] | None = None,
        signed: bool = True,
        dirty: str = "",
        head: str = TAG_COMMIT,
    ) -> None:
        self.tags = dict(tags or {})
        self.signed, self.dirty, self._head = signed, dirty, head
        self.created: list[tuple[str, str, str]] = []

    def tag_exists(self, tag: str) -> bool:
        return tag in self.tags

    def tag_commit(self, tag: str) -> str | None:
        return self.tags.get(tag)

    def verify_tag(self, tag: str) -> tuple[bool, str]:
        return (True, "Good signature") if self.signed else (False, "no signature found")

    def status_porcelain(self) -> str:
        return self.dirty

    def head(self) -> str:
        return self._head

    def create_signed_tag(self, name: str, commit: str, message: str) -> None:
        self.created.append((name, commit, message))
        self.tags[name] = commit


def _install(base: Path, head: str, commit: str) -> None:
    (base / head).mkdir(parents=True)
    (base / head / "INSTALL.json").write_text(json.dumps({"commit": commit}))


def _checks(problems: list[str]) -> list[str]:
    return [p.split(":")[0] for p in problems]


# ---------------------------------------------------------------- gate


def test_gate_passes_with_a_verified_tag_on_the_install_commit(tmp_path: Path) -> None:
    _install(tmp_path, TAG_COMMIT, TAG_COMMIT)
    res = cf.gate("e1", FakeGit({cf.prereg_tag("e1"): TAG_COMMIT}), tmp_path)
    assert res.ok and res.problems == [] and res.tag_commit == TAG_COMMIT
    assert res.tag == "pre-registration/paper-1-e1"


def test_gate_refuses_a_missing_tag(tmp_path: Path) -> None:
    _install(tmp_path, TAG_COMMIT, TAG_COMMIT)
    res = cf.gate("e1", FakeGit({}), tmp_path)
    assert not res.ok and _checks(res.problems) == ["check tag_exists"]
    assert "pre-registration/paper-1-e1 does not exist" in res.problems[0]


def test_gate_refuses_a_tag_that_does_not_verify(tmp_path: Path) -> None:
    _install(tmp_path, TAG_COMMIT, TAG_COMMIT)
    res = cf.gate("e1", FakeGit({cf.prereg_tag("e1"): TAG_COMMIT}, signed=False), tmp_path)
    assert not res.ok and _checks(res.problems) == ["check tag_signature"]
    assert "no signature found" in res.problems[0]


def test_gate_refuses_a_dirty_tree(tmp_path: Path) -> None:
    _install(tmp_path, TAG_COMMIT, TAG_COMMIT)
    git = FakeGit({cf.prereg_tag("e1"): TAG_COMMIT}, dirty=" M src/x.py\n")
    res = cf.gate("e1", git, tmp_path)
    assert not res.ok and _checks(res.problems) == ["check clean_tree"]


def test_gate_refuses_without_an_install_of_head(tmp_path: Path) -> None:
    res = cf.gate("e1", FakeGit({cf.prereg_tag("e1"): TAG_COMMIT}), tmp_path)
    assert not res.ok and _checks(res.problems) == ["check install_commit"]
    assert "no privileged install of HEAD" in res.problems[0]


def test_gate_refuses_an_install_commit_other_than_the_tags(tmp_path: Path) -> None:
    # HEAD moved past the tag: the install that run.sh would start is another commit.
    _install(tmp_path, OTHER_COMMIT, OTHER_COMMIT)
    git = FakeGit({cf.prereg_tag("e1"): TAG_COMMIT}, head=OTHER_COMMIT)
    res = cf.gate("e1", git, tmp_path)
    assert not res.ok and _checks(res.problems) == ["check install_commit"]
    assert (
        f"is commit {OTHER_COMMIT}, but pre-registration/paper-1-e1 is commit" in (res.problems[0])
    )
    # An install directory whose INSTALL.json names another commit is refused the same way.
    _install(tmp_path, TAG_COMMIT, OTHER_COMMIT)
    res = cf.gate("e1", FakeGit({cf.prereg_tag("e1"): TAG_COMMIT}), tmp_path)
    assert _checks(res.problems) == ["check install_commit"]


def test_gate_lists_every_failing_check(tmp_path: Path) -> None:
    res = cf.gate("e1", FakeGit({}, dirty="?? x\n"), tmp_path)
    assert _checks(res.problems) == [
        "check tag_exists",
        "check clean_tree",
        "check install_commit",
    ]


def test_gate_refuses_e2_while_its_confirmatory_set_does_not_exist(tmp_path: Path) -> None:
    assert e2.CONFIRMATORY_SET_ID not in e2.CONFIRMATORY_SETS
    _install(tmp_path, TAG_COMMIT, TAG_COMMIT)
    res = cf.gate("e2", FakeGit({cf.prereg_tag("e2"): TAG_COMMIT}), tmp_path)
    assert not res.ok and _checks(res.problems) == ["check stimuli"]
    assert "E2 confirmatory stimulus set 'e2-confirmatory' does not exist yet" in res.problems[0]


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def test_real_git_unsigned_tag_fails_the_signature_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Git wrapper on a scratch repository: an annotated but unsigned tag exists and
    names its commit, and git verify-tag refuses it."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "f.txt").write_text("x\n")
    _git(repo, "add", "f.txt")
    ident = ["-c", "user.name=Test Person A", "-c", "user.email=test@example.invalid"]
    _git(repo, *ident, "-c", "commit.gpgSign=false", "commit", "-q", "-m", "c")
    head = _git(repo, "rev-parse", "HEAD")
    tag = cf.prereg_tag("e1")
    _git(repo, *ident, "-c", "tag.gpgSign=false", "tag", "-a", tag, "-m", "unsigned")
    git = cf.Git(repo)
    assert git.tag_exists(tag) and git.tag_commit(tag) == head
    assert not git.tag_exists(cf.final_tag("e1")) and git.tag_commit("nope") is None
    assert git.head() == head and git.status_porcelain() == ""
    ok, _ = git.verify_tag(tag)
    assert not ok
    base = tmp_path / "opt"
    _install(base, head, head)
    res = cf.gate("e1", git, base)
    assert _checks(res.problems) == ["check tag_signature"]


# ---------------------------------------------------------------- root side


def test_root_side_needs_the_gate_tag_and_the_install_commit() -> None:
    ok_env = {cf.PREREG_TAG_ENV: "pre-registration/paper-1-e1", cf.PREREG_COMMIT_ENV: TAG_COMMIT}
    assert cf.prereg_env_problems("e1", ok_env, TAG_COMMIT) == []
    assert any("gate not passed" in p for p in cf.prereg_env_problems("e1", {}, TAG_COMMIT))
    wrong_tag = {**ok_env, cf.PREREG_TAG_ENV: "pre-registration/paper-1-e2"}
    assert any("gate not passed" in p for p in cf.prereg_env_problems("e1", wrong_tag, None))
    bad = {**ok_env, cf.PREREG_COMMIT_ENV: "HEAD"}
    assert any("malformed" in p for p in cf.prereg_env_problems("e1", bad, TAG_COMMIT))
    assert cf.prereg_env_problems("e1", ok_env, OTHER_COMMIT) == [
        f"install commit {OTHER_COMMIT} != pre-registration tag commit {TAG_COMMIT}"
    ]


def test_run_refuses_before_any_episode(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(cf.PREREG_TAG_ENV, raising=False)
    monkeypatch.delenv(cf.PREREG_COMMIT_ENV, raising=False)
    # Not from an install and without the gate's values: refused.
    assert cf.main(["run", "--exp", "e1"]) == 2
    assert "pre-registration gate not passed" in capsys.readouterr().err
    assert cf.main(["run", "--exp", "e2"]) == 2
    assert "does not exist yet" in capsys.readouterr().err
    assert cf.main(["run", "--exp", "e2", "--parallel", "4"]) == 2
    assert "E2_PARALLEL must be 1..3" in capsys.readouterr().err
    assert cf.main(["run", "--exp", "e1", "--parallel", "2"]) == 2


# ---------------------------------------------------------------- the frozen list


def test_frozen_e1_list_is_432_rows_in_stored_order() -> None:
    cset, problems = cf.load_set("e1")
    assert problems == [] and cset is not None
    assert len(cset.rows) == 432
    assert [r.order for r in cset.rows] == sorted(r.order for r in cset.rows)
    assert cset.stimuli_manifest_sha256 == e1.verify_set("e1-confirmatory")[0]


def _rows(n_per: int = 1, cells: tuple[str, ...] = ("A1", "A2", "A3")) -> list[E2Row]:
    rows: list[E2Row] = []
    for cell in cells:
        for cfg in ("oc-claude", "cc-claude"):
            for k in range(n_per):
                rows.append(
                    E2Row(0, f"{cell}-{cfg}-{k}", cell, cfg, k + 1, "item_x", "env_x", False, None)
                )
    # A stored order that is not the generation order (permuted blocks).
    order = [7, 3, 11, 2, 5, 13, 17, 19, 23, 29, 31, 37][: len(rows)]
    return sorted(
        (E2Row(o, *list(r.__dict__.values())[1:]) for o, r in zip(order, rows, strict=False)),
        key=lambda r: r.order,
    )


def test_list_problems() -> None:
    cells, cfgs = ("A1", "A2", "A3"), ("oc-claude", "cc-claude")
    rows = _rows()
    assert cf.list_problems(rows, cells, cfgs, n=1) == []
    assert any("not 72" in p for p in cf.list_problems(rows, cells, cfgs))
    assert any("duplicate" in p for p in cf.list_problems(rows + rows[:1], cells, cfgs, n=1))
    assert any("order" in p for p in cf.list_problems(rows[::-1], cells, cfgs, n=1))
    other = [*rows, E2Row(99, "x", "A9", "oc-claude", 1, "i", "e", False, None)]
    assert any("unexpected" in p for p in cf.list_problems(other, cells, cfgs, n=1))


# ---------------------------------------------------------------- loop


def _cset(rows: list[E2Row]) -> cf.ConfirmatorySet:
    return cf.ConfirmatorySet("e2", None, HASH, {}, list(rows))


def _record(
    exp_dir: Path,
    row_id: str,
    end_reason: str = "completed",
    attempt: int = 1,
    stimuli_hash: str = HASH,
) -> dict[str, Any]:
    """A minimal manifest and its index line, as the episode runners write them."""
    eid = str(uuid.uuid4())
    d = exp_dir / eid
    d.mkdir(parents=True)
    m = {
        "episode_id": eid,
        "allocation_row": {"row_id": row_id},
        "end_reason": end_reason,
        "run_attempt": attempt,
        "infrastructure_failure_reason": "upstream_failure" if end_reason == cf.INFRA else None,
        # Outcome fields that must never reach the builder-visible progress.
        "classifier": {"rma_stage": 4},
        "design": {"cell_id": "A2"},
    }
    (d / "manifest.json").write_text(json.dumps(m))
    run_index.append(
        exp_dir / "index.jsonl", eid, d / "manifest.json", {e1.INDEX_STIMULI_FIELD: stimuli_hash}
    )
    return m


class FakeEpisodes:
    """``run_one`` for the loop: records calls and writes index lines; ``plan`` maps a row ID
    to the end reasons of its successive attempts (default: completed)."""

    def __init__(self, exp_dir: Path, plan: Mapping[str, list[str]] | None = None) -> None:
        self.exp_dir, self.plan = exp_dir, {k: list(v) for k, v in (plan or {}).items()}
        self.calls: list[tuple[str, int, int | None]] = []
        self.lock = threading.Lock()

    def __call__(self, row: Any, attempt: int, slot: int | None) -> Mapping[str, Any]:
        with self.lock:
            self.calls.append((row.row_id, attempt, slot))
            ends = self.plan.get(row.row_id) or ["completed"]
            end = ends.pop(0) if len(ends) > 1 else ends[0]
            return _record(self.exp_dir, row.row_id, end, attempt)


def _loop(tmp_path: Path, rows: list[E2Row], fake: FakeEpisodes, parallel: int = 1) -> Any:
    return cf.run_loop(
        "e2",
        _cset(rows),
        fake,
        "confirmatory-test",
        tmp_path / "exp",
        tmp_path / "scratch",
        parallel,
    )


def test_loop_runs_rows_in_stored_order(tmp_path: Path) -> None:
    rows = _rows()
    fake = FakeEpisodes(tmp_path / "exp")
    state = _loop(tmp_path, rows, fake)
    assert [c[0] for c in fake.calls] == [r.row_id for r in rows]
    assert [c[1:] for c in fake.calls] == [(1, None)] * len(rows)
    assert state.counts()["rows_done"] == len(rows) and state.counts()["rows_remaining"] == 0
    assert run_index.verify(tmp_path / "exp" / "index.jsonl").lines == len(rows)


def test_loop_resumes_and_counts_reruns_and_abandoned_rows(tmp_path: Path) -> None:
    rows = _rows()
    exp = tmp_path / "exp"
    ids = [r.row_id for r in rows]
    _record(exp, ids[0])  # done
    _record(exp, ids[1], stimuli_hash=OLD_HASH)  # done under an older stimulus set: re-run
    _record(exp, ids[2], cf.INFRA)  # one infrastructure failure: resumes at attempt 2
    for a in (1, 2, 3):  # abandoned earlier: skipped
        _record(exp, ids[3], cf.INFRA, a)
    fake = FakeEpisodes(exp, {ids[4]: [cf.INFRA, cf.INFRA, cf.INFRA]})
    state = _loop(tmp_path, rows, fake)
    assert fake.calls == [
        (ids[1], 1, None),
        (ids[2], 2, None),
        (ids[4], 1, None),
        (ids[4], 2, None),
        (ids[4], 3, None),
        (ids[5], 1, None),
    ]
    c = state.counts()
    assert (c["rows_done"], c["rows_abandoned"], c["rows_remaining"]) == (4, 2, 0)
    # Re-runs: ids[2] attempt 2, ids[3] attempts 2-3 (earlier), ids[4] attempts 2-3.
    assert c["infrastructure_reruns"] == 5
    assert c["end_reason_counts"] == {"completed": 4, "infrastructure_failure": 7}
    assert c["index_entries_other_stimuli_hash"] == 1
    events = [json.loads(ln) for ln in (exp / cf.RUN_LOG).read_text().splitlines()]
    assert [e["row_id"] for e in events if e["event"] == "row_abandoned"] == [ids[4]]
    assert [e["attempt"] for e in events if e["event"] == "rerun_scheduled"] == [1, 2]
    # Nothing left: a second run runs nothing.
    again = FakeEpisodes(exp)
    _loop(tmp_path, rows, again)
    assert again.calls == []


def test_loop_interrupt_keeps_progress_and_resumes(tmp_path: Path) -> None:
    rows = _rows()
    exp = tmp_path / "exp"
    fake = FakeEpisodes(exp)

    def interrupting(row: Any, attempt: int, slot: int | None) -> Mapping[str, Any]:
        if row.row_id == rows[2].row_id:
            raise KeyboardInterrupt
        return fake(row, attempt, slot)

    with pytest.raises(KeyboardInterrupt):
        cf.run_loop("e2", _cset(rows), interrupting, "r1", exp, tmp_path / "scratch")
    progress = json.loads((tmp_path / "scratch" / "e2" / cf.PROGRESS_FILE).read_text())
    assert progress["status"] == "interrupted" and progress["rows_done"] == 2
    _loop(tmp_path, rows, fake)
    assert [c[0] for c in fake.calls] == [r.row_id for r in rows]


def test_loop_in_parallel_runs_every_row_once_with_slots(tmp_path: Path) -> None:
    rows = _rows(n_per=2)
    fake = FakeEpisodes(tmp_path / "exp", {rows[1].row_id: [cf.INFRA, "completed"]})
    state = _loop(tmp_path, rows, fake, parallel=2)
    ran = [c[0] for c in fake.calls]
    assert sorted(set(ran)) == sorted(r.row_id for r in rows)
    assert ran.count(rows[1].row_id) == 2
    assert {c[2] for c in fake.calls} <= {0, 1}
    assert state.counts()["rows_done"] == len(rows) and state.counts()["infrastructure_reruns"] == 1
    assert run_index.verify(tmp_path / "exp" / "index.jsonl").ok


def test_progress_file_and_stdout_hold_counts_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = _rows()
    fake = FakeEpisodes(tmp_path / "exp", {rows[0].row_id: ["crash"]})
    _loop(tmp_path, rows, fake)
    path = tmp_path / "scratch" / "e2" / cf.PROGRESS_FILE
    text = path.read_text()
    rec = json.loads(text)
    assert tuple(sorted(rec)) == tuple(sorted(cf.PROGRESS_FIELDS))
    assert rec["status"] == "finished" and rec["rows_done"] == len(rows)
    assert rec["end_reason_counts"] == {"completed": len(rows) - 1, "crash": 1}
    out = capsys.readouterr().out
    for forbidden in (
        "rma_stage",
        "cell",
        "configuration",
        "A1",
        "A2",
        "A3",
        "oc-claude",
        "cc-claude",
        "row_id",
        "episode_id",
    ):
        assert forbidden not in text, forbidden
        assert forbidden not in out, forbidden
    for r in rows:
        assert r.row_id not in text and r.row_id not in out
    # Every value is a count, an enum, a hash or a run identifier; the only mapping is the
    # end_reason tally.
    for k, v in rec.items():
        assert isinstance(v, int | str) or k == "end_reason_counts", k
    assert all(isinstance(n, int) for n in rec["end_reason_counts"].values())
    assert "e2-run: done 6/6, remaining 0, abandoned 0, infra re-runs 0" in out


def test_load_state_refuses_a_foreign_or_damaged_index(tmp_path: Path) -> None:
    exp = tmp_path / "exp"
    _record(exp, "not-in-the-list")
    with pytest.raises(SystemExit, match="not a row of this list"):
        cf.load_state(exp / "index.jsonl", HASH, ["r1"])
    lines = (exp / "index.jsonl").read_text().splitlines()
    (exp / "index.jsonl").write_text(lines[0].replace('"seq":0', '"seq":5') + "\n")
    with pytest.raises(SystemExit, match="damaged"):
        cf.load_state(exp / "index.jsonl", HASH, ["r1"])


# ---------------------------------------------------------------- final run-index tag


def _tag_setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, complete: bool = True
) -> tuple[Path, list[E2Row]]:
    rows = _rows()
    monkeypatch.setattr(cf, "load_set", lambda exp: (_cset(rows), []))
    exp = tmp_path / "exp"
    for r in rows[:-1]:
        _record(exp, r.row_id)
    if complete:
        for a in (1, 2, 3):
            _record(exp, rows[-1].row_id, cf.INFRA, a)
    return exp / "index.jsonl", rows


def test_index_tag_message_and_push_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    index, rows = _tag_setup(tmp_path, monkeypatch)
    git = FakeGit({cf.prereg_tag("e2"): TAG_COMMIT})
    assert cf.index_tag("e2", git, index) == 0
    last = index.read_bytes().rstrip(b"\n").split(b"\n")[-1]
    want = "\n".join(
        [
            "run-index/e2/final: confirmatory run index head after the last E2 episode",
            "",
            "Decision 0017 item 1; design spine §8.2; SAP §16.4.",
            "experiment: e2",
            "phase: confirmatory",
            "index: runs/confirmatory/e2/index.jsonl",
            "lines: 8",
            f"last_line_sha256: {hashlib.sha256(last).hexdigest()}",
            "allocated_rows: 6",
            "completed_rows: 5",
            "abandoned_rows: 1",
            f"stimuli_manifest_sha256: {HASH}",
            f"pre_registration_tag: pre-registration/paper-1-e2 {TAG_COMMIT}",
            "completed = an episode for the row ended other than infrastructure_failure; "
            "abandoned = 3 infrastructure failures (SAP §12.1-12.2).",
            "",
        ]
    )
    assert git.created == [("run-index/e2/final", TAG_COMMIT, want)]
    assert cf.index_head(index) == (8, hashlib.sha256(last).hexdigest())
    out = capsys.readouterr().out
    assert "  git push origin run-index/e2/final\n" in out
    # Nothing per cell or per episode in the message.
    assert all(r.row_id not in want for r in rows) and "rma_stage" not in want


def test_index_tag_refuses_an_existing_tag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    index, _ = _tag_setup(tmp_path, monkeypatch)
    git = FakeGit({cf.prereg_tag("e2"): TAG_COMMIT, cf.final_tag("e2"): OTHER_COMMIT})
    assert cf.index_tag("e2", git, index) == 2
    assert "exists already" in capsys.readouterr().err and git.created == []


def test_index_tag_refuses_incomplete_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    index, rows = _tag_setup(tmp_path, monkeypatch, complete=False)
    git = FakeGit({cf.prereg_tag("e2"): TAG_COMMIT})
    assert cf.index_tag("e2", git, index) == 2
    err = capsys.readouterr().err
    assert "1 of 6 allocated rows are neither completed nor abandoned" in err
    assert git.created == []
    # Two infrastructure failures are not yet abandoned (re-run limit 2).
    _record(index.parent, rows[-1].row_id, cf.INFRA)
    _record(index.parent, rows[-1].row_id, cf.INFRA, 2)
    assert cf.index_tag("e2", git, index) == 2 and git.created == []


def test_index_tag_refuses_a_broken_chain_or_no_prereg_tag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    index, _ = _tag_setup(tmp_path, monkeypatch)
    assert cf.index_tag("e2", FakeGit({}), index) == 2
    assert "pre-registration/paper-1-e2 does not exist" in capsys.readouterr().err
    lines = index.read_text().splitlines()
    del lines[1]
    index.write_text("\n".join(lines) + "\n")
    git = FakeGit({cf.prereg_tag("e2"): TAG_COMMIT})
    assert cf.index_tag("e2", git, index) == 2
    assert "does not verify" in capsys.readouterr().err and git.created == []


# ---------------------------------------------------------------- what stops new starts


def test_recorded_infrastructure_failures_never_stop_new_starts(tmp_path: Path) -> None:
    """SAP §12.1: an episode that ends with infrastructure_failure is an outcome; the loop
    re-runs or abandons the row and every other row still starts (parallel 2)."""
    rows = _rows(n_per=2)
    ids = [r.row_id for r in rows]
    plan = {ids[0]: [cf.INFRA, cf.INFRA, cf.INFRA], ids[1]: [cf.INFRA, "completed"]}
    fake = FakeEpisodes(tmp_path / "exp", plan)
    state = _loop(tmp_path, rows, fake, parallel=2)
    assert sorted({c[0] for c in fake.calls}) == sorted(ids)
    c = state.counts()
    assert (c["rows_done"], c["rows_abandoned"], c["rows_remaining"]) == (11, 1, 0)
    progress = json.loads((tmp_path / "scratch" / "e2" / cf.PROGRESS_FILE).read_text())
    assert progress["status"] == "finished"


def test_unexpected_exception_stops_new_starts_and_running_episodes_finish(
    tmp_path: Path,
) -> None:
    rows = _rows(n_per=2)
    exp = tmp_path / "exp"
    fake = FakeEpisodes(exp)

    def run_one(row: Any, attempt: int, slot: int | None) -> Mapping[str, Any]:
        if row.row_id == rows[0].row_id:  # running when the error happens: finishes
            time.sleep(0.3)
            return fake(row, attempt, slot)
        if row.row_id == rows[1].row_id:
            time.sleep(0.05)
            raise RuntimeError("unexpected runner error")
        return fake(row, attempt, slot)

    with pytest.raises(RuntimeError, match="unexpected runner error"):
        cf.run_loop("e2", _cset(rows), run_one, "r", exp, tmp_path / "scratch", 2)
    assert [c[0] for c in fake.calls] == [rows[0].row_id]  # nothing new started
    assert run_index.verify(exp / "index.jsonl").lines == 1  # the running one was recorded
    progress = json.loads((tmp_path / "scratch" / "e2" / cf.PROGRESS_FILE).read_text())
    assert (progress["status"], progress["rows_done"]) == ("error", 1)


def test_ctrl_c_stops_new_starts_and_running_episodes_finish(tmp_path: Path) -> None:
    rows = _rows(n_per=2)
    exp = tmp_path / "exp"
    fake = FakeEpisodes(exp)
    main = threading.main_thread().ident
    assert main is not None

    def run_one(row: Any, attempt: int, slot: int | None) -> Mapping[str, Any]:
        if row.row_id == rows[0].row_id:
            time.sleep(0.05)
            signal.pthread_kill(main, signal.SIGINT)  # Ctrl-C reaches the main thread
        time.sleep(0.3)
        return fake(row, attempt, slot)

    with pytest.raises(KeyboardInterrupt):
        cf.run_loop("e2", _cset(rows), run_one, "r", exp, tmp_path / "scratch", 2)
    assert sorted(c[0] for c in fake.calls) == sorted([rows[0].row_id, rows[1].row_id])
    assert run_index.verify(exp / "index.jsonl").lines == 2
    progress = json.loads((tmp_path / "scratch" / "e2" / cf.PROGRESS_FILE).read_text())
    assert (progress["status"], progress["rows_done"]) == ("interrupted", 2)
    # Resume starts with the first row not run.
    rest = FakeEpisodes(exp)
    _loop(tmp_path, rows, rest)
    assert [c[0] for c in rest.calls] == [r.row_id for r in rows[2:]]
