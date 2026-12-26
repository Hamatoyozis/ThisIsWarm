# Helping

Thank you. Really. The guide is [docs/improve.md](docs/improve.md).

## Without writing code

| You have | You can give |
|---|---|
| A PC, any PC | A hardware report, and a word about what is wrong on your page |
| A motherboard with its manual | The real names of "Temperature #1" to "#6" |
| Another language | One file in `lang/`. Half a translation already works |
| Taste | A colour theme. The page has an editor |
| Blender and patience | A 3D model of your board or laptop |
| A sense of humour | A line for the PC to say. One file, `thisiswarm/mood.py` |

## With code

To change the program for yourself, start with [Make it yours](docs/hack.md). To change it for everybody, stay here. Everyone is welcome to build whatever they want: support for more devices, mobile and IoT bridges, or an idea of your own ([what comes next](ROADMAP.md)).

Python with the standard library only, C# 5 that the compiler of Windows can build, and a page without a framework. That is a choice: anybody can change the program with what is already on the PC.

```powershell
py -3 -m unittest discover -s tests
```

GitHub runs the same tests for every pull request, and makes the ZIP and the installer to see that they still can be made.

Say in the pull request what you tried, on which PC, and what you did not try. "Not tried on a real Ryzen" is a fine sentence. A guess that looks like a fact is not.

AI agents are welcome here, and [AGENTS.md](AGENTS.md) is for them. Whoever sends the change is the one who understands it.

Send only your own work, or work whose licence lets you share it. In that case, say who made it and under which licence. It also gets a row in [THIRD_PARTY](THIRD_PARTY.md). No logos, and no pictures or drawings from the site or the manual of a company: a model is built by looking at the real thing.

By sending a change you agree that it is published with the [MIT licence](LICENSE). A script for Blender, in `model/`, is published with the [GPL](model/GPL-3.0.txt) too, and whoever takes it chooses one of the two. Please keep to [how we treat each other](CODE_OF_CONDUCT.md).
