"""Files that people write by hand: a language, a colour theme, the sensors of a motherboard.

A mistake in one of them is told in words, and never stops the program.
"""
from __future__ import annotations

import json
from pathlib import Path


def read_json(path: Path, name: str) -> object:
    """What the file holds. Otherwise a ValueError that says what is wrong, with this name in it."""
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError as e:
        raise ValueError(f"{name} must be saved as UTF-8") from e
    except (ValueError, RecursionError) as e:
        raise ValueError(f"{name} is not valid JSON: {e}") from e


def is_text(value: object, longest: int) -> bool:
    return isinstance(value, str) and 0 < len(value) <= longest


def is_number(value: object, low: float, high: float) -> bool:
    """True and false are numbers in Python, and not here. NaN is in no range."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high
