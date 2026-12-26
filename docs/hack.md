# Make it yours

[Using the program](use.md) · [Improving it for everybody](improve.md) · [With an AI agent](mcp.md)

Take a breath, and take your time. This is a free, open source project, and it isn't perfect. It knows Windows, it has never met most of the devices in the world, and our own PC is warm too. What it does have is pieces that come apart easily, and this guide shows where to pull.

There is no wrong way to use it. Change one colour and stop there, or give it another name and walk away with the whole thing. The licence is [MIT](../LICENSE): you owe nobody anything but the licence text.

No framework, no package manager, and no build step for the page. The monitor needs only Python's standard library, and the C# compiler is already in your Windows. The guide goes from "one text file" to "a program of your own", so get out wherever it's warm enough for you.

## What you're working with

```mermaid
flowchart LR
  reader["sensors/<br>reads the chips, as administrator"] --> collector
  windows["Windows, NVML, Core Temp"] --> collector
  own["your files in own/"] --> collector
  collector["collector.py<br>one sample a second"] --> store["store.py<br>writes to SQLite"]
  collector --> alerts["alerts.py"]
  store --> history["history.py<br>reads from SQLite"]
  collector --> answers
  history --> answers["answers/<br>one answer for everybody"]
  answers --> api["api.py<br>HTTP on 127.0.0.1"]
  answers --> mcp["mcp.py<br>AI agents"]
  api --> web["web/<br>the page"]
  api --> app["app/<br>the widgets"]
  api --> yours["your program"]
```

| You want | You touch | You need |
|---|---|---|
| A sensor that Windows does not know | One small file, no code | Anything that can write a number |
| Your own limit for a warning | `config.json` | A text editor |
| Readings in another program | Nothing here | HTTP |
| Other colours, names, languages, jokes | One file each: [colours](colours.md), [names, languages and jokes](improve.md) | A text editor |
| Your own PC in 3D | [models](models.md) | Blender |
| Something new on the page, in the widgets or for the agent | The recipes below | An evening |

