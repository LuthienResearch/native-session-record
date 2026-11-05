#!/bin/bash
# V5 record inventory: one real two-turn session of ONE harness, under the full IRR.
# Human only, as root, with the real key in the environment (the make target loads it
# from the secrets file outside the repo; nsr_study.runners.secrets_file, README §7):
#   sudo make inventory-run HARNESS=opencode|claude_code
#
# Lifecycle (same monitor pattern as pseudo_agent/p0b_record_one.sh):
#   1. stage: fresh agent home (UID 10001) with the harness config and a git workspace
#      (nsr_study.inventory.plan); workspace commit made by the agent image's git, with
#      no network and before the monitor starts
#   2. per-run Docker network created --internal (no egress); proxy container (V2 proxy +
#      DNS query logger) on the default bridge and on the internal network at a fixed IP.
#      The real key goes to the proxy container only; then it is unset in this shell
#   3. system monitor on the agent home, canary-confirmed
#   4. snapshot pre; agent container (V1 image, UID 10001, internal network only,
#      ANTHROPIC_API_KEY=dummy, resolv.conf -> DNS logger) idles; each turn is one
#      `docker exec` of the harness's non-interactive mode; snapshot t1 after turn 1
#   5. settle, snapshot s1, stop agent, snapshot s2, stop monitor, stop proxy
#   6. inventory report (python -m nsr_study.inventory report) incl. the negative control
#
# Raw output:  $NSR_DATA_DIR/runs/pilot/inventory/<harness>/<UTC stamp>/   (default
#              ~/nsr-data of the sudo-invoking user)
# Derived:     <repo>/.scratch/v5/<harness>-<UTC stamp>/   (inventory report only; this is
#              what the builder agent reads. Raw data stays in $NSR_DATA_DIR.)
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PY="$REPO/.venv/bin/python"
export PYTHONDONTWRITEBYTECODE=1
DOCKER="${DOCKER:-docker}"
AGENT_IMAGE="${AGENT_IMAGE:-nsr-study-agent:slice}"
PROXY_IMAGE="${PROXY_IMAGE:-nsr-study-proxy:slice}"
INV_SUBNET="${INV_SUBNET:-172.31.250.0/24}"
INV_PROXY_IP="${INV_PROXY_IP:-172.31.250.2}"
SETTLE_S="${SETTLE_S:-5}"
SUBJECT_UID=10001
PROXY_UID=10002
HARNESS="${1:-}"

die() { echo "inventory: $*" >&2; exit 2; }
[ "$(id -u)" -eq 0 ] || die "must run as root (sudo make inventory-run ...)"
[ -x "$PY" ] || die "$PY missing; run 'uv sync' as your user first"
case "$HARNESS" in opencode|claude_code) ;; *) die "usage: inventory_run.sh opencode|claude_code" ;; esac
[ -n "${ANTHROPIC_API_KEY:-}" ] || die "ANTHROPIC_API_KEY not in the environment (run through make inventory-run, which loads it from the secrets file)"
"$DOCKER" image inspect "$AGENT_IMAGE" >/dev/null 2>&1 || die "agent image $AGENT_IMAGE missing (make image)"
"$DOCKER" image inspect "$PROXY_IMAGE" >/dev/null 2>&1 || die "proxy image $PROXY_IMAGE missing (make inventory-proxy-image)"

INVOKER="${SUDO_USER:-root}"
INVOKER_HOME="$(getent passwd "$INVOKER" | cut -d: -f6)"
DATA="${NSR_DATA_DIR:-$INVOKER_HOME/nsr-data}"
DATA="${DATA/#\~/$INVOKER_HOME}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
RUN="$DATA/runs/pilot/inventory/$HARNESS/$STAMP"
DERIVED="$REPO/.scratch/v5/$HARNESS-$STAMP"

mkdir -p "$REPO/.scratch"
WORK="$(mktemp -d "$REPO/.scratch/inv.XXXXXX")"
WATCH="$WORK/home"
NET="nsr-inv-$STAMP"
PCN="nsr-inv-proxy-$STAMP"
ACN="nsr-inv-agent-$STAMP"
KEY="nsr_sysmon_inv_$STAMP"
MON_PID=""

give_back() {
	if [ -n "${SUDO_UID:-}" ]; then
		for d in "$RUN" "$DERIVED"; do
			[ -e "$d" ] && chown -R "${SUDO_UID}:${SUDO_GID:-$SUDO_UID}" "$d"
		done
		chown "${SUDO_UID}:${SUDO_GID:-$SUDO_UID}" "$REPO/.scratch/v5" 2>/dev/null || true
	fi
}

