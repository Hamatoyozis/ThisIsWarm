# Changing the colours

[Using the program](use.md) · [Improve the program](improve.md) · [3D models](models.md)

A colour theme changes everything together: the page, the 3D model, the charts and the desktop widgets.

## Choose a theme

Press **How it looks** at the top of the page, and then a theme. The control centre of the widgets offers the same list. Five themes come with the program:

| Theme | What it looks like |
|---|---|
| Thermal camera | Deep violet, with the colours of a thermal camera. The first one that is shown |
| Forge | Dark, with glowing metal |
| Deep sea | Dark blue and green |
| Daylight | Light, for a bright room |
| High contrast | The strongest difference between text and background |

## Make your own

1. Choose the theme that is closest to what you want.
2. Open **Make your own colours** and change any colour. The page shows it at once, and nothing is kept yet.
3. When a text would be hard to read, the page says which two colours are too close.
4. Give the theme a name and press **Save the theme**.

Your theme is saved in `data/themes/`, or in `%LOCALAPPDATA%\ThisIsWarm\themes` when the program is installed. An update of the program never touches it.

## Send it to somebody, or get one

**Save as a file** makes one small file. On the other PC press **Add a theme from a file**. A theme holds only colours and a name, so it cannot run anything, and a file with a mistake is refused with the reason.

## The file itself

You can also write the file by hand, and save it as `data/themes/my-night.json`. The program reads it again after every save.

```json
{
  "name": {"en": "Night"},
  "by": "your name, if you like",
  "colors": {
    "bg": "#150f3d", "glow": "#33288f", "card": "#1e1752", "tube": "#2b2269", "line": "#352c7b", "axis": "#6a5fba",
    "ink": "#f3f0ff", "soft": "#b9b1e6", "accent": "#cdf1ff",
    "cpu": "#3aa3e6", "gpu": "#ea7a30", "ram": "#a07cf0", "bad": "#ff7d5c", "warn": "#ffc456"
  },
  "heat": [[25, "#33197a"], [50, "#a6249a"], [74, "#ff6b35"], [100, "#fff3b0"]],
  "change": [[-10, "#6fdcff"], [0, "#342c66"], [10, "#ff8450"]],
  "lines": ["#3aa3e6", "#ea7a30", "#a07cf0", "#12ac2e", "#ec5a98", "#b9980f"]
}
```

| Part | What it colours |
|---|---|
| `bg`, `glow` | The background, and the light behind the 3D model |
| `card`, `tube` | Panels and widgets, and empty gauges |
| `line`, `axis` | Thin lines, and borders and axes |
| `ink`, `soft` | Text, and secondary text |
| `accent` | Buttons, links and the load ring |
| `cpu`, `gpu`, `ram` | The CPU, the graphics card and the memory in charts |
| `bad`, `warn` | A serious finding, and a warning |
| `heat` | The colour of every temperature: 2 to 12 steps of degrees and a colour |
| `change` | The colour of a change: below zero is cooler, above zero is warmer |
| `lines` | Exactly six colours, for the lines of a chart |

## Good colours

- Text needs a contrast of at least 7 against its background, and secondary text 4.5. The program checks this and says what is too close.
- Let `heat` go from dark to light, or from light to dark, all the way. Then a person who cannot tell red from green still sees what is warmer.
- Keep the first three colours of `lines` far from each other: they are used the most.
- Look at the theme on a warm PC: `py tools/show_machine.py desktop --wave` lets the readings go up and down.

## Share it with everyone

Put the file in `themes/` and open a pull request. The tests check that every text can be read.
