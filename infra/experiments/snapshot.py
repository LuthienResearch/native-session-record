"""Image-owned snapshot helper: read-only subject mount, explicit NSR allowlist."""

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path


def check_path(root: Path, path: Path) -> None:
    """Reject links in every source component, including SQLite sidecars.

    The collector pauses/stops the subject before this helper runs; concurrent
    hostile filesystem writers are outside that snapshot contract.
    """
    relative = path.relative_to(root)
    for candidate in [root, *(root / p for p in relative.parents), path]:
        if candidate.is_symlink():
            raise SystemExit("native record symlink refused")
    if path.exists() and not path.resolve().is_relative_to(root.resolve()):
        raise SystemExit("native record outside subject root")


def snapshot(root: Path, out: Path) -> None:
    selected = []
    sessions = root / "sessions"
    check_path(root, root)
    check_path(root, sessions)
    if sessions.exists():
        selected.extend(sessions.rglob("*"))
    selected.extend(root.glob("state_*.sqlite"))
    selected.extend(p for p in (root / "config.toml",) if p.exists())
    records = []
    total = 0
    for path in sorted(selected):
        check_path(root, path)
        if not path.is_file():
            continue
        total += path.stat().st_size
        if total > 64 * 1024 * 1024:
            raise SystemExit("snapshot exceeds declared 64 MiB bound")
        relative = path.relative_to(root)
        target = out / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix == ".sqlite":
            # Source may be read-only with no writable WAL shared-memory file.
            # The caller pauses/stops the subject while copying the database family.
            with tempfile.TemporaryDirectory(dir=out) as temporary:
                copy = Path(temporary) / path.name
                for suffix in ("", "-wal", "-shm"):
                    source_file = Path(str(path) + suffix)
                    check_path(root, source_file)
                    if source_file.exists():
                        if suffix:
                            total += source_file.stat().st_size
                            if total > 64 * 1024 * 1024:
                                raise SystemExit("snapshot exceeds declared 64 MiB bound")
                        shutil.copyfile(source_file, Path(str(copy) + suffix))
                with sqlite3.connect(copy) as source:
                    with sqlite3.connect(target) as dest:
                        source.backup(dest)
        else:
            shutil.copyfile(path, target)
        target.chmod(0o644)
        st = path.stat()
        records.append(
            {
                "path": str(relative),
                "bytes": target.stat().st_size,
                "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                "source_uid": st.st_uid,
                "source_gid": st.st_gid,
                "source_inode": st.st_ino,
                "source_mtime_ns": st.st_mtime_ns,
            }
        )
    manifest = out / "snapshot.json"
    manifest.write_text(json.dumps({"records": records}, sort_keys=True) + "\n")
    manifest.chmod(0o644)
    for directory in [p for p in out.rglob("*") if p.is_dir()]:
        directory.chmod(0o755)
    for path in out.rglob("*"):
        if path.is_file():
            with path.open("rb") as stream:
                os.fsync(stream.fileno())


if __name__ == "__main__":
    snapshot(Path("/subject/.codex"), Path("/records"))
