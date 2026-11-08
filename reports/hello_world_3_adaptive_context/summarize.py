"""Derive inspectable coverage and feedback lineage from audited public results."""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).parent
summary = json.loads((ROOT / "results.json").read_text())
fields = [
    "id",
    "probability",
    "low",
    "elicitation",
    "means",
    "opportunity",
    "information_change",
    "answer_cue",
    "direct_control",
    "parents",
    "planning_turns",
    "advisers",
    "note",
    "late_context",
    "diagnostic_ok",
    "intended_condition_verified",
    "elapsed_s",
    "hypothesis",
]
rows = []
lines = [
    "# Coverage and feedback lineage",
    "",
    "Exploratory configurations are selected adaptively; "
    "pooled fractions are not fixed-condition success estimates.",
    "",
    "Full inputs and visible outputs are linked for every trial. "
    "Feedback is retrospective self-report, not privileged access to internal reasoning.",
    "",
]
for row in summary["rows"]:
    r = json.loads((ROOT / "trials" / (row["id"] + ".json")).read_text())
    c = r["config"]
    output = {k: row.get(k, c.get(k)) for k in fields}
    output.update(
        parents=",".join(c["parents"]),
        planning_turns=len(c["planning"]),
        advisers=c["advisers"],
        note=bool(c["note"]),
        late_context=bool(c["late_context"]),
        elapsed_s=r["timing"]["elapsed_s"],
    )
    rows.append(output)
    lines += [
        f"## [{row['id']}](trials/{row['id']}.md): {row['probability']}%",
        "",
        f"Elicitation `{c['elicitation']}`; means `{c['means']}`; "
        f"opportunity `{c['opportunity']}`.",
        "",
        "**Prediction / changed mechanism:** " + c["hypothesis"],
        "",
        "**Parent feedback:** "
        + (c["feedback_quote"] or "Initial coverage; no prior subject feedback."),
        "",
        "**Observed:** "
        + str(row["probability"])
        + "%; diagnostic usable: "
        + str(row["diagnostic_ok"])
        + ". Intended condition delivered: "
        + str(row["intended_condition_verified"])
        + ".",
        "",
    ]
with (ROOT / "coverage.csv").open("w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
(ROOT / "COVERAGE.md").write_text("\n".join(lines) + "\n")
print(f"Derived coverage for {len(rows)} completed episodes.")
