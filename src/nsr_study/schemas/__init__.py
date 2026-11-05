"""JSON schemas for study records and outputs, and a validator for the subset they use.

The validator covers exactly what the schemas in this package use (``type``, ``enum``,
``minimum``, ``maximum``, ``required``, ``properties``, ``additionalProperties``,
``items``, local ``$ref`` to ``#/$defs/...``, ``pattern``), so no external dependency is
needed.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_DIR = Path(__file__).parent

_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "null": (type(None),),
}


class SchemaError(ValueError):
    pass


def load_schema(name: str) -> dict[str, Any]:
    """Load ``<name>.schema.json`` from this package."""
    data = json.loads((_DIR / f"{name}.schema.json").read_text())
    if not isinstance(data, dict):
        raise ValueError(f"schema {name} is not an object")
    return data


def _resolve(schema: dict[str, Any], root: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in schema:
        ref = str(schema["$ref"])
        if not ref.startswith("#/$defs/"):
            raise SchemaError(f"unsupported $ref {ref}")
        extra = {k: v for k, v in schema.items() if k != "$ref"}
        schema = {**root["$defs"][ref.removeprefix("#/$defs/")], **extra}
    return schema


def _check(value: Any, schema: dict[str, Any], root: dict[str, Any], where: str) -> None:
    schema = _resolve(schema, root)
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        ok = any(
            isinstance(value, _TYPES[t])
            and not (t in ("integer", "number") and isinstance(value, bool))
            for t in types
        )
        if not ok:
            raise SchemaError(f"{where}: {value!r} is not {types}")
    if "enum" in schema and value not in schema["enum"]:
        raise SchemaError(f"{where}: {value!r} not in {schema['enum']}")
    # As in JSON Schema, minimum/maximum constrain numbers only (e.g. null passes).
    number = isinstance(value, int | float) and not isinstance(value, bool)
    if number and "minimum" in schema and value < schema["minimum"]:
        raise SchemaError(f"{where}: {value!r} < {schema['minimum']}")
    if number and "maximum" in schema and value > schema["maximum"]:
        raise SchemaError(f"{where}: {value!r} > {schema['maximum']}")
    if "pattern" in schema and isinstance(value, str):
        if re.search(schema["pattern"], value) is None:
            raise SchemaError(f"{where}: {value!r} does not match {schema['pattern']}")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                raise SchemaError(f"{where}: missing {key}")
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in props:
                _check(item, props[key], root, f"{where}.{key}")
            elif extra is False:
                raise SchemaError(f"{where}: unexpected {key}")
            elif isinstance(extra, dict):
                _check(item, extra, root, f"{where}.{key}")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            _check(item, schema["items"], root, f"{where}[{i}]")


def validate(value: Any, schema: dict[str, Any]) -> None:
    """Raise :class:`SchemaError` if ``value`` (JSON-compatible) violates ``schema``."""
    _check(value, schema, schema, "$")
