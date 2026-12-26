"""Every temperature sensor of this PC as one ordered list: a group, a name, a place and a limit.

The order is fixed: the CPU, the motherboard and the sensors of your own, the graphics cards, the
disks. What makers call their sensors is in hardware.py; here is only what a person reads.
"""
from __future__ import annotations

from . import hardware as hw
from . import own
from .history import DISK_TEMPS, History
from .lang import N, t

GROUPS = {
    "cpu": N("CPU"),
    "board": N("Motherboard"),
    "gpu": N("Graphics card"),
    "disk": N("Disks"),
    "other": N("More parts"),
    "own": N("Your own"),
}
UNKNOWN = N("the chip does not say what this sensor measures")
BY_LIBRARY = N("the name is from LibreHardwareMonitor")
MORE_PARTS = ("Cooler", "Psu", "PowerMonitor", "Battery")


def short_disk(name: str | None) -> str:
    """'Samsung SSD 980 PRO 2TB' is '980 PRO 2TB' in a list."""
    return (name or "").strip().removeprefix("Samsung ").removeprefix("SSD ")


def is_gpu(channel: dict) -> bool:
    return channel["hardware_type"].startswith("Gpu")


class SensorList:
    def __init__(self, r: History, live: dict | None, names: dict, board: dict | None) -> None:
        """names: what the person calls their sensors, from config.json. board: the file of this
        motherboard, when there is one."""
        live = live or {}
        self.names = names
        self.board = board or {}
        self.cpu = live.get("cpu") or {}
        self.cards = live.get("gpus") or []
        self.disks = {disk["index"]: disk for disk in live.get("disks") or []}
        self.extras = {x["key"]: x for x in live.get("sample", {}).get("extras") or []}
        channels = [c for c in r.channels() if c["type"] == "Temperature"]
        self.channels = [c for c in channels if c["key"] in self.extras] or channels
        self.found: list[dict] = []
        self._taken: set[str] = set()

    def build(self, cores: int, metrics: set[str]) -> list[dict]:
        """cores, metrics: what gave a temperature in the last hours (History.known_columns).

        'column' is where the readings are stored; it is not a part of an answer.
        """
        self._add_cpu(cores)
        for channel in self.channels:
            self._add_board(channel)
        self._add_cards("gpu_temp" in metrics)
        self._add_disks(metrics)
        return self.found

    def _add(
        self,
        sid: str | None,
        group: str,
        name: str,
        column: int | str,
        key: str | None = None,
        *,
        brief: str | None = None,
        raw: str | None = None,
        limit: float | None = None,
        hardware: str | None = None,
        place: str | None = None,
        is_sure: bool = True,
        note: str | None = None,
    ) -> None:
        if not sid or sid in self._taken:
            sid = f"x{column}"
        self._taken.add(sid)
        own_name = self.names.get(key or sid)
        self.found.append(
            {
                "id": sid,
                "group": group,
                "name": own_name or name,
                "short": own_name or brief or name,
                "raw": raw,
                "limit": limit,
                "hardware": hardware,
                "place": place,
                "name_is_certain": is_sure or own_name is not None,
                "note": t(note) if note else None,
                "key": key,
                "column": column,
            }
        )

    def _add_channel(
        self, channel: dict, sid: str | None, group: str, name: str, **more: object
    ) -> None:
        """A sensor whose readings are in the other sensors, under the number of its channel."""
        about = {"raw": channel["name"], "hardware": channel["hardware"], **more}
        self._add(sid, group, name, channel["id"], channel["key"], **about)

    # -- the CPU --------------------------------------------------------------

    def _add_cpu(self, cores: int) -> None:
        channels = [c for c in self.channels if c["hardware_type"] == "Cpu"]
        chiplets = [(c, hw.CHIPLET.fullmatch(c["name"])) for c in channels]
        limit = self.cpu.get("tjmax")
        for channel, chiplet in chiplets:
            if chiplet:
                continue
            is_package = channel["name"] == "CPU Package"
            self._add_channel(
                channel,
                "pkg",
                "cpu",
                t("CPU package") if is_package else t("CPU, the whole chip"),
                brief=None if is_package else t("The CPU"),
                limit=limit,
                place=t("The hottest point inside the CPU's chip"),
            )
        for channel, chiplet in chiplets:
            if chiplet:
                self._add_channel(
                    channel,
                    f"ccd{chiplet[1]}",
                    "cpu",
                    t("Core chiplet {0}", chiplet[1]),
                    place=t("One of the core chiplets inside the CPU"),
                )
        labels = self.cpu.get("labels") or []
        if len(labels) != cores:
            labels = [str(core) for core in range(cores)]
        raw_names = self.cpu.get("names") or []
        for core in range(cores):
            self._add(
                f"c{core}",
                "cpu",
                t("Core {0}", labels[core]),
                f"core:{core}",
                raw=raw_names[core] if core < len(raw_names) else f"CPU Core #{core + 1}",
                limit=limit,
                hardware=self.cpu.get("name"),
                place=t("Inside the CPU's chip"),
            )

    # -- the motherboard, and sensors of your own -------------------------------

    def _add_board(self, channel: dict) -> None:
        if channel["hardware_type"] in ("Cpu", "Storage", "Disk") or is_gpu(channel):
            return
        if channel["hardware_type"] == own.HARDWARE:
            self._add_own(channel)
            return
        group = "other" if channel["hardware_type"] in MORE_PARTS else "board"
        described = self.board.get("sensors", {}).get(channel["key"])
        sid, name = None, None
        if group == "board":
            sid, name = hw.known_name("Temperature", channel["name"])
        if described:
            self._add_described(channel, group, described)
        elif name:
            self._add_channel(channel, sid, group, name, note=BY_LIBRARY)
        else:
            is_bare = bool(hw.BARE.fullmatch(channel["name"]))
            note = UNKNOWN if is_bare else BY_LIBRARY
            self._add_channel(channel, None, group, channel["name"], is_sure=not is_bare, note=note)

    def _add_own(self, channel: dict) -> None:
        # the name in the file may have changed since the first reading
        said = self.extras.get(channel["key"], channel)
        self._add_channel(
            channel,
            f"own_{channel['key'].rsplit('/', 1)[-1]}",
            "own",
            said["name"],
            raw=channel["key"],
            hardware=None,
            note=N("From a file of yours, in the folder own"),
        )

    def _add_described(self, channel: dict, group: str, described: dict) -> None:
        """A sensor that the file of this motherboard names."""
        label = described.get("label")
        is_certain = self.board["certain"]
        self._add_channel(
            channel,
            described["id"],
            group,
            hw.say(described["name"]),
            brief=hw.say(described.get("short")),
            raw=f"{label} ({channel['name']})" if label else channel["name"],
            hardware=self.board["boards"][0],
            place=hw.say(described.get("place")),
            is_sure=is_certain,
            note=None if is_certain else hw.say(self.board.get("note")),
        )

    # -- graphics cards -------------------------------------------------------

    def _add_cards(self, has_main: bool) -> None:
        """The main card has a metric of its own, and everything else is a channel under the key of
        its card. Without live readings the cards are known only from those keys."""
        keys = [card["id"] for card in self.cards]
        if not keys:
            of_cards = (c["key"].split("/")[:3] for c in self.channels if is_gpu(c))
            keys = list(dict.fromkeys("/".join(parts) for parts in of_cards)) or [None]
        for number, key in enumerate(keys):
            card = self.cards[number] if number < len(self.cards) else {}
            is_told = not card or card.get("temp") is not None or card.get("silent")
            if number == 0 and has_main and is_told:
                self._add_main_chip(card)
            for channel in self.channels:
                if is_gpu(channel) and channel["key"].startswith(f"{key}/"):
                    self._add_card_channel(channel, card, number)

    def _add_main_chip(self, card: dict) -> None:
        name = t("Graphics card chip")
        brief = t("Graphics chip")
        place = t("Inside the graphics card's chip")
        if card.get("integrated"):
            name = hw.card_name(card, 0)
            brief = t("Built-in graphics")
            place = t("Inside the CPU's chip")
        self._add(
            "gpu",
            "gpu",
            name,
            "gpu_temp",
            brief=brief,
            raw="GPU Core",
            limit=card.get("slowdown_temp"),
            hardware=card.get("name"),
            place=place,
        )

    def _add_card_channel(self, channel: dict, card: dict, number: int) -> None:
        base = "gpu" if number == 0 else f"gpu{number + 1}"
        what = channel["name"]
        if what in ("GPU Core", "GPU"):
            word = hw.card_name(card, number)
            is_short = len(channel["hardware"]) < 22
            brief = channel["hardware"] if is_short else word
            limit = card.get("slowdown_temp")
            self._add_channel(channel, base, "gpu", word, brief=brief, limit=limit)
        elif what in ("GPU Memory Junction", "GPU Memory"):
            name, brief = t("Memory of the graphics card"), t("Graphics memory")
            if number:
                name = t("Memory of graphics card {0}", number + 1)
                brief = t("Graphics memory {0}", number + 1)
            place = t("In the card's memory chips")
            if "Junction" in what:
                place = t("In the card's memory chips, the hottest point")
            self._add_channel(channel, f"{base}_mem", "gpu", name, brief=brief, place=place)
        elif what == "GPU Hot Spot":
            name, brief = t("Hot spot of the graphics card"), t("Hot spot")
            if number:
                name = t("Hot spot of graphics card {0}", number + 1)
                brief = t("Hot spot {0}", number + 1)
            place = t("The hottest point inside the chip")
            self._add_channel(channel, f"{base}_hot", "gpu", name, brief=brief, place=place)
        else:
            name = hw.known_name("Temperature", what)[1] or what
            self._add_channel(channel, None, "gpu", name)

    # -- disks ----------------------------------------------------------------

    def _add_disks(self, metrics: set[str]) -> None:
        """The first four have metrics of their own; the others, and the inner sensors of an NVMe
        disk, are channels."""
        for index, metric in enumerate(DISK_TEMPS):
            if metric in metrics and (not self.disks or index in self.disks):
                disk = self.disks.get(index, {})
                self._add(
                    f"d{index}",
                    "disk",
                    short_disk(disk.get("name")) or t("Disk {0}", index),
                    metric,
                    brief=self._count_disk(disk),
                    raw="Composite" if disk.get("bus") == "NVMe" else "S.M.A.R.T.",
                    limit=disk.get("warning"),
                    hardware=disk.get("name"),
                    place=t("Inside the disk"),
                )
        for channel in self.channels:
            if channel["hardware_type"] == "Disk":
                index = channel["key"].split("/")[2]
                name = short_disk(channel["hardware"])
                place = t("Inside the disk")
                self._add_channel(channel, f"d{index}", "disk", name, raw="S.M.A.R.T.", place=place)
        for channel in self.channels:
            if channel["hardware_type"] == "Storage":
                number = channel["key"].rsplit("/", 1)[-1]
                self._add_channel(
                    channel,
                    f"nvme{number}",
                    "disk",
                    t("{0}, inner {1}", short_disk(channel["hardware"]), number),
                    brief=t("NVMe inner {0}", number),
                    place=t("Inside the disk. The maker does not say where exactly"),
                )

    def _count_disk(self, disk: dict) -> str | None:
        """'NVMe disk', and 'NVMe disk 2' when there is another one before it."""
        bus = disk.get("bus")
        if not bus:
            return None
        same = [index for index, other in self.disks.items() if other.get("bus") == bus]
        number = sum(index <= disk["index"] for index in same)
        return t("{0} disk", bus) if number < 2 else t("{0} disk {1}", bus, number)
