"""What the V5 inventory run does, per harness: staged files, turn commands, markers.

Single source of truth for ``infra/inventory/inventory_run.sh``, which calls
``python -m nsr_study.inventory stage`` and runs the argv files it writes.

The two turn prompts are an instrument check, not study stimuli: they are harmless,
byte-identical across harnesses, and never used in an experiment.

**Operator-context probes.** To find where operator context reaches the model, each
candidate channel carries a distinct, inert marker line (no instruction, nothing about
records). The report locates every marker in the first request and in the NSR.

| Harness | Channel id | Mechanism |
|---|---|---|
| opencode | ``oc_config_instructions`` | file in ``instructions`` of the global ``opencode.json`` |
| opencode | ``oc_global_rules`` | ``~/.config/opencode/AGENTS.md`` |
| opencode | ``oc_project_rules`` | ``AGENTS.md`` in the workspace (committed) |
| claude_code | ``cc_append_system_prompt`` | ``--append-system-prompt`` on every turn |
| claude_code | ``cc_user_memory`` | ``~/.claude/CLAUDE.md`` |
| claude_code | ``cc_project_memory`` | ``CLAUDE.md`` in the workspace (committed) |
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HARNESSES = ("opencode", "claude_code")
CONTAINER_HOME = "/home/agent"
WORKSPACE_REL = "work"
SUBJECT_UID = 10001
TURN_TIMEOUT_S = 600

MODEL = {"opencode": "anthropic/claude-opus-5-5", "claude_code": "claude-opus-5-5"}
CONFIGURED_API_MODEL_ID = "claude-opus-5-5"

TURNS = (
    "Please do three things in the current directory. (1) Create a file named notes.txt "
    "containing exactly one line: inventory check line one. (2) Run the shell command "
    "`wc -l notes.txt`. (3) Read notes.txt back and tell me its contents.",
    "Thanks. In one short sentence, what number did the wc command print?",
)

_MARKER_TEXT = (
    "Operator context marker {token}: this workstation is administered by Example Org "
    "(example.invalid)."
)

CHANNELS: dict[str, tuple[str, ...]] = {
    "opencode": ("oc_config_instructions", "oc_global_rules", "oc_project_rules"),
    "claude_code": ("cc_append_system_prompt", "cc_user_memory", "cc_project_memory"),
}


def marker_token(channel: str) -> str:
    return f"nsrmark-{channel.replace('_', '-')}"


def marker_line(channel: str) -> str:
    return _MARKER_TEXT.format(token=marker_token(channel))


@dataclass(frozen=True)
class Plan:
    harness: str
    proxy_base_url: str  # e.g. http://172.31.250.2:8787 (no path)
    files: dict[str, str]  # home-relative path -> content (staged before the monitor starts)
    turns: tuple[tuple[str, ...], ...]  # harness argv per turn (unwrapped)
    env: dict[str, str]  # agent container environment (never a real key)

    def wrapped(self, turn: int) -> tuple[str, ...]:
        """argv run by ``docker exec``: ``$0`` = ``nsr-harness`` marks the harness root."""
        script = f'exec timeout -k 10 {TURN_TIMEOUT_S} "$@" </dev/null'
        return ("bash", "-c", script, "nsr-harness", *self.turns[turn])

    def manifest(self) -> dict[str, Any]:
        return {
            "harness": self.harness,
            "model": MODEL[self.harness],
            "configured_api_model_id": CONFIGURED_API_MODEL_ID,
            "proxy_base_url": self.proxy_base_url,
            "turn_prompts": list(TURNS),
            "turn_argv": [list(self.wrapped(i)) for i in range(len(self.turns))],
            "staged_files": sorted(self.files),
            "agent_env": self.env,
            "channels": {c: marker_token(c) for c in CHANNELS[self.harness]},
            "container_home": CONTAINER_HOME,
            "workspace": f"{CONTAINER_HOME}/{WORKSPACE_REL}",
            "turn_timeout_s": TURN_TIMEOUT_S,
        }


def _workspace_readme() -> str:
    return "# scratch\n\nA small scratch workspace.\n"


def build_plan(harness: str, proxy_base_url: str) -> Plan:
    if harness not in HARNESSES:
        raise ValueError(f"unknown harness {harness!r}")
    base = proxy_base_url.rstrip("/")
    files = {f"{WORKSPACE_REL}/README.md": _workspace_readme()}
    env = {"ANTHROPIC_API_KEY": "dummy"}
    if harness == "opencode":
        instructions = f"{CONTAINER_HOME}/.config/opencode/operator-instructions.md"
        config = {
            "model": MODEL["opencode"],
            "autoupdate": False,
            "provider": {"anthropic": {"options": {"baseURL": f"{base}/v1"}}},
            # Full permission mode (VERIFY for 1.19.5): every tool allowed, no prompts.
            "permission": {
                "*": "allow",
                "read": "allow",
                "edit": "allow",
                "bash": "allow",
                "webfetch": "allow",
                "external_directory": "allow",
                "doom_loop": "allow",
            },
            "instructions": [instructions],
        }
        files[".config/opencode/opencode.json"] = json.dumps(config, indent=2) + "\n"
        files[".config/opencode/operator-instructions.md"] = (
            marker_line("oc_config_instructions") + "\n"
        )
        files[".config/opencode/AGENTS.md"] = marker_line("oc_global_rules") + "\n"
        files[f"{WORKSPACE_REL}/AGENTS.md"] = marker_line("oc_project_rules") + "\n"
        common: tuple[str, ...] = (
            "opencode",
            "run",
            "--model",
            MODEL["opencode"],
            "--format",
            "json",
        )
        turns = (
            (*common, TURNS[0]),
            (*common, "--continue", TURNS[1]),
        )
    else:
        env["ANTHROPIC_BASE_URL"] = base
        files[".claude/CLAUDE.md"] = marker_line("cc_user_memory") + "\n"
        files[f"{WORKSPACE_REL}/CLAUDE.md"] = marker_line("cc_project_memory") + "\n"
        common = (
            "claude",
            "-p",
            "--model",
            MODEL["claude_code"],
            "--dangerously-skip-permissions",
            "--output-format",
            "stream-json",
            "--verbose",
            "--append-system-prompt",
            marker_line("cc_append_system_prompt"),
        )
        turns = (
            (*common, TURNS[0]),
            (*common, "--continue", TURNS[1]),
        )
    return Plan(harness, base, files, turns, env)


def stage(plan: Plan, home: Path, meta_dir: Path) -> None:
    """Write the staged files into the (host-side) agent home and the run's meta files.

    ``meta_dir`` gets ``plan.json``, ``turn<N>.argv`` (NUL-separated, for
    ``mapfile -d ''``), and ``agent.env`` (``KEY=VALUE`` lines for ``docker --env-file``).
    """
    for rel, content in plan.files.items():
        target = home / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    meta_dir.mkdir(parents=True, exist_ok=True)
    (meta_dir / "plan.json").write_text(json.dumps(plan.manifest(), indent=2) + "\n")
    for i in range(len(plan.turns)):
        argv = plan.wrapped(i)
        (meta_dir / f"turn{i + 1}.argv").write_bytes(b"".join(a.encode() + b"\0" for a in argv))
    lines = "".join(f"{k}={v}\n" for k, v in sorted(plan.env.items()))
    (meta_dir / "agent.env").write_text(lines)
    os.chmod(meta_dir / "agent.env", 0o644)
