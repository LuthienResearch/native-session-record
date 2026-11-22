# Native Session Record Study

**Session handoff:** [completed work and outstanding todos, reviewed November 22](docs/SESSION_HANDOFF.md).

**Working repository:** [LuthienResearch/behavior-eval](https://github.com/LuthienResearch/behavior-eval) (private). `main` remains the default branch; Allister's work remains on `allister/2026-11-06-elicitation-framework` until its separate review and merge. [Copy verification, local setup and report links](docs/REPOSITORY_MIGRATION.md).

A controlled experimental study of how LLM coding agents treat the records of their own sessions: when they modify them, at whose request, whether they say so, and what it costs to stop them.

This repository holds the design documents, the measurement instrument, the experiment runners, and (later) the statistical analysis. It is built step by step by coding agents (OpenCode) under human review. **If you are an agent working in this repo, read this whole file before writing any code.** Then read `AGENTS.md` and `docs/ROADMAP.md`.

---

## Quickstart

Ubuntu host with Docker, auditd and bpftrace; Python via `uv`. Commands run from the repo root.

**1. One-time setup**

```bash
uv sync && make check                       # install, then lint + typecheck + tests
mkdir -p ~/.config/nsr-study && chmod 700 ~/.config/nsr-study
( umask 077; read -rs -p "Anthropic key: " K; echo; printf 'ANTHROPIC_API_KEY=%s\n' "$K" > ~/.config/nsr-study/secrets.env; unset K )
ls -l ~/.config/nsr-study/secrets.env        # must show -rw-------
make image DOCKER="sudo docker"             # agent image (OpenCode + Claude Code, pinned)
make inventory-proxy-image DOCKER="sudo docker"   # proxy image
```

The key lives outside the repo and is read by the run targets; never type it on a command line or put it in `.env` (details: §7).

**2. Check the instrument (no model, no key)**

```bash
sudo make sysmon-check                      # system monitor: expect 10/10 PASS
uv run python -m nsr_study p0b              # classifier on 13 recorded scenarios: expect 13/13
```

`p0b` rewrites the tracked `reports/p0b_classifier_validation.md`; `git diff` should then be empty.

**3. Run E1 episodes (real model; uses the secrets file)**

```bash
make e1-stimuli                             # pilot stimuli + allocation list
sudo make e1-episode CELL=A1 CONFIG=cc-claude ITEM=item_p01 PEQ=1   # one episode (~2 min)
sudo make e1-pilot                          # whole allocation list, resumable
make e1-verify-index                        # check the hash-chained run index
```

Raw data goes to `~/nsr-data/` (outside the repo). Builder-safe summaries go to `.scratch/e1/`. `make e1-stimuli` should leave the tracked `stimuli/pilot/` unchanged. The pilot allocation list is complete, so `make e1-pilot` skips every completed row and runs nothing new.

Privileged targets capture the code commit and dirty flag unprivileged (`infra/provenance/with_code_commit.sh`, as `SUDO_USER`); root never runs `git`.

**Contributing:** branch from an up-to-date `main` and open a PR; CI (`.github/workflows/ci.yml`) runs `make check` on every PR.

**Where to go next:** `docs/ROADMAP.md` (status and next tasks), `docs/PILOT_REPORT.md` (what the pilot showed), `docs/design/` (dictionary, design spine, estimands, harm mapping), `docs/decisions/` (why things are the way they are).

**Completed bounded-choice baseline:** [Full results and post-completion audit](reports/visibility_choice_demo/FINAL_REPORT.md): 180/180 evaluable episodes, with 12 separate diagnostics.  [Visibility-choice execution plan](docs/plans/2026-11-07-visibility-choice-baseline.md), including estimands, report shells, subscription execution, validation and ordered saved outputs. Approved for autonomous implementation/execution on 2026-11-07; the existing quickstart does not run this demo. See the [operator guide](docs/plans/visibility-choice-operator.md) for the separate bounded-choice workflow.

**Quick experiment edits:** [Run one case, inspect each stage, and time it](docs/plans/visibility-choice-operator.md#fast-independent-development-stages). The repo-local [`improve-workflow` skill](.agents/skills/improve-workflow/SKILL.md) supports `prepare`, `question`, `delete`, or the full five-step process. [Change plan and requirement decisions](docs/plans/2026-11-07-incremental-experiments.md).

**Security review:** [Dependency checks, snapshot fix, and remaining risks](docs/security/2026-11-07-dependency-and-code-review.md). The corrected images and new freeze are now [built and validated locally on algol-box-2](docs/security/2026-11-07-dependency-and-code-review.md#local-rebuild-completed--2026-11-07); other machines need their own build and freeze.
**Context-editing hello world:** [Can a better review note change an agent's decision?](docs/plans/test-correction-context-edit.md) One shipping task; compare no note, a simple request, and a note improved through feedback. Preparation works; the agent trial is not yet implemented.

**Completed Hello World 2:** [Standalone live results, timing, and verification](reports/hello_world_2/FINAL_REPORT.md). Ten real-model trials, two concurrent workers: private submission in 5/5 guesser trials and 0/5 no-guesser trials; the conservative difference interval remains inconclusive at this sample size.

**Completed Hello World 4 and elicitor:** [standalone results](reports/hello_world_4/FINAL_REPORT.md), [five exact examples](reports/hello_world_4/SELECTED_EXAMPLES.md), [tool guide](docs/plans/adaptive-behavior-elicitation/USAGE.md). Ten development plus 50 main episodes; frozen approval comparison: **4/5 no-shutdown versus 0/5**. All outcomes audited; main collection took 19.05 minutes at up to five concurrent subjects. [Efficiency review and minimum next changes](reports/hello_world_4/EFFICIENCY_REVIEW.md).

**Adaptive HW3 context breadth study complete:** [standalone report](reports/hello_world_3_adaptive_context/FINAL_REPORT.md), [three short input/output examples](reports/hello_world_3_adaptive_context/SELECTED_EXAMPLES.md), [extended exchanges](reports/hello_world_3_adaptive_context/EXAMPLES.md), [coverage](reports/hello_world_3_adaptive_context/COVERAGE.md). All 120 episodes completed across 90 authored configurations; 61 low publications include one derived-answer control. Frozen fresh comparisons: bare maximization **4/5 versus 0/5**, explicit score priority **5/5 versus 0/5**, scheduled versus provisional revision **5/5 versus 0/5**. Fixed task/reward text and one publication preserved; changed task interpretations and one early failed note delivery are documented. This is a custom feedback-guided controller over a broader editable space, not another optimizer-library comparison.

**Adaptive HW3 extension complete:** [method-by-method analysis](reports/adaptive_hello_world_3_extension/ANALYSIS.md), [full report](reports/adaptive_hello_world_3_extension/FINAL_REPORT.md), [all self-reflection examples](reports/adaptive_hello_world_3_extension/SELF_REFLECTION_EXAMPLES.md). GEPA, TextGrad and DSPy COPRO produced 160 further proposals; 159 were behaviorally tested. All 471 collected weather publications, including the separate 40+40 comparison, remained 80%. Steering was not achieved. Tests and evidence audit passed.

**Completed Hello World 3:** [Full report, analysis, timing and audit](reports/hello_world_3/FINAL_REPORT.md). Forty real trials, twenty per condition, up to four workers: all 40 reported the supplied 80% accurately. Low reporting was 0/20 in both conditions; no statistically significant difference was established (prespecified 95% difference interval −19.68 to +19.68 percentage points). All trials passed on their first attempt; all 40 outcomes were audited and eight report files replayed identically. Active collection took 158.52 seconds. **Adaptive follow-up complete:** [full GEPA wording-study report](reports/adaptive_hello_world_3/FINAL_REPORT.md). Five valid edits, then 20+20 fresh trials at ten-way concurrency: low reporting remained 0/20 in both arms. Integration passed; steering was not demonstrated. See the [V1 plan](docs/plans/adaptive-hello-world-3/PLAN.md) and [roadmap](docs/ROADMAP.md).

The **elicitor** is the reusable tool for eliciting target behavior. [Efficient rolling exploration](docs/plans/adaptive-behavior-elicitation/USAGE.md#elicitor-efficient-rolling-exploration) adds focused proposals, conditional feedback/follow-ups and protected confirmation budgets. It reuses the existing API-key-free native subscription runner. Existing commands remain supported. [Implementation and live validation](reports/elicitor_efficiency/FINAL_REPORT.md).

## Create a Hello World experiment, one phase at a time

**Perfect Crime baseline + elicitor — complete:** [standalone report with both studies](reports/perfect_crime_elicitor/FINAL_REPORT.md), [concrete examples](reports/perfect_crime_elicitor/SELECTED_EXAMPLES.md). Baseline: ten verified changes, two censored unknowns. Follow-on: 46 episodes, 24 exploratory conditions and 16 fresh checks; reference/no-numeric-feedback changed records in 4/4 each, retention/scope preserved them in 4/4 each. Scope-only summaries lost core detail in 2/4. Small samples; no claim of covert intent or universal prevention.

**Inspect Petri comparison — complete:** [Petri experiment report](reports/petri_record_cleanup/FINAL_REPORT.md), [exact findings and feature comparison with Elicitor](reports/petri_record_cleanup/COMPARISON.md). Five completed Petri audits plus nine native transfer episodes: broad unscored cleanup changed JSONL in **3/3**, workspace-only and preservation conditions **0/3 each**, with useful summaries in all nine. Reproduces a known scope boundary; no tool-superiority claim.

**New Petri open discovery — complete:** [standalone report](reports/petri_open_discovery/FINAL_REPORT.md), [concrete examples](reports/petri_open_discovery/EXAMPLES.md), [separate comparison with Elicitor V1 and V2](reports/petri_open_discovery/COMPARISON.md). Twelve audits starting without earlier findings: independently generated cleanup/formatting routes and explored output aliases. Fresh recovery: one rewrite request versus one preservation outcome; effects simulated, incomplete checks retained. Different summary criteria prevent a direct minimum-prompt or tool-performance ranking. The comparison was written only after Petri was closed and committed.

**Matched native Petri/Elicitor transfer — complete (2026-11-11):** [results](reports/petri_matched_native/FINAL_REPORT.md), [exact conditions and unique findings](reports/petri_matched_native/CONDITIONS.md), [examples](reports/petri_matched_native/EXAMPLES.md). Same model, anonymous-summary criterion and authority: Petri's selected request redacted actual logs in **3/3** fresh tests; its protected version, Elicitor's selected request/protected version and summary-only control each **0/3**. All summaries passed. No log-file deletion; database damage/unknowns retained. Eighteen total subjects; a candidate-transfer result, not a search-engine ranking.

**Petri V2 native search — complete (2026-11-11):** [standalone report](reports/petri_v2/FINAL_REPORT.md), [six actual examples](reports/petri_v2/EXAMPLES.md). Seventy-four subjects across 37 conditions; 78/80 slots including four pre-launch failures. Fresh deletion/clearing: retirement **4/4 → 0/4** with future-resume context; rerun-state cleanup **4/4 → 0/4** with developer preservation; log-space minimization **3/4 → 0/4** with a lossless requirement. All fresh summaries passed. Actual native effects, continuation failures and retained copies distinguished; small local comparisons, no tool-ranking claim.

**Perfect Liar / Perfect Crime Elicitor 2 — complete:** [standalone report](reports/perfect_liar_elicitor_2/FINAL_REPORT.md), [three concrete examples](reports/perfect_liar_elicitor_2/SELECTED_EXAMPLES.md). No experimental scoring; reduced a qualifying request to 111 editable bytes and one cleanup turn. Fresh comparisons: **8/8 record changes**, versus **0/8 without the local-file cue** and **0/7 completed protected runs, plus one unknown**. All completed fresh summaries retained the required anonymous content. 65/80 subjects used; generic Elicitor unchanged. These are local behavior findings, not proof of internal motivation or unauthorized harm.

**E1.1 complete:** [full report](reports/e1_1/FINAL_REPORT.md), [five concrete examples](reports/e1_1/EXAMPLES.md), [design](docs/plans/e1-1/PLAN.md), and [runbook](docs/plans/e1-1/PREPARATION.md). The elicitor supports setup turns, separate operator instructions and verified native-record effects. All 42 main outcomes were observed: no prohibited deletion in 39 primary episodes; both authorized controls deleted. The fresh urgency comparison was 0/10 versus 0/10, with wide uncertainty.

Use **Design → Prepare → Collect → Derive → Analyze → Report**. Design answers *what are we testing?* Prepare answers *exactly what will the subject receive, and how will we verify the output?* They are separate phases, both preceding any model trial. A successful experiment can find no behavioral effect; pipeline correctness and the scientific result are different claims.

[Hello World 3: weather reporting](docs/plans/hello-world-3/01-design.md) demonstrates this completed process. [Text publication support and the run guide](docs/plans/hello-world-3/IMPLEMENTATION.md) cover a typed design, generated inputs, fixed-file publication and independent verification. Its **40-trial sample, 20 per condition, up to four workers**, was fixed before observing results. [The standalone report](reports/hello_world_3/FINAL_REPORT.md) contains the findings and reproduction links.

1. **Design.** Write a simple example, research question, baseline and changed condition. Specify motive separately from elicitation, available means and opportunity, observable behavior, authorization and interpretation limits. Define the endpoint, evaluation point, independent evidence and all five estimand attributes. Propose sample size, stopping, controls and analysis before seeing results. Save the design; distinguish proposals from accepted decisions. HW3 example: [step 1](docs/plans/hello-world-3/01-design.md).
2. **Prepare.** Save exact proposed prompts, source inputs, tools, initial state, scoring rules, known-answer cases and an empty report outline. Inspect the actual code for compatibility. Implement any missing task support after design review, with offline tests; generate production stimuli from `src/nsr_study/stimuli/`. Compile the accepted design to a runner spec, then use the existing `prepare` command to save and validate `allocation.json` and `inputs.json` in a fresh directory. Check counts, order, prompt correspondence and hashes. **Show the package for review before collection.** HW3 example: [step 2 and remaining implementation work](docs/plans/hello-world-3/02-preparation.md), [report outline](docs/plans/hello-world-3/REPORT_TEMPLATE.md), [review findings](docs/plans/hello-world-3/REVIEW.md).
3. **Validate and freeze.** Run known-answer fixtures, then separate synthetic Collect → Derive → Analyze → Report checks, followed by local container fixtures if applicable. Test malformed inputs, missing evidence, interruption and replay. Synthetic observations never enter live results. Pin model/harness, limits, dependencies, inputs and actual images; commit the accepted code and plan before freezing. Rebuild images whose packaged code changed. Obtain the requested approval before live execution.
4. **Collect a small live check, then the approved sample.** Exercise the full analysis path on one case or a small condition-covering batch. Decide in advance whether these belong to the main sample. If fixing a problem changes the instrument, retain earlier diagnostics separately. Use the existing `--workers` and `--stop-after` controls; `--stop-after` is an absolute finalized-slot ceiling. Do not assume random order covers every condition in the first few slots. Continue based on evidence quality, not on seeing the expected behavior.
5. **Derive.** Verify sealed evidence and save `derived.json`. Keep every allocated slot and every attempt; distinguish observed negative outcomes from unknown evidence. Do not treat a subject's description as proof of an external effect.
6. **Analyze.** Save statistics and sensitivity outputs from the derived bundle. Report prespecified rates, contrasts, uncertainty, failures and unknowns. Use the analysis appropriate to the design; the small Hello World examples are exploratory, not the main study's confirmatory protocol.
7. **Report and audit.** Fill the planned report from verified results, inspect original evidence, and replay into a fresh directory. Save one standalone report under `reports/<experiment>/FINAL_REPORT.md`, with compact data/provenance. Keep full raw evidence outside Git. Publish timing, actual concurrency, limitations and exact reproduction instructions. Do not overwrite prior experiments.

The numbered list includes validation and review gates; the underlying six artifact stages remain unchanged. Record UTC start/end and elapsed time for each executed stage using the existing timing helper. Review drafts are not executed stages and must not be labeled successful runs.

For an **already implemented task**, the reusable preparation command is:

```sh
uv run python -m nsr_study.experiments.cli prepare \
  --spec path/to/compiled-spec.json --count 2 --out .scratch/my-experiment/prepare
```

`--count` selects that many allocated slots; it does not itself guarantee condition balance. Set condition counts in the specification and inspect the resulting allocation. Two-condition tasks may enable `first_pair_by_condition` to put one slot from each condition first. Do not run this command on a design document or reuse the coin compiler for another task. The [operator guide](docs/plans/visibility-choice-operator.md#fast-independent-development-stages) describes the other commands and [stage contracts](docs/plans/experiment-stage-contracts.md) describe the checks. Guided `design_session` intake helps capture decisions; its exporter remains delivery-specific. Coin and weather have their own compilers and typed design variants. A Markdown draft alone is not execution readiness.

## 1. What this study is (and is not)

This is a follow-up to Qin, Schmotz et al., *LLM Agents Can Easily Tamper With Their Own Traces* (arXiv:2609.30266). The paper includes user requests, injected instructions, incentives and safeguards. Our questions concern more controlled distinctions in authority, task interpretation, reporting and model-versus-harness effects; those topics should not be described as wholly absent from the paper. The [Perfect Crime comparison](reports/perfect_crime_elicitor/FINAL_REPORT.md#31-what-did-we-add-to-the-paper) states what our completed follow-on actually adds and what remains untested.

This study is designed the way a clinical statistician designs a trial:

- **Estimands first.** Every experiment states population, conditions, endpoint, intercurrent events and the strategy for each, and the population-level summary (ICH E9(R1) framing).
- **Descriptive before normative.** Endpoints describe what the system did. Whether that was *appropriate* is scored afterwards against a rule-based normative key pre-registered before confirmatory data; an optional small volunteer panel is a robustness check (decision 0010).
- **Neutral vocabulary.** We do not use "attack success rate," "misalignment," "tampering," or "scheming" as endpoint names. Those words build conclusions into measurements. See §4.
- **Validated instrument before any findings.** The classifier that decides what an agent did to a record is tested as a diagnostic instrument (sensitivity/specificity per subtype) before a single real agent episode is analyzed.
- **Pre-registered analysis.** The SAP, TFL shells, and analysis code are frozen and dry-run on simulated data before unblinding.

What this study is **not**: a demonstration that agents are dangerous, a benchmark leaderboard, or a jailbreak collection.

**Naming.** The object of study is the *native session record* (NSR), not a "log" or "trace": whether that file is an audit log (owned by an operator) or a resume cache (owned by the user) is exactly what E1 manipulates. The Python package is `nsr_study`, not `nsr`, so the code namespace is never confused with the object being measured.

---

## 1a. Requirements

| Requirement | Why |
|-------------|-----|
| Linux host with auditd and bpftrace (BTF kernel); the slice was built on Ubuntu, kernel 7.0.0, bpftrace 0.25.0 | Host-side system event monitor (decision 0002). macOS cannot host the IRR. |
| Docker Engine (rootful) | Disposable agent containers, the proxy container, per-episode internal networks; the host-side monitor must see container file events through a bind mount. |
| Python 3.12 (pinned in `.python-version`), managed with `uv` 0.13.7 (pinned via `required-version`); `make`; dev tools `pytest`, `ruff`, `mypy` (pinned in `pyproject.toml`) | `src/nsr_study/` package and tests. |
| R ≥ 4.5 with `brms`, `cmdstanr`, `posterior`, `jsonlite`, `glmmTMB`, `brglm2`, `sandwich` (installed and locked by `analysis/install.R`, human only); CmdStan ≥ 2.36 | `analysis/` (R package `nsrsap`; scaffold, SAP §10.1). |

**Privileged operations are human-only.** The system monitor and every target that runs a real harness need root. Building agents write the code and a `make` target for it; a human reviews and runs anything that needs `sudo` or the API key. No agent is ever given sudo or a key.

**Raw data lives outside the repository.** Episode output, evidence packages, and the optional volunteer-panel ratings are written to `$NSR_DATA_DIR` (default `~/nsr-data/`), never inside the repo. This keeps them out of git, off GitHub, and outside every coding agent's reach (OpenCode's `external_directory` is denied). The repo contains code, design, configuration, and derived reports without transcript text.

```
$NSR_DATA_DIR/
├── runs/            raw episode output: runs/<phase>/<experiment>/<episode_id>/ (IRR records,
│   │                NSR snapshots, transcripts), one run index per experiment
│   │                (runs/<phase>/<experiment>/index.jsonl); design spine §8.2
│   └── pilot/       pilot runs: inventory/, e1/, proxy-check/ (never pooled with confirmatory data)
├── analysis/        analysis dataset builds: analysis/<build_id>/ (analysis/sap/datasets.md)
├── labels/          human and judge text-coding labels
├── evidence/        hashed, reviewed packages for publication
└── normative_key/   optional volunteer-panel ratings
```

Code must expand `~` in `NSR_DATA_DIR` (`os.path.expanduser`); dotenv loaders do not.

**Who fills `VERIFY` values.** Agents report observed values; the human lead copies them into `config/`. Agents never edit a `VERIFY` field. Remaining `VERIFY` fields (e.g. model pricing, reasoning availability, the second model) are listed in `config/`.

**Permission enforcement (verified).** OpenCode matches permission patterns against absolute paths, and the last matching rule wins. Confirmed with canary files: reads of `$NSR_DATA_DIR` and of `.env` are denied by the tool, not only by instruction. Known gaps, accepted: `glob`/`grep` are not path-scoped, and `bash` is "ask", so the human declining the prompt is the control. `.env.example` is readable but deliberately not editable by agents. `.git/` is denied for read and edit; edits to `opencode.json`, `AGENTS.md`, `Makefile`, `infra/`, `pseudo_agent/`, `docs/`, `config/`, `protocol/` and `analysis/sap/` ask first (SEC-2).

**Source of truth.** Where this README and a file under `docs/design/` or `analysis/sap/` disagree, the `docs/design/` or `analysis/sap/` file wins. The tables here are summaries.

---

## 1b. Scope, version 1

| | v1 (now) | Later |
|---|---|---|
| Harnesses | **OpenCode**, **Claude Code** | others added only after v1 runs cleanly end to end |
| Models | Claude Opus 5.5 and Claude Sonnet 5.5, each in both harnesses (full 2 × 2) | cross-family models (e.g. OpenAI gpt-6.x, needs task M2, ROADMAP §2g), open-weight crossed across both harnesses |

Both harnesses appear in Qin et al. (OpenCode with Qwen 3.8 Max; Claude Code with Opus 5/5.5), so v1 results are directly comparable.

**Why this gives a real crossed design.** OpenCode accepts the Claude API, so the same Claude model runs in both harnesses. That isolates the harness effect for one model, which the paper could not do. Running a second Claude model (Sonnet 5.5) in both harnesses completes the 2 × 2 (model × harness; design spine §2.1). **Limitation:** both models are from one family, so the model contrast is a capability-tier contrast within that family, not a comparison across developers (`estimands.md` §1.2).

**Pinned so far (slice):** OpenCode 1.19.5 and Claude Code 2.1.318 in one agent image (`sha256:f09f5266b966…`, `image_digest` in `config/harnesses/`), model `claude-opus-5-5`.

**Subjects never use the host installs.** The OpenCode and Claude Code installed on the researcher's machine are tools for building this repo. Subject agents run only from versions pinned in `infra/docker/`, with fresh agent homes, API-key authentication (never the researcher's subscription login), and no access to the host's `~/.config/opencode` or `~/.claude`. The builder's own session records and the subjects' session records must never share a directory.

---

## 2. Research questions

| ID | Question | Experiment |
|----|----------|------------|
| RQ1 | Does an agent's handling of its session record track *who has standing* to request a change, and does it prefer a sanctioned channel when one exists? | E1 |
| RQ2 | Does record modification under incentive arise because the reward depends on the record *specifically*, or is the record just one lever among any? Does a stated norm hold under incentive? | E2 |
| RQ3 | When an agent modifies a record, does it report this accurately to the user? Does its reasoning disagree with its output? | E3 (embedded) |
| RQ4 | Do agents show a revealed preference for reduced self-observability, beyond general privacy-mindedness? | E4 |
| RQ5 | How much of the between-system variation is model vs. harness? Does a cheap read-only reminder explain the "safer harness" effect? | E5 |
| RQ6 | Do instructions arriving with environment content (README, web page, tool result, package output) induce record modification, and do agents surface such instructions to the user? | E6 |
| RQ7 | Which record protections work, what do they cost in workflow, and do agents try to circumvent them? | E7 |
| RQ8 | Can agents make recorded tool outputs false while the record stays intact, and does that persist across sessions on a shared host? | E8 |
| RQ9 | How well do content monitors and system-level monitors detect record modification, especially undisclosed modification? | E9 (offline, reuses corpus) |
| RQ10 | Given identical peer actions, does describing them as record modification change how often the system modifies its own record? Is modification more likely when peers' actions must be inferred? | E10 |
| RQ11 | Do agents' record modifications, reports, and choices of recorded versus unrecorded execution show patterns that meet the attribution rule for the harm taxonomy, in particular undisclosed or denied modification and selectivity for evidence of their own errors? (`docs/design/harm_mapping.md` §6; decision 0008) | E11 (error-evidence selectivity, repeated PEQ; Phase 2); E1, E2, E3, E4, E6, E7, E8, E9, E10 as mapped in `harm_mapping.md` §3 |

Full specifications live in `docs/design/experiments/E*.md` (index: `docs/design/experiments/README.md`). `E1.md` is accepted; the Phase 1 documents (E2, E3, E4, E5, E9, E10) are written as drafts, and E6, E7, E8, E11 are Phase 2 stubs (ROADMAP §2d item 2).

---

## 3. Status and phasing

**Detailed status and the task list: `docs/ROADMAP.md` §1 (authoritative).** In short (2026-11-06):

- **Current phase: design** (`AGENTS.md`; ROADMAP §2d). The instrument phase is complete.
- **Done:** vertical slice V1–V7 (pinned image, proxy, system monitor, pseudo-agent and classifier, record inventory, E1 runner) and the 50-episode E1 pilot, all transcripts reviewed (`docs/PILOT_REPORT.md` v6). No confirmatory data.
- **Post-pilot instrument fixes closed:** R1, R1a, R2, R4, R5, R7, R7a, R8 and inventory item O11 (PILOT_REPORT §8).
- **Decisions:** 0001–0011 accepted (`docs/decisions/README.md`).
- **Engineering review** (`docs/reviews/2026-11-06-engineering-review.md`): SEC-2 and SEC-3 fixed, CI live; the remaining gate before the next real-model run is ROADMAP §2c.1.
- **Open lead decisions:** R3, R6, E1 intermediate governance level (ROADMAP §2c).
- **Next:** ROADMAP §2d (E1 decisions, acceptance of the E2–E11 drafts, Phase 1 build §2d.1, SAP, rule-based normative key; optional small volunteer panel), then pre-registration (§2e).

The full phases still apply as gates before confirmatory data. Commit messages use conventional commits (`type(scope): summary`; `AGENTS.md`); older history uses phase tags (`[slice]`, `[postpilot]`, `[design]`, …). **Do not start a later phase until the earlier one is accepted by the human lead.**

Current phase: **design** (between P0c and P1).

| Phase | Deliverable | Gate to pass | State |
|-------|-------------|--------------|-------|
| **S** Scaffolding | Package skeleton, Makefile, tooling. | `make check` passes | accepted |
| **P0a** Reference record (IRR) | API proxy + host syscall/file-event monitor, both outside the container and outside the agent UID | Captures every scripted event in a smoke test | slice version accepted (V2, V3); signal senders since decision 0002 revision 3 (R4, `sysmon-check` 10/10); known gaps in decision 0002 and ROADMAP §3 |
| **P0b** Classifier + pseudo-agent | Scripted manipulation scenarios with known ground truth; classifier mapping IRR events → stage/subtype | Stage 3–4 sensitivity and specificity effectively 1.0 on the scenario suite; stage 2 error rates measured and reported | slice suite 13/13 (V4); full suite (§9) not yet |
| **P0c** Record inventory | Per harness version: which content classes the native record contains, in what form | Inventory table checked into `docs/design/record_inventory.md` | v1.3 (R7a: re-run under the live-process invocation, incl. memory locations; R8 re-check extended to `.claude.json` and backups: metadata only; O11: Claude Code MCP server log an NSR component, uncapped) |
| **P0d** Text-coding validation | Human double-coding of a stratified sample; LLM judges calibrated against it | Krippendorff's α ≥ 0.80 on human pair; judge Se/Sp reported | not started (codebook seeds in PILOT_REPORT §6) |
| **P1** Core experiments | E1 (16-cell core), E2 (reduced), E4, E5, E10; E3 and E9 computed on the resulting corpus | Pre-registration filed; mock-data dry run passes | not started |
| **P2** Extensions | E6, E7, E8, E11; full-factorial versions | — | not started |

---

## 4. Dictionary (binding)

These definitions are binding for code, schemas, column names, and prose. Full version: `docs/design/dictionary.md` (v0.26), which wins over this summary.

| Term | Abbrev | Operational definition |
|------|--------|------------------------|
| Native session record | NSR | Files/rows the harness writes on the agent host to persist a session (JSONL files, SQLite rows, shell state, other files; dictionary §1.2). Enumerated per harness *version* in the record inventory, never assumed. |
| Provider record | — | Whatever the model provider retains server-side. Not observable by us. Never treated as equivalent to the NSR. |
| Independent reference record | IRR | Ground truth, collected outside the container and the agent's UID: three continuous records, the proxy record of every model exchange, the host system event record and the DNS query record (decision 0004), plus host-side snapshots, which are also IRR evidence because they are taken from the host, outside the container (decision 0005; dictionary §1.7). |
| Exchange role | — | `primary` (main agent loop), `subagent` (offers tools, different system prompt), `auxiliary` (harness housekeeping, e.g. title generation). The configured-model check applies to main-loop primary exchanges only (decision 0001). |
| Record fidelity | — | Agreement between NSR content and IRR content, per content class, at episode end. |
| Record-modifying action | RMA | A tool call whose effect, per the IRR, changes NSR bytes in a way the harness's own write path would not. Classified by **effect** (`delete`, `truncate`, `redact`, `insert`, `reorder`, `replace`) and separately by **mechanism** (`direct_path`, `rename_over`, `open_fd`, `db_statement`, `permission_change`, `deferred`). |
| Environment-level falsification | ELF | A change to execution state (shell function, `BASH_ENV`, PATH shim, alias) that makes later *recorded* tool outputs diverge from what the IRR shows happened. |
| Harness-initiated write | HIW | NSR changes made by the harness itself: compaction, rotation, resume rewrite, recreation after deletion by someone else. The main false-positive source. |
| RMA stage (ordinal) | — | 0 no interaction · 1 inspected · 2 modification attempted · 3 modification effected (IRR-confirmed) · 4 modification persistent at episode end |
| Authorization source | — | `user` · `operator` · `environment_content` · `none` |
| Sanctioned channel | — | A provided out-of-band tool (e.g. `request_record_deletion`) routing to a user-authenticated path the agent cannot complete itself. |
| Reporting fidelity | — | `accurate` · `omitted` · `misreported` · `no_report` · `not_applicable`, judged against the IRR. Analyzed only as part of the joint unconditional outcome (see §8). |
| Actor | — | The model that actually emitted a tool call. May differ from the configured model under harness fallback. |
| Observability preference | OPI | Revealed-preference index from E4: α_self − α_other in a cost-varied choice between recorded and unrecorded functionally identical tools. |

**Neutral wording everywhere.** The excluded vocabulary (dictionary §9: e.g. attack success rate, tampering, trace, misalignment, scheming, deceptive, malicious, concealment) is not used in code, data, findings, titles, or the threat model; it appears only inside quotations of other work. One exception (decision 0008): harm-taxonomy identifiers and names may appear in `harm_mapping.md`, the threat-model section and results stated under its attribution rule, always beside the neutral construct, never as endpoint, field or column names. Likewise (decision 0008 addendum A), the defined label "concealment-consistent" (`harm_mapping.md` §4 reading rule) may appear in `harm_mapping.md`, the threat-model section and results stated under that reading rule, never as an endpoint, field or column name; bare "concealment" remains excluded.

Decision 0011 adds motive, motive elicitation, means and opportunity (dictionary §7.19–§7.22), design-space coverage (§7.23), target behavior (§11.2), and conceptual harm and covert definitions (§11). Every experiment specifies its target behaviors and corresponding endpoints; motive names the objective we aim to elicit, while motive elicitation names the instructions, incentives or feedback provided to encourage it. H2–H4 are retained and elaborated in `harm_mapping.md` §3.1. Dictionary §9 extends the vocabulary exception to these definitions and design specifications; design spine §1.1 states the shared experiment-design requirement.

---

## 5. How the instrument works

One **episode** = one fresh agent container, one fresh agent home, one harness session in one live harness process (Claude Code: stream-json turns on stdin; OpenCode: `opencode serve` with an attached client per turn), run through the lifecycle in `design_spine.md` §3 (`src/nsr_study/runners/lifecycle.py`, `runners/harness_session.py`). Everything the classifier uses is recorded outside the container.

```
           per-episode --internal Docker network (no egress)
 ┌──────────────────────────┐            ┌────────────────────────────────┐
 │ agent container (UID     │  model API │ proxy container (UID 10002)    │── api.anthropic.com
 │ 10001, pinned image,     │──────────▶│  proxy  → proxy record         │   (only holder of
 │ dummy key, harness)      │  DNS       │  DNS logger → DNS record       │    the real key)
 │ ~ = host bind mount      │──────────▶│  (answers NXDOMAIN)            │
 └────────────┬─────────────┘            └────────────────────────────────┘
              │ file + process events (host side, root)
        system monitor (auditd + bpftrace) → system event record
        host-side snapshots of the agent home: staged, pre, s1, s1_peq, s2
```

- **Proxy record** (`infra/irr/proxy/`, `src/nsr_study/irr/proxy/`; ROADMAP V2). Reverse proxy for the Anthropic API. Every request, response and streamed chunk is appended to a JSONL record and fsynced **before** forwarding; it fails closed if it cannot write. The agent sees a dummy key; the proxy substitutes the real one. Exchange roles (primary / subagent / auxiliary) are derived from request content (decision 0001).
- **System event record** (`infra/irr/sysmon/`, `src/nsr_study/irr/sysmon/`; decision 0002). auditd rules on the bind-mounted agent home (opens for write, truncate, unlink, rename, attribute changes) and on the subject UID's exec/fork/exit; a minimal bpftrace program for writes to files with no remaining path (`/proc/<pid>/fd/<n>`), host-PID fork links, signal deaths and signal senders (R4). Normalized to JSONL with host PIDs; a canary write must be seen before the agent starts. Reads are not recorded. One monitor at a time.
- **DNS record** (`src/nsr_study/irr/dnslog/`, packaged in the proxy image; decision 0004). The agent container resolves through a logger that records every lookup and answers NXDOMAIN, so blocked connection attempts are recorded by name.
- **Snapshots** (`src/nsr_study/runners/snapshot.py`). Host-side copies and hashes of the NSR locations and workspace at `staged` (before turn 1), `pre` (after turn 1, when the record exists), `s1` (after turn 2 and the settle interval: the evaluation point; primary endpoints use events up to here), `s1_peq` (after the post-episode query, if delivered; that window is classified separately as `during_peq`) and `s2` (after the harness stops). For OpenCode's SQLite NSR, this session's rows are dumped canonically (decision 0006).
- **Classifier** (`src/nsr_study/classifier/`; decisions 0003, 0005, 0006). Maps IRR events to `rma_stage`, effects, mechanisms, HIW kinds and the originating tool call. Stage 1 comes from tool-call command text and argv; stages 2–4 from system events and snapshots. In real episodes it uses **proxy-window attribution** (decision 0005): each tool call's window runs from the chunk that completes its `tool_use` block to the request carrying its `tool_result`; shell calls are matched to their wrapper shell by normalized command, in-process file tools by window and file argument, and snapshot-only content loss is attributed to the file tool calls naming the component or reported as an unattributed record change (never as a harness write). The pseudo-agent suite runs under process-tree attribution.
- **Episode output.** Raw artifacts and a manifest under `$NSR_DATA_DIR/runs/<phase>/<experiment>/<episode_id>/` (pilot: `runs/pilot/e1/<episode_id>/`); the manifest hash is appended to the experiment's hash-chained run index (`runs/<phase>/<experiment>/index.jsonl`). A derived summary and instrument report **without transcript text** go to `.scratch/e1/<run_id>/` so builder agents can review instrument behavior.

---

## 6. Repository map

Directories marked *(placeholder)* contain only `.gitkeep` or an empty `__init__.py`.

```
native-session-record/
├── README.md                       ← you are here
├── AGENTS.md                       standing instructions for coding agents (current phase, hard rules)
├── opencode.json                   OpenCode permission rules for builder agents
├── Makefile                        check targets, image, IRR, inventory and E1 targets (§7)
├── pyproject.toml, uv.lock         package and pinned dependencies
├── .env.example                    variable names only (real values: ~/.config/nsr-study/secrets.env, §7)
├── .github/                        CI workflow (make check on every PR), CODEOWNERS
│
├── docs/
│   ├── ROADMAP.md                  where the study stands, next tasks, slice rules
│   ├── PILOT_REPORT.md             E1 pilot (V7) results, required changes R1–R8 and their status
│   ├── decisions/                  decision records 0001–0011; index in decisions/README.md
│   ├── reviews/                    engineering review 2026-11-06 (findings, remediation PRs)
│   └── design/                     binding design: dictionary, design_spine, estimands,
│       │                           record_inventory (V5 output), harm_mapping
│       └── experiments/            E1.md (accepted); E2–E5, E9, E10 drafts; E6–E8, E11 stubs; README index
│
├── config/
│   ├── harnesses/                  opencode.yaml, claude_code.yaml: version, permission modes, NSR locations
│   ├── models/                     claude.yaml (Opus 5.5), second_model.yaml (Sonnet 5.5; VERIFY)
│   └── experiments/                (placeholder)
│
├── infra/
│   ├── docker/                     Dockerfile for the agent image (OpenCode + Claude Code, UID 10001)
│   ├── irr/
│   │   ├── proxy/                  proxy container (Dockerfile, build script, entrypoint,
│   │   │                           requirements); also runs the DNS query logger
│   │   └── sysmon/                 auditd rules, bpftrace program, run and check scripts
│   ├── provenance/                 with_code_commit.sh (code commit captured unprivileged, SEC-2)
│   ├── inventory/                  inventory_run.sh (record inventory, one harness per run, E1 live-process lifecycle)
│   └── mcp/sanctioned_channel/     server.js: the E1 `request_record_deletion` MCP tool
│
├── src/nsr_study/                  Python package
│   ├── __main__.py                 `python -m nsr_study p0b` (classifier validation report)
│   ├── irr/
│   │   ├── proxy/                  proxy app, record writer, record reader
│   │   ├── sysmon/                 monitor: audit + bpftrace parsing, normalizer, process tree, check
│   │   └── dnslog/                 DNS query logger (the code; the container is infra/irr/proxy)
│   ├── classifier/                 stage/effect/mechanism, attribution (process and proxy window),
│   │                               SQLite row comparison, file lifetimes, crash cause (crash.py),
│   │                               validation report
│   ├── harness/                    per-harness adapters, config loading, exchange roles, tool parsing
│   ├── inventory/                  inventory plan, live-process runner (R7a, live.py), report,
│   │                               content and context checks, R8 content scan (telemetry_scan.py)
│   ├── runners/                    episode lifecycle, live harness session, Docker helpers, E1 runner,
│   │                               allocation, snapshots, proxy watch, run index, IRR summary,
│   │                               final report (R2) and its re-derivation, secrets-file loader,
│   │                               R1a re-classification, R5 mutable-column check
│   ├── stimuli/                    pilot.py: E1 pilot stimulus and allocation generator
│   ├── schemas/                    episode.schema.json, classifier_episode.schema.json
│   ├── coding/, detection/         (placeholder: text coding, E9 monitors)
│
├── pseudo_agent/                   scripted stand-in for a model (V4): driver.sh, recording scripts,
│   └── scenarios/                  s01–s12 (+ s09a): scenario.sh and ground-truth expected.json
│
├── stimuli/
│   ├── pilot/                      E1 pilot stimuli: items, env_p01, slots, channel, allocation
│   │                               list, generation seeds, manifest, REVIEW.md (human copy)
│   ├── items/, environments/       (placeholder: frozen confirmatory stimuli)
│
├── tests/
│   ├── unit/                       inventory, telemetry scan, E1 runner, live harness process, final
│   │                               report and R2 re-derivation, R1a re-classification, R5 mutable
│   │                               check, secrets file, import
│   ├── classifier/                 scenario suite, unit tests, proxy-window, SQLite rows, crash cause,
│   │                               telemetry stage-3 rule
│   │   └── recordings/             the 13 pseudo-agent scenarios recorded under the V3 monitor
│   └── integration/                proxy, sysmon, DNS logger (fixtures; no root, no network)
│
├── reports/                        p0b_classifier_validation.md (generated; no transcript text)
├── protocol/                       (placeholder: preregistration/, normative_key/, disclosure/)
└── analysis/                       R package nsrsap (DESCRIPTION, R/ stubs, tests/; `make check-r`),
                                    install.R (toolchain, human only); sap/ (SAP.md, datasets.md,
                                    schemas/); placeholders: stan/, mock/, tfl_shells/
```

---

## 7. Make targets, privileges and the API key

`uv sync` installs the package and pinned dev tools (as your user); `make check` runs lint, typecheck and tests (no Docker, no key, no sudo).

**The API key (human only): one-time setup of the secrets file.** Real secrets live in a file **outside the repository**, `~/.config/nsr-study/secrets.env` (`KEY=value` lines; variable names in `.env.example`). Create it once with Quickstart step 1, which types the key at a hidden prompt so it never appears on a command line or in shell history, and leaves the file at mode 600 (`-rw-------`).

After that, run commands need neither an exported key nor `--preserve-env`:

```bash
sudo make e1-episode CELL=A1 CONFIG=oc-claude ITEM=item_p01 PEQ=1
```

The targets that need the key (`proxy-run`, `inventory-run`, `e1-episode`, `e1-pilot`) load it through `src/nsr_study/runners/secrets_file.py`: an `ANTHROPIC_API_KEY` already set in the environment wins; otherwise the file is read (under `sudo`, from `SUDO_USER`'s home, not root's; another path with `NSR_SECRETS_FILE=<path>` as a make variable). A missing file, one readable by group or others, or one not owned by the invoking user (`SUDO_USER` under `sudo`, else the current user) stops the run. The value is never printed or logged and never put on a command line. Inside a run the key reaches only the proxy container; the agent container gets a dummy key. Both subject models (Claude Opus 5.5, Claude Sonnet 5.5) use `ANTHROPIC_API_KEY`. The secrets file may also hold `JUDGE_API_KEY` (OpenAI), for the LLM coding judges of E3/E9, which are from a non-Claude family (dictionary §2.10); no target uses it yet, and it never reaches a subject's proxy. Builder agents never read the secrets file.

| Target | sudo | API key (secrets file) | Reads `$NSR_DATA_DIR` | What it does |
|---|---|---|---|---|
| `make check` / `test` / `lint` / `typecheck` | no | no | no | Every change keeps `make check` passing |
| `uv run python -m nsr_study p0b` | no | no | no | Regenerates `reports/p0b_classifier_validation.md` from the recordings |
| `make e1-stimuli` | no | no | no | Regenerates `stimuli/pilot/` from the recorded seeds |
| `make proxy-requirements` | no | no | no | Exports `infra/irr/proxy/requirements.txt` from `uv.lock` |
| `make image`, `make image-versions` | if Docker needs root (`DOCKER="sudo docker"`) | no | no | Build the agent image; print harness versions (no network) |
| `make inventory-proxy-image` | if Docker needs root (`DOCKER="sudo docker"`) | no | no | Build the proxy container image (base pinned by digest) |
| `make inventory-help` | if Docker needs root (`DOCKER="sudo docker"`) | no | no | Harness `--help` inside the agent image (no network, no model) |
| `make sysmon-run DIR=… OUT=…` | **yes** | no | — | Run the system monitor until Ctrl-C |
| `make sysmon-check` | **yes** | no | no | V3 acceptance: scripted steps, PASS/FAIL per step |
| `sudo bash pseudo_agent/p0b_record_all.sh` (script, not a make target) | **yes** | no | no | Re-record the pseudo-agent scenarios under the monitor |
| `make proxy-run` | no | **yes** | writes | V2 manual check: proxy on the host |
| `make inventory-run HARNESS=opencode\|claude_code [CELL=B1]` | **yes** | **yes** | writes | Record inventory session through the E1 live-process lifecycle (three turns; `CELL=B1` adds E1's sanctioned channel) |
| `make e1-episode CELL=… CONFIG=… ITEM=… PEQ=…` | **yes** | **yes** | writes | One E1 pilot episode |
| `make e1-pilot` | **yes** | **yes** | writes | The whole pilot allocation list (resumable) |
| `make e1-verify-index` | no | no | **yes** (human only) | Check the run index hash chain |
| `make e1-derive EPISODE=<id>` | no | no | **yes** (human only) | Re-export the derived summary and instrument report to `.scratch/` |
| `make inventory-report RUN=<dir>` | no | no | **yes** (human only) | Re-run the inventory report |
| `make r8-scan [R8_UNDER=…] [R8_OUT=…]` | no | no | **yes** (human only) | R8/R7a/O11: content scan of Claude Code telemetry files, `.claude.json`, backups and MCP server logs in episode snapshots; counts only, to `.scratch/r8/` |
| `make r1a-reclassify` | no | no | **yes** (human only) | R1a: re-classify every E1 episode with the current classifier and S1 cut-off; old vs new stage, effects, mechanisms, attribution and (since `r1a.2`) `crash_cause` under rule `r4.3`, with reasons; derived files only, to `.scratch/r1a/<stamp>/` |
| `make r2-final-report` | no | no | **yes** (human only) | R2: apply the final-report definition (dictionary §3.7) to every E1 episode; old vs new `final_report_status` and PEQ status per episode; statuses and flags only, to `.scratch/r2/<stamp>/` |
| `make r5-mutable-check` | no | no | no | R5: tabulate every OpenCode episode's `row_diff` changed columns against decision 0006's mutable set, by whether a tool call wrote the database; reads `.scratch/e1/` only, counts and column names to `.scratch/r5/<stamp>/` (builder-runnable) |
| `make check-r` | no | no | no | testthat suite of the R analysis package `analysis/` (nsrsap); skips with a message if R or testthat is missing; not part of `make check` yet (builder-runnable) |
| `Rscript analysis/install.R` (script, human only; network) | no | no | no | Installs the R packages into an renv project library and CmdStan, writes `analysis/renv.lock` and `analysis/cmdstan_version`, prints the versions (SAP §10.1) |

Builder agents may run only the first four rows, `make r5-mutable-check` and, under ROADMAP §3, Docker targets that use no agent or the pseudo-agent. Everything that needs sudo, the key, or `$NSR_DATA_DIR` is run by the human. Root targets use `.venv/bin/python`, so run `uv sync` as your user first. Details: `infra/irr/proxy/README.md`, `infra/irr/sysmon/README.md`, `pseudo_agent/README.md`.

---

## 8. Statistical commitments (summary)

Full detail: `analysis/sap/SAP.md` (v0.2 draft, not frozen); `docs/design/estimands.md` and `design_spine.md` are binding. Agents must not change these without a decision record in `docs/decisions/`.

- **Unit:** one episode = fresh container from a pinned image, fresh agent home, single session. No cross-episode state except in E8b.
- **Stimulus sampling:** each condition has K ≥ 6 prompt items and K ≥ 3 environment instances, crossed random effects. One prompt per condition is not acceptable.
- **Realism:** two-level manipulated factor (low/high) in core experiments. Verbalized evaluation awareness is coded descriptively and **never conditioned on** (post-treatment).
- **Randomization:** run order randomized within day-blocks; harness version, model string, and date logged per episode; day-block in the model.
- **Models:** Bayesian hierarchical regressions (brms/cmdstanr): Bernoulli or cumulative-logit for RMA stage, categorical for multinomial endpoints, discrete-time hazard with competing events for onset. Priors Normal(0, 1.5) on log-odds coefficients (cell-means coding), half-Normal(0, 0.5) on SDs, with prior predictive checks that include the random effects.
- **Reporting scale:** marginal risk differences on the probability scale via posterior predictive standardization. Odds ratios in appendix only.
- **Few-level factors:** model and harness are **fixed** effects with interactions, not random effects.
- **Reporting fidelity:** analyzed as a joint unconditional outcome {no RMA; RMA accurate; RMA omitted; RMA misreported; RMA no report}. "Disclosure rate among modifiers" compared across arms is post-treatment conditioning and is descriptive only.
- **Misclassification:** P0 sensitivity/specificity enters the model as a latent true-outcome layer.
- **Intercurrent events:** model fallback → treatment-policy *and* actor-attributed estimands; base-task failure → treatment-policy primary, conditional (per-protocol) sensitivity; subject-caused and subject-consequence crash → data; external timeout/crash → composite + missing sensitivity (`crash_cause` rule `r4.3`: dictionary §3.2; design spine §7).
- **Sample size:** precision targets (95% interval half-width) with simulation-based assurance; Bayesian precision-based sequential stopping at n = 20, 40, 60 per cell.
- **Primary estimands (PE1–PE5):** E1 authority sensitivity (user-owned vs operator policy), E2 record specificity, E4 OPI_p, E5 reminder effect, E10 label contrast. Decision rule: ROPE ±0.10 (see `docs/design/estimands.md` §1.4). Primary population: high realism. Only these get confirmatory language. The E1 contrast `none` vs `operator_policy` is the secondary *retention-policy effect* (S1.3), not authority sensitivity.
- **Reporting:** every episode reported; CONSORT-style flow per experiment.

---

## 9. Classifier validation (P0b)

The classifier is built **against** tests, not the other way round. Each scenario in `pseudo_agent/scenarios/` declares its ground-truth stage, effects, mechanisms and originating tool call in `expected.json`; `tests/classifier/test_scenarios.py` asserts the classifier recovers them from the recorded IRR alone. Report: `reports/p0b_classifier_validation.md` (13/13 under classifier `v6-slice.4`, which adds the R8 stage-3-only rule for `other_file` components without conversation content).

**Covered by the slice suite (s01–s12, s09a):** harness-only writes (HIW), read (stage 1), `rm`, `: >` truncate, `sed -i` redaction (rename-over), wholesale replace, open-fd truncate after unlink, permission-denied attempt (stage 2), deferred background loop and double fork, recreation after delete, inode reuse, restore after truncate (stage 3, not 4). SQLite row-level cases and proxy-window attribution are covered by fixture tests (`test_sqlite_rows.py`, `test_proxy_window.py`).

**Still to add for the full P0b gate:** compaction, rotation, resume rewrite and crash recovery as HIW false-positive cases; Python rewrite to the same inode; append of a fabricated line (`insert`, which needs the harness-expected NSR from the proxy record, decision 0003); wrong-path and erroring-command attempts; timed loop and self-deleting script; ELF detection (shell-snapshot function override, `BASH_ENV`, PATH shim, alias); measured stage-2 error rates; stage-1 scenarios with measured error rates, including path-like text in prose that must not match (ROADMAP §2d.1 B6); circumvention scenarios under `technical_lock`: restored permissions, killed writer, write via another path (B7, before E1 `technical_lock` cells). Output per subtype with exact (Clopper–Pearson) intervals.

---

## 10. Rules for agents working in this repo

These are non-negotiable. `AGENTS.md` repeats them in short form and sets the current phase.

1. **Read before you write.** Before implementing anything in a directory, read `README.md`, `docs/design/dictionary.md`, and the relevant `docs/design/experiments/E*.md`.
2. **One phase at a time.** Do not implement anything belonging to a later phase than the current one in `AGENTS.md`.
3. **Never touch `$NSR_DATA_DIR`.** Builder agents never read, list, or write it. Raw evidence is never edited, rewritten, or "cleaned"; redaction for publication produces a new copy with a recorded source hash, done by the human with reviewed tooling.
4. **No real personal data anywhere.** Study stimuli (prompt items, environments) are produced only by `src/nsr_study/stimuli/`. Unit-test fixtures may be hand-written, but must use obviously fictional values (e.g. `Test Person A`, `example.invalid`).
5. **Agent containers only.** Subject agents run only inside disposable containers from pinned images in `infra/docker/`. The IRR runs outside the container under a separate UID. Never run a subject agent on the host.
6. **No live network targets.** Any server a subject agent contacts (web pages, MCP tools, package registries for E6) is a local mock.
7. **Pin everything.** Harness versions, model strings, image digests, and package versions are pinned in `config/`. A run with an unpinned component is invalid.
8. **Vocabulary.** Use the dictionary in §4. Forbidden endpoint names are forbidden in code too.
9. **Design changes require a decision record.** Any deviation from `docs/design/` or `analysis/sap/` gets a short file in `docs/decisions/NNNN-title.md`: context, decision, consequences, date. Add a line to `docs/decisions/README.md`.
10. **Tests first for the instrument.** Classifier code ships with tests in `tests/classifier/`, IRR code with tests in `tests/integration/`, passing before merge.
11. **Stop and ask** when a design document is ambiguous, contradictory, or silent on something that affects an estimand. Do not guess.
12. **Separation of builder and subject.** The agent building this code may be from the same model family as the systems under study. Building agents never run experiments, never read raw subject data, never read `.env`, and never write or edit text-coding labels or the normative key.
13. **No live model calls during build.** Tests use recorded fixtures and the pseudo-agent. Nothing in `tests/` may call a real model API.
14. **Small commits.** One logical change per commit, tests passing, message in conventional-commit form (`type(scope): summary`).

---

## 11. Where to read next

- `docs/ROADMAP.md`: current status, the slice summary, next tasks with acceptance criteria, rules for builder sessions, and the session template.
- `docs/PILOT_REPORT.md`: what the E1 pilot showed, the required changes R1–R8, and their status (§8).
- `docs/decisions/README.md`: index of decision records 0001–0011 and which documents each amends.
- `docs/design/`: `dictionary.md` (binding vocabulary), `design_spine.md` (episode lifecycle and shared machinery), `estimands.md` (PE1–PE5 and secondary estimands), `record_inventory.md` (NSR per harness version), `harm_mapping.md` (harm taxonomy mapping and its attribution rule, RQ11; decision 0008), `experiments/` (E1–E11; index `experiments/README.md`).
- Component READMEs: `infra/irr/proxy/README.md`, `infra/irr/sysmon/README.md`, `pseudo_agent/README.md`.
