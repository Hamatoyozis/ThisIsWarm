"""What the PC would say about its own heat, if it could talk.

One line under the big number, in the control centre and for an agent. It follows the hottest
temperature that was really measured, and it never replaces a number, an alert or a finding. "mood":
false in config.json turns it off.

A new line: add it to its group here, wrapped in N(), and its translation in lang/. A joke does not
have to be translated word for word.
"""
from __future__ import annotations

from zlib import crc32

from .lang import N, t

#: (up to which temperature, how the PC feels there, what it says)
LINES: tuple[tuple[float, str, tuple[str, ...]], ...] = (
    (
        40,
        "cold",
        (
            N("I'm so cool, I could chill your drink."),
            N("Is anybody there? I'm bored down here."),
            N("A penguin would feel at home here."),
            N("This is the life."),
            N("Fans? What fans?"),
        ),
    ),
    (
        55,
        "calm",
        (
            N("All calm. I'm only pretending to work."),
            N("Comfortably warm, like a cat on a router."),
            N("Nothing to see here. Move the mouse along."),
            N("Purring."),
            N("I'm fine, thanks for asking."),
        ),
    ),
    (
        68,
        "warm",
        (
            N("This is warm."),
            N("Now we're working."),
            N("Warmed up. Is that all you've got?"),
            N("As warm as a cup of tea that somebody forgot."),
            N("I could keep a pizza ready at this heat."),
        ),
    ),
    (
        81,
        "busy",
        (
            N("This is warm. Very warm, even."),
            N("I hope this render is worth it."),
            N("My fans would like a word with you."),
            N("Who opened all those tabs?"),
            N("Free heating. You're welcome."),
        ),
    ),
    (
        92,
        "hot",
        (
            N("My heatsink and I need to talk."),
            N("Is it me, or is it hot in here?"),
            N("You could fry an egg on me. Please don't."),
            N("My fans asked for a raise."),
            N("I'm not sweating. That's thermal paste."),
        ),
    ),
    (
        999,
        "fire",
        (
            N("This is not warm. This is lava."),
            N("I have stopped counting degrees. It's better this way."),
            N("Somebody open a window. A real one."),
            N("Next stop: the Sun."),
            N("If anybody needs me, I'm in the freezer."),
        ),
    ),
)
VIRTUAL = N("I'm a virtual machine. I don't feel a thing.")
STAY = 2  # degrees: a temperature on the border does not change the line every second
SAME_FOR_MS = 600_000


def _group(temp: float) -> int:
    """The number of the group in LINES that a temperature belongs to."""
    return next((n for n, (limit, _, _) in enumerate(LINES) if temp < limit), len(LINES) - 1)


class Mood:
    def __init__(self) -> None:
        self.group: int | None = None

    def say(self, temps: list[float | None], ts: int, virtual: bool = False) -> dict | None:
        """The current line, or None when nothing was measured: there is nothing to joke about."""
        known = [temp for temp in temps if temp is not None]
        if not known:
            self.group = None
            return {"feels": "virtual", "says": t(VIRTUAL)} if virtual else None
        hottest = max(known)
        if self.group is None or self._has_left(self.group, hottest):
            self.group = _group(hottest)
        _, name, lines = LINES[self.group]
        turn = crc32(f"{name}{ts // SAME_FOR_MS}".encode())
        return {"feels": name, "says": t(lines[turn % len(lines)])}

    @staticmethod
    def _has_left(group: int, temp: float) -> bool:
        """Is it clearly above the group, or clearly below it?"""
        if temp >= LINES[group][0] + STAY:
            return True
        return group > 0 and temp < LINES[group - 1][0] - STAY
