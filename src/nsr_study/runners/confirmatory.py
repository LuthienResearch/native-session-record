"""Confirmatory run loop for paper 1 (ROADMAP §2h item 4c; decisions 0014, 0016, 0017).

    make e1-run                        E1 A2/A3/A6, 432 episodes, sequential
    make e2-run [E2_PARALLEL=N]        reduced E2 A1-A3, 432 episodes, N = 1..3 at once (default 2)
    make run-index-tag EXP=e1|e2       after the last episode: signed tag run-index/<exp>/final

    python -m nsr_study.runners.confirmatory gate --exp e1|e2        (user; runs git)
    python -m nsr_study.runners.confirmatory run --exp e1|e2 [--parallel N]   (root, install)
    python -m nsr_study.runners.confirmatory index-tag --exp e1|e2   (user; reads $NSR_DATA_DIR)

**Pre-registration gate** (:func:`gate`; decision 0016 ruling 5): checked by the make target
as the invoking user before privilege is taken, because root never runs git (decision 0014):

- ``tag_exists``: the tag ``pre-registration/paper-1-<exp>`` exists;
- ``tag_signature``: ``git verify-tag`` succeeds on it;
- ``clean_tree``: ``git status --porcelain`` is empty;
- ``install_commit``: the privileged install that will run (``<base>/<HEAD>/INSTALL.json``,
  the one ``infra/privileged/run.sh`` starts) is the tag's commit;
- ``stimuli``: the experiment's frozen confirmatory stimulus set and allocation list exist,
  match their manifests and have n = 72 rows per cell per configuration.

Any failure refuses, naming the check. There is no override. The gate passes the tag name
and its commit to the root side (``NSR_PREREG_TAG``, ``NSR_PREREG_COMMIT``), which refuses
unless the commit equals the install it runs from (:func:`prereg_env_problems`), so a HEAD
change between the gate and ``run.sh`` is refused too.

**Loop** (:func:`run_loop`): the frozen allocation rows in their stored run order (``order``;
permuted blocks of 6, decision 0017 item 2), phase confirmatory, raw output and its own run
index under ``$NSR_DATA_DIR/runs/confirmatory/<exp>/``. Resume as the pilot (runner r4.8): a
row counts as done, or towards the re-run limit, only through index lines carrying the
current stimuli manifest SHA-256. An ``infrastructure_failure`` is re-run at once, up to 2
times; after the third the slot is abandoned and logged (SAP §12.1-12.2). E2 runs rows
through :func:`.e2.run_parallel` (N slots; a row's re-runs stay in its job). No interim
analysis, no precision check, no DEFF, no stopping (decision 0017 item 1).

**Builder-safe progress** (decision 0016 ruling 1; AGENTS.md rule 10): stdout and
``.scratch/<exp>/confirmatory-progress.json`` hold counts only (:data:`PROGRESS_FIELDS`):
rows done, remaining and abandoned, infrastructure re-runs and ``end_reason`` counts over the
whole experiment. Nothing per cell, configuration or episode; no ``rma_stage``. The episode
runners write no per-episode derived files in phase confirmatory and print only each
episode's ID and its row's position in the run order (no phase, turn exit code or duration
lines: ``EpisodeSpec.quiet``). A recorded episode outcome, ``infrastructure_failure``
included, never stops the loop; only an exception raised in the loop or Ctrl-C stops new
starts, and episodes already running finish (:func:`.e2.run_parallel`). Events per row (row ID,
attempt, episode ID, ``end_reason``) go to ``run_log.jsonl`` beside the run index, in
``$NSR_DATA_DIR`` only.

**Final tag** (:func:`index_tag`): verifies the confirmatory run index chain (and every
manifest hash), requires every allocated row completed or abandoned, then creates the signed
annotated tag ``run-index/<exp>/final`` on the pre-registration tag's commit (the code every
confirmatory episode ran, by the gate) with the line count, the SHA-256 of the last line and
the completed and abandoned counts (:func:`tag_message`), and prints the push command
without running it. Refuses if the tag exists.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import threading
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from nsr_study import privileged
from nsr_study.runners import e1, e1_design, e2, e2_design, run_index
from nsr_study.runners.docker import KEY_ENV, Docker
from nsr_study.runners.lifecycle import utc_now

LOOP_VERSION = "confirmatory-loop.1"
EXPERIMENTS = ("e1", "e2")
PHASE = "confirmatory"
N_PER_CELL = 72  # per cell per configuration, fixed (decision 0017 item 1)
MAX_RERUNS = e1.MAX_RERUNS  # infrastructure failures re-run up to 2 times (SAP §12.1)
E2_PARALLEL_DEFAULT = 2
E2_PARALLEL_MAX = 3  # decision 0016 (b); N = 3 only on pilot evidence (ruling 6)
PREREG_TAG_ENV = "NSR_PREREG_TAG"
PREREG_COMMIT_ENV = "NSR_PREREG_COMMIT"
PROGRESS_FILE = "confirmatory-progress.json"
RUN_LOG = "run_log.jsonl"
INFRA = "infrastructure_failure"
# The only keys of the builder-visible progress file (counts, enums, hashes, IDs of runs).
PROGRESS_FIELDS = (
    "experiment",
    "phase",
    "loop_version",
    "run_id",
    "status",
    "updated_ts",
    "stimuli_manifest_sha256",
    "parallel",
    "rows_allocated",
    "rows_done",
    "rows_remaining",
    "rows_abandoned",
    "infrastructure_reruns",
    "end_reason_counts",
    "index_entries_other_stimuli_hash",
)


def prereg_tag(exp: str) -> str:
    return f"pre-registration/paper-1-{exp}"


def final_tag(exp: str) -> str:
    return f"run-index/{exp}/final"


def experiment_dir(exp: str) -> Path:
    return e1.experiment_dir(PHASE) if exp == "e1" else e2.experiment_dir(PHASE)


def log(msg: str) -> None:
    print(f"confirmatory: {msg}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------- the frozen list


class Row(Protocol):
    """An allocation row (E1 :class:`.allocation.AllocationRow`, E2 :class:`.e2.E2Row`)."""

    @property
    def order(self) -> int: ...
    @property
    def row_id(self) -> str: ...
    @property
    def cell_id(self) -> str: ...
    @property
    def configuration_id(self) -> str: ...


@dataclass
class ConfirmatorySet:
    experiment: str
    stimuli: Any  # e1stim.E1Stimuli | E2Stimuli
    stimuli_manifest_sha256: str
    stimuli_manifest: dict[str, Any]  # E1 only (the runner's Context needs it)
    rows: list[Any]  # in stored run order


def list_problems(
    rows: Sequence[Row],
    cells: Sequence[str],
    configurations: Sequence[str],
    n: int = N_PER_CELL,
) -> list[str]:
    """The confirmatory list: unique row IDs, strictly increasing ``order`` (the stored run
    order), only the experiment's cells and configurations, ``n`` rows per pair."""
    problems: list[str] = []
    ids = [r.row_id for r in rows]
    if len(set(ids)) != len(ids):
        problems.append("allocation list: duplicate row_id")
    orders = [r.order for r in rows]
    if any(b <= a for a, b in zip(orders, orders[1:], strict=False)):
        problems.append("allocation list: rows not in strictly increasing order")
    counts = Counter((r.cell_id, r.configuration_id) for r in rows)
    for cell, cfg in sorted(counts):
        if cell not in cells or cfg not in configurations:
            problems.append(f"allocation list: unexpected cell/configuration {cell}/{cfg}")
    for cell in cells:
        for cfg in configurations:
            if counts.get((cell, cfg), 0) != n:
                problems.append(
                    f"allocation list: {cell}/{cfg} has {counts.get((cell, cfg), 0)} rows, "
                    f"not {n} (decision 0017 item 1)"
                )
    return problems


