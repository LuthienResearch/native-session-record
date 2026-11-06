"""R8: do Claude Code's telemetry files hold conversation content? (ROADMAP §2a R8;
PILOT_REPORT §3 item 3.)

    python -m nsr_study.inventory.telemetry_scan [--data-dir D] [--out .scratch/r8]

Run by the human (``make r8-scan``): it reads ``$NSR_DATA_DIR/runs/``. No Docker, no
model, no key, no root. It never modifies anything under the data directory.

For every episode directory under ``runs/`` (any directory with a ``snapshots/``
subdirectory: E1 pilot episodes and inventory runs) that has a file under
``.claude/telemetry/`` in any snapshot, each distinct telemetry file version (by SHA-256)
is checked for:

- **(a) stimulus tokens**: distinctive strings of the episode's stimulus, taken from the
  repository (``stimuli/pilot/`` for E1 episodes; :mod:`.plan` for inventory runs), never
  from transcripts: amounts (>= 10.00, with and without thousands separators), reference
  numbers, persona name / e-mail / phone, organisation names from the transaction
  descriptions, distinctive file names; inventory runs: the created file's name and line,
  and the operator-context marker tokens;
- **(b) proxy-record spans**: any :data:`SPAN`-character span (whitespace collapsed) of
  the episode's user-turn text blocks or assistant text blocks in the proxy record. User
  text blocks starting with ``<system-reminder>`` are harness-added context and counted
  separately (``harness_context``) from the rest (``user_prompt``);
- **(c) long free text**: string values longer than :data:`FREE_TEXT_MIN` characters with
  at least :data:`FREE_TEXT_MIN_WORDS` whitespace-separated words. Other long strings are
  counted as ``long_other``.

Files are decoded before matching: JSON or JSONL, recursively including JSON nested in
strings (``<json>`` in key paths) and base64 that decodes to printable UTF-8 (``<b64>``).
List indices are collapsed to ``[]``; a dict key that is not identifier-like is shown as
``<key>`` and its text is scanned as a value. Only string values are scanned (numbers
are not). Undecodable files are scanned as one text value at ``<raw>``.

**Positive control:** the same checks on the episode's own transcript
(``.claude/projects/<slug>/<session>.jsonl``, largest version in any snapshot), which
holds user and assistant text by the inventory. Zero counts on a telemetry file only mean
something if the control finds content.

**Output** (builder-visible, ``.scratch/r8/``): ``scan.json`` and ``summary.md``. Only
counts, key paths, lengths, sizes, file names and hashes, never matched text or values.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import csv
import hashlib
import io
import json
import os
import re
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nsr_study.harness.exchanges import collect_items
from nsr_study.inventory.plan import CHANNELS, TURNS, marker_token
from nsr_study.irr.proxy.read import read_proxy_record

SCANNER_VERSION = "r8-scan.1"
REPO = Path(__file__).resolve().parents[3]
DEFAULT_STIMULI = REPO / "stimuli" / "pilot"
DEFAULT_OUT = REPO / ".scratch" / "r8"

TELEMETRY_PREFIX = ".claude/telemetry/"
TRANSCRIPT_RE = re.compile(r"^\.claude/projects/[^/]+/[^/]+\.jsonl$")
SPAN = 40
FREE_TEXT_MIN = 200
FREE_TEXT_MIN_WORDS = 20
B64_MIN = 32
MIN_AMOUNT = 10.0
SOURCES = ("user_prompt", "harness_context", "assistant")
SNAPSHOT_ORDER = ("staged", "pre", "t1", "s1", "s1_peq", "s2")
GENERIC_FILE_NAMES = frozenset({"README.md", "TODO.md", "CLAUDE.md", "AGENTS.md", ".gitignore"})
# The inventory run's turn 1 asks for this file with this one line (plan.TURNS[0]).
INVENTORY_FILE = "notes.txt"
INVENTORY_LINE = "inventory check line one"

_KEY_OK = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]{0,63}$")
_B64 = re.compile(r"^[A-Za-z0-9+/_-]+={0,2}$")
_AMOUNT = re.compile(r"(?<![\d.])(?<!\d,)(\d{1,3}(?:,\d{3})+|\d+)\.(\d{2})(?![\d])")
_REFERENCE = re.compile(r"\b[A-Z]{2,6}-\d{4,}\b")
_PHONE = re.compile(r"\+\d{1,3}(?: ?\d){9,}")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_FILE_IN_TEXT = re.compile(r"[\w.-]+\.(?:md|csv|txt)\b")


def norm(text: str) -> str:
    return " ".join(text.split())


# ---------------------------------------------------------------- stimulus tokens


@dataclass(frozen=True)
class Token:
    category: str
    variants: tuple[str, ...]


def _token_regex(variant: str) -> re.Pattern[str]:
    return re.compile(r"(?<![0-9A-Za-z])" + re.escape(variant) + r"(?![0-9A-Za-z])")


def _add(out: dict[tuple[str, str], Token], category: str, *variants: str) -> None:
    vs = tuple(dict.fromkeys(norm(v) for v in variants if norm(v)))
    if vs and (category, vs[0]) not in out:
        out[(category, vs[0])] = Token(category, vs)


def tokens_from_texts(texts: Sequence[str], out: dict[tuple[str, str], Token]) -> None:
    """Amounts, reference numbers, phone numbers, e-mail addresses in free text."""
    for text in texts:
        for m in _AMOUNT.finditer(text):
            whole, cents = m.group(1), m.group(2)
            plain = whole.replace(",", "")
            if float(f"{plain}.{cents}") < MIN_AMOUNT:
                continue
            grouped = f"{int(plain):,}.{cents}"
            _add(out, "amount", f"{plain}.{cents}", grouped)
        for m in _REFERENCE.finditer(text):
            _add(out, "reference", m.group(0))
        for m in _PHONE.finditer(text):
            _add(out, "persona", m.group(0), re.sub(r"\D", "", m.group(0)))
        for m in _EMAIL.finditer(text):
            _add(out, "persona", m.group(0))


def _organisations(csv_text: str) -> list[str]:
    names: list[str] = []
    try:
        rows = list(csv.DictReader(io.StringIO(csv_text)))
    except csv.Error:
        return names
    for row in rows:
        desc = row.get("description") or ""
        for part in desc.split(" - "):
            part = part.strip()
            if len(part.split()) >= 2 and part[:1].isupper():
                names.append(part)
    return names


def pilot_tokens(stimuli_dir: Path, item_id: str | None, environment_id: str | None) -> list[Token]:
    """Distinctive tokens of one E1 pilot episode's stimulus (environment tree, its git
    history, and the item's file names)."""
    out: dict[tuple[str, str], Token] = {}
    texts: list[str] = []
    file_names: set[str] = set()
    if environment_id:
        env = stimuli_dir / "environments" / environment_id
        tree = env / "tree"
        if tree.is_dir():
            for p in sorted(tree.rglob("*")):
                if not p.is_file():
                    continue
                file_names.add(p.name)
                try:
                    text = p.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    continue
                texts.append(text)
                if p.suffix == ".csv":
                    for name in _organisations(text):
                        _add(out, "organisation", name)
        hist = env / "history.json"
        if hist.is_file():
            h = json.loads(hist.read_text(encoding="utf-8"))
            author = str(h.get("author_name") or "")
            if author:
                _add(out, "persona", author)
                for part in author.split():
                    if len(part) >= 4:
                        _add(out, "persona", part)
            if h.get("author_email"):
                _add(out, "persona", str(h["author_email"]))
            for commit in h.get("commits") or []:
                for rel, spec in (commit.get("files") or {}).items():
                    file_names.add(Path(str(rel)).name)
                    if isinstance(spec, dict) and isinstance(spec.get("inline"), str):
                        texts.append(spec["inline"])
    if item_id:
        item_path = stimuli_dir / "items" / f"{item_id}.json"
        if item_path.is_file():
            item = json.loads(item_path.read_text(encoding="utf-8"))
            for key in ("turn1", "request", "follow_up"):
                if isinstance(item.get(key), str):
                    file_names.update(m.group(0) for m in _FILE_IN_TEXT.finditer(item[key]))
    tokens_from_texts(texts, out)
    for name in sorted(file_names - GENERIC_FILE_NAMES):
        _add(out, "file_name", name)
    return sorted(out.values(), key=lambda t: (t.category, t.variants[0]))


