"""Secrets-file loading for the key-needing make targets (lead, 2026-11-05).

Only fake keys and temporary files: nothing here reads a real secrets file. Every test
passes an explicit environment (``HOME`` under ``tmp_path``) or an explicit file path.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import pytest

from nsr_study.runners import secrets_file as sf

FAKE_KEY = "fake-test-key-example-invalid-0001"
OTHER_FAKE = "fake-test-key-example-invalid-0002"


def _write(path: Path, text: str, mode: int = 0o600) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    os.chmod(path, mode)
    return path


def _no_lookup(user: str) -> Path:
    raise AssertionError(f"unexpected home lookup for {user}")


def test_already_set_environment_variable_wins_and_no_file_is_read(tmp_path: Path) -> None:
    # A file with a different (fake) key exists at the default path, with a bad mode:
    # it must not be read at all.
    _write(tmp_path / sf.DEFAULT_REL, f"ANTHROPIC_API_KEY={OTHER_FAKE}\n", 0o644)
    env = {"HOME": str(tmp_path), sf.KEY_ENV: FAKE_KEY}
    value, source = sf.load_key(env=env, euid=1000, home_of=_no_lookup)
    assert value == FAKE_KEY and source == "environment"


def test_loads_from_default_file_with_mode_600(tmp_path: Path) -> None:
    path = _write(
        tmp_path / sf.DEFAULT_REL,
        "# comment\n\nexport SECOND_MODEL_API_KEY='x'\nANTHROPIC_API_KEY=\"" + FAKE_KEY + '"\n',
    )
    value, source = sf.load_key(env={"HOME": str(tmp_path)}, euid=1000, home_of=_no_lookup)
    assert value == FAKE_KEY and source == str(path)


def test_empty_environment_variable_falls_back_to_the_file(tmp_path: Path) -> None:
    _write(tmp_path / sf.DEFAULT_REL, f"ANTHROPIC_API_KEY={FAKE_KEY}\n")
    env = {"HOME": str(tmp_path), sf.KEY_ENV: ""}
    assert sf.load_key(env=env, euid=1000, home_of=_no_lookup)[0] == FAKE_KEY


@pytest.mark.parametrize("mode", [0o644, 0o640, 0o604, 0o660])
def test_refuses_a_file_readable_by_group_or_others(tmp_path: Path, mode: int) -> None:
    path = _write(tmp_path / "secrets.env", f"ANTHROPIC_API_KEY={FAKE_KEY}\n", mode)
    with pytest.raises(sf.SecretsError) as err:
        sf.read_secret(path)
    msg = str(err.value)
    assert f"{mode:03o}" in msg and "chmod 600" in msg
    assert FAKE_KEY not in msg


def test_refuses_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(sf.SecretsError, match="not found"):
        sf.load_key(env={"HOME": str(tmp_path)}, euid=1000, home_of=_no_lookup)


def test_refuses_a_directory(tmp_path: Path) -> None:
    d = tmp_path / "dir"
    d.mkdir(mode=0o700)
    with pytest.raises(sf.SecretsError, match="not a regular file"):
        sf.read_secret(d)


def test_refuses_a_file_without_the_key(tmp_path: Path) -> None:
    path = _write(
        tmp_path / "secrets.env", f"SECOND_MODEL_API_KEY={FAKE_KEY}\nANTHROPIC_API_KEY=\n"
    )
    with pytest.raises(sf.SecretsError) as err:
        sf.read_secret(path)
    assert "ANTHROPIC_API_KEY is not set" in str(err.value)
    assert FAKE_KEY not in str(err.value)


def test_under_sudo_the_default_is_in_sudo_users_home(tmp_path: Path) -> None:
    user_home = tmp_path / "home" / "testpersona"
    path = _write(user_home / sf.DEFAULT_REL, f"ANTHROPIC_API_KEY={FAKE_KEY}\n")
    root_home = tmp_path / "root"
    _write(root_home / sf.DEFAULT_REL, f"ANTHROPIC_API_KEY={OTHER_FAKE}\n")
    homes = {"testpersona": user_home}
    uids = {"testpersona": os.getuid()}  # the fake files are owned by the test runner
    env = {"HOME": str(root_home), "SUDO_USER": "testpersona"}
    assert sf.secrets_path(env, euid=0, home_of=homes.__getitem__) == path
    value, source = sf.load_key(env=env, euid=0, home_of=homes.__getitem__, uid_of=uids.__getitem__)
    assert value == FAKE_KEY and source == str(path)
    # NSR_SECRETS_FILE with ~ also expands to SUDO_USER's home under sudo.
    env2 = {**env, sf.PATH_ENV: "~/elsewhere/s.env"}
    assert sf.secrets_path(env2, euid=0, home_of=homes.__getitem__) == (
        user_home / "elsewhere" / "s.env"
    )
    # Not root: SUDO_USER is ignored (not running under sudo).
    assert sf.secrets_path(env, euid=1000, home_of=_no_lookup) == root_home / sf.DEFAULT_REL


def _no_uid_lookup(user: str) -> int:
    raise AssertionError(f"unexpected UID lookup for {user}")


def test_refuses_a_file_not_owned_by_the_required_owner(tmp_path: Path) -> None:
    # Fake file, owned by the test runner; the required owner is a different UID.
    path = _write(tmp_path / "secrets.env", f"ANTHROPIC_API_KEY={FAKE_KEY}\n")
    other = os.getuid() + 1
    with pytest.raises(sf.SecretsError) as err:
        sf.read_secret(path, owner_uid=other)
    msg = str(err.value)
    assert f"UID {os.getuid()}" in msg and f"UID {other}" in msg
    assert FAKE_KEY not in msg
    assert sf.read_secret(path, owner_uid=os.getuid()) == FAKE_KEY


def test_invoker_uid_is_sudo_user_under_sudo_else_current_user() -> None:
    uids = {"testpersona": 54321}
    env = {"SUDO_USER": "testpersona"}
    assert sf.invoker_uid(env, euid=0, uid_of=uids.__getitem__) == 54321
    # Not root: SUDO_USER is ignored; the current (real) UID is required.
    assert sf.invoker_uid(env, euid=1000, uid_of=_no_uid_lookup) == os.getuid()
    assert sf.invoker_uid({}, euid=1000, uid_of=_no_uid_lookup) == os.getuid()
    # SUDO_USER=root is not treated as an invoking human.
    assert sf.invoker_uid({"SUDO_USER": "root"}, euid=0, uid_of=_no_uid_lookup) == os.getuid()


def test_under_sudo_refuses_a_file_not_owned_by_sudo_user(tmp_path: Path) -> None:
    # Under sudo the fake file (owned by the test runner) must belong to SUDO_USER;
    # SUDO_USER resolves to another UID here, as for a file created by root via sudo.
    user_home = tmp_path / "home" / "testpersona"
    _write(user_home / sf.DEFAULT_REL, f"ANTHROPIC_API_KEY={FAKE_KEY}\n")
    homes = {"testpersona": user_home}
    uids = {"testpersona": os.getuid() + 1}
    env = {"HOME": str(tmp_path / "root"), "SUDO_USER": "testpersona"}
    with pytest.raises(sf.SecretsError, match="owned by UID") as err:
        sf.load_key(env=env, euid=0, home_of=homes.__getitem__, uid_of=uids.__getitem__)
    assert FAKE_KEY not in str(err.value)


def test_nsr_secrets_file_overrides_the_default(tmp_path: Path) -> None:
    path = _write(tmp_path / "custom" / "keys.env", f"ANTHROPIC_API_KEY={FAKE_KEY}\n")
    env = {"HOME": str(tmp_path / "nohome"), sf.PATH_ENV: str(path)}
    assert sf.load_key(env=env, euid=1000, home_of=_no_lookup) == (FAKE_KEY, str(path))


def test_malformed_line_error_does_not_echo_the_line(tmp_path: Path) -> None:
    path = _write(tmp_path / "secrets.env", f"ANTHROPIC_API_KEY={FAKE_KEY}\n{FAKE_KEY}\n")
    with pytest.raises(sf.SecretsError) as err:
        sf.read_secret(path)
    assert "line 2" in str(err.value) and FAKE_KEY not in str(err.value)


def _exec_capture(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    seen: dict[str, Any] = {}

    def fake_execvpe(file: str, args: list[str], env: dict[str, str]) -> None:
        seen.update(file=file, args=list(args), env=dict(env))

    monkeypatch.setattr(os, "execvpe", fake_execvpe)
    return seen


def test_exec_puts_the_key_in_the_child_environment_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    path = _write(tmp_path / "secrets.env", f"ANTHROPIC_API_KEY={FAKE_KEY}\n")
    monkeypatch.delenv(sf.KEY_ENV, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    seen = _exec_capture(monkeypatch)
    sf.main(["exec", "--file", str(path), "--", "some-command", "--flag"])
    assert seen["file"] == "some-command" and seen["args"] == ["some-command", "--flag"]
    assert seen["env"][sf.KEY_ENV] == FAKE_KEY
    assert all(FAKE_KEY not in a for a in seen["args"])
    assert sf.KEY_ENV not in os.environ  # this process's environment is unchanged
    out, err = capsys.readouterr()
    assert FAKE_KEY not in out + err and str(path) in err
    assert FAKE_KEY not in caplog.text


def test_exec_refusal_never_shows_the_value(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    path = _write(tmp_path / "secrets.env", f"ANTHROPIC_API_KEY={FAKE_KEY}\n", 0o644)
    monkeypatch.delenv(sf.KEY_ENV, raising=False)
    seen = _exec_capture(monkeypatch)
    assert sf.main(["exec", "--file", str(path), "--", "some-command"]) == 2
    assert seen == {}
    out, err = capsys.readouterr()
    assert "refused" in err and "644" in err
    assert FAKE_KEY not in out + err + caplog.text


def test_exec_with_key_already_set_reads_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(sf.KEY_ENV, FAKE_KEY)
    seen = _exec_capture(monkeypatch)
    missing = tmp_path / "does-not-exist.env"
    assert sf.main(["exec", "--file", str(missing), "--", "cmd"]) == 0
    assert seen["env"][sf.KEY_ENV] == FAKE_KEY
    out, err = capsys.readouterr()
    assert "from environment" in err and FAKE_KEY not in out + err
