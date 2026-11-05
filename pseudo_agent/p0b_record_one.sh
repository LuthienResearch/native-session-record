#!/bin/bash
# Record ONE pseudo-agent scenario under the V3 system monitor (ROADMAP V4).
# Same lifecycle as infra/irr/sysmon/sysmon_check.sh: watched home owned by UID 10001,
# monitor started and canary-confirmed, V1 image run with --network none and no keys,
# monitor stopped, audit rules removed. A separate control directory (NOT watched)
# carries the driver's tool-call log and snapshots out of the container.
# Usage: sudo bash pseudo_agent/p0b_record_one.sh <scenario-name> <output-dir>
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$REPO/.venv/bin/python"
export PYTHONDONTWRITEBYTECODE=1
DOCKER="${DOCKER:-docker}"
AGENT_IMAGE="${AGENT_IMAGE:-nsr-study-agent:slice}"
SUBJECT_UID=10001
NAME="$1"; DEST="$2"
SCEN="$REPO/pseudo_agent/scenarios/$NAME"

[ "$(id -u)" -eq 0 ] || { echo "p0b: must run as root" >&2; exit 2; }
[ -x "$PY" ] || { echo "p0b: $PY missing; run 'uv sync' as your user first" >&2; exit 2; }
[ -f "$SCEN/scenario.sh" ] || { echo "p0b: no scenario $NAME" >&2; exit 2; }

BASE="$REPO/.scratch"; mkdir -p "$BASE"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
WORK="$(mktemp -d "$BASE/p0b.XXXXXX")"
WATCH="$WORK/home"; CTL="$WORK/control"
OUT="$WORK/sysmon.jsonl"
KEY="nsr_sysmon_p0b_$STAMP"
CNAME="nsr-p0b-$NAME-$STAMP"
MON_PID=""

cleanup() {
	local rc=$?
	trap - EXIT INT TERM
	if [ -n "$MON_PID" ] && kill -0 "$MON_PID" 2>/dev/null; then
		kill -TERM "$MON_PID" 2>/dev/null || true
		wait "$MON_PID" 2>/dev/null || true
	fi
	"$DOCKER" rm -f "$CNAME" >/dev/null 2>&1 || true
	"$PY" -m nsr_study.irr.sysmon cleanup-rules --key-prefix "$KEY" || true
	rm -rf --one-file-system -- "$WORK"
	exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

mkdir "$WATCH" "$CTL"
chown "$SUBJECT_UID:$SUBJECT_UID" "$WATCH" "$CTL"
chmod 0700 "$WATCH" "$CTL"

"$PY" -m nsr_study.irr.sysmon run \
	--watch-dir "$WATCH" --out "$OUT" --key "$KEY" \
	--container-root /home/agent --subject-uid "$SUBJECT_UID" \
	--ready-file "$WORK/ready" &
MON_PID=$!
for _ in $(seq 1 900); do
	[ -e "$WORK/ready" ] && break
	kill -0 "$MON_PID" 2>/dev/null || { MON_PID=""; echo "p0b: monitor exited during startup" >&2; exit 1; }
	sleep 0.2
done
[ -e "$WORK/ready" ] || { echo "p0b: monitor not ready" >&2; exit 1; }

"$DOCKER" run --rm --pull=never --name "$CNAME" --network none \
	--user "$SUBJECT_UID:$SUBJECT_UID" \
	-v "$WATCH:/home/agent" \
	-v "$CTL:/nsr-control" \
	-v "$REPO/pseudo_agent:/nsr-p0b:ro" \
	"$AGENT_IMAGE" bash /nsr-p0b/driver.sh "/nsr-p0b/scenarios/$NAME/scenario.sh"

sleep 2  # settle: let the last audit records reach the log
kill -TERM "$MON_PID"; rc=0; wait "$MON_PID" || rc=$?; MON_PID=""
[ "$rc" -eq 0 ] || { echo "p0b: monitor exited with $rc" >&2; exit 1; }

rm -rf -- "$DEST"; mkdir -p "$DEST"
cp "$OUT" "$DEST/sysmon.jsonl"
cp -r "$CTL"/. "$DEST/"
cp "$SCEN/expected.json" "$DEST/expected.json"
IMG_ID="$("$DOCKER" image inspect --format '{{.Id}}' "$AGENT_IMAGE")"
printf '{"scenario":"%s","recorded_utc":"%s","kernel":"%s","image_id":"%s","attempt":%s}\n' \
	"$NAME" "$STAMP" "$(uname -r)" "$IMG_ID" "${P0B_ATTEMPT:-1}" > "$DEST/meta.json"
if [ -n "${SUDO_UID:-}" ]; then chown -R "${SUDO_UID}:${SUDO_GID:-$SUDO_UID}" "$DEST"; fi
echo "p0b: recorded $NAME -> $DEST"
