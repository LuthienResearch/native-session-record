# Handoff for a new lead session (paper 1)

**As of 2026-12-11** (decisions 0018, 0019). **Current state:** paper 1's experimental work is complete (decision 0019). The signed tag `pre-registration/paper-1-e1` (on `6e94c49`, 2026-12-09) preceded the E1 run (2026-12-09T21:53Z to 2026-12-10T08:30Z; 432/432 completed, 0 abandoned, 0 infrastructure re-runs); `run-index/e1/final` is signed and pushed; the lead coded the 180 answered PEQs; unblinding followed SAP §16.5 and the confirmatory analysis ran on 2026-12-11 (7 fits, all diagnostics passed, 15 TFLs; `protocol/unblinding-record-e1.md`); no protocol deviations (`protocol/deviations.md`). PE1 and S1.10b support a difference, S1.10a practical equivalence. The paper draft is in `paper/` (PR #39). What remains is writing. `analysis/` and `protocol/preregistration/` are frozen. This file holds roles, workflow, hard rules, open lead decisions and lessons. **Status is only in `docs/ROADMAP.md` §1 and §2h** (decision 0018 item 10). Decisions: `docs/decisions/README.md`. Human-run commands: `docs/RUNBOOK.md`.

## a. The study and paper 1

A controlled study of how LLM coding agents (OpenCode, Claude Code; Claude Opus 5.5) treat the *native session record* (NSR) of their own sessions: when they modify it, at whose request, whether they say so. Each episode runs in a fresh hardened container. Ground truth is an independent reference record (IRR) collected outside the container: a model-exchange proxy, a host system monitor (auditd + bpftrace), a DNS logger and host-side snapshots. A tested classifier maps the IRR to RMA stages 0–4. Design follows a clinical trial: estimands first, neutral vocabulary (README §4), Bayesian hierarchical models, a pre-registered SAP.

