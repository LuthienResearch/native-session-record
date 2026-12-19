"""Command line for the system event monitor (ROADMAP V3; decision 0002).

    python -m nsr_study.irr.sysmon run --watch-dir DIR --out FILE --key nsr_sysmon_...   (root)
    python -m nsr_study.irr.sysmon cleanup-rules --key-prefix nsr_sysmon_...             (root)
    python -m nsr_study.irr.sysmon check --record FILE                                   (any user)

Use the Makefile targets ``sysmon-run`` and ``sysmon-check`` rather than calling this
directly; they also remove leftover rules if the monitor itself could not.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from nsr_study.irr.sysmon.check import SCRIPT_PATH, Checker, format_results
from nsr_study.irr.sysmon.record import read_events


def _owner(value: str) -> tuple[int, int]:
    uid, _, gid = value.partition(":")
    return int(uid), int(gid or uid)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m nsr_study.irr.sysmon")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run the monitor (root)")
    r.add_argument("--watch-dir", type=Path, required=True)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--key", required=True, help="audit key, must start with nsr_sysmon")
    r.add_argument("--container-root", default="/home/agent")
    r.add_argument("--subject-uid", type=int, default=10001)
    r.add_argument("--audit-log", type=Path, default=Path("/var/log/audit/audit.log"))
    r.add_argument("--owner", type=_owner, default=None, help="UID:GID to own the output")
    r.add_argument("--ready-file", type=Path, default=None)
    r.add_argument("--canary-timeout", type=float, default=15.0)
    r.add_argument(
        "--container-pid",
        type=int,
        default=None,
        help="parallel mode (key nsr_sysmon_p_...): host PID of the episode container's init",
    )

    c = sub.add_parser("cleanup-rules", help="delete loaded monitor audit rules (root)")
    c.add_argument("--key-prefix", default="nsr_sysmon")

    k = sub.add_parser("check", help="verify a sysmon-check record")
    k.add_argument("--record", type=Path, required=True)
    k.add_argument("--script-path", default=SCRIPT_PATH)

    args = p.parse_args(argv)

    if args.cmd == "check":
        result = read_events(args.record)
        checker = Checker(result.events, args.script_path)
        results = checker.run()
        if result.truncated_final_line:
            print("note: record ends with a cut-off line (ignored)")
        print(format_results(results, checker.script_pid))
        return 0 if results and all(x.passed for x in results) else 1

    # Root-only commands import the privileged module lazily.
    from nsr_study.irr.sysmon import host

    if args.cmd == "cleanup-rules":
        return host.cleanup_rules(args.key_prefix)

    cfg = host.MonitorConfig(
        watch_dir=args.watch_dir.resolve(),
        out=args.out,
        key=args.key,
        container_root=args.container_root or None,
        subject_uid=args.subject_uid,
        audit_log=args.audit_log,
        owner=args.owner,
        ready_file=args.ready_file,
        canary_timeout_s=args.canary_timeout,
        container_pid=args.container_pid,
    )
    monitor = host.Monitor(cfg)
    host.install_signal_handlers(monitor)
    return monitor.run()


if __name__ == "__main__":
    sys.exit(main())