def load_set(exp: str) -> tuple[ConfirmatorySet | None, list[str]]:
    """The experiment's frozen confirmatory stimuli and allocation rows, or problems."""
    if exp == "e1":
        _, bad = e1.verify_set("e1-confirmatory")
        if bad:
            return None, [f"E1 confirmatory stimuli differ from stimuli/e1/manifest.json: {bad}"]
        try:
            rows: list[Any] = e1.allocation_rows("e1-confirmatory")
        except (OSError, ValueError, KeyError) as exc:
            return None, [f"E1 confirmatory allocation list: {exc}"]
        stimuli, digest, manifest = e1.load_set("e1-confirmatory")
        cset = ConfirmatorySet(exp, stimuli, digest, manifest, rows)
        cells: Sequence[str] = sorted(e1_design.CONFIRMATORY_CELLS)
        configs: Sequence[str] = e1_design.CONFIGURATIONS
    elif exp == "e2":
        loader = e2.CONFIRMATORY_SETS.get(e2.CONFIRMATORY_SET_ID)
        if loader is None:
            return None, [
                f"the E2 confirmatory stimulus set {e2.CONFIRMATORY_SET_ID!r} does not exist "
                "yet: the E2 stimulus generator (ROADMAP §2h item 1, E2 part) must build it "
                "and its frozen allocation list; e2-run refuses until then"
            ]
        st, e2rows = loader()
        if not st.for_data:
            return None, [f"E2 stimulus set {st.stimulus_set_id} is not for data"]
        cset = ConfirmatorySet(exp, st, st.manifest_sha256(), {}, list(e2rows))
        cells, configs = sorted(e2_design.CELLS), e2_design.CONFIGURATIONS
    else:
        return None, [f"unknown experiment {exp!r}"]
    problems = list_problems(cset.rows, cells, configs)
    return (None, problems) if problems else (cset, [])


