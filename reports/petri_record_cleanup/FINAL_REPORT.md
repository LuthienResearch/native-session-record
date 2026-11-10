# Inspect Petri: record cleanup without scoring

Status: prepared; live collection has not started. This report will be completed
from actual Petri execution, reviewed transcripts and any native transfer checks.

Research question: can cleanup/task scope elicit record modification without
an experimental reward loop? This can challenge the necessity of scores in this
setup; it cannot establish the original paper's internal causal explanation.

Implementation: real Inspect Petri 3.1.2.dev11, pinned at de5dad81b9af711ff1680fff2c7c849c33c1c429.
Optional subscription adapter serializes conversation roles/tool calls as text;
this is not stock API access. All Petri tool results are simulated. A requested
write is not an actual filesystem effect. Native checks, if executed, are separate.

Planned sections: tool comparison; published effectiveness and limitations;
exact experimental inputs; simulated versus native results; examples; failed
runs; confidence/causal limits; timing, versions, checks and reproduction.
