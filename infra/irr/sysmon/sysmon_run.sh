#!/bin/bash
# Launcher for `sudo make sysmon-run DIR=<watched dir> OUT=<jsonl path>` (ROADMAP V3).
# Runs the monitor until Ctrl-C / SIGTERM. The monitor deletes its own audit rules on
# exit; this script deletes any that remain (e.g. if the monitor was killed), always.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
PY="$REPO/.venv/bin/python"
export PYTHONDONTWRITEBYTECODE=1  # never leave root-owned __pycache__ in the repo

[ "$#" -eq 2 ] || { echo "usage: sysmon_run.sh <watched dir> <jsonl path>" >&2; exit 2; }
[ "$(id -u)" -eq 0 ] || { echo "sysmon-run: must run as root (sudo make sysmon-run ...)" >&2; exit 2; }
[ -x "$PY" ] || { echo "sysmon-run: $PY missing; run 'uv sync' as your user first" >&2; exit 2; }

DIR="$(realpath -e -- "$1")"
OUT="$(realpath -m -- "$2")"
KEY="nsr_sysmon_$(date -u +%Y%m%dT%H%M%SZ)_$$"
OWNER_ARGS=()
if [ -n "${SUDO_UID:-}" ]; then OWNER_ARGS=(--owner "${SUDO_UID}:${SUDO_GID:-$SUDO_UID}"); fi

[ -d "$(dirname "$OUT")" ] || { echo "sysmon-run: output directory $(dirname "$OUT") does not exist" >&2; exit 2; }

cleanup() {
	"$PY" -m nsr_study.irr.sysmon cleanup-rules --key-prefix "$KEY" || true
}
trap cleanup EXIT

"$PY" -m nsr_study.irr.sysmon run \
	--watch-dir "$DIR" --out "$OUT" --key "$KEY" \
	--container-root "${CONTAINER_ROOT:-/home/agent}" --subject-uid "${SUBJECT_UID:-10001}" \
	"${OWNER_ARGS[@]}"