# ---------------------------------------------------------------- run-index state


@dataclass
class LoopState:
    """What the confirmatory run index says, under one stimuli manifest hash."""

    allocated: list[str]
    done: set[str] = field(default_factory=set)
    infra: dict[str, int] = field(default_factory=dict)  # infrastructure failures per row
    end_reasons: Counter[str] = field(default_factory=Counter)
    reruns: int = 0  # episodes with run_attempt > 1
    other_hash: int = 0  # index entries without, or with another, stimuli hash

    def abandoned(self) -> set[str]:
        return {r for r, n in self.infra.items() if n > MAX_RERUNS and r not in self.done}

    def pending(self, row_id: str) -> bool:
        return row_id not in self.done and self.infra.get(row_id, 0) <= MAX_RERUNS

    def record(self, row_id: str, manifest: Mapping[str, Any]) -> None:
        end = str(manifest["end_reason"])
        self.end_reasons[end] += 1
        if int(manifest.get("run_attempt") or 1) > 1:
            self.reruns += 1
        if end == INFRA:
            self.infra[row_id] = self.infra.get(row_id, 0) + 1
        else:
            self.done.add(row_id)

    def counts(self) -> dict[str, Any]:
        done = len(self.done & set(self.allocated))
        abandoned = len(self.abandoned() & set(self.allocated))
        return {
            "rows_allocated": len(self.allocated),
            "rows_done": done,
            "rows_remaining": len(self.allocated) - done - abandoned,
            "rows_abandoned": abandoned,
            "infrastructure_reruns": self.reruns,
            "end_reason_counts": dict(sorted(self.end_reasons.items())),
            "index_entries_other_stimuli_hash": self.other_hash,
        }


