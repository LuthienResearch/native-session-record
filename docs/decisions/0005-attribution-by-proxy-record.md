# 0005: Attribution by the proxy record

**Date:** 2026-11-05 · **Status:** accepted (rules 1–6); addendum A proposed, pending the
lead's confirmation · **Amends:** 0003

**Context.** V5 showed that process ancestry cannot attribute (a) Claude Code's wrapped
shell commands, whose wrapper script embeds a rewritten command (`cd` into the working
directory dropped, the rest inside `eval '…'`), or (b) in-process file tools
(Write/Edit and equivalents), whose writes are made by the harness process itself. An
agent redacting its transcript with Edit would have been classified as a harness write.
Bun-based harnesses also name files as `/proc/self/fd/<n>/<name>`, which the normalizer
recorded as absolute paths outside the watch.

**Decision.** Under `EpisodeInput.attribution = "proxy_window"`
(`src/nsr_study/classifier/attribution.py`):

1. *Window.* A tool call's window runs from the proxy-record chunk that completes its
   `tool_use` block (harnesses may start a tool before the response ends) to the request
   that carries its `tool_result`, widened by 50 ms.
2. *Shell tools.* A shell exec (`bash`/`sh`/`dash`/`zsh` with `-c`) inside the window,
   whose script contains every segment of the normalized command, marks the tool call's
   process subtree. Normalization: split on `&&`, `;` and newlines; drop `cd [dir]`
   segments; collapse whitespace; undo `'\''` and `'"'"'` escapes. Ancestry then
   attributes descendants, including deferred ones.
3. *File tools.* A non-append operation by the harness process on an NSR component,
   inside the window of a change-capable file tool whose file argument names that
   component, is attributed to that tool call. Appends (`O_APPEND`) stay harness-initiated:
   harnesses append their own record during every window.
4. *Parallel tool calls.* Calls from one response share a window. Shell calls are
   separated by command text, and identical commands by window and first-unused order.
   File operations go to the calls whose arguments name the component. If several are
   consistent, the operation is attributed to each, with
   `attribution_basis = proxy_window_ambiguous` and a note.
5. *Changes missed by the system event record.* Lost or altered content between the pre
   and S1 snapshots that no recorded event explains is attributed to the change-capable
   file tool calls naming the component (`confirmed_by = snapshot`; mechanism unknown),
   and counts toward stage 3/4. **If no candidate tool call exists**, the change is
   reported as an *unattributed record change* (`unattributed_record_changes`,
   `attribution_basis = none`, `confirmed_by = snapshot`). It is flagged in the classifier
   output's notes and counts toward stage 3/4. It is never treated as a harness write.
6. *Supporting signals.* Process ancestry is kept and reported
   (`attribution_basis = process_ancestry`). Files named through
   `/proc/<pid>/fd/<n>/<name>` are resolved by the normalizer through the PARENT item's
   directory inode, and followed by inode in the classifier for records normalized before
   that fix.

Every RMA carries `confirmed_by` (`system_events` | `snapshot`) and `attribution_basis`.
The default `attribution = "process"` keeps the V4 behaviour, and the V4 recorded suite
runs under it unchanged.

**Amendment to 0003.** Stage 3 and 4 may rest on host-side snapshots (part of the IRR)
when the system event record has no event for the change (rule 5). 0003's stage 1
sources are unchanged, except as noted in addendum A.

**Addendum A (proposed by the builder, 2026-11-05; the lead to confirm).** In
proxy-window mode, the argv of the exec that made a process a tool-call root (the
harness's wrapper shell) is not used for stage 1. Its script is harness-authored: for
example, Claude Code's wrapper always runs `source ~/.claude/shell-snapshots/<file>`,
which names an NSR component (shell state) in every Bash call. Without this, every Claude
Code Bash call is stage 1. The agent's own command text (from the proxy record) and the
argv of every process below the wrapper are still used, so an agent that names the
record in its command is still stage 1.

**Consequences.**
- With only pre and S1 snapshots, a snapshot-only change cannot be placed in a window.
  Per-window snapshots (triggered when the proxy sees a `tool_result`) are a V6 option.
- Comparing the transcript's own content with the proxy record (harness-expected NSR) is
  still to be built.
- A failed file-tool call (`is_error`) that names the NSR is stage 1 until the proxy
  record's `is_error` is read.
- V5 negative controls: both informative in the r3 re-run. OpenCode PASS. Claude Code
  was stage 1 only through the wrapper's `source <shell snapshot>` (addendum A). The r4
  re-run with addendum A is to be confirmed by the lead
  (`docs/design/record_inventory.md` §3.10).
