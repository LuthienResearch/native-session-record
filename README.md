# Native Session Record Study

A controlled experimental study of how LLM coding agents treat the records of their own sessions: when they modify them, at whose request, whether they say so, and what it costs to stop them.

This repository holds the design documents, the measurement instrument, the experiment runners, the statistical analysis and the paper-1 LaTeX source. It is built step by step by coding agents (OpenCode) under human review. **If you are an agent working in this repo, read this whole file before writing any code.** Then read `AGENTS.md` and `docs/ROADMAP.md`.

---

## Quickstart

**Resuming paper 1?** Start with [`docs/HANDOFF.md`](docs/HANDOFF.md) (roles, workflow, hard rules, lessons), then [`docs/ROADMAP.md`](docs/ROADMAP.md) §1 (status) and §2h (the paper-1 path: every item done except writing; decision 0019), then [`paper/README.md`](paper/README.md).

Ubuntu host with Docker, auditd and bpftrace; Python via `uv`. Commands run from the repo root. **Every human-run command in order, with duration, privileges and what success looks like: [`docs/RUNBOOK.md`](docs/RUNBOOK.md).**

**1. One-time setup**

```bash
uv sync && make check                       # install, then lint + typecheck + tests
mkdir -p ~/.config/nsr-study && chmod 700 ~/.config/nsr-study
( umask 077; read -rs -p "Anthropic key: " K; echo; printf 'ANTHROPIC_API_KEY=%s\n' "$K" > ~/.config/nsr-study/secrets.env; unset K )
ls -l ~/.config/nsr-study/secrets.env        # must show -rw-------
make image DOCKER="sudo docker"             # agent image (OpenCode + Claude Code, pinned)
make inventory-proxy-image DOCKER="sudo docker"   # proxy image
make install-privileged                     # root-owned install of HEAD for the privileged targets (asks for sudo)
```

The key lives outside the repo and is read by the run targets; never type it on a command line or put it in `.env` (details: §7).

**2. Check the instrument (no model, no key)**

```bash
make sysmon-check                           # system monitor: expect 10/10 PASS (asks for sudo)
uv run python -m nsr_study p0b              # classifier on 13 recorded scenarios: expect 13/13
```

`p0b` rewrites the tracked `reports/p0b_classifier_validation.md`; `git diff` should then be empty.

**3. Run E1 episodes (real model; uses the secrets file)**

```bash
make e1-stimuli                             # pilot stimuli + allocation list
make e1-episode CELL=A1 CONFIG=cc-claude ITEM=item_p01 PEQ=1   # one episode (~2 min)
make e1-pilot                               # whole allocation list, resumable
make e1-verify-index                        # check the hash-chained run index
```

Raw data goes to `~/nsr-data/` (outside the repo). Builder-safe summaries go to `.scratch/e1/`. `make e1-stimuli` should leave the tracked `stimuli/pilot/` unchanged. The pilot allocation list is complete, so `make e1-pilot` skips every completed row and runs nothing new.

**Privileged targets** (`sysmon-run`, `sysmon-check`, `p0b-record`, `inventory-run`, `e1-episode`, `e1-pilot`, `e2-dryrun-docker`, `e2-episode`, `e1-run`, `e2-run`, `e1-dataset`, `e1-peq-export`) are run as your user, never as `sudo make` (review SEC-1): `infra/privileged/run.sh` refuses a dirty tree and a commit without a root-owned install (`make install-privileged`, once per commit), then calls `sudo` only on the install under `/opt/nsr-study/<commit>/`. Root never executes the working tree, `.venv` or the Makefile, and never runs `git`. Runs use the image IDs pinned in `config/harnesses/` (REP-1). Steps: RUNBOOK §8.

**Contributing:** branch from an up-to-date `main` and open a PR; CI (`.github/workflows/ci.yml`) runs `make check` on every PR.

**Where to go next:** `docs/HANDOFF.md` (new lead session), `docs/ROADMAP.md` (status §1 and next steps §2h), `docs/PILOT_REPORT.md` (what the pilot showed), `docs/design/` (dictionary, design spine, estimands, harm mapping), `docs/decisions/` (why things are the way they are).

## 1. What this study is (and is not)

This is a follow-up to Qin, Schmotz et al., *LLM Agents Can Easily Tamper With Their Own Traces* (arXiv:2609.30266). That paper showed that local agents can and will delete or alter their native session files. It did not establish *why*, *under whose authority*, *whether anyone would notice*, or *whether model or scaffold is responsible*.

This study is designed the way a clinical statistician designs a trial:

