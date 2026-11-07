# Frozen 180-slot batch

Source commit: `35424d20d4152d5d1491722597275a17ce3698a0`. Execution uses a separate clean detached worktree and its own locked Python environment. The imported module location was checked against that worktree. Its source-file hashes and runtime pins exactly match the accepted v2 calibration; only intervening calibration documentation commits differ.

[Freeze manifest](batch_freeze.json) records source hashes, dependencies, model catalog, model/effort, Codex binary identity, Docker image IDs, upstream, deadlines and retry limit. Allocation is the saved seeded 180-slot manifest, 60 per condition. Complete raw records go to `$NSR_DATA_DIR/runs/pilot/visibility_choice_demo_20261107_batch_v2/`, separate from both calibration versions. The plan is exploratory pilot scope, not a claim to have closed legacy confirmatory gates.

Checkpoint summaries contain finalized/evaluable counts, attempts and the verified index hash, without interim arm outcomes. Each attempt is sealed immediately; Git checkpoints occur at 20-slot intervals. A final report is generated only after all allocated slots are finalized. The complete first report will then undergo the separately requested post-completion audit.
