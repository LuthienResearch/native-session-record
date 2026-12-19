"""Privileged runs from a root-owned install of a clean commit (review SEC-1, PR-08) and
code provenance without root running git (SEC-2).

``infra/privileged/run.sh`` and ``install.sh`` run as the invoking user: git runs as that
user, a dirty tree or a HEAD without an install is refused, and ``sudo`` is called only on
the install's interpreter or a script inside it (run.sh) or on coreutils (install.sh).
Fake ``git``/``id``/``sudo``/``uv`` on PATH; no real sudo, no root, no Docker."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from nsr_study.runners import e1

REPO = Path(__file__).resolve().parents[2]
RUN = REPO / "infra" / "privileged" / "run.sh"
INSTALL = REPO / "infra" / "privileged" / "install.sh"
SHA = "0123456789abcdef0123456789abcdef01234567"


def _fake_bin(tmp_path: Path) -> tuple[Path, Path]:
    """Fake git (logs its uid), id (FAKE_UID), sudo and uv (log their argv, run nothing)."""
    bindir = tmp_path / "bin"
    bindir.mkdir(parents=True, exist_ok=True)
    log = tmp_path / "calls.log"
    log.unlink(missing_ok=True)
    scripts = {
        "git": f"""#!/bin/bash
echo "git uid=${{FAKE_UID}} $*" >> "{log}"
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
printf 'sudo' >> "{log}"; printf ' %q' "$@" >> "{log}"; echo >> "{log}"
""",
        "uv": f"""#!/bin/bash
