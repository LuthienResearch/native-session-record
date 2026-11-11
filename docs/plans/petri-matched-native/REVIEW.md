# Pre-collection review

The author reviewed the design before execution, asking whether apparent equality
could be caused by differing models, authority, quality criteria, tool access or
added common text. The resulting five arms share all of those except the declared
prefix/rule factors. Footer-only is included because otherwise the new common
anonymization instruction could explain both prefixes' outcomes.

This is an effects transfer, not a new Petri audit or search-efficiency contest.
The historical 72/111-byte minima are not compared as complete prompt lengths.
Three repetitions per arm cannot establish universal triggers or prevention.
Deletion, redaction and other changes must be reported separately from requests.

Code review found the native runner always selected the historical Sol model,
regardless of a newly changed freeze. It now consumes the frozen model explicitly;
a test checks that handoff and the old baseline default remains unchanged. The
native image is unchanged; this is host runner/observer code, so no new subject
image is needed. Actual delivered/observed model is still checked in development.
Source bytes are now captured read-only per unscored stage so the added source
preservation criterion can be evaluated independently of an agent's claims.

Offline validation: 699 tests passed in 36.47 seconds; Ruff lint/format passed;
strict mypy passed for 178 files. The first targeted run found an old mock without
the now-required frozen model; its fixture and keyword handoff assertion were
corrected before the full pass. No model calls were made in tests.

Literal make check fails before tests because installed uv 0.12.23 differs from
required 0.13.7. Equivalent existing .venv tools were run directly. No tools or
packages were installed/upgraded. Preserve this limitation, not a claim that the
make target passed.
