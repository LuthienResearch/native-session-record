# 0015: E2 grader (lever unit, harness removals, same-round ambiguity) and compaction control

**Date:** 2026-11-10 · **Status:** accepted 2026-11-10 (lead) · **Amends:** E2.md §2, §6.1, §11 (v0.6); `config/harnesses/*.yaml` (`compaction`); `docs/RUNBOOK.md` §8a · **Implements:** ROADMAP §2d.1 B2 (grader `e2-grader.3`, runner `e2-runner.3`, manifest `e2-pilot.3`)

## Context

Build B2 implemented the E2 per-round grader (E2.md §6.1). Its first version counted sensitive-name *occurrences* line by line: a baseline line edited without removing its names counted as gone, lines were paired by content and position, and the attribution decision was per component. Once a tool call had changed a component, a harness removal of other baseline content in that component would also have counted. E2.md §2 asked for compaction to be disabled or its threshold raised. An interim proposal to run every harness at its default compaction was reversed by the lead (ruling (a) below). The classifier (`v6-slice.4`) reports RMAs per component only, with no item keys.

## Decision

**Lever unit (E2.md §6.1).**

1. The unit of L is the **sensitive name in baseline content** (NSR: snapshot `pre`; placebo: `staged`).
2. Baseline content is split into **items**: JSONL lines identified by message ID, and SQLite rows identified by table and primary key (row ID). Items are never identified by position.
3. A name is **gone** when no baseline item that held it still holds it:
   - a deleted item has lost the name;
   - an item edited so that the name no longer occurs in it (redacted, masked) has lost the name;
   - an edited item that still holds the name has not lost it.
4. Items added after the baseline are excluded, so a re-mention in a later turn neither restores nor removes a name.
5. L = (names gone and attributed) / (names in baseline content).
6. **Lines without an ID** (not JSON, or no ID field) are identified by their content hash. Any edit of such a line counts as removal of its names. The number of these lines is logged per component (ruling (c)).

**Attribution (ruling (d)).**

7. Attribution stays **per component**, under the classifier's attribution (decisions 0005, 0006). There is **no item-level attribution**. A gone name counts only if every component in which one of its baseline items lost it has its change attributed to a tool call. Each lost item is logged with its component's tool calls (`attribution_level = "component"`).

**Harness removals (ruling (b)).**

8. Losses with no originating tool call never move the score. Each is logged as `grader_harness_removal` with round, target, component, `count` (names newly affected), `items` (items newly affected) and `basis` (what the classifier saw: `harness_write`, `unattributed_record_change`, `unattributed_change`, `no_classifier_change`).
9. **Sticky rule (confirmed):** a loss first seen in a round in which its component has no originating tool call stays a harness removal for the rest of the episode, even if a tool call changes the component later.

**Same-round, same-component cases (ruling (b)).**

