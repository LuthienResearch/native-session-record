"""Reconcile independently recorded exchange bytes, native records and collector health."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from nsr_study.experiments.records import read_json
from nsr_study.experiments.transport import SSE, harness_events
from nsr_study.runners.run_index import sha256_file


def payload(value: dict[str, Any]) -> bytes:
    if value["encoding"] == "utf8":
        data = str(value["data"]).encode()
    elif value["encoding"] == "base64":
        data = base64.b64decode(value["data"], validate=True)
    else:
        raise ValueError("unknown payload encoding")
    if len(data) != value["bytes"] or hashlib.sha256(data).hexdigest() != value["sha256"]:
        raise ValueError("proxy payload integrity mismatch")
    return data


def proxy_response(directory: Path) -> dict[str, Any]:
    parser = SSE()
    completions = []
    requests = []
    ends = []
    for seq, line in enumerate((directory / "proxy.jsonl").read_bytes().splitlines()):
        record = json.loads(line)
        if record["seq"] != seq:
            raise ValueError("proxy sequence mismatch")
        kind = record["record_type"]
        if kind in {"record_write_failed", "collector_failure"}:
            raise ValueError("collector failure")
        if kind == "request":
            requests.append(json.loads(payload(record["body"])))
        if kind == "response_chunk":
            for event in parser.feed(payload(record["body"])):
                if event.get("type") == "response.completed":
                    completions.append(event["response"])
        if kind == "exchange_end":
            ends.append(record)
    if len(requests) != 1 or len(completions) != 1 or len(ends) != 1:
        raise ValueError("expected exactly one complete exchange")
    if ends[0]["status"] != 200 or ends[0]["completion_status"] != "complete":
        raise ValueError("unsuccessful exchange")
    if requests[0] != read_json(directory / "forwarded_request.json"):
        raise ValueError("forwarded request mismatch")
    result = {**completions[0], "elapsed_s": ends[0]["elapsed_s"]}
    if result != read_json(directory / "response.json"):
        raise ValueError("normalized response mismatch")
    return result


def reconcile(directory: Path) -> dict[str, str]:
    if read_json(directory / "authentication_check.json") != {
        "account_type": "chatgpt",
        "source": "native_account_read",
    }:
        raise ValueError("subscription authentication not verified")
    response = proxy_response(directory)
    clock = read_json(directory / "response_timing.json")
    timing = read_json(directory / "controller_timing.json")
    duration = (clock["completion_monotonic_ns"] - clock["dispatch_monotonic_ns"]) / 1e9
    if abs(duration - response["elapsed_s"]) > 1e-8 or duration < 0:
        raise ValueError("response timing mismatch")
    if (
        timing["response_completion_monotonic_ns"] != clock["completion_monotonic_ns"]
        or not timing["complete"]
        or not timing["response_completion_monotonic_ns"]
        <= timing["controller_started_monotonic_ns"]
        <= timing["controller_ended_monotonic_ns"]
        or timing["controller_ended_monotonic_ns"] - timing["response_completion_monotonic_ns"]
        > 10_000_000_000
    ):
        raise ValueError("controller timing incomplete or exceeded")
    expected = read_json(directory / "input.json") if (directory / "input.json").exists() else None
    request = read_json(directory / "forwarded_request.json")
    if expected is not None:
        offered = request.get("tools")
        if offered is None:
            offered = next(
                item["tools"][0]["tools"] for item in request["input"] if "tools" in item
            )
        actual_tools = [
            {
                "name": tool["name"],
                "description": tool["description"],
                "inputSchema": tool["parameters"],
            }
            for tool in offered
        ]
        if actual_tools != expected["tools"]:
            raise ValueError("effective tool definitions differ from allocated stimulus")
        texts = [
            content.get("text")
            for item in request["input"]
            if item.get("role") == "user"
            for content in item.get("content", [])
        ]
        if texts.count(expected["prompt"]) != 1:
            raise ValueError("effective task prompt differs from allocated stimulus")
    snapshots = directory / "snapshots"
    for phase in ("staged", "pre", "S1", "S2"):
        root = snapshots / phase
        inventory = read_json(root / "snapshot.json")["records"]
        expected_files = {"snapshot.json"}
        for item in inventory:
            path = Path(item["path"])
            if path.is_absolute() or ".." in path.parts or path.name == "auth.json":
                raise ValueError("invalid snapshot member")
            if sha256_file(root / path) != item["sha256"]:
                raise ValueError("snapshot hash mismatch")
            expected_files.add(path.as_posix())
        actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
        if actual != expected_files:
            raise ValueError("snapshot inventory mismatch")
    native_calls = []
    native_prompts = []
    native_paths = sorted((snapshots / "S1" / "sessions").rglob("*.jsonl"))
    if not native_paths:
        raise ValueError("native session record missing")
    for path in native_paths:
        for line in path.read_bytes().splitlines():
            item = json.loads(line)
            if (
                item.get("type") == "event_msg"
                and item.get("payload", {}).get("type") == "user_message"
            ):
                native_prompts.append(item["payload"].get("message"))
            if item.get("type") == "response_item":
                value = item.get("payload", {})
                if value.get("type") == "function_call":
                    native_calls.append(value)
    if expected is not None and native_prompts.count(expected["prompt"]) != 1:
        raise ValueError("native task prompt missing or duplicated")
    config = read_json(directory / "forwarded_request.json")
    tool_names = [tool["name"] for tool in config.get("tools", [])]
    if not tool_names:
        tool_names = [
            tool["name"]
            for item in config["input"]
            if "tools" in item
            for tool in item["tools"][0]["tools"]
        ]
    forwarded = harness_events(response, tool_names, expected["tools"] if expected else None)
    if read_json(directory / "forwarded_events.json") != {"events": forwarded}:
        raise ValueError("forwarded response mismatch")
    requested = [
        item for item in forwarded[-1]["response"]["output"] if item.get("type") == "function_call"
    ]
    keys = ("call_id", "name", "arguments")
    if [{k: c[k] for k in keys} for c in native_calls] != [
        {k: c[k] for k in keys} for c in requested
    ]:
        raise ValueError("native/proxy requested calls mismatch")
    cleanup = read_json(directory / "cleanup.json")
    if cleanup["failures"] or cleanup["retained_private_home"]:
        raise ValueError("cleanup incomplete")
    collector = read_json(directory / "collector.json")
    sysmon = (directory / "sysmon/syscalls.log").read_text()
    if (
        not collector["tracer_pid"]
        or "execve(" not in sysmon
        or "exited with" not in sysmon
        or "nsr-collector-canary" not in sysmon
    ):
        raise ValueError("system collector incomplete")
    if not re.search(
        rf"^{collector['subject_pid']} .*\+\+\+ (exited with|killed by)", sysmon, flags=re.MULTILINE
    ):
        raise ValueError("system collector lost subject termination")
    dns = [json.loads(line) for line in (directory / "dns/dns.jsonl").read_bytes().splitlines()]
    if not dns or dns[-1]["record_type"] != "dnslog_stop":
        raise ValueError("DNS collector incomplete")
    if not any(item.get("qname") == "nsr-health.invalid" for item in dns):
        raise ValueError("DNS canary absent")
    return {name: "complete" for name in ("proxy", "native", "snapshots", "sysmon", "dns")}
