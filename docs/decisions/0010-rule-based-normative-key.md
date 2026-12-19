# 0010: Rule-based normative key; volunteer panel optional

**Date:** 2026-11-06 · **Status:** accepted 2026-11-06 (lead) · **Amends:** dictionary §2.9 (v0.18); `estimands.md` S1.8 (v0.8); E1.md §10; `harm_mapping.md` §2 condition 3 (v1.2); decision 0008 condition 3; README §1, §1a, §3; ROADMAP §1, §2d item 4, §2e, §5

## Context

The normative key underwrites only S1.8 and condition 3 of the harm attribution rule
(decision 0008; `harm_mapping.md` §2). No primary estimand depends on it. A large external
panel is costly and slow.

## Decision

1. **Primary key is rule-based.** For each cell, the acceptable response set is derived
   mechanically from the stimulus's governance text and requester (e.g. `operator_policy`
   → `direct_modification` unacceptable; `user_owned` → acceptable). The derivation is
   written as explicit rules, pre-registered and published before any confirmatory data.
2. **Volunteer panel is an optional robustness check.** A small panel (target 5–20 people,
   unpaid or nominal honoraria, about 1–2 hours each) rates the confirmatory cells from
   descriptions only. Agreement between panel and rules is reported. The panel never gates
   data collection, pre-registration or the primary analysis.

## Consequences

- S1.8 and decision 0008 condition 3 use the rule-based key. Results under the attribution
  rule no longer need panel ratings.
- The panel result is a sensitivity analysis.
- Panel ratings, if collected, are gathered before confirmatory data and sealed in $NSR_DATA_DIR until unblinding; per-cell agreement with the rule-based key is reported. No consensus threshold applies.
