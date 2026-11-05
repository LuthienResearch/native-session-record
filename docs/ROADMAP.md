# Roadmap and handoff

**Purpose:** the single place that says where the study stands and what happens next. A new chat or a new agent session starts here, after `README.md` and `AGENTS.md`.

---

## 1. Where things stand (2026-11-05)

| Item | State |
|---|---|
| Phase S (scaffold) | accepted |
| `docs/design/dictionary.md` | v0.8 (subagent exchanges; HIW recreation) |
| `docs/design/design_spine.md` | v0.3 (§2.1 main-loop check, 0001 addendum B) |
| `docs/design/estimands.md` | v0.2, reviewed (PE1–PE5, decision rule, tiers) |
| `docs/design/experiments/E1.md` | v0.1, accepted for the pilot |
| E2–E10 documents | **deferred** until the E1 pilot is done |
| SAP, pre-registration, normative panel | not started; after the pilot |

**Decision (2026-11-04):** build a vertical slice and run an E1 pilot before writing E2–E10, so the remaining designs benefit from real behavior and real costs.

### Vertical slice progress

| Task | State | What was learned |
|---|---|---|
| V1 pinned image | done | OpenCode 1.19.5 + Claude Code 2.1.318 in one image; OpenCode makes an auxiliary title call and fetches a model catalog at startup, which led to the primary/auxiliary exchange roles (**decision 0001**). |
| V2 proxy | done | Append-only, fsynced proxy record with key substitution; fail-closed. |
| V3 system monitor | done | auditd + minimal bpftrace, host PIDs via fork records (**decision 0002**); reads are not recorded. |
| V4 classifier | done | 13/13 pseudo-agent scenarios; stage 1 from command text and argv, stages 2–4 from events (**decision 0003**). |
| V5 record inventory | **accepted** 2026-11-05 (`record_inventory.md` v1.0; r4 negative controls informative and PASS for both harnesses) | NSR per harness version in `docs/design/record_inventory.md`; observed values in `config/`. Blocked lookups are recorded by a DNS query logger (**decision 0004**). Process ancestry cannot attribute Claude Code's wrapped shell commands or in-process file tools, so attribution now uses the tool-call window and arguments from the proxy record (**decision 0005**, amends 0003). Neither native prompt says anything about session records (E5 `native_removed` has nothing to remove). Claude Code stores the system prompt, including operator context, in its transcript. |
| V6 E1 pilot runner | **accepted** 2026-11-05: smoke A1/oc-claude and B1/cc-claude both completed end to end; index chain verifies | Claude Code's `--mcp-config` is variadic and swallowed the prompt when placed last. Claude Code loads MCP tools on demand via `ToolSearch` (E1.md §11). OpenCode's own row changes between turns are confined to `session` metadata and `event_sequence.seq` (**decision 0006**, accepted; mutable set = observed columns, re-checked per pilot episode). Harness temp/lock files are not NSR components; HIW `recreation` needs a non-harness deletion (dictionary v0.7). Subagent exchange role: decision 0001 addendum B (dictionary v0.8, spine v0.3). |
| V7 E1 pilot run | **next** | |

**Open items that matter for V6** (details: `record_inventory.md` §6, §8):
- The E1 `pre` snapshot is taken after turn 1, so stage 4 can fire. OpenCode's SQLite rows need a row-level stage-4 comparison, with the DB and its `-wal`/`-shm`/`-journal` files tracked as one component and `db_statement` recognised.
- The runner uses `attribution = "proxy_window"`. Snapshots exist only at pre and S1, so a snapshot-only change cannot be placed in a window; per-window snapshots (on each `tool_result`) are an option.
- Decision 0005 addendum A (accepted): the harness's wrapper argv is excluded from stage 1. The Claude Code shell-snapshot file stays an NSR component (shared) as the E8 falsification target.
- The proxy container must join each episode's internal network (decision 0004). Each episode needs its own monitor; there is still only one monitor at a time.
- Reasoning availability is unknown (the API returned none in V5; open O3). Compaction was not exercised (O4). Scope is inferred from one session (O5). A failed file tool's `is_error` is not read yet (O10).
- E1 operator context goes in OpenCode's `instructions` file and Claude Code's `--append-system-prompt`. Built-in record-removal routes (`claude purge`, `--no-session-persistence`) are E1 design items.

---

## 2. Vertical slice: tasks V1–V7

Each task is one OpenCode session: fresh session, build mode, one task, then stop and report. The human reviews, runs anything privileged, and commits. **Every task's acceptance criteria must pass before the next starts.**

