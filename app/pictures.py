"""Finishes the pictures that Blender made for the desktop program.

  py app/pictures.py                 every model that has layers in model/work/
  py app/pictures.py laptop          one model
  py app/pictures.py --icon          the program's icon, app/icon.ico

Needs Pillow (py -m pip install pillow). Only whoever makes a model needs it; tools/make_model.py
runs it by itself. The layers go into the folder of the model, next to its board.bin: widget.json
and widget-base.png, widget-gpu.png and so on. They keep their natural colours: the program gives
them the colours of the chosen theme when it opens them.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
WIDTH = 1080  # three times the size of the widget, sharp also on a 200% screen in the large size


def layers(name: str) -> None:
    from PIL import Image

    work = ROOT / "model" / "work" / name
    raw = json.loads((work / "raw.json").read_text())
    to = next(
        (
            f
            for f in (ROOT / "data" / "models" / name, ROOT / "web" / "models" / name)
            if (f / "board.bin").is_file()
        ),
        None,
    )
    if not to:
        raise SystemExit(f"{name}: bake the model first, so that there is a folder with board.bin")
    images = {n: Image.open(work / f"{n}.png").convert("RGBA") for n in raw["layers"]}
    boxes = {
        n: i.getchannel("A").point(lambda a: 255 if a > 6 else 0).getbbox()
        for n, i in images.items()
    }
    x0, y0, x1 = (
        min(b[0] for b in boxes.values()),
        min(b[1] for b in boxes.values()),
        max(b[2] for b in boxes.values()),
    )
    k = min(1.0, WIDTH / (x1 - x0))
    size, out = 0, {}
    for n, image in images.items():
        b = boxes[n]
        part = image.crop(b)
        part = part.resize(
            (max(1, round(part.width * k)), max(1, round(part.height * k))), Image.LANCZOS
        )
        file = to / f"widget-{n}.png"
        part.quantize(
            256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.FLOYDSTEINBERG
        ).save(file, optimize=True)
        size += file.stat().st_size
        out[n] = [
            round(v, 1)
            for v in ((b[0] - x0) * k, (b[1] - y0) * k, (b[2] - b[0]) * k, (b[3] - b[1]) * k)
        ]
    m = raw[
        "board"
    ]  # from a share of the board to a point of the picture: here also moved and scaled
    m = (
        [round((m[i] - x0 * m[6 + i]) * k, 6) for i in range(3)]
        + [round((m[3 + i] - y0 * m[6 + i]) * k, 6) for i in range(3)]
        + m[6:]
    )
    at = {n: [round((x - x0) * k, 1), round((y - y0) * k, 1)] for n, (x, y) in raw["at"].items()}
    (to / "widget.json").write_text(
        json.dumps({"layers": out, "board": m, "at": at}, indent=1) + "\n", newline="\n"
    )
    print(f"{to.relative_to(ROOT)}: {len(out)} layers, {size // 1024} KB")


def icon() -> None:
    from PIL import Image, ImageDraw, ImageFilter

    rgb = lambda h: tuple(int(h[i : i + 2], 16) for i in (1, 3, 5))  # noqa: E731
    n = 512
    out, shape, spot = (
        Image.new("RGBA", (n, n), (0, 0, 0, 0)),
        Image.new("L", (n, n), 0),
        Image.new("RGB", (n, n), rgb("#1e1470")),
    )
    ImageDraw.Draw(shape).rounded_rectangle((8, 8, n - 8, n - 8), 120, fill=255)
    draw = ImageDraw.Draw(spot)
    for r, c in [
        (236, "#33197a"),
        (206, "#5f219f"),
        (174, "#a6249a"),
        (140, "#dd2f6e"),
        (106, "#ff6b35"),
        (72, "#ffb52e"),
        (38, "#fff3b0"),
    ]:
        draw.ellipse((276 - r, 268 - r, 276 + r, 268 + r), fill=rgb(c))
    out.paste(spot.filter(ImageFilter.GaussianBlur(5)), mask=shape)
    out.save(HERE / "icon.ico", sizes=[(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)])


if __name__ == "__main__":
    if sys.argv[1:] == ["--icon"]:
        icon()
    else:
        for folder in sys.argv[1:] or sorted(
            p.parent.name for p in (ROOT / "model" / "work").glob("*/raw.json")
        ):
            layers(folder)
