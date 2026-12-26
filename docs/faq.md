# Questions and answers

[Using the program](use.md) · [Privacy](privacy.md) · [With an agent](mcp.md)

## Is my PC too warm?

Look at the limit and not at the number. Under the big number the page says how many degrees are left to the processor's own limit, when the processor tells what that limit is.

- A desktop processor that works hard at 70° to 85° is common. At its limit it slows itself down, and near it for hours is a reason to look at the cooling.
- Laptops run warmer than desktops, by design.
- The number alone says little. "Ten degrees more at the same power" says a lot, and that is what **What changed** is for. It compares the period on the page with the 14 days before it. A cooler that fills with dust over months changes too slowly for that: keep a [measurement](use.md#did-a-change-help) from the day it was clean, and compare with it.

This is general knowledge and not a diagnosis. The limit of your exact processor is on its maker's site.

## Why does it ask for administrator rights?

Only one small part does: the sensor reader, because reading the sensors of the processor and of the motherboard takes those rights. You can refuse. Then you lose the processor's temperature, power and clock, the board's temperatures, fans and voltages, and every reading of AMD and Intel graphics. The rest stays.

## What is PawnIO, and do I have to install it?

A free, signed driver, made by somebody else, that lets programs read these sensors. Older monitoring programs used a driver called WinRing0, which has a known security hole. ThisIsWarm does not use it.

You do not have to. ThisIsWarm says when the driver is missing, explains it, and offers a button. Nothing is installed until you press it and approve.

## Windows says that the publisher is unknown

True. The program is not signed: a signature that Windows knows costs money every year, and this project has no budget. Two things you can do instead of trusting us: compare the file with the SHA-256 on the releases page, or [build it from the source](../README.md#quick-start), which takes one command. GitHub builds the files of a release from that source, and not somebody's PC, and everybody can read how it went in the **Actions** tab.

## Does it slow the PC down?

Measured on one desktop PC, before the first release: together, the monitor and the widgets averaged about half a percent of the processor over two hours, and about 130 MB of memory. In the first minute it uses more, because it checks who made every running program.

It appears in its own list of programs. It has nothing to hide.

## Why is there a dash instead of a number?

Because the sensor did not answer. The program does not fill in a guess, and not a zero either: a fan at "0" stands still, and a fan at "–" was not heard from. [What usually helps](use.md#when-something-is-missing).

## It shows a different temperature from my other program

Usually both are right, and they look at different sensors or at different moments. "The CPU" may be the hottest core, the average of the cores, or the whole chip. A click on a sensor here shows where it sits and what the chip itself calls it. If the same sensor still gives another number, that is a bug, and [we want to know](../../../issues).

## Can it control my fans?

No, and that is a decision. The part that runs as administrator only reads, and has no code that sets a speed or a voltage. A program that does not try to set anything has much less to break.

## Why does the 3D model not look like my PC?

It is a general one that fits every PC, unless your motherboard has its own. [You can make your own](models.md), and then everybody with the same board gets it.

## Does it need the internet?

Not to run. [What it keeps, and where](privacy.md).

## Can I watch my PC from my phone?

Not out of the box today. The page answers only inside the PC, because opening it straight to the network would show anybody in the house which programs you run. A mobile view or an app that shares only the heat readings, or connects safely, is [wide open for anyone who wants to build it](../ROADMAP.md#mobile-and-iot).

## Are the jokes necessary?

No. `"mood": false` in `config.json` turns them off, and the numbers stay. We will not be hurt. The PC might.

## Mac? Linux? Android?

Not yet. We only got as far as Windows, and we'd rather say so than pretend.

The pieces are there for whoever wants to go on, also to home servers, NAS boxes, single-board computers and IoT devices. The page, the history and the colours don't care which system they run on. The sensor reader, the widgets and the list of programs are built on parts of Windows, so they need a version of their own. A good place to start is `thisiswarm/hardware.py`: it holds what the rest of the program expects to get from a PC. A phone needs a mobile view or an app that shows the readings, and [a careful way to get them out of the PC](#can-i-watch-my-pc-from-my-phone).

Everyone is welcome to build whatever part they want ([more directions](../ROADMAP.md)). Trying it? Open an [issue](../../../issues) and say hello, so that two people don't build the same half.

## Does it cost anything?

No. It is free, with the [MIT licence](../LICENSE): no paid version, no advertisements, no account. Take it, change it, give it another name.