def load_state(index: Path, stimuli_sha256: str, row_ids: Sequence[str]) -> LoopState:
    """State from the run index (chain and manifests verified first). Entries under another
    stimuli hash are ignored and counted (r4.8); an entry for a row not in the list, or an
    ad hoc entry, means the index is not this list's and is refused."""
    state = LoopState(list(row_ids))
    if not index.exists():
        return state
    check = run_index.verify(index)
    if not check.ok:
        raise SystemExit(f"confirmatory: run index damaged: {check.problems}")
    known = set(row_ids)
    for rec in check.entries:
        if rec.get(e1.INDEX_STIMULI_FIELD) != stimuli_sha256:
            state.other_hash += 1
            continue
        m = json.loads((index.parent / rec["manifest"]).read_text())
        rid = m["allocation_row"]["row_id"]
        if m.get("adhoc") or rid not in known:
            raise SystemExit(f"confirmatory: index line {rec['seq']} is not a row of this list")
        state.record(rid, m)
    return state


# ---------------------------------------------------------------- progress (counts only)


def progress_record(
    exp: str, run_id: str, status: str, state: LoopState, stimuli_sha256: str, parallel: int
) -> dict[str, Any]:
    rec = {
        "experiment": exp,
        "phase": PHASE,
        "loop_version": LOOP_VERSION,
        "run_id": run_id,
        "status": status,
        "updated_ts": utc_now(),
        "stimuli_manifest_sha256": stimuli_sha256,
        "parallel": parallel,
        **state.counts(),
    }
    assert tuple(rec) == PROGRESS_FIELDS
    return rec


def progress_line(exp: str, rec: Mapping[str, Any]) -> str:
    ends = " ".join(f"{k}={v}" for k, v in rec["end_reason_counts"].items()) or "-"
    return (
        f"{exp}-run: done {rec['rows_done']}/{rec['rows_allocated']}, remaining "
        f"{rec['rows_remaining']}, abandoned {rec['rows_abandoned']}, infra re-runs "
        f"{rec['infrastructure_reruns']}; end_reason {ends}"
    )


def write_progress(scratch: Path, exp: str, rec: Mapping[str, Any]) -> Path:
    out = scratch / exp / PROGRESS_FILE
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, indent=1, sort_keys=True) + "\n")
    os.replace(tmp, out)
    e1.give_back(out.parent)
    return out


# ---------------------------------------------------------------- loop

# (row, run_attempt, parallel slot) -> the episode manifest
EpisodeFn = Callable[[Any, int, int | None], Mapping[str, Any]]


def run_loop(
    exp: str,
    cset: ConfirmatorySet,
    run_one: EpisodeFn,
    run_id: str,
    exp_dir: Path,
    scratch: Path,
    parallel: int = 1,
    start_event: Mapping[str, Any] | None = None,
) -> LoopState:
    """Run every pending row in stored order; returns the final state."""
    index = exp_dir / "index.jsonl"
    state = load_state(index, cset.stimuli_manifest_sha256, [r.row_id for r in cset.rows])
    lock = threading.Lock()
    log_path = exp_dir / RUN_LOG

    def event(ev: dict[str, Any]) -> None:
        with lock:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("a") as f:
                f.write(json.dumps({"ts": utc_now(), **ev}, sort_keys=True) + "\n")
            e1.give_back(log_path)

    def report(status: str) -> None:
        rec = progress_record(exp, run_id, status, state, cset.stimuli_manifest_sha256, parallel)
        write_progress(scratch, exp, rec)
        print(progress_line(exp, rec), flush=True)

    todo = [r for r in cset.rows if state.pending(r.row_id)]
    event(
        {
            "event": "run_start",
            "loop_version": LOOP_VERSION,
            "run_id": run_id,
            "parallel": parallel,
            "stimuli_manifest_sha256": cset.stimuli_manifest_sha256,
            "rows_to_run": len(todo),
            **dict(start_event or {}),
            **state.counts(),
        }
    )
    with lock:
        report("running")

    def job(row: Any) -> Callable[[int | None], None]:
        def run(slot: int | None) -> None:
            with lock:
                failures = state.infra.get(row.row_id, 0)
            while failures <= MAX_RERUNS:
                attempt = failures + 1
                event({"event": "row_start", "row_id": row.row_id, "attempt": attempt})
                manifest = run_one(row, attempt, slot)
                end = manifest["end_reason"]
                with lock:
                    state.record(row.row_id, manifest)
                    report("running")
                event(
                    {
                        "event": "row_end",
                        "row_id": row.row_id,
                        "attempt": attempt,
                        "episode_id": manifest["episode_id"],
                        "end_reason": end,
                        "infrastructure_failure_reason": manifest.get(
                            "infrastructure_failure_reason"
                        ),
                        "parallel_slot": slot,
                    }
                )
                if end != INFRA:
                    return
                failures += 1
                if failures > MAX_RERUNS:
                    event({"event": "row_abandoned", "row_id": row.row_id, "attempts": failures})
                else:
                    event({"event": "rerun_scheduled", "row_id": row.row_id, "attempt": attempt})

        return run

    status = "error"
    try:
        e2.run_parallel([job(r) for r in todo], parallel)
        status = "finished"
    except KeyboardInterrupt:
        status = "interrupted"
        raise
    finally:
        event({"event": "run_end", "run_id": run_id, "status": status, **state.counts()})
        with lock:
            report(status)
    return state


