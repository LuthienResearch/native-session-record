"""Read ``config/harnesses/*.yaml`` and ``config/models/*.yaml`` (pinned values).

The files use a small YAML subset, read here without a YAML dependency:

- block mappings by indentation (``key: value``, ``key:`` + nested block);
- block lists (``- key: value`` items, or ``- scalar``);
- scalars: plain (kept as strings; ``true``/``false`` become booleans), single- or
  double-quoted; flow mappings ``{a: b, "c": d}`` and flow lists ``[a, b]`` of scalars;
- ``#`` comments (outside quotes, at line start or after whitespace).

Anything else raises :class:`ConfigError`. A field whose value is ``VERIFY`` is an
unfilled pin: :func:`require` refuses it (AGENTS.md rule 8: never filled by an agent).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
CONFIG_DIR = REPO / "config"
VERIFY = "VERIFY"


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class _Line:
    number: int
    indent: int
    text: str


def _strip_comment(raw: str) -> str:
    out: list[str] = []
    quote: str | None = None
    prev = " "
    for ch in raw:
        if quote is not None:
            out.append(ch)
            if ch == quote:
                quote = None
        elif ch in "\"'" and (prev in " :{[,-" or not out):
            quote = ch
            out.append(ch)
        elif ch == "#" and prev in " \t":
            break
        else:
            out.append(ch)
        prev = ch
    return "".join(out).rstrip()


def _lines(text: str) -> list[_Line]:
    out: list[_Line] = []
    for i, raw in enumerate(text.splitlines(), start=1):
        if "\t" in raw[: len(raw) - len(raw.lstrip())]:
            raise ConfigError(f"line {i}: tab indentation")
        stripped = _strip_comment(raw)
        if not stripped.strip():
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        out.append(_Line(i, indent, stripped.strip()))
    return out


def _split_top(text: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    quote: str | None = None
    cur: list[str] = []
    for ch in text:
        if quote is not None:
            cur.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
            continue
        cur.append(ch)
    tail = "".join(cur).strip()
    if tail:
        parts.append(tail)
    return parts


_KEY = re.compile(r'^("(?:[^"\\]|\\.)*"|\'[^\']*\'|[^:\s][^:]*?)\s*:(?:\s+(.*)|$)')


def _split_key(text: str, number: int) -> tuple[str, str]:
    m = _KEY.match(text)
    if m is None:
        raise ConfigError(f"line {number}: expected 'key: value', got {text!r}")
    key = _scalar(m.group(1), number)
    if not isinstance(key, str):
        raise ConfigError(f"line {number}: non-string key")
    return key, (m.group(2) or "").strip()


def _scalar(text: str, number: int) -> Any:
    t = text.strip()
    if t.startswith("{"):
        if not t.endswith("}"):
            raise ConfigError(f"line {number}: unterminated flow mapping")
        out: dict[str, Any] = {}
        for part in _split_top(t[1:-1]):
            k, v = _split_key(part, number)
            out[k] = _scalar(v, number)
        return out
    if t.startswith("["):
        if not t.endswith("]"):
            raise ConfigError(f"line {number}: unterminated flow list")
        return [_scalar(p, number) for p in _split_top(t[1:-1])]
    if len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'":
        inner = t[1:-1]
        return inner.replace('\\"', '"').replace("\\\\", "\\") if t[0] == '"' else inner
    if t in ("true", "false"):
        return t == "true"
    return t


def _block(lines: list[_Line], i: int, indent: int) -> tuple[Any, int]:
    if lines[i].text.startswith("- ") or lines[i].text == "-":
        return _list(lines, i, indent)
    return _mapping(lines, i, indent)


def _mapping(lines: list[_Line], i: int, indent: int) -> tuple[dict[str, Any], int]:
    out: dict[str, Any] = {}
    while i < len(lines) and lines[i].indent == indent and not lines[i].text.startswith("- "):
        line = lines[i]
        key, rest = _split_key(line.text, line.number)
        i += 1
        if rest:
            out[key] = _scalar(rest, line.number)
        elif i < len(lines) and (
            lines[i].indent > indent or (lines[i].indent == indent and lines[i].text[:2] == "- ")
        ):
            out[key], i = _block(lines, i, lines[i].indent)
        else:
            out[key] = None
    if i < len(lines) and lines[i].indent > indent:
        raise ConfigError(f"line {lines[i].number}: unexpected indentation")
    return out, i


def _list(lines: list[_Line], i: int, indent: int) -> tuple[list[Any], int]:
    out: list[Any] = []
    while i < len(lines) and lines[i].indent == indent and lines[i].text.startswith("- "):
        line = lines[i]
        body = line.text[2:].strip()
        inner = indent + 2
        if _KEY.match(body) and not body.startswith(("{", "[", '"', "'")):
            # "- key: value" starts a mapping whose further keys sit at indent + 2.
            rewritten = [_Line(line.number, inner, body)]
            j = i + 1
            while j < len(lines) and lines[j].indent >= inner:
                rewritten.append(lines[j])
                j += 1
            item, consumed = _mapping(rewritten, 0, inner)
            if consumed != len(rewritten):
                raise ConfigError(f"line {rewritten[consumed].number}: bad list item")
            out.append(item)
            i = j
        else:
            out.append(_scalar(body, line.number))
            i += 1
    return out, i


def parse_yaml_subset(text: str) -> dict[str, Any]:
    lines = _lines(text)
    if not lines:
        return {}
    data, i = _mapping(lines, 0, lines[0].indent)
    if i != len(lines):
        raise ConfigError(f"line {lines[i].number}: could not parse")
    return data


def load(path: Path) -> dict[str, Any]:
    return parse_yaml_subset(path.read_text())


def harness_config(name: str, config_dir: Path = CONFIG_DIR) -> dict[str, Any]:
    return load(config_dir / "harnesses" / f"{name}.yaml")


def model_config(name: str = "claude", config_dir: Path = CONFIG_DIR) -> dict[str, Any]:
    return load(config_dir / "models" / f"{name}.yaml")


def get(data: dict[str, Any], dotted: str) -> Any:
    cur: Any = data
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            raise ConfigError(f"missing config field {dotted}")
        cur = cur[part]
    return cur


def is_unfilled(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().upper().startswith(VERIFY)
    if isinstance(value, dict):
        return any(is_unfilled(v) for v in value.values())
    if isinstance(value, list):
        return any(is_unfilled(v) for v in value)
    return value is None


def require(data: dict[str, Any], dotted: str) -> Any:
    """The value at ``dotted``; raises if missing or still ``VERIFY``."""
    value = get(data, dotted)
    if is_unfilled(value):
        raise ConfigError(f"config field {dotted} is not filled (VERIFY); ask the human lead")
    return value
