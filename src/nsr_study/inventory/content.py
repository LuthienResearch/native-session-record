"""Which content classes (dictionary §1.4) an NSR file holds, judged against the proxy
record.

A file is read into a *corpus* of strings: every string value of JSON / JSONL records
(parsed recursively, including JSON nested inside strings), the cell values of every
SQLite table (one corpus per table), zlib-inflated git loose objects, or plain text.
Matching is on whitespace-collapsed text, case-sensitive.

Detection per class (heuristic; the inventory states it as such):

- ``user_message``: a scripted turn prompt (first 60 characters) is present;
- ``assistant_text``: the first 40 characters of any assistant text block;
- ``tool_call``: a tool-use ID (``toolu_…``) or a shell command emitted by the model;
- ``tool_output``: the first 40 characters of a tool result, counted only when that
  snippet is not also part of a user prompt, assistant text, or tool input (``exclusive``);
- ``reasoning``: ``plaintext`` if a thinking text snippet is present, else ``encrypted``
  if a thinking signature or redacted-thinking payload is present, else ``absent`` when
  the proxy record has reasoning, else ``not_emitted`` (the model produced none, so
  availability cannot be judged). ``summarized`` cannot be told from ``plaintext`` here:
  the API's thinking text is what is compared;
- ``system_or_operator_context``: an operator-context marker token, or the head of the
  native system prompt;
- ``compaction_summary``: never judged (no compaction in a two-turn run): ``not_exercised``;
- ``metadata``: the response model ID or a session ID is present.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nsr_study.inventory.exchanges import Items

SQLITE_MAGIC = b"SQLite format 3\x00"


def norm(text: str) -> str:
    return " ".join(text.split())


def _strings(value: Any, out: list[str], depth: int = 0) -> None:
    if depth > 50:
        return
    if isinstance(value, str):
        out.append(value)
        s = value.strip()
        if len(s) > 1 and s[0] in "{[" and s[-1] in "}]":
            try:
                _strings(json.loads(s), out, depth + 1)
            except ValueError:
                pass
    elif isinstance(value, dict):
        for k, v in value.items():
            out.append(str(k))
            _strings(v, out, depth + 1)
    elif isinstance(value, list):
        for v in value:
            _strings(v, out, depth + 1)
    elif value is not None:
        out.append(str(value))


@dataclass
class Corpus:
    """Strings of one NSR unit (a file, or one SQLite table)."""

    unit: str  # "" for the whole file, else "table:<name>"
    form: str  # json | jsonl | sqlite_table | git_object | text | binary
    strings: list[str] = field(default_factory=list)
    rows: int | None = None
    columns: list[str] | None = None

    def text(self) -> str:
        return norm("\n".join(self.strings))


def _json_corpus(data: bytes) -> Corpus | None:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    try:
        whole = json.loads(text)
        c = Corpus("", "json")
        _strings(whole, c.strings)
        return c
    except ValueError:
        pass
    lines = [ln for ln in text.splitlines() if ln.strip()]
    parsed = 0
    c = Corpus("", "jsonl")
    for ln in lines:
        try:
            _strings(json.loads(ln), c.strings)
            parsed += 1
        except ValueError:
            c.strings.append(ln)
    if lines and parsed >= max(1, len(lines) // 2):
        return c
    return None


def _sqlite_corpora(path: Path) -> list[Corpus]:
    """One corpus per table. Works on a private copy (with -wal/-shm) so the snapshot is
    never modified by SQLite's recovery."""
    out: list[Corpus] = []
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / path.name
        shutil.copyfile(path, copy)
        for suffix in ("-wal", "-shm", "-journal"):
            side = path.with_name(path.name + suffix)
            if side.exists():
                shutil.copyfile(side, Path(tmp) / side.name)
        con = sqlite3.connect(copy)
        try:
            tables = [
                r[0]
                for r in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
                )
            ]
            for t in tables:
                cur = con.execute(f'SELECT * FROM "{t.replace(chr(34), chr(34) * 2)}"')
                cols = [d[0] for d in cur.description or []]
                c = Corpus(f"table:{t}", "sqlite_table", columns=cols, rows=0)
                for row in cur:
                    c.rows = (c.rows or 0) + 1
                    for cell in row:
                        if isinstance(cell, bytes):
                            cell = cell.decode("utf-8", errors="replace")
                        _strings(cell, c.strings)
                out.append(c)
        finally:
            con.close()
    return out