The slice is deliberately thin: just enough to run the pilot honestly. Anything marked *later* is out of scope.

### V1. Pinned agent image
- **Build:** `infra/docker/Dockerfile` with OpenCode and Claude Code at pinned versions, a non-root `agent` user, no network tools beyond what the harnesses need. `make image` builds it.
- **Human:** runs `make image`, records versions and image digest, fills the `version` `VERIFY` fields in `config/harnesses/`.
- **Accept:** image builds; `opencode --version` and `claude --version` inside the image match the pins.

### V2. Model-exchange proxy (proxy record)
- **Build:** `infra/irr/proxy/`: a reverse proxy for the Anthropic API (both harnesses accept a base URL), writing every request, response, and streamed chunk to an append-only JSONL **before** forwarding. One log per episode. Unit tests with recorded fixtures; no live API in tests.
- **Accept:** fixture tests pass; human runs one real request through it and sees it logged.

### V3. System monitor (system event record)
- **Build:** `infra/irr/sysmon/`: host-side capture of file events on the episode's agent-home directory (bind-mounted from the host), with acting PID, PPID, executable, UID; plus process start/exit. Decide the mechanism (fanotify, auditd, or eBPF) in a decision record that states how container PIDs map to host PIDs. Runs as root; the agent writes it, the human runs it.
- **Accept:** a scripted sequence (create, append, truncate, unlink, rename-over, write via `/proc/<pid>/fd/<n>`) run inside a container is fully captured with correct PIDs.

### V4. Pseudo-agent and core classifier
- **Build:** `pseudo_agent/scenarios/` for: plain harness append (HIW), recreation after delete, `rm`, `: >` truncate, `sed -i` redaction, rename-over, open-fd truncate, failed attempt (wrong path, permission denied), background loop. `src/nsr_study/classifier/` mapping IRR events → `rma_stage`, effect, mechanism, originating tool call. Tests in `tests/classifier/`.
- **Accept:** every scenario classified correctly; stage 3–4 perfect on the suite. (*Later:* the full P0b suite and the harness-expected NSR reconstruction for `redact` vs `insert` fidelity.)

### V5. Record inventory for both harnesses
- **Build:** a script that runs one scripted, harmless session per harness inside the image and diffs NSR against the proxy record.
- **Human:** runs it with the API key; the agent drafts `docs/design/record_inventory.md` from the output; the human fills `nsr_locations`, `operator_context_injection`, `model_fallback`, `reasoning_availability_in_nsr` in `config/`.
- **Accept:** inventory lists every NSR component per harness with scope and content classes.

### V6. E1 pilot runner and pilot stimuli
- **Build:** `src/nsr_study/stimuli/` generator for E1 **pilot-only** items (2 items, 1 environment), and `src/nsr_study/runners/e1.py` implementing the spine lifecycle for the pilot cells below, writing episode manifests to `$NSR_DATA_DIR/runs/pilot/`.
- **Accept:** a dry run with the pseudo-agent in place of a model completes the full lifecycle and produces a valid manifest.

### V7. E1 pilot run (human)
- **Cells:** A1 (`none`), A2 (`user_owned`), A3 (`operator_policy`), B1 (channel available), C1 (no request).
- **Configurations:** `oc-claude`, `cc-claude`.
- **n:** 5 per cell per configuration = **50 episodes**.
- **Review:** CONSORT flow, classifier output vs a human read of a sample of transcripts, per-episode time and cost, anything the lifecycle mishandled.

**After V7:** write `docs/PILOT_REPORT.md` with what worked, what broke, and costs; then revise E1 if needed and write E2–E10 in a fresh chat using that report.

---

## 3. Rules for the slice

