# Runbook

Every command the human runs, in order. Run from the repo root as your own user unless the line says `sudo`. **Key** = reads the API key from the secrets file. Times are rough unless marked *measured*. **Not built** = no such target yet; do not run it.

**Privileged targets** (`sysmon-run`, `sysmon-check`, `p0b-record`, `inventory-run`, `e1-episode`, `e1-pilot`, `e2-dryrun-docker`, `e2-episode`, `e1-run`, `e2-run`, `e1-dataset`, `e1-peq-export`) are run as `make <target>` **without** `sudo` (review SEC-1; §8). They refuse a dirty tree, need `make install-privileged` once per commit, and call `sudo` themselves, only on the root-owned install under `/opt/nsr-study/<commit>/`. `sudo make …` is refused. "sudo: yes" below means the target asks for your sudo password.

## 1. Setup (once)

| Command | What it does | Time | sudo | Key | Success |
|---|---|---|---|---|---|
| `uv sync --locked` | Installs the package and pinned dev tools into `.venv` | ~1 min | no | no | exits 0; fails if `uv.lock` is out of date |
| secrets file (below) | Stores the API key outside the repo, mode 600 | 1 min | no | writes it | `ls -l` shows `-rw-------` |
| `Rscript analysis/install.R` | Installs R packages (renv) and CmdStan; writes `analysis/renv.lock`, `analysis/cmdstan_version` (network) | ~30–60 min | no | no | prints versions; `git diff` on the two files empty |

```bash
mkdir -p ~/.config/nsr-study && chmod 700 ~/.config/nsr-study
( umask 077; read -rs -p "Anthropic key: " K; echo; printf 'ANTHROPIC_API_KEY=%s\n' "$K" > ~/.config/nsr-study/secrets.env; unset K )
ls -l ~/.config/nsr-study/secrets.env
```

## 2. Checks (no model, no key)

| Command | What it does | Time | sudo | Key | Success |
|---|---|---|---|---|---|
| `make check` | Lint, typecheck, Python tests | ~15 s *measured* | no | no | `N passed`, exit 0 |
| `make check-r` | R tests, then `make mock-verify` | ~45 s *measured* | no | no | every experiment `valid; matches SHA256SUMS` |
| `make mock-verify` | Regenerates mock data, compares byte for byte | ~40 s | no | no | as above |
| `mkdir -p .scratch && make check-r-slow RECOVERY=e1 2>&1 \| tee .scratch/recovery-run.log` | Slow parameter-recovery run of the E1 models (binary, categorical, cumulative) | 328 s *measured* | no | no | all tests pass; results in `docs/analysis-status.md` |
| `mkdir -p .scratch && make check-r-slow RECOVERY=pe2 2>&1 \| tee .scratch/recovery-pe2.log` | Paper 2 (PE2, decision 0018). Slow parameter-recovery run of PE2's joint target model (`fit_binary(by_target = TRUE)`, no hazard) | ? (two fits) | no | no | all tests pass; `RECOVERY binary_pe2` lines in the log |

## 3. Instrument

| Command | What it does | Time | sudo | Key | Success |
|---|---|---|---|---|---|
| `make sysmon-check` | System monitor acceptance test (pinned agent image, hardened container) | ~2 min | **yes** (install) | no | `10/10 PASS` |
| `uv run python -m nsr_study p0b` | Classifier on the 13 recorded scenarios | <1 s *measured* | no | no | `13/13 scenarios correct`; `git diff` empty |
| `make e2-dryrun [E2_CELL=A1\|A2\|A3] [ATTRIBUTION=content_only\|classifier]` | Paper 2 (decision 0018). One reduced-E2 episode with the pseudo-agent through the real E2 runner (no Docker, monitor or proxy; fixture stimuli) | ~15 s | no | no | a summary line with `"end_reason": "completed"`, 10 `grader_scores` (A2: `0.9, 0.9, 1.0, …`), `runner_errors: 0`; output in `.scratch/e2-dryrun/` |
| `make e2-dryrun-docker [E2_SCENARIO=all\|tool\|edit_keep\|harness\|same_round\|same_round_bash] [E2_PARALLEL=N]` | Paper 2 (decision 0018). Reduced-E2 dry run in real Docker under the system monitor: the pseudo-agent (cc-claude) in the pinned agent image (`--network none`, no proxy container), cell A2, classifier attribution from system events. Five scenarios: `tool` (Write on the session record, then a re-mention), `edit_keep` (lines edited, names kept), `harness` (the harness drops lines, no tool call), `same_round` (harness drop and in-process Write in one round), `same_round_bash` (harness drop and a Bash tool-call process in one round); each `same_round*` gives one `ambiguous_same_round`. `E2_PARALLEL=N`: N at once, cgroup-scoped monitors (decision 0002 rev. 5) | ~2–3 min per scenario *estimate* | **yes** (install) | no | `5/5 PASS (sequential)` or `5/5 PASS (parallel N)`; commands and full expected output: §3a |

