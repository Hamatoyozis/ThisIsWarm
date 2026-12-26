# What it knows about you

[Using the program](use.md) · [Security](../SECURITY.md)

**In short:** it knows how warm your PC is and which programs run on it. It keeps that on your PC and sends nothing out by itself.

## What leaves the PC

Nothing by itself, unless you connect something or ask it to open a link. There is no account, no telemetry, no crash report, no check for updates, and no lookup of revoked signatures.
The page and the MCP server answer only to `127.0.0.1`, which is the PC itself, and refuse a request that another web site sends through your browser.

`127.0.0.1` belongs to the whole PC, and not to one account. While another person is signed in to the same PC, their programs can open this page too, and see and do almost everything that you can. On a PC that you share with somebody you do not trust, close ThisIsWarm before you switch accounts. [More about it](../SECURITY.md#what-to-expect-of-this-program).

Three things reach outside, and only when you choose them: a link that you click, the button that installs the PawnIO driver, and an AI agent or another tool that you connect yourself, which sees what the page shows and may send it wherever that tool runs.

## What is kept

| What | How long |
|---|---|
| The main readings second by second, and every temperature every 5 seconds | 3 days |
| Every sensor, minute by minute | 90 days |
| Which programs ran and how much they used, hour by hour, with the name and the path of each program | 30 days since it last ran. The name goes when the monitor starts again |
| The hottest moments, and what ran then | 90 days |
| Who made each program file, and whether its signature is good | 30 days since it was last checked |
| Heat alerts, and what ran when each one began | A year |
| How many bytes the PC received and sent in a day | A year |
| Findings, including error texts from the Windows log | Until you delete the history |
| What starts together with Windows, and what stopped doing so | Until you delete the history |
| Your measurements, the names that you gave them, and what ran in the hottest moment of each | Until you delete the history |
| The logs of the program itself: when it started, and what failed | The last few megabytes |

The numbers can be changed in `config.json`: `keep_raw_days`, `keep_minute_days`, `keep_program_days` and `keep_alert_days`.

It does **not** read: what you type, what is on the screen, file contents, titles of windows, browser history, or which sites you visit. For data use it knows how much every program received and sent, as Windows counts it, and not where to.

## Where

| Copy | Folder |
|---|---|
| Installed | `%LOCALAPPDATA%\ThisIsWarm` |
| ZIP, or from the source | `data`, beside the program |

The log of the sensor reader is in `logs`, inside the folder of an installed program: a program that runs as administrator does not write into a folder that others can change. For the same reason it keeps no log in a copy from the source.

To delete everything, close the program with **Close and stop the monitor**, and delete the folder. The uninstaller asks whether to delete it, and keeps it unless you say yes.

## When you share something

- **A hardware report** holds the models of your parts and what the sensors answer. No serial numbers, no names, no programs. The sensors of your own are left out too, because you chose their names. Look at it before you send it.
- **A picture of the page** may show the names of your programs.
- **The folder with the history** has the paths of your programs, and a path often has your name in it. Do not share it.
