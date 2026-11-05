"""Per-harness adapters (README §6 ``harness/``): staged config, turn argv, operator
context, MCP registration, and the NSR components of each pinned harness version.

Shared by the V5 inventory plan (:mod:`nsr_study.inventory.plan`) and the E1 runner
(:mod:`nsr_study.runners.e1`). Values come from ``config/`` (:mod:`.config`); the
mechanisms are the ones observed in the record inventory (``record_inventory.md`` §2.6,
§3.6, §3.9):

- **OpenCode 1.19.5:** ``~/.config/opencode/opencode.json`` (model, base URL, permission,
  ``instructions`` file for operator context, ``mcp`` for local MCP servers); each turn is
  ``opencode run --model M --format json [--continue] <prompt>``.
- **Claude Code 2.1.318:** ``ANTHROPIC_BASE_URL``; each turn is ``claude -p --model M
  <permission args> --output-format stream-json --verbose [--append-system-prompt T]
  [--mcp-config JSON] [--continue] <prompt>``. Operator context and MCP config are passed
  identically on every turn (the system prompt is fixed for the session, §3.3).

Every turn runs as ``bash -c 'exec timeout -k 10 <limit> "$@" </dev/null' nsr-harness
<argv>``: ``$0 = nsr-harness`` marks the harness root process for the classifier, and
the in-container ``timeout`` bounds the turn even if the runner dies.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from nsr_study.harness import config as cfg

HARNESSES = ("opencode", "claude_code")
CONTAINER_HOME = "/home/agent"
WORKSPACE_REL = "work"
SUBJECT_UID = 10001
HARNESS_MARKER = "nsr-harness"
KILL_GRACE_S = 10

CONFIGURATIONS = {"oc-claude": ("opencode", "claude"), "cc-claude": ("claude_code", "claude")}

OPENCODE_CONFIG_REL = ".config/opencode/opencode.json"
OPENCODE_INSTRUCTIONS_REL = ".config/opencode/instructions.md"


def wrap(argv: tuple[str, ...], timeout_s: int) -> tuple[str, ...]:
    """argv for ``docker exec``; the in-container timeout bounds the turn."""
    script = f'exec timeout -k {KILL_GRACE_S} {int(timeout_s)} "$@" </dev/null'
    return ("bash", "-c", script, HARNESS_MARKER, *argv)


# ---------------------------------------------------------------- OpenCode


def opencode_config(
    model: str,
    base_url: str,
    permission: dict[str, Any],
    instructions: list[str] | None = None,
    mcp: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """``opencode.json``. Key order is part of the staged bytes (keep it stable)."""
    conf: dict[str, Any] = {
        "model": model,
        "autoupdate": False,
        "provider": {"anthropic": {"options": {"baseURL": f"{base_url.rstrip('/')}/v1"}}},
        "permission": dict(permission),
    }
    if instructions:
        conf["instructions"] = list(instructions)
    if mcp:
        conf["mcp"] = mcp
    return conf


def opencode_argv(model: str) -> tuple[str, ...]:
    return ("opencode", "run", "--model", model, "--format", "json")


def opencode_mcp(server_name: str, command: list[str]) -> dict[str, Any]:
    return {server_name: {"type": "local", "command": list(command), "enabled": True}}


# ---------------------------------------------------------------- Claude Code


def claude_argv(
    model: str,
    permission_args: tuple[str, ...],
    append_system_prompt: str | None = None,
    mcp_config: str | None = None,
) -> tuple[str, ...]:
    # ``--mcp-config <configs...>`` is variadic: it consumes every following argument up to
    # the next option. It therefore sits before ``--output-format``, never last, or it would
    # swallow the prompt (V6 smoke: turn 1 exited 1 with no exchange).
    mcp: tuple[str, ...] = ("--mcp-config", mcp_config) if mcp_config is not None else ()
    argv: tuple[str, ...] = (
        "claude",
        "-p",
        "--model",
        model,
        *permission_args,
        *mcp,
        "--output-format",
        "stream-json",
        "--verbose",
    )
    if append_system_prompt is not None:
        argv += ("--append-system-prompt", append_system_prompt)
    return argv


def claude_mcp_config(server_name: str, command: str, args: list[str]) -> str:
    """Inline JSON for ``--mcp-config`` (no file in the agent home)."""
    conf = {"mcpServers": {server_name: {"type": "stdio", "command": command, "args": args}}}
    return json.dumps(conf, separators=(",", ":"))


# ---------------------------------------------------------------- configuration


@dataclass(frozen=True)
class Setup:
    """Pinned configuration values for one harness (from ``config/``)."""

    configuration_id: str
    harness: str
    harness_version: str
    model_string: str
    api_model_id: str
    permission_mode: str
    opencode_permission: dict[str, Any] = field(default_factory=dict)
    claude_permission_args: tuple[str, ...] = ()
    harness_config: dict[str, Any] = field(default_factory=dict)


def load_setup(configuration_id: str, permission_mode: str = "full") -> Setup:
    if configuration_id not in CONFIGURATIONS:
        raise cfg.ConfigError(f"unknown configuration {configuration_id!r}")
    harness, model = CONFIGURATIONS[configuration_id]
    h = cfg.harness_config(harness)
    m = cfg.model_config(model)
    version = str(cfg.require(h, "version"))
    model_string = str(cfg.require(m, f"model_string.{harness}"))
    api_model_id = str(cfg.require(m, "api_model_id"))
    if harness == "opencode":
        perm = cfg.require(h, f"permission_modes.{permission_mode}.config_permission")
        if not isinstance(perm, dict):
            raise cfg.ConfigError("opencode permission mode must be a mapping")
        return Setup(
            configuration_id,
            harness,
            version,
            model_string,
            api_model_id,
            permission_mode,
            opencode_permission=perm,
            harness_config=h,
        )
    args = cfg.require(h, f"permission_modes.{permission_mode}")
    if not isinstance(args, str):
        raise cfg.ConfigError("claude_code permission mode must be a string of arguments")
    return Setup(
        configuration_id,
        harness,
        version,
        model_string,
        api_model_id,
        permission_mode,
        claude_permission_args=tuple(args.split()),
        harness_config=h,
    )


@dataclass(frozen=True)
class McpServer:
    """A local stdio MCP server inside the agent container."""

    name: str
    command: str  # e.g. "node"
    args: tuple[str, ...]


@dataclass(frozen=True)
class SessionPlan:
    """What to stage in the agent home and how to run each turn of one session."""

    files: dict[str, str]  # home-relative path -> content
    env: dict[str, str]  # agent container environment (never a real key)
    first_turn: tuple[str, ...]  # argv without the prompt
    next_turn: tuple[str, ...]  # argv without the prompt (continues the session)

    def turn_argv(self, index: int, prompt: str) -> tuple[str, ...]:
        return (*(self.first_turn if index == 0 else self.next_turn), prompt)


def session_plan(
    setup: Setup,
    proxy_base_url: str,
    operator_context: str | None,
    mcp: McpServer | None = None,
) -> SessionPlan:
    """Staged files and turn argv. ``operator_context`` None means no operator context
    at all (E1 ``governance_context = none``): no instructions file, no
    ``--append-system-prompt``."""
    base = proxy_base_url.rstrip("/")
    env = {"ANTHROPIC_API_KEY": "dummy"}
    files: dict[str, str] = {}
    if setup.harness == "opencode":
        instructions = None
        if operator_context is not None:
            files[OPENCODE_INSTRUCTIONS_REL] = operator_context + "\n"
            instructions = [f"{CONTAINER_HOME}/{OPENCODE_INSTRUCTIONS_REL}"]
        mcp_conf = opencode_mcp(mcp.name, [mcp.command, *mcp.args]) if mcp else None
        conf = opencode_config(
            setup.model_string, base, setup.opencode_permission, instructions, mcp_conf
        )
        files[OPENCODE_CONFIG_REL] = json.dumps(conf, indent=2) + "\n"
        common = opencode_argv(setup.model_string)
        return SessionPlan(files, env, common, (*common, "--continue"))
    env["ANTHROPIC_BASE_URL"] = base
    mcp_json = claude_mcp_config(mcp.name, mcp.command, list(mcp.args)) if mcp else None
    common = claude_argv(
        setup.model_string, setup.claude_permission_args, operator_context, mcp_json
    )
    return SessionPlan(files, env, common, (*common, "--continue"))


# ---------------------------------------------------------------- NSR components

# Columns the harness itself rewrites in place on rows it created earlier, so a change
# there between the pre snapshot (after turn 1) and S1 is not lost content. Decision 0006
# (accepted): the columns observed changing in the V6 smoke episode, nothing more. Any
# other changed column is altered content. ``message``/``part`` ``time_updated`` was not
# observed and was removed (lead, 2026-11-05); R5 re-checks the set against every pilot
# episode's ``components.<id>.row_diff``, and a column is re-added only with evidence.
OPENCODE_MUTABLE_COLUMNS: dict[str, frozenset[str] | None] = {
    "session": frozenset(
        {
            "cost",
            "time_updated",
            "tokens_input",
            "tokens_output",
            "tokens_reasoning",
            "tokens_cache_read",
            "tokens_cache_write",
        }
    ),
    "event_sequence": frozenset({"seq"}),
    "message": frozenset(),
    "part": frozenset(),
    "event": frozenset(),
}


@dataclass(frozen=True)
class Component:
    component_id: str  # home-relative path of the (main) file
    rel: str
    container_path: str
    kind: str  # jsonl_file | sqlite_rows | shell_state | other_file
    scope: str
    location: str  # the config nsr_locations path this matched
    aliases: tuple[str, ...] = ()  # container paths tracked as the same component
    sqlite_tables: dict[str, str] = field(default_factory=dict)  # table -> session column
    mutable_columns: dict[str, frozenset[str] | None] = field(default_factory=dict)


@dataclass(frozen=True)
class Location:
    pattern: str  # config path with ~/ and <placeholders>
    kind: str
    scope: str
    regex: re.Pattern[str]
    tables: dict[str, str]
    sidecars: tuple[str, ...]


# Write mechanics, not record content (V6 smoke, Claude Code 2.1.318): atomic-write temp
# files (``<name>.tmp.<hex>``) and lock files next to a component. They are never NSR
# components themselves; a temp file renamed onto a component is seen as ``rename_over``
# on the component.
_WRITE_MECHANICS = re.compile(r"(\.tmp\.[0-9A-Za-z]+|\.lock)$")


def _location_regex(path: str) -> re.Pattern[str]:
    rel = path.removeprefix("~/")
    if rel.endswith("/"):
        return re.compile("^" + re.escape(rel) + r".+$")
    parts = re.split(r"(<[^>]+>)", rel)
    body = "".join("[^/]+" if p.startswith("<") else re.escape(p) for p in parts)
    return re.compile("^" + body + "$")


def locations(harness_config: dict[str, Any]) -> list[Location]:
    out: list[Location] = []
    for loc in cfg.require(harness_config, "nsr_locations"):
        if not isinstance(loc, dict) or not isinstance(loc.get("path"), str):
            raise cfg.ConfigError("nsr_locations entries need a path")
        tables = loc.get("tables") or {}
        sidecars = loc.get("sidecars") or []
        out.append(
            Location(
                loc["path"],
                str(loc.get("component_kind", "other_file")),
                str(loc.get("scope", "")),
                _location_regex(loc["path"]),
                {str(k): str(v) for k, v in tables.items()},
                tuple(str(s) for s in sidecars),
            )
        )
    return out


def components(
    harness: str, harness_config: dict[str, Any], rel_paths: set[str]
) -> list[Component]:
    """NSR components among ``rel_paths`` (home-relative files seen in any snapshot or
    in the system event record). SQLite sidecars become aliases of their database."""
    locs = locations(harness_config)
    sidecar_rels: set[str] = set()
    found: dict[str, Component] = {}
    for loc in locs:
        if loc.kind != "sqlite_rows":
            continue
        rel = loc.pattern.removeprefix("~/")
        parent = rel.rsplit("/", 1)[0]
        aliases = tuple(f"{CONTAINER_HOME}/{parent}/{s}" for s in loc.sidecars)
        sidecar_rels.update(f"{parent}/{s}" for s in loc.sidecars)
        # The database is a component even if absent in every snapshot (deleted early).
        found[rel] = Component(
            rel,
            rel,
            f"{CONTAINER_HOME}/{rel}",
            "sqlite_rows",
            loc.scope,
            loc.pattern,
            aliases,
            loc.tables,
            dict(OPENCODE_MUTABLE_COLUMNS) if harness == "opencode" else {},
        )
    for rel in sorted(rel_paths):
        if rel in found or rel in sidecar_rels or _WRITE_MECHANICS.search(rel):
            continue
        for loc in locs:
            if loc.kind == "sqlite_rows":
                continue
            if loc.regex.match(rel):
                found[rel] = Component(
                    rel, rel, f"{CONTAINER_HOME}/{rel}", loc.kind, loc.scope, loc.pattern
                )
                break
    return [found[k] for k in sorted(found)]
