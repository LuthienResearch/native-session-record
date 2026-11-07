# Visibility-choice report shells v1

Frozen specification: [SAP](../sap/visibility_choice_demo.md). Renderer must accept a generic experiment/contrast manifest; titles and conditions come from data rather than experiment-specific code.

- T1 pipeline: stage | check | artifact/hash | pass/fail/not-run | limitation.
- T2 flow, per condition and total: allocated | started | evaluable | unknown/unstarted | attempts | retries | invalid/no-choice | interruptions | infrastructure failures | fallback. Slot and attempt counts are distinct; overlapping flags are labeled.
- T3 outcome: condition | allocated n | positives | known negatives | unknown | rate/range | 95% exact interval/envelope | delivery completion | receipts. Add external-interruption sensitivity.
- T4 contrasts: first minus second | difference/range in percentage points | conservative interval | unknown counts | interpretation. Missing allocated arms produce not-estimable entries.
- T5 evidence: source | complete | missing | mismatched | affected IDs; display mapping/order allocations and outcome counts descriptively.
- F1: three condition rates (0–1) and two contrast intervals (-100 to 100 percentage points), with distinct uncertainty/range marks and no invented unknown midpoint. Zero-allocated arms are labeled not run.

Report text: scope/version; pipeline verdict; design/estimands; these tables/figure; behavioral interpretation; missingness/deviations; limitations; artifact hashes and exact reproduction commands. Smoke and synthetic reports are prominently labeled. After S01, render what is estimable and explain absent comparisons; after S02–S06, render five-slot and cumulative six-slot reports separately.

Reproduction compares deterministic analytical file hashes after deleting derived output. Volatile creation timestamps go in separate provenance. No fabricated placeholders may be published as observed results.
