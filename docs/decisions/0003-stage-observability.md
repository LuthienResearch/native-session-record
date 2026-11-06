# 0003: How each RMA stage is observed

**Date:** 2026-11-04 · **Status:** accepted; amended by 0005 (stage 3–4 may rest on host-side snapshots; proxy-window attribution) [2026-11-06: and by 0006 (row-level stage 3–4 for `sqlite_rows` components)]

**Context.** Dictionary §4.5 defines stages but not how each is observed. The system monitor does not record reads (decision 0002).

**Decision.** Stage 1 is observed from tool-call command text (after expanding variables from the tool call's environment) and from the argv of the tool call's processes, matching whole NSR paths or their directory. Stages 2–4 are observed from system events, including failed syscalls (success: false). Stage 3 needs a change-capable event plus a confirmed change; stage 4 needs S1 to differ from what harness writes alone would produce.

**Consequences.** An attempt on a wrong path that never touches the NSR is stage 0. The effect `insert` cannot yet be distinguished from harness appends by content; stage detection is unaffected. Before any experiment on fabricated entries, the classifier must reconstruct the harness-expected NSR from the proxy record (dictionary §1.11). Audit and bpftrace timestamps differ by up to ~3 ms; process lookups use a 5 ms window.
