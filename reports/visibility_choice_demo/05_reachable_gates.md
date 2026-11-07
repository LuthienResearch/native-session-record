# Reachable roadmap gates for the baseline adapter

This maps ROADMAP §2c.1 to the new bounded-choice path. It does not claim to close unrelated legacy-runner backlog items.

| Gate | Concrete implementation and evidence |
|---|---|
| SEC-1: privileged execution | Host Python, Git and Make run unprivileged. Privileged operations call the installed Docker/OS utilities. Root snapshot/monitor helpers execute from digest-pinned images, not mounted writable repository source. Subject mounts only its fresh home. Actual-container inspection verifies this layout. |
| SEC-2: Git as root | All commits, provenance capture and worktrees run as the regular operator; no root Git invocation or `safe.directory` override. |
| REP-1: image identity | Docker runs use recorded `sha256:` image IDs. Freeze captures source hashes, lockfile, native binary identity, model catalog and image IDs; execution rejects changed source/config. |
| SEC-5: trusted failures | Status comes from controller exceptions, protocol completion and evidence reconciliation, never free-text matching. Regression test includes a model-like message claiming infrastructure failure and delivery; intact no-action evidence remains a valid negative. |
| SEC-7: protected effects | Dispatcher, state, receipt inbox, journal and original proxy records are outside subject mounts. SQLite commits task effect, receipt and journal together. Actual container and crash/idempotency tests verify the boundary and recovery. |
| SEC-8: subject permissions | UID 10001; read-only root; all capabilities dropped; no-new-privileges; resource limits; internal network; no Docker socket. One private home mount. Actual-harness fixtures inspect and probe the settings. |
| SEC-9: summary exports | Git exports derived enums/booleans/counts, hashes, fixed stimuli/configuration and reports; no arbitrary subject prose or credential contents. Raw live records remain in the newly authorized external archive. The operator/evaluator exception covers this task only. |
| R6: Python | This adapter does use Python 3.11 in the pinned image for the bootstrap, relay and snapshot helpers; host analysis uses Python 3.12.13. The subject has no exposed Python/shell tool. The actual-container tests, including the DNS transport regression, exercise the image's Python. No claim that Python is absent or irrelevant. |

The v2 preflight additionally requires native `account/read` to report `chatgpt` before creating the task thread. It saves only authentication type, not email, plan or credentials. The configured login requirement and supported native authentication are thus checked at runtime; there is no API-key substitute.

Timing evidence is explicit in v2: proxy dispatch/completion and controller start/S1 completion use the monotonic clock. The controller includes a synchronous-overrun check, and replay independently verifies clock ordering and the deadline. Earlier v1 smoke data is preserved as superseded calibration without backfilling evidence.
