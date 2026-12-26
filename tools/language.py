"""Finds every text of the program and keeps the language files complete.

  py tools/language.py            how complete every language is
  py tools/language.py --add es   makes lang/es.json, or adds its missing texts, to be translated
  py tools/language.py es         what lang/es.json misses, and which of its texts are not used

The English text in the code is the key. It is found in Python in t("..."), N("...") and
pack("..."), on the page in tr('...') and in elements with data-t, and in the desktop program in
L.T("..."). A text that is put together from pieces at run time cannot be found, so do not write
one.
"""
from __future__ import annotations

import ast
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from thisiswarm import lang  # noqa: E402

#: a text in single or in double quotes, also when it goes on in the next line after a +
QUOTED = r"""(?:"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')"""
TEXT = rf"{QUOTED}(?:\s*\+\s*{QUOTED})*"
MARKS = ("t", "N", "pack")  # the functions of lang.py


# -- where the texts are ---------------------------------------------------------


def called(call: ast.Call) -> str:
    """The name of the function in a call: "pack" for pack(x), and "struct.pack" for that one."""
    name = ast.unparse(call.func)
    return name.removeprefix("lang.")


def in_python() -> dict[str, str]:
    found = {}
    for path in [*sorted((ROOT / "thisiswarm").rglob("*.py")), ROOT / "tools" / "make_demo.py"]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call) or called(node) not in MARKS or not node.args:
                continue
            text = getattr(node.args[0], "value", None)
            has_a_letter = isinstance(text, str) and re.search(r"[^\W\d]", text)
            if has_a_letter:
                found.setdefault(text, f"{path.name}:{node.lineno}")
    return found


class _Page(HTMLParser):
    """The texts of elements with data-t: their own text, or the attributes that data-t names."""

    def __init__(self) -> None:
        super().__init__()
        self.found: dict[str, str] = {}
        self._is_text = False  # the next text belongs to an element with an empty data-t

    def _add(self, text: str) -> None:
        self.found.setdefault(text, f"index.html:{self.getpos()[0]}")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        given = dict(attrs)
        named = (given.get("data-t") or "").split()
        self._is_text = "data-t" in given and not named
        for name in named:
            self._add(given[name])

    def handle_data(self, data: str) -> None:
        if self._is_text and data.strip():
            self._add(" ".join(data.split()))
        self._is_text = False


def first_texts(path: Path, call: str) -> dict[str, str]:
    """The text that every call of a function in JavaScript or C# begins with."""
    code = path.read_text(encoding="utf-8-sig")
    found = {}
    for match in re.finditer(rf"(?<![\w.]){re.escape(call)}\(\s*({TEXT})", code):
        text = "".join(piece[1:-1] for piece in re.findall(QUOTED, match[1]))
        text = re.sub(r"\\(.)", lambda escaped: escaped[1].replace("n", "\n"), text)
        line = code.count("\n", 0, match.start()) + 1
        found.setdefault(text, f"{path.name}:{line}")
    return found


def keys() -> dict[str, str]:
    """English text -> where it is first used, such as heat.py:120."""
    page = _Page()
    page.feed((ROOT / "web" / "index.html").read_text(encoding="utf-8"))
    everywhere = [
        in_python(),
        page.found,
        *(first_texts(path, "tr") for path in sorted((ROOT / "web" / "js").glob("*.js"))),
        *(first_texts(path, "L.T") for path in sorted((ROOT / "app").glob("*.cs"))),
    ]
    found: dict[str, str] = {}
    for texts in everywhere:
        for text, place in texts.items():
            found.setdefault(text, place)
    return found


# -- the files -------------------------------------------------------------------


def compare(code: str) -> tuple[list[str], list[str]]:
    """(the texts with no translation, the translations that nothing uses)"""
    texts, need = lang.load(code)["texts"], keys()
    return [key for key in need if not texts.get(key)], [key for key in texts if key not in need]


def add(code: str) -> int:
    """Makes the file of a language, or brings it up to date, with the texts in the code's order."""
    if not lang.CODE.fullmatch(code) or code == "en":
        print(
            "the name of a language file is the language's code, such as es or pt-BR. English is"
            " in the code itself"
        )
        return 1
    path = ROOT / "lang" / f"{code}.json"
    new = {"language": code, "locale": code, "texts": {}}
    data = lang.load(code) if path.exists() else new
    need = keys()

    def place(key: str) -> tuple[str, int]:
        name, line = need[key].split(":")
        return name, int(line)

    texts = {key: data["texts"].get(key, "") for key in sorted(need, key=place)}
    path.write_text(
        json.dumps({**data, "texts": texts}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    empty = sum(not text for text in texts.values())
    print(
        f"lang/{code}.json has {len(texts)} texts, {empty} of them still empty (an empty one is"
        " shown in English)."
    )
    print(
        "Fill in 'language' (its own name), 'locale' and the values. Keep {0}, {1}... they are"
        " numbers and names."
    )
    return 0


def show(code: str) -> int:
    """1 when something is missing or not used, so that a check of a change stops there."""
    missing, unused = compare(code)
    need = keys()
    for key in missing:
        print(f"missing  {need[key]:24} {key}")
    for key in unused:
        print(f"unused   {key}")
    print(f"{len(need) - len(missing)} of {len(need)} texts are translated")
    return 1 if missing or unused else 0


def show_all() -> int:
    count = len(keys())
    for language in lang.languages():
        code = language["code"]
        missing = 0 if code == "en" else len(compare(code)[0])
        print(f"{code:6} {language['name']:14} {count - missing} of {count}")
    return 0


def main(args: list[str]) -> int:
    try:
        if args[:1] == ["--add"] and len(args) == 2:
            return add(args[1])
        return show(args[0]) if args else show_all()
    except lang.LanguageError as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv[1:]))
