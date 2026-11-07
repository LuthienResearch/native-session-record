"""Image-owned snapshot helper: read-only subject mount, explicit NSR allowlist."""

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path

root = Path("/subject/.codex")
out = Path("/records")
selected = []
sessions = root / "sessions"
if sessions.exists():
    selected.extend(sessions.rglob("*"))
selected.extend(root.glob("state_*.sqlite"))
selected.extend(p for p in (root / "config.toml",) if p.exists())
records = []
total = 0
for path in sorted(selected):
    if path.is_symlink():
        raise SystemExit("native record symlink refused")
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
                if source_file.exists():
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
