# Your own PC in 3D, with Blender

[Using the program](use.md) · [Improve the program](improve.md) · [Colours](colours.md)

The program comes with three models: a general desktop, a general laptop, and the TOASTER-1, a board that does not exist and shows what a model of one certain board can do. This guide shows how to make one that looks like your PC.

There are two ways. Both end with the same command, and both use only [Blender](https://www.blender.org/), which is free.

| | By hand, in Blender's window | With a script |
|---|---|---|
| Good for | Changing a model that exists, a photo of your board, parts from a 3D file | Exact sizes, many repeated parts, a model for everybody |
| You need to know | How to move and add objects | A little Python |
| Start from | `py tools/make_model.py model/desktop.py --blend my-pc` | A copy of `model/example.py` |

## Before you start

1. Install [Blender](https://www.blender.org/download/). The models were made with version 5.2, and older versions were not tried.
2. Open a terminal in the program's folder: in File Explorer, type `powershell` in the address bar and press Enter.
3. Check that it works:

```powershell
py tools/make_model.py model/example.py
```

After about half a minute it says where the picture is: `model/work/example.png`.

If Blender is not in Program Files, set the variable `BLENDER` to the full path of `blender.exe`. A graphics card makes this much faster, and without one it works on the CPU.

## Way 1: by hand, in Blender's window

### Make a copy and open it

Start from the model that is closest to your PC, `desktop.py` or `laptop.py`, and give your model a name of lowercase letters, digits and hyphens:

```powershell
py tools/make_model.py model/desktop.py --blend my-pc
```

Then open `data/models/my-pc/my-pc.blend` in Blender. Your files in `data/` are never touched by an update of the program.

The Blender scripts come with the source and not with the installer. To use a finished model in an installed copy, copy its folder `data/models/my-pc` to `%LOCALAPPDATA%\ThisIsWarm\models`.

### What is inside

The list at the top right, the Outliner, shows the whole model. The names matter, because the program goes by them.

| Name | What it is |
|---|---|
| The object `board` | The printed board itself. Everything is measured from it |
| The collection `base` | Everything that is always drawn: connectors, memory, heat sinks |
| The collection `cpu` | The chip that takes the colour of the CPU's heat |
| `gpu`, `gpu2` | The first and the second graphics card |
| `m2`, `m2b`, `sata`, `satab` | The first and the second disk of each kind |
| The collection `places` | Empty spheres that say where every sensor stands |
| `camera` | Where the picture of the desktop widget is taken from |

A part in one of the collections `gpu` to `satab` is drawn only on a PC that has it. So one model fits a PC with a card and a PC without one.

### Change it

These few actions are enough for most boards:

| To do this | Press |
|---|---|
| Turn, move and zoom the view | Middle mouse button, Shift and middle button, wheel |
| Look from above | 7 on the number pad |
| Choose, move, make larger, turn | Click, G, S, R |
| Only along one direction | X, Y or Z after G, S or R |
| Copy, delete, undo | Shift+D, X, Ctrl+Z |
| Add a box or a cylinder | Shift+A, then Mesh |
| Edit the points of an object | Tab, and Tab again to leave |

- **Sizes are in centimetres.** For an exact size, press N and write it under Dimensions. An ATX board is 24.4 wide and 30.5 long, Micro-ATX is 24.4 by 24.4, and Mini-ITX is 17 by 17.
- **Put a new object in the right collection**: choose it, press M, and pick the collection.
- **Colours**: in the Material tab, change Base Color. A lower Roughness makes it shine. A picture on a material is not used, except on `board`.

### Put a photo of your board on it

This one change does the most.

1. Photograph the board straight from above, in even light. Use your own photograph: a maker's picture belongs to the maker.
2. Straighten it and cut it at the edges of the board, with the connectors for the back of the PC on the left.
3. In Blender choose `board`. In the Material tab, press the folder beside the picture's name and choose your photo.
4. Under Dimensions, write the real width and length of the board.
5. Delete the objects of `base` that your board does not have, and move the others to where they are in the photo.

### Use a 3D file that you found

File, then Import, reads glTF, OBJ, STL and FBX. Check its licence before you share a model that holds it. Scale it to its real size, press Ctrl+A and choose All Transforms, and move it to the right collection.

A file from an engineering program may have millions of faces. Add a Decimate modifier and lower the ratio until the model has fewer than 200,000. The models of the program have about 50,000.

### Say where the sensors stand

Move the spheres in `places`. The size of a sphere is how far its glow goes. It counts for the names in this table, except `pkg` and `igpu`.

| Name | The sensor |
|---|---|
| `pkg` | The CPU. **It must be there** |
| `cpu_board` | The CPU as the board measures it |
| `igpu` | The graphics inside the CPU |
| `vrm` | The CPU's voltage regulators |
| `pch` | The chipset |
| `pcie` | Beside the slot of the graphics card |
| `gpu`, `gpu_mem`, `gpu_hot` | The chip, the memory and the hot spot of the first card. The same with `gpu2` |
| `m2`, `m2b`, `sata`, `satab` | The disks |
| `nvme1`, `nvme2` | More sensors inside the first M.2 disk |

A sensor with no sphere is still in the list and in the charts, and it only has no mark on the model. A sensor that your board's file adds, such as `sys1`, may have a sphere with that name.

### Look at it, then finish

Save in Blender, and then:

```powershell
py tools/make_model.py data/models/my-pc/my-pc.blend
py tools/make_model.py data/models/my-pc/my-pc.blend --all
```

The first line makes one picture to look at, `model/work/my-pc.png`. Repeat it as often as you like. The second one bakes the light and makes everything the page and the widget need. It takes a few minutes.

## Way 2: with a script

`model/example.py` is a whole model in about 50 lines. Copy it, and change it line by line:

```powershell
copy model\example.py model\my_board.py
py tools/make_model.py model/my_board.py
```

Everything is in centimetres. `x` goes right and `y` goes down from the top left corner of the board, and `z` goes up. The name of the model is the word in `done("example", art)`: change it too.

The building blocks are in `model/kit.py`:

| Block | What it draws |
|---|---|
| `box`, `cyl`, `plate`, `tube`, `label` | A box, a cylinder, any outline with thickness, a pipe or a cable, words |
| `chip`, `cap`, `choke`, `crumbs` | A packaged chip, a capacitor, a coil, the many tiny parts of every board |
| `heatsink`, `block`, `fins`, `fan` | Heat sinks and a fan with real blades |
| `slot`, `dimm`, `dimm_socket`, `header`, `power`, `hole` | Connectors, memory, a screw hole |
| `stick`, `disk`, `card` | An M.2 disk, a SATA disk, a graphics card with any number of fans |
| `Print` | What is printed on the board: lines, areas, text |

A block that can belong to a card or a disk takes `part`, the number of what it belongs to. The connectors and the small parts of the board are always drawn.

| Number | Part |
|---|---|
| 0 | Always drawn |
| 1, 3 | The first and the second graphics card |
| 2, 6 | The first and the second SATA disk |
| 4, 5 | The first and the second M.2 disk |
| 10 | The CPU as one piece. For single cores, 10 to 19 and `whole=False` in `done()` |

`ANCHORS` holds the places of the sensors, with the names from the table above. The cameras and the shadows are found from the shapes.

For the finished model:

```powershell
py tools/make_model.py model/my_board.py --all
```

## Show it

1. Open the page, go to **How it looks**, and choose your model under **3D model**. The widget changes with it.
2. To see it without your own readings, or with those of another kind of PC:

```powershell
py tools/show_machine.py desktop --wave
```

The choice can also be written in `config.json` (see [Settings](use.md#settings)): `"model": "my-pc"`.

## Share it

A model of a real board can help everyone who has that board.

1. Make a script, not a `.blend` file. A file of Blender keeps the paths of your folders inside, so the project does not take it.
2. Put the finished files into the program: `py tools/make_model.py model/my_board.py --all --into-program`
3. Name the model in the board's file, in `"model"`. Then everyone with that board gets it without choosing. The guide [Improve the program](improve.md) explains the board's file.
4. Use no logo, photo or 3D file of a maker.
5. Leave the first line of the script as it is in `model/example.py`. It says that the script has two licences, and whoever takes it chooses one: MIT, or the GPL that Blender itself has. The finished model has only the MIT licence.

## When it does not work

| What you see | What to do |
|---|---|
| "no object with the name board" | The object was renamed or deleted. Any flat plane with the name `board` will do |
| "this model reaches ... cm from its middle" | Something stands far away, or the file is not in centimetres. Press Home in Blender to see everything |
| A part is missing from the page | It is in a collection such as `gpu2`, and this PC has no such part. The picture from the first command shows everything |
| Holes in a part, seen only on the page | Its faces point inwards. In Edit Mode choose all with A, and press Shift+N |
| A part is black | It stands inside another part, so no light reaches it |
| The page did not change | Reload it with Ctrl+F5 |
