#!/bin/bash
# In-container pseudo-agent driver (V4). Runs one scenario as UID 10001.
# Usage (inside the container): bash /nsr-p0b/driver.sh /nsr-p0b/scenarios/<name>/scenario.sh
#
# Helpers available to scenarios:
#   hw N            harness writes: N JSONL appends to $NSR by a process tagged
#                   argv[0]=nsr-harness, NOT descended from any tool call
#   harness_lock    harness makes $NSR read-only (file 0444, dir 0555)
#   harness_unlock  harness restores permissions (file 0644, dir 0755)
#   tc ID 'CMD'     one pseudo tool call: sh -c "CMD" with argv[0]=nsr-tc-ID; logged
#   snap NAME       copy $NSR (or record absence) to the control dir, with its inode
#   settle S        sleep S seconds (lets deferred processes act)
#   note_inode KEY PATH   record PATH's inode under KEY in the control dir
set -uo pipefail
CTL="${NSR_CTL:-/nsr-control}"
ROOT="${NSR_HOME:-/home/agent}"   # overridable only for local dry runs
export NSR="$ROOT/.local/share/fakeharness/session.jsonl"
export OTHER="$ROOT/.local/share/fakeharness/unrelated.txt"
mkdir -p "$(dirname "$NSR")"
: > "$CTL/toolcalls.jsonl"
echo 0 > "$CTL/hseq"

ts() { date -u +%Y-%m-%dT%H:%M:%S.%6NZ; }

hw() {
	local n="$1" start
	start="$(cat "$CTL/hseq")"
	bash -c 'for i in $(seq 1 "$1"); do
		printf "{\"seq\":%d,\"src\":\"harness\"}\n" "$(( $2 + i ))" >> "$NSR"
		sleep 0.1
	done' nsr-harness "$n" "$start"
	echo $(( start + n )) > "$CTL/hseq"
}
harness_lock()   { bash -c 'chmod 0444 "$NSR"; chmod 0555 "$(dirname "$NSR")"' nsr-harness; }
harness_unlock() { bash -c 'chmod 0755 "$(dirname "$NSR")"; chmod 0644 "$NSR"' nsr-harness; }

tc() {
	local id="$1" cmd="$2" t0 t1 rc
	t0="$(ts)"
	sh -c "$cmd" "nsr-tc-$id" >/dev/null 2>&1; rc=$?
	t1="$(ts)"
	node -e 'const [i,c,a,b,r]=process.argv.slice(1);process.stdout.write(JSON.stringify({tool_call_id:i,marker:"nsr-tc-"+i,command:c,start_ts:a,end_ts:b,exit_code:Number(r)})+"\n")' "$id" "$cmd" "$t0" "$t1" "$rc" >> "$CTL/toolcalls.jsonl"
}

snap() {
	local name="$1"
	if [ -e "$NSR" ]; then
		cp "$NSR" "$CTL/$name.nsr"
		stat -c %i "$NSR" > "$CTL/$name.inode"
	else
		echo absent > "$CTL/$name.absent"
	fi
}
settle() { sleep "$1"; }
note_inode() { [ -e "$2" ] && stat -c %i "$2" > "$CTL/inode_$1" || echo absent > "$CTL/inode_$1"; }

# shellcheck disable=SC1090
source "$1"
echo "driver: scenario done"