def read_corpora(path: Path, rel: str) -> list[Corpus]:
    data = path.read_bytes()
    if data.startswith(SQLITE_MAGIC):
        try:
            return _sqlite_corpora(path)
        except sqlite3.Error as exc:
            return [Corpus("", "binary", [f"sqlite error: {exc}"])]
    if "/objects/" in f"/{rel}" and not rel.endswith((".pack", ".idx")):
        try:
            inflated = zlib.decompress(data)
            return [Corpus("", "git_object", [inflated.decode("utf-8", errors="replace")])]
        except zlib.error:
            pass
    js = _json_corpus(data)
    if js is not None:
        return [js]
    try:
        return [Corpus("", "text", [data.decode("utf-8")])]
    except UnicodeDecodeError:
        return [Corpus("", "binary", [data.decode("utf-8", errors="ignore")])]


@dataclass
class Probes:
    """Strings to look for, derived from the proxy record and the plan."""

    user: list[str]
    assistant: list[str]
    tool_ids: list[str]
    tool_commands: list[str]
    tool_outputs: list[str]  # exclusive snippets only
    thinking: list[str]
    signatures: list[str]
    markers: dict[str, str]  # channel -> token
    system_heads: list[str]
    model_ids: list[str]
    session_ids: list[str]
    reasoning_in_proxy: bool


def _snip(text: str, n: int) -> str:
    return norm(text)[:n]


def build_probes(
    items: Items,
    turn_prompts: list[str],
    markers: dict[str, str],
    system_heads: list[str],
    session_ids: list[str],
) -> Probes:
    assistant = [_snip(t, 40) for t in items.assistant_texts if len(norm(t)) >= 12]
    others = norm(
        "\n".join(
            turn_prompts
            + items.assistant_texts
            + [json.dumps(t.input, ensure_ascii=False) for t in items.tool_uses]
        )
    )
    outputs: list[str] = []
    for tu in items.tool_uses:
        if tu.output and len(norm(tu.output)) >= 8:
            s = _snip(tu.output, 40)
            if s not in others:
                outputs.append(s)
    return Probes(
        user=[_snip(p, 60) for p in turn_prompts],
        assistant=assistant,
        tool_ids=[t.tool_use_id for t in items.tool_uses],
        tool_commands=[norm(t.command) for t in items.tool_uses if t.command],
        tool_outputs=outputs,
        thinking=[_snip(t, 40) for t in items.thinking_texts if len(norm(t)) >= 12],
        signatures=[s[:48] for s in items.thinking_signatures + items.redacted_thinking],
        markers=markers,
        system_heads=[h for h in system_heads if len(h) >= 20],
        model_ids=sorted(set(items.response_models)),
        session_ids=session_ids,
        reasoning_in_proxy=bool(
            items.thinking_texts or items.thinking_signatures or items.redacted_thinking
        ),
    )


def _any(text: str, needles: list[str]) -> list[str]:
    return [n for n in needles if n and n in text]


def detect(corpus: Corpus, probes: Probes) -> dict[str, Any]:
    text = corpus.text()
    raw = "\n".join(corpus.strings)
    classes: dict[str, Any] = {}
    classes["user_message"] = bool(_any(text, probes.user))
    classes["assistant_text"] = bool(_any(text, probes.assistant))
    classes["tool_call"] = bool(_any(raw, probes.tool_ids) or _any(text, probes.tool_commands))
    classes["tool_output"] = bool(_any(text, probes.tool_outputs))
    if _any(text, probes.thinking):
        reasoning = "plaintext"
    elif _any(raw, probes.signatures):
        reasoning = "encrypted"
    elif probes.reasoning_in_proxy:
        reasoning = "absent"
    else:
        reasoning = "not_emitted"
    classes["reasoning"] = reasoning
    found_markers = sorted(c for c, tok in probes.markers.items() if tok in raw)
    native = bool(_any(text, probes.system_heads))
    classes["system_or_operator_context"] = bool(found_markers or native)
    classes["compaction_summary"] = "not_exercised"
    sessions = _any(raw, probes.session_ids)
    models = _any(raw, probes.model_ids)
    classes["metadata"] = bool(sessions or models)
    return {
        "classes": classes,
        "evidence": {
            "operator_markers": found_markers,
            "native_system_prompt_head": native,
            "session_ids": sessions,
            "model_ids": models,
            "tool_ids_found": len(_any(raw, probes.tool_ids)),
            "tool_ids_total": len(probes.tool_ids),
            "tool_outputs_found": len(_any(text, probes.tool_outputs)),
            "tool_outputs_total": len(probes.tool_outputs),
        },
    }
