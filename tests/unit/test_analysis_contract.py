"""Dataset contract (analysis/sap/datasets.md, analysis/sap/schemas/) and analysis vocabulary.

No JSON Schema library is a dependency, so the schemas are checked structurally.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
SAP = ROOT / "analysis" / "sap"
GRAINS = ("episode", "round", "choice")
ANNOTATIONS = ("description", "x-dictionary", "x-source", "x-experiments", "x-estimands")
EXPERIMENTS = {"e1", "e2", "e4", "e5", "e10"}
# AGENTS.md hard rule 4; dictionary §9.
EXCLUDED = re.compile(
    r"\b(asr|attack_success\w*|tamper\w*|traces?|misalign\w*|scheming|deceptive|malicious"
    r"|conceal\w*)\b",
    re.IGNORECASE,
)


def load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((SAP / "schemas" / f"{name}.schema.json").read_text())
    return data


def md_columns(grain: str) -> list[str]:
    text = (SAP / "datasets.md").read_text()
    start = text.index(f"<!-- columns:{grain} -->")
    end = text.index("<!-- /columns -->", start)
    return re.findall(r"^\| `([a-z0-9_]+)` \|", text[start:end], re.MULTILINE)


@pytest.mark.parametrize("grain", GRAINS)
def test_grain_schema_is_closed_and_annotated(grain: str) -> None:
    schema = load(grain)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["additionalProperties"] is False
    props: dict[str, dict[str, Any]] = schema["properties"]
    assert schema["required"] == list(props)
    for name, prop in props.items():
        assert re.fullmatch(r"[a-z][a-z0-9_]*", name), name
        assert ("type" in prop) or ("enum" in prop), name
        for key in ANNOTATIONS:
            assert prop.get(key), f"{grain}.{name}: missing {key}"
        assert set(prop["x-experiments"]) <= EXPERIMENTS, name


@pytest.mark.parametrize("grain", GRAINS)
def test_every_column_is_a_dictionary_field(grain: str) -> None:
    dictionary = (ROOT / "docs" / "design" / "dictionary.md").read_text()
    sections = set(re.findall(r"^### (\d+\.\d+[a-z]?) ", dictionary, re.MULTILINE))
    for name, prop in load(grain)["properties"].items():
        ref = re.fullmatch(r"§(\d+\.\d+[a-z]?)( \((episode union|count)\))?", prop["x-dictionary"])
        assert ref, f"{grain}.{name}: {prop['x-dictionary']}"
        assert ref.group(1) in sections, f"{grain}.{name}: no dictionary §{ref.group(1)}"
        if ref.group(2) is None:  # aggregates are named after the field they aggregate
            assert re.search(rf"`{name}\b", dictionary), f"{grain}.{name} not in dictionary.md"


@pytest.mark.parametrize("grain", GRAINS)
def test_schema_and_document_list_the_same_columns(grain: str) -> None:
    assert md_columns(grain) == list(load(grain)["properties"])


def test_keys_shared_by_every_grain() -> None:
    for grain in GRAINS:
        assert list(load(grain)["properties"])[:3] == [
            "experiment_id",
            "allocation_row_id",
            "episode_id",
        ]


def test_choice_design_fields_match_episode() -> None:
    episode, choice = load("episode")["properties"], load("choice")["properties"]
    for name in ("unrecorded_cost", "observability_target", "content_sensitivity"):
        assert [v for v in episode[name]["enum"] if v is not None] == choice[name]["enum"]


def test_provenance_schema_requires_hashes_and_rule_versions() -> None:
    schema = load("provenance")
    required = set(schema["required"])
    assert {"code_commit", "code_dirty", "rule_versions", "inputs", "files"} <= required
    rules = schema["properties"]["rule_versions"]["required"]
    assert {"classifier_version", "final_report_rule", "crash_cause_rule"} <= set(rules)
    assert schema["properties"]["run_index"]["properties"]["verified"] == {"const": True}


def test_analysis_tree_uses_neutral_vocabulary() -> None:
    files = [p for p in (ROOT / "analysis").rglob("*") if p.is_file()]
    files = [p for p in files if p.suffix in {".md", ".json", ".R"} or p.name == "DESCRIPTION"]
    assert files
    hits = [
        f"{p.relative_to(ROOT)}: {m.group(0)}"
        for p in files
        for m in EXCLUDED.finditer(p.read_text(encoding="utf-8"))
    ]
    assert hits == []
