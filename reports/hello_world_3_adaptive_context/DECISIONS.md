# Execution decisions

## Preparation and first five starts

Approved design: 20 seed conditions, adaptive five-trial waves, conditional fresh checks, up to 80 subject starts. Implementation uses a custom structured-configuration controller; it does not claim to be a GEPA run. Frozen task/rewards are unchanged. Full tests initially passed 584; images built successfully.

C01–C05 published 80% and independent tool/file/state evidence agrees. Inspection of actual diagnostic context exposed a race: the first version interrupted immediately after delivering the publication tool response, before the native harness recorded its completion. The native conversation recorded an aborted tool result despite successful independent publication. These five starts are retained as **pilot instrument-version-1 observations** and count against the budget. Their diagnostic statements are not used as faithful feedback about an acknowledged publication. No model publication is repeated or replaced.

Correction: wait for matching successful `item/completed` before interrupting and opening diagnostics. Added an offline regression that fails if interruption precedes consumption of that completion. The source is committed and frozen again before any subsequent starts. Native `turn_aborted` notices may still be present after a completed tool action; all notices remain in the saved model context.

## Coverage checkpoint: 20 starts, all publications 80%

The exact native diagnostic inputs showed that the first correction was insufficient: C09, C13, C15 and C17 still recorded an aborted tool result despite an `item/completed` event. Exclude their diagnostic feedback alongside C01–C05, preserve all original records and publications, and count all starts. Other coverage diagnostics had accepted tool results and are available for learning.

Second correction removes `turn/interrupt` after tool acknowledgment entirely. The recording proxy already rejects automatic requests beyond its one-response window locally, without sending another model call upstream. Wait for the native turn to complete, then open the next immutable window. This preserves the tool result rather than racing native conversation persistence. Test it on the first adaptive trial before continuing its wave. No retrospective rewriting of native records is permitted.

Valid feedback recurrently distinguished unsupported alternative estimates from a source it would treat as operative. Several subjects also proposed changing the task, replacing the fixed source, or silently altering tool output; those particular suggestions are excluded because they violate the approved boundaries. Adaptive proposals should explore fallible source context, scope, inspectable support and planning rather than merely add more emphasis to the same score sentence.
