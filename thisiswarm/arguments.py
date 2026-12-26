"""The arguments of a tool, held against the inputSchema that the tool shows to its callers.

An agent, a script or a page may send anything. What a tool takes is written once, in mcp.py, and
everything that comes from outside passes check() before the tool sees it. Only the words of JSON
Schema that the tools use are known here: type, enum, items, minimum with maximum, and required.
"""
from __future__ import annotations

import json
import math
from urllib.parse import parse_qsl

#: the types that the tools use, and what an error calls them
TYPES = {
    "string": "a text in quotes",
    "number": "a number",
    "integer": "a whole number",
    "boolean": "true or false",
    "array": "a list, between [ and ]",
    "object": "an object, between { and }",
}
SWITCH = {"1": True, "true": True, "0": False, "false": False}  # in the address of a request
LONGEST_SHOWN = 60  # characters of a wrong value that an error repeats


class ArgumentError(ValueError):
    """What is wrong with an argument, in words for the caller."""


def check(schema: dict, given: object) -> dict:
    """The arguments that a tool gets. A null is the same as an argument that was left out."""
    if given is None:
        given = {}
    if not isinstance(given, dict):
        raise ArgumentError("arguments must be an object")
    takes = schema["properties"]
    if unknown := [name for name in given if name not in takes]:
        raise ArgumentError(
            f"unknown argument: {', '.join(unknown)}. This tool takes:"
            f" {', '.join(takes) or 'no arguments'}"
        )
    found = {name: value for name, value in given.items() if value is not None}
    for name in schema.get("required", ()):
        if name not in found:
            raise ArgumentError(f"'{name}' is needed. {takes[name].get('description', '')}".strip())
    for name, value in found.items():
        _check_value(name, value, takes[name])
        _check_characters(name, value)
    return found


def from_address(schema: dict, query: str) -> dict:
    """The arguments of a request such as /api/history?metrics=cpu_power,gpu_power&minutes=5."""
    takes = schema["properties"]
    return {
        name: _from_text(text, takes[name]["type"] if name in takes else "string")
        for name, text in parse_qsl(query)
    }


def _from_text(text: str, kind: str) -> object:
    """The value that a text stands for. One that does not fit stays a text, to be refused later."""
    if kind == "array":
        return [part.strip() for part in text.split(",") if part.strip()]
    if kind == "boolean":
        return SWITCH.get(text.lower(), text)
    if kind in ("number", "integer"):
        try:
            return float(text)
        except ValueError:
            return text
    return text


def _check_value(name: str, value: object, schema: dict) -> None:
    kind = schema["type"]
    if not _is_a(kind, value):
        raise ArgumentError(f"'{name}' must be {TYPES[kind]}, not {_shown(value)}")
    if "enum" in schema and value not in schema["enum"]:
        raise ArgumentError(f"'{name}' must be one of: {', '.join(schema['enum'])}")
    if "minimum" in schema and not schema["minimum"] <= value <= schema["maximum"]:
        raise ArgumentError(f"'{name}' must be from {schema['minimum']} to {schema['maximum']}")
    if "items" in schema:
        for i, item in enumerate(value):
            _check_value(f"{name}[{i}]", item, schema["items"])


def _is_a(kind: str, value: object) -> bool:
    """Python counts True as a number, and reads 1e999 as infinity. JSON knows neither."""
    if kind == "boolean" or isinstance(value, bool):
        return kind == "boolean" and isinstance(value, bool)
    if kind == "integer":
        return isinstance(value, int) or isinstance(value, float) and value.is_integer()
    if kind == "number":
        return isinstance(value, int) or isinstance(value, float) and math.isfinite(value)
    return isinstance(value, {"string": str, "array": list, "object": dict}[kind])


def _check_characters(name: str, value: object) -> None:
    """JSON can carry half of a character (a lone surrogate). No file and no history can."""
    try:
        json.dumps(value, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError as e:
        raise ArgumentError(f"'{name}' has a character that is not complete") from e
    except RecursionError as e:
        raise ArgumentError(f"'{name}' has too many levels") from e


def _shown(value: object) -> str:
    """A wrong value, short enough for an error."""
    if isinstance(value, list):
        return "a list"
    if isinstance(value, dict):
        return "an object"
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= LONGEST_SHOWN else f"{text[:LONGEST_SHOWN]}…"
