---
name: improve-workflow
description: Apply the question, delete, simplify, accelerate, automate development process to a specified workflow or code path, one named step or the full sequence. Use when asked to challenge requirements, remove unnecessary process, or apply Musk's five-step method; not for ordinary bug fixes.
---

# Improve a workflow

Select the requested mode: `prepare`, `question`, `delete`, `simplify`, `accelerate`, `automate`, or `all`. A named mode runs only that mode. Without a mode, start with `question`; do not assume permission to run the entire sequence. `all` applies the five numbered modes in order, preparing a small executable example first when needed.

Scope the work to the user's chosen outcome. In this repository the user is the requirement owner; do not invent teams, signoffs or approval boards. Existing explicit authorization still applies. The skill does not authorize new model runs, publication, or access to unrelated raw data by itself.

Save decisions and evidence in one task-specific document under `docs/plans/`, reusing an existing document when appropriate. Record the input, output and verification for the requested mode; stop there. Use fresh sequential review after changes, not criticism of an unfinished moving implementation. Do not invent fixed review counts or completion guarantees.

## Modes

- **prepare:** expose the smallest useful stages, using existing functions and commands. Make inputs, outputs and sample counts explicit. Provide one-case offline checks and separate live execution. Record UTC start/end, monotonic elapsed seconds and status using the standard library. Do not build a scheduler, dashboard, plugin platform or general pipeline engine. Consult `docs/plans/visibility-choice-operator.md` for this repository's stage commands.
- **question (1):** list concrete requirements and their source. For each material assumption ask what user outcome it serves, what evidence supports it and what would happen without it. Classify as keep, change, remove candidate, or unresolved. A question is not a deletion. Preserve explicit scientific requirements unless the user changes them; implementation habits are not scientific requirements.
- **delete (2):** use the requirement decisions to remove unnecessary work in the requested scope. Search callers before removing code. Run the smallest meaningful check demonstrating that the required outcome survives. Record exactly what disappeared and what remains. Do not delete historical evidence, required validation, or change outcome definitions to make a result look better. Restore a removal if it breaks the intended outcome; there is no deletion quota.
- **simplify (3):** simplify only the necessary remainder. Seek fewer concepts/interfaces/dependencies, with equivalent required behavior. Do this only when selected or included in `all`.
- **accelerate (4):** use measured stage timings to address a demonstrated bottleneck; keep scientific and operational controls intact. Do not infer that faster means correct.
- **automate (5):** automate understood, repeated work after the earlier modes. Define observable success, failure and recovery. Do not automate a step that can be removed.

For experiments, distinguish quick development evidence from scientific results. A synthetic response proves plumbing, not model behavior; a single live episode proves neither an arm effect nor general instrument validity. Keep development runs and previously frozen results separate. Reuse valid collected records when testing analysis or reporting; do not recollect merely because a plot changed.

## Invocation examples

- `$improve-workflow prepare the visibility-choice experiment`
- `$improve-workflow question the requirements of this runner`
- `$improve-workflow delete unnecessary steps identified in the saved review`
- `$improve-workflow all for <specific workflow>`

The five-step order comes from Musk's [Everyday Astronaut interview](https://everydayastronaut.com/starbase-tour-and-interview-with-elon-musk/). The `prepare` mode and evidence records are this repository's practical adaptation. Codex discovers repo skills under `.agents/skills/`; see [official skill documentation](https://learn.chatgpt.com/docs/build-skills).