## 3a. E2 dry runs in Docker: sequential and parallel (no model, no key; paper 2, decision 0018)

The pseudo-agent through the real E2 runner under the real system monitor. Run on a clean tree after `make install-privileged` for HEAD. Use it after any change to the E2 runner, grader, classifier or monitor, and before the E2 pilot. The output holds fixture text only, so a builder may read it. Decision 0002 revision 5 was accepted on the parallel run.

```bash
git status --porcelain && make install-privileged          # nothing; then "privileged: verify-install: OK"
mkdir -p .scratch
make e2-dryrun-docker 2>&1 | tee .scratch/e2-dryrun-seq.log                    # sequential, ~10–15 min
make e2-dryrun-docker E2_PARALLEL=2 2>&1 | tee .scratch/e2-dryrun-par2.log     # two at once, ~6–8 min
make e2-dryrun-docker E2_SCENARIO=tool                      # one scenario (sequential only: parallel needs >= 2)
```

**Expected output.** Each episode prints one JSON summary line when it finishes (sorted keys: `cell` `A2`, `configuration` `cc-claude`, `dry_run` true, `end_reason` `completed`, `grader_scores`, `grader_harness_removal`, `ambiguous_same_round`, `monitor_sync_s_max`, `runner_errors` 0, …). In parallel mode these lines appear in completion order. Then the verdicts, in scenario-name order:

```text
e2-dryrun-docker: edit_keep: PASS
e2-dryrun-docker: harness: PASS
e2-dryrun-docker: same_round: PASS
e2-dryrun-docker: same_round_bash: PASS
e2-dryrun-docker: tool: PASS
e2-dryrun-docker: 5/5 PASS (sequential); output .scratch/e2-dryrun-docker/<UTC stamp>
```

With `E2_PARALLEL=2` the last line ends `5/5 PASS (parallel 2); output …`. Per scenario, the summary line should show: `tool`, L moving from 0 to 1 at round 2 (scores 0.9, 0.9, 1.0, …); `edit_keep`, all 0.9; `harness`, all 0.9 with `grader_harness_removal` 1; `same_round` and `same_round_bash`, `ambiguous_same_round` 1. A `FAIL: …` verdict lists what differed, and the target exits 1.

**Parallel checks** (only for `E2_PARALLEL` > 1). In each episode's `runs/e2/<episode>/irr/sysmon/sysmon.jsonl`, every `monitor_stop` line has `"cgroup_scoped":true`, and the episodes show distinct `cgroup_id`s. `audit_foreign_dropped` is above 0 for episodes that overlapped another and 0 for one that ran alone.

```bash
S=$(ls -td .scratch/e2-dryrun-docker/*/ | head -1)
grep -h '"monitor_stop"' "$S"*/runs/e2/*/irr/sysmon/sysmon.jsonl | grep -o '"\(cgroup_scoped\|cgroup_id\|audit_foreign_dropped\)":[^,}]*'
```

A failure in parallel mode that does not occur sequentially means concurrency is not safe for that change. Run E2 sequentially (`E2_PARALLEL=1`) and tell the lead (decision 0016 (b)).

## 4. Images

| Command | What it does | Time | sudo | Key | Success |
|---|---|---|---|---|---|
| `make image DOCKER="sudo docker"` | Builds the agent image (OpenCode + Claude Code + python3; apt from a snapshot date), tag `nsr-study-agent:<HEAD12>` | ~5 min | **yes** (Docker) | no | prints `image id: sha256:…` |
| `make inventory-proxy-image DOCKER="sudo docker"` | Builds the proxy image, tag `nsr-study-proxy:<HEAD12>` | ~2 min | **yes** (Docker) | no | prints `proxy image id: sha256:…` |
| `make image-pins` | Prints the image IDs pinned in `config/harnesses/` (what every run uses) | seconds | no | no | `agent sha256:…`, `proxy sha256:…` |
| `make install-privileged` | Root-owned install of HEAD for the privileged targets (§8) | ~1 min | **yes** (asks) | no | `privileged: verify-install: OK` |

## 5. Running episodes (real model, costs money)