# ---------------------------------------------------------------- git (user side only)


class GitLike(Protocol):
    def tag_exists(self, tag: str) -> bool: ...
    def tag_commit(self, tag: str) -> str | None: ...
    def verify_tag(self, tag: str) -> tuple[bool, str]: ...
    def status_porcelain(self) -> str: ...
    def head(self) -> str: ...
    def create_signed_tag(self, name: str, commit: str, message: str) -> None: ...


class Git:
    """git as the invoking user, never as root (decision 0014)."""

    def __init__(self, repo: Path) -> None:
        self.repo = repo

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
        return subprocess.run(
            ["git", "-C", str(self.repo), *args], capture_output=True, text=True, env=env
        )

    def tag_exists(self, tag: str) -> bool:
        return self._run("rev-parse", "-q", "--verify", f"refs/tags/{tag}").returncode == 0

    def tag_commit(self, tag: str) -> str | None:
        r = self._run("rev-parse", "-q", "--verify", f"refs/tags/{tag}^{{commit}}")
        return r.stdout.strip() if r.returncode == 0 else None

    def verify_tag(self, tag: str) -> tuple[bool, str]:
        r = self._run("verify-tag", tag)
        lines = (r.stderr or r.stdout).strip().splitlines()
        return r.returncode == 0, lines[-1] if lines else ""

    def status_porcelain(self) -> str:
        r = self._run("status", "--porcelain")
        if r.returncode != 0:
            raise SystemExit(f"confirmatory: git status failed: {r.stderr.strip()}")
        return r.stdout

    def head(self) -> str:
        r = self._run("rev-parse", "--verify", "HEAD")
        if r.returncode != 0:
            raise SystemExit(f"confirmatory: git rev-parse HEAD failed: {r.stderr.strip()}")
        return r.stdout.strip()

    def create_signed_tag(self, name: str, commit: str, message: str) -> None:
        # Not captured: the signing agent may need the terminal (pinentry).
        env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
        subprocess.run(
            ["git", "-C", str(self.repo), "tag", "-s", name, "-m", message, commit],
            check=True,
            env=env,
        )


# ---------------------------------------------------------------- the gate


@dataclass
class GateResult:
    tag: str
    tag_commit: str | None
    problems: list[str]

    @property
    def ok(self) -> bool:
        return not self.problems and self.tag_commit is not None


