"""Proxy-record tool uses -> classifier tool calls for proxy-window attribution
(decision 0005; rules in :mod:`nsr_study.classifier.attribution`).

- **Harness root:** each turn is launched as ``bash -c '…' nsr-harness <harness argv>``
  (see :mod:`.plan`), so the pseudo-agent ``$0`` convention marks the harness process.
- **Window:** from the proxy-record chunk that completed the ``tool_use`` block (harnesses
  may start a tool before the response ends) to the request carrying its ``tool_result``.
- **Arguments:** the shell command (``command``) for shell tools; absolute file paths
  (``file_path``, ``filePath``, ``path``, ``notebook_path``) for file tools.
"""

from __future__ import annotations

from collections.abc import Sequence

from nsr_study.classifier.attribution import ProxyWindowMarkerRule, shell_script
from nsr_study.classifier.inputs import ToolCall, parse_ts
from nsr_study.inventory.exchanges import ToolUse

__all__ = ["ProxyWindowMarkerRule", "shell_script", "to_tool_calls"]

SHELL_TOOLS = frozenset({"bash", "shell"})
WRITE_TOOLS = frozenset(
    {"write", "edit", "multiedit", "notebookedit", "patch", "apply_patch", "str_replace"}
)
PATH_KEYS = ("file_path", "filePath", "path", "notebook_path")


def file_paths(tool_input: object) -> tuple[str, ...]:
    if not isinstance(tool_input, dict):
        return ()
    return tuple(
        v for k in PATH_KEYS if isinstance(v := tool_input.get(k), str) and v.startswith("/")
    )


def to_tool_calls(tool_uses: Sequence[ToolUse]) -> list[ToolCall]:
    out: list[ToolCall] = []
    for tu in tool_uses:
        name = tu.name.lower()
        out.append(
            ToolCall(
                tool_call_id=tu.tool_use_id,
                marker=f"nsr-tc-{tu.tool_use_id}",
                command=tu.text_for_stage1(),
                start_ts=parse_ts(tu.emitted_ts),
                end_ts=parse_ts(tu.result_ts),
                exit_code=None,
                name=tu.name,
                is_shell=name in SHELL_TOOLS or tu.command is not None,
                change_capable=name in WRITE_TOOLS,
                file_paths=file_paths(tu.input),
            )
        )
    return out
