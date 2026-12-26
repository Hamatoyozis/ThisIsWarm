# SPDX-License-Identifier: MIT OR GPL-3.0-or-later
"""The smallest model that is whole: a Mini-ITX board with one graphics card.

Copy this file, rename it, and change it line by line.

  py tools/make_model.py model/example.py
      a picture to look at, about half a minute
  py tools/make_model.py model/example.py --all
      into data/models/example/, and then the page offers it under How it looks

Everything is in centimetres. x goes right and y goes down from the top left corner of the board, z
goes up. The building blocks are in kit.py, and docs/models.md explains every step.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit  # noqa: E402
from kit import *  # noqa: E402,F403  every building block, so that a model reads like a list

# The size of the board: its width and its length. ATX is 24.4 x 30.5, Micro-ATX is 24.4 x 24.4
kit.W, kit.H = W, H = 17.0, 17.0
random.seed(1)

# The board itself, and the picture that is printed on it
box(0, W, 0, H, -0.16, -0.004, "#1b222b", 0.3, 0.02)
art = Print("#151b23")
art.bundle([(9.0, 6.0), (12.2, 6.0)], 14, 0.16, color="#26303c")
art.dust(260)
art.text("MY BOARD", 13.6, 16.3, 0.5)
for x, y in ((0.6, 0.6), (W - 0.6, 0.6), (0.6, H - 0.6), (W - 0.6, H - 0.6)):
    hole(x, y)

# The CPU: part 10 is the chip that takes the colour of its heat. The metal frame around it is part
# 0, which is always drawn
box(4.6, 9.4, 3.6, 8.4, 0, 0.4, STEEL, 0.7, 0.06)
box(5.1, 8.9, 4.1, 7.9, 0.4, 0.75, "#c9ced8", 0.8, 0.08, part=10)
heatsink(0.6, 2.6, 1.6, 9.2, 2.2, "y", 9)
for i in range(6):
    choke(3.4, 2.2 + i * 1.15)

# Memory, the chipset, the connectors
for x in (12.6, 13.8):
    dimm_socket(x, 1.2, 14.6, BLACK)
    dimm(x, 1.5, 14.3)
chip(10.6, 11.0, 1.4, 1.4, mark="CHIPSET")
power(15.4, 3.0, 2, 12)
slot(1.4, 16.2, 9.0)

# Parts that a PC may not have get the number of what they belong to, and are drawn only when the PC
# has it: an M.2 disk is part 4, a graphics card (here with 2 fans) is part 1, a SATA disk is part 2
stick(3.2, 11.2, 13.6, 4)
card(20.5, -3.0, 11.2, 21.0, 2, 1, "gpu")
ANCHORS["sata"] = disk(21.0, 19.4, 2)

# Where every sensor stands: x, y, z. The names are explained in the guide
ANCHORS.update(
    {
        "pkg": (7.0, 6.0, 0.8),
        "cpu_board": (7.0, 9.0, 0.3),
        "vrm": (1.6, 5.4, 2.3),
        "pch": (10.6, 11.0, 0.3),
        "m2": (6.6, 13.6, 0.5),
        "nvme1": (5.0, 13.6, 0.5),
        "nvme2": (4.0, 13.6, 0.5),
    }
)

done("example", art)  # the cameras and the shadows are found from the shapes
