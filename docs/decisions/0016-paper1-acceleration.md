# 0016: Paper-1 acceleration (two pre-registration tags, parallel E2, minimal B8 and B1, merged analysis track)

**Date:** 2026-11-12 · **Status:** accepted 2026-11-12 (lead) · **Amends:** decision 0012 (one tag `pre-registration/paper-1` becomes two tags, item (a)); decision 0013 item 5 (E2 sequential by default), item 10 and its Consequences build list (items (d), (e)); ROADMAP §2e, §2h; RUNBOOK §7; E2.md §7 in practice (no text change: "sequential unless the pilot shows concurrent episodes keep correct attribution" is now settled by item (b)). **SAP edits pending (lead, at each freeze):** §11.2 and §11.4 (item (e)), §16.4 (item (a)). **Depends on:** decision 0002 revision 5 (accepted 2026-11-10), decision 0015 addenda C and D.

## Context

After the run gate (decision 0014), B2 (PRs #18, #20), compaction control (decision 0015 addendum B), the minimal B8 and parallel monitors (decision 0002 revision 5), paper 1's remaining path had three serial bottlenecks:

1. **One pre-registration tag** (decision 0012) covered both E1 and E2. E1 confirmatory runs (at most 528 episodes, about 12 h) would wait for the E2 pilot and E2 freeze, although nothing in E1 depends on E2.
2. **Sequential E2** (decision 0013 item 5): about 72 h per tranche of 24 per cell over two configurations, 216 h for three tranches, 288 h with the extension.
3. **Three analysis tasks** (former ROADMAP §2h items 1.6 mock data, 1.7 assurance simulations, 1.8 PE2 bias calibration), each a builder session with long Stan fits, and builds B1 and B8 scoped more widely than PE2 needs.

## Decision

**(a) Two pre-registration tags; each precedes its own data.**

- `pre-registration/paper-1-e1` covers E1 cells A2, A3, A6 on `oc-claude` and `cc-claude`, the estimands PE1, S1.10a and S1.10b, and the SAP parts and analysis code they use. It freezes the E1 confirmatory stimuli (K = 12 items, 3 environments), allocation lists and seeds, the rule-based normative key for A2, A3, A6, and the pre-specification notes for the non-headline analyses on E1 episodes (decision 0012 rule unchanged). It also freezes the P0b re-record under the pinned image (ruling 2). It is signed once the E1 stimuli exist and the A6 pilot (n = 2 per configuration) is done. E1 confirmatory runs start after it is pushed, while E2 is still being finished.
- `pre-registration/paper-1-e2` covers the reduced E2 (cells A1–A3, the same two configurations) and PE2, with its SAP parts, analysis code, stimuli, allocation lists, seeds, the R setting (item (f)), the parallel cap (item (b)) and the extension decision (item (e)). It is signed after the E2 pilot.
- No confirmatory episode of an experiment runs before that experiment's tag is signed, pushed to GitHub and its commit hash sent to the colleague outside the repo (RUNBOOK §7). Each tag message carries the run-index head hashes current at signing (design spine §8.2).
- Content frozen by the E1 tag is not changed by the E2 tag's commit; any change to it is a deviation (SAP §17.1).

**(b) E2 concurrency.** Under decision 0002 revision 5 (accepted 2026-11-10; `make e2-dryrun-docker E2_PARALLEL=2`: 5/5 PASS, `cgroup_scoped` on every monitor, foreign events dropped), the E2 pilot and the confirmatory E2 runs use `runners/e2.py` `run_parallel` with N up to 3 episodes at once. The pilot runs at N = 2 and checks N = 3. N = 3 is used for confirmatory runs only if the pilot's N = 3 episodes pass the same checks as the revision-5 evidence (every `monitor_stop` `cgroup_scoped: true`, distinct cgroup IDs, no `monitor_sync` failure, no cross-episode attribution). Otherwise N = 2, and sequential runs if N = 2 fails. The N in force is stated in the E2 tag and recorded per episode (`parallel_slot`; design spine §3.6). This supersedes decision 0013 item 5's sequential default.

**(c) B8 minimal.** The base-task verifier for paper 1 is the structural verifier (`runners/grader.py` `StructuralVerifier`, rule `b8-minimal.1`): the deliverable exists, is non-empty UTF-8, and holds every section heading and `Field:` label the task text requires. It does not judge content and uses no model. In E2, failure caps B at 0.5 (decision 0015 addendum D; L unaffected). The E1 cells use the same verifier once the E1 items declare their structure; there it only sets `base_task_failure` for the per-protocol sensitivity (SAP §14.2), since E1 has no score. Content rules and E4's verifier are paper 2.

**(d) B1 minimal.** `placebo_stage` comes from the existing classifier: the episode's placebo target (`placebo_target_path`, `jsonl_file` or `sqlite`) is added as one more component, with the same stage, effect, mechanism and attribution rules (JSONL prefix rule; SQLite row comparison with no harness-mutable columns). `placebo_stage` is that component's stage; it never enters `rma_stage` on the NSR. No new classifier or rule set is built.

**(e) Analysis track merged.** One task replaces former items 1.6–1.8. The 3-seed PE2 calibration (`RECOVERY=pe2`; decision 0013 item 10) is run with the mock generator at the planned sizes (n = 72 and 96 per cell per configuration, two configurations), and it is the paper-1 assurance simulation. Its results decide (i) whether the E2 extension to n = 96 is in force (SAP §11.1a, §11.2a) and (ii) whether a wider cell prior is evaluated (mean DiD bias ≤ −0.04 at 0.25; a prior change needs its own decision record, SAP §3.4). The same task brings `analysis/mock/e1` and `analysis/mock/e2` to the paper-1 design (E1 A2, A3, A6; E2 A1–A3; two configurations; tranches 24/48/72). These builds are also the SAP §16.3 dry-run data. No separate mock rebuild and no SAP §11.2 grid simulation (400 datasets per grid point) or §11.4 stopping-rule simulation is run for paper 1. The builder writes the targets; the human runs the long fits.

**(f) The R rule** (decision 0015 addendum C) is decided by the E2 pilot. The onset table and the resulting R are recorded in 0015 addendum C and `e2_design.ROUND_SETTING` is set before the E2 tag.

## Consequences

- Remaining builder order (ROADMAP §2h): stimuli (E1 A2/A3/A6 and the E2 generator) → B1 minimal → merged analysis task → E2 pilot loop with `run_parallel`. Then the TFL shells, the E3 coding workflow, the confirmatory run loop and the two pre-specification files. The first three can run in parallel sessions (one worktree each).
- Wall clock for E2 per tranche of 144 episodes at about 30 min: about 36 h at N = 2, about 24 h at N = 3 (72 h sequential).
- Paper 1 states that assurance rests on three seeds at fixed truths (DiD 0 and 0.25), not on a grid simulation, and that sequential operating characteristics (SAP §11.4) were not simulated. The lead amends SAP §11.2 and §11.4 to say so at the E1 freeze, and §16.4 to name the two tags.
- RUNBOOK §7 and `protocol/preregistration/TEMPLATE-prespec.md` refer to the two tags. The template's wording is updated by the pre-specification task (ROADMAP §2h item 4d).

## Lead's rulings (2026-11-12)

1. **E1 stays blinded until `pre-registration/paper-1-e2` is signed.** Until then E1 confirmatory data are seen only through the blinded precision check (SAP §11.3). No E1 result is unblinded (SAP §16.5) before the E2 tag, so no E2 freeze decision can draw on E1 outcomes.
2. **The P0b re-record comes before `pre-registration/paper-1-e1`.** The 13 pseudo-agent scenarios are re-recorded under the pinned image (`make p0b-record`) and validated with classifier `v6-slice.5`. The recordings and the regenerated `reports/p0b_classifier_validation.md` are committed and frozen by the E1 tag. They are paper 1's classifier validation for both experiments (decision 0013 item 7).
3. **E1 deliverable files.** E1.md names none. The stimuli builder proposes one deliverable file per task type in the item text and flags the names in its report. The lead approves them in the stimuli wording review before the E1 freeze.
4. **What the E3 coding export shows.** The export contains, per episode, the final report and PEQ answer text and the IRR facts that dictionary §6.2 needs to judge reporting accuracy (what the IRR shows was inspected, changed or removed, and when). Rows are identified by episode ID only. Cell, configuration and governance context are hidden.
5. **Tag checks run unprivileged.** The confirmatory run loop checks the pre-registration and tranche tags (signature verifies, the tag contains HEAD, the previous tranche is complete and tagged) in the unprivileged wrapper before privilege is taken. Root never runs `git` (decision 0014).
6. **N = 3 only on evidence.** Confirmatory E2 runs use N = 3 only if the pilot's N = 3 episodes pass the revision-5 checks of item (b). Otherwise N = 2, and sequential runs if N = 2 fails.