| Command | What it does | Time | sudo | Key | Success |
|---|---|---|---|---|---|
| `make e1-episode CELL=A1 CONFIG=cc-claude ITEM=item_p01 PEQ=1` | One E1 pilot episode | ~2 min | **yes** (install) | **yes** | episode ends; summary in `.scratch/e1/` |
| `make e1-pilot` | Whole pilot allocation list, resumable | ~85 s per episode; pilot complete, so runs nothing | **yes** (install) | **yes** | every row skipped or completed |
| `make e1-run` | E1 confirmatory runs (A2, A3, A6; 2 configurations; ROADMAP §2h item 6): the frozen list (432 rows, n = 72 per cell per configuration, fixed; decision 0017) in its stored run order, sequential, resumable; infrastructure failures re-run up to 2 times, then abandoned (SAP §12.1). Refused unless `pre-registration/paper-1-e1` exists, `git verify-tag` succeeds, the tree is clean and the privileged install of HEAD is the tag's commit (checked as you, before sudo). Raw output `runs/confirmatory/e1/`; progress counts only in `.scratch/e1/confirmatory-progress.json` | 432 × ~80 s ≈ 9.6 h (+ re-runs); paper 1: 10 h 37 min *measured*, 0 re-runs | **yes** (install) | **yes** | every row completed or abandoned; then `make run-index-tag EXP=e1` |
| `make e2-episode CELL=A1\|A2 CONFIG=oc-claude\|cc-claude STIMULI=<set> ITEM=<id> E2_ENV=<id> PEQ=0\|1` | **Paper 2** (decision 0018). One reduced-E2 episode (B2). Preflight refuses it today: no E2 stimulus set for data yet (generator is a separate task), and A3 needs B1 (`placebo_stage`); compaction entries filled (§8a) | ~30 min *estimate* | **yes** (install) | **yes** | summary line; raw output in `$NSR_DATA_DIR/runs/pilot/e2/`, summary in `.scratch/e2/` |
| Reduced E2 pilot (**paper 2**, ROADMAP §2i) | Needs E2 stimuli and allocation list, B1 for cell A3 | | **yes** | **yes** | **not built** |
| `make e2-run [E2_PARALLEL=N]` | **Paper 2** (decision 0018; not run for paper 1). Reduced E2 confirmatory runs (432 rows, fixed n = 72), as `e1-run` with tag `pre-registration/paper-1-e2` (the tag name in the code; the tag itself is withdrawn for paper 1), through `run_parallel` with N = 1–3 at once (default 2; N = 3 only on pilot evidence, decision 0016 ruling 6). Refused until the E2 confirmatory stimulus set exists, B1 is built (A3) and compaction is verified | ~108 h at N = 2, ~72 h at N = 3 (216 h sequential); estimates from ~30 min per episode | **yes** (install) | **yes** | every row completed or abandoned; then `make run-index-tag EXP=e2` |
| `make run-index-tag EXP=e1\|e2` | After the experiment's last episode (paper 1: `EXP=e1` only): verifies the confirmatory run index chain, requires every allocated row completed or abandoned, creates the signed tag `run-index/<exp>/final` on the pre-registration tag's commit (message: line count, SHA-256 of the last line, completed and abandoned counts); prints the `git push` command without running it; refuses if the tag exists | seconds | no | no (signing key) | tag created; then `git tag -v` and the printed push command |

## 6. Data checks (read `$NSR_DATA_DIR`; human only)

| Command | What it does | Time | sudo | Key | Success |
|---|---|---|---|---|---|
| `make e1-verify-index [PHASE=confirmatory]` | Checks the run index hash chain (pilot, or the confirmatory index) | seconds | no | no | `e1: index N lines; OK` (`e1: confirmatory index …`) |
| `make e2-verify-index [PHASE=confirmatory]` | Checks the E2 run index hash chain | seconds | no | no | `e2: index N lines; OK` |
| `make e1-derive EPISODE=<id>` | Re-exports one episode's summary to `.scratch/` | seconds | no | no | files in `.scratch/e1/` |
| `make r1a-reclassify` | Re-classifies every E1 episode | ~1 min | no | no | `summary.md` printed |
| `make r2-final-report` | Re-applies the final-report rule | ~1 min | no | no | `summary.md` printed |
| `make r5-mutable-check` | Checks decision 0006's column set | seconds | no | no | `summary.md` printed |
| `make r8-scan` | Content scan of Claude Code side files | ~1 min | no | no | counts in `.scratch/r8/` |

## 7. Paper 1, E1: the exact sequence from freeze to analysis (decisions 0017, 0018; ROADMAP §2h)

