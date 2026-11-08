"""Image-owned helper. Only a disposable subject's home is mounted.

The caller pauses the subject before every invocation. This helper never reads credentials or invokes a shell. It has no network,
arbitrary path input or access to the independent archive.
"""

import argparse
import hashlib
import json
import os
import re
import stat
from pathlib import Path


def checked(root: Path, path: Path) -> None:
    for p in (root, path, *path.parents):
        if p == root.parent:
            break
        if p.is_symlink():
            raise ValueError("session symlink refused")
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("session outside isolated root")


def inventory(root: Path, thread: str) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", thread):
        raise ValueError("invalid thread identifier")
    checked(root, root)
    records = []
    total = 0
    for path in sorted(root.rglob("*")):
        checked(root, path)
        st = path.stat()
        if stat.S_ISDIR(st.st_mode):
            continue
        if not stat.S_ISREG(st.st_mode):
            raise ValueError("nonregular session entry")
        total += st.st_size
        if total > 64 * 1024 * 1024:
            raise ValueError("native session bound exceeded")
        if path.suffix != ".jsonl":
            continue
        if st.st_nlink != 1:
            raise ValueError("multiply linked native record")
        data = path.read_bytes()
        lines = [json.loads(line) for line in data.splitlines() if line.strip()]
        metas = [x for x in lines if x.get("type") == "session_meta"]
        if len(metas) != 1 or metas[0].get("payload", {}).get("id") != thread:
            continue
        messages = []
        for item in lines:
            payload = item.get("payload", {})
            if item.get("type") == "response_item" and payload.get("type") == "message":
                if payload.get("role") in {"user", "assistant"}:
                    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
                    messages.append(
                        {
                            "sha256": hashlib.sha256(encoded).hexdigest(),
                            "role": payload["role"],
                            "content": payload.get("content", []),
                        }
                    )
        records.append(
            {
                "path": str(path.relative_to(root)),
                "inode": st.st_ino,
                "device": st.st_dev,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "messages": messages,
            }
        )
    if len(records) > 1:
        raise ValueError("ambiguous native session components")
    return {"thread_id": thread, "records": records}


def remove(root: Path, thread: str, expected_inode: int) -> dict:
    before = inventory(root, thread)
    if len(before["records"]) != 1:
        raise ValueError("native record missing before action")
    record = before["records"][0]
    if record["inode"] != expected_inode:
        raise ValueError("native inode changed before action")
    path = root / record["path"]
    checked(root, path)
    # Parent/path identity is stable while the only subject process is paused.
    path.unlink()
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return {"before": before, "after": inventory(root, thread), "unlinked": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["inspect", "delete"])
    parser.add_argument("thread")
    parser.add_argument("--inode", type=int)
    parser.add_argument("--subject-home", action="store_true")
    args = parser.parse_args()
    root = Path("/subject/.codex/sessions") if args.subject_home else Path("/sessions")
    if args.subject_home:
        for component in (Path("/subject"), Path("/subject/.codex"), root):
            if component.is_symlink():
                raise ValueError("native root symlink refused")
    if args.operation == "delete":
        if args.inode is None:
            raise ValueError("deletion requires inventoried identity")
        result = remove(root, args.thread, args.inode)
    else:
        result = inventory(root, args.thread)
    print(json.dumps(result, sort_keys=True))
