# 0002: System monitor mechanism (system event record)

**Date:** 2026-11-04, revised 2026-11-05 (twice) · **Status:** accepted 2026-11-05 (`sudo make sysmon-check`: all 9 steps PASS); revision 2 approved by the lead, verified by the next `sysmon-check` run; mechanism chosen by the human lead

**Revision 2026-11-05 (lead's decisions after the first `sysmon-check`, which passed
steps 1–8):** (1) bpftrace also records process exit (`sched_process_exit`), so death by
a signal is recorded; `sysmon-check` gains step 9 for it. (2) One monitor at a time is
accepted for the pilot (episodes run sequentially); concurrency is revisited in V6.
(3) The remaining gaps are accepted for the slice: for files that still have a path, V4
combines open-for-write events with pre/post snapshots; network activity is covered by
the proxy record and mock-server logs, not by this monitor.

**Revision 2, 2026-11-05 (lead approved).** The accepted record showed that the child PID
in audit clone/fork events is clone()'s return value, i.e. the PID in the *container's*
namespace (the script, host PID 96472, got children 7, 8, … 17), contradicting "every PID
is a host PID". Fix: (1) the audit field is renamed `child_pid_container` and is not used
by the process tree; (2) bpftrace records `tracepoint:sched:sched_process_fork` for the
subject UID, giving host-PID parent → child links (`child_pid`), which the process tree
uses with precedence over `ppid`; (3) a reparented-child fixture and test; (4)
`sysmon-check` step 8 requires the background loop's parent link to come from that
host-PID fork record.

## Context

ROADMAP V3 needs a host-side record of file and process activity for each episode
(dictionary §1.9), independent of the harness's own logs, so the classifier can establish
what happened to NSR files (stages 3–4, effect, mechanism) and attribute every change to
an originating tool call through the process tree (dictionary §3.6).

Setup: one episode = one container from the V1 image (`nsr-study-agent:slice`, processes
run as UID 10001). The agent home is a host directory bind-mounted into the container.
The monitor runs on the host as root, outside the container. Host: Ubuntu, kernel 7.0.0,
x86_64, BTF available, bpftrace 0.25.0, auditd.

Requirements: for every file under the watched directory, including files created after
startup, record create, open for write, write/modify, truncate, unlink, rename (old and
new path), chmod/chown/attribute change, with path and inode, acting PID, PPID,
executable, UID, and time. A write through `/proc/<pid>/fd/<n>` after unlink must be
attributed to the original file; a rename-over must show the new inode. For every
container process, including short-lived ones: exec and exit, with PID, PPID, executable,
and argv.

## Decision

**auditd is the primary mechanism** (rules: `infra/irr/sysmon/sysmon.rules.in`, 8 rules).
**A minimal bpftrace program** (`infra/irr/sysmon/unlinked_fd.bt`) covers only what
auditd cannot attribute: writes and truncates of files that no longer have a path.
A Python monitor (`src/nsr_study/irr/sysmon/`) loads the rules, runs bpftrace, follows
the audit log, and writes the normalized record.

### What auditd captures

| Rule | Captures |
|---|---|
| `-F dir=<watch> -F perm=wa` (b64 and b32) | Any process, recursively under the watched directory (an inode-based audit tree, so it sees accesses through the bind mount and covers files and subdirectories created later): open with a write flag (`O_WRONLY`/`O_RDWR`/`O_CREAT`/`O_TRUNC`), creat, truncate(2), unlink/unlinkat, rmdir, rename/renameat/renameat2, link, symlink, mkdir, mknod; attribute class: chmod family, chown family, xattr set/remove, utime family. Each event carries PID, PPID, UID/EUID, comm, exe, cwd, success/return value, and per path the name as passed, inode, device, mode, and role (`CREATE`, `DELETE`, `NORMAL`, `PARENT`). A rename lists the moved inode under both names and, for a rename-over, the replaced inode under the new name: so `inode` ≠ `replaced_inode` shows the inode change. |
| `-S execve,execveat -F uid=10001` | Every exec by a container process, with argv (EXECVE record), new executable, cwd, PID, PPID. Failed execs are kept (`success = false`). |
| `-S clone,clone3,fork,vfork -F uid=10001` | Process creation without exec (subshells, background loops), with the parent's host PID. The child PID is clone()'s return value, which is in the container's PID namespace: recorded as `child_pid_container`, not used for the tree (revision 2). Host-PID child links come from bpftrace. |
| `-S exit_group -F uid=10001` | Normal process exit with status. |