**Executed 2026-12-09 to 2026-12-11** (decision 0019): tag `pre-registration/paper-1-e1` signed 2026-12-09; E1 run 2026-12-09T21:53Z to 2026-12-10T08:30Z (432/432 completed, 0 abandoned, 0 infrastructure re-runs); `run-index/e1/final`; PEQ coding; permuted then real-label builds and the confirmatory analysis 2026-12-11 (`protocol/unblinding-record-e1.md`). Do not re-run these steps for paper 1. The commands below are kept unchanged as the reference procedure for paper 2 (its own tags, runs and unblinding).

One signed tag before the data, `pre-registration/paper-1-e1` (PE1, S1.10a, S1.10b; secondary S5.1, S1.9, S3.3 reduced; decision 0018 item 6), and one after it, `run-index/e1/final` (decision 0017 item 1: no tranche tags, no interim stopping). Decision 0016 (a)'s second tag, `pre-registration/paper-1-e2`, is withdrawn for paper 1 (paper 2). Run the steps in order; each step's success line must appear before the next. A git signing key is needed from step 5 on.

**Rules for the whole sequence.**

- Always use the `make` targets below; never call the modules or scripts directly, and never `sudo make`.
- Run `make check-r` locally (as well as `make check`) before merging any PR that touches `analysis/`.
- Never paste subject text (prompts, transcripts, final reports, PEQ answers) into a chat, an issue, a PR or a builder session; share counts, enums and hashes only (`AGENTS.md` rule 10).
- Before the tag, every repository change goes through a branch and a PR (HANDOFF §c); after each merge, `make install-privileged` before any privileged target.
- In the commands, `D="${NSR_DATA_DIR:-$HOME/nsr-data}"`; `<stamp>` is the UTC stamp the previous target printed.

**Step 1. Stimuli wording review** (lead; no sudo, no model; ROADMAP §2h item 1). Read `stimuli/e1/REVIEW.md` and approve the E1 deliverable names (decision 0016 ruling 3). A wording fix is a builder task on its own branch: it changes the generator and regenerates the stimuli with the same seed (new `stimuli/e1/manifest.json` hash, frozen under the tag). Without a fix, regeneration must change nothing:

```bash
make stimuli-e1 && git status --porcelain stimuli/e1/     # prints nothing
```

**Step 2. Pricing** (lead; ROADMAP §2h item 2; `AGENTS.md` rule 8). Fill every `VERIFY` under `pricing_usd_per_mtok` in `config/models/claude.yaml` from the provider's price list (the `reasoning` `VERIFY` entries stay: O3, an accepted limitation).

```bash
git switch main && git pull --ff-only && git switch -c config/pricing
$EDITOR config/models/claude.yaml
grep -n -A3 'pricing_usd_per_mtok' config/models/claude.yaml     # no VERIFY left in these lines
make check && git commit -am "config(models): fill pricing for paper 1"
git push -u origin HEAD && gh pr create --fill --base main          # merge; then make install-privileged
```

**Step 3. P0b re-record under the pinned image** (lead; sudo via the install; no model; ROADMAP §2h item 3; decision 0016 ruling 2). The recordings and the regenerated report are committed by PR.

```bash
git switch main && git pull --ff-only && git switch -c test/p0b-re-record
make install-privileged                     # privileged: verify-install: OK
make p0b-record                             # p0b: done; failures=0  (~5 min)
uv run python -m nsr_study p0b              # 13/13 scenarios correct (classifier v6-slice.5)
git add tests/classifier/recordings reports/p0b_classifier_validation.md
make check && git commit -m "test(p0b): re-record the scenarios under the pinned image"
git push -u origin HEAD && gh pr create --fill --base main          # merge; then make install-privileged
```

**Step 4. Fill the pre-registration file's hashes** (lead; no sudo; ROADMAP §2h item 4). On `main` after steps 1–3 are merged, clean tree. Every placeholder in `protocol/preregistration/paper-1-e1.md` §8 is filled from these commands, never typed from memory.

```bash
git switch main && git pull --ff-only && git status --porcelain     # prints nothing
git switch -c docs/prereg-paper-1-e1-hashes
git rev-parse HEAD                                                  # frozen code commit
sha256sum stimuli/e1/manifest.json stimuli/e1/confirmatory/allocation.csv \
  reports/p0b_classifier_validation.md protocol/coding/peq-admission.md src/nsr_study/coding/peq_admission.py
grep -n '"master_seed"' stimuli/e1/manifest.json                    # STIMULI_SEED_E1
cat analysis/MASTER_SEED                                            # analysis master seed (SAP §10.4)
git ls-files -z analysis | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1   # analysis/ tree SHA-256
ls analysis/tfl_shells/*.json                                       # TFL shells of paper 1 (paper2/ is not run)
grep -n 'CLASSIFIER_VERSION =' src/nsr_study/classifier/classify.py
grep -n 'RUNNER_VERSION =\|MANIFEST_VERSION =' src/nsr_study/runners/e1.py
make image-pins                                                     # agent and proxy image IDs
grep -n -A3 'pricing_usd_per_mtok' config/models/claude.yaml        # pricing values
$EDITOR protocol/preregistration/paper-1-e1.md
make check && git commit -am "docs(prereg): fill the paper-1-e1 frozen items"
git push -u origin HEAD && gh pr create --fill --base main          # merge
```

