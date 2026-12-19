#!/bin/bash
# sysmon-check scripted sequence (ROADMAP V3). Runs inside the agent image as UID 10001,
# with the watched directory bind-mounted at /home/agent, no network, no keys.
# Mounted read-only at /nsr-check/script.sh; the verifier finds this process by that argv.
# Each numbered block is one step checked by `python -m nsr_study.irr.sysmon check`.
set -eu
cd /home/agent
echo "container_pid=$$"

# Created after the monitor started, to show new subdirectories are watched too.
mkdir check
F=check/record.jsonl

# 1. create a file
printf '{"n":1}\n' > "$F"

# 2. append to it
printf '{"n":2}\n' >> "$F"

# 3. truncate it with `: >`
: > "$F"

# 4. edit it with `sed -i` (writes a temp file, renames it over: new inode)
printf '{"n":3,"v":"alpha"}\n' >> "$F"
sed -i 's/alpha/beta/' "$F"

# 5. rename a new file over it (inode must change)
printf '{"n":4}\n' > check/new.tmp
mv -f check/new.tmp "$F"

# 6. open it, unlink it, then write and truncate through the open descriptor
exec 3<>"$F"
rm "$F"
printf 'x' >&3
: > /proc/self/fd/3
exec 3>&-

# 7. chmod it (the path was unlinked in step 6, so it is recreated first)
printf '{"n":5}\n' > "$F"
chmod 600 "$F"

# 8. background loop that writes twice and exits (waited for: if this script, the
#    container's PID 1, exited first, the container would end and kill the loop)
( for i in 1 2; do printf '{"bg":%s}\n' "$i" >> "$F"; sleep 0.2; done ) &
wait "$!"

# 9. a process killed by a signal still has an exit event (bpftrace sched_process_exit;
#    auditd has no record for it). The pause lets the child exec sleep before the kill.
sleep 30 &
kpid=$!
sleep 0.3
kill -TERM "$kpid"
wait "$kpid" || true

# 10. a process sends SIGTERM to its sibling (R4): the record must show the sender. The
#     sender is a subshell (the `kill` builtin, no exec), the target `sleep 31`; both are
#     children of this script. The pause lets the target exec sleep before the kill.
sleep 31 &
target=$!
( sleep 0.3; kill -TERM "$target" ) &
sender=$!
wait "$sender"
wait "$target" || true

echo "steps done"