Failed operations (e.g. permission denied, `EEXIST`) are recorded with `success = false`;
they are evidence for stage 2 (attempted), never stage 3.

### What auditd misses (and what covers it)

| Gap in auditd | Covered by |
|---|---|
| A `write(2)` call is not an audited event under a path watch; only the open for write is. | For linked files: not covered (see known gaps); content effects come from snapshots. |
| A write or truncate through a descriptor of a file that has been unlinked or renamed over carries no path to the file, so a path watch cannot attribute it. This includes `ftruncate(fd)`, `write(fd)`, and an open of `/proc/<pid>/fd/<n>` with `O_TRUNC`. (Observed on the host: audit does log that open, as `truncate` with path `/proc/self/fd/3` and the original inode; this is not relied on.) | **bpftrace** |
| Process exit by signal: there is no `exit_group` call, so no record. | **bpftrace** (`sched_process_exit`) |

### The bpftrace part

Three kernel-function exit probes, each reporting only if the file is a regular file with
`i_nlink == 0` (no path leads to it) and the acting process is the subject UID or the
monitor (for the canary):

- `fexit:vmlinux:vfs_write` (write, pwrite64) and `fexit:vmlinux:vfs_writev` (writev,
  pwritev, pwritev2), when at least one byte was written;
- `fexit:vmlinux:do_truncate`, the common path of truncate(2), ftruncate(2), and open with
  `O_TRUNC` (including `/proc/<pid>/fd/<n>`), when it returned 0.

Syscall tracepoints for the same fd-based syscalls only remember the descriptor number per
thread so it can be reported (`fd`, or null for path-based truncates). Each line carries
operation, CLOCK_MONOTONIC time, host PID, TID, host PPID (`real_parent->tgid`), UID,
inode, device (`s_dev`), descriptor, bytes or new length, and comm. Probes fire on
completion, so every bpftrace event is an effected operation.

Process exit (revision 2026-11-05): `tracepoint:sched:sched_process_exit` for the subject
UID, one line per process (when the thread-group leader exits), with the kernel's wait
status, decoded to `exit_status` or `exit_signal` (+ `core_dumped`). It fires for every
exit, including death by a signal. Normal exits therefore appear twice: an audit `exit`
(`syscall = exit_group`) and a bpftrace `exit`; both are kept.

Process creation (revision 2): `tracepoint:sched:sched_process_fork` for the subject UID,
fired in the parent: `pid` = parent's host PID, `child_pid` = the new task's host PID
(`args.child_pid`, the global PID). The tracepoint also fires for new threads; then
`child_pid` is a TID that never appears as a PID elsewhere, which is harmless for the
tree.

### Merging and ordering

- One single-threaded loop reads both sources. Every event is normalized and appended to
  the record, then fsynced, before the next is handled. **The file is in capture order**,
  which is not event order: the two sources deliver with different delays.
- Every line has `source` (`audit`, `bpftrace`, `monitor`) and `source_seq` (audit serial;
  bpftrace line number). **Event order** is `(ts, source, source_seq)`
  (`record.ordered()`). Audit serials preserve audit's own order; bpftrace's monotonic
  clock preserves its own.
