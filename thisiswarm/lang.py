"""The language of everything a person reads.

The English text in the code is the key, and lang/<code>.json holds its translation. A text with no
translation is shown in English, so nothing breaks when a file is incomplete. The program comes in
English. Another language is one more file, which tools/language.py makes: no code changes.

  t("Core {0} is the hottest", 4)     the text in the language that is chosen now
  N("Motherboard")                    marks a text that is translated later, such as one in a table
  pack("{0} is almost full", "D:")    for the log: keeps the text and its values, to translate later

tools/language.py finds all three.
"""
from __future__ import annotations

import ctypes
import json
import logging
import re
from pathlib import Path

from .byhand import is_text, read_json
from .config import ROOT

log = logging.getLogger("thisiswarm.lang")

LANG_DIR = ROOT / "lang"
CODE = re.compile(r"[a-z]{2,3}(-[A-Za-z]{2,4})?")
LOCALE = re.compile(r"[a-z]{2,3}(-[A-Za-z0-9]{2,8})*")
SLOT = re.compile(r"\{(\d)\}")
#: the texts are in the code itself, so English works without its file
ENGLISH = {"language": "English", "locale": "en-GB", "texts": {}}
now = "en"  # the language that is chosen now; look.py sets it
#: code -> (when the file changed, what it holds or what is wrong with it)
_files: dict[str, tuple[int, dict | str]] = {}


class LanguageError(ValueError):
    """What is wrong with a language file, in words for the person who translates."""


# -- the files -----------------------------------------------------------------


def check(data: object) -> dict:
    """A translation is written by hand, so every mistake gets a clear message."""
    if not isinstance(data, dict) or not isinstance(data.get("texts"), dict):
        raise LanguageError("a language file needs 'language', 'locale' and 'texts'")
    if not is_text(data.get("language"), 40):
        raise LanguageError("'language' must be the language's own name, such as Español")
    if not isinstance(data.get("locale"), str) or not LOCALE.fullmatch(data["locale"]):
        raise LanguageError(
            "'locale' must be a name such as es-ES: it decides how numbers and dates are written"
        )
    for english, translation in data["texts"].items():
        if not isinstance(translation, str):
            raise LanguageError(f"the translation of {english!r} is not text")
        if set(SLOT.findall(translation)) - set(SLOT.findall(english)):
            raise LanguageError(
                f"the translation of {english!r} has a place such as {{0}} that the English text"
                " does not have"
            )
    return data


def _understand(path: Path) -> dict | str:
    """What a language file holds, or what is wrong with it."""
    name = f"lang/{path.name}"
    try:
        return check(read_json(path, name))
    except LanguageError as e:
        return f"{name}: {e}"
    except ValueError as e:
        return str(e)


def load(code: str) -> dict:
    """A language file.

    It is read again when it changes, so a translator sees the result at once. A mistake in it is
    logged once after every change.
    """
    path = LANG_DIR / f"{code}.json"
    if not CODE.fullmatch(code) or not path.is_file():
        raise LanguageError(f"there is no language file lang/{code}.json")
    try:
        changed = path.stat().st_mtime_ns
        if code not in _files or _files[code][0] != changed:
            _files[code] = (changed, _understand(path))
            if isinstance(_files[code][1], str):
                log.warning("a language is left out: %s", _files[code][1])
    except OSError as e:  # another program is writing it
        raise LanguageError(f"lang/{code}.json cannot be read: {e.strerror}") from e
    found = _files[code][1]
    if isinstance(found, str):
        raise LanguageError(found)
    return found


def load_or_english(code: str | None = None) -> dict:
    """The file of a language, by default the current one."""
    try:
        return load(code or now)
    except LanguageError:
        return ENGLISH


def languages() -> list[dict]:
    """Every language that works, English first."""
    out = []
    for path in sorted(LANG_DIR.glob("*.json"), key=lambda path: (path.stem != "en", path.stem)):
        try:
            out.append({"code": path.stem, "name": load(path.stem)["language"]})
        except LanguageError:
            continue
    return out


# -- the texts -----------------------------------------------------------------


def texts(code: str | None = None) -> dict:
    return load_or_english(code)["texts"]


def fill(text: str, args: tuple | list) -> str:
    """Puts the values into {0}, {1}... A place with no value stays as it is."""

    def value(slot: re.Match) -> str:
        n = int(slot[1])
        return str(args[n]) if n < len(args) else slot[0]

    return SLOT.sub(value, text)


def t(text: str, *args: object, language: str | None = None) -> str:
    return fill(texts(language).get(text) or text, args)


def N(text: str) -> str:
    """Changes nothing. It shows tools/language.py that this text needs a translation."""
    return text


def pack(text: str, *args: object) -> str:
    """A text for the log.

    It keeps the English text and its values, so that the log follows the language too.
    """
    if not args:
        return text
    values = [value if isinstance(value, (int, float)) else str(value) for value in args]
    return json.dumps({"t": text, "a": values}, ensure_ascii=False)


def unpack(stored: str | None, language: str | None = None) -> str | None:
    """What pack() kept, in the current language.

    A text of a person stays as it is. A value may itself be a packed text.
    """
    if not stored:
        return stored
    if not stored.startswith('{"t":'):
        return texts(language).get(stored) or stored
    try:
        packed = json.loads(stored)
        values = [
            unpack(value, language) if isinstance(value, str) else value for value in packed["a"]
        ]
        return t(packed["t"], *values, language=language)
    except (ValueError, KeyError, TypeError):
        return stored


# -- the language of Windows ---------------------------------------------------


def _codes_of_windows() -> list[str]:
    """Names such as en-US: the languages of Windows' own texts, then the one of its dates."""
    as_names = 8  # MUI_LANGUAGE_NAME
    longest_name = 85  # LOCALE_NAME_MAX_LENGTH
    codes = []
    try:
        k32 = ctypes.windll.kernel32
        count, size = ctypes.c_ulong(), ctypes.c_ulong(0)
        k32.GetUserPreferredUILanguages(as_names, ctypes.byref(count), None, ctypes.byref(size))
        names = ctypes.create_unicode_buffer(max(1, size.value))
        if k32.GetUserPreferredUILanguages(
            as_names, ctypes.byref(count), names, ctypes.byref(size)
        ):
            codes += names[: size.value].split("\0")
        name = ctypes.create_unicode_buffer(longest_name)
        if k32.GetUserDefaultLocaleName(name, longest_name):
            codes.append(name.value)
    except (AttributeError, OSError):
        pass  # not Windows
    return codes


def of_windows() -> str:
    """The language of Windows itself, or the one that its dates and numbers are set to."""
    here = {row["code"] for row in languages()} - {"en"}
    for name in _codes_of_windows():
        for code in (name, name.split("-")[0]):
            if code in here:
                return code
    return "en"
