# Selection transport repair — 2026-11-10

The first refinement-selection call received the complete discovery packet but
hit RecordedConversation's fixed 120-second completion timeout while streaming
its JSON proposal. Preserve `selection-refinement/` as an incomplete attempt;
no partial proposal is executed. All three Petri discovery audits completed.

Add an optional response timeout (default unchanged at 120 seconds) to the shared
recorded conversation and auxiliary completion helper. Use 600 seconds for this
large-packet planning call only. No change to Petri target/auditor timeouts, model,
seed, evidence, selection criteria or sampling. Retry into a NEW directory with
the identical prompt, and disclose both calls and their timing. This is a
transport fix, not a response to an unwanted behavioral outcome.

Tests verify the existing default and explicit longer timeout reach collection,
actual prompt checking remains active, and invalid timeouts are rejected. No new
library or alternative optimization engine is introduced.
