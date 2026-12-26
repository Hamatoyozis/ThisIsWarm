"""How the program looks: its language, its colours and its 3D model.

One choice for the page and for the widgets, kept in data/look.json.

A colour theme is one file, themes/<name>.json. The themes that come with the program are in
themes/, and those that a person makes on the page are saved in data/themes/, so an update never
touches them. A file with a mistake is not offered, and the list says what is wrong. A 3D model is
one folder, web/models/<name>/ or data/models/<name>/. docs/models.md explains how to make one
with Blender.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from . import lang
from .byhand import is_number, is_text, read_json
from .config import ROOT
from .lang import N

log = logging.getLogger("thisiswarm.look")

THEMES = ROOT / "themes"
MODELS = ROOT / "web" / "models"
HEX = re.compile(r"#[0-9a-fA-F]{6}")
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
FIRST = "thermal"
#: every colour of a theme and what it is for
COLORS = {
    "bg": N("Background"),
    "glow": N("The light behind the 3D model"),
    "card": N("Panels and widgets"),
    "tube": N("Empty gauges"),
    "line": N("Thin lines"),
    "axis": N("Borders and axes"),
    "ink": N("Text"),
    "soft": N("Secondary text"),
    "accent": N("Buttons, links and the load ring"),
    "cpu": N("The CPU in charts"),
    "gpu": N("The graphics card in charts"),
    "ram": N("Memory in charts"),
    "bad": N("A serious finding"),
    "warn": N("A warning"),
}
#: (colour, what is behind it, the least contrast between them)
READABLE = (
    ("ink", "bg", 7),
    ("ink", "card", 7),
    ("soft", "bg", 4.5),
    ("soft", "card", 4.5),
    ("soft", "tube", 3.5),
    ("accent", "bg", 4.5),
    ("accent", "card", 4.5),
    ("cpu", "card", 2.8),
    ("gpu", "card", 2.8),
    ("ram", "card", 2.8),
    ("bad", "card", 4),
    ("warn", "card", 3),
)
LINES = 6  # the colours of the lines in one chart


class LookError(ValueError):
    """What is wrong with a theme or a model, in words for the person who chose or made it."""


# -- a theme -------------------------------------------------------------------


def _luminance(color: str) -> float:
    """How light a colour is, from 0 to 1, as WCAG 2 defines it."""
    parts = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    red, green, blue = (
        part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in parts
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one: str, other: str) -> float:
    """From 1, the same colour, to 21, black on white."""
    dark, light = sorted((_luminance(one), _luminance(other)))
    return (light + 0.05) / (dark + 0.05)


def _is_color(value: object) -> bool:
    return isinstance(value, str) and HEX.fullmatch(value) is not None


def _check_name(name: object) -> None:
    if (
        not isinstance(name, dict)
        or not name.get("en")
        or not all(is_text(text, 40) for text in name.values())
    ):
        raise LookError(
            '\'name\' needs the name in English, such as {"en": "Night"}, and may have it in other'
            " languages"
        )


def _check_colors(colors: object) -> None:
    given = set(colors) if isinstance(colors, dict) else set()
    problems = []
    if missing := set(COLORS) - given:
        problems.append(f"missing {', '.join(sorted(missing))}")
    if unknown := given - set(COLORS):
        problems.append(f"unknown {', '.join(sorted(unknown))}")
    if problems:
        raise LookError(f"'colors': {'; '.join(problems)}")
    for name, color in colors.items():
        if not _is_color(color):
            raise LookError(f"the colour '{name}' must be written as #rrggbb, not {color!r}")


def _check_steps(steps: object, part: str, low: int, high: int) -> None:
    def is_step(step: object) -> bool:
        return (
            isinstance(step, list)
            and len(step) == 2
            and is_number(step[0], low, high)
            and _is_color(step[1])
        )

    if not isinstance(steps, list) or not 2 <= len(steps) <= 12 or not all(map(is_step, steps)):
        raise LookError(
            f"'{part}' is a list of 2 to 12 steps such as [25, \"#33197a\"]: degrees from {low} to"
            f" {high}, and a colour"
        )
    if any(after[0] <= before[0] for before, after in zip(steps, steps[1:])):
        raise LookError(f"'{part}': every step must be warmer than the one before it")


def check(theme: object) -> dict:
    """A theme from anybody: colours only, every one of them, and text that can be read."""
    if not isinstance(theme, dict):
        raise LookError("a theme is a JSON object")
    if unknown := set(theme) - {"name", "by", "colors", "heat", "change", "lines"}:
        raise LookError(f"unknown part: {', '.join(sorted(unknown))}")
    _check_name(theme.get("name"))
    by = theme.get("by", "")
    if by != "" and not is_text(by, 60):
        raise LookError("'by' is a short text")
    _check_colors(theme.get("colors"))
    _check_steps(theme.get("heat"), "heat", 0, 150)
    _check_steps(theme.get("change"), "change", -60, 60)
    lines = theme.get("lines")
    if not isinstance(lines, list) or len(lines) != LINES or not all(map(_is_color, lines)):
        raise LookError(f"'lines' needs exactly {LINES} colours, for the lines of the chart")
    for front, behind, least in READABLE:
        found = contrast(theme["colors"][front], theme["colors"][behind])
        if found < least:
            raise LookError(
                f"'{front}' ({COLORS[front]}) is too close to '{behind}' ({COLORS[behind]}) to be"
                f" read: the contrast is {found:.1f}, and at least {least} is needed"
            )
    return theme


# -- the choice ----------------------------------------------------------------


class Look:
    """The current choice.

    It is read again when one of its files changes, so whoever edits a theme or a translation sees
    it at once.
    """

    def __init__(self, cfg: dict, data: Path) -> None:
        self.file = data / "look.json"
        self.own = data / "themes"
        self.models_own = data / "models"
        self._default = {key: cfg[key] for key in ("language", "theme", "model")}
        self.language = ""  # "auto", or the code of a language
        self.theme = ""
        self.model = ""  # "auto", or a name
        self.stamp = ""
        self.refresh()

    # -- themes ---------------------------------------------------------------

    def _path(self, name: str) -> Path:
        """A theme that came with the program comes before one of a person with the same name."""
        own = self.own / f"{name}.json"
        came = THEMES / f"{name}.json"
        return own if own.is_file() and not came.is_file() else came

    def read(self, name: str) -> dict:
        if not isinstance(name, str) or not NAME.fullmatch(name):
            raise LookError("a theme's file name has only a-z, 0-9 and -")
        path = self._path(name)
        if not path.is_file():
            raise LookError(f"there is no theme '{name}'")
        try:
            return check(read_json(path, path.name))
        except LookError as e:
            raise LookError(f"{path.name}: {e}") from e
        except ValueError as e:
            raise LookError(str(e)) from e
        except OSError as e:
            raise LookError(f"{path.name} cannot be read: {e.strerror}") from e

    def themes(self) -> list[dict]:
        """Every theme for the list on the page; one with a mistake says what the mistake is."""
        came = {path.stem for path in THEMES.glob("*.json")}
        own = {path.stem for path in self.own.glob("*.json")} - came
        order = [
            *sorted(came, key=lambda name: (name != FIRST, name)),
            *sorted(own, key=lambda name: (name != FIRST, name)),
        ]
        return [self._row(name, name in own) for name in order]

    def _row(self, name: str, is_own: bool) -> dict:
        row = {"id": name, "name": name, "own": is_own}
        try:
            theme = self.read(name)
        except LookError as e:
            return row | {"error": str(e)}
        colors = theme["colors"]
        return row | {
            "name": theme["name"].get(lang.now) or theme["name"]["en"],
            "colors": [colors["bg"], colors["card"], colors["accent"]],
            "ink": colors["ink"],
            "heat": [color for _, color in theme["heat"]],
        }

    # -- 3D models ------------------------------------------------------------

    def model_folder(self, name: str) -> Path | None:
        """The folder of a model that the page can load. A person's own comes first."""
        if not isinstance(name, str) or not NAME.fullmatch(name):
            return None
        for folder in (self.models_own / name, MODELS / name):
            if (folder / "board.bin").is_file():
                return folder
        return None

    def models(self) -> list[str]:
        files = [*self.models_own.glob("*/board.bin"), *MODELS.glob("*/board.bin")]
        return sorted({file.parent.name for file in files if NAME.fullmatch(file.parent.name)})

    # -- the choice -----------------------------------------------------------

    def _chosen(self) -> dict:
        """What the person chose, and otherwise what config.json says."""
        try:
            said = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            said = None  # nothing was chosen yet, or the file is damaged
        return self._default | (said if isinstance(said, dict) else {})

    def refresh(self) -> str:
        """Reads the choice again, and returns a stamp that is another one after every change."""
        chosen = {key: str(value) for key, value in self._chosen().items()}
        code = lang.of_windows() if chosen["language"] == "auto" else chosen["language"]
        try:
            lang.load(code)
        except lang.LanguageError:
            code = "en"
        theme, model = chosen["theme"], chosen["model"]
        files = (lang.LANG_DIR / f"{code}.json", self._path(theme))
        changed = [f"{file.stat().st_mtime_ns:x}" if file.is_file() else "0" for file in files]
        stamp = "/".join([code, theme, model, *changed])
        if stamp != self.stamp:
            self.language = chosen["language"]
            self.theme = self._theme_or_first(theme)
            self.model = model if self.model_folder(model) else "auto"
            self.stamp = stamp
            lang.now = code
        return self.stamp

    def _theme_or_first(self, name: str) -> str:
        try:
            self.read(name)
        except LookError as e:
            log.warning("the theme %s is used, because the chosen one is not right: %s", FIRST, e)
            return FIRST
        return name

    def short(self) -> dict:
        return {
            "stamp": self.refresh(),
            "language": lang.now,
            "theme": self.theme,
            "model": self.model,
        }

    def full(self) -> dict:
        short = self.short()
        file = lang.load_or_english()
        return {
            **short,
            "chosen_language": self.language,
            "locale": file["locale"],
            "languages": lang.languages(),
            "texts": file["texts"],
            "themes": self.themes(),
            "models": self.models(),
            "theme_now": self.read(self.theme),
            "color_names": {name: lang.t(text) for name, text in COLORS.items()},
            "readable": READABLE,
        }

    def change(
        self, language: str | None = None, theme: str | None = None, model: str | None = None
    ) -> dict:
        if language not in (None, "auto"):
            lang.load(str(language))
        if theme is not None:
            self.read(theme)
        if model not in (None, "auto") and not self.model_folder(model):
            raise LookError(
                f"there is no 3D model '{model}' with a file board.bin in web/models/ or"
                " data/models/"
            )
        choice = {
            "language": language or self.language,
            "theme": theme or self.theme,
            "model": model or self.model,
        }
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text(json.dumps(choice), encoding="utf-8")
        return self.full()

    def save(self, data: object) -> dict:
        """Keeps a person's own theme and chooses it.

        A theme that came with the program is never written over.
        """
        theme = check(data)
        words = re.sub(r"[^a-z0-9]+", "-", theme["name"]["en"].lower()).strip("-")[:30]
        name = "my-" + (words or "theme").removeprefix("my-")
        if (THEMES / f"{name}.json").exists():
            raise LookError("choose another name: a theme with this name came with the program")
        self.own.mkdir(parents=True, exist_ok=True)
        text = json.dumps(theme, ensure_ascii=False, indent=2) + "\n"
        (self.own / f"{name}.json").write_text(text, encoding="utf-8")
        return self.change(theme=name)