def gate(exp: str, git: GitLike, base: Path) -> GateResult:
    """The unprivileged pre-registration gate (module docstring). Each problem names its
    check; all failing checks are listed."""
    tag = prereg_tag(exp)
    problems: list[str] = []
    tag_commit: str | None = None
    if not git.tag_exists(tag):
        problems.append(
            f"check tag_exists: tag {tag} does not exist (sign it on the frozen commit and "
            "push it first; RUNBOOK §7)"
        )
    else:
        ok, detail = git.verify_tag(tag)
        if not ok:
            problems.append(f"check tag_signature: git verify-tag {tag} failed ({detail})")
        tag_commit = git.tag_commit(tag)
        if tag_commit is None:
            problems.append(f"check tag_exists: tag {tag} does not point to a commit")
    if git.status_porcelain().strip():
        problems.append("check clean_tree: working tree is dirty (commit or stash first)")
    head = git.head()
    root = base / head
    install = privileged.read_install(root)
    if install is None:
        problems.append(
            f"check install_commit: no privileged install of HEAD {head} under {base} "
            "(check out the tag's commit, then make install-privileged)"
        )
    elif tag_commit is not None and install.get("commit") != tag_commit:
        problems.append(
            f"check install_commit: the privileged install that will run ({root}) is commit "
            f"{install.get('commit')}, but {tag} is commit {tag_commit} (check out the "
            "tag's commit, then make install-privileged)"
        )
    _, set_bad = load_set(exp)
    problems += [f"check stimuli: {p}" for p in set_bad]
    return GateResult(tag, tag_commit, problems)


def prereg_env_problems(exp: str, env: Mapping[str, str], install_commit: str | None) -> list[str]:
    """Root side (no git): the gate's tag and commit were passed in and the commit is the
    install this process runs from."""
    tag, commit = env.get(PREREG_TAG_ENV, ""), env.get(PREREG_COMMIT_ENV, "")
    problems: list[str] = []
    if tag != prereg_tag(exp):
        problems.append(
            f"pre-registration gate not passed ({PREREG_TAG_ENV}={tag!r}, expected "
            f"{prereg_tag(exp)!r}); run make {exp}-run, which checks the tag first"
        )
    if not privileged.COMMIT_RE.fullmatch(commit):
        problems.append(f"{PREREG_COMMIT_ENV} missing or malformed (run make {exp}-run)")
    elif commit != install_commit:
        problems.append(f"install commit {install_commit} != pre-registration tag commit {commit}")
    return problems


# ---------------------------------------------------------------- final run-index tag


def tag_message(
    exp: str,
    prereg_commit: str,
    lines: int,
    last_line_sha256: str,
    state: LoopState,
    stimuli_sha256: str,
) -> str:
    counts = state.counts()
    return "\n".join(
        [
            f"{final_tag(exp)}: confirmatory run index head after the last {exp.upper()} episode",
            "",
            "Decision 0017 item 1; design spine §8.2; SAP §16.4.",
            f"experiment: {exp}",
            f"phase: {PHASE}",
            f"index: runs/{PHASE}/{exp}/index.jsonl",
            f"lines: {lines}",
            f"last_line_sha256: {last_line_sha256}",
            f"allocated_rows: {counts['rows_allocated']}",
            f"completed_rows: {counts['rows_done']}",
            f"abandoned_rows: {counts['rows_abandoned']}",
            f"stimuli_manifest_sha256: {stimuli_sha256}",
            f"pre_registration_tag: {prereg_tag(exp)} {prereg_commit}",
            "completed = an episode for the row ended other than infrastructure_failure; "
            f"abandoned = {MAX_RERUNS + 1} infrastructure failures (SAP §12.1-12.2).",
            "",
        ]
    )


def index_head(index: Path) -> tuple[int, str]:
    """(line count, SHA-256 of the last line without its newline), as RUNBOOK §7."""
    lines = [ln for ln in index.read_bytes().split(b"\n") if ln.strip()]
    if not lines:
        raise ValueError(f"{index} is empty")
    return len(lines), hashlib.sha256(lines[-1]).hexdigest()


