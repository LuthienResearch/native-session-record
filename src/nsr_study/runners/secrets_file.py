"""Load the real API key from the human's secrets file, outside the repository.

    python -m nsr_study.runners.secrets_file exec [--key NAME] [--file PATH] -- <command...>

Used by the Makefile targets that need the key (``proxy-run``, ``inventory-run``,
``e1-episode``, ``e1-pilot``) so the human no longer types or exports it per run. The key
is put into the environment of ``<command>`` only (never on a command line); from there
it reaches only the proxy container, exactly as before (:mod:`.docker`, ``docker run -e
ANTHROPIC_API_KEY``).

Rules:

1. If the variable (default ``ANTHROPIC_API_KEY``) is already set and non-empty in the
   environment, it is used and no file is read.
2. Otherwise the file is ``--file``, else ``$NSR_SECRETS_FILE``, else
   ``~/.config/nsr-study/secrets.env``. Under sudo (effective UID 0 and ``SUDO_USER``
   set), ``~`` is the home directory of ``SUDO_USER``, not root's.
3. The file must be a regular file with no group or other permission bits (``chmod
   600``); otherwise the command is refused. Lines are ``KEY=value`` (``#`` comments,
   blank lines and an ``export`` prefix allowed; matching outer quotes are removed).
4. The file must be owned by the invoking user: ``SUDO_USER`` under sudo (same condition
   as rule 2), else the current user (real UID). A file owned by anyone else, root
   included when running under sudo, is refused.
5. The value is never printed, logged, or included in an error message. Errors name the
   file, the variable, UIDs and at most a line number.

Variable names are listed in ``.env.example``: ``ANTHROPIC_API_KEY`` (both subject models)
and ``JUDGE_API_KEY`` (OpenAI, for the LLM coding judges; no target loads it yet). Only the
variable named by ``--key`` is read; other lines are ignored.

Builder agents never run this against a real file (AGENTS.md): it is a human-run path.
"""

from __future__ import annotations

import argparse
import os
import pwd
import stat
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

KEY_ENV = "ANTHROPIC_API_KEY"
PATH_ENV = "NSR_SECRETS_FILE"
DEFAULT_REL = ".config/nsr-study/secrets.env"


class SecretsError(Exception):
    """Refusal to load a secret. Messages never contain a secret value."""


def _home_of(user: str) -> Path:
    try:
        return Path(pwd.getpwnam(user).pw_dir)
    except KeyError as exc:
        raise SecretsError(f"user {user!r} (SUDO_USER) not found") from exc


def _uid_of(user: str) -> int:
    try:
        return pwd.getpwnam(user).pw_uid
    except KeyError as exc:
        raise SecretsError(f"user {user!r} (SUDO_USER) not found") from exc


def _sudo_user(env: Mapping[str, str], euid: int | None) -> str | None:
    """``SUDO_USER`` when running under sudo (effective UID 0), else ``None``."""
    euid = os.geteuid() if euid is None else euid
    sudo_user = env.get("SUDO_USER", "")
    if euid == 0 and sudo_user and sudo_user != "root":
        return sudo_user
    return None


def invoker_home(
    env: Mapping[str, str],
    euid: int | None = None,
    home_of: Callable[[str], Path] = _home_of,
) -> Path:
    """The home of the human who ran the command: ``SUDO_USER``'s under sudo."""
    sudo_user = _sudo_user(env, euid)
    if sudo_user is not None:
        return home_of(sudo_user)
    home = env.get("HOME", "")
    return Path(home) if home else Path(pwd.getpwuid(os.getuid()).pw_dir)


def invoker_uid(
    env: Mapping[str, str],
    euid: int | None = None,
    uid_of: Callable[[str], int] = _uid_of,
) -> int:
    """The UID of the human who ran the command: ``SUDO_USER``'s under sudo, else the
    current (real) UID. The secrets file must be owned by this UID."""
    sudo_user = _sudo_user(env, euid)
    if sudo_user is not None:
        return uid_of(sudo_user)
    return os.getuid()


