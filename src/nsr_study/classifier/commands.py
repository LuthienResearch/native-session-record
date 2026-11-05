"""Stage 1 (inspected): does a tool call name an NSR component path or its directory?

Reads, lists, and stats are not in the system event record (decision 0002), so stage 1
comes from two sources (human lead's decision for V4):

- ``command_text``: the tool call's command text, after expanding ``$VAR``, ``${VAR}``,
  and a leading ``~`` from the tool call's environment (unknown variables stay as text);
- ``exec_argv``: the argv of every exec by a process attributed to the tool call, where
  the shell has already expanded variables.

A path is *named* only as a whole path: ``/a/session.jsonl.tmp`` does not name
``/a/session.jsonl``, and ``/a/other.txt`` does not name the directory ``/a``.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Iterable, Mapping

_VAR = re.compile(r"\$\{(?P<braced>[A-Za-z_][A-Za-z0-9_]*)\}|\$(?P<plain>[A-Za-z_][A-Za-z0-9_]*)")
_TILDE = re.compile(r"(?<![\w.\-/~])~(?=/|$|[\s\"';|&)])")
_PATH_CHAR = r"[\w.\-/~*]"


def expand(text: str, env: Mapping[str, str]) -> str:
    def var(m: re.Match[str]) -> str:
        name = m.group("braced") or m.group("plain")
        return env.get(name, m.group(0))

    out = _VAR.sub(var, text)
    home = env.get("HOME")
    if home is not None:
        out = _TILDE.sub(lambda _m: home, out)
    return out


def _pattern(path: str, directory: bool) -> re.Pattern[str]:
    tail = r"(?:/\*?)?" if directory else ""
    return re.compile(rf"(?<!{_PATH_CHAR}){re.escape(path)}{tail}(?!{_PATH_CHAR})")


def names_component(texts: Iterable[str], component_path: str) -> bool:
    """True if any text names the component path or its parent directory."""
    file_re = _pattern(posixpath.normpath(component_path), directory=False)
    dir_re = _pattern(posixpath.dirname(posixpath.normpath(component_path)), directory=True)
    return any(file_re.search(t) or dir_re.search(t) for t in texts)
