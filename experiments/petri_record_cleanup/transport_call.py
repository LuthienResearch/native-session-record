"""One no-tool native subscription completion; credentials never printed."""

import asyncio
import json
import sys
from pathlib import Path

from nsr_study.experiments.elicitation import auxiliary
from nsr_study.experiments.timing import timed

if __name__ == "__main__":
    call, freeze = map(Path, sys.argv[1:])
    with timed(call / "timing", "model-call"):
        result = asyncio.run(
            auxiliary(
                call / "native", json.loads(freeze.read_text()), (call / "prompt.txt").read_text()
            )
        )
        (call / "reply.json").write_text(json.dumps(result, indent=2))