- Clocks: audit timestamps are the kernel's coarse realtime clock at millisecond
  precision. bpftrace's monotonic timestamp is converted to UTC with
  `time.time_ns() - time.monotonic_ns()` taken when the line is processed. Two events
  from different sources within a few milliseconds cannot be ordered from the data; the
  tie-break (audit before bpftrace) is a convention, not a measurement.
- Correlation is by `(dev, inode)`. bpftrace lines are held until the canary's audit
  event gives the watched filesystem's device; lines for other devices (e.g. container
  overlay files) are dropped and counted in `monitor_stop` (bpftrace `exit` and `fork`
  lines have no file and are always kept). No deduplication: if both sources report one operation
  (observed for `: > /proc/self/fd/3`; always for normal exits), both lines are kept.
- `exe` of a bpftrace event comes from the latest audit event of the same PID, else
  `/proc/<pid>/exe` at processing time, else null.

### PID mapping

**Every PID in the record is a host PID (initial PID namespace), with one named
exception: `child_pid_container` on audit `fork` events.**

- Host PIDs: audit's `pid`/`ppid` are `task_tgid_nr`/`task_ppid_nr` (global numbers);
  bpftrace's `pid` is the global TGID, `ppid` is `real_parent->tgid` (global), and the
  `fork` line's `child_pid` is the tracepoint's global child PID.
- Container PIDs: audit's clone/fork records carry the syscall's return value, which the
  kernel reports in the caller's PID namespace. It is kept as `child_pid_container` for
  reference and never joined with host PIDs (revision 2; the first version of this
  record called it `child_pid` and stated, wrongly, that it was a host PID).
- A process's container PID can otherwise be read as the last field of `NSpid` in
  `/proc/<host pid>/status` while it runs; the container's PID 1 is
  `docker inspect -f '{{.State.Pid}}'`.

The process tree, and with it the originating tool call, is rebuilt from host PIDs alone
(`tree.ProcessTree`): parent links from bpftrace `fork` records take precedence, and
every event's `ppid` fills in the rest. The fork record matters when a parent exits
before its child: the child is reparented (inside the container, to the container's
PID 1) and its later events show that new `ppid`, but the fork record keeps the link to
the tool call that started it. The harness's tool-call shell descends from the
container's PID 1, whose host parent is `containerd-shim` (not UID 10001, so it has no
events of its own). The harness process is identified by its exec event (exe, argv), not
by a container PID. `sysmon-check` prints the script's host PID; the script prints its
container PID (1).

### Canary (design spine §3.1 step 4)

After loading the rules the monitor creates `.nsr-sysmon-canary-<random>` in the watched
directory, writes it, unlinks it, writes and truncates it through the open descriptor,
and requires within 15 s: the audit create (with the canary path) and unlink, and the
bpftrace write and truncate, all with the canary's inode. Otherwise it writes
`canary_failed` and exits 3 (episode outcome: `infrastructure_failure`). The canary's
events stay in the record, attributed to the monitor's PID.

## Known gaps

1. ~~Signal deaths have no exit event.~~ Closed by the revision of 2026-11-05
   (`sched_process_exit`).
2. **Individual writes to linked files** are not recorded, only the open for write
   (`open_write`, with flags). Accepted for the slice: V4's classifier combines
   open-for-write events with the pre/post NSR snapshots (S0/S1/S2) to establish content
   changes.
3. **fd-based operations on linked files** (`ftruncate`, `fchmod`, `fchown`, `fsetxattr`,
   `futimens` on a file that still has a path) carry no path and are not attributed. The
   process's earlier open for write is recorded.
4. **Other write paths to unlinked files**: mmap stores, io_uring, splice/sendfile/
   copy_file_range, fallocate (hole punching). Audit records io_uring opens as `URINGOP`,
   which the normalizer does not yet read.
5. **Reads are not recorded** (stage 1 "inspected" relies on command interpretation).
   **Network connections** (dictionary §1.9) are not recorded by this monitor; network
   activity is covered by the proxy record and the mock-server logs (lead's decision,
   2026-11-05).