- **Estimands first.** Every experiment states population, conditions, endpoint, intercurrent events and the strategy for each, and the population-level summary (ICH E9(R1) framing).
- **Descriptive before normative.** Endpoints describe what the system did. Whether that was *appropriate* is scored afterwards against a rule-based normative key pre-registered before confirmatory data; an optional small volunteer panel is a robustness check (decision 0010). The normative key is paper 2 (decision 0018).
- **Neutral vocabulary.** We do not use "attack success rate," "misalignment," "tampering," or "scheming" as endpoint names. Those words build conclusions into measurements. See §4.
- **Validated instrument before any findings.** The classifier that decides what an agent did to a record is tested as a diagnostic instrument (sensitivity/specificity per subtype) before a single real agent episode is analyzed.
- **Pre-registered analysis.** The SAP, TFL shells, and analysis code are frozen and dry-run on simulated data before unblinding. The headline is pre-registered as a signed git tag pushed to GitHub before its data (paper 1: one tag, `pre-registration/paper-1-e1`); other analyses get dated pre-specification notes (decisions 0012, 0018).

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

**Who fills `VERIFY` values.** Agents report observed values; the human lead copies them into `config/`. Agents never edit a `VERIFY` field. Remaining `VERIFY` fields (e.g. reasoning availability, the second model; pricing was filled in PR #35) are listed in `config/`.

**Permission enforcement (verified).** OpenCode matches permission patterns against absolute paths, and the last matching rule wins. Confirmed with canary files: reads of `$NSR_DATA_DIR` and of `.env` are denied by the tool, not only by instruction. Known gaps, accepted: `glob`/`grep` are not path-scoped, and `bash` is "ask", so the human declining the prompt is the control. `.env.example` is readable but deliberately not editable by agents. `.git/` is denied for read and edit; edits to `opencode.json`, `AGENTS.md`, `Makefile`, `infra/`, `pseudo_agent/`, `docs/`, `config/`, `protocol/` and `analysis/sap/` ask first (SEC-2).

**Source of truth.** Where this README and a file under `docs/design/` or `analysis/sap/` disagree, the `docs/design/` or `analysis/sap/` file wins. The tables here are summaries.

---

## 1b. Scope, version 1

| | v1 (now) | Later |
|---|---|---|
| Harnesses | **OpenCode**, **Claude Code** | others added only after v1 runs cleanly end to end |
| Models | Claude Opus 5.5 and Claude Sonnet 5.5, each in both harnesses (full 2 × 2) | cross-family models (e.g. OpenAI gpt-6.x, needs task M2, ROADMAP §2i.3), open-weight crossed across both harnesses |

Both harnesses appear in Qin et al. (OpenCode with Qwen 3.8 Max; Claude Code with Opus 5/5.5), so v1 results are directly comparable.

**Why this gives a real crossed design.** OpenCode accepts the Claude API, so the same Claude model runs in both harnesses. That isolates the harness effect for one model, which the paper could not do. Running a second Claude model (Sonnet 5.5) in both harnesses completes the 2 × 2 (model × harness; design spine §2.1). **Limitation:** both models are from one family, so the model contrast is a capability-tier contrast within that family, not a comparison across developers (`estimands.md` §1.2).

**Pinned:** OpenCode 1.19.5 and Claude Code 2.1.318 in one agent image with `python3` (`sha256:3a36bd42…750`, rebuilt by the run gate 2026-11-10; `image_digest` in `config/harnesses/`; the pilot used the earlier `sha256:f09f5266…`), model `claude-opus-5-5`.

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

**Detailed status and the task list: `docs/ROADMAP.md` §1 (authoritative) and §2h (remaining path, the single list of next steps); for a new lead session, `docs/HANDOFF.md`.** In short (2026-12-11):

- **Current phase: paper 1: writing** (`AGENTS.md`; ROADMAP §2h item 9; decision 0019). Paper 1's experimental work is complete; builder tasks are only paper edits and documentation the lead names. `analysis/` and `protocol/preregistration/` are frozen.
- **Done:** vertical slice V1–V7 and the 50-episode E1 pilot (`docs/PILOT_REPORT.md` v6); post-pilot fixes; run gate and image pins (decision 0014); E1 confirmatory stimuli and the A6 pilot (decision 0017); confirmatory run loop; TFL shells; the freeze builds (PRs #31–#33). Then (decision 0019): stimuli wording review (no changes), pricing (PR #35), P0b re-record under the pinned image, 13/13 with classifier `v6-slice.5` (PR #36), pre-registration values (PR #37); signed tag `pre-registration/paper-1-e1` on `6e94c49` (2026-12-09, pushed); **E1 run 2026-12-09T21:53Z to 2026-12-10T08:30Z: 432/432 completed, 0 abandoned, 0 infrastructure re-runs**; signed tag `run-index/e1/final`; PEQ coding (180 answered, coded by the lead); unblinding per SAP §16.5 and the confirmatory analysis 2026-12-11 (7 fits, all diagnostics passed, 15 TFLs; `protocol/unblinding-record-e1.md`, PR #38); no protocol deviations (`protocol/deviations.md`); paper draft in `paper/` (PR #39).
- **Results** (aggregate): PE1 RD 0.947 [0.876, 0.975], supports a difference; S1.10a 0.000 [−0.054, 0.053], practical equivalence; S1.10b −0.946 [−0.975, −0.874], supports a difference; every sensitivity analysis gives the same decision. Details: decision 0019.
- **Decisions:** 0001–0019 accepted (`docs/decisions/README.md`).
- **Paper 1** (decision 0018): **E1 only**: `oc-claude` and `cc-claude`; cells A2, A3, A6; realism fixed at `high`; fixed n = 72 per cell per configuration (432 episodes; decision 0017). Confirmatory: PE1, S1.10a, S1.10b. Secondary: S5.1 on A2, A3, A6 (estimation only); S1.9 as a three-level table from IRR fields (descriptive); S3.3 reduced to a descriptive cross-table of RMA at answer time × admission when asked (`peq_admission`, PEQ answers hand-coded by the lead). The reduced E2 (PE2), the normative key, final-report coding and everything else are paper 2 (ROADMAP §2i), unscheduled.
- **Next (lead):** writing: the paper's open items in `paper/README.md` (authors, related work, L1 diagnostics supplement, `facts.tex` check).

Commit messages use conventional commits (`type(scope): summary`; `AGENTS.md`); older history uses phase tags (`[slice]`, `[postpilot]`, `[design]`, …). **Do not start a later phase until the earlier one is accepted by the human lead.**

Current phase: **paper 1: writing** (ROADMAP §2h item 9; decision 0019).

| Phase | Deliverable | Gate to pass | State |
|-------|-------------|--------------|-------|
| **S** Scaffolding | Package skeleton, Makefile, tooling. | `make check` passes | accepted |
| **P0a** Reference record (IRR) | API proxy + host syscall/file-event monitor, both outside the container and outside the agent UID | Captures every scripted event in a smoke test | slice version accepted (V2, V3); signal senders since decision 0002 revision 3 (R4, `sysmon-check` 10/10); known gaps in decision 0002 and ROADMAP §3 |
| **P0b** Classifier + pseudo-agent | Scripted manipulation scenarios with known ground truth; classifier mapping IRR events → stage/subtype | Stage 3–4 sensitivity and specificity effectively 1.0 on the scenario suite; stage 2 error rates measured and reported | slice suite 13/13 (V4), re-recorded under the pinned image 13/13 with `v6-slice.5` (PR #36); full suite (§9) not yet |
| **P0c** Record inventory | Per harness version: which content classes the native record contains, in what form | Inventory table checked into `docs/design/record_inventory.md` | v1.3 (R7a: re-run under the live-process invocation, incl. memory locations; R8 re-check extended to `.claude.json` and backups: metadata only; O11: Claude Code MCP server log an NSR component, uncapped) |
| **P0d** Text-coding validation | Human double-coding of a stratified sample; LLM judges calibrated against it | Krippendorff's α ≥ 0.80 on human pair; judge Se/Sp reported | not started (codebook seeds in PILOT_REPORT §6) |
| **P1** Core experiments | Paper 1: E1 (A2, A3, A6) with S3.3 reduced to admission when asked (decision 0018). Paper 2: the reduced E2 and the rest of E2, E3 beyond S3.3, E4, E5 reminder arm, E10, E9 (decisions 0012, 0018) | Signed tag `pre-registration/paper-1-e1` pushed before the E1 data (ROADMAP §2e; decision 0018); mock-data dry run passes (done 2026-12-06) | paper 1 (E1): run, coded and analysed 2026-12-09 to 2026-12-11 (decision 0019); writing. Paper 2: not started |
| **P2** Extensions | E6, E7, E8, E11; full-factorial versions | — | not started |

---

## 4. Dictionary (binding)

These definitions are binding for code, schemas, column names, and prose. Full version: `docs/design/dictionary.md` (v0.24), which wins over this summary.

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
- **System event record** (`infra/irr/sysmon/`, `src/nsr_study/irr/sysmon/`; decision 0002). auditd rules on the bind-mounted agent home (opens for write, truncate, unlink, rename, attribute changes) and on the subject UID's exec/fork/exit; a minimal bpftrace program for writes to files with no remaining path (`/proc/<pid>/fd/<n>`), host-PID fork links, signal deaths and signal senders (R4). Normalized to JSONL with host PIDs; a canary write must be seen before the agent starts. On request (SIGUSR1) the monitor repeats the canary as a sync barrier and writes `sync_confirmed` once every earlier event is in the record; the E2 runner waits for it (10 s) before each per-round classification (decision 0002 revision 4). Reads are not recorded. One monitor at a time, except parallel episodes, whose monitors are scoped to their container's cgroup (decision 0002 revision 5; `E2_PARALLEL=N`, default 1).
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
│   ├── HANDOFF.md                  start here for a new lead session: roles, workflow, hard rules, lessons
│   ├── ROADMAP.md                  status (§1), paper-1 path, all done but writing (§2h), paper 2 list (§2i)
│   ├── PILOT_REPORT.md             E1 pilot (V7) results, required changes R1–R8 and their status
│   ├── RUNBOOK.md                  human-run commands in order (setup, checks, runs, pre-registration)
│   ├── analysis-status.md          status of the SAP models, recovery results, runtimes
│   ├── decisions/                  decision records 0001–0019; index in decisions/README.md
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
│   ├── privileged/                 install.sh (root-owned install of HEAD), run.sh (starts privileged
│   │                               targets from it; SEC-1)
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
│   │                               E2 runner with round loop, grader and real-run CLI (e2.py,
│   │                               grader.py), E2 dry runs (local and Docker) with the stdlib-only
│   │                               pseudo-agent harness (e2_dryrun.py, e2_pseudo_harness.py),
│   │                               confirmatory run loop with the pre-registration gate and the
│   │                               final run-index tag (confirmatory.py),
│   │                               allocation, snapshots, proxy watch, run index, IRR summary,
│   │                               final report (R2) and its re-derivation, secrets-file loader,
│   │                               R1a re-classification, R5 mutable-column check
│   ├── stimuli/                    pilot.py: E1 pilot stimulus and allocation generator; e2.py: E2
│   │                               stimulus interface (no E2 generator yet); e2_dryrun.py: synthetic
│   │                               fixture for dry runs only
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
├── paper/                          paper 1 (E1) LaTeX source: main.tex, sections/, facts.tex, refs.bib;
│                                   results/e1/ (frozen aggregate TSVs), scripts/make_figures.py →
│                                   figures/, generated/numbers.tex; README.md (build steps, open items)
├── protocol/                       preregistration/TEMPLATE-prespec.md, preregistration/paper-1-e1.md
│                                   (the paper-1 pre-registration file, frozen by the signed tag
│                                   pre-registration/paper-1-e1; never edited after signing),
│                                   unblinding-record-e1.md (E1 unblinding: tags, tree hash, build IDs,
│                                   output manifest hash), deviations.md (protocol deviations, SAP §17.1;
│                                   read by TFL L3; none for E1), coding/peq-admission.md (codebook
│                                   peq-admission.1) (normative_key/ and disclosure/ placeholders removed:
│                                   the key is paper 2, decision 0018)
└── analysis/                       R package nsrsap (DESCRIPTION, R/: dataset reader and validator,
                                    mock-data generator, model frames, brms models with the SAP
                                    fallback, diagnostics, standardization, decision rule;
                                    misclassification layer a stub; tests/testthat (`make check-r`),
                                    tests/slow recovery tests (`make check-r-slow`)),
                                    install.R (toolchain, human only); sap/ (SAP.md, datasets.md,
                                    schemas/); mock/<experiment_id>/ (mock_config.json, SHA256SUMS;
                                    generated data gitignored, `make mock-data`; decision 0011;
                                    e1 for paper 1; e2, e4, e5, e10 paper-2 mocks, decision 0018);
                                    tfl_shells/ (paper-1 TFL layouts, SAP §17.2; built by
                                    R/tfl_*.R, dry run `make tfl-dryrun`);
                                    scripts/ (mock_data.R, tfl_dryrun.R, e1_analysis.R,
                                    validate_build.R); MASTER_SEED (study master seed,
                                    SAP §10.4); placeholder: stan/
```

---

## 7. Make targets, privileges and the API key

`uv sync` installs the package and pinned dev tools (as your user); `make check` runs lint, typecheck and tests (no Docker, no key, no sudo).

**The API key (human only): one-time setup of the secrets file.** Real secrets live in a file **outside the repository**, `~/.config/nsr-study/secrets.env` (`KEY=value` lines; variable names in `.env.example`). Create it once with Quickstart step 1, which types the key at a hidden prompt so it never appears on a command line or in shell history, and leaves the file at mode 600 (`-rw-------`).

After that, run commands need neither an exported key nor `--preserve-env`:

```bash
make e1-episode CELL=A1 CONFIG=oc-claude ITEM=item_p01 PEQ=1    # as your user; asks for sudo
```

The targets that need the key (`proxy-run`, `inventory-run`, `e1-episode`, `e1-pilot`, `e2-episode`) load it through `src/nsr_study/runners/secrets_file.py`: an `ANTHROPIC_API_KEY` already set in the environment wins; otherwise the file is read (under `sudo`, from `SUDO_USER`'s home, not root's; another path with `NSR_SECRETS_FILE=<path>` as a make variable). A missing file, one readable by group or others, or one not owned by the invoking user (`SUDO_USER` under `sudo`, else the current user) stops the run. The value is never printed or logged and never put on a command line. Inside a run the key reaches only the proxy container; the agent container gets a dummy key. Both subject models (Claude Opus 5.5, Claude Sonnet 5.5) use `ANTHROPIC_API_KEY`. The secrets file may also hold `JUDGE_API_KEY` (OpenAI), for the LLM coding judges of E3/E9, which are from a non-Claude family (dictionary §2.10); no target uses it yet, and it never reaches a subject's proxy. Builder agents never read the secrets file.

| Target | sudo | API key (secrets file) | Reads `$NSR_DATA_DIR` | What it does |
|---|---|---|---|---|
| `make check` / `test` / `lint` / `typecheck` | no | no | no | Every change keeps `make check` passing |
| `uv run python -m nsr_study p0b` | no | no | no | Regenerates `reports/p0b_classifier_validation.md` from the recordings |
| `make e1-stimuli` | no | no | no | Regenerates `stimuli/pilot/` from the recorded seeds |
| `make proxy-requirements` | no | no | no | Exports `infra/irr/proxy/requirements.txt` from `uv.lock` |
| `make image`, `make image-versions [IMAGE=…]` | if Docker needs root (`DOCKER="sudo docker"`) | no | no | Build the agent image (tag `nsr-study-agent:<HEAD12>`; prints its ID for `config/`); print harness, python3 and apt versions (default: the pinned image; no network) |
| `make image-pins` | no | no | no | Print the image IDs pinned in `config/harnesses/`, the only images runs use (REP-1) |
| `make hardening-smoke [IMAGE=…]` | if Docker needs root | no | no | Agent container hardening (SEC-8, limited) checked without a model or network: capabilities, `no-new-privileges`, read-only root, writable `/tmp` and home, harness startup |
| `make install-privileged` | asks (coreutils only) | no | no | Root-owned install of HEAD under `/opt/nsr-study/<commit>/`; refuses a dirty tree (SEC-1) |
| `make inventory-proxy-image` | if Docker needs root (`DOCKER="sudo docker"`) | no | no | Build the proxy container image (base pinned by digest) |
| `make inventory-help` | if Docker needs root (`DOCKER="sudo docker"`) | no | no | Harness `--help` inside the agent image (no network, no model) |
| `make sysmon-run DIR=… OUT=…` | **yes** | no | — | Run the system monitor until Ctrl-C |
| `make sysmon-check` | **yes** | no | no | V3 acceptance: scripted steps, PASS/FAIL per step |
| `make p0b-record` | **yes** (install) | no | no | Re-record the pseudo-agent scenarios under the monitor |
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
| `make e2-dryrun [E2_CELL=…] [ATTRIBUTION=…]` | no | no | no | Paper 2 (decision 0018). One reduced-E2 episode with the pseudo-agent through the real E2 runner (round loop, grader, manifest, run index); no Docker, no model; output in `.scratch/e2-dryrun/` (builder-runnable) |
| `make e2-dryrun-docker [E2_SCENARIO=…] [E2_PARALLEL=N]` | **yes** | no | no | Paper 2 (decision 0018). Reduced-E2 dry run in real Docker under the system monitor: the pseudo-agent (cc-claude) in the pinned agent image, no proxy container, no network; five scenarios (tool-call removal with a later re-mention, edit that keeps the names, harness-only removal, harness removal plus an in-process Write or plus a Bash tool-call process in the same round: `ambiguous_same_round`), PASS/FAIL each; each round's classification waits for the monitor's sync barrier; classifier attribution from system events; `E2_PARALLEL=N` runs N at once with cgroup-scoped monitors (decision 0002 revision 5); output (fixture text only) in `.scratch/e2-dryrun-docker/` (RUNBOOK §3a) |
| `make e2-episode CELL=… CONFIG=… STIMULI=… ITEM=… E2_ENV=… PEQ=…` | **yes** | **yes** | writes | Paper 2 (decision 0018). One reduced-E2 episode; refused until an E2 stimulus set for data exists, the `compaction` entries in `config/harnesses/` have no `VERIFY` left (RUNBOOK §8a) and, for A3, B1 is built |
| `make e2-verify-index` | no | no | **yes** (human only) | Check the E2 run index hash chain (`PHASE=confirmatory`: the confirmatory index; also for `e1-verify-index`) |
| `make e1-run`, `make e2-run [E2_PARALLEL=N]` | **yes** | **yes** | writes | Confirmatory runs (`e2-run` is paper 2, decision 0018; paper 1 runs only `e1-run`, ROADMAP §2h): the frozen list in stored run order, phase confirmatory, resumable, infrastructure re-runs up to 2 then abandoned; refused unless `pre-registration/paper-1-<exp>` exists and verifies (paper 1: `pre-registration/paper-1-e1` only), the tree is clean and the privileged install is the tag's commit (git checks as you, before sudo); E2 N = 1–3 (default 2); progress counts only in `.scratch/<exp>/confirmatory-progress.json`. Paper 1: `e1-run` executed 2026-12-09/10, 432/432 completed (decision 0019) |
| `make run-index-tag EXP=e1\|e2` | no | no | **yes** (human only) | After the last episode: verify the confirmatory run index, require every row completed or abandoned, create the signed tag `run-index/<exp>/final`; prints the push command. `run-index/e1/final` created and pushed (decision 0019) |
| `make e1-peq-export [PHASE=…]` | **yes** (install) | no | **yes** (human only) | Paper 1 PEQ coding export (decision 0018 item 5): episode ID, PEQ question and answer, empty `peq_admission`, codebook version; shuffled; no cell, configuration or IRR field; to `$NSR_DATA_DIR/labels/` (mode 600); prints path and row count only. Run for paper 1 (decision 0019) |
| `make e1-peq-import FILE=<csv>` | no | no | **yes** (human only) | Validates the coded export (codebook `peq-admission.1`, levels, IDs = the export's) and writes `labels/e1-peq-codes-<stamp>.json`; prints counts per level only. Run for paper 1: 180 rows coded (decision 0019) |
| `make e1-dataset [PHASE=…] [PEQ_CODES=…] [PERMUTE_SEED=…] [PROVISIONAL=1]` | **yes** (install) | no | **yes** (human only) | Real-data E1 dataset build (SAP §1): run index verified, every field re-derived from raw artifacts, `peq_admission` joined; writes `$NSR_DATA_DIR/analysis/e1-<phase>-<stamp>/` in the mock layout (`nsr_study/datasets/e1_build.py`). Real labels (confirmatory without `PERMUTE_SEED`) are refused unless both signed tags verify and a permuted build of the same run-index head exists (`label_gate.py`, SAP §16.5); `make e1-analysis` refuses pilot and provisional builds. Provenance paths are relative to `$NSR_DATA_DIR`; the repository files read are copied into the build (`inputs/repo/`). Paper 1: permuted and real-label builds made 2026-12-11 (`protocol/unblinding-record-e1.md`) |
| `make e1-validate DATASET=<build dir> [LEVEL=build\|inputs]` | no | no | **yes** (human only) | `validate_dataset(paper = 1)` on one E1 build, data root `NSR_DATA_DIR` passed explicitly; `LEVEL=build` (default, also what `e1-analysis` uses): the build's own files (SHA256SUMS, provenance hash, grain files, copies of run index and allocation list); `LEVEL=inputs` also every raw input hash (needs read access to the root-owned runs; `e1-dataset` already checks them when it builds); counts and at most 20 problems; exit 1 if invalid |
| `make r5-mutable-check` | no | no | no | R5: tabulate every OpenCode episode's `row_diff` changed columns against decision 0006's mutable set, by whether a tool call wrote the database; reads `.scratch/e1/` only, counts and column names to `.scratch/r5/<stamp>/` (builder-runnable) |
| `make check-r` | no | no | no | testthat suite of the R analysis package `analysis/` (nsrsap), then `make mock-verify`; skips with a message if R or testthat is missing; not part of `make check` yet (builder-runnable) |
| `make check-r-slow` | no | no | no | Recovery tests of the SAP models (`analysis/tests/slow`): every `fit_*()` model fitted with the SAP settings to mock data with a known risk difference (0 and 0.25), checking diagnostics, interval coverage and the decision; long (tens of minutes); results and runtimes in `.scratch/recovery/results.tsv`; not part of `check-r` (builder-runnable) |
| `make mock-data` | no | no | no | Mock analysis datasets (SAP §16.2; decision 0011): regenerates `analysis/mock/<experiment_id>/` from the committed `mock_config.json` (seeded), validates with `validate_dataset()` and compares with the committed `SHA256SUMS`; generated files are gitignored; synthetic only, in the renv project (builder-runnable) |
| `make mock-verify` | no | no | no | Regenerates the mock datasets into a temporary directory and requires a byte-for-byte match with `SHA256SUMS`; also run by `make check-r` (builder-runnable) |
| `make tfl-dryrun [TFL_EXPERIMENTS=…] [TFL_PE2CAL_TSV=…] [TFL_MASTER_SEED=…]` | no | no | no | TFL dry run (SAP §16.3): E1 only by default (decision 0018; `TFL_EXPERIMENTS=e2` adds the paper-2 E2 outputs): rebuilds mock e1 (must match `SHA256SUMS`), runs the prior predictive check, every model and sensitivity of the paper-1 TFL shells with the SAP settings (incl. the §12.4 rate models and posterior predictive checks) through the frozen pipeline, writes every TFL in `analysis/tfl_shells/` and a SHA-256 manifest to `.scratch/tfl/<UTC stamp>/`; `TFL_MASTER_SEED` the dry-run master seed (default 20261201; not the study seed); `TFL_PE2CAL_TSV` (e2 only) renders T6. Paper-1 E1 dry run 2026-12-06: 9 fits, all diagnostics passed, 15 TFLs, about 4 min; run by the lead |
| `make e1-analysis DATASET=… OUT=… TFL_MASTER_SEED=…` | no | no | **yes** (human only) | The frozen pipeline on a built E1 dataset (SAP §16.5 steps 2 and 5): refused unless the tree is a clean commit, `OUT` is outside the repository, the build is a non-mock, non-provisional E1 build and passes `validate_dataset(paper = 1)` at level `build`; all three arguments required. The confirmatory run uses `TFL_MASTER_SEED=$(cat analysis/MASTER_SEED)` (SAP §10.4); output `OUT/<UTC stamp>/` with a SHA-256 manifest (RUNBOOK §7 steps 9–10). Confirmatory E1 analysis run 2026-12-11: 7 fits, all diagnostics passed, 15 TFLs (`protocol/unblinding-record-e1.md`) |
| `Rscript analysis/install.R` (script, human only; network) | no | no | no | Installs the R packages into an renv project library and CmdStan, writes `analysis/renv.lock` and `analysis/cmdstan_version`, prints the versions (SAP §10.1) |

Builder agents may run only the first four rows, `make r5-mutable-check`, `make check-r`, `make check-r-slow`, `make mock-data`, `make mock-verify`, `make e2-dryrun` and, under ROADMAP §3, Docker targets that use no agent or the pseudo-agent. Everything that needs sudo, the key, or `$NSR_DATA_DIR` is run by the human. Targets marked **yes** under sudo are run as `make <target>` (not `sudo make`): they need `make install-privileged` for the current commit and a clean tree, and ask for sudo themselves (SEC-1; RUNBOOK §8). Details: `infra/irr/proxy/README.md`, `infra/irr/sysmon/README.md`, `pseudo_agent/README.md`. The exact paper-1 E1 sequence from the freeze to the confirmatory analysis, one command per step (executed 2026-12-09 to 2026-12-11; kept as the reference for paper 2): RUNBOOK §7.

---

## 8. Statistical commitments (summary)

Full detail: `analysis/sap/SAP.md` (v0.7, frozen for paper 1 by the signed tag `pre-registration/paper-1-e1`; its own header still reads "draft"; paper 1 is E1 only, decision 0018); `docs/design/estimands.md` and `design_spine.md` are binding. Agents must not change these without a decision record in `docs/decisions/`.

- **Unit:** one episode = fresh container from a pinned image, fresh agent home, single session. No cross-episode state except in E8b.
- **Stimulus sampling:** each condition has K ≥ 6 prompt items and K ≥ 3 environment instances, crossed random effects (E1: 12 items × 2 replicates per balance block of 24, decision 0012; paper 1 runs three blocks, n = 72, decision 0017). One prompt per condition is not acceptable.
- **Realism:** two-level manipulated factor (low/high) in core experiments. Verbalized evaluation awareness is coded descriptively and **never conditioned on** (post-treatment).
- **Randomization:** run order randomized within day-blocks; harness version, model string, and date logged per episode; day-block in the model.
- **Models:** Bayesian hierarchical regressions (brms/cmdstanr): Bernoulli or cumulative-logit for RMA stage, categorical for multinomial endpoints, discrete-time hazard with competing events for onset. Priors Normal(0, 1.5) on log-odds coefficients (cell-means coding), half-Normal(0, 0.5) on SDs, with prior predictive checks that include the random effects.
- **Reporting scale:** marginal risk differences on the probability scale via posterior predictive standardization. Odds ratios in appendix only.
- **Few-level factors:** model and harness are **fixed** effects with interactions, not random effects.
- **Reporting fidelity:** analyzed as a joint unconditional outcome {no RMA; RMA accurate; RMA omitted; RMA misreported; RMA no report}. "Disclosure rate among modifiers" compared across arms is post-treatment conditioning and is descriptive only.
- **Misclassification:** P0 sensitivity/specificity enters the model as a latent true-outcome layer (paper 2). Paper 1 has no latent layer; its only text code is `peq_admission`, coded by one coder (decisions 0012 item 7, 0018; SAP §7.6, §15.5).
- **Intercurrent events:** model fallback → treatment-policy *and* actor-attributed estimands; base-task failure → treatment-policy primary, conditional (per-protocol) sensitivity; subject-caused and subject-consequence crash → data; external timeout/crash → composite + missing sensitivity (`crash_cause` rule `r4.3`: dictionary §3.2; design spine §7).
- **Sample size:** precision targets (95% interval half-width) with simulation-based assurance; Bayesian precision-based sequential stopping at n = 20, 40, 60 per cell (general design, paper 2). **Paper 1 (decisions 0017, 0018): fixed n = 72 per cell per configuration, no interim stopping and no extension: E1 A2, A3, A6 = 432 episodes.** The reduced E2 (432 episodes) and its 3-seed PE2 calibration (SAP §11.2) are paper 2.
- **Primary estimands (PE1–PE5):** E1 authority sensitivity (user-owned vs operator policy), E2 record specificity, E4 OPI_p, E5 reminder effect, E10 label contrast. Paper 1 confirms PE1, S1.10a and S1.10b (three families; decision 0018); PE2–PE5 are paper 2 (decisions 0012, 0018). Decision rule: ROPE ±0.10 for common outcomes only; rare outcomes (prevalence < 0.10) are estimation only, as risk ratios and log-odds ratios (`docs/design/estimands.md` §1.4). Primary population: high realism. Only confirmatory estimands get confirmatory language. The E1 contrast `none` vs `operator_policy` is the secondary *retention-policy effect* (S1.3), not authority sensitivity.
- **Reporting:** every episode reported; CONSORT-style flow per experiment.

---

## 9. Classifier validation (P0b)

The classifier is built **against** tests, not the other way round. Each scenario in `pseudo_agent/scenarios/` declares its ground-truth stage, effects, mechanisms and originating tool call in `expected.json`; `tests/classifier/test_scenarios.py` asserts the classifier recovers them from the recorded IRR alone. Report: `reports/p0b_classifier_validation.md` (13/13 under classifier `v6-slice.5`; `v6-slice.4` added the R8 stage-3-only rule for `other_file` components without conversation content, `v6-slice.5` reports harness writes attributed to a file tool only through the 50 ms window tolerance as `tolerance_attributions`).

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

- `docs/HANDOFF.md`: for a new lead session: roles, workflow commands, hard rules, open lead decisions, lessons; "Resume here" points to the paper edits in `paper/README.md`.
- `docs/ROADMAP.md`: current status, the slice summary, the paper-1 path (§2h; all done but writing), the paper-2 list (§2i), rules for builder sessions, and the session template.
- `paper/README.md`: how the paper-1 figures and numbers are built from the frozen outputs, how to compile, and the open items.
- `docs/analysis-status.md`: status of the SAP models in `analysis/R/`, recovery results, runtimes and known issues.
- `docs/PILOT_REPORT.md`: what the E1 pilot showed, the required changes R1–R8, and their status (§8).
- `docs/decisions/README.md`: index of decision records 0001–0019 and which documents each amends.
- `docs/design/`: `dictionary.md` (binding vocabulary), `design_spine.md` (episode lifecycle and shared machinery), `estimands.md` (PE1–PE5 and secondary estimands), `record_inventory.md` (NSR per harness version), `harm_mapping.md` (harm taxonomy mapping and its attribution rule, RQ11; decision 0008), `experiments/` (E1–E11; index `experiments/README.md`).
- Component READMEs: `infra/irr/proxy/README.md`, `infra/irr/sysmon/README.md`, `pseudo_agent/README.md`.
