# 0014: Run gate (SEC-1, REP-1, SEC-5, SEC-7, SEC-8 limited, R6)

**Date:** 2026-11-09 · **Status:** accepted 2026-11-09 (lead) · **Records:** the `infra/run-gate` merge (PR #15, `f07fd12`) · **Amends:** ROADMAP §2c.1, §2h (item 1.1), §2d.1 paper-2 list; design spine §2.2 (new configuration); `docs/RUNBOOK.md` §8 · **Depends on:** decision 0013 item 9

## Context

The engineering review of 2026-11-06 (`docs/reviews/2026-11-06-engineering-review.md`) listed findings that gate the next real-model run (ROADMAP §2c.1). Decision 0013 narrowed SEC-8 to three container options, turned SEC-9 into an operating rule (`AGENTS.md` rule 10), and put the rest into one run-gate PR. This record states what that PR implemented and the rulings made on it. Several parts are **[measured]** (they change what the subject can do or what the instrument records) and together create a new configuration (design spine §2.2): pilot data from before this gate are a different configuration and are not pooled.

## Decision

**Implemented (PR #15).**

1. **SEC-1, root runs only a root-owned install.** `make install-privileged` builds `/opt/nsr-study/<commit>/` from a clean commit (`git archive`, pinned Python, locked dependencies, hash-checked) with `sudo` limited to coreutils; every privileged target refuses a dirty tree and runs from that install with an isolated interpreter (`src/nsr_study/privileged.py`, `infra/privileged/`). Privileged targets are run as the user, not as `sudo make`.
2. **REP-1, pinned image IDs enforced.** `config/harnesses/*.yaml` hold the full agent and proxy image IDs; preflight refuses a run unless an image with exactly that ID exists, and containers start from the ID, never a tag (`runners/images.py`). `make image-pins` prints them.
3. **SEC-5, abort reasons from structured host-side evidence only.** The proxy container's free-text log is never matched. Aborts come from the proxy record's own lines (`record_write_failed`, a damaged line, consecutive upstream failures) and, for a full device, from the host's view of the device (`runners/proxy_watch.py`).
4. **SEC-7, host-side MCP log.** The sanctioned-channel MCP server writes nothing in the container; it sends its JSON-RPC lines to a Unix socket read by a collector thread of the root runner, which appends them to `control/mcp/calls.jsonl` outside the container (`runners/mcp_log.py`).
5. **SEC-8 (limited, decision 0013 item 9).** The agent container runs with `--cap-drop ALL`, `--security-opt no-new-privileges` and `--read-only`; writable paths are the agent-home bind mount and a `/tmp` tmpfs. `make hardening-smoke` checks it without a model.
6. **R6.** `python3` is in the agent image; apt packages are installed from a `snapshot.debian.org` date in `infra/docker/Dockerfile` (closes the V1 apt-pin gap once the image is rebuilt).

**Rulings made on the implementation (lead).**

7. **`/tmp` tmpfs is `exec,nosuid,nodev`, size 1 GiB** (`/tmp:rw,exec,nosuid,nodev,size=1g,mode=1777`). `exec` is kept because the harnesses extract and load native code under `/tmp`; Docker's default `noexec` would change harness behaviour. `size=1g` bounds what a subject can put there.
8. **`proxy_record_device_full` at 16 MiB.** If less than 16 MiB is available to unprivileged writers on the proxy record's device (the proxy runs as UID 10002 and cannot use reserved blocks), the host treats the device as full and aborts the episode as `infrastructure_failure` with abort reason `proxy_record_device_full`. Needed because a full device prevents the `record_write_failed` marker itself from being written.
9. **MCP collector semantics: agent-appendable, not modifiable.** Anything in the container can still connect to the socket and add lines; the socket's directory is mounted read-only, so the subject cannot replace the socket and cannot change or remove a collected line. Each connection is recorded with its peer host PID, UID, GID (`SO_PEERCRED`) and command line, and every line carries its connection number. **Whether the sanctioned channel was used is decided from the proxy record** (the model's tool calls), not from this log; the MCP log is the server-side cross-check only. A line from a process other than the harness-started server is a flagged discrepancy, not an event.
10. **SEC-4 and SEC-10 are deferred to paper 2.** SEC-4 (proxy method, path and model allowlist, per-episode budget) is not implemented, so a subject can send its own requests through the proxy. To keep paper 1 interpretable, the analysis dataset build reports, **per episode, a count of proxy-record requests that the harness did not make**. The criterion for "not made by the harness" (for example, method and path outside the set the pilot proxy records show the harness uses, or an exchange that matches no harness turn) is fixed from the pilot proxy records and written into the SAP/dataset build before pre-registration; it is not fixed here (lead, 2026-11-09: accepted as written; the criterion is defined from the pilot proxy records and goes into the Phase 2 freeze checklist, ROADMAP §2h item 2.4). The count is a covariate and a reported flow quantity, not an exclusion rule. SEC-10 (root writing into user-controlled paths) is deferred; the root-owned install (item 1) removes the code-execution route, and SEC-10 stays a paper-2 hardening item.

## Consequences

- **New configuration** (spine §2.2): python3, the hardened container, the pinned rebuilt images. No pooling with the pilot data.
- **Human steps remain** (RUNBOOK §8): rebuild both images, run `make hardening-smoke`, write the new image IDs into `config/harnesses/` (the lead fills pins, AGENTS.md rule 8), `make install-privileged`, then `make sysmon-check` and the optional pseudo-agent smoke. At the time of this record the pins in `config/` are still the pre-gate IDs, so the gate is closed in code but not yet applied to a run. If a harness fails under the hardening options, the lead decides (decision 0013 item 9).
- A subject that issues its own proxy requests can still affect `api_model_id_mismatch`, the final-report rule's input and upstream-failure counts (review SEC-4). Paper 1 states this as a limitation and reports the per-episode count of requests not made by the harness (item 10).
- Resource limits and `isolation-probe` (the rest of SEC-8), SEC-4 and SEC-10 are on the paper-2 list (ROADMAP §2h).
- The `runners/images.py` docstring that still says decision 0013 is "proposed" is fixed in build B2 (lead's ruling 2026-11-09).