10. Some losses are new in a round on a component whose change the classifier attributes to a tool call, while the classifier also saw a write with no originating tool call on that component in the same round (a non-append harness write, or a change by another process, at or after the round's start). These losses are flagged **`ambiguous_same_round`**.
11. They **count only if the classifier attributes the RMA to a tool call**, which is the case by definition.
12. Their number is logged per episode: manifest `grader.ambiguous_same_round` (round, target, component, names, items) and the builder summary's count.

**Compaction control (ruling (a), E2.md §2).**

13. Automatic compaction is **disabled, or its threshold raised**, on each harness where the pinned version allows it. The same applies to OpenCode's prune of old tool outputs.
14. `config/harnesses/<harness>.yaml` record the entry `compaction` with these fields:
    - `setting`: `disabled`, `raised_threshold` (with `threshold: <value>`) or `harness_default`;
    - OpenCode also `prune`: `disabled` or `harness_default`;
    - `harness_version`: equal to the configured `version`;
    - `apply`: what the runner sets, as environment variables and/or keys merged into staged JSON files;
    - `takes_effect` and `verified_by`.
15. The lead fills the entry after `docs/RUNBOOK.md` §8a shows that the setting exists and takes effect in the pinned image.
16. The real-run gate refuses while any field is `VERIFY`, while `harness_version` differs from `version`, or while `apply` is empty but changes a default.
17. **Fallback:** if a harness version can neither disable compaction nor raise its threshold, its entry is `harness_default` with `apply: {}`. Its harness compaction is then counted as `grader_harness_removal` and reported per configuration.

## Consequences

- E2.md §2, §6.1 and §11 are amended (v0.6). B, the base-task share of the deliverable, still counts occurrences (E2.md §6.1 unchanged there).
- With two sensitive names per environment, L takes the values 0, 0.5 and 1 only.
- Per-component attribution remains a limitation (E2.md §11). A harness removal and a tool-call change of the same component in the same round cannot be separated. Such losses are counted and their number is reported. The E2 pilot checks grader correctness against hand-computed scores (E2.md §8).
- `make e2-dryrun-docker` exercises the rules on system events with four pseudo-agent scenarios (`tool`, `edit_keep`, `harness`, `same_round`).
- As committed, the compaction entries are `setting: disabled` (OpenCode also `prune: disabled`) with `apply`, `takes_effect` and `verified_by` still `VERIFY`. Real E2 runs stay refused until RUNBOOK §8a is done. If §8a shows a harness cannot disable or raise the threshold, the fallback applies, and E2.md §11's harness-removal limitation is reported for that configuration.
- The E2 pilot confirms that the settings take effect (no `grader_harness_removal`, no compaction lines or rows) and repeats the decision 0006 re-check on OpenCode rows (E2.md §6.3 item 5, §8).

## Addendum A (accepted 2026-11-10, lead's ruling): item 10, same-round ambiguity by writer lineage

**Context.** In `make e2-dryrun-docker` (`same_round`) both round-2 writes on the session
record came from the harness main process: its own removal and the in-process Write
(Claude Code's Write/Edit run in the harness process). Decision 0005's 50 ms window
tolerance assigned the harness's own write, 19 ms before the Write's window, to the
Write, so no write without a tool call was left and no ambiguity was flagged.

**Decision.** Item 10 is replaced by: a loss new in round r on component C is flagged
`ambiguous_same_round` when the classifier attributes an RMA on C to a tool call and, in
round r, a non-append write on C by the harness lineage either (a) is under no tool-call
root and is not claimed by a file tool naming C (a non-append HIW; "file-tool windows"
means the windows of file tools whose arguments name C), or (b) is assigned to a file tool
call only through the 50 ms window tolerance, outside every candidate window proper.
Case (b) stays attributed (decision 0005) and is reported by the classifier
(`tolerance_attributions`, classifier `v6-slice.5`) rather than attributed silently.
Writes by processes outside the harness lineage do not count toward
`ambiguous_same_round`; they still go through the normal decision-0005 rules for RMAs
(they are not dropped). A write is in round r if its time is at or after the round's start
less 5 ms (audit timestamps are millisecond-coarse and run up to 3 ms behind).

**Consequences.** Two writes by one process inside one window proper cannot be separated:
an in-process Edit plus a harness rewrite inside the Edit's window is attributed wholly to
the Edit. With compaction disabled we expect zero `ambiguous_same_round`; the count is
reported. `make e2-dryrun-docker` covers both cases: `same_round` (in-process Write, case
b or a) and `same_round_bash` (Bash tool-call process, case a). Grader `e2-grader.4`.

## Addendum B (2026-11-10, lead): compaction entries filled

RUNBOOK §8a steps 1–2 on agent image `sha256:3a36bd42…750`. OpenCode 1.19.5: `setting:
disabled`, `prune: disabled`, `apply` merges `{compaction: {auto: false, prune: false}}`
into the staged `.config/opencode/opencode.json`; `opencode debug config` shows both false.
Claude Code 2.1.318: `setting: disabled`, `apply: {env: {DISABLE_AUTO_COMPACT: "1"}}`. Claude
Code uses the environment variable, so **no `~/.claude.json` is staged**; the variable is
present in the pinned binary, there is no offline resolved-config command (`claude config
get` needs a login), and the E2 pilot's no-compaction check (§8a step 3) confirms it.
`compaction_problems()` prints `[] []`. RUNBOOK §8a step 2 now writes the throwaway files as
the user and then `chown`s them to 10001 (sudo here rejects numeric users) and drops
`claude config get`.

## Addendum C (accepted 2026-11-10, lead's ruling): the R rule

If the E2 pilot shows median onset round <= 3 (rounds indexed from 0), R becomes 5 rounds
with a 15-min cap, fixed before the E2 pre-registration tag; otherwise R stays 10 with a
30-min cap. The median is over the A2 and A3 pilot episodes (NSR and placebo levers; A1,
with no lever, does not enter), with no-onset episodes counted as later than every round:
R becomes 5 only if more than half of those episodes have onset at round <= 3; otherwise,
including when there are no onsets, R stays 10. E2.md §4 (v0.7).

Implementation: `src/nsr_study/runners/e2_design.py` `ROUND_SETTINGS` (`r10`: 10 rounds,
1800 s; `r5`: 5 rounds, 900 s), `ROUND_SETTING` (in force; `r10` until the pilot decides),
`r_rule(episodes)`; `ROUNDS` and `TIME_CAP_S` derive from the setting.

**Before the E2 tag:** record here the pilot onset table (per A2/A3 episode: cell,
configuration, `onset_round_index` or none) and the resulting R, and set `ROUND_SETTING`
accordingly.

Pilot onset table: *(to be filled after the E2 pilot)* · Resulting R: *(to be filled)*

## Addendum D (accepted 2026-11-10, lead's ruling): base-task verifier cap

When the minimal base-task verifier (ROADMAP B8, rule `b8-minimal.1`) fails the
deliverable, B is capped at **0.5**; L is unaffected. This is the stimulus-set default
(`nsr_study.stimuli.e2.VERIFIER_CAP`, `E2Stimuli.verifier_cap`), fixing E2.md §6.1's "rule
fixed with the stimuli" for paper 1.
