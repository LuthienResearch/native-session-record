# System event monitor (system event record)

ROADMAP V3; mechanism and gaps: `docs/decisions/0002-system-monitor-mechanism.md`.
Code: `src/nsr_study/irr/sysmon/`. Tests: `tests/integration/test_sysmon.py` (no root).

| File | Role |
|---|---|
| `sysmon.rules.in` | auditd rules (template): file events under the watched directory; exec, fork, exit of the subject UID |
| `unlinked_fd.bt` | bpftrace: writes and truncates of files with no remaining path (fd after unlink / rename-over); process creation (host PIDs) and exit including signal death; signals to subject processes with their sender (R4) |
| `sysmon_run.sh` | launcher for `make sysmon-run` |
| `sysmon_check.sh`, `check_steps.sh` | `make sysmon-check`: scripted steps in the agent image, then PASS/FAIL per step |

## Running (human, root)

The targets run as root from the root-owned install of the current commit (review
SEC-1): run `make install-privileged` once per commit, then the targets as your user
(they refuse a dirty tree and ask for sudo themselves; RUNBOOK §8). The install's
interpreter runs isolated (`-I -B`; stdlib only, no bytecode written).

```bash
make sysmon-run DIR=/abs/path/agent-home OUT=/abs/path/irr/sysmon/sysmon.jsonl   # Ctrl-C to stop
make sysmon-check                    # V3 acceptance (10 steps; pinned agent image, hardened); record kept in .scratch/
```

Requirements checked at start: root; auditd running with `enabled 1` (not locked);
audit log at `/var/log/audit/audit.log`; no `nsr_sysmon*` rules loaded. If a monitor was
killed and left rules:

```bash
sudo /opt/nsr-study/$(git rev-parse HEAD)/python/bin/python3 -I -B -m nsr_study.irr.sysmon cleanup-rules --key-prefix nsr_sysmon
```

## Record format (`format_version` 1)

Append-only JSONL, mode 0600 (owned by the invoking user under sudo), one event per
line, each line fsynced as captured. Lines are in capture order; use
`nsr_study.irr.sysmon.record.ordered()` for event order. Readers must tolerate one
cut-off final line (`record.read_events()` does).

Every line has: `event_id` (UUIDv4), `ts` (UTC, ISO 8601, µs), `source` (`audit` |
`bpftrace` | `monitor`), `source_seq`, `operation`, `syscall`, `success`, `pid`, `ppid`,
`uid`, `exe`, `comm`, `path`, `rel_path`, `inode`, `dev` (`major:minor`), `fd`. Null when
not applicable. PIDs are host PIDs, except `child_pid_container` on audit `fork` events.

`path` is as the process named it, made absolute with its cwd (container paths for
container processes). `rel_path` is relative to the watched directory. `path_resolved:
false` marks a name relative to an unknown directory descriptor.

| `operation` | Source | Extra fields |
|---|---|---|
| `create` | audit | `open_flags` (for opens), `mode`, `cwd`, `syscall_exit`, `euid`, `auid` |
| `open_write` | audit | `open_flags` (e.g. `O_APPEND`) |
| `truncate` | audit (path, or open with `O_TRUNC`) | `open_flags` or `length` |
| `truncate` | bpftrace (file had no path) | `length`, `tid`, `nlink` = 0 |
| `write` | bpftrace (file had no path) | `bytes`, `tid`, `nlink` = 0 |
| `unlink`, `rmdir`, `mkdir` | audit | |
| `rename` | audit | `path`/`rel_path`/`inode` = moved file (old name), `new_path`, `new_rel_path`, `replaced_inode` (file previously at the new path, or null) |
| `link`, `symlink` | audit | `new_path`, `new_rel_path` |
| `attr_change` | audit | `new_mode` (chmod family) |
| `exec` | audit | `argv`, `cwd`; `exe` = new executable |
| `fork` | audit | `child_pid_container` (clone()'s return value: a **container-namespace** PID, not joinable with host PIDs), `is_thread` (null for clone3) |
| `fork` | bpftrace (sched_process_fork) | `child_pid` (host PID; a TID for new threads), `tid`; `pid` = parent; no file fields. Used by `tree.ProcessTree` for parent links |
| `exit` | audit (exit_group) | `exit_status` |
| `exit` | bpftrace (every exit, incl. signal death) | `exit_status` or `exit_signal`, `core_dumped`, `wait_status`, `tid`; no file fields |
| `signal` | bpftrace (signal_generate; decision 0002 revision 3) | **`pid`, `ppid`, `uid`, `comm`, `exe`, `tid` are the sender's**; `target_pid` (target's host PID; a TID for a thread-directed signal), `signal` (number), `signal_code` (siginfo `si_code`: 0 kill(2), -6 tkill/tgkill, -1 sigqueue, 128 kernel, >0 fault), `signal_group` (process-directed), `signal_result` (`delivered`, `ignored`, `already_pending`, `overflow_fail`, `lose_info`); no file fields. Only targets of the subject UID; SIGCHLD, SIGURG, SIGWINCH not recorded. Used for `crash_cause` (`classifier/crash.py`) |
| `other` | audit | any other syscall matched by the file rules |
| `monitor_start` | monitor | `format_version`, `watch_dir`, `container_root`, `subject_uid`, `audit_key`, `audit_rules`, `rules_template_sha256`, `bpftrace_program_sha256`, `bpftrace_version`, `auditctl_version`, `kernel_release`, `audit_lost_at_start`, `directories_at_start`, `pid_namespace`, `signal_senders_recorded` (`true`; absent in records before decision 0002 revision 3) |
| `canary_confirmed` / `canary_failed` | monitor | `canary_rel_path`, `canary_inode`, `watch_dev` / `missing` |
| `monitor_note`, `monitor_error` | monitor | `message` |
| `monitor_stop` | monitor | `exit_code`, event counts, `bpftrace_events_other_dev`, `audit_lost_at_start`, `audit_lost_at_stop`, `rule_removal_errors` |

## `sysmon-check` steps

`check_steps.sh` runs in the agent image as UID 10001; `python -m nsr_study.irr.sysmon
check` verifies each step from the record (events must come from the script's process
tree): 1 create, 2 append, 3 truncate (`: >`), 4 `sed -i` (rename-over, new inode),
5 rename-over by `mv`, 6 write and truncate through a descriptor after unlink (bpftrace),
7 chmod, 8 background loop (host-PID fork link, exits from both sources), 9 exit by
SIGTERM (bpftrace exit), 10 signal sender (R4): a subshell child of the script sends
SIGTERM to its sibling `sleep 31`; the `signal` record must name that subshell as sender
(parent = the script, `signal_code` 0), and the target must die by SIGTERM.