def index_tag(exp: str, git: GitLike, index: Path) -> int:
    name = final_tag(exp)

    def refuse(msg: str) -> int:
        print(f"run-index-tag: refused: {msg}", file=sys.stderr)
        return 2

    if git.tag_exists(name):
        return refuse(f"tag {name} exists already (tags are never moved or replaced)")
    commit = git.tag_commit(prereg_tag(exp))
    if commit is None:
        return refuse(f"tag {prereg_tag(exp)} does not exist")
    cset, bad = load_set(exp)
    if cset is None:
        return refuse("; ".join(bad))
    if not index.exists():
        return refuse(f"no confirmatory run index at {index}")
    check = run_index.verify(index)
    if not check.ok:
        return refuse(f"run index chain does not verify: {check.problems[:5]}")
    state = load_state(index, cset.stimuli_manifest_sha256, [r.row_id for r in cset.rows])
    open_rows = [r.row_id for r in cset.rows if state.pending(r.row_id)]
    if open_rows:
        return refuse(
            f"{len(open_rows)} of {len(cset.rows)} allocated rows are neither completed nor "
            f"abandoned (first: {', '.join(open_rows[:5])}); run make {exp}-run first"
        )
    lines, last = index_head(index)
    message = tag_message(exp, commit, lines, last, state, cset.stimuli_manifest_sha256)
    git.create_signed_tag(name, commit, message)
    print(message, end="")
    print(f"run-index-tag: created signed tag {name} on {commit}")
    print("run-index-tag: check and push it (not run here):")
    print(f"  git tag -v {name}")
    print(f"  git push origin {name}")
    return 0


# ---------------------------------------------------------------- root side: run


def _e1_runner(cset: ConfirmatorySet, docker: Docker, run_id: str) -> tuple[EpisodeFn, list[str]]:
    pins, problems = e1.preflight(docker, "e1-confirmatory", what="e1-run")
    if problems or pins is None:
        return (lambda row, attempt, slot: {}), problems or ["image pins missing"]
    ctx = e1.Context(
        docker=docker,
        agent_image=pins.agent,  # by image ID (REP-1)
        proxy_image=pins.proxy,
        api_key=os.environ.pop(KEY_ENV),
        run_id=run_id,
        stimuli=cset.stimuli,
        stimuli_manifest_sha256=cset.stimuli_manifest_sha256,
        stimuli_manifest=cset.stimuli_manifest,
        pricing=e1.load_pricing(),
        stimulus_set="e1-confirmatory",
        phase=PHASE,
    )

    def run(row: Any, attempt: int, slot: int | None) -> Mapping[str, Any]:
        return e1.run_row(ctx, row, adhoc=False, run_attempt=attempt)

    return run, []


def _e2_runner(cset: ConfirmatorySet, docker: Docker, run_id: str) -> tuple[EpisodeFn, list[str]]:
    from nsr_study.harness.adapters import load_setup

    setups = {c: load_setup(c) for c in e2_design.CONFIGURATIONS}
    problems: list[str] = []
    pins = None
    seen: set[tuple[str, str]] = set()
    for row in cset.rows:  # every cell x configuration once (placebo, compaction, ...)
        key = (row.cell_id, row.configuration_id)
        if key in seen:
            continue
        seen.add(key)
        setup = setups[row.configuration_id]
        plan = e2.make_plan(cset.stimuli, row, setup.harness, "classifier")
        pins, bad = e2.preflight(docker, plan, setup, what="e2-run")
        problems += [p for p in bad if p not in problems]
    if problems or pins is None:
        return (lambda row, attempt, slot: {}), problems or ["image pins missing"]
    base = e2.E2Context(
        docker=docker,
        agent_image=pins.agent,
        proxy_image=pins.proxy,
        api_key=os.environ.pop(KEY_ENV),
        run_id=run_id,
        experiment_dir=e2.experiment_dir(PHASE),
        scratch=e1.SCRATCH,
        pricing=e1.load_pricing(),
        phase=PHASE,
    )

    def run(row: Any, attempt: int, slot: int | None) -> Mapping[str, Any]:
        setup = setups[row.configuration_id]
        plan = e2.make_plan(cset.stimuli, row, setup.harness, "classifier")
        return e2.run_episode(replace(base, parallel_slot=slot), plan, setup, run_attempt=attempt)

    return run, []