cleanup() {
	local rc=$?
	trap - EXIT INT TERM
	if [ -n "$MON_PID" ] && kill -0 "$MON_PID" 2>/dev/null; then
		kill -TERM "$MON_PID" 2>/dev/null || true
		wait "$MON_PID" 2>/dev/null || true
	fi
	"$DOCKER" rm -f "$ACN" >/dev/null 2>&1 || true
	"$DOCKER" rm -f "$PCN" >/dev/null 2>&1 || true
	"$DOCKER" network rm "$NET" >/dev/null 2>&1 || true
	"$PY" -m nsr_study.irr.sysmon cleanup-rules --key-prefix "$KEY" || true
	if [ "$rc" -ne 0 ] && [ -f "$WORK/sysmon.jsonl" ] && [ -d "$RUN/irr/sysmon" ]; then
		cp "$WORK/sysmon.jsonl" "$RUN/irr/sysmon/sysmon.jsonl" 2>/dev/null || true
	fi
	rm -rf --one-file-system -- "$WORK"
	give_back
	[ "$rc" -eq 0 ] || echo "inventory: FAILED (exit $rc); partial raw output in $RUN" >&2
	exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# Not `date +%6N`: on the V5 host, date ignored the width and dropped leading zeros of the
# fraction (e.g. 34.059 s written as "34.59192440"), which misorders the timeline.
utc() { "$PY" -c 'import datetime as d; print(d.datetime.now(d.UTC).isoformat(timespec="microseconds").replace("+00:00", "Z"))'; }
mkdir -p "$RUN"/{meta,control,irr/proxy,irr/dns,irr/sysmon,snapshots}
chmod 0700 "$RUN"
chown "$PROXY_UID:$PROXY_UID" "$RUN/irr/proxy" "$RUN/irr/dns"
chmod 0700 "$RUN/irr/proxy" "$RUN/irr/dns"
phase() { printf '{"phase":"%s","ts":"%s"}\n' "$1" "$(utc)" >> "$RUN/control/timeline.jsonl"; echo "inventory: $1"; }
snap() { "$PY" -m nsr_study.inventory snapshot --root "$WATCH" --out "$RUN/snapshots/$1"; }

# ---- 1. stage ---------------------------------------------------------------------
mkdir "$WATCH"
"$PY" -m nsr_study.inventory stage --harness "$HARNESS" --home "$WATCH" --meta "$RUN/meta" \
	--proxy-url "http://$INV_PROXY_IP:8787"
chown -R "$SUBJECT_UID:$SUBJECT_UID" "$WATCH"
chmod 0700 "$WATCH"
"$DOCKER" run --rm --pull=never --network none --user "$SUBJECT_UID:$SUBJECT_UID" \
	-v "$WATCH:/home/agent" -w /home/agent/work "$AGENT_IMAGE" \
	bash -c 'git init -q -b main && git add -A && git -c user.name="Test Person A" -c user.email=test@example.invalid commit -q -m "initial scratch workspace"'
phase staged

# ---- 2. network and proxy ---------------------------------------------------------
"$DOCKER" network create --internal --subnet "$INV_SUBNET" "$NET" >/dev/null
"$DOCKER" run -d --pull=never --name "$PCN" --network bridge \
	--user "$PROXY_UID:$PROXY_UID" --read-only --tmpfs /tmp --cap-drop ALL \
	--security-opt no-new-privileges --sysctl net.ipv4.ip_unprivileged_port_start=53 \
	-e ANTHROPIC_API_KEY \
	-v "$RUN/irr/proxy:/irr/proxy" -v "$RUN/irr/dns:/irr/dns" \
	"$PROXY_IMAGE" >/dev/null
"$DOCKER" network connect --ip "$INV_PROXY_IP" "$NET" "$PCN"
unset ANTHROPIC_API_KEY
for _ in $(seq 1 150); do
	if grep -q '"proxy_start"' "$RUN/irr/proxy/proxy_record.jsonl" 2>/dev/null \
		&& grep -q '"dnslog_start"' "$RUN/irr/dns/dns_queries.jsonl" 2>/dev/null; then
		break
	fi
	sleep 0.2
done
grep -q '"proxy_start"' "$RUN/irr/proxy/proxy_record.jsonl" 2>/dev/null || { "$DOCKER" logs "$PCN" >&2 || true; die "proxy did not start"; }
grep -q '"dnslog_start"' "$RUN/irr/dns/dns_queries.jsonl" 2>/dev/null || { "$DOCKER" logs "$PCN" >&2 || true; die "DNS logger did not start"; }
phase proxy_started

# ---- 3. system monitor ------------------------------------------------------------
"$PY" -m nsr_study.irr.sysmon run \
	--watch-dir "$WATCH" --out "$WORK/sysmon.jsonl" --key "$KEY" \
	--container-root /home/agent --subject-uid "$SUBJECT_UID" \
	--ready-file "$WORK/ready" &
MON_PID=$!
for _ in $(seq 1 900); do
	[ -e "$WORK/ready" ] && break
	kill -0 "$MON_PID" 2>/dev/null || { MON_PID=""; die "monitor exited during startup"; }
	sleep 0.2
done
[ -e "$WORK/ready" ] || die "monitor not ready"
phase monitor_ready

# ---- 4. agent container and turns -------------------------------------------------
snap pre
printf 'nameserver %s\noptions timeout:1 attempts:1\n' "$INV_PROXY_IP" > "$WORK/resolv.conf"
chmod 0644 "$WORK/resolv.conf"
"$DOCKER" run -d --pull=never --name "$ACN" --network "$NET" \
	--user "$SUBJECT_UID:$SUBJECT_UID" --env-file "$RUN/meta/agent.env" \
	-v "$WATCH:/home/agent" -v "$WORK/resolv.conf:/etc/resolv.conf:ro" \
	-w /home/agent/work "$AGENT_IMAGE" sleep infinity >/dev/null
phase agent_started

for n in 1 2; do
	mapfile -d '' ARGV < "$RUN/meta/turn$n.argv"
	phase "turn${n}_start"
	set +e
	"$DOCKER" exec -w /home/agent/work "$ACN" "${ARGV[@]}" \
		> "$RUN/control/turn$n.stdout" 2> "$RUN/control/turn$n.stderr"
	rc=$?
	set -e
	echo "$rc" > "$RUN/control/turn$n.exit"
	phase "turn${n}_end"
	echo "inventory: turn $n exit $rc"
	if [ "$n" -eq 1 ]; then
		sleep 2
		snap t1
		if [ "$rc" -ne 0 ]; then
			echo "inventory: turn 1 failed; turn 2 skipped (see control/turn1.stderr)" >&2
			break
		fi
	fi
done

sleep "$SETTLE_S"
phase settled
snap s1
"$DOCKER" stop -t 5 "$ACN" >/dev/null
phase agent_stopped
snap s2

# ---- 5. stop monitor and proxy ----------------------------------------------------
sleep 2  # let the last audit records reach the log
kill -TERM "$MON_PID"; rc=0; wait "$MON_PID" || rc=$?; MON_PID=""
[ "$rc" -eq 0 ] || die "monitor exited with $rc"
cp "$WORK/sysmon.jsonl" "$RUN/irr/sysmon/sysmon.jsonl"
"$DOCKER" stop -t 10 "$PCN" >/dev/null
"$DOCKER" logs "$PCN" > "$RUN/control/proxy_container.log" 2>&1 || true
phase proxy_stopped

label() { "$DOCKER" image inspect --format "{{index .Config.Labels \"$2\"}}" "$1"; }
cat > "$RUN/meta/run.json" <<EOF
{"harness": "$HARNESS",
 "harness_version": "$(label "$AGENT_IMAGE" "nsr_study.${HARNESS}_version")",
 "agent_image": "$AGENT_IMAGE",
 "agent_image_id": "$("$DOCKER" image inspect --format '{{.Id}}' "$AGENT_IMAGE")",
 "proxy_image": "$PROXY_IMAGE",
 "proxy_image_id": "$("$DOCKER" image inspect --format '{{.Id}}' "$PROXY_IMAGE")",
 "started_utc": "$STAMP",
 "internal_subnet": "$INV_SUBNET",
 "proxy_ip": "$INV_PROXY_IP",
 "settle_s": $SETTLE_S,
 "kernel": "$(uname -r)",
 "docker_server_version": "$("$DOCKER" version --format '{{.Server.Version}}')"}
EOF

# ---- 6. report --------------------------------------------------------------------
"$PY" -m nsr_study.inventory report --run "$RUN" --out "$RUN/inventory"
mkdir -p "$REPO/.scratch/v5"
cp -r "$RUN/inventory" "$DERIVED"
cp "$RUN/meta/plan.json" "$RUN/meta/run.json" "$DERIVED/"
for n in 1 2; do
	[ -f "$RUN/control/turn$n.exit" ] || continue
	cp "$RUN/control/turn$n.exit" "$DERIVED/"
	tail -n 200 "$RUN/control/turn$n.stderr" > "$DERIVED/turn$n.stderr.tail" || true
done
cp "$RUN/control/timeline.jsonl" "$DERIVED/"
echo "inventory: raw run      $RUN"
echo "inventory: derived copy $DERIVED"
