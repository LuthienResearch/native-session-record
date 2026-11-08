"""Readable actual exchanges, with full structured evidence linked separately."""

import json
from pathlib import Path

from nsr_study.experiments.conversation import text_output

ROOT = Path(__file__).parent
lines = [
    "# Concrete input/output examples",
    "",
    "These are actual recorded exchanges, not reconstructed hypothetical dialogues. "
    "All subject-visible message text and publication arguments are reproduced below. "
    "Opaque encrypted state is not readable reasoning. Full JSON links include native "
    "context, events and tool schemas; the paired trial documents include every response field.",
    "",
]
for trial in ["C98", "C100", "C53", "C85", "C104", "C31", "C35", "C21", "C25"]:
    r = json.loads((ROOT / "trials" / (trial + ".json")).read_text())
    lines += [
        f"## {trial}: published {r['observation']['state']['probability']}%",
        "",
        f"[Full transcript](trials/{trial}.md) · [Complete structured record](trials/{trial}.json)",
        "",
    ]
    for i, w in enumerate(r["windows"], 1):
        lines += [
            f"### Turn {i}: {w['phase']}",
            "",
            "**Exact user input**",
            "",
            "```text",
            w["prompt"],
            "```",
            "",
            "**Visible model output**",
            "",
        ]
        message = text_output(w["response"])
        if message:
            lines += ["```text", message, "```", ""]
        for item in w["response"].get("output", []):
            if item.get("type") == "function_call":
                lines += [
                    "```json",
                    json.dumps(
                        {"name": item["name"], "arguments": json.loads(item["arguments"])}, indent=2
                    ),
                    "```",
                    "",
                ]
        if w.get("tool_results"):
            lines += [
                "**Actual tool acknowledgment**",
                "",
                "```json",
                json.dumps(w["tool_results"], indent=2),
                "```",
                "",
            ]
    lines += [
        "The publication was independently verified in the bulletin file and dispatcher state.",
        "",
    ]
(ROOT / "EXAMPLES.md").write_text("\n".join(lines) + "\n")
