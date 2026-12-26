<div align="center">

<h1><img src="docs/pictures/hero.jpg" alt="ThisIsWarm, a free, open source heat monitor for Windows. Your PC has been trying to tell you something. A calm chip takes a hot bath in a heatsink, and everything around it melts."></h1>

**You cleaned the fans. Did it help?**

ThisIsWarm measures before and after, shows *where* your PC is warm, and remembers *when* it was.

![A PC goes from doing nothing to doing everything, and gets warm on the way](docs/pictures/warm.gif)

[**Try it in your browser**](https://hamatoyozis.github.io/ThisIsWarm/) · [Quick start](#quick-start) · [Make it yours](#make-it-yours) · [Guides](#guides) · [Questions](docs/faq.md)

[![Checks](https://github.com/Hamatoyozis/ThisIsWarm/actions/workflows/checks.yml/badge.svg)](https://github.com/Hamatoyozis/ThisIsWarm/actions/workflows/checks.yml) [![MIT licence](https://img.shields.io/badge/licence-MIT-a07cf0)](LICENSE) ![Windows 10 and 11](https://img.shields.io/badge/Windows-10%20and%2011-3aa3e6) ![Mood: comfortably warm](https://img.shields.io/badge/mood-comfortably%20warm-ff6b35)

<sub>The picture and the browser version show an imaginary PC.</sub>

</div>

## Quick start

You need 64-bit Windows 10 or 11, and [Python](https://www.python.org/downloads/windows/) 3.11 or newer. There are no packages to install. In PowerShell:

```powershell
git clone https://github.com/Hamatoyozis/ThisIsWarm.git
cd ThisIsWarm
.\build.cmd
.\ThisIsWarm.exe
```

`build.cmd` fetches the sensor libraries (6.6 MB, checked by SHA-256) and builds two small programs with the compiler that Windows already has. The widgets appear on the desktop, and the full page is at `http://127.0.0.1:48640/`.

> [!NOTE]
> **At every start, Windows asks for an administrator's approval.** It is for the sensor reader, a small program that only reads: Windows lets nobody else near these sensors. You can say no, and [most of the monitor still works](#what-it-can-read). For the temperature of the processor it also needs the free, signed driver [PawnIO](https://pawnio.eu/): `winget install namazso.PawnIO`. ThisIsWarm says when the driver is missing, and never installs it by itself.

**Without Python:** an installer, and a ZIP that needs no installation, come with every [release](../../releases). Both have Python inside.

- They need 64-bit Windows 10 from version 1903, or Windows 11.
- The ZIP has no sensor reader, so [it shows less](#what-it-can-read): the temperature of the processor only while Core Temp is open, and no motherboard sensors at all.
- They are not signed by a publisher that Windows knows, so Windows may warn before it opens them. [How to check a file](SECURITY.md#what-is-not-here).

## What it does

![The page: the heat on a 3D model, and every sensor with its lowest and highest](docs/pictures/page.jpg)

- **Shows where the heat is.** A 3D model glows like in a thermal camera: the processor, the graphics card, the drives, the motherboard. The model is a general one, and [yours can be your own PC](docs/models.md).
- **Remembers.** Charts from an hour to a month, the hottest moments, and what was running at the time.
- **Compares at the same power.** Today against the two weeks before. That is how a cooler that slowly fills with dust gets caught.
- **Names names.** Who uses the processor, the graphics card and the memory. What starts with Windows, and who made it.
- **Keeps a log of what went wrong.** Overheating, a fan that stopped, a crash, protection that was turned off.
- **Sits on the desktop.** Small widgets for what you care about. Close them, and the monitor keeps recording.
- **Never makes a number up.** A sensor that did not answer is shown as one that did not answer.

![The desktop widgets](docs/pictures/widgets.jpg)

### Did that help?

You cleaned the dust, changed the cooler, moved a fan. Measure once before and once after, with the same work, and put the two side by side:

![Two measurements against each other: every sensor before and after the cleaning](docs/pictures/compare.jpg)

The watts of both stand beside the result. If the load was not the same, or if nobody measured it, it says so instead of praising your work.

### Ask your agent

A built-in [MCP](https://modelcontextprotocol.io/) server lets an AI agent ask the PC itself. Every answer has a unit, a time and a source, so there is nothing to guess.

Before you connect one: it sees what the page shows, and that includes the names of your programs and texts from the Windows log. An agent that runs in the cloud takes them there.

```powershell
claude mcp add --transport http thisiswarm http://127.0.0.1:48640/mcp
```

> *Mark a job, run this render, and tell me how hot it got.*<br>
> *My PC restarted by itself last night. What was going on around that time?*<br>
> *I cleaned the cooler on Sunday. Compare the days after it with the week before it, at the same power.*

The agent can look at everything and touch almost nothing. It can ask to close a program, and then a question opens on your screen. [What it can do, and other clients](docs/mcp.md).

### It has opinions

| When it feels | It says things like |
|---|---|
| cold | *"Is anybody there? I'm bored down here."* |
| calm | *"Comfortably warm, like a cat on a router."* |
| busy | *"Who opened all those tabs?"* |
| hot | *"I'm not sweating. That's thermal paste."* |
| on fire | *"This is not warm. This is lava."* |

One line in the settings turns the jokes off. The numbers stay.

## Make it yours

*Come on in, the water's warm.*

This is a free, open source project, and it isn't perfect. Our own PC runs hot, evenings are short, and there are plenty of devices we never got to. So we connected the pieces and left the lid off. Pull one out, put yours in, and end up with the monitor that *you* need. There is no wrong way to do it, and nobody to ask first.

| Where | How it's going | If you feel like it |
|---|---|---|
| Windows 10 | Feels at home | You're already in the tub |
| Windows 11, Ryzen, Radeon, Arc, laptops | Should be fine, but not tried on a real one yet | [Tell us how it went](docs/improve.md#your-pc-is-not-shown-well-send-a-report), in two clicks |
| Mac, Linux, other devices | Not yet | [Half of the pieces don't mind](docs/faq.md#mac-linux-android). Servers, NAS boxes and single-board computers need the hardware half |
| Mobile and small screens | Not yet | Android, iPhone, tablets, or a small screen on the desk: [the readings are plain JSON](docs/hack.md#your-numbers-in-other-programs), waiting for a view or an app |
| IoT and home automation | Halfway there | [Files in `data/own/`](docs/hack.md#a-sensor-of-your-own-without-code) bring sensors in; Home Assistant, Prometheus, MQTT and ESP32 bridges are wide open |
| Your toaster | Warm, but not supported | Surprise us |

**Start small.** Anything that can write a number can be a sensor here, with no code at all. A thermometer in the room, for example:

```powershell
mkdir data\own
echo '{"name": "The room", "value": 23.4}' | Out-File data\own\room.json -Encoding ascii
```

Take a sip of something. Within half a minute it's on the page, with a history, warnings, and a place in the answers to your agent.

**Then go as deep as you like:**

| You want | It takes | The recipe |
|---|---|---|
| Other colours. The editor tells you when a text cannot be read | Taste | [colours.md](docs/colours.md) |
| Another language, or the names of your motherboard's sensors | One file | [improve.md](docs/improve.md) |
| Your own PC in 3D | Blender, and a little patience | [models.md](docs/models.md) |
| A new widget, a new part of the page, a new tool for the agent | An evening | [hack.md](docs/hack.md) |
| Another name, and a project of your own beside this one | One command | [hack.md](docs/hack.md#give-it-another-name) |

Under the lid there is Python with its standard library, C#, and plain JavaScript: no framework, no package manager, no build step for the page. You don't need the hardware either. `py tools/show_machine.py` plays made-up PCs, from a Ryzen to a virtual machine.

```mermaid
flowchart LR
  chips["Chips"] --> reader["Sensor reader<br>C#, as administrator"]
  reader --> monitor["Monitor<br>Python, one sample a second"]
  windows["Windows"] --> monitor
  own["Your own files"] --> monitor
  monitor --> history[("History<br>SQLite")]
  monitor --> page["Page"]
  monitor --> widgets["Widgets"]
  monitor --> agents["AI agents"]
```

Everyone is welcome to build whatever they want: support for another device, a mobile view, an IoT gadget, or a project of your own ([what comes next](ROADMAP.md)). Built something? [Show it](../../issues), even if it's held together with thermal paste. Built nothing, and just watched the colours glow? That counts too.

## What it can read

| | With the sensor reader | Without it, and in the ZIP |
|---|---|---|
| Programs, memory, load, what starts with Windows, the log | Yes | Yes |
| Temperature of the disks | Yes | Yes |
| NVIDIA graphics | Yes | Yes |
| AMD and Intel graphics | Yes | No |
| Processor: temperature, power and clock | Yes | Only while Core Temp is open |
| Motherboard: temperatures, fans, voltages | As far as [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) knows its chip | No |

**What was really tried:** one desktop with an Intel processor and a GeForce card, on Windows 10. Ryzen, Radeon, Intel Arc, laptops, a 64-core workstation and a virtual machine were tested only with simulated sensor data. If you have one of those, a [hardware report](docs/improve.md#your-pc-is-not-shown-well-send-a-report) is the best present for this project: two clicks, with no serial numbers and no names in it.

## Or take another one

There are excellent monitors for Windows, and they can run side by side with this one.

| You want | Take |
|---|---|
| Every sensor there is, in the greatest detail | [HWiNFO](https://www.hwinfo.com/) |
| A plain list of sensors, open source | [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor), the library that ThisIsWarm reads with |
| The processor only, in a tiny window | [Core Temp](https://www.alcpu.com/CoreTemp/) |
| To overclock a graphics card, or numbers on top of a game | [MSI Afterburner](https://www.msi.com/Landing/afterburner/graphics-cards) |
| To know when it was hot, who did it, and whether your change helped | This one |

## What happens in your PC stays in your PC

No account, no telemetry, no update check. The page and the MCP server answer only to `127.0.0.1`. [What is kept, where, and for how long](docs/privacy.md).

`127.0.0.1` is the whole PC, not one account. If somebody else is signed in to the same PC at the same time, their programs can open the page too.

The part that runs as administrator only reads. It takes no command except to stop, and it closes by itself a minute after the monitor does. [More about security](SECURITY.md).

It doesn't start with Windows unless you turn that on in the control centre.

## Guides

| About | Guide |
|---|---|
| Using the program | [use.md](docs/use.md) |
| Questions and answers | [faq.md](docs/faq.md) |
| With an AI agent | [mcp.md](docs/mcp.md) |
| What it keeps about you | [privacy.md](docs/privacy.md) |
| Making it yours | [hack.md](docs/hack.md) |
| Your own PC in 3D | [models.md](docs/models.md) |
| Changing the colours | [colours.md](docs/colours.md) |
| Improving the program | [improve.md](docs/improve.md) |

## Help

You do not have to write code. The names of your motherboard's sensors, a language, a theme, a 3D model or a joke about thermal paste are all welcome. Start at [CONTRIBUTING](CONTRIBUTING.md), or see [what comes next](ROADMAP.md).

If it made you clean your fans, a star helps the next warm PC find it.

## Thanks

Talking to hundreds of kinds of sensors is the hard part, and other people did it:

- [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) and its contributors made the library that reads the sensors. It grew from Open Hardware Monitor by Michael Möller.
- [PawnIO](https://github.com/namazso/PawnIO) by namazso is the driver, and its [modules](https://github.com/namazso/PawnIO.Modules) are by namazso, Steve-Tech and Adam Honse.
- [DiskInfoToolkit](https://github.com/Blacktempel/DiskInfoToolkit), [RAMSPDToolkit](https://github.com/Blacktempel/RAMSPDToolkit) and [BlackSharp](https://github.com/Blacktempel/BlackSharp) by Florian K. read the disks and the memory, with code from [CrystalDiskInfo](https://github.com/hiyohiyo/CrystalDiskInfo) by hiyohiyo.
- [HidSharp](https://www.nuget.org/packages/HidSharp/2.6.4) by James F. Bellinger talks to what is connected by USB.
- The names of parts come from the [PCI ID list](https://pci-ids.ucw.cz/) of Martin Mares and Albert Pool and the [USB ID list](http://www.linux-usb.org/usb-ids.html) of Stephen J. Gowdy, and from their volunteers.
- [Core Temp](https://www.alcpu.com/CoreTemp/) by ALCPU lets other programs read what it measured.
- [Python](https://www.python.org/) and [.NET](https://github.com/dotnet/dotnet) run it, [Inno Setup](https://jrsoftware.org/inno-setup) by Jordan Russell and Martijn Laan installs it, and the models were built in [Blender](https://www.blender.org/).

Every part, its version and its licence are in [THIRD_PARTY](THIRD_PARTY.md). The names of products belong to their owners, and none of them is connected with ThisIsWarm.

ThisIsWarm itself is [MIT](LICENSE): use it, change it, share it. It comes without a warranty. A sensor can be wrong, and what protects a PC from heat is the PC itself, not this program.
