# For AI agents that work on this code

People: see [CONTRIBUTING.md](CONTRIBUTING.md). An agent that wants to *use* the monitor: see [docs/mcp.md](docs/mcp.md).

## Before anything

- `py -3 -m unittest discover -s tests` runs every test, and one file alone is `py -3 tests/test_heat.py`. They need no monitor, no driver and no special hardware, and open nothing on the screen.
- `py -3 tools/show_machine.py intel-hybrid-laptop --wave --port 48641` runs the page with a made-up PC. `py -3 tools/make_demo.py --serve` runs the browser demonstration on port 48650. Neither touches a real sensor.
- Build: `build.cmd` does everything. Alone: `app\build.cmd` for the widgets, and `sensors\build.cmd` for the reader, after `py -3 tools/get_libraries.py` fetched its libraries. The compiler is the one of Windows, so C# stops at version 5: no `$""`, no `?.`, no expression bodies.

## Never, unless a person tells you to

- Run the reader as administrator, install a driver, or turn on starting together with Windows.
- Add something that sends data out of the PC, a dependency, or a command that the reader obeys.
- Make closing a program possible without the click of a person.
- Commit `data/`, a hardware report with names in it, or a picture of somebody's real program list.

## Rules of the code

- **A reading that is missing stays missing.** `None` in Python, a dash on the page. Never 0, never the last value, never an average instead.
- **Every text is written in English in the code**, inside `t()` or `N()` in Python, `tr()` or `data-t` in the page, `L.T()` in C#. The program comes in English only, and that is how a translation can still be added as one file.
- **Names that makers use for sensors live in one file**, `thisiswarm/hardware.py`.
- **A colour comes from the theme**, not from the code.
- Python is formatted by `black`, and JavaScript, CSS and HTML by `prettier`, both with 100 characters in a line.
- **In `.github/workflows`**, every action is pinned to the full SHA of a commit, and only the job that makes a draft may write. A test checks both.

## Where things are

`thisiswarm/collector.py` takes a sample every second. `store.py` writes it down, and `history.py` reads it back. The modules in `answers/` answer questions, and `api.py` and `mcp.py` pass them on. `sensor_list.py` decides which heat sensors there are, and in what order.

`web/js/main.js` connects the parts of the page, and every part has its own file beside it. `app/Faces.cs` draws the widgets. Each `tests/test_*.py` is about one subject, and `tests/helpers.py` holds what they share.

The guide for changes is [docs/improve.md](docs/improve.md), and [docs/hack.md](docs/hack.md) has recipes for a new widget, a part of the page and a tool.

When you report your work, say what you ran and what you did not try. "Works on Ryzen" is true only if a real Ryzen said so.