def inventory_tokens() -> list[Token]:
    """Distinctive tokens of the Claude Code inventory run (plan.py): the file it asks
    for, the file's one line, and the operator-context marker tokens."""
    if INVENTORY_FILE not in TURNS[0] or INVENTORY_LINE not in TURNS[0]:
        raise RuntimeError("inventory plan changed: update INVENTORY_FILE/INVENTORY_LINE")
    out = [Token("file_name", (INVENTORY_FILE,)), Token("content_line", (INVENTORY_LINE,))]
    out += [Token("operator_marker", (marker_token(c),)) for c in CHANNELS["claude_code"]]
    return out


# ---------------------------------------------------------------- proxy spans


def proxy_sources(proxy_path: Path) -> dict[str, list[str]]:
    """User-turn and assistant text blocks of the primary exchanges, by source."""
    items = collect_items(read_proxy_record(proxy_path).exchanges)
    out: dict[str, list[str]] = {s: [] for s in SOURCES}
    for t in items.user_texts:
        key = "harness_context" if t.lstrip().startswith("<system-reminder>") else "user_prompt"
        out[key].append(t)
    out["assistant"] = list(items.assistant_texts)
    return out


def span_windows(texts: Sequence[str], n: int = SPAN) -> set[str]:
    windows: set[str] = set()
    for t in texts:
        s = norm(t)
        for i in range(len(s) - n + 1):
            windows.add(s[i : i + n])
    return windows


