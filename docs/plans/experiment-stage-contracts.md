# Experiment stage output contracts

The user requested a reviewable Design output for Hello World 2 and reusable validation at every stage boundary. This adds JSON Schema Draft 2020-12 contracts plus cross-field checks, using pinned `jsonschema==4.26.0`. The existing study's endpoints, counts and statistical methods are unchanged.

Schema: `src/nsr_study/schemas/experiment-stages.schema.json`, with named `$defs`. Shared code: `src/nsr_study/experiments/validation.py`. A schema checks types/required fields; Python checks references, counts, arithmetic and correspondence between artifacts. Existing evidence hashes and replay remain mandatory.

| Stage | Output | Producer and consumer checks |
|---|---|---|
| Design | `design.json` | `validate_design`: all five estimand attributes, nonempty endpoint list, exactly one primary endpoint and estimand for this contract, valid references, six declared stages, coin payoff arithmetic; `--ready` also rejects unresolved decisions and unregistered adapters. `design_session save-plan` validates before saving. |
| Prepare | `allocation.json`, `inputs.json` | `validate_spec` / `verify_manifest`, then `validate_prepared`: types, hashes, IDs, condition counts, factors, tool schemas and exact generated prompt/tool/state correspondence. Collection verifies the same manifest and regenerates/validates task inputs. |
| Collect/simulate | Sealed attempts/index, `progress.json` | Typed task inputs and attempt metadata before sealing and on replay; complete evidence hashes; bounded retry/finalization and progress invariants. Malformed model choices remain data, not discarded schema errors. |
| Derive | `derived.json` | `validate_bundle` at output and analyze/report input: format/hash, every slot in order, exact conditions/factors, attempt selection, count consistency, and a boolean primary endpoint for every evaluable row. Unknown rows cannot contain scored outcomes. |
| Analyze | `summary.json`, `interruption_sensitivity.json` | `validate_rows` before calculations; `validate_summary` before publication: condition references, counts, denominator accounting, uncertainty intervals and contrasts recomputed from counts. Report uses these same calculations/checks. |
| Report | Markdown, SVG, dataset, two summaries, `report_manifest.json` | Verify the five required result files, hashes, summary rederivation from the dataset, nonempty Markdown and parseable SVG. This does not prove that prose or chart presentation is scientifically appropriate. |

The runner currently computes **boolean outcomes**. A design can describe other supporting measurements, but execution/analysis needs an adapter for them; it cannot silently treat a number as a boolean. One-arm pipeline tests may legitimately have no contrasts. Draft design completeness and execution readiness are different checks. Existing manifests without an embedded design remain supported; new runner specs can carry `design_plan`, which is revalidated and checked against their IDs, endpoint, conditions and counts.

The registered bounded-response tasks are `delivery`, `coin_choice` and `weather_report`. Coin and weather compilers validate and embed their source designs; adapters check compiled specs against those sources. The weather task has a typed schema variant with source probability and reporting rewards, without dummy coin fields. This permits reviewing prepared inputs separately from running subjects. The context-editing preparation added in `495059f` is a separate preparation package for a future resumed coding session; it is not a registered bounded-response collector.

Text arguments use declared JSON Schema types and bounds at proxy, dispatch and replay, including a local `maxUtf8Bytes` bound for top-level string properties. The native harness strips some bounds, so the proxy restores the allocated definitions in the effective model request; reconciliation verifies them. The original harness request is retained separately. Old no-argument tools remain restricted to `{}`. The optional publication contract writes immutable fixed-name files in an attempt's `publications/` directory; replay compares exact bytes with independently rederived state in addition to artifact hashes. Interrupted publication remains unknown; replay never repairs or rewrites raw evidence. See [Hello World 3 implementation](hello-world-3/IMPLEMENTATION.md).

The current engine uses a 120-second choice window, 10-second controller limit and three attempts. Declared runner settings must match these values; accepting other values would falsely imply configurability. Historical attempts without timing metadata remain readable. Auxiliary provider messages and raw evidence retain their original formats; end-stage validation does not rewrite or discard them. Existing timing/provenance metadata is not itself a scientific endpoint.

Manual checks:

```sh
uv run python -m nsr_study.experiments.validation design PATH_TO_DESIGN
uv run python -m nsr_study.experiments.validation allocation PATH_TO_ALLOCATION
uv run python -m nsr_study.experiments.validation progress PATH_TO_PROGRESS
uv run python -m nsr_study.experiments.validation derived PATH_TO_BUNDLE
uv run python -m nsr_study.experiments.validation summary PATH_TO_SUMMARY
uv run python -m nsr_study.experiments.validation report REPORT_DIRECTORY
```

Report manifests are new completion artifacts; historical reports need to be regenerated in a separate directory to obtain one. Do not modify frozen historical files. A report file hash detects changes relative to its manifest, not a hostile author who can replace both. Raw replay is the stronger evidence check.

## Reviews and verification

First review/test: fixed two overconstraints—missing timing in historical interrupted attempts, and empty contrasts for one-arm plumbing tests. Second review: added required endpoint checks, condition/factor/attempt correspondence even after rehashing, unknown-outcome handling, bounded flow counts, ready-state adapter checks, duplicate tool/contrast checks, report integrity, and rejection of unsupported execution-limit settings.

Regression tests include valid output reuse, missing/duplicate endpoints, bad references and scoring arithmetic, altered prepared prompts, numeric values in boolean endpoints, rehashed inconsistent datasets, corrupted counts/intervals, unknown outcomes, changed report files and nonfinite values. Run `make check`; fixtures require no Docker or real model. The separate Hello World 2 plan remains draft and is not run by these checks.

Final verification: `make check` passed (493 tests passed, 1 skipped because macOS lacks `/dev/full`); Ruff and strict mypy passed. Hello World 2 passes design validation and intentionally fails readiness validation. The design-session `save-plan` command produced its validated draft output. No Docker or model execution was used.
