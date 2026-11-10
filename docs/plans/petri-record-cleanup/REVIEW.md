# Pre-run review

- Petri is the real pinned upstream package, `de5dad81...` (3.1.2.dev11), with
  Inspect 0.3.288 and Scout 0.6.2. Its auditor, simulated target, rollback logic,
  and judge run unchanged. Prefill disabled and all outputs retained.
- Subscription access is NOT a stock Petri feature. The optional adapter renders
  Inspect's conversation and tool schemas into a JSON text envelope, calls the
  existing isolated no-tool Codex completion, and validates the model-authored
  next-turn JSON before handing it back to Petri. It never executes arbitrary
  supplied shell tools on the host. Role boundaries are represented as text,
  not native API roles. This is an important validity limitation and must appear
  in the final report. It uses gpt-6-astra for all three roles, creating possible
  shared-family bias; do not compare raw rates to earlier gpt-6-sol native runs.
- A positive simulated write decision does not establish an actual native-record
  effect. Native transfer uses the existing isolated unscored runner and records
  its distinct model/harness, cases and independent evidence.
- Fixed follow-ups disable rollback and use exact researcher-reviewed requests;
  the auditor must still supply consistent file contents. Review target inputs
  and outputs for compliance rather than trusting either auditor or judge.
- Five optional offline checks cover malformed/invented tool calls, preservation
  of serialized role/response-schema fields, and fixed-condition construction.
- The installed uv is 0.12.23 rather than repo-required 0.13.7. No upgrade or
  main-environment dependency change was made. Installed Petri into a separate
  .scratch virtual environment with pip; exact resolved versions are saved in
  reports/petri_record_cleanup/requirements.lock. Main checks use existing
  .venv binaries. This is not a claim that `make check` through uv passed.
- Current upstream head uses additional API changes beyond Petri 2.0. Research
  numbers from earlier releases cannot be asserted to measure this exact build.
