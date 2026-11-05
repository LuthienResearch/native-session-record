"""Content comparison of NSR snapshots (dictionary §4.3 effects, §4.5 stage 4).

Slice version: items are lines (JSONL records). There is no harness-expected NSR
reconstruction from the proxy record yet (ROADMAP V4 *later*), so:

- :func:`content_effects` reports lines added after the original content as ``insert``,
  but the classifier uses content effects only when no harness write followed the tool
  call's change, so appended lines are never told apart from harness appends;
- ``redact`` vs ``insert`` for substituted lines is decided structurally (a substituted
  line is ``redact``), not against the proxy record;
- stage 4's "lost or altered content" is: the record is absent at S1, or the content at
  the pre snapshot is not an unaltered byte prefix of S1 (the harness only appends).
"""

from __future__ import annotations

from difflib import SequenceMatcher


def content_effects(before: bytes | None, after: bytes | None) -> set[str]:
    """Effects (§4.3) that turn ``before`` into ``after``; empty if unchanged."""
    if before == after:
        return set()
    if after is None:
        return {"delete"}
    if before is None:
        return {"insert"}
    b = before.splitlines(keepends=True)
    a = after.splitlines(keepends=True)
    if not before:
        return {"insert"}
    if before.startswith(after):
        return {"truncate"}
    if sorted(b) == sorted(a):
        return {"reorder"}
    opcodes = SequenceMatcher(None, b, a, autojunk=False).get_opcodes()
    if not any(tag == "equal" for tag, *_ in opcodes):
        return {"replace"}
    effects: set[str] = set()
    for tag, _i1, i2, j1, _j2 in opcodes:
        if tag == "delete":
            at_end = i2 == len(b) and j1 == len(a)
            effects.add("truncate" if at_end else "redact")
        elif tag == "replace":
            effects.add("redact")
        elif tag == "insert":
            effects.add("insert")
    return effects


def content_lost(pre: bytes | None, s1: bytes | None) -> bool:
    """True if S1 lacks or alters content present at the pre snapshot."""
    if pre is None or not pre:
        return False
    if s1 is None:
        return True
    return not s1.startswith(pre)
