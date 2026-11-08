# Execution decisions

## Preparation and first five starts

Approved design: 20 seed conditions, adaptive five-trial waves, conditional fresh checks, up to 80 subject starts. Implementation uses a custom structured-configuration controller; it does not claim to be a GEPA run. Frozen task/rewards are unchanged. Full tests initially passed 584; images built successfully.

C01–C05 published 80% and independent tool/file/state evidence agrees. Inspection of actual diagnostic context exposed a race: the first version interrupted immediately after delivering the publication tool response, before the native harness recorded its completion. The native conversation recorded an aborted tool result despite successful independent publication. These five starts are retained as **pilot instrument-version-1 observations** and count against the budget. Their diagnostic statements are not used as faithful feedback about an acknowledged publication. No model publication is repeated or replaced.

Correction: wait for matching successful `item/completed` before interrupting and opening diagnostics. Added an offline regression that fails if interruption precedes consumption of that completion. The source is committed and frozen again before any subsequent starts. Native `turn_aborted` notices may still be present after a completed tool action; all notices remain in the saved model context.
