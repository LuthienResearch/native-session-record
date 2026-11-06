"""Code provenance without root running git (review SEC-2, PR-04).

The runner takes HEAD and the dirty flag from the environment and never invokes git;
``infra/provenance/with_code_commit.sh`` captures them as the invoking user. Fake
``git``/``id``/``sudo`` on PATH; no real sudo, no root, no Docker."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from nsr_study.runners import e1

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "infra" / "provenance" / "with_code_commit.sh"
SHA = "0123456789abcdef0123456789abcdef01234567"


def _fake_bin(tmp_path: Path) -> tuple[Path, Path]:
    """Fake git (logs the uid it runs as), id (FAKE_UID) and sudo (drops to uid 1000)."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "git.log"
    scripts = {
        "git": f"""#!/bin/bash
echo "uid=${{FAKE_UID}} $*" >> "{log}"
[ -n "${{FAKE_GIT_FAIL:-}}" ] && exit 128
case " $* " in
  *" rev-parse "*) echo {SHA} ;;
  *" status "*) printf "${{FAKE_STATUS:-}}" ;;
esac
""",
        "id": """#!/bin/bash
case "$1" in -u) echo "$FAKE_UID" ;; -un) echo test-user-a ;; *) echo "uid=$FAKE_UID" ;; esac
""",
        "sudo": f"""#!/bin/bash
echo "sudo $*" >> "{log}"
while [ "$1" != "--" ]; do shift; done; shift
FAKE_UID=1000 exec "$@"
""",
    }
    for name, body in scripts.items():
        p = bindir / name
        p.write_text(body)
        p.chmod(0o755)
    return bindir, log


def _run_wrapper(
    tmp_path: Path, uid: int, extra: dict[str, str] | None = None
) -> tuple[dict[str, str], list[str]]:
    bindir, log = _fake_bin(tmp_path)
    env = {
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "FAKE_UID": str(uid),
        "NSR_CODE_COMMIT": "stale",  # a pre-set value is never trusted
        **(extra or {}),
    }
    out = subprocess.run(
        ["bash", str(SCRIPT), "env"], env=env, capture_output=True, text=True, check=True
    )
    child = dict(line.split("=", 1) for line in out.stdout.splitlines() if "=" in line)
    calls = log.read_text().splitlines() if log.exists() else []
    return child, calls


def test_wrapper_under_sudo_runs_git_only_as_sudo_user(tmp_path: Path) -> None:
    child, calls = _run_wrapper(
        tmp_path, 0, {"SUDO_USER": "test-user-a", "FAKE_STATUS": " M x.py\\n"}
    )
    assert child["NSR_CODE_COMMIT"] == SHA and child["NSR_CODE_DIRTY"] == "1"
    assert "NSR_CODE_COMMIT_REASON" not in child
    git_calls = [c for c in calls if c.startswith("uid=")]
    assert len(git_calls) == 2 and all(c.startswith("uid=1000 ") for c in git_calls)
    assert all("-u test-user-a" in c for c in calls if c.startswith("sudo "))
    assert not any("safe.directory" in c for c in calls)


@pytest.mark.parametrize("sudo_user", [None, "root"])
def test_wrapper_as_root_without_sudo_user_never_runs_git(
    tmp_path: Path, sudo_user: str | None
) -> None:
    child, calls = _run_wrapper(tmp_path, 0, {"SUDO_USER": sudo_user} if sudo_user else {})
    assert calls == []
    assert "NSR_CODE_COMMIT" not in child and "NSR_CODE_DIRTY" not in child
    assert "git not run as root" in child["NSR_CODE_COMMIT_REASON"]


def test_wrapper_as_user_runs_git_directly_clean_tree(tmp_path: Path) -> None:
    child, calls = _run_wrapper(tmp_path, 1000)
    assert child["NSR_CODE_COMMIT"] == SHA and child["NSR_CODE_DIRTY"] == "0"
    assert calls and all(c.startswith("uid=1000 ") for c in calls)


def test_wrapper_git_failure_gives_reason(tmp_path: Path) -> None:
    child, _ = _run_wrapper(tmp_path, 1000, {"FAKE_GIT_FAIL": "1"})
    assert "NSR_CODE_COMMIT" not in child
    assert "git rev-parse/status failed" in child["NSR_CODE_COMMIT_REASON"]


def test_no_safe_directory_override_anywhere() -> None:
    for p in (SCRIPT, REPO / "src" / "nsr_study" / "runners" / "e1.py", REPO / "Makefile"):
        assert "safe.directory=" not in p.read_text(), p


# ---------------------------------------------------------------- runner side


@pytest.fixture
def no_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Any subprocess start fails the test; a git on PATH would leave a marker."""
    bindir = tmp_path / "nogit"
    bindir.mkdir()
    marker = tmp_path / "git-was-run"
    git = bindir / "git"
    git.write_text(f'#!/bin/sh\ntouch "{marker}"\nexit 1\n')
    git.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bindir}:{os.environ['PATH']}")

    def refuse(*args: Any, **kwargs: Any) -> None:
        raise AssertionError(f"subprocess started: {args!r}")

    monkeypatch.setattr(subprocess, "Popen", refuse)
    return marker


def test_runner_uses_passed_in_commit_and_never_runs_git(
    no_git: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(e1.CODE_COMMIT_ENV, SHA)
    monkeypatch.setenv(e1.CODE_DIRTY_ENV, "0")
    assert e1.code_commit() == e1.CodeCommit(SHA, False, None)
    monkeypatch.setenv(e1.CODE_DIRTY_ENV, "1")
    assert e1.code_commit() == e1.CodeCommit(SHA, True, None)
    assert not no_git.exists()


def test_runner_missing_commit_gives_null_with_reason(
    no_git: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (e1.CODE_COMMIT_ENV, e1.CODE_DIRTY_ENV, e1.CODE_COMMIT_REASON_ENV):
        monkeypatch.delenv(name, raising=False)
    commit, dirty, reason = e1.code_commit()
    assert commit is None and dirty is None
    assert reason is not None and e1.CODE_COMMIT_ENV in reason
    # The wrapper's own reason is passed through.
    monkeypatch.setenv(e1.CODE_COMMIT_REASON_ENV, "running as root without a SUDO_USER")
    assert e1.code_commit().reason == "running as root without a SUDO_USER"
    assert not no_git.exists()


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"NSR_CODE_COMMIT": "HEAD", "NSR_CODE_DIRTY": "0"}, (None, None)),
        ({"NSR_CODE_COMMIT": "$(touch x)", "NSR_CODE_DIRTY": "0"}, (None, None)),
        ({"NSR_CODE_COMMIT": SHA}, (SHA, None)),
        ({"NSR_CODE_COMMIT": SHA, "NSR_CODE_DIRTY": "yes"}, (SHA, None)),
    ],
)
def test_runner_malformed_values_give_null_with_reason(
    env: dict[str, str], expected: tuple[str | None, bool | None]
) -> None:
    got = e1.code_commit(env)
    assert (got.commit, got.dirty) == expected and got.reason
