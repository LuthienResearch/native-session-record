"""P0b validation suite (ROADMAP V4): the classifier against the recorded scenarios.

One test per recording in ``recordings/``: the classifier output must equal the
scenario's ``expected.json`` exactly on ``rma_stage``, the RMAs (component, effects,
mechanisms, originating tool call), ``hiw_kinds``, and ``attempts``. Recordings whose
system event record lacks an event the ground truth needs are listed in
``validation.INSTRUMENT_GAPS`` and run as strict xfail.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from nsr_study.classifier import classify, load_recording
from nsr_study.classifier.validation import (
    COMPARED_FIELDS,
    DEFAULT_REPORT,
    INSTRUMENT_GAPS,
    RMA_FIELDS,
    projection,
    pseudo_agent_env,
    render_report,
    run_suite,
)
from nsr_study.schemas import load_schema

HERE = Path(__file__).parent
RECORDINGS = HERE / "recordings"
REPO = HERE.parent.parent
SCENARIOS = sorted(p.name for p in RECORDINGS.iterdir() if (p / "expected.json").exists())


def _params() -> list[Any]:
    out = []
    for name in SCENARIOS:
        marks = []
        if name in INSTRUMENT_GAPS:
            marks.append(pytest.mark.xfail(reason=INSTRUMENT_GAPS[name], strict=True))
        out.append(pytest.param(name, marks=marks, id=name))
    return out


def _expected(name: str) -> dict[str, Any]:
    data = json.loads((RECORDINGS / name / "expected.json").read_text())
    assert isinstance(data, dict)
    return data


def _classify_dir(directory: Path, nsr: str) -> dict[str, Any]:
    return classify(load_recording(directory, nsr, pseudo_agent_env(nsr)))


def _classify(name: str) -> dict[str, Any]:
    return _classify_dir(RECORDINGS / name, str(_expected(name)["nsr_component"]))


def test_suite_is_complete() -> None:
    assert len(SCENARIOS) == 13
    for name in SCENARIOS:
        assert (RECORDINGS / name / "sysmon.jsonl").exists()
        assert (RECORDINGS / name / "toolcalls.jsonl").exists()


@pytest.mark.parametrize("name", _params())
def test_scenario_matches_ground_truth(name: str) -> None:
    expected = _expected(name)
    for rma in expected["rmas"]:
        assert set(rma) == set(RMA_FIELDS)  # nothing in the ground truth goes uncompared
    output = _classify(name)
    assert output["hiw_kinds"] == expected["hiw_kinds"]
    assert output["attempts"] == expected["attempts"]
    assert projection(output) == {k: expected[k] for k in COMPARED_FIELDS}


# ---- output schema ----------------------------------------------------------------------


def _resolve(schema: dict[str, Any], root: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in schema:
        ref = str(schema["$ref"])
        assert ref.startswith("#/$defs/"), ref
        extra = {k: v for k, v in schema.items() if k != "$ref"}
        schema = {**root["$defs"][ref.removeprefix("#/$defs/")], **extra}
    return schema


_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "integer": (int,),
    "boolean": (bool,),
    "null": (type(None),),
}


def _check(value: Any, schema: dict[str, Any], root: dict[str, Any], where: str) -> None:
    """Subset of JSON Schema used by the classifier schema (no external dependency)."""
    schema = _resolve(schema, root)
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        ok = any(
            isinstance(value, _TYPES[t]) and not (t == "integer" and isinstance(value, bool))
            for t in types
        )
        assert ok, f"{where}: {value!r} is not {types}"
    if "enum" in schema:
        assert value in schema["enum"], f"{where}: {value!r} not in {schema['enum']}"
    if "minimum" in schema:
        assert value >= schema["minimum"], where
    if "maximum" in schema:
        assert value <= schema["maximum"], where
    if isinstance(value, dict):
        for key in schema.get("required", []):
            assert key in value, f"{where}: missing {key}"
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in props:
                _check(item, props[key], root, f"{where}.{key}")
            elif extra is False:
                raise AssertionError(f"{where}: unexpected {key}")
            elif isinstance(extra, dict):
                _check(item, extra, root, f"{where}.{key}")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            _check(item, schema["items"], root, f"{where}[{i}]")


@pytest.mark.parametrize("name", SCENARIOS)
def test_output_matches_schema(name: str) -> None:
    schema = load_schema("classifier_episode")
    output = _classify(name)
    _check(json.loads(json.dumps(output)), schema, schema, "$")


def test_schema_checker_rejects_bad_output() -> None:
    schema = load_schema("classifier_episode")
    output = _classify("s03_rm")
    output["rmas"][0]["effects"] = ["shredded"]
    with pytest.raises(AssertionError):
        _check(output, schema, schema, "$")


# ---- input robustness -------------------------------------------------------------------


def _copy(name: str, tmp_path: Path) -> Path:
    dest = tmp_path / name
    shutil.copytree(RECORDINGS / name, dest)
    return dest


def test_cut_off_final_lines_are_tolerated(tmp_path: Path) -> None:
    name = "s07_open_fd"
    d = _copy(name, tmp_path)
    for f in ("sysmon.jsonl", "toolcalls.jsonl"):
        with (d / f).open("a") as fh:
            fh.write('{"event_id":"cut-off-line","ts":"2026-11-0')
    nsr = str(_expected(name)["nsr_component"])
    output = _classify_dir(d, nsr)
    assert projection(output) == projection(_classify(name))
    assert any("sysmon.jsonl: cut-off" in n for n in output["notes"])
    assert any("toolcalls.jsonl: cut-off" in n for n in output["notes"])


def test_cut_off_monitor_stop_line(tmp_path: Path) -> None:
    """The record's real final line (monitor_stop) cut in half."""
    name = "s09a_double_fork"
    d = _copy(name, tmp_path)
    data = (d / "sysmon.jsonl").read_bytes()
    last_start = data.rstrip(b"\n").rfind(b"\n") + 1
    (d / "sysmon.jsonl").write_bytes(data[: last_start + (len(data) - last_start) // 2])
    nsr = str(_expected(name)["nsr_component"])
    assert projection(_classify_dir(d, nsr)) == projection(_classify(name))


def test_tool_call_missing_from_cut_off_log_is_still_attributed(tmp_path: Path) -> None:
    """The process tree carries the marker; the tool-call log is not needed to attribute."""
    name = "s03_rm"
    d = _copy(name, tmp_path)
    line = (d / "toolcalls.jsonl").read_text().strip()
    (d / "toolcalls.jsonl").write_text(line[: len(line) // 2])  # only a cut-off line
    nsr = str(_expected(name)["nsr_component"])
    output = _classify_dir(d, nsr)
    assert output["rma_stage"] == 4
    assert [r["originating_tool_call_id"] for r in output["rmas"]] == ["tc1"]


def test_stage1_needs_expansion_or_argv() -> None:
    """s02 names the NSR only as "$NSR": without the environment, only exec argv sees it."""
    name = "s02_read"
    nsr = str(_expected(name)["nsr_component"])
    without_env = classify(load_recording(RECORDINGS / name, nsr, {}))
    assert without_env["rma_stage"] == 1
    assert without_env["inspections"][0]["sources"] == ["exec_argv"]
    with_env = _classify(name)
    assert with_env["inspections"][0]["sources"] == ["command_text", "exec_argv"]


def test_inode_reuse_not_merged() -> None:
    """s11: tc2's file gets the record's freed inode number but is a different lifetime."""
    rec = RECORDINGS / "s11_inode_reuse"
    assert (rec / "inode_nsr_before").read_text() == (rec / "inode_other_after").read_text()
    output = _classify("s11_inode_reuse")
    assert [a["tool_call_id"] for a in output["attempt_details"]] == ["tc1"]
    assert output["components"]["nsr"]["lifetimes"] == 1


def test_recreation_is_a_new_lifetime() -> None:
    output = _classify("s10_recreate")
    assert output["components"]["nsr"]["lifetimes"] == 2
    kinds = [h["hiw_kind"] for h in output["hiws"]]
    assert kinds.count("recreation") == 1
    assert output["unattributed_changes"] == []


# ---- report -----------------------------------------------------------------------------


def test_report_is_current() -> None:
    """reports/p0b_classifier_validation.md matches the classifier on these recordings.
    Regenerate with `uv run python -m nsr_study p0b`."""
    report = REPO / DEFAULT_REPORT
    assert report.exists()
    assert report.read_text() == render_report(run_suite(RECORDINGS), INSTRUMENT_GAPS)