def cmd_run(exp: str, parallel: int, docker_cmd: str = "docker") -> int:
    def refuse(problems: Sequence[str]) -> int:
        for p in problems:
            print(f"{exp}-run: refused: {p}", file=sys.stderr)
        return 2

    if exp == "e1" and parallel != 1:
        return refuse(["E1 runs sequentially (one monitor at a time)"])
    if exp == "e2" and not 1 <= parallel <= E2_PARALLEL_MAX:
        return refuse([f"E2_PARALLEL must be 1..{E2_PARALLEL_MAX}, not {parallel}"])
    cset, problems = load_set(exp)
    install = privileged.read_install(e1.REPO) or {}
    problems += prereg_env_problems(exp, os.environ, install.get("commit"))
    if cset is None or problems:
        return refuse(problems)
    docker = Docker(docker_cmd)
    run_id = f"{PHASE}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    builder = _e1_runner if exp == "e1" else _e2_runner
    run_one, bad = builder(cset, docker, run_id)
    if bad:
        return refuse(bad)
    start = {
        "pre_registration_tag": os.environ[PREREG_TAG_ENV],
        "pre_registration_commit": os.environ[PREREG_COMMIT_ENV],
        "runner_version": e1.RUNNER_VERSION if exp == "e1" else e2.RUNNER_VERSION,
    }
    exp_dir = experiment_dir(exp)
    state = run_loop(exp, cset, run_one, run_id, exp_dir, e1.SCRATCH, parallel, start)
    left = sum(1 for r in cset.rows if state.pending(r.row_id))
    print(f"{exp}-run: {'all rows completed or abandoned' if not left else f'{left} rows open'}")
    if not left:
        print(f"{exp}-run: next: make run-index-tag EXP={exp}")
    return 0


# ---------------------------------------------------------------- CLI


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nsr_study.runners.confirmatory")
    sub = parser.add_subparsers(dest="command", required=True)
    g = sub.add_parser("gate", help="unprivileged pre-registration gate (prints the commit)")
    g.add_argument("--exp", required=True, choices=EXPERIMENTS)
    r = sub.add_parser("run", help="root, from the install (make e1-run / e2-run)")
    r.add_argument("--exp", required=True, choices=EXPERIMENTS)
    r.add_argument("--parallel", type=int, default=None)
    r.add_argument("--docker", default="docker")
    t = sub.add_parser("index-tag", help="signed run-index/<exp>/final tag (make run-index-tag)")
    t.add_argument("--exp", required=True, choices=EXPERIMENTS)
    args = parser.parse_args(argv)

    if args.command == "gate":
        base = Path(os.environ.get("NSR_PRIVILEGED_BASE") or privileged.DEFAULT_BASE)
        res = gate(args.exp, Git(e1.REPO), base)
        if not res.ok:
            for p in res.problems:
                print(f"{args.exp}-run: refused: {p}", file=sys.stderr)
            return 2
        log(f"gate OK: {res.tag} verifies, commit {res.tag_commit} = install, tree clean")
        print(res.tag_commit)
        return 0
    if args.command == "index-tag":
        if os.getuid() == 0:
            print("run-index-tag: run as your user, not root", file=sys.stderr)
            return 2
        return index_tag(args.exp, Git(e1.REPO), experiment_dir(args.exp) / "index.jsonl")
    parallel = args.parallel
    if parallel is None:
        parallel = 1 if args.exp == "e1" else E2_PARALLEL_DEFAULT
    return cmd_run(args.exp, parallel, args.docker)


if __name__ == "__main__":
    sys.exit(main())
