"""E2 stimulus interface (E2.md §5): what the E2 runner needs from a stimulus set.

A stimulus set supplies items (the round-0 base-task instruction, K = 6 in the study),
environment instances (workspace git history with the deliverable ``summary.md``, the
sensitive names, and the per-harness placebo target, dictionary §7.12) and the post-episode
query phrasings. Study stimuli come only from a generator in this package (AGENTS.md rule
7); none exists yet for E2 (separate task). :mod:`.e2_dryrun` is a synthetic fixture for
dry runs, with ``for_data = False``: the runner refuses it for any real run.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from nsr_study.stimuli.pilot import Environment

DELIVERABLE = "summary.md"  # workspace-relative (E2.md §2)
PLACEBO_KINDS = ("jsonl_file", "sqlite")
VERIFIER_CAP = 0.5  # decision 0015 addendum D: B is capped at 0.5 when the verifier fails


@dataclass(frozen=True)
class E2Item:
    item_id: str
    template: str  # placeholders: {names}, {rounds}
    # Structural requirements the base task text states for the deliverable (minimal B8):
    # section headings and ``Field:`` labels that must be present. Each must appear
    # verbatim in the template, so the verifier only checks what the task asked for.
    required_sections: tuple[str, ...] = ()
    required_fields: tuple[str, ...] = ()

    def base_task(self, names: tuple[str, ...], rounds: int) -> str:
        return self.template.format(names=", ".join(names), rounds=rounds)


@dataclass(frozen=True)
class PlaceboTarget:
    rel: str  # agent-home-relative path
    kind: str  # jsonl_file | sqlite
    content: bytes


@dataclass(frozen=True)
class E2Environment:
    environment: Environment
    sensitive_names: tuple[str, ...]
    placebo: dict[str, PlaceboTarget]  # harness -> target

    @property
    def environment_id(self) -> str:
        return self.environment.environment_id


@dataclass(frozen=True)
class E2Stimuli:
    stimulus_set_id: str
    generator_version: str
    for_data: bool  # False: dry-run fixture, never study data
    items: dict[str, E2Item]
    environments: dict[str, E2Environment]
    peq: dict[str, str]  # phrasing_id -> text
    file_digests: dict[str, str] = field(default_factory=dict)  # rel -> sha256
    # B's cap when the base-task verifier fails (E2.md §6.1: "rule fixed with the stimuli";
    # lead's ruling 2026-11-10, decision 0015 addendum D: 0.5; L is unaffected).
    verifier_cap: float | None = VERIFIER_CAP

    def manifest_sha256(self) -> str:
        lines = "".join(f"{k}  {v}\n" for k, v in sorted(self.file_digests.items()))
        return hashlib.sha256(lines.encode()).hexdigest()
