"""Prints every sensor that the sensor reader gives now, with the names of the sensor library.

  py tools/show_sensors.py        now
  py tools/show_sensors.py 30     waits up to 30 seconds for a reader that is only starting

For whoever adds a chip or a card to thisiswarm/hardware.py. The reader must be running.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from thisiswarm.sensors import HardwareReader  # noqa: E402


def main(args: list[str]) -> int:
    reader = HardwareReader()
    last_try = time.monotonic() + (float(args[0]) if args else 0)
    data = reader.read()
    while not data["ok"] and time.monotonic() < last_try:
        time.sleep(0.5)
        data = reader.read()
    if not data["ok"]:
        print(data["reason"], file=sys.stderr)
        return 1

    age_ms = time.time() * 1000 - data["ts"]
    print(f"{data['library']} | {data['driver'] or 'no driver'} | {age_ms:.0f} ms ago")
    for part in data["hardware"]:
        print(f"\n[{part['type']}] {part['name']}  {part['id']}  {part.get('error', '')}".rstrip())
        for key, name, kind, value in part["sensors"]:
            print(f"   {kind:<12}{name:<34}{value}   {key}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv[1:]))