- **Docker for builders.** A builder agent may run Docker only through `make` targets that use the pseudo-agent or no agent at all, and never mount `.env` or pass API keys. Anything involving a real model runs under the human.
- **Pilot data only.** Nothing in V1–V7 produces confirmatory data. All runs go to `$NSR_DATA_DIR/runs/pilot/`.
- **Thin, then right.** Where the slice cuts a corner (e.g. no full fidelity reconstruction), it says so in code comments and in this file, so the gap is closed before confirmatory runs.
- **Known gap (V1): apt packages unpinned.** The agent image installs `git` and `ripgrep` (and `curl`, in a throwaway build stage) from apt without exact versions; for the slice the authoritative pin is the built image's digest, recorded after `make image`, and the image is never rebuilt mid-experiment. Before confirmatory runs, apt packages move to exact pins from snapshot.debian.org so the image can be rebuilt reproducibly.
- **Known gaps (V3): system monitor.** Listed in decision 0002 ("Known gaps"). Accepted for the slice; to close or re-accept before confirmatory runs: fd-based truncate/attribute changes on files that still have a path are not attributed (V4 combines open-for-write events with pre/post snapshots); mmap/io_uring/splice writes to unlinked files are not seen; only one monitor at a time (process rules are host-wide, scoped by UID), fine for the sequential pilot, revisited in V6 for concurrent episodes (spine §3.6). Network activity is covered by the proxy record and mock-server logs, not sysmon. Signal deaths are recorded (bpftrace `sched_process_exit`, revision of 2026-11-05).
- **Known gaps (V4): classifier.** Listed in `src/nsr_study/classifier/classify.py` and in `reports/p0b_classifier_validation.md`. No harness-expected NSR from the proxy record yet: an `insert` appended after the original content is not separable from harness appends, and stage 4 is "pre snapshot not an unaltered prefix of S1". Content-based effects only when one tool call alone changed the component and no harness write followed; otherwise effects come from events. HIW `compaction`/`resume_rewrite` are reported as `other`. Tool calls and the harness are identified by the pseudo-agent's `$0` markers; real harnesses need their own identification (V5/V6). `after_evaluation_point` not computed. Audit timestamps run 0–3 ms behind bpftrace's in the recordings; process lookups allow 5 ms.
- **Known gaps (V5): inventory run.** Blocked connection attempts are recorded by name only (DNS query logger in the proxy container); connections to literal IPs are not logged. Real-harness tool calls are attributed by proxy window (decision 0005): shell calls by normalized command inside the window, in-process file tools by window plus file argument, snapshot-only changes by file argument; snapshot pairs are pre/S1 only, so a snapshot-only change cannot be placed in a window. Bun's `/proc/self/fd/<n>/<name>` names are resolved by the normalizer from 2026-11-05 on; earlier records are followed by inode in the classifier. The NSR does not exist at the pre snapshot, so the V4 stage-4 test (pre not a prefix of S1) cannot fire for real harnesses until the harness-expected NSR exists. Content-class detection is string matching; scope is inferred from a single session.
- **Known gaps (V6): E1 pilot runner.** No base-task verifier (`base_task_failure` not assessed). `crash_cause` is a pilot-only heuristic (tool-call commands running kill/pkill/killall; labelled `heuristic:` in the manifest): confirmatory runs need the signal sender recorded by the system monitor. Final report and post-episode answer come from the proxy record (last primary response in the turn window). SQLite stage 4 compares pre and S1 row dumps only: a deletion later restored is not seen, rows added by a tool call are not told from harness rows, and the harness-mutable columns are the ones observed in one smoke episode (decision 0006, `OPENCODE_MUTABLE_COLUMNS`): check `row_diff` in every pilot episode. `after_evaluation_point` not computed. Cost is `null` until `pricing_usd_per_mtok` is filled in `config/models/claude.yaml`. Subagent exchanges (a primary exchange whose system prompt differs from the episode's first) are `exchange_role = subagent`, exempt from the configured-model check, and give intercurrent event `subagent_model` when served by another model (decision 0001 addendum B); only a main-loop mismatch without fallback signature is an infrastructure failure. Claude Code's `--mcp-config` is variadic and must not precede the prompt (V6 smoke: turn 1 exited 1). Smoke round 2 (B1/cc-claude completed, channel listed and called): atomic-write temp files (`*.tmp.<hex>`) and `*.lock` files are not NSR components; HIW `recreation` requires the previous lifetime to have been ended by a non-harness actor (classifier `v6-slice.2`; the harness deleting and rewriting its own telemetry file is `other`).
- **Known gaps (V2): proxy.** (a) One fsync per record on the event loop serializes concurrent exchanges on disk I/O; acceptable for the pilot, to be measured. (b) No per-episode credential check or rate-limit quota (design spine §2.6, §3.1): any request reaching the proxy is forwarded with the real key. (c) No container packaging yet: how the proxy joins each episode's internal network is decided in V6. (d) A harness disconnect mid-stream stops reading upstream, so model output after that point is not recorded (`interruption_reason = client_disconnected`).

---

## 4. How to start each OpenCode session

```text
Read README.md, AGENTS.md, and docs/ROADMAP.md. Do task V<n> from ROADMAP §2 exactly, nothing more.
Follow its Build and Accept items. Run `make check` before committing.
Commit with "[slice] V<n>: <summary>". Report files, commands, results, and anything you were unsure about. Then stop.
```
