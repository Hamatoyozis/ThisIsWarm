# Security

## Reporting a problem

Please do not open a public issue for a security problem. Open the **Security** tab of this repository and press **Report a vulnerability**: only the maintainers see it.
Say what you found, how to repeat it, and which version you used. This is a free project, so there is no bounty and no guaranteed response time, but security reports come first.

Only the newest version gets fixes.

## What to expect of this program

| Part | Rights | What limits it |
|---|---|---|
| The sensor reader, `ThisIsWarm-sensors.exe` | Administrator, after Windows asks you | It reads, and changes no setting of the PC. To get a value it sometimes has to tell a chip which one it wants, as every program of this kind does. The one thing it can be asked is to stop, and it closes by itself a minute after the monitor stops. It loads DLLs only from its own folder and from Windows |
| The monitor and the widgets | A regular user | |
| The page and the MCP server | A regular user | They listen only on `127.0.0.1` and refuse every request that a web site sends through your browser. A change from the page also needs a header that no other site can add |
| Closing a program | A regular user | A question on the screen. Only a click of the mouse says yes: the keyboard, messages between windows and the Windows automation interface do not. A program that moves the mouse itself is not told apart from you, because remote control and tools for people who cannot hold a mouse work that way too. System programs are never offered |

Any program that already runs under your account can read this program's page and history. The same is true of all your files, and ThisIsWarm cannot protect you from a program that you already run.

Connecting an external AI agent or another client to the MCP server or the local API is your choice and your responsibility. That client can read everything the page shows, including the names and paths of running programs and texts from the Windows log; if it uses an outside service, what it reads is sent to that service under its own terms, and untrusted text in program names or log entries could influence what an agent tries to do on your PC.

`127.0.0.1` belongs to the whole PC, and not to one account. When another person is signed in to the same PC at the same time, their programs can open this page too: they see everything that it shows, and they can do everything that it does, except close a program, which needs your click. A program that takes the port before the monitor starts can also show you a page of its own. On a PC that you share with somebody you do not trust, close ThisIsWarm before you switch accounts.

### When you run it from the source

The reader runs as administrator. If other programs can write to its folder, one of them could replace the reader and wait for your next approval.
The installer puts it in `Program Files`, where only administrators can write. From the source, keep the folder somewhere other programs cannot write to, or refuse the administrator question and run without the reader.
In a folder that others can change, the reader keeps no log, and it does not start itself again after the driver was installed: an administrator does not write or start anything where another program can lay a trap.

### What no program of this kind can prevent

The .NET Framework, which is a part of Windows, looks at the environment variables of your user before a program starts. With one of them, `COR_PROFILER`, a program that already runs under your user can load its code into every .NET Framework program that you start, also into one that you approve as administrator, and the reader is one of them. If you do not trust everything that runs under your user, refuse the administrator question.

### The driver

The processor's and the board's sensors need [PawnIO](https://pawnio.eu/), a signed driver of another project. ThisIsWarm does not contain it and never installs it by itself. It does not use the WinRing0 driver.

### What is not here

The files of a release are not signed by a publisher that Windows knows. GitHub builds them from the source of the tag, in [release.yml](.github/workflows/release.yml), and leaves a signed note about that. Compare a file with `SHA256SUMS.txt`, ask `gh attestation verify FILE -R Hamatoyozis/ThisIsWarm`, or build it yourself.

The source code of PawnIO.Modules, a part of the reader, is beside the installer because its licence asks for that. It is not needed to run anything.

The job that builds a release may only read the repository. The job that makes the draft runs no code of the project, and a person publishes the draft.

### No warranty

ThisIsWarm is free and comes as it is, without a warranty. The [licence](LICENSE) says it in full. A sensor can be wrong, and so can a program that reads it.
What protects a PC from heat is the PC itself: it slows down, and in the end it turns off. ThisIsWarm only shows and tells, so do not let it be the only thing that guards a PC, or anything that matters.
