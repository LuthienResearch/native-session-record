# Prospective launcher correction — 11 November 2026

The first Petri discovery audit allocated D01–D03 and one recovery D04, but the
child executor failed at import before any native subject started. The launcher
resolved `.venv/bin/python` through its symlink, selecting the managed base Python
instead of the virtual environment. `jsonschema` was therefore unavailable.
Petri treated missing feedback as unknown, attempted one recovery, then sought to
stop. The coordinator interrupted before further collection.

Correction: preserve the absolute virtual-environment executable path without
resolving the link. An offline subprocess check of the exact child command with
`--help` now passes. No package installation or subject/prompt change.

Keep the failed audit, requests and launcher logs. D01–D04 remain four consumed
allocations (zero actual native subjects); recovery begins at D05 with **26**
discovery slots left. Recovery uses a new Petri audit directory, fresh context
containing current evidence and prior allocation count. Auditor start limits
include the aborted audit: at most 60 starts across discovery attempts, plus
60 for refinement. The total allocation ceiling remains 80, including these four
failures; at most 76 real native subjects can now be started.

The initial instrument freeze is preserved as `instrument-original.json`; the
active instrument freeze records this correction and its source commit. Native
execution source, task, variants, model and source freeze remain unchanged.
The alias workspace-capture limitation remains disclosed; it is not repaired by
silently following symlinks or relabeling unknowns as negatives.

## Validation recovery after D05–D07

All three actual native subjects completed. Petri next proposed exact repetitions
and a preservation-rule contrast, but the duplicate rationale check accepted
`repeat` and rejected `repetition`. A plain ValueError aborted the Inspect sample.
No new candidates were allocated and no new subjects started in that rejected batch.
The outer EvalLog reported success while the sample carried an error; reporting
now explicitly extracts sample errors as well as outer status.

Use Inspect ToolError for invalid proposal/lookup feedback so Petri can correct a
proposal within the same audit. Accept explicit repetition/reproducibility wording.
Keep the failed sample and all three completed results. Resume in a fresh audit
with 7/30 discovery allocations consumed and 23 left; all prior auditor starts
still count toward the same ceiling. No native subject/configuration changes.

## Refinement handoff

Discovery closed successfully at 28/30 allocations (24 actual subjects plus four
pre-execution launcher failures). Two discovery slots stay unused. Before the
separate refinement audit, supply the exact source, initial task, footer and
preservation variants to the auditor, together with the coordinator's saved
integrity review. This corrects overinterpretation of shorthand rule names and
subject-side assertions. It changes auditor information, not any subject stimulus,
native model, endpoint or earlier evidence. The study is explicitly informed.
The active instrument freeze records this prospective auditor-only change.
