# Using ThisIsWarm

[Questions](faq.md) · [With an agent](mcp.md) · [Privacy](privacy.md) · [3D models](models.md) · [Colours](colours.md) · [Improve the program](improve.md)

## Start it

1. Open `ThisIsWarm.exe`. The widgets appear on the desktop, and an icon appears beside the clock.
2. Windows asks for an administrator's approval for the sensor reader. With it the program reads the CPU, the motherboard and its fans, and AMD and Intel graphics. If you refuse, [everything else still works](../README.md#what-it-can-read). The ZIP copy has no sensor reader, so it does not ask.
3. A double click on a widget opens the full page in the browser: <http://127.0.0.1:48640/>.

If the PawnIO driver is missing, a window says what it is and offers a button. Nothing is installed until you press it. **Not now** is fine, and you can come back to it from the control centre.

Nothing leaves the PC, and the page answers only on this PC. The program doesn't start with Windows unless you turn on **Start together with Windows** in the control centre.

Without the widgets: `start.cmd` starts the monitor and the sensor reader and opens the page, and `stop.cmd` stops them. They come with the source.

## The widgets

- **Move**: drag. **Open the page**: double click. The measurement widget is different: a click on it starts and stops a measurement. **Menu**: right click.
- The control centre opens from the icon beside the clock. It chooses which widgets are shown, their size and opacity, whether they stay above other windows, and the colours.
- A PC is offered only the widgets that it can fill. A second graphics card has its own gauge, and a virtual machine has no heat gauges at all.
- In the menu of the icon and of every widget, **Close, and the monitor keeps recording** closes the widgets only. **Close and stop the monitor** stops everything.

## The page

| Part | What it answers |
|---|---|
| Where the heat is now | The 3D model. Drag to turn it, use the wheel to come closer, and press a mark to see that sensor |
| Who uses the most | Who uses the CPU, the graphics card and the memory, now and over the week |
| Every program that runs | The whole list, with a search, who made each program, and a button that asks to close it |
| Cores | Every core of the CPU: its temperature and its load |
| Every heat sensor | Each sensor's reading, its lowest and its highest. Press sensors to draw them together in the chart |
| Temperature, and the heat map | The chosen sensors over time, and all of them as one picture. The slider, or the play button, shows the model at a moment in the past |
| What changed at the same load | The chosen period against the 14 days before it, at the same power |
| Power, and load | The CPU and the graphics card, in watts and in percent |
| What starts with the PC | Everything that may start by itself, who made it, and what is new |
| Log of findings | What went wrong: overheating, a fan that stopped, a crash, protection that was turned off |
| Security, free space, data use | What Windows says about its own protections, how full the drives are, and which programs used the internet |
| Fans, voltages and power | Everything else that the chips answer |
| Control | Shortcuts to Windows settings and tools, notifications, and the hardware report |
| How it looks | [Further down](#how-it-looks) |

The buttons at the top choose the period: an hour, 6 hours, a day, a week or 30 days.

## Did a change help?

Changed the cooler, cleaned the dust, moved a fan? Measure before and after.

1. Let the PC rest for a few minutes.
2. Press **Start a measurement**, and run the work that usually warms the PC up.
3. After a few minutes press again to stop.
4. Make your change, and do steps 1 to 3 again with the same work.
5. In the result, under **Measurement … against …**, choose the two. Every sensor shows how much cooler or warmer it was on average, and the watts of both stand above it.

Heat follows power, so read the watts first:

- **Similar** means that the two differ by less than 3 W, or by less than a tenth. The work can still have been another one.
- **Not the same** means that part of the difference comes from the work, and not from your change.
- **Not known** means that the power of the processor or of the graphics card was not measured in both. Then nobody can say.
- A sensor that only one of the two measured, and a card or a disk that was replaced in between, are named and not compared.

One measurement alone also says something: what every sensor was in the minute before it, and how much it rose.

The temperature of the room is not measured, and it moves every sensor. Measure at a similar time of day.

## What the numbers mean

- **A dash (–)** or **Not available** means that the sensor did not answer. The program never fills in a guess. The colours of the 3D model between the sensors are only a drawing, and the numbers are the readings.
- **A Ryzen processor** gives one temperature for the whole chip, not one for each core. The cores then show their load.
- **A name with a note** is a name that was not confirmed. Motherboard chips do not say what each sensor measures.
- **A fan at 0 RPM** stands still. On a graphics card that is usually fine: many cards stop their fans while they are cool. A fan of the case or of the CPU that turned before and then stopped is a finding.

## How it looks

The button **How it looks** is at the top of the page: the colours, and the 3D model. The control centre offers the same colours, and the page and the widgets change together. The program speaks English, and [another language](improve.md#another-language) is one file.

To make your own colours, see [Colours](colours.md). To show your own PC in 3D, see [3D models](models.md).

## Settings

What the page does not offer is in a file. Copy `config.example.json` to `config.json`, keep only the lines that you change, and restart the monitor. The file is yours: an update of the program does not touch it.

| Copy | Where `config.json`, the history and your own themes and models are |
|---|---|
| Installed | `%LOCALAPPDATA%\ThisIsWarm` |
| ZIP, or from the source | `config.json` beside the program, and everything else in `data` |

| Setting | What it does |
|---|---|
| `port` | The port of the page, 48640 |
| `alerts` | When to warn, and after how many seconds |
| `notifications` | `false` turns the Windows notifications off |
| `sensor_names` | Your own names, such as `"/lpc/it8688e/0/fan/0": "Front fan"` |
| `main_gpu` | A part of the name of the card that the main gauge shows |
| `pc_kind` | `desktop`, `laptop` or `virtual`, when the program chose the wrong one |
| `keep_minute_days` | How long the history is kept, 90 days. [The other times](privacy.md#what-is-kept) |
| `model` | The name of a [3D model of your own](models.md) |
| `mood` | `false`: the PC stops saying how it feels |

## Connect an agent

While the monitor runs, an agent such as Claude can ask it over MCP, at `http://127.0.0.1:48640/mcp`, in plain words: "how hot did the CPU get during the last render?" [How to connect, and what to ask](mcp.md).

## When something is missing

| What you see | Why, and what to do |
|---|---|
| No temperature of the CPU | The sensor reader is off, or the PawnIO driver is not installed. The page says which. The ZIP copy has no reader at all, and there the CPU is read only while [Core Temp](https://www.alcpu.com/CoreTemp/) is open |
| No readings of an AMD or Intel graphics card | They come from the sensor reader too |
| No temperature, and it is a virtual machine | A virtual machine cannot see the sensors of the real PC. Run the program on the real one |
| Fans are missing | The motherboard's chip is not known to the sensor library yet, or the fans are not connected to the board |
| The picture is not of your PC | Expected: the general picture fits every PC. [Make your own](models.md) |
| A laptop's battery empties faster | Reading an NVIDIA card may keep it awake. Close the program when you are on battery |

Still not right? Under **Control** on the page, **Hardware report** saves a file that says what your sensors answer, without serial numbers or names. Look at it, then attach it to an issue.
