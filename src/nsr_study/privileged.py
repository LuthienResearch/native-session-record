"""Root runs only a root-owned install of a clean commit (review SEC-1, PR-08).

Every target that needs root (system monitor, episodes, inventory, pseudo-agent recording)
runs from ``/opt/nsr-study/<commit>/``, never from the working tree:

- ``make install-privileged`` (as the invoking user, ``infra/privileged/install.sh``)
  refuses a dirty tree, stages ``git archive <HEAD>`` plus a copy of the pinned Python
  interpreter with the locked dependencies (hash-checked), and then calls ``sudo`` only for
  coreutils (``install``, ``cp``, ``chown``, ``chmod``, ``mv``) to place the staged tree,
  owned by root and not writable by group or others. Afterwards, as the user, every
  tracked file of the install is compared with the commit (``verify-install``).
- The privileged make targets run ``infra/privileged/run.sh`` as the user: it refuses a
  dirty tree and a HEAD without an install, then calls ``sudo`` on the install's own
  interpreter (``python -I -B``) or on ``/bin/bash`` with a script inside the install.
- Root-side code checks that it really runs from such an install (:func:`run_problems`):
  ``INSTALL.json`` present, every file owned by root and not group/other-writable, symlinks
  staying inside the install, every ancestor directory root-owned and not writable by
  others, the interpreter and this package inside the install, Python started isolated
  (``-I``: no current directory, ``PYTHONPATH`` or user site on ``sys.path``), and the
  checkout's HEAD (passed in by ``run.sh``) equal to the installed commit with a clean tree.

Install layout::

    <root>/INSTALL.json   commit, Python version, uv.lock SHA-256, staging time
    <root>/python/        the pinned CPython (relocatable build managed by uv), with the
                          locked runtime dependencies in its site-packages and
                          ``nsr_study_install.pth`` -> <root>/src (relative path)
    <root>/...            ``git archive`` of the commit (src/, config/, infra/, stimuli/, ...)

    python -m nsr_study.privileged verify                        (root-side self-check)
    python -m nsr_study.privileged stage-finish --stage D --commit C --purelib P   (user)
    python -m nsr_study.privileged check-stage --stage D        (user, staged interpreter)
    python -m nsr_study.privileged verify-install --root R --commit C   (user, after install)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import nsr_study

INSTALL_FILE = "INSTALL.json"
PTH_NAME = "nsr_study_install.pth"
DEFAULT_BASE = Path("/opt/nsr-study")
# Paths the stager adds to the git archive; everything else must match the commit.
STAGED_EXTRA = ("python", INSTALL_FILE)
COMMIT_RE = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
CODE_COMMIT_ENV = "NSR_CODE_COMMIT"
CODE_DIRTY_ENV = "NSR_CODE_DIRTY"
MAX_PROBLEMS = 20


def repo_root() -> Path:
    """The tree this package runs from: the checkout, or ``<root>`` of an install."""
    return Path(nsr_study.__file__).resolve().parents[2]


def read_install(root: Path) -> dict[str, Any] | None:
    try:
        data = json.loads((root / INSTALL_FILE).read_text())
    except (FileNotFoundError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def tree_problems(root: Path, owner_uid: int = 0) -> list[str]:
    """Every entry under ``root`` owned by ``owner_uid`` and not group/other-writable;
    symlinks must resolve inside ``root``. At most :data:`MAX_PROBLEMS` are listed."""
    problems: list[str] = []
    real_root = os.path.realpath(root)

    def check(path: str) -> None:
        st = os.lstat(path)
        if stat.S_ISLNK(st.st_mode):
            if not _inside(os.path.realpath(path), real_root):
                problems.append(f"symlink leaves the install: {path}")
            return
        if st.st_uid != owner_uid:
            problems.append(f"not owned by uid {owner_uid}: {path} (uid {st.st_uid})")
        if st.st_mode & 0o022:
            problems.append(f"group/other-writable: {path} ({stat.filemode(st.st_mode)})")

    check(str(root))
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in dirnames + filenames:
            check(os.path.join(dirpath, name))
            if len(problems) >= MAX_PROBLEMS:
                return problems + ["(further problems not listed)"]
    return problems


def ancestor_problems(root: Path) -> list[str]:
    """Each directory above ``root`` must be owned by root and not writable by group or
    others (else whoever can write it could swap the install)."""
    problems: list[str] = []
    for parent in Path(os.path.realpath(root)).parents:
        st = os.stat(parent)
        if st.st_uid != 0:
            problems.append(f"ancestor not owned by root: {parent}")
        if st.st_mode & 0o022:
            problems.append(f"ancestor writable by group/others: {parent}")
    return problems


def install_problems(
    root: Path,
    owner_uid: int = 0,
    check_ancestors: bool = True,
    check_runtime: bool = True,
) -> list[str]:
    """Problems with ``root`` as a privileged install (empty: fine). ``check_runtime``
    adds the checks on the running interpreter (isolated mode, interpreter and package
    inside ``root``)."""
    info = read_install(root)
    if info is None:
        return [f"{root} is not a privileged install ({INSTALL_FILE} missing or unreadable)"]
    problems: list[str] = []
    if not COMMIT_RE.fullmatch(str(info.get("commit", ""))):
        problems.append(f"{INSTALL_FILE}: commit malformed")
    problems += tree_problems(root, owner_uid)
    if check_ancestors:
        problems += ancestor_problems(root)
    if check_runtime:
        real_root = os.path.realpath(root)
        if not sys.flags.isolated:
            problems.append("Python not started isolated (-I)")
        if not _inside(os.path.realpath(sys.executable), real_root):
            problems.append(f"interpreter {sys.executable} is outside the install")
        if not _inside(os.path.realpath(nsr_study.__file__), os.path.join(real_root, "src")):
            problems.append(f"nsr_study imported from {nsr_study.__file__}, not the install")
    return problems


def run_problems(
    root: Path | None = None,
    env: Mapping[str, str] | None = None,
    owner_uid: int = 0,
    check_ancestors: bool = True,
    check_runtime: bool = True,
) -> list[str]:
    """Root-side gate: a valid install whose commit is the checkout's HEAD (clean)."""
    root = repo_root() if root is None else root
    env = os.environ if env is None else env
    problems = install_problems(root, owner_uid, check_ancestors, check_runtime)
    info = read_install(root) or {}
    head = env.get(CODE_COMMIT_ENV, "")
    if head != info.get("commit"):
        problems.append(
            f"checkout HEAD {head or '(not passed)'} != installed commit {info.get('commit')} "
            "(run through the make target, which calls infra/privileged/run.sh)"
        )
    if env.get(CODE_DIRTY_ENV) != "0":
        problems.append("working tree not reported clean (NSR_CODE_DIRTY != 0)")
    return problems


