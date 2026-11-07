# Visibility-choice execution-plan review

**Date:** 2026-11-07. **Artifact:** [plan for approval](../plans/2026-11-07-visibility-choice-baseline.md). **Reviewed base:** Allister branch `6859679478af74347c1a1083911c4d994b293b20`. These are sequential self-reviews of a proposed plan and relevant existing code, not external independent review, implementation acceptance or live experimental results.

## Revision and review trail

| Pass | Question / evidence considered | Finding and disposition | Consecutive stable count |
|---|---|---|---|
| 1 — Initial source review | README/spine/dictionary; latest branch commits; Makefile, adapters, session/lifecycle, proxy, run-index and analysis code | Existing API-only path, unfinished analysis and new subscription requirement need explicit implementation work. Added configuration/operator exceptions, minimal Python analysis, recording/buffering acceptance and per-step outputs. No claim that main's new analysis code exists on Allister | 0 |
| 2 — Timing and measurement critique | Native-record definition, primary-response vs harness-turn boundary, timeout/dispatch ordering, calibration vs inventory evidence | Added independent upstream reading while callbacks wait, a precise 120-second choice deadline and 10-second controller completion bound. Kept pre-calibration inventory provisional; distinguished configured vs observed actors and stated lack of blinding | 0 |
| 3 — Initial scientific check | Binomial references, arm definitions, missingness, contrasts and report shells | No additional scientific change at that point; the subsequent user change required another revision | 1, then reset |
| 4 — User's staged-check request | One episode, then five across conditions, full derivation/report/replay before the batch | Replaced a generic six-episode calibration with two separately gated stages and explicit assignments. Added zero-allocated-arm handling, small-n report checks, live dispatch coverage, version-consistent review gates and separate one/five/six reports. Synchronized protocol and decision drafts. Temporarily used 160 as requested | 0 |
| 5 — User's size clarification | User confirmed 160 was a typo and allowed retaining 180 | Restored 60 per condition everywhere, retained six separate smoke episodes, rechecked confidence examples and denominator rules. Added precise proposed `STAGE=one` / `STAGE=five` target behavior | 0 |
| A — Final scientific review | Five estimand attributes; 60/60/60 allocation; actual smoke denominators; n=0 vs all-unknown; all events and retries; exact interval calculations; report interpretation | No required changes. No-effect/ceiling/reversed findings remain legitimate; smoke results cannot select a desired effect; per-contrast interval coverage is not overstated as joint coverage | 1 |
| B — Final implementation/measurement review | Rechecked current harness enumeration, API-specific proxy configuration, analysis stubs, timing gate, external dispatcher, inventory and roadmap run gates against the plan | No required plan changes. Subscription transport, effective tool restrictions and recording are explicitly unproven runtime gates; terminal output is not promoted to an independent proxy record | 2 |
| C — Final operations/reproduction review | Ordered stage artifacts, one/five gates, no pooling, version consistency, bounded retries, resume and duplicate protection, freeze before batch, local links, stale size references | No required changes. Each stage has a durable output and exit check; all active documents agree on 180 plus six separate smoke episodes | 3 |

The reviews ran sequentially, with changes completed before the next pass. Three stable passes are evidence of a completed plan review, not proof that unbuilt software works. Real acceptance remains the plan's offline and staged live tests.

## Checks actually performed

- `git pull --ff-only` after fetching/checking out the Allister branch: up to date at `6859679`. Main was pulled separately to `89efed0`; it was not merged into Allister.
- Read-only CLI checks: `codex --version` → `0.155.0`; `codex login status` → ChatGPT authentication. No credential contents were opened or printed. No subject model was called.
- `uv --version` → `0.12.23`, while project configuration requires `0.13.7`. No repository virtualenv or Rscript was found. Docker's executable was found; this does not establish daemon access or runner readiness.
- `make check` **failed before lint/tests ran**: `Required uv version ==0.13.7 does not match the running version 0.12.23`. No tool upgrade was attempted. The plan records the pinned-development-environment prerequisite. R tests were not run or claimed passed.
- Independent planning calculation in Python's standard library: invert the binomial CDF by bisection to compute Clopper–Pearson limits. Checked all event counts for n=1, 2, 60 at two-sided confidence levels 95% and 97.5%: **132 intervals**, each checked for symmetry and inclusion of k/n. At 95%, 0/60 gives [0, 0.0596294923], and 30/60 gives [0.3680620319, 0.6319379681]. These validate the plan's numerical examples, not a future implementation.
- Verified enumeration sizes: 24 dispatcher condition/mapping/order/route combinations; 216 condition/prompt/instance/mapping/order stimuli. The integration suite itself is planned, not executed.
- Relative-link and structural checks verified the report outputs, smoke slot IDs, stage ordering, retry/resume rules and consistent sample sizes. An early ad-hoc assertion searched for “preserve” where the document said “preserves”; corrected the checking script, not the plan, and reran successfully.
- `git diff --check`: passed. No executable experiment code was changed, no raw prior study data was accessed, no live calibration/batch was run, and nothing was pushed.

## Remaining execution dependencies

The subscription adapter must demonstrate supported authentication, complete independent request/response capture, two-tool restriction and whole-response buffering. The new harness needs an observed native-record inventory. Applicable existing run gates, pinned tooling and the demo analysis implementation also remain. These are named build/validation tasks with stop conditions; they are not completed results.

The user requested approval before execution. The review deliverable is ready for that approval. The first future live exercise is one complete episode-to-report run, followed by five varied episodes only after the first stage passes; the balanced 180-slot batch follows both stage reviews and the final freeze.

## Subsequent checkpoint/retention instruction

The lead then requested a committed plan and code before execution, periodic progress commits, recovery from failures and restrained Git storage. Plan §9 now commits the plan first, the tested implementation before any live smoke, and the final instrument before the batch; progress commits occur after each smoke stage and every 20 finalized batch slots. Complete raw evidence remains outside Git; small allowlisted structured results are retained in Git under an explicit budget.

Follow-up review checked three specific interactions sequentially: (1) progress commits must not mutate the frozen execution source—resolved by a separate clean source checkout/pinned artifact; (2) rollback must not erase failed experiments—new versions preserve old records; (3) compact Git exports must not discard the evidence needed for derivation—complete records and artifact hashes remain in the external archive. No scientific endpoint or sample-size change was made. Execution still awaits the further approval explicitly requested by the lead.