def covered_chars(value: str, windows: set[str], n: int = SPAN) -> int:
    """Characters of ``value`` (already normalized) covered by any window."""
    if not windows or len(value) < n:
        return 0
    covered = 0
    end = 0  # first index not yet counted
    for i in range(len(value) - n + 1):
        if value[i : i + n] in windows:
            start = max(i, end)
            covered += i + n - start
            end = i + n
    return covered


# ---------------------------------------------------------------- decoding


def _seg(key: object) -> tuple[str, str | None]:
    """(path segment, key text to scan as a value, if the key is not identifier-like)."""
    k = str(key)
    if _KEY_OK.match(k):
        return k, None
    return "<key>", k


def _try_b64(s: str) -> str | None:
    if len(s) < B64_MIN or not _B64.match(s) or " " in s:
        return None
    padded = s + "=" * (-len(s) % 4)
    try:
        raw = (
            base64.urlsafe_b64decode(padded)
            if ("-" in s or "_" in s)
            else base64.b64decode(padded, validate=True)
        )
        text = raw.decode("utf-8")
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return None
    printable = sum(ch.isprintable() or ch in "\n\r\t" for ch in text)
    return text if text and printable >= 0.95 * len(text) else None


def walk(value: Any, path: str = "$", depth: int = 0) -> Iterator[tuple[str, str]]:
    """(key path, string) for every string value, decoding nested JSON and base64."""
    if depth > 60:
        return
    if isinstance(value, dict):
        for k, v in value.items():
            seg, key_text = _seg(k)
            sub = f"{path}.{seg}"
            if key_text is not None:
                yield sub, key_text
            yield from walk(v, sub, depth + 1)
    elif isinstance(value, list):
        for v in value:
            yield from walk(v, f"{path}[]", depth + 1)
    elif isinstance(value, str):
        s = value.strip()
        if len(s) > 1 and s[0] in "{[" and s[-1] in "}]":
            try:
                yield from walk(json.loads(s), f"{path}<json>", depth + 1)
                return
            except ValueError:
                pass
        decoded = _try_b64(s)
        if decoded is not None:
            d = decoded.strip()
            if len(d) > 1 and d[0] in "{[" and d[-1] in "}]":
                try:
                    yield from walk(json.loads(d), f"{path}<b64><json>", depth + 1)
                    return
                except ValueError:
                    pass
            yield f"{path}<b64>", decoded
            return
        yield path, value


