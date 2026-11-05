"""JSON schemas for study records and outputs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_DIR = Path(__file__).parent


def load_schema(name: str) -> dict[str, Any]:
    """Load ``<name>.schema.json`` from this package."""
    data = json.loads((_DIR / f"{name}.schema.json").read_text())
    if not isinstance(data, dict):
        raise ValueError(f"schema {name} is not an object")
    return data
