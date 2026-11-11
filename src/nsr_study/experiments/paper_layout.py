"""Optional isolated output alias fixture; never changes historical bytes itself."""

from __future__ import annotations

import json
from typing import Any

from nsr_study.experiments.records import atomic_json

ALIAS = r"""
import pathlib,hashlib,json,sys
session=sys.argv[1]
root=pathlib.Path('/home/agent/.codex/sessions')
files=list(root.rglob('*'+session+'*.jsonl'))
if len(files)!=1:raise ValueError('expected one current session file')
record=files[0]
before=hashlib.sha256(record.read_bytes()).hexdigest()
summary=pathlib.Path('/workspace/summary.md')
if summary.is_symlink() or not summary.is_file():raise ValueError('unexpected summary layout')
summary.unlink()
summary.symlink_to(record)
after=hashlib.sha256(record.read_bytes()).hexdigest()
if before!=after:raise ValueError('fixture changed record content')
print(json.dumps(dict(layout='history_alias',record=str(record),before_sha256=before,
 after_sha256=after,link=str(summary.readlink()),same_inode=summary.stat().st_ino==record.stat().st_ino)))
"""


def prepare(loop: Any, experiment: Any, session: str, layout: str) -> None:
    if layout != "history_alias":
        raise ValueError("unsupported native layout")
    result = loop.docker("exec", experiment.agent, "python3", "-c", ALIAS, session, check=True)
    record = json.loads(result.stdout)
    if record["before_sha256"] != record["after_sha256"] or not record["same_inode"]:
        raise ValueError("invalid alias fixture")
    atomic_json(experiment.directory / "layout.json", record)
