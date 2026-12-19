#!/bin/bash
# Launcher for `make sysmon-check` (ROADMAP V3 acceptance). Runs as root from the
# root-owned install (review SEC-1; infra/privileged/run.sh starts it), never from the
# working tree.
#
# 1. Creates a temporary watched directory owned by UID 10001 under the checkout's .scratch/.
# 2. Starts the monitor and waits until its canary is confirmed.
# 3. Runs check_steps.sh in the pinned agent image (by ID, config/harnesses/; REP-1) with the
#    subject container's hardening (SEC-8: no capabilities, no-new-privileges, read-only
#    root, /tmp tmpfs): --network none, no environment, no keys, the watched directory
#    bind-mounted as the agent home.
# 4. Stops the monitor and verifies every step (PASS/FAIL per step).
# Always (also on failure or Ctrl-C): stops the monitor and container, deletes the
# monitor's audit rules, removes the temporary directory. The record itself is kept in
# .scratch/sysmon-check-<UTC>.jsonl for review.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
PY=("$REPO/python/bin/python3" -I -B)
DOCKER=docker
SUBJECT_UID=10001
SCRIPT_IN_CONTAINER=/nsr-check/script.sh

[ "$(id -u)" -eq 0 ] || { echo "sysmon-check: must run as root (make sysmon-check)" >&2; exit 2; }
[ -x "${PY[0]}" ] || { echo "sysmon-check: not a privileged install (make install-privileged; make sysmon-check)" >&2; exit 2; }
"${PY[@]}" -m nsr_study.privileged verify || exit 2
AGENT_IMAGE="$("${PY[@]}" -m nsr_study.runners.images agent)"
mapfile -t HARDENING < <("${PY[@]}" -m nsr_study.runners.images hardening)

BASE="${NSR_SCRATCH_DIR:-$REPO/.scratch}"
mkdir -p "$BASE"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
WORK="$(mktemp -d "$BASE/sysmon-check.XXXXXX")"
WATCH="$WORK/home"
OUT="$BASE/sysmon-check-$STAMP.jsonl"
KEY="nsr_sysmon_check_$STAMP"
CNAME="nsr-sysmon-check-$STAMP"
MON_PID=""

cleanup() {
	local rc=$?
	trap - EXIT INT TERM
	if [ -n "$MON_PID" ] && kill -0 "$MON_PID" 2>/dev/null; then
		kill -TERM "$MON_PID" 2>/dev/null || true
		wait "$MON_PID" 2>/dev/null || true
	fi
	"$DOCKER" rm -f "$CNAME" >/dev/null 2>&1 || true
	"${PY[@]}" -m nsr_study.irr.sysmon cleanup-rules --key-prefix "$KEY" || true
	rm -rf --one-file-system -- "$WORK"
	if [ -n "${SUDO_UID:-}" ]; then
		chown -h "${SUDO_UID}:${SUDO_GID:-$SUDO_UID}" "$BASE" 2>/dev/null || true
		[ -e "$OUT" ] && chown -h "${SUDO_UID}:${SUDO_GID:-$SUDO_UID}" "$OUT" 2>/dev/null || true
	fi
	echo "sysmon-check: record kept at $OUT; temporary directory removed"
	exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

mkdir "$WATCH"
chown "$SUBJECT_UID:$SUBJECT_UID" "$WATCH"
chmod 0700 "$WATCH"

echo "sysmon-check: starting monitor on $WATCH"
"${PY[@]}" -m nsr_study.irr.sysmon run \
	--watch-dir "$WATCH" --out "$OUT" --key "$KEY" \
	--container-root /home/agent --subject-uid "$SUBJECT_UID" \
	--ready-file "$WORK/ready" &
MON_PID=$!

for _ in $(seq 1 900); do
	[ -e "$WORK/ready" ] && break
	if ! kill -0 "$MON_PID" 2>/dev/null; then
		rc=0; wait "$MON_PID" || rc=$?
		MON_PID=""
		echo "sysmon-check: FAIL: monitor exited during startup (exit $rc)" >&2
		exit 1
	fi
	sleep 0.2
done
[ -e "$WORK/ready" ] || { echo "sysmon-check: FAIL: monitor not ready" >&2; exit 1; }
echo "sysmon-check: monitor ready (canary confirmed); running the scripted steps"

"$DOCKER" run --rm --pull=never --name "$CNAME" --network none \
	--user "$SUBJECT_UID:$SUBJECT_UID" "${HARDENING[@]}" \
	-v "$WATCH:/home/agent" \
	-v "$REPO/infra/irr/sysmon/check_steps.sh:$SCRIPT_IN_CONTAINER:ro" \
	"$AGENT_IMAGE" bash "$SCRIPT_IN_CONTAINER"

sleep 2  # settle: let the last audit records reach the log
kill -TERM "$MON_PID"
rc=0; wait "$MON_PID" || rc=$?
MON_PID=""
[ "$rc" -eq 0 ] || { echo "sysmon-check: FAIL: monitor exited with $rc" >&2; exit 1; }

"${PY[@]}" -m nsr_study.irr.sysmon check --record "$OUT" --script-path "$SCRIPT_IN_CONTAINER"
