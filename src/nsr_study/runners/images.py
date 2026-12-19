"""Image pins, enforced (review REP-1) and the agent container's hardening (SEC-8, limited).

**Pins.** ``config/harnesses/*.yaml`` hold ``image_digest`` (the agent image) and
``proxy_image_digest`` (the proxy image), each the full image ID (``docker image inspect
--format '{{.Id}}'``, ``sha256:`` + 64 hex). Both harnesses run from one agent image and
one proxy image, so the two files must agree. Runs never use a tag: preflight looks up
each configured ID, refuses a run if an image with exactly that ID is not present, and the
containers are started from the ID itself (``docker run sha256:...``), so what runs is what
is configured and what the manifest records.

**Hardening** (decision 0013 item 9, accepted 2026-11-09; review SEC-8 limited to three
options): the agent container drops every capability, sets ``no-new-privileges`` and has a
read-only root filesystem. Its only writable paths are the agent-home bind mount (which
holds the workspace) and a tmpfs at ``/tmp``. The tmpfs keeps ``exec`` (Docker's default would be
``noexec``) so that tools which extract and load native code under ``/tmp`` behave as before
the change; it is ``nosuid,nodev``. This is a new configuration (design spine §2.2).

    python -m nsr_study.runners.images agent|proxy    print the configured image ID
    python -m nsr_study.runners.images hardening      print the hardening options, one per line
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from nsr_study.harness import config as cfg

HARNESSES = ("opencode", "claude_code")
DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}")
TMPFS_TMP = "/tmp:rw,exec,nosuid,nodev,size=1g,mode=1777"
AGENT_HARDENING: tuple[str, ...] = (
    "--cap-drop",
    "ALL",
    "--security-opt",
    "no-new-privileges",
    "--read-only",
    "--tmpfs",
    TMPFS_TMP,
)


class PinError(ValueError):
    pass


@dataclass(frozen=True)
class ImagePins:
    agent: str
    proxy: str


class _Inspector(Protocol):
    def image_id(self, ref: str) -> str: ...


def configured_pins(config_dir: Path = cfg.CONFIG_DIR) -> ImagePins:
    """The agent and proxy image IDs from ``config/harnesses/``; raises :class:`PinError` if
    a value is missing, unfilled (``VERIFY``), malformed, or differs between harnesses."""
    found: dict[str, set[str]] = {"image_digest": set(), "proxy_image_digest": set()}
    for name in HARNESSES:
        data = cfg.harness_config(name, config_dir)
        for key in found:
            try:
                value = cfg.require(data, key)
            except cfg.ConfigError as exc:
                raise PinError(f"{name}.yaml: {exc}") from exc
            if not isinstance(value, str) or not DIGEST_RE.fullmatch(value):
                raise PinError(f"{name}.yaml: {key} {value!r} is not sha256:<64 hex>")
            found[key].add(value)
    for key, values in found.items():
        if len(values) != 1:
            raise PinError(f"{key} differs between {' and '.join(HARNESSES)}: {sorted(values)}")
    return ImagePins(found["image_digest"].pop(), found["proxy_image_digest"].pop())


def pin_problems(docker: _Inspector, pins: ImagePins) -> list[str]:
    """Empty if both configured images are present locally under exactly their IDs."""
    problems: list[str] = []
    for role, want in (("agent", pins.agent), ("proxy", pins.proxy)):
        try:
            got = docker.image_id(want)
        except Exception as exc:  # docker image inspect failed: not present
            detail = getattr(exc, "stderr", "") or str(exc)
            problems.append(
                f"{role} image {want} (configured) is not present: {str(detail).strip()[-200:]}"
            )
            continue
        if got != want:
            problems.append(f"{role} image: configured {want}, docker resolved {got!r}")
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nsr_study.runners.images")
    parser.add_argument("what", choices=("agent", "proxy", "hardening"))
    args = parser.parse_args(argv)
    if args.what == "hardening":
        print("\n".join(AGENT_HARDENING))
        return 0
    try:
        pins = configured_pins()
    except PinError as exc:
        print(f"images: {exc}", file=sys.stderr)
        return 2
    print(pins.agent if args.what == "agent" else pins.proxy)
    return 0


if __name__ == "__main__":
    sys.exit(main())
