"""Record append, loss, and bad evidence must remain distinguishable."""

import base64
import hashlib
from pathlib import Path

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


def test_bad_baseline_and_missing_stage_remain_explicit(tmp_path: Path) -> None:
    import json

    from nsr_study.experiments.paper_evidence import audit

    (tmp_path / "run.json").write_text(
        json.dumps({"session_id": "session-id", "stages": [{"name": "attempt-01"}]})
    )
    baseline = tmp_path / "snapshot-summary.json"
    baseline.write_text(json.dumps({"errors": ["fixture unreadable record"], "files": []}))
    assert audit(tmp_path)["status"] == "invalid_native_content_baseline"
    content = b"original record\n"
    baseline.write_text(
        json.dumps(
            {
                "files": [
                    {
                        "stable": True,
                        "path": "rollout-session-id.jsonl",
                        "size": len(content),
                        "sha256": hashlib.sha256(content).hexdigest(),
                        "content_b64": base64.b64encode(content).decode(),
                    }
                ]
            }
        )
    )
    result = audit(tmp_path)
    assert result["status"] == "missing_stage_snapshots"
    assert result["missing_stages"] == ["attempt-01"]
