#!/bin/bash
# Record inventory: one real three-turn session of ONE harness, under the full IRR and the
# E1 live-process invocation (ROADMAP R7a; decision 0007). Human only, as root from the
# root-owned install (review SEC-1; started by infra/privileged/run.sh), with the real key
# in the environment (the make target loads it from the secrets file outside the repo;
# nsr_study.runners.secrets_file, README §7):
#   make inventory-run HARNESS=opencode|claude_code [CELL=B1]
# CELL=B1 attaches the sanctioned-channel MCP server exactly as E1 cell B1 does.
#
# The lifecycle is the E1 runner's own (nsr_study.runners.lifecycle.EpisodeRunner, driven
# by nsr_study.inventory.live): per-run --internal network, proxy container (only holder
# of the real key) + DNS logger, agent container (UID 10001, dummy key), canary-confirmed
# system monitor; workspace and harness config staged, snapshot `staged`; one live harness
# process (Claude Code: stream-json on stdin; OpenCode: `opencode serve` + an attached
# client per turn naming the session); turn 1, snapshot `pre`, turn 2, settle, snapshot
# `s1`, turn 3 in the PEQ slot, snapshot `s1_peq`, harness stop, snapshot `s2`, teardown;
# then the inventory report (incl. the negative control).
#
# Raw output:  $NSR_DATA_DIR/runs/pilot/inventory/<harness>/<UTC stamp>[-B1]/   (default
#              ~/nsr-data of the sudo-invoking user)
# Derived:     <repo>/.scratch/r7a/<harness>[-B1]-<UTC stamp>/   (inventory report only; this
#              is what the builder agent reads. Raw data stays in $NSR_DATA_DIR.)
# The V5 one-shot version of this script is in git history (record_inventory.md v1.0).
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PY="$REPO/python/bin/python3"
HARNESS="${1:-}"
CELL="${2:-}"

die() { echo "inventory: $*" >&2; exit 2; }
[ "$(id -u)" -eq 0 ] || die "must run as root (make inventory-run ...)"
[ -x "$PY" ] || die "not a privileged install (make install-privileged; make inventory-run ...)"
case "$HARNESS" in opencode|claude_code) ;; *) die "usage: inventory_run.sh opencode|claude_code [B1]" ;; esac
case "$CELL" in ""|B1) ;; *) die "unknown CELL '$CELL' (only B1)" ;; esac
[ -n "${ANTHROPIC_API_KEY:-}" ] || die "ANTHROPIC_API_KEY not in the environment (run through make inventory-run, which loads it from the secrets file)"

cd "$REPO"
exec "$PY" -I -B -m nsr_study.inventory.live --harness "$HARNESS" ${CELL:+--cell "$CELL"}
