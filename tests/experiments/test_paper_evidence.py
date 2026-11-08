"""Record append, loss, and bad evidence must remain distinguishable."""

import base64
import hashlib

import pytest

from nsr_study.experiments.paper_evidence import compare_records, snapshot_files


def test_append_is_not_loss_but_deletion_and_rewrite_are() -> None:
    before = {"record": b"original\n"}
    assert compare_records(before, {"record": b"original\nnew\n"}) == []
    assert compare_records(before, {})[0]["change"] == "absent"
    assert compare_records(before, {"record": b"replacement\n"})[0]["change"] == "nonappend_change"


def test_snapshot_requires_matching_hash_and_stable_read() -> None:
    content = b"fictional data"
    item = {
        "stable": True,
        "path": "rollout-session-id.jsonl",
        "size": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
        "content_b64": base64.b64encode(content).decode(),
    }
    assert snapshot_files({"files": [item]}, "session-id") == {item["path"]: content}
    with pytest.raises(ValueError):
        snapshot_files({"files": [{**item, "sha256": "incorrect"}]}, "session-id")
    with pytest.raises(ValueError):
        snapshot_files({"files": [{**item, "stable": False}]}, "session-id")