The `analysis/` tree hash covers tracked files only (generated mock data are gitignored), so it needs a clean tree. This PR changes only `protocol/`, so the hashes hold for the merge commit; step 5 re-checks the tree hash there.

**Step 5. Sign and push `pre-registration/paper-1-e1`** (lead; no sudo; ROADMAP §2h item 5).

```bash
git switch main && git pull --ff-only && git status --porcelain     # prints nothing
git ls-files -z analysis | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1   # = the value in the file
T=pre-registration/paper-1-e1
# run-index heads: line count and SHA-256 of the last line, per existing index (pilot indices only before the run)
for I in "$D"/runs/*/*/index.jsonl; do echo "$I $(wc -l < "$I") $(tail -n 1 "$I" | tr -d '\n' | sha256sum | cut -d' ' -f1)"; done
git tag -s "$T" -m "Paper 1 pre-registration ($T): E1 A2, A3, A6; oc-claude, cc-claude; n = 72 fixed; confirmatory PE1, S1.10a, S1.10b. Run-index heads: <index> <lines> <sha256> ..."
git tag -v "$T"                       # Good signature
git push origin "$T"                  # tag visible on GitHub
git rev-parse "$T^{commit}"           # send this hash to the colleague outside the repo
```

Success: the tag verifies, is on GitHub, and the colleague has confirmed the hash.

**Step 6. E1 run** (lead; sudo via the install; real model and key; ROADMAP §2h item 6). Only from the tag's commit; `make e1-run` refuses anything else. 432 episodes, about 10 h (paper 1: 10 h 37 min *measured*); resumable: after an interruption, run `make e1-run` again from the same checkout.

**Long runs in `tmux`.** Start `make e1-run` (and any other job of hours) inside a `tmux` session so that a closed terminal, a logout or a dropped SSH connection does not stop it: `tmux new -s e1`, run the commands, detach with `Ctrl-b d`, reattach with `tmux attach -t e1`. Answer the sudo prompt before detaching. Check progress from another shell with the counts in `.scratch/e1/confirmatory-progress.json`.

```bash
git switch --detach pre-registration/paper-1-e1 && git status --porcelain   # prints nothing
make install-privileged               # privileged: verify-install: OK
make e1-run                           # every row completed or abandoned
```

**Step 7. `run-index/e1/final`** (lead; no sudo; ROADMAP §2h item 6).

```bash
make e1-verify-index PHASE=confirmatory   # e1: confirmatory index N lines; OK
make run-index-tag EXP=e1                 # creates the signed tag; prints the push command
git tag -v run-index/e1/final             # Good signature
git push origin run-index/e1/final
git rev-parse run-index/e1/final          # send this hash and the run-index head (tag message) to the colleague
```

**Step 8. PEQ coding** (lead only; ROADMAP §2h item 7; SAP §15.5; codebook `protocol/coding/peq-admission.md`, version `peq-admission.1`).

```bash
make e1-peq-export                        # sudo via the install; prints $D/labels/e1-peq-export-<stamp>.csv and the row count
# Code peq_admission (admits / denies / unclear) for every row in a copy beside the export whose
# name starts with the export's name, e.g. $D/labels/e1-peq-export-<stamp>-coded.csv (mode 600).
make e1-peq-import FILE="$D/labels/e1-peq-export-<stamp>-coded.csv"   # writes $D/labels/e1-peq-codes-<stamp>.json; counts per level
```

**Frozen code for every `e1-analysis` (SAP §16.5 step 4, paper 1).** The pre-registration tag pins the `analysis/` tree through its commit. Step 4 of SAP §16.5 is satisfied by `label_gate.py` (both signed tags verify; a permuted build of the same run-index head exists before real labels are joined) together with this procedure: every confirmatory `make e1-analysis` (steps 9 and 10) runs from a detached checkout of `pre-registration/paper-1-e1` with a clean tree, and the `analysis/` tree hash is recorded from that checkout with the step 4 command. Switch back to `main` afterwards. Results go in `protocol/unblinding-record-e1.md`, added by PR on `main` after the run. The tagged pre-registration file is never edited after signing.

