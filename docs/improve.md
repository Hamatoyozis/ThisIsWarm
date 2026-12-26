# Improving ThisIsWarm

[Using the program](use.md) · [3D models](models.md) · [Colours](colours.md)

You can help without writing code. The first three parts below need only a text editor.

## Your PC is not shown well: send a report

1. On the page, under **Control**, press **Hardware report**. Or, while the monitor runs, write `.\warm report --out my-pc.json`.
2. Open the file and look through it. It holds the models of the parts and the readings, without serial numbers, names or programs. Your own sensors, from the folder `own`, are left out, and `--own` adds their temperatures.
3. Attach it to an issue, and write what is missing or wrong.

With the report, anybody can see the program as it looks on your PC:

```powershell
py tools/show_machine.py my-pc.json
```

It prints the address of the page. For the widgets too: `.\ThisIsWarm.exe --port 48641`.

## Names for the sensors of your motherboard

The chips on a motherboard only say "Temperature #3". A file in `boards/` says what that is.

1. Find the board's name as Windows gives it: it is in `.\warm report`, under `pc`.
2. List the sensors and their keys: `.\warm sensors`, while the monitor runs.
3. Copy `boards/toaster-1.json`, and change it:

```json
{
  "boards": ["THE NAME FROM WINDOWS"],
  "maker": "Maker",
  "source": "Where the names come from, such as the page of the manual",
  "certain": false,
  "sensors": {
    "/lpc/it8688e/0/temperature/4": {
      "id": "vrm", "at": [0.27, 0.295],
      "name": {"en": "CPU voltage regulators"}
    }
  }
}
```

- `at` is the place on the board: from 0 to 1 across from the left edge, and from 0 to 1 down from the top edge.
- `certain` is `true` only when the maker says it, or when you warmed one part and saw one sensor follow it. Otherwise the page says that the name was not confirmed.
- `model` is the name of a 3D model, when there is one for this board.
- **Do not guess.** A sensor that is not in the file keeps its own name.

Restart the monitor to see it. A mistake in the file is explained in `data/thisiswarm.log`.

## Another language

The English text in the code is the key, and every other language is one file in `lang/`.

1. Make the file, with the code of the language:

```powershell
py tools/language.py --add es
```

2. Fill in `language` (its own name), `locale`, and the translations. Keep `{0}` and `{1}`: numbers and names go there.
3. Choose it on the page, under **How it looks**. A text that is still empty is shown in English, so half a translation already works.
4. See what is missing: `py tools/language.py es`

The program comes in English. The page and the widgets offer a choice as soon as there is a second file in `lang/`.

## Changing the code

Only for yourself, or into a program of your own? [Make it yours](hack.md) has ready recipes.

| Folder | What it is | Language |
|---|---|---|
| `thisiswarm/` | Readings, history, alerts, findings, the local server and MCP | Python, standard library only |
| `web/` | The page: `web/index.html`, `web/style.css`, and one file in `web/js/` for every part of the page | JavaScript modules. No framework, and no build step |
| `app/` | The desktop widgets | C# 5 and WPF |
| `sensors/` | The sensor reader, the only part that runs as administrator | C# 5 |
| `model/`, `tools/` | The 3D models, and tools for whoever works on the program | Python |
| `boards/`, `themes/`, `lang/` | Sensor names, colours and languages | JSON |
| `tests/` | The tests, and made-up PCs in `tests/machines` | Python |

Where to look first:

| To change | Start here |
|---|---|
| How a kind of hardware is read | `thisiswarm/hardware.py`, the only file that knows the names each maker uses |
| Which heat sensors are shown, and their order | `thisiswarm/sensor_list.py` |
| What is kept, and for how long | `thisiswarm/store.py` writes it, `thisiswarm/history.py` reads it |
| What is told when something goes wrong | `thisiswarm/incidents.py` for the Windows log, `thisiswarm/protections.py` for what protects the PC |
| What an agent can ask | `thisiswarm/mcp.py` for the words, `thisiswarm/answers/` for the answers |
| A part of the page | Its file in `web/js/`. `web/js/main.js` connects them |
| A widget | `app/Faces.cs` |

After a change in Python, restart the monitor. After a change in `web/`, reload the page. After a change in `app/`, close the widgets and run `app\build.cmd`.

You do not need the hardware. `py tools/show_machine.py` lists the PCs in `tests/machines`, and runs the program as if it were on one of them.

## A better joke

Everything that the PC says about its own heat is in `thisiswarm/mood.py`, sorted by temperature. Add a line inside `N()`.

- It is about the PC and its heat, and never about the person who uses it.
- It is short enough for a widget, and still funny on the tenth day.
- It gives no number and no advice. The numbers are beside it, and they are serious.

## The browser version, its pictures and a release

| To make | Run |
|---|---|
| The browser version, on this PC | `py tools/make_demo.py --serve` |
| A picture of the guides, while the browser version is open | `node tools/record_demo.mjs docs/pictures/warm.gif`. The names of the other pictures are in its first lines |
| The ZIP and the installer, in `dist/`, and the source code of others that has to be beside them | `py tools/make_release.py` |

The browser version is the real page with an imaginary PC behind it, from `tools/demo/`. A change in `web/` appears there too.
The pictures need Node.js 22 and Edge or Chrome, and the moving one also ffmpeg. The installer needs [Inno Setup](https://jrsoftware.org/isdl.php), and `--zip-only` does without it.

GitHub does the same by itself, with the files in `.github/workflows`:

| File | When | What it does |
|---|---|---|
| `checks.yml` | Every pull request, and every change on `main` | Builds the program, runs the tests, also with the oldest Python that the program supports, and makes the ZIP and the installer. The files of `main` stay on the page of the run for a week |
| `release.yml` | A tag such as `v0.1.0` | The same, and then a draft of a release with the files, their SHA-256 and the text from `CHANGELOG.md`. A person reads it and publishes |
| `demo.yml` | Only after you turn it on, as its first lines explain | The browser version, as the web site of your repository |

In a fork, GitHub starts none of this before you allow it in the **Actions** tab.

To make a release: change the version in `thisiswarm/__init__.py`, `app/Program.cs`, `app/app.manifest` and `sensors/SensorReader.cs`, write the date beside the version in `CHANGELOG.md`, and push a tag with the same number. If one of them does not agree, the work stops and says which.

## Tests

```powershell
py -3 -m unittest discover -s tests
```

They take about two minutes, open nothing on the screen, and need no special hardware. A report that is saved in `tests/machines/` with an `expected` part becomes a test, so support for that PC stays.

## Rules of the project

1. **Show only what was measured.** A sensor that did not answer is a dash, never a zero and never an estimate.
2. **Nothing leaves the PC.** No telemetry, no check for updates, and the server listens only on `127.0.0.1`.
3. **The sensor reader only reads.** It takes no commands and sets nothing: no fan speeds and no voltages.
4. **No new driver.** The program reads through PawnIO, which is signed, and never installs it by itself.
5. **No private data in the repository.** A test looks for names, paths and addresses.
6. **Say what is not known.** A finding says what was recorded, and not a cause that was not proven.

## Sending a change

1. Copy the project on GitHub (Fork), and make a branch.
2. Make one change at a time, and run the tests.
3. Open a pull request. Say what changed, on which PC you tried it, and what you did not try. For a change that can be seen, add a picture.
4. Send only what you made, or what its licence allows to pass on. Then add who made it and the licence to [THIRD_PARTY](../THIRD_PARTY.md). No logos, and no pictures or drawings of a company.
