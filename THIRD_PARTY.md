# Third-party software

ThisIsWarm stands on the work of other people. This page names all of it: who made it, under which licence, and what it does here.

The repository holds none of these programs. It holds their licence texts, in [licences](licences), and the copyright notices are in [licences/NOTICES.txt](licences/NOTICES.txt).
Both built copies, the installer and the ZIP, hold this page and the same folder. Every library is the file that its makers published, unchanged and checked by SHA-256.

## In the installer: what reads the sensors

`tools/get_libraries.py` fetches these from the official [release of LibreHardwareMonitor 0.9.6](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases/tag/v0.9.6). The ZIP has no sensor reader, and so none of them.

| Name | By | Version | Licence | Why it is here |
|---|---|---|---|---|
| [LibreHardwareMonitorLib](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) | LibreHardwareMonitor and contributors, and Michael Möller and contributors (Open Hardware Monitor) | 0.9.6 | MPL-2.0 | Knows how to read hundreds of kinds of sensors |
| [DiskInfoToolkit](https://github.com/Blacktempel/DiskInfoToolkit) | Florian K. (Blacktempel) | 1.1.2 | MPL-2.0 | The disks |
| [RAMSPDToolkit-NDD](https://github.com/Blacktempel/RAMSPDToolkit) | Florian K. (Blacktempel) | 1.4.2 | MPL-2.0 | The memory modules |
| [BlackSharp.Core](https://github.com/Blacktempel/BlackSharp) | Florian K. (Blacktempel) | 1.0.7 | MPL-2.0 | The two above need it |
| [HidSharp](https://www.nuget.org/packages/HidSharp/2.6.4) | James F. Bellinger | 2.6.4 | Apache-2.0 | Coolers and power supplies that are connected by USB |
| `Microsoft.Bcl.AsyncInterfaces`, `System.CodeDom`, `System.Collections.Immutable`, `System.Formats.Nrbf`, `System.IO.Pipelines`, `System.Reflection.Metadata`, `System.Resources.Extensions`, `System.Text.Encodings.Web`, `System.Text.Json`, `System.Threading.AccessControl`, from [.NET](https://github.com/dotnet/dotnet) | Microsoft, .NET Foundation and contributors | 10.0.3 | MIT | Come with the libraries above |
| `System.Memory`, `System.Threading.Tasks.Extensions`, from [.NET](https://github.com/dotnet/maintenance-packages) | The same | 4.6.3 | MIT | The same |
| `System.Buffers`, `System.Numerics.Vectors`, from [.NET](https://github.com/dotnet/maintenance-packages) | The same | 4.6.1 | MIT | The same |
| `System.Runtime.CompilerServices.Unsafe`, from [.NET](https://github.com/dotnet/maintenance-packages) | The same | 6.1.2 | MIT | The same |
| `Microsoft.Bcl.HashCode`, from [.NET](https://github.com/dotnet/maintenance-packages) | The same | 6.0.0 | MIT | The same |
| `System.Security.AccessControl`, from [.NET](https://github.com/dotnet/runtime) | The same | 6.0.0 | MIT | The same |
| `System.Security.Principal.Windows`, from [.NET](https://github.com/dotnet/runtime) | The same | 5.0.0 | MIT | The same |

Some of these hold the work of others:

| Name | By | Version | Licence | Where it is |
|---|---|---|---|---|
| [PawnIO.Modules](https://github.com/namazso/PawnIO.Modules/tree/0.2.2) | namazso, Steve-Tech and Adam Honse | 0.2.2 | LGPL-2.1 or later | In LibreHardwareMonitorLib. The small programs that the PawnIO driver runs |
| [CrystalDiskInfo](https://github.com/hiyohiyo/CrystalDiskInfo) | hiyohiyo | Code that was ported to C# | MIT | In DiskInfoToolkit |
| [pci.ids](https://pci-ids.ucw.cz/) | Martin Mares, Albert Pool and volunteers | 2025.11.16 | BSD-3-Clause, or GPL-2.0 or later | In DiskInfoToolkit. The names of parts |
| [usb.ids](http://www.linux-usb.org/usb-ids.html) | Stephen J. Gowdy and volunteers | 2025.09.15 | BSD-3-Clause, or GPL-2.0 or later | In DiskInfoToolkit. The names of USB devices |

### Their source code

- **MPL-2.0**: the source code of exactly these versions is at [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/tree/3d331e3370efb858411f19511373eff65a218701), [DiskInfoToolkit](https://github.com/Blacktempel/DiskInfoToolkit/tree/25319eae5781e75bcf141e844ceab2afe94d40ea), [RAMSPDToolkit](https://github.com/Blacktempel/RAMSPDToolkit/tree/3b47b960e0830fef344624ad5e389675d5f0a1ce) and [BlackSharp](https://github.com/Blacktempel/BlackSharp/tree/c70b735c6cec123ee8a046ac4a0bc6c606f52cf0).
- **LGPL-2.1**: the source code of PawnIO.Modules is the file `PawnIO.Modules-0.2.2-source.zip`, beside the installer on the page of every release. [NOTICES.txt](licences/NOTICES.txt) says how to put in your own.
  A note in LibreHardwareMonitor still says 0.1.6. All twelve modules in its library were compared with the releases of PawnIO.Modules, and they are the files of 0.2.2.

## In the installer and in the ZIP: Python

| Name | By | Version | Licence | Why it is here |
|---|---|---|---|---|
| [Python](https://www.python.org/downloads/release/python-31411/), the official package for embedding | Python Software Foundation | 3.14.11 | [PSF-2.0](https://docs.python.org/3.14/license.html) | Runs the monitor, so that nobody has to install Python |

What is inside that package:

| Name | By | Version | Licence |
|---|---|---|---|
| [OpenSSL](https://www.openssl.org/) | The OpenSSL Project | 3.5.10 | Apache-2.0 |
| [SQLite](https://www.sqlite.org/copyright.html) | D. Richard Hipp and contributors | 3.50.4 | Public domain |
| [libffi](https://github.com/libffi/libffi) | Anthony Green, Red Hat and others | 3.4.4 | MIT |
| [bzip2](https://sourceware.org/bzip2/) | Julian Seward | 1.0.8 | bzip2 licence |
| [XZ Utils](https://tukaani.org/xz/) (liblzma) | Lasse Collin and contributors | 5.2.5 | Public domain |
| [Zstandard](https://github.com/meta/zstd) | Meta Platforms and contributors | 1.6.0 | BSD-3-Clause |
| [zlib-ng](https://github.com/zlib-ng/zlib-ng) | Jean-loup Gailly, Mark Adler and contributors | 2.2.5 | Zlib |
| [Expat](https://libexpat.github.io/) | Thai Open Source Software Center, Clark Cooper and contributors | 2.11.0 | MIT |
| [mpdecimal](https://www.bytereef.org/mpdecimal/) | Stefan Krah | 4.0.0 | BSD-2-Clause |
| [LibTomMath](https://github.com/libtom/libtommath) | LibTom | As in the package | Public domain (Unlicense) |
| [HACL*](https://github.com/hacl-star/hacl-star) | INRIA, CMU, Microsoft and contributors | As in Python | MIT |
| Visual C++ runtime | Microsoft | 14.51 | Microsoft's own terms, quoted in `python\LICENSE.txt` |

Their texts are in `python\LICENSE.txt` of a built copy, in [Python-third-party-notices.txt](licences/Python-third-party-notices.txt) and in [NOTICES.txt](licences/NOTICES.txt).
From the source, the Python that is installed on the PC runs the monitor. No extra packages are used.

## The installer itself

| Name | By | Version | Licence | Why it is here |
|---|---|---|---|---|
| [Inno Setup](https://jrsoftware.org/inno-setup) | Jordan Russell and Martijn Laan | 7.1.1 | [Inno Setup License](https://jrsoftware.org/files/is/license.txt) | Makes the installer. Its own program is in the setup file and is the uninstaller |

The makers of Inno Setup ask whoever uses it commercially to [buy a licence](https://jrsoftware.org/inno-setup/purchase). If you sell a version of your own, that is for you.

## Not in any copy: what ThisIsWarm talks to

| Name | By | Terms | How it is used |
|---|---|---|---|
| [PawnIO](https://github.com/namazso/PawnIO), a signed driver | namazso | The ready driver: its maker's own terms, which [allow passing on the installer](https://github.com/namazso/PawnIO.Modules/wiki/Using-PawnIO-Modules). The source: GPL-2.0 or later, with an exception for independent programs that talk to it only through its device interface | The sensors of the CPU and of the motherboard can only be read through a driver. ThisIsWarm has a button that opens `winget install namazso.PawnIO`, and never installs it by itself: its maker too asks to send people to [pawnio.eu](https://pawnio.eu/). LibreHardwareMonitorLib talks to it through its device interface |
| [Core Temp](https://www.alcpu.com/CoreTemp/) | ALCPU | Its own. A business needs a [paid licence](https://www.alcpu.com/CoreTemp/commercial.html) | When it is open and the sensor reader is not, the CPU is read from the [shared memory](https://www.alcpu.com/CoreTemp/developers.html) that it offers to other programs. No code of Core Temp is used |
| [NVML](https://developer.nvidia.com/management-library-nvml) | NVIDIA | [NVIDIA's own](https://www.nvidia.com/en-us/drivers/geforce-license/) | `nvml.dll`, which the graphics driver installed on the PC, is asked about the graphics cards. No file of NVIDIA is copied or passed on |
| Windows, .NET Framework and PowerShell | Microsoft | Those of Windows | Programs, memory, disks, the log of Windows, the desktop. The fonts Segoe UI and Bahnschrift are used from Windows, and no font file is passed on |
| [Model Context Protocol](https://github.com/modelcontextprotocol/modelcontextprotocol) | The MCP project | Apache-2.0, and MIT for older parts | The way agents ask. ThisIsWarm has its own code for it |

## Only for making it

None of these is in a copy of ThisIsWarm. Whoever uses the program does not need them.

| Name | By | Licence | For |
|---|---|---|---|
| [Blender](https://www.blender.org/) | Blender Foundation and contributors | [GPL-3.0 or later](https://www.blender.org/about/license/) | The 3D models. What is made with it belongs to whoever made it |
| [Pillow](https://github.com/python-pillow/Pillow) | Jeffrey A. Clark, Secret Labs, Fredrik Lundh and contributors | MIT-CMU | The pictures of the widgets, and the icon |
| [FFmpeg](https://ffmpeg.org/legal.html) | The FFmpeg developers | LGPL-2.1 or later, or GPL | The moving picture of the guides |
| [Node.js](https://github.com/nodejs/node) | Node.js contributors | MIT | Drives the browser that makes the pictures |
| Microsoft Edge or Google Chrome | Microsoft, Google | Their own | Shows the page while the pictures are made |
| [Black](https://github.com/psf/black), [isort](https://github.com/PyCQA/isort), [Prettier](https://github.com/prettier/prettier) | Łukasz Langa, Timothy Crosley, James Long, and contributors | MIT | The look of the code |
| [checkout](https://github.com/actions/checkout), [setup-python](https://github.com/actions/setup-python), [upload-artifact](https://github.com/actions/upload-artifact), [download-artifact](https://github.com/actions/download-artifact), [attest](https://github.com/actions/attest), [upload-pages-artifact](https://github.com/actions/upload-pages-artifact), [deploy-pages](https://github.com/actions/deploy-pages) | GitHub and contributors | MIT | Build and check on GitHub. The exact versions are in `.github/workflows` |
| [Shields.io](https://github.com/badges/shields) | The Shields.io contributors | Apache-2.0 | The badges at the top of the readme |

The scripts in `model/` use Blender's Python interface. The Blender project asks for a licence [that agrees with the GPL](https://www.blender.org/about/license/) in one place, and for [the GPL itself](https://www.blender.org/support/faq/) in another. So these scripts, and only they, have two licences, and you choose one: [MIT](LICENSE), or the [GPL, version 3](model/GPL-3.0.txt) or later. They are in the source and not in the installer or the ZIP. The finished models have the MIT licence, like everything else here.

## Pictures made with AI

The scenes in `docs/pictures/hero.jpg`, `docs/pictures/share.jpg` and `installer/side.bmp` were generated with Nano Banana 3, Google's model for pictures, in [Google Flow](https://support.google.com/flow/answer/16353333). They began with our own drawing of the chip, and the words were added afterwards. The logo and the icons are drawn by code, and no part of them comes from that model.

## Names of other companies

Windows, PowerShell, Edge and .NET, Intel, Core, Iris, Arc and Xeon, AMD, Ryzen, Threadripper, EPYC and Radeon, NVIDIA, GeForce and RTX, ASUS and TUF Gaming, Gigabyte and AORUS, MSI and Afterburner, Lenovo, Samsung, WD, Crucial, Kingston, ITE, Nuvoton, Chrome, Blender, Claude, Core Temp, HWiNFO, PawnIO and every other name of a product or a company in this project belong to their owners.
They are here only to say which parts and programs ThisIsWarm knows. ThisIsWarm is not connected with any of them, and none of them has approved it.

The PCs of the demonstration, of the pictures and of the tests are made up. Some have the names of real parts, and their readings say nothing about how warm a real one gets.

## Something is missing or wrong

If your work is here and the credit, the licence or the link is not right, please open an [issue](../../issues). It will be corrected.