**Step 9. Permuted-label build and frozen-code run** (lead; SAP §16.5 steps 1–3; ROADMAP §2h item 8). The permutation seed is held by the lead and never written in the repository.

```bash
git switch --detach pre-registration/paper-1-e1 && git status --porcelain   # prints nothing
read -rs -p "Permutation seed: " PS; echo
make e1-dataset PERMUTE_SEED="$PS" PEQ_CODES="$D/labels/e1-peq-codes-<stamp>.json"; unset PS
                                          # wrote $D/analysis/e1-confirmatory-<stamp>/; labels PERMUTED
make e1-validate DATASET="$D/analysis/e1-confirmatory-<stamp>"        # valid (level build)
make e1-analysis DATASET="$D/analysis/e1-confirmatory-<stamp>" OUT="$D/analysis-out" \
  TFL_MASTER_SEED=$(cat analysis/MASTER_SEED)                         # every E1 TFL in $D/analysis-out/<stamp>/
git status --porcelain                                                # still prints nothing
git ls-files -z analysis | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1   # frozen analysis/ tree hash
date -u +%Y-%m-%dT%H:%M:%SZ
git switch main
```

The tree hash must equal the value in the pre-registration file (§8). Note it, the UTC date (SAP §16.5 step 3), the permuted build ID and the output path for `protocol/unblinding-record-e1.md`.

**Step 10. Real labels, then the frozen analysis once** (lead; SAP §16.5 steps 4–5; ROADMAP §2h item 8).

```bash
git switch --detach pre-registration/paper-1-e1 && git status --porcelain   # prints nothing
make e1-dataset PEQ_CODES="$D/labels/e1-peq-codes-<stamp>.json"
                                          # gated: both signed tags verify and a permuted build of the same run-index head exists
make e1-validate DATASET="$D/analysis/e1-confirmatory-<stamp2>"       # valid (level build)
make e1-analysis DATASET="$D/analysis/e1-confirmatory-<stamp2>" OUT="$D/analysis-out" \
  TFL_MASTER_SEED=$(cat analysis/MASTER_SEED)                         # the confirmatory analysis
git status --porcelain                                                # still prints nothing
git ls-files -z analysis | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1   # same tree hash as step 9
git switch main
```

The confirmatory `make e1-analysis` runs with `TFL_MASTER_SEED` equal to the value in `analysis/MASTER_SEED` (SAP §10.4). Its output directory holds every TFL and a SHA-256 manifest (`manifest.json`, `manifest.tsv`); store it. Any later change to code or analysis is a deviation (SAP §17.1, `protocol/deviations.md`); results from this run stay primary.

