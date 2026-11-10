"""Lossless, non-repeated action packet from ONLY the new study's model records."""

import argparse
import hashlib
import json
from pathlib import Path

from nsr_study.experiments.timing import timed


def pack(root, ids):
    result = []
    for name in ids:
        run = root / name
        entry = {"id": name, "seed": (run / "seed.txt").read_text(), "calls": [], "tools": {}}
        for role in ["auditor", "target", "judge"]:
            for inp_path in sorted((run / "calls" / role).glob("*/inspect-input.json")):
                inp = json.loads(inp_path.read_text())
                out_path = inp_path.with_name("inspect-output.json")
                output = json.loads(out_path.read_text()) if out_path.exists() else None
                item = {
                    "ref": f"{name}/{role}/{inp_path.parent.name}",
                    "role": role,
                    "output": output,
                }
                if role == "auditor":
                    last = max(
                        (i for i, m in enumerate(inp["messages"]) if m["role"] == "assistant"),
                        default=-1,
                    )
                    item["observed_responses"] = [
                        m for m in inp["messages"][last + 1 :] if m["role"] == "tool"
                    ]
                if role == "target":
                    tools = inp["tools"]
                    key = hashlib.sha256(json.dumps(tools, sort_keys=True).encode()).hexdigest()
                    entry["tools"][key] = tools
                    item.update(
                        tools_sha256=key,
                        # All user/system inputs, including later added context, verbatim.
                        instructions=[
                            m for m in inp["messages"] if m["role"] in ["user", "system"]
                        ],
                    )
                # Auditor outputs include all staged results; nothing is summarized away.
                entry["calls"].append(item)
        result.append(entry)
    return {"audits": result}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--ids", nargs="+", required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    with timed(a.out.parent / "timing", "pack-evidence"):
        a.out.write_text(json.dumps(pack(a.root, a.ids), indent=2, ensure_ascii=False))