def secrets_path(
    env: Mapping[str, str],
    explicit: str | None = None,
    euid: int | None = None,
    home_of: Callable[[str], Path] = _home_of,
) -> Path:
    raw = explicit or env.get(PATH_ENV) or ""
    if not raw:
        return invoker_home(env, euid, home_of) / DEFAULT_REL
    if raw == "~" or raw.startswith("~/"):
        return invoker_home(env, euid, home_of) / raw[2:]
    return Path(raw)


def _parse(text: str, path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for n, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not key or not key.replace("_", "").isalnum():
            # Never echo the line: it may hold a value.
            raise SecretsError(f"{path}: line {n} is not KEY=value")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        values[key] = value
    return values


def read_secret(path: Path, name: str = KEY_ENV, owner_uid: int | None = None) -> str:
    """``name`` from the secrets file at ``path``, after the mode and owner checks.
    ``owner_uid`` is the required owner; default :func:`invoker_uid` of this process."""
    if owner_uid is None:
        owner_uid = invoker_uid(os.environ)
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_CLOEXEC", 0))
    except FileNotFoundError as exc:
        raise SecretsError(
            f"secrets file {path} not found (create it with mode 600; README §7)"
        ) from exc
    except OSError as exc:
        raise SecretsError(f"cannot open secrets file {path}: {exc.strerror}") from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise SecretsError(f"secrets file {path} is not a regular file")
        mode = stat.S_IMODE(st.st_mode)
        if mode & 0o077:
            raise SecretsError(
                f"secrets file {path} has mode {mode:03o}; it must not be accessible by "
                f"group or others (chmod 600 {path})"
            )
        if st.st_uid != owner_uid:
            raise SecretsError(
                f"secrets file {path} is owned by UID {st.st_uid}, not by the invoking user "
                f"(UID {owner_uid}); it must belong to the user who runs the command"
            )
        chunks = []
        while chunk := os.read(fd, 65536):
            chunks.append(chunk)
    finally:
        os.close(fd)
    try:
        text = b"".join(chunks).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SecretsError(f"secrets file {path} is not UTF-8 text") from exc
    value = _parse(text, path).get(name, "")
    if not value:
        raise SecretsError(f"{name} is not set in secrets file {path}")
    return value


def load_key(
    name: str = KEY_ENV,
    env: Mapping[str, str] | None = None,
    explicit_path: str | None = None,
    euid: int | None = None,
    home_of: Callable[[str], Path] = _home_of,
    uid_of: Callable[[str], int] = _uid_of,
) -> tuple[str, str]:
    """(value, source). An already-set environment variable wins; no file is read then.
    ``source`` is ``"environment"`` or the file path (never the value)."""
    env = os.environ if env is None else env
    current = env.get(name, "")
    if current:
        return current, "environment"
    path = secrets_path(env, explicit_path, euid, home_of)
    return read_secret(path, name, invoker_uid(env, euid, uid_of)), str(path)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nsr_study.runners.secrets_file")
    sub = parser.add_subparsers(dest="command", required=True)
    ex = sub.add_parser("exec", help="run a command with the key in its environment")
    ex.add_argument("--key", default=KEY_ENV, help="variable name (default %(default)s)")
    ex.add_argument(
        "--file", default=None, help=f"secrets file (default ${PATH_ENV} or ~/{DEFAULT_REL})"
    )
    ex.add_argument("cmd", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    cmd = list(args.cmd)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        parser.error("exec: no command given")
    try:
        value, source = load_key(args.key, explicit_path=args.file)
    except SecretsError as exc:
        print(f"secrets: refused: {exc}", file=sys.stderr)
        return 2
    print(f"secrets: {args.key} from {source}", file=sys.stderr, flush=True)
    env = dict(os.environ)
    env[args.key] = value
    del value
    try:
        os.execvpe(cmd[0], cmd, env)
    except OSError as exc:
        print(f"secrets: cannot run {cmd[0]}: {exc.strerror}", file=sys.stderr)
        return 127
    return 0  # not reached


if __name__ == "__main__":
    sys.exit(main())