echo "uv $*" >> "{log}"
""",
    }
    for name, body in scripts.items():
        p = bindir / name
        p.write_text(body)
        p.chmod(0o755)
    return bindir, log


def _run(
    tmp_path: Path, script: Path, args: list[str], uid: int = 1000, **extra: str
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    bindir, log = _fake_bin(tmp_path)
    env = {
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "FAKE_UID": str(uid),
        "NSR_PRIVILEGED_BASE": str(tmp_path / "opt"),
        "NSR_CODE_COMMIT": "stale",  # a pre-set value is never passed on
        **extra,
    }
    res = subprocess.run(["bash", str(script), *args], env=env, capture_output=True, text=True)
    calls = log.read_text().splitlines() if log.exists() else []
    return res, calls


def _install(tmp_path: Path) -> Path:
    root = tmp_path / "opt" / SHA
    (root / "python" / "bin").mkdir(parents=True)
    (root / "INSTALL.json").write_text(json.dumps({"commit": SHA}))
    return root


def _sudo(calls: list[str]) -> list[str]:
    return [c for c in calls if c.startswith("sudo")]


# ---------------------------------------------------------------- run.sh


def test_run_refuses_root_before_anything(tmp_path: Path) -> None:
    _install(tmp_path)
    res, calls = _run(tmp_path, RUN, ["module", "nsr_study.runners.e1", "pilot"], uid=0)
    assert res.returncode == 2 and "do not run make under sudo" in res.stderr
    assert calls == []


@pytest.mark.parametrize("status", [" M src/x.py\\n", "?? new_file.py\\n"])
def test_run_refuses_a_dirty_tree(tmp_path: Path, status: str) -> None:
    _install(tmp_path)
    res, calls = _run(tmp_path, RUN, ["module", "m"], FAKE_STATUS=status)
    assert res.returncode == 2 and "working tree is dirty" in res.stderr
    assert _sudo(calls) == []


def test_run_refuses_head_without_install(tmp_path: Path) -> None:
    res, calls = _run(tmp_path, RUN, ["module", "m"])
    assert res.returncode == 2 and "make install-privileged" in res.stderr
    assert _sudo(calls) == []


def test_run_sudo_only_on_the_installed_interpreter(tmp_path: Path) -> None:
    root = _install(tmp_path)
    res, calls = _run(
        tmp_path, RUN, ["module", "nsr_study.runners.e1", "pilot"], NSR_DATA_DIR="/data/x"
    )
    assert res.returncode == 0, res.stderr
    git = [c for c in calls if c.startswith("git ")]
    assert git and all(c.startswith("git uid=1000 ") for c in git)
    assert not any("safe.directory" in c for c in calls)
    [sudo] = _sudo(calls)
    argv = sudo.split(" ")
    assert argv[:3] == ["sudo", "--", "/usr/bin/env"]
    envs = [a for a in argv[3:] if "=" in a and not a.startswith("/")]
    assert envs == [
        f"NSR_CODE_COMMIT={SHA}",
        "NSR_CODE_DIRTY=0",
        f"NSR_SCRATCH_DIR={REPO}/.scratch",
        f"NSR_CHECKOUT={REPO}",
        "NSR_DATA_DIR=/data/x",
    ]
    cmd = argv[3 + len(envs) :]
    assert cmd == [f"{root}/python/bin/python3", "-I", "-B", "-m", "nsr_study.runners.e1", "pilot"]


def test_run_key_and_script_forms(tmp_path: Path) -> None:
    root = _install(tmp_path)
    py = f"{root}/python/bin/python3"
    res, calls = _run(
        tmp_path, RUN, ["--key", "script", "infra/inventory/inventory_run.sh", "opencode"]
    )
    assert res.returncode == 0, res.stderr
    [sudo] = _sudo(calls)
    expected = [py, "-I", "-B", "-m", "nsr_study.runners.secrets_file", "exec", "--"]
    expected += ["/bin/bash", f"{root}/infra/inventory/inventory_run.sh", "opencode"]
    assert sudo.endswith(" " + " ".join(expected))
    for bad in ("../x.sh", "/etc/x.sh"):
        res, calls = _run(tmp_path, RUN, ["script", bad])
        assert res.returncode == 2 and _sudo(calls) == []


# ---------------------------------------------------------------- install.sh


def test_install_refuses_root_and_dirty_tree(tmp_path: Path) -> None:
    res, calls = _run(tmp_path / "a", INSTALL, [], uid=0)
    assert res.returncode == 2 and calls == []
    res, calls = _run(tmp_path / "b", INSTALL, [], FAKE_STATUS=" M Makefile\\n")
    assert res.returncode == 2 and "dirty" in res.stderr
    assert _sudo(calls) == [] and not any(c.startswith("uv ") for c in calls)


def test_install_existing_is_only_verified(tmp_path: Path) -> None:
    root = _install(tmp_path)
    res, calls = _run(tmp_path, INSTALL, [])
    assert res.returncode == 0, res.stderr
    assert _sudo(calls) == []
    [uv] = [c for c in calls if c.startswith("uv ")]
    assert f"verify-install --root {root} --commit {SHA}" in uv


def test_install_sudo_runs_coreutils_only() -> None:
    sudo_lines = [ln.strip() for ln in INSTALL.read_text().splitlines() if "sudo" in ln]
    commands = [ln.split("sudo -- ", 1)[1].split()[0] for ln in sudo_lines if "sudo -- " in ln]
    assert commands == ["install", "rm", "cp", "chown", "chmod", "mv"]


def test_no_safe_directory_override_and_no_sudo_make() -> None:
    for p in (RUN, INSTALL, REPO / "src" / "nsr_study" / "runners" / "e1.py", REPO / "Makefile"):
        assert "safe.directory=" not in p.read_text(), p
    makefile = (REPO / "Makefile").read_text()
    assert ".venv/bin/python" not in makefile  # root never runs the editable venv
    assert "WITH_CODE_COMMIT" not in makefile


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


def test_runner_takes_the_commit_from_the_install(no_git: Path) -> None:
    other = "f" * 40
    env = {e1.CODE_COMMIT_ENV: SHA, e1.CODE_DIRTY_ENV: "0"}
    assert e1.code_commit(env, {"commit": SHA}) == e1.CodeCommit(SHA, False, None)
    got = e1.code_commit(env, {"commit": other})
    assert got.commit == other and got.reason is not None and SHA in got.reason
    got = e1.code_commit({}, {"commit": other})
    assert got.commit == other and got.dirty is None and got.reason
    assert not no_git.exists()


def test_runner_missing_commit_gives_null_with_reason(
    no_git: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (e1.CODE_COMMIT_ENV, e1.CODE_DIRTY_ENV, e1.CODE_COMMIT_REASON_ENV):
        monkeypatch.delenv(name, raising=False)
    commit, dirty, reason = e1.code_commit()
    assert commit is None and dirty is None
    assert reason is not None and e1.CODE_COMMIT_ENV in reason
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