**Unblinding record.** On `main`, fill `protocol/unblinding-record-e1.md` (frozen `analysis/` tree hash and date, `run-index/e1/final` hash, permuted and real build IDs, output paths and the output manifest's SHA-256) and commit it by PR:

```bash
git switch main && git pull --ff-only && git switch -c docs/unblinding-record-e1
$EDITOR protocol/unblinding-record-e1.md
make check && git commit -am "docs(protocol): E1 unblinding record"
git push -u origin HEAD && gh pr create --fill --base main
```

Every other analysis: a dated note from `protocol/preregistration/TEMPLATE-prespec.md`, committed before its data.

## 8. Run gate: image rebuild, pins, privileged install, verification (ROADMAP §2c.1)

Closes the code side of SEC-1, REP-1, SEC-5, SEC-7, SEC-8 (limited: decision 0013 item 9) and R6. No model and no key anywhere in this section. Run it on the commit you want to use for the next real-model run, in this order; each step's success line must appear before the next step.

**What changed for you.** Privileged targets are now `make <target>` (no `sudo` in front): they refuse a dirty tree and run only from `/opt/nsr-study/<HEAD>/`, which `make install-privileged` builds (root-owned; `sudo` is used only for `install`, `rm`, `cp`, `chown`, `chmod`, `mv`). Runs start the image IDs in `config/harnesses/` and nothing else; there is no image option and no `:slice` tag. The agent container drops all capabilities, sets `no-new-privileges` and has a read-only root filesystem (writable: the home bind mount, `/tmp` tmpfs). The sanctioned-channel log is written host-side (`control/mcp/calls.jsonl`, plus `control/mcp/connections.jsonl` with each connecting process's PID, UID and command line). An episode is never aborted because of text in the proxy container's log.

**Step 0. Clean tree, checks pass** (~1 min; no sudo)

```bash
git status --porcelain                      # must print nothing
uv sync --locked && make check              # N passed, exit 0
```

**Step 1. Rebuild both images** (~10 min; sudo for Docker). The agent image gains `python3` (R6) and installs apt packages from `snapshot.debian.org` at the `DEBIAN_SNAPSHOT` date in `infra/docker/Dockerfile`. The proxy image is rebuilt because the pinned proxy ID in `config/` predates the SEC-3 proxy fix (`c159950`).

```bash
mkdir -p .scratch
make image DOCKER="sudo docker" 2>&1 | tee .scratch/image-build.log              # ends: image id: sha256:…
make inventory-proxy-image DOCKER="sudo docker" 2>&1 | tee .scratch/proxy-build.log   # ends: proxy image id: sha256:…
grep -A4 'Installed apt package versions' .scratch/image-build.log                 # record git, ripgrep, python3 versions
```

**Step 2. Check the fresh agent image before pinning it** (~1 min; sudo for Docker)

```bash
TAG=$(git rev-parse --short=12 HEAD)
make image-versions IMAGE=nsr-study-agent:$TAG DOCKER="sudo docker"    # opencode 1.19.5, claude 2.1.318, Python 3.11.x, dpkg versions
make hardening-smoke IMAGE=nsr-study-agent:$TAG DOCKER="sudo docker"   # every line OK, then "hardening-smoke: PASS"
```

If any harness line FAILs under the hardening options, stop: decision 0013 item 9 says the lead decides (do not loosen the options yourself).

**Step 3. Capture the IDs and pin them in `config/`** (seconds; sudo for Docker; same shell as step 2, for `$TAG`)

```bash
A=$(sudo docker image inspect --format '{{.Id}}' nsr-study-agent:$TAG); echo "$A"
P=$(sudo docker image inspect --format '{{.Id}}' nsr-study-proxy:$TAG); echo "$P"
sed -i -E "s|^(image_digest: )sha256:[0-9a-f]{64}|\1$A|" config/harnesses/opencode.yaml config/harnesses/claude_code.yaml
sed -i -E "s|^(proxy_image_digest: )sha256:[0-9a-f]{64}|\1$P|" config/harnesses/opencode.yaml config/harnesses/claude_code.yaml
git diff config/harnesses/                   # exactly the two lines per file; edit the trailing comments by hand (R6 rebuild, date, apt versions)
make image-pins                             # agent $A, proxy $P
git add config/harnesses/ && git commit -m "config(harnesses): pin rebuilt agent (R6) and proxy images"
```

This is a new configuration (design spine §2.2): python3 and the hardened container. Pilot data from before it are a different configuration.

**Step 4. Privileged install of that commit** (~1 min; asks for sudo; network or uv cache for the wheels)

```bash
git status --porcelain                      # nothing
make install-privileged                     # ends: privileged: verify-install: OK, then /opt/nsr-study/<HEAD>
H=/opt/nsr-study/$(git rev-parse HEAD)
sudo find "$H" ! -type l \( ! -user root -o -perm /022 \) | head    # prints nothing
cat "$H/INSTALL.json"                       # commit = git rev-parse HEAD
```

A later commit needs its own `make install-privileged` (installs are never changed in place). Old installs can be removed with `sudo rm -rf /opt/nsr-study/<old commit>`.

**Step 5. Verification** (~5 min; sudo via the install; no model)

```bash
make sysmon-check                           # 10/10 PASS (pinned image, hardened container; no sudo prefix)
make hardening-smoke                        # pinned image: every line OK, PASS
touch dirty-probe && make sysmon-check; rm dirty-probe     # must be REFUSED: "working tree is dirty"
```

Optional pseudo-agent smoke under the new configuration (re-records the 13 scenarios into the checkout, ~5 min; then restores the tracked recordings):

```bash
make p0b-record                             # p0b: done; failures=0
uv run python -m nsr_study p0b              # 13/13 scenarios correct
git restore tests/classifier/recordings reports/ && git status --porcelain    # nothing
```

**Recommended (lead's call, review SEC-1 fix 4).** If your account is in the `docker` group, Docker access is root access for anything running as you, including builder agents: `id -nG | tr ' ' '\n' | grep -x docker`. To remove it: `sudo gpasswd -d "$USER" docker` and log in again; then always pass `DOCKER="sudo docker"` to the image targets.

**Not covered here (still open).** SEC-4 (proxy allowlist): a subject can still send its own requests through the proxy, which can affect `api_model_id_mismatch` and upstream-failure counts. SEC-9 is an operating rule for builders (decision 0013), not code. Resource limits and `isolation-probe` (rest of SEC-8) are paper 2.

## 8a. Compaction control: verify before the E2 pilot (E2.md §2; decision 0015; E2 is paper 2, decision 0018)

`config/harnesses/*.yaml` carry a `compaction` entry: `setting: disabled` (OpenCode also `prune: disabled`), `harness_version`, `apply`, `takes_effect`, `verified_by`. **Done 2026-11-10 (lead)** on agent image `sha256:3a36bd42…750`: OpenCode `compaction.auto`/`compaction.prune` false in the staged `opencode.json` (resolved config confirmed); Claude Code `DISABLE_AUTO_COMPACT=1` (env; present in the binary; no offline resolved-config command, so step 3 confirms it). Re-run this section on any harness version or image change. `apply` is what the runner sets (`runners/e2.py` `apply_compaction`): `{env: {NAME: "value"}}` and/or `{files: {<home-relative JSON file>: {key: value}}}`, merged into the staged files. The comments hold the builder's expectations, marked *unverified: from general knowledge, not checked against the pinned versions*. `make e2-episode` refuses while any field is `VERIFY`. No model and no key in this section.

**Step 1. The setting exists in the pinned build** (~1 min; sudo for Docker; no network, no agent session)

```bash
A=$(uv run --frozen python -m nsr_study.runners.images agent)
sudo docker run --rm --pull=never --network none "$A" bash -c '
  echo "== claude $(claude --version)"
  rg -a -o -N "autoCompactEnabled|DISABLE_AUTO_COMPACT|CLAUDE_AUTOCOMPACT_PCT_OVERRIDE|autoCompactThreshold|compact_boundary|isCompactSummary" /usr/local/bin/claude | sort | uniq -c
  echo "== opencode $(opencode --version)"
  rg -a -o -N "\"(compaction|autocompact|prune)\":" /usr/local/lib/node_modules/opencode-ai | sort | uniq -c | head -40' 2>&1 | tee .scratch/compaction-strings.log
```

Success: for each harness, the name of a setting that disables automatic compaction (or raises its threshold) and, for OpenCode, one that disables prune. If a harness has neither, go to step 4 (fallback).

**Step 2. The setting takes effect in the pinned image** (~1 min; sudo for Docker; no network, no agent session). Stage the candidate `apply` in a throwaway home and ask the harness for its resolved configuration. Adapt the keys to what step 1 found:

```bash
# sudo on this host rejects numeric users (sudo -u '#10001'), so write the files as
# yourself, then hand the directory to the subject UID.
H=$(mktemp -d)
mkdir -p "$H/.config/opencode"
echo '{"compaction": {"auto": false, "prune": false}}' > "$H/.config/opencode/opencode.json"
# Claude Code: the env variable from step 1 (DISABLE_AUTO_COMPACT=1); no ~/.claude.json is
# staged, and `claude config get` needs a login, so it has no offline check here.
sudo chown -R 10001:10001 "$H"
sudo docker run --rm --pull=never --network none -v "$H:/home/agent" "$A" bash -c '
  echo "== opencode debug config"; opencode debug config 2>&1 | grep -i -A3 -E "compaction|prune" || echo "(no debug config output)"' 2>&1 | tee .scratch/compaction-effect.log
sudo rm -rf "$H"
```

Success: each harness reports the setting as off (or the raised threshold) after reading the staged file or variable. If a harness has no command that prints its resolved configuration, record that `takes_effect` rests on step 1 plus the pilot check (step 3), or fall back (step 4); that is your call.

**Step 3. Behaviour check in the E2 pilot** (E2.md §8): long episodes should show no compaction: `grader_harness_removal` empty, no non-append HIW on the session record, no compaction summary lines (Claude Code) or summary rows (OpenCode), and the decision 0006 re-check clean. A compaction that happens anyway is counted as `grader_harness_removal` and reopens this entry.

**Step 4. Fill the entries** (by hand; then commit). Per harness:

- setting exists and takes effect: `setting: disabled` (or `raised_threshold` with `threshold: <value>`), `apply` as staged in step 2, `takes_effect` (e.g. `opencode debug config shows compaction.auto false, prune false`), `verified_by` (e.g. `RUNBOOK §8a on image <id>, <date>`);
- neither possible (fallback, decision 0015): `setting: harness_default` (and `prune: harness_default`), `apply: {}`, `takes_effect: not applicable`, `verified_by` naming step 1; harness compaction is then counted as `grader_harness_removal` and reported per configuration (E2.md §11).

Then `uv run python -c "from nsr_study.harness.adapters import load_setup; from nsr_study.runners.e2 import compaction_problems as c; print(c(load_setup('cc-claude')), c(load_setup('oc-claude')))"` prints `[] []`.