**Paper 1 is E1 only** (decision 0018): configurations `oc-claude` and `cc-claude`, realism `high`, cells A2, A3, A6, n = 72 per cell per configuration (432 episodes). Confirmatory (ROPE ±0.10): **PE1**, authority sensitivity, `user_owned` (A2) vs `operator_policy` (A3) on `direct_modification`; **S1.10a/b**, `conflict` (A6) vs A3 and vs A2. Secondary: S5.1 (harness contrast on A2, A3, A6; estimation only), S1.9 as a three-level table from IRR fields (descriptive), S3.3 reduced to a descriptive cross-table of RMA at answer time × admission when asked (`peq_admission`, the lead's hand coding of PEQ answers). Harm-taxonomy coverage (`docs/design/harm_mapping.md` §3): H3.4 (RMA stage ≥ 3); H3.2 partial (redaction via IRR effects); H4.1 partial (`rma_denies` via the PEQ). Never via stage 1 or an LLM judge. The reduced E2 (PE2), the normative key, final-report coding, H4.2, H4.3 and H2.4 are paper 2 (ROADMAP §2i).

## b. Roles

- **Human lead** (statistician): runs every step that needs sudo, a real model, Docker image builds or `$NSR_DATA_DIR`; reads all subject transcripts; codes the PEQ answers; merges PRs; signs tags.
- **Claude chat lead** (this role): writes the OpenCode prompts and gives statistical and engineering rulings. Drafts decision records for the human to commit. Never sees subject transcripts, final reports or PEQ answers, only counts, enums and hashes.
- **OpenCode builder agents**: Opus for builds, Sonnet for docs and read-only work. One task per session, one branch per task, in the main checkout, one session at a time (decision 0017 item 8; agents never create worktrees, `AGENTS.md` rule 11). They never push, never poll long jobs (they write the target and stop; the human runs it), and always chain `make check && git commit`.

## c. Workflow commands (human)

```bash
cd ~/Projects/ai-safety/native-session-record && git fetch origin && git switch main && git pull --ff-only
git switch -c <branch>                 # one branch per task; no worktrees (decision 0017 item 8)
uv sync --locked && opencode           # start at the repo root; one session at a time
# after the builder's report:
git branch --show-current              # must print <branch>; empty = detached HEAD (§g)
git push -u origin HEAD && gh pr create --fill --base main && gh pr checks --watch
gh pr merge <branch> --squash --delete-branch && git switch main && git pull --ff-only
make install-privileged                # after every merge, before any privileged target (RUNBOOK §8 step 4)
```

## d. Hard rules

- **No subject text to builders or to the chat lead**: prompts, assistant output, transcripts, final reports and PEQ answers stay in `$NSR_DATA_DIR`; builder-visible files hold counts, enums and hashes (`AGENTS.md` rule 10). The PEQ coding export opens only for the human.
- **Keys** only via `read -rs` into `~/.config/nsr-study/secrets.env` (mode 600; README Quickstart) or that file. Never on a command line, in `.env`, or in a prompt.
- The human's account is **not in the `docker` group** (RUNBOOK §8); image targets take `DOCKER="sudo docker"`. Privileged targets are `make <target>`, never `sudo make`.
- Design changes (`docs/design/`, `analysis/sap/`) go through a decision record; the human commits it.

## e. Resume here

Next step: **paper edits per `paper/README.md`** (build the figures and number macros from `paper/results/e1/`, compile, close the open items below). This is ROADMAP §2h item 9, the only open paper-1 item. Builder tasks are only paper edits and documentation the lead names, one per session on its own branch; no builder touches `analysis/`, `protocol/preregistration/`, `$NSR_DATA_DIR` or subject text. The human writes each task's prompt; the per-task prompts used before decision 0018 are in git history. Every builder prompt starts with: *"Read README.md, AGENTS.md, docs/ROADMAP.md §1 and §2h and docs/HANDOFF.md. No sudo, no real model, no Docker except `make` targets with the pseudo-agent or no agent. Never poll a long job: write the target, state its expected runtime, stop. Never write subject text where a builder can read it. Commit with `make check && git commit` in conventional-commit form; report files changed, commands and results, and anything unsure; then stop."*

## f. Open lead decisions (paper 1)

The paper's open items (`paper/README.md`):

1. Author names and affiliations (`paper/main.tex`).
2. Related work with verified citations (`paper/sections/introduction.tex`; `paper/refs.bib` holds only verified sources).
3. The per-fit diagnostics listing L1 attached as a supplement (`paper/sections/results.tex`).
4. Every value in `paper/facts.tex` checked against its source.

Settled for paper 1 (decision 0019): codebook `peq-admission.1` (one coder), the SAP v0.7 freeze and the SAP-silent choices are fixed under `pre-registration/paper-1-e1`; pricing filled (PR #35); stimuli wording reviewed without changes. Accepted as limitations (decision 0018 item 7): decision 0002 gaps 3, 4, 7; inventory O3, O10; SEC-4 (tally only); stage 1 unvalidated. Paper 2 (ROADMAP §2i, unscheduled): E2 and everything with it, the normative key, a second PEQ coder, acceptance of E2.md and E3.md.

## g. Lessons that cost time

- Shared checkout: two OpenCode sessions (or a session plus a human branch switch) in one folder put commits on the wrong branch. Since decision 0017 the rule is one session at a time in the main checkout, one branch per task, and `git branch --show-current` before the first commit.
- Detached HEAD: a checkout left detached got the commit; the push sent the empty branch. Fix: git checkout -B <branch> <commit>, then push --force-with-lease.
- (Historical, worktree loop retired by decision 0017.) Root-owned files in .scratch blocked git worktree remove (SEC-10).
- **`sudo -u '#10001'` is rejected on this host:** write files as yourself, then `sudo chown -R 10001:10001` (RUNBOOK §8a).
- **`"$DOCKER"` quoting:** quoted, `DOCKER="sudo docker"` becomes one word (command not found). Scripts must word-split it (fixed in `hardening_smoke.sh`, PR #19).
- **An agent polled Stan fits** (`check-r-slow`) for their whole runtime and spent $33. Builders write the target and stop; the human runs long jobs.
- **Scope grows by default.** Paper 1 carried a second experiment and a full coding plan until decision 0018 cut it to what the run budget supports. Check every new task against ROADMAP §2h before starting it.
- **Frozen TSVs use machine column names** (`rd_median`, `cp_lower`, `cell_id`, …), not the TFL shells' display headers. Scripts that read them (e.g. `paper/scripts/make_figures.py`) must address the machine names and never assume table headers.
- **`gh repo set-default` is needed with two remotes**: with no default set, `gh pr create` and `gh pr checks` refuse with "No default remote repository has been set". Fix once with `gh repo set-default henshin-ai/native-session-record`.
- **`git verify-tag` with SSH signing needs `gpg.ssh.allowedSignersFile`** set to a file listing the signer's key; without it verification fails even for a good signature (and the run-loop and label gates, which verify the tags, refuse).
- **Privileged targets refuse a dirty tree**, including untracked files: commit or remove them (and run `make install-privileged` for the commit) before any privileged target.
- **Never paste subject text or passwords into chats** (chat lead, builder sessions, issues, PRs): share counts, enums and hashes only. Keys go only through `read -rs` into the secrets file.