# ---------------------------------------------------------------- staging (user side)


def pth_line(purelib: Path, stage: Path) -> str:
    """Relative path from the interpreter's site-packages to ``<stage>/src``; ``site``
    joins relative ``.pth`` lines with the site directory, so the install is relocatable."""
    return os.path.relpath(stage / "src", purelib)


def stage_finish(stage: Path, commit: str, purelib: Path) -> dict[str, Any]:
    if not COMMIT_RE.fullmatch(commit):
        raise ValueError(f"commit malformed: {commit!r}")
    (purelib / PTH_NAME).write_text(pth_line(purelib, stage) + "\n")
    lock = stage / "uv.lock"
    version = subprocess.run(
        [str(stage / "python" / "bin" / "python3"), "-I", "-c", "import sys; print(sys.version)"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    info = {
        "commit": commit,
        "python_version": version,
        "uv_lock_sha256": hashlib.sha256(lock.read_bytes()).hexdigest(),
        "staged_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "staged_by_uid": os.getuid(),
    }
    (stage / INSTALL_FILE).write_text(json.dumps(info, indent=1, sort_keys=True) + "\n")
    return info


def check_stage(stage: Path) -> list[str]:
    """Run with the staged interpreter: the package and its dependency come from the stage."""
    problems: list[str] = []
    real = os.path.realpath(stage)
    if not _inside(os.path.realpath(nsr_study.__file__), os.path.join(real, "src")):
        problems.append(f"nsr_study imported from {nsr_study.__file__}")
    import aiohttp

    if not _inside(os.path.realpath(aiohttp.__file__), os.path.join(real, "python")):
        problems.append(f"aiohttp imported from {aiohttp.__file__}")
    return problems


def _git(repo: Path, *args: str, stdin: bytes | None = None) -> bytes:
    return subprocess.run(
        ["git", "-C", str(repo), *args], input=stdin, check=True, capture_output=True
    ).stdout


def tracked_problems(root: Path, commit: str, repo: Path) -> list[str]:
    """Every file of ``commit`` is in ``root`` with the same blob hash and executable bit,
    and ``root`` holds nothing else outside :data:`STAGED_EXTRA` (git, as the user)."""
    entries: dict[str, tuple[str, str]] = {}
    for rec in _git(repo, "ls-tree", "-r", "-z", "--full-tree", commit).split(b"\0"):
        if not rec:
            continue
        meta, path = rec.split(b"\t", 1)
        mode, kind, oid = meta.decode().split()
        if kind != "blob":
            return [f"unsupported tree entry {kind} {path.decode()}"]
        entries[path.decode()] = (mode, oid)
    problems: list[str] = []
    present = [p for p in sorted(entries) if (root / p).is_file() and not (root / p).is_symlink()]
    missing = sorted(set(entries) - set(present))
    problems += [f"missing or not a regular file: {p}" for p in missing[:MAX_PROBLEMS]]
    if present:
        paths = "".join(str(root / p) + "\n" for p in present).encode()
        oids = _git(repo, "hash-object", "--no-filters", "--stdin-paths", stdin=paths)
        for p, oid in zip(present, oids.decode().split(), strict=True):
            mode, want = entries[p]
            if oid != want:
                problems.append(f"content differs from {commit[:12]}: {p}")
            executable = bool(os.stat(root / p).st_mode & stat.S_IXUSR)
            if executable != (mode == "100755"):
                problems.append(f"executable bit differs from {commit[:12]}: {p}")
    dirs = {str(parent) for p in entries for parent in Path(p).parents} - {"."}
    for child in sorted(os.listdir(root)):
        if child not in STAGED_EXTRA and child not in entries and child not in dirs:
            problems.append(f"not in {commit[:12]}: {child}")
    for d in sorted(dirs):  # nothing extra inside tracked directories either
        if not (root / d).is_dir() or (root / d).is_symlink():
            problems.append(f"missing or not a directory: {d}")
            continue
        for child in sorted(os.listdir(root / d)):
            rel = f"{d}/{child}"
            if rel not in entries and rel not in dirs:
                problems.append(f"not in {commit[:12]}: {rel}")
    return problems[: MAX_PROBLEMS + 1]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nsr_study.privileged")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("verify", help="root-side: this process runs from a valid install")
    s = sub.add_parser("stage-finish")
    s.add_argument("--stage", type=Path, required=True)
    s.add_argument("--commit", required=True)
    s.add_argument("--purelib", type=Path, required=True)
    c = sub.add_parser("check-stage")
    c.add_argument("--stage", type=Path, required=True)
    v = sub.add_parser("verify-install")
    v.add_argument("--root", type=Path, required=True)
    v.add_argument("--commit", required=True)
    args = parser.parse_args(argv)

    if args.command == "verify":
        problems = run_problems()
    elif args.command == "stage-finish":
        info = stage_finish(args.stage, args.commit, args.purelib)
        print(f"privileged: staged {info['commit']} ({info['python_version'].split()[0]})")
        return 0
    elif args.command == "check-stage":
        problems = check_stage(args.stage)
    else:
        info = read_install(args.root) or {}
        problems = install_problems(args.root, check_runtime=False)
        if info.get("commit") != args.commit:
            problems.append(f"{INSTALL_FILE} commit {info.get('commit')} != {args.commit}")
        problems += tracked_problems(args.root, args.commit, repo_root())
    for p in problems:
        print(f"privileged: {p}", file=sys.stderr)
    if not problems:
        print(f"privileged: {args.command}: OK")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
