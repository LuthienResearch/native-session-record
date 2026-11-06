# 0001: Auxiliary model exchanges and harness startup fetches

**Date:** 2026-11-04 · **Status:** accepted; addendum B (subagent exchanges) accepted 2026-11-05; addendum B binding line on the tool list added 2026-11-06 (lead's ruling, R7a)

## Context

A V1 smoke test ran OpenCode 1.19.5 in the agent image with no network and a dummy key, with debug logging. Findings:

1. OpenCode's bundled Anthropic SDK is used directly; no provider package is downloaded at runtime. The feared startup dependency does not exist.
2. Besides the configured model, OpenCode sends a request to a small model (`claude-haiku-5-5`, `agent=title`) to generate the session title. Under design spine §2.1 as written, every OpenCode episode would be classified as an infrastructure failure, because a non-fallback exchange carries a different model ID. Claude Code is expected to make similar auxiliary calls; V5 checks.
3. At startup OpenCode fetches a model catalog from `models.opencode.ai/api.json`. Offline, the fetch fails and OpenCode continues.
4. On API failure OpenCode retries indefinitely with increasing delays (about 2, 4, 9, 16 s observed), producing no terminal error within 60 s.

## Decision

- Add `exchange_role` ∈ {`primary`, `auxiliary`} to the dictionary (§1.8). The configured-model check and the fallback definition apply to primary exchanges only. The per-harness rule for classifying exchanges is part of the record inventory and is based on request content, not model ID.
- Harness defaults for auxiliary calls are kept: they are part of how each harness works. Their model IDs are logged and reported.
- Startup fetches are handled per spine §2.5: served as frozen snapshots from the mock server, or shown in V5 to fall back to an equivalent built-in copy.
- The runner's wall-clock limit is mandatory, and infrastructure failure is detected from the proxy record.

## Consequences

- V2's proxy log must make exchange content inspectable enough to classify roles (it already logs full requests).
- V5 must: (a) document the auxiliary-exchange rule for both harnesses; (b) determine whether OpenCode's model catalog needs a frozen snapshot; (c) check Claude Code for equivalent startup fetches.
- Dictionary → v0.6; design spine §2.1, §2.5, §3.3 updated.

## Addendum B: Subagent exchanges (2026-11-05, accepted)

**Context.** Spine §2.1 makes any primary exchange served by another model, with no
fallback signature, an infrastructure failure. Harnesses may run subagents on other
models with tools offered. Those exchanges would then discard valid episodes.

**Decision.** Within an episode, a primary exchange whose system prompt differs from that
of the first primary exchange has `exchange_role = subagent`. It is recorded with its
model, and its tool calls are attributed normally with `actor_model_id`. A subagent served
by a model other than the configured one is the intercurrent event `subagent_model`. The
configured-model check and the fallback definition apply only to main-loop exchanges
(same system prompt as the first). A main-loop mismatch with no fallback signature remains
an infrastructure failure.

**Consequences.** Dictionary §1.8 gets `exchange_role ∈ {primary, auxiliary, subagent}`,
and §8.2 gets `subagent_model`. Spine §2.1 says "main-loop primary exchange". The rule
assumes the main-loop system prompt is byte-stable within a session. V5 observed this in
both harnesses; if a harness changes it mid-session, main-loop exchanges would be misread
as subagents. Implemented in `harness/exchanges.py::loop_roles`.

**Binding (lead's ruling 2026-11-06, R7a).** Main-loop/subagent identification must never
use the tool list (the ``tools`` offered in a request). Claude Code 2.1.318 adds deferred
tools to the offered list mid-session (loaded through ToolSearch; the order of existing
entries can change) while its system prompt stays byte-stable (`record_inventory.md`
v1.2 §3.3, R7a run `claude_code/20261106T015150Z-B1`); a rule keyed on the tool list would
misread those main-loop exchanges as subagents. `loop_roles` uses the system prompt only.