What is in every folder is [in the other guide](improve.md#changing-the-code). You do not need the hardware that you write for: `py tools/show_machine.py` plays made-up PCs, from a Ryzen to a virtual machine.

## A sensor of your own, without code

A thermometer in the room, a water pump, a 3D printer, a power meter: whatever can write a number into a file can be a sensor here. Make a folder `own` inside `data` (in an installed copy: `%LOCALAPPDATA%\ThisIsWarm\own`), and in it a file such as `room.txt`:

```text
23.4
```

Within half a minute it is on the page, among the heat sensors, with a history, in the measurements before and after a change, and in the answers to your agent. For a name, or for something that is not a temperature, write `pump.json`:

```json
{"name": "Water pump", "type": "Fan", "value": 2150, "good_for": 60}
```

| Field | What it says |
|---|---|
| `value` | The number. `null` when there is no reading |
| `name` | What to call it. Without it, the name of the file |
| `type` | `Temperature` (°C, the default), `Fan` (RPM), `Voltage` (V), `Power` (W) or `Level` (%) |
| `good_for` | After how many seconds without a new file the reading is too old. The default is 300 |

- The name of the file is the name of the sensor: lowercase letters from a to z, digits, `-` and `_`. Up to 32 files.
- Keep rewriting the file, even when the number hasn't changed. A script that died looks like a sensor that does not answer, and it should.
- Nothing in the file is ever run. A mistake is explained in the log, once.

A thermometer that has a web page, in PowerShell. The address and the field are an example, so put in those of your own:

```powershell
while ($true) {
  $t = (Invoke-RestMethod http://thermometer.local/temperature).celsius
  "$t" | Out-File data\own\room.txt -Encoding ascii
  Start-Sleep 30
}
```

Something that works on every PC, in Python:

```python
import json, shutil, time
from pathlib import Path

folder = Path("data/own")
folder.mkdir(parents=True, exist_ok=True)
while True:
    disk = shutil.disk_usage("C:/")
    percent = disk.used / disk.total * 100
    reading = {"name": "Disk C is full", "type": "Level", "value": percent}
    (folder / "disk_c.json").write_text(json.dumps(reading))
    time.sleep(60)
```

## A warning about it

Copy the part `alerts` from `config.example.json` into your `config.json`, because your list replaces the one of the program, and add a line with `own:` and the name of your file:

```json
{
  "alerts": [
    {
      "id": "hot_room", "title": "The room is hot", "metric": "own:room",
      "above": 30, "clear_below": 28, "for_seconds": 60, "severity": "warning", "notify": true
    }
  ]
}
```

Restart the monitor. A warning shows a Windows notification, stays in the log, and remembers which programs were busy at that moment.

## Your numbers in other programs

The page, the widgets and the MCP server all ask the same small HTTP server, and so can you. It answers only to this PC.

```python
import json, urllib.request

now = json.load(urllib.request.urlopen("http://127.0.0.1:48640/api/current"))
print(now["cpu"]["temp_max"])   # {"value": 61.0, "unit": "°C", "available": true, ...}
```

Reading has addresses such as `/api/current`, `/api/sensors`, `/api/heat`, `/api/history`, `/api/alerts` and `/api/programs`. Every tool that an agent has is also a `POST` to `/api/tool/` and its name, with the header `X-ThisIsWarm`, which keeps web pages in your browser away from it:

```python
import json, urllib.request

ask = urllib.request.Request(
    "http://127.0.0.1:48640/api/tool/get_heat",
    data=b'{"minutes": 60}',
    headers={"X-ThisIsWarm": "1", "Content-Type": "application/json"},
)
for sensor in json.load(urllib.request.urlopen(ask))["sensors"]:
    print(sensor["name"], sensor["now"], "max", sensor.get("max"))
```

All the tools are in `thisiswarm/mcp.py`, and [the guide for agents](mcp.md#what-it-can-do) lists them. A value that nobody measured is `null`, with the reason beside it, so check `available` before you do arithmetic.

## A new tool for an agent

Three places, one question. In `thisiswarm/answers/live.py`, inside `class Live`, write the answer:

```python
    def is_it_warm(self, args: dict | None = None) -> dict:
        """The question that this program is named after."""
        now = self.current()
        if not now["available"]:
            return now
        cpu = now["cpu"]["temp_max"]
        warm = cpu["value"] >= 55 if cpu["available"] else None
        return {"warm": warm, "cpu": cpu, "says": (now["mood"] or {}).get("says")}
```

In `thisiswarm/mcp.py`, add it to the list of tools, beside `get_history`:

```python
    (
        _tool(
            "is_it_warm",
            N("Is it warm?"),
            "One short answer: whether the CPU is warm now, and what the PC says about it.",
        ),
        "is_it_warm",
    ),
```

And if you want an address for it too, in `thisiswarm/api.py`:

```python
PATHS = {
    "warm": "is_it_warm",
```

Restart the monitor. `http://127.0.0.1:48640/api/warm` answers, and an agent finds the tool the next time it connects. The description is all that the agent knows, so write it for somebody who never saw your code.

## A new part of the page

In `web/index.html`, where you want it:

```html
<section id="hottest">
  <h2 data-t>The hottest thing right now</h2>
  <p id="hottest-say"></p>
</section>
```

A new file in `web/js/`, with the name `hottest.js`:

```js
/* The hottest sensor, at the moment that the page shows. */

import { showSection } from './now.js';
import { sensors, valueOf } from './state.js';
import { $ } from './tools.js';
import { degrees, tr } from './words.js';

export function drawHottest() {
  const measured = sensors().filter(({ id }) => valueOf(id) != null);
  const [hottest] = measured.sort((a, b) => valueOf(b.id) - valueOf(a.id));
  showSection('hottest', hottest != null);
  if (hottest == null) return;
  $('hottest-say').textContent = tr('{0}, at {1}', hottest.name, degrees(valueOf(hottest.id)));
}
```

And two lines in `web/js/main.js`, which connects the parts: `import { drawHottest } from './hottest.js';` at the top, and `drawHottest();` in the function `drawLive`, after `drawTemperatures();`. To let it follow the slider into the past, add `drawHottest` to the list in `onMoment(…)` too.

Reload the page. That is the whole build. A few things that are already there for you:

| Name | From | What it gives |
|---|---|---|
| `state.current` | `state.js` | The answer of `/api/current` |
| `sensors()`, `valueOf(id)` | `state.js` | The heat sensors, and the temperature of one of them at the moment that the page shows |
| `el(tag, props, ...children)` | `tools.js` | A new element |
| `degrees`, `percent`, `quantity` | `words.js` | A number with its unit, as the language of the page writes it |
| `tr('…{0}…', x)` | `words.js` | A text, in the language of the page |
| `showSection(id, visible)` | `now.js` | Shows or hides a part, together with its link at the top |

Colours come from the theme, as CSS variables such as `var(--ink)` and `var(--card)`. That is how your part also looks right in the other four themes.

## A new widget

Everything is in `app/Faces.cs`. The widget itself is one class:

```csharp
    /// <summary>The first reading from the folder own.</summary>
    class Mine : Face
    {
        public Mine() : base("mine", L.T("Your own sensor"),
            L.T("The first reading from your folder own"), "heat")
        {
            H = 86;
        }

        public static object[] Row(object now)
        {
            return J.List(now, "sensors", "rows").OfType<object[]>()
                .FirstOrDefault(row => ((string)row[Pc.RowId]).StartsWith("/own/"));
        }

        static string Caption
        {
            get
            {
                object[] row = Row(Feed.Now);
                return row == null ? L.T("Your own sensor") : (string)row[Pc.RowName];
            }
        }

        static string Value
        {
            get
            {
                object[] row = Row(Feed.Now);
                double? value = row == null ? null : J.Num(row[Pc.RowValue]);
                return value == null ? "–" : L.Num(value.Value, "0.#") + " " + row[Pc.RowUnit];
            }
        }

        // what the picture depends on: it is drawn again only when this changes
        protected override string Look() { return Caption + Value; }

        protected override void Draw(DrawingContext dc)
        {
            Ink.Slab(dc, 0, 0, W, H, 22, Ink.Card);
            Ink.Text(dc, Caption, 20, 24, 14, Ink.Soft, -1);
            Ink.Text(dc, Value, 20, 54, 30, Ink.White, -1, true, true);
        }

        // for the tooltip and for a screen reader
        public override string Say(Point? at) { return Caption + ": " + Value; }
    }
```

Then tell the program about it, in the same file:

- in `Order`, add `"mine"` where you want it in the list,
- in `Pc.Look`, before `string[] list`, add `if (Mine.Row(now) != null) here.Add("mine");`, so that it is offered only when there is something to show,
- in `Make`, add `case "mine": return new Mine();`.

Close the widgets, because Windows does not replace a program that is open. Then run `app\build.cmd` and open the program again. To see all the widgets as pictures, without touching your screen, while the monitor runs:

```powershell
.\ThisIsWarm.exe --pictures C:\somewhere
```

The compiler that comes with Windows stops at C# 5: no `$""`, no `?.`.

Write new texts in the code itself, inside `L.T()`, so that [another language](improve.md#another-language) stays possible. In a program of your own, you decide.

## Give it another name

Is it going somewhere else? Give it its own name before the first change, in a fresh copy:

```powershell
py tools/make_it_yours.py CoolRig --look
py tools/make_it_yours.py CoolRig
.\build.cmd
py -m unittest discover -s tests
```

The first line only says what would change. The second one changes the name in the texts, the files and the folders, takes another port, and gives the installer an identity of its own, so your program and ThisIsWarm can live on one PC. It leaves `LICENSE` and `THIRD_PARTY.md` alone. Keep them: the MIT licence asks that its text stays in every copy, and the libraries have licences of their own. Under the line with our copyright, add your own.

Pictures do not change by themselves:

- The logo at the top of the page becomes your name in letters.
- The chip in the bath is Dip. It stays in `app/icon.ico`, `web/icon.svg` and the two pictures of the installer, `installer/side.bmp` and `installer/small.bmp`, until you put your own there.
- The pictures in `docs/pictures` still show the old name. `tools/record_demo.mjs` takes new ones of the page.

A copy that stays close to the original is easier to update as a fork: keep your changes in new files, in `boards/`, `themes/`, `lang/` and `own/`, and pull from time to time.

## Things somebody should build

Everyone is welcome to build whatever they want, whether it is on this list or nowhere near it:

- Readings for Home Assistant, Prometheus or MQTT. Everything is already in `/api/current`
- IoT gadgets in both directions: a thermometer in the room, a smart plug or power meter, a water-cooling loop, a 3D printer, or an ESP32 and a lamp that changes with the PC's heat
- Mobile and small screens: a comfortable view or an app for Android and iPhone, or a spare phone on the desk or a small screen inside the case, with [a careful way to reach the PC](faq.md#can-i-watch-my-pc-from-my-phone)
- A message to your phone when the CPU passes 90°, from your own script and your own account
- A part of the page that shows how much warmer than the room the PC is
- A widget that shows only the mood
- Other devices and systems: Mac, Linux, home servers, NAS boxes and single-board computers. [What is ready for that, and what is not](faq.md#mac-linux-android)

More directions are in [ROADMAP.md](../ROADMAP.md). Built something? Show it in an [issue](../../../issues). If others can use it too, [send it](../CONTRIBUTING.md).