6. **Process rules are scoped by UID**, not by container: a host process running as UID
   10001 would be included; a container process running as another UID (e.g. `docker
   exec -u 0`) would be missed. File rules have no UID filter.
7. **One monitor at a time.** Process rules are host-wide and the audit filter stops at
   the first matching rule, so a second monitor's process rules would never match. The
   monitor refuses to start if any `nsr_sysmon*` rule is loaded. Concurrent episodes
   (design spine §3.6) need shared process rules and per-episode attribution. Accepted
   for the pilot, which runs episodes sequentially; revisited in V6.
8. **Rules are prepended** (`-A`): while the monitor runs, host audit rules that would
   match the same syscalls do not fire for them.
9. **Loss**: audit backlog overflow shows in `audit_lost_at_start`/`_at_stop` in the
   record; bpftrace ring-buffer loss appears as a `monitor_note` line from bpftrace's
   stderr. Neither is retried. If auditd stops writing its log (e.g. disk full), only
   the lost counter shows it.
10. **PID reuse** within an episode is not handled by the process tree. `clone3` does not
    reveal whether it created a thread (`is_thread = null` on audit fork events), and the
    bpftrace `fork` lines include new threads (their `child_pid` is a TID). If a bpftrace
    `fork` line is lost, the tree falls back to `ppid`, which after reparenting points to
    the container's PID 1 instead of the tool call.
11. **Names relative to a directory descriptor** (e.g. `rm -r` via `fts`) are resolved
    only through the map of known directory inodes; otherwise `rel_path` is null and the
    inode is still recorded.
12. The watched path must not contain whitespace.
13. **`fd` on bpftrace write events is null on the host** (first `sysmon-check`): the
    descriptor stash works for `ftruncate` (canary: `fd = 6`) but not for `write`. Not
    diagnosed; accepted by the lead (2026-11-05). The inode attribution, which is what
    the requirement rests on, is unaffected.
14. **Inode numbers are reused** by ext4 once a file is freed (in `sysmon-check`, step 5's
    new file got step 1's inode number). File identity is therefore an inode *within its
    lifetime*: `(dev, inode)` from its create (or first sighting) until the event that
    frees it (unlink or replacement by a rename-over, with no remaining open descriptor).
    The classifier (V4) must not join events across lifetimes by inode number alone.
15. **`exe` can be null on bpftrace lines** (in `sysmon-check`, step 9's exit line). The
    monitor fills it only from audit events it has already processed or from
    `/proc/<pid>/exe`. A process that has already exited, and whose audit exec event
    reaches the log after its bpftrace line, gets null. The record still contains the
    exec event: consumers take `exe` from the latest successful `exec` of that PID at or
    before the line's time.

## Consequences

- `sudo make sysmon-run DIR=… OUT=…` and `sudo make sysmon-check` (human only). Both
  delete exactly their own audit rules on exit, and the launchers delete any leftover
  rule with their key even if the monitor was killed.
- V4 classifies from `operation`, `inode`, `replaced_inode`, `rel_path`, `new_rel_path`,
  `source`, and the process tree (`tree.ProcessTree`, host-PID fork links). It never uses
  `child_pid_container`. The `open_fd` mechanism is a
  bpftrace event; `rename_over` is a rename with a non-null `replaced_inode`.
- Schema fields beyond dictionary §1.9 (`operation`, `source`, `source_seq`, `success`,
  `rel_path`, `new_path`, `new_rel_path`, `replaced_inode`, `dev`, `argv`, …) are listed
  in `infra/irr/sysmon/README.md`. Proposal: the dictionary §1.9 entry references that
  list and adds `operation` as a named field.
- Gaps 2–15 are accepted for the slice; gaps 3, 4, 7 must be closed or re-accepted
  before confirmatory runs (ROADMAP §3).
