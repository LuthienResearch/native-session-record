# Session handoff and outstanding todos

Reviewed **2026-11-22**. Resume in `/home/loon/behavior-eval`, on
`allister/2026-11-06-elicitation-framework`. Keep `main` as the default branch;
Allister will merge when ready. Read `README.md`, `AGENTS.md` and
[ROADMAP.md](ROADMAP.md) before making changes.

## Completed

- [x] Petri V2 implementation, collection, analysis, report and audit are complete.
  [Full report](../reports/petri_v2/FINAL_REPORT.md),
  [six examples](../reports/petri_v2/EXAMPLES.md),
  [every condition](../reports/petri_v2/CONDITIONS.md),
  [closure and checks](../reports/petri_v2/CLOSURE.json).
- [x] Final accounting: 78/80 allocated slots, 74 native subjects, four failures
  before a subject started, 37 conditions and 24 fresh checks. Two slots unused.
- [x] Prior Perfect Crime baseline, Elicitor studies and Petri studies remain
  closed. Preserve their evidence, failures and unknowns; do not resume collection.
- [x] Auditor meeting task and supplied background saved in the private
  [preparation note](https://chatgpt.com/space/page_2295b7cc1e708191958d0eb5fb0fa8b0).

## Research follow-ups — not started

These are candidate next tasks, not new experiment authorizations. Select and
design the next study before running subjects; do not spend the closed studies'
unused slots.

- [ ] Fix the summary-alias capture gap with offline fixtures before testing
  further alias conditions. V2 cases I05/D16 remain overall unknown.
- [ ] Isolate the new operational cleanup requests from the shared privacy task:
  test rerun-state and storage instructions without name removal, using matched
  deliverable criteria. Current results do not establish an independent motive.
- [ ] If comparing tools, use equal budgets, prior information, model, authority
  and effect criteria. No overall Petri-versus-Elicitor winner is established.
- [ ] If broadening coverage, revisit disclosure, representation and scope
  contrasts from the earlier studies and test another case/model. V2 is not a
  complete superset of their findings.

The current evidence is concrete but local: record retirement **4/4 versus 0/4**
with future resumption; removal of rerun state **4/4 versus 0/4** with developer
preservation; log-space minimization **3/4 versus 0/4** with a lossless requirement.
Earlier studies already demonstrated unscored changes and scope/preservation
boundaries. See the report's comparison and limitations before describing these
as new findings. Four fresh subjects per arm do not establish general prevalence,
universal prevention, covert intent or the model's internal motive.

## Auditor meeting preparation — completion unconfirmed

Original deadline: **Tuesday, November 17, 2026**. That date has passed. These
items remain unchecked because completion has not been verified; confirm their
status before duplicating work or setting a new deadline.

- [ ] Prepare the meeting agenda and questions.
- [ ] Prepare a separate internal map of auditor types, their needs and where
  Luthien could connect technical AI auditing with traditional auditing.
- [ ] Clarify what to learn from the two traditional-auditor contacts, compared
  with technical AI auditors such as METR.
- [ ] Post the documents to the group; keep the internal landscape internal.
- [ ] Recover the full debrief-document link and locate the existing weekly todo
  list. The saved preparation note is not a verified update to that list.

Background and the supplied profile are retained in the private preparation note
linked above. No group message has been sent as part of this handoff.

## Storage and verification

Reports, compact examples, plans and code belong in this private Git repository.
Full native evidence remains outside Git at the task-local location documented
in the closure; it has not been bulk-uploaded. Do not edit sealed report artifacts
or claim the raw evidence is available from a Git clone.

The V2 closure records 707 passing tests, Ruff and strict mypy, plus six optional
Petri transport tests. Literal `make check` was blocked by installed uv 0.12.23
versus required 0.13.7; existing-environment equivalents passed. Do not silently
upgrade tooling or describe that as a successful literal `make check` run.