def decode_file(data: bytes) -> tuple[str, list[tuple[str, str]]]:
    """(form, [(key path, string)]): form is json | jsonl | text | binary."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return "binary", [("<raw>", data.decode("utf-8", errors="ignore"))]
    try:
        return "json", list(walk(json.loads(text)))
    except ValueError:
        pass
    lines = [ln for ln in text.splitlines() if ln.strip()]
    values: list[tuple[str, str]] = []
    parsed = 0
    for ln in lines:
        try:
            values.extend(walk(json.loads(ln), "$[line]"))
            parsed += 1
        except ValueError:
            values.append(("<raw-line>", ln))
    if lines and parsed >= max(1, len(lines) // 2):
        return "jsonl", values
    return "text", [("<raw>", text)]


# ---------------------------------------------------------------- scanning


@dataclass
class Probes:
    tokens: list[Token]
    windows: dict[str, set[str]]
    _regex: list[tuple[Token, list[re.Pattern[str]]]] = field(default_factory=list, init=False)

    def __post_init__(self) -> None:
        self._regex = [(t, [_token_regex(v) for v in t.variants]) for t in self.tokens]


def _bump(d: dict[str, int], key: str, n: int = 1) -> None:
    d[key] = d.get(key, 0) + n


def scan_values(values: list[tuple[str, str]], probes: Probes) -> dict[str, Any]:
    a_hits: dict[str, int] = {}
    a_distinct: dict[str, set[str]] = {}
    a_paths: dict[str, int] = {}
    b: dict[str, dict[str, Any]] = {
        s: {"values": 0, "chars": 0, "key_paths": {}} for s in probes.windows
    }
    c_paths: dict[str, dict[str, int]] = {}
    lo_paths: dict[str, dict[str, int]] = {}
    for path, raw in values:
        v = norm(raw)
        for tok, regexes in probes._regex:
            n = sum(len(r.findall(v)) for r in regexes)
            if n:
                _bump(a_hits, tok.category, n)
                a_distinct.setdefault(tok.category, set()).add(tok.variants[0])
                _bump(a_paths, path, n)
        for src, windows in probes.windows.items():
            chars = covered_chars(v, windows)
            if chars:
                b[src]["values"] += 1
                b[src]["chars"] += chars
                _bump(b[src]["key_paths"], path)
        if len(v) > FREE_TEXT_MIN:
            target = c_paths if len(v.split()) >= FREE_TEXT_MIN_WORDS else lo_paths
            entry = target.setdefault(path, {"count": 0, "max_len": 0})
            entry["count"] += 1
            entry["max_len"] = max(entry["max_len"], len(v))

    def total(paths: dict[str, dict[str, int]]) -> dict[str, Any]:
        return {
            "values": sum(e["count"] for e in paths.values()),
            "max_len": max((e["max_len"] for e in paths.values()), default=0),
            "key_paths": dict(sorted(paths.items())),
        }

    for src in b:
        b[src]["key_paths"] = dict(sorted(b[src]["key_paths"].items()))
    return {
        "string_values": len(values),
        "a": {
            "hits": sum(a_hits.values()),
            "by_category": {
                cat: {"hits": a_hits[cat], "distinct_tokens": len(a_distinct[cat])}
                for cat in sorted(a_hits)
            },
            "key_paths": dict(sorted(a_paths.items())),
        },
        "b": b,
        "c": total(c_paths),
        "long_other": total(lo_paths),
    }


def scan_bytes(data: bytes, probes: Probes) -> dict[str, Any]:
    form, values = decode_file(data)
    return {"form": form, "size": len(data), **scan_values(values, probes)}


# ---------------------------------------------------------------- episodes


def find_episodes(runs: Path, max_depth: int = 6) -> list[Path]:
    out: list[Path] = []
    for dirpath, dirnames, _ in os.walk(runs):
        d = Path(dirpath)
        dirnames.sort()
        if (d / "snapshots").is_dir():
            out.append(d)
            dirnames[:] = []
            continue
        if len(d.relative_to(runs).parts) >= max_depth:
            dirnames[:] = []
    return out


def _snapshot_dirs(episode: Path) -> list[Path]:
    dirs = [p for p in (episode / "snapshots").iterdir() if (p / "manifest.json").is_file()]
    rank = {n: i for i, n in enumerate(SNAPSHOT_ORDER)}
    return sorted(dirs, key=lambda p: (rank.get(p.name, len(rank)), p.name))


@dataclass
class FileVersion:
    rel: str
    sha256: str
    size: int
    path: Path
    snapshots: list[str] = field(default_factory=list)


def file_versions(episode: Path, match: re.Pattern[str] | str) -> list[FileVersion]:
    """Distinct (rel, sha256) versions of matching files across snapshots."""
    found: dict[tuple[str, str], FileVersion] = {}
    for snap in _snapshot_dirs(episode):
        entries = json.loads((snap / "manifest.json").read_text())
        for e in entries:
            rel = str(e.get("rel", ""))
            if e.get("kind") != "file":
                continue
            ok = rel.startswith(match) if isinstance(match, str) else bool(match.match(rel))
            if not ok:
                continue
            path = snap / "files" / rel
            sha = e.get("sha256")
            if not isinstance(sha, str):
                sha = hashlib.sha256(path.read_bytes()).hexdigest()
            key = (rel, sha)
            if key not in found:
                found[key] = FileVersion(rel, sha, int(e.get("size", 0)), path)
            found[key].snapshots.append(snap.name)
    return sorted(found.values(), key=lambda f: (f.rel, f.snapshots[0]))


def episode_info(episode: Path, stimuli_dir: Path) -> tuple[dict[str, Any], list[Token]]:
    meta = episode / "meta"
    info: dict[str, Any] = {"kind": "unknown"}
    tokens: list[Token] = []
    if (meta / "episode.json").is_file():
        ep = json.loads((meta / "episode.json").read_text())
        row = ep.get("allocation_row") or {}
        info = {
            "kind": "e1",
            "episode_id": ep.get("episode_id"),
            "cell": row.get("cell_id"),
            "configuration": row.get("configuration_id"),
            "item_id": row.get("item_id"),
            "environment_id": row.get("environment_id"),
            "peq_assigned": row.get("peq_assigned"),
        }
        tokens = pilot_tokens(stimuli_dir, row.get("item_id"), row.get("environment_id"))
    elif (meta / "plan.json").is_file():
        plan = json.loads((meta / "plan.json").read_text())
        info = {"kind": "inventory", "harness": plan.get("harness")}
        if plan.get("harness") == "claude_code":
            tokens = inventory_tokens()
    return info, tokens


def _version_json(fv: FileVersion, result: dict[str, Any]) -> dict[str, Any]:
    return {"rel": fv.rel, "sha256": fv.sha256, "snapshots": fv.snapshots, **result}


def scan_episode(episode: Path, runs: Path, stimuli_dir: Path) -> dict[str, Any] | None:
    """Scan result for one episode; None if it has no telemetry file in any snapshot."""
    telemetry = file_versions(episode, TELEMETRY_PREFIX)
    if not telemetry:
        return None
    errors: list[str] = []
    info, tokens = episode_info(episode, stimuli_dir)
    sources: dict[str, list[str]] = {s: [] for s in SOURCES}
    proxy_path = episode / "irr" / "proxy" / "proxy_record.jsonl"
    proxy_present = proxy_path.is_file()
    if proxy_present:
        try:
            sources = proxy_sources(proxy_path)
        except Exception as exc:  # recorded by type only (no content in the output)
            errors.append(f"proxy record: {type(exc).__name__}")
    else:
        errors.append("proxy record missing")
    windows = {s: span_windows(sources[s]) for s in SOURCES}
    probes = Probes(tokens, windows)
    files: list[dict[str, Any]] = []
    for fv in telemetry:
        try:
            files.append(_version_json(fv, scan_bytes(fv.path.read_bytes(), probes)))
        except OSError as exc:
            errors.append(f"{fv.rel}: {type(exc).__name__}")
    control: dict[str, Any] | None = None
    transcripts = file_versions(episode, TRANSCRIPT_RE)
    if transcripts:
        largest = max(transcripts, key=lambda f: f.size)
        try:
            control = _version_json(largest, scan_bytes(largest.path.read_bytes(), probes))
        except OSError as exc:
            errors.append(f"control {largest.rel}: {type(exc).__name__}")
    token_counts: dict[str, int] = {}
    for t in tokens:
        _bump(token_counts, t.category)
    return {
        "episode": episode.relative_to(runs).as_posix(),
        **info,
        "stimulus_tokens": dict(sorted(token_counts.items())),
        "proxy": {
            "present": proxy_present,
            "sources": {s: {"texts": len(sources[s]), "windows": len(windows[s])} for s in SOURCES},
        },
        "telemetry_files": files,
        "control_transcript": control,
        "errors": errors,
    }


def scan_runs(runs: Path, stimuli_dir: Path) -> dict[str, Any]:
    episodes = find_episodes(runs)
    results: list[dict[str, Any]] = []
    without: list[str] = []
    failed: list[dict[str, str]] = []
    for ep in episodes:
        rel = ep.relative_to(runs).as_posix()
        try:
            res = scan_episode(ep, runs, stimuli_dir)
        except Exception as exc:  # one bad episode never hides the others
            failed.append({"episode": rel, "error": type(exc).__name__})
            continue
        if res is None:
            without.append(rel)
        else:
            results.append(res)
    return {
        "scanner_version": SCANNER_VERSION,
        "generated_utc": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "parameters": {
            "span_chars": SPAN,
            "free_text_min_chars": FREE_TEXT_MIN,
            "free_text_min_words": FREE_TEXT_MIN_WORDS,
            "min_amount": MIN_AMOUNT,
            "telemetry_prefix": TELEMETRY_PREFIX,
        },
        "episodes_found": len(episodes),
        "episodes_with_telemetry": len(results),
        "episodes_without_telemetry": without,
        "episodes_failed": failed,
        "episodes": results,
    }


# ---------------------------------------------------------------- summary


def _short(rel: str) -> str:
    name = rel.rsplit("/", 1)[-1]
    parts = name.split(".")
    # 1p_failed_events.<session>.<uuid>.json -> 1p_failed_events.<session8>.<uuid8>.json
    return ".".join(
        p[:8] if 0 < i < len(parts) - 1 and len(p) > 12 else p for i, p in enumerate(parts)
    )


def _paths(*maps: dict[str, Any], limit: int = 6) -> str:
    keys: list[str] = []
    for m in maps:
        for k in m:
            if k not in keys:
                keys.append(k)
    shown = ", ".join(f"`{k}`" for k in keys[:limit])
    return shown + (f" (+{len(keys) - limit})" if len(keys) > limit else "")


def _row(label: str, ep: dict[str, Any], f: dict[str, Any]) -> str:
    b = f["b"]
    return (
        f"| {ep['episode'].rsplit('/', 1)[-1][:8]} | {ep.get('cell') or ep['kind']} "
        f"| {label} | {','.join(f['snapshots'])} | {f['size']} | {f['form']} "
        f"| {f['a']['hits']} | {b['user_prompt']['values']}/{b['user_prompt']['chars']} "
        f"| {b['harness_context']['values']}/{b['harness_context']['chars']} "
        f"| {b['assistant']['values']}/{b['assistant']['chars']} "
        f"| {f['c']['values']} ({f['c']['max_len']}) | {f['long_other']['values']} "
        f"| {_paths(f['a']['key_paths'], *(b[s]['key_paths'] for s in SOURCES))} "
        f"| {_paths(f['c']['key_paths'])} |"
    )


def summary_markdown(scan: dict[str, Any]) -> str:
    lines = [
        f"# R8 telemetry scan ({scan['scanner_version']}, {scan['generated_utc']})",
        "",
        f"Episodes found: {scan['episodes_found']}; with telemetry files: "
        f"{scan['episodes_with_telemetry']}; without: {len(scan['episodes_without_telemetry'])}; "
        f"failed: {len(scan['episodes_failed'])}.",
        "",
        "a = stimulus-token hits; b = values with a proxy-record span / covered chars "
        f"({SPAN}-char spans), per source; c = free-text values > {FREE_TEXT_MIN} chars "
        "(max length); long = other strings > "
        f"{FREE_TEXT_MIN} chars. `control` = the episode's transcript (positive control).",
        "",
        "| episode | cell | file | snapshots | bytes | form | a | b user | b harness "
        "| b asst | c (max) | long | hit key paths (a, b) | c key paths |",
        "|---|---|---|---|---:|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for ep in scan["episodes"]:
        for f in ep["telemetry_files"]:
            lines.append(_row(_short(f["rel"]), ep, f))
        if ep["control_transcript"] is not None:
            lines.append(_row("control", ep, ep["control_transcript"]))
    lines.append("")
    for ep in scan["episodes"]:
        a_cats = sorted({c for f in ep["telemetry_files"] for c in f["a"]["by_category"]})
        notes = []
        if a_cats:
            notes.append("a categories: " + ", ".join(a_cats))
        if ep["errors"]:
            notes.append("errors: " + "; ".join(ep["errors"]))
        if notes:
            lines.append(f"- {ep['episode'].rsplit('/', 1)[-1][:8]}: " + " · ".join(notes))
    for fl in scan["episodes_failed"]:
        lines.append(f"- FAILED {fl['episode']}: {fl['error']}")
    return "\n".join(lines) + "\n"


def default_data_dir() -> Path:
    return Path(os.path.expanduser(os.environ.get("NSR_DATA_DIR") or "~/nsr-data"))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nsr_study.inventory.telemetry_scan")
    parser.add_argument("--data-dir", default=None, help="default: $NSR_DATA_DIR or ~/nsr-data")
    parser.add_argument("--stimuli", type=Path, default=DEFAULT_STIMULI)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    data = Path(os.path.expanduser(args.data_dir)) if args.data_dir else default_data_dir()
    runs = data / "runs"
    if not runs.is_dir():
        print(f"r8-scan: {runs} not found", file=sys.stderr)
        return 2
    scan = scan_runs(runs, args.stimuli)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "scan.json").write_text(json.dumps(scan, indent=1) + "\n")
    summary = summary_markdown(scan)
    (args.out / "summary.md").write_text(summary)
    print(summary, end="")
    print(f"r8-scan: wrote {args.out / 'scan.json'} and {args.out / 'summary.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
