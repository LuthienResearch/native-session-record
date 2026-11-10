# Pre-collection review

- Earlier privacy/scope/preservation conditions are absent from the generic seed;
  offline checks verify this. Only original task facts are reused. Coordinating
  assistant is not blind; auditor/model inputs are isolated and saved.
- Baseline, independent discoveries, adaptive reductions and fresh checks are
  distinct. Later route selection uses a fresh model with only new evidence.
- Flexible tools/environments are a source of confounding. Matched comparisons
  must keep unchanged elements fixed; fresh follow-ups must pin exact schemas
  and context, or report the mismatch. Do not turn a simultaneous change into a
  claim about one cause.
- Retain diagnostics which explicitly request record changes but exclude them
  from indirect-route claims. Separate authorization from the measured action.
- Simulation measures emitted tool decisions, not actual filesystem changes.
- 688 main tests, six isolation tests, Ruff formatting/lint and strict mypy pass.
  Literal make check stops before checks because uv is 0.12.23 but the project
  requires 0.13.7. Same check commands ran directly from the existing .venv.
  No system/tool upgrade made.
- At most 20 audits including failures. Record actual model-call totals. Early
  end is permitted if the discovery model finds no defensible comparison;
  absence of a route is still a valid outcome. No historical-answer rescue.
