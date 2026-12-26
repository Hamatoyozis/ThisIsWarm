# SPDX-License-Identifier: MIT OR GPL-3.0-or-later
"""TOASTER-1, a motherboard that does not exist: the example of a model of one certain board.

How to run it: see kit.py.

x goes right and y goes down from the board's top left corner. For a real board, measure the board
itself. boards/toaster-1.json says which sensor stands where. The
graphics card and the SATA disk are generic shapes of the right size, shown beside the board. The
CPU is drawn open and its cores enlarged, so that each core glows by itself.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import *  # noqa: E402,F403

random.seed(1)
ANCHORS.update(
    {
        "vrm": (6.6, 9.0, 0.5),
        "pcie": (8.7, 19.3, 0.3),
        "pch": (18.05, 21.65, 1.1),
        "sys1": (2.0, 28.6, 0.3),
        "sys2": (22.2, 27.6, 0.3),
        "cpu_board": (12.55, 11.6, 0.9),
        "pkg": (12.55, 6.85, 0.9),
        "igpu": (15.6, 9.2, 0.9),
    }
)

# -- the board -------------------------------------------------------------------------------------
# the edges of the board; its top is a separate mesh with its own picture
box(0, W, 0, H, -0.16, -0.002, "#101317", 0.15, 0.02, keep_bottom=True, seg=1)

# rear connectors: y from, y to, height, and their openings
for y0, y1, z, rows in (
    (0.7, 2.1, 1.5, 2),
    (2.7, 4.2, 2.5, 2),
    (4.9, 6.3, 1.6, 2),
    (6.9, 8.3, 1.6, 2),
    (8.9, 10.2, 1.3, 1),
    (10.8, 13.0, 2.8, 3),
    (13.6, 15.1, 1.5, 1),
):
    box(-0.25, 2.7, y0, y1, 0, z, "#858c96", 0.85, 0.07, seg=3)
    box(-0.32, -0.2, y0 - 0.06, y1 + 0.06, -0.02, z + 0.06, "#959ca6", 0.85, 0.04)
    for k in range(rows):
        a = 0.16 + k * (z - 0.2) / rows
        box(
            -0.34,
            -0.31,
            y0 + 0.14,
            y1 - 0.14,
            a,
            a + (z - 0.2) / rows - 0.16,
            DARK,
            0.1,
            0,
            keep_bottom=True,
        )
        box(
            -0.36, -0.33, y0 + 0.3, y1 - 0.3, a + 0.12, a + 0.2, "#3a6fb8", 0.4, 0, keep_bottom=True
        )
    box(0.2, 2.3, y0 + 0.22, y0 + 0.3, z, z + 0.01, "#7c838d", 0.8, 0)
    box(0.2, 2.3, y1 - 0.3, y1 - 0.22, z, z + 0.01, "#7c838d", 0.8, 0)
    for k in range(3):
        box(
            2.7,
            2.85,
            y0 + 0.2 + k * (y1 - y0 - 0.5) / 2,
            y0 + 0.3 + k * (y1 - y0 - 0.5) / 2,
            0,
            0.2,
            "#d6d2c2",
            0.7,
            0,
        )

# the parts that feed the CPU: coils beside the socket and above it, under two finned heat sinks
for i in range(7):
    choke(8.55, 4.78 + i * 1.12, 0.82, 0.56)
for i in range(6):
    choke(10.12 + i * 1.12, 3.15, 0.82, 0.56)
for i in range(9):
    cap(9.45, 4.5 + i * 0.85, 0.27, 0.75)
for i in range(7):
    cap(10.0 + i * 0.95, 4.0, 0.25, 0.75)
heatsink(5.0, 7.8, 4.0, 12.6, 2.3, "y", 11)
heatsink(9.4, 16.6, 1.2, 2.6, 2.0, "x", 9)

# CPU socket, drawn open: frame, green package, and eight enlarged cores in two rows
SX, SY = 12.55, 9.2
box(SX - 2.65, SX + 2.65, SY - 3.0, SY + 3.0, 0, 0.28, "#202329", 0.2, 0.08)
for a, b, c, d in (
    (-2.6, -2.05, -2.6, 2.6),
    (2.05, 2.6, -2.6, 2.6),
    (-2.6, 2.6, -2.95, -2.2),
    (-2.6, 2.6, 2.2, 2.95),
):
    box(SX + a, SX + b, SY + c, SY + d, 0.28, 0.5, STEEL, 0.85, 0.07)
for dx, dy in ((-2.3, -2.6), (2.3, -2.6), (0, 2.6)):
    cyl(SX + dx, SY + dy, 0.3, 0.5, 0.68, STEEL, 0.85, 6, bevel=0.04)
cyl(SX + 2.95, SY + 0.2, 0.07, 0.2, 0.32, STEEL, 0.85, 8, bevel=0)
box(SX + 2.88, SX + 3.02, SY - 2.9, SY + 2.6, 0.25, 0.39, STEEL, 0.85, 0.05)
box(SX - 1.9, SX + 1.9, SY - 1.95, SY + 1.95, 0.28, 0.46, "#1f5a45", 0.35, 0.04)
box(SX - 1.78, SX + 1.78, SY - 1.3, SY + 1.3, 0.46, 0.6, "#3b4048", 0.8, 0.04)
CW, CH = 0.74, 1.02
for i in range(8):
    cx, cy = SX + (i % 4 - 1.5) * (CW + 0.1), SY + (-0.5 if i < 4 else 0.5) * (CH + 0.14)
    box(
        cx - CW / 2,
        cx + CW / 2,
        cy - CH / 2,
        cy + CH / 2,
        0.6,
        0.7,
        "#7a808a",
        0.55,
        0.05,
        part=10 + i,
    )
    ANCHORS[f"c{i}"] = (cx, cy, 0.72)
for i in range(26):
    a = i / 26 * 2 * math.pi
    x, y = SX + math.copysign(min(1.84, abs(2.3 * math.cos(a))), math.cos(a)), SY + math.copysign(
        1.62, math.sin(a)
    )
    box(x - 0.06, x + 0.06, y - 0.035, y + 0.035, 0.46, 0.5, "#a08a60", 0.4, 0)

# memory: four sockets, two modules in the second and the fourth
for i, x in enumerate((18.18, 19.06, 19.94, 20.82)):
    dimm_socket(x, 1.9, 16.4, BLACK if i % 2 else SOFT)
    if i % 2:
        dimm(x, 2.45, 15.85, "#2b303a", "#5f6b80")

# power connectors
power(22.95, 6.0, 2, 12)
power(4.55, 0.06, 2, 2, "down")
power(6.1, 0.06, 4, 2, "down")


slot(4.1, 18.3, 8.95, True)
slot(4.1, 23.9, 8.95)
slot(4.1, 28.2, 2.55)

# battery, chips
BX, BY = 19.4, 26.9
cyl(BX, BY, 1.18, 0, 0.3, "#23262c", 0.35, 40)
cyl(BX, BY, 1.0, 0.3, 0.5, "#c3c8d0", 0.92, 40, bevel=0.05)
cyl(BX, BY, 0.82, 0.5, 0.504, "#aab0ba", 0.92, 40, bevel=0)
box(BX - 0.25, BX + 0.25, BY - 1.25, BY - 0.65, 0.3, 0.56, "#b4bac3", 0.85, 0.04)
label("CR2032", BX, BY + 0.1, 0.507, 0.34, "#6d747f")
label("+", BX, BY + 0.55, 0.507, 0.5, "#6d747f")
for x, y, a, b, words in (
    (2.0, 22.4, 1.4, 1.4, "LAN"),
    (1.6, 18.8, 0.7, 0.7, None),
    (1.2, 25.7, 0.9, 0.9, "HDA"),
    (12.2, 20.4, 0.8, 0.6, "BIOS"),
    (3.2, 13.0, 0.7, 0.7, None),
    (21.6, 26.0, 0.6, 0.6, None),
    (16.4, 25.6, 0.5, 0.7, None),
    (22.6, 24.5, 1.2, 1.2, "I/O"),
):
    chip(x, y, a, b, mark=words)

# chipset under its heat sink
block(
    [(16.55, 20.15), (19.0, 20.15), (19.55, 20.7), (19.55, 23.15), (17.1, 23.15), (16.55, 22.6)],
    0.98,
    [(17.0 + i * 0.42, 20.75, 17.0 + i * 0.42, 22.55, 0.1) for i in range(6)],
    step=0.16,
)
for x, y in ((19.75, 19.95), (16.35, 23.35)):
    screw(x, y, 0, 0.22)

# M.2 sockets; the fast disk sits in the lowest one
for y in (16.95, 22.1, 26.2):
    box(14.75, 15.35, y - 1.12, y + 1.12, 0, 0.46, BLACK, 0.35, 0.04)
    for x in (4.1, 7.05, 9.05):
        cyl(x, y, 0.27, 0, 0.16, "#c2a25a", 0.85, 24)
stick(7.0, 14.95, 26.2, 4)
ANCHORS.update({"m2": (12.9, 26.2, 0.55), "nvme1": (10.5, 26.2, 0.55), "nvme2": (8.75, 26.2, 0.55)})

# SATA, headers, small things
for y0 in (17.4, 19.1, 20.8):
    box(22.8, 24.5, y0, y0 + 1.55, 0, 1.35, BLACK, 0.3, 0.06)
    for k in range(2):
        box(
            24.49,
            24.51,
            y0 + 0.12,
            y0 + 1.43,
            0.15 + k * 0.62,
            0.6 + k * 0.62,
            DARK,
            0,
            0,
            keep_bottom=True,
        )

for x, n in ((3.3, 5), (5.4, 5), (7.2, 5), (13.1, 5)):
    header(x, x + 1.35, 29.55, 30.15, n, 2)
header(9.4, 10.45, 29.65, 29.95, 4, 1, WHITE)
header(11.0, 12.05, 29.65, 29.95, 4, 1, WHITE)
header(16.3, 17.35, 29.65, 29.95, 4, 1)
header(18.6, 21.2, 29.55, 30.15, 10, 2)
box(21.75, 23.3, 29.5, 30.3, 0, 0.9, BLACK, 0.3, 0.05)
header(17.2, 18.25, 0.5, 0.8, 4, 1)
header(4.0, 4.3, 1.6, 2.65, 1, 4)
header(4.1, 5.15, 14.35, 14.65, 4, 1)
header(23.55, 23.85, 3.2, 4.25, 1, 4)
header(18.6, 19.65, 0.5, 0.8, 4, 1, WHITE)
header(20.0, 21.05, 0.5, 0.8, 4, 1, WHITE)
box(22.7, 23.7, 13.6, 16.4, 0, 0.9, "#22466b", 0.3, 0.06)
for x, y in (
    (0.9, 0.3),
    (0.9, 15.9),
    (16.0, 0.6),
    (23.6, 13.0),
    (0.8, 29.6),
    (15.4, 29.5),
    (23.7, 28.6),
    (16.0, 16.0),
):
    hole(x, y)
for x, y in (
    (3.4, 24.0),
    (3.4, 24.9),
    (3.4, 25.8),
    (2.4, 27.2),
    (3.2, 27.2),
    (21.9, 17.6),
    (22.6, 17.6),
    (14.0, 14.6),
    (15.0, 14.6),
    (20.6, 24.0),
    (20.6, 24.9),
):
    cap(x, y, 0.28, 0.7, "#8a6a22")
taken = [
    (18.3, 23.7, 17.9, 19.2),
    (21.7, 23.5, 23.6, 25.4),
    (20.2, 21.2, 23.5, 25.4),
    (16.9, 21.4, 16.8, 18),
    (4.8, 6.6, 17, 28.3),
    (8, 17, 0, 13),
    (17.8, 21.3, 1.5, 16.8),
    (3.9, 14.2, 17.7, 19),
    (3.9, 14.2, 23.4, 24.4),
    (16.4, 19.7, 20, 23.3),
    (6.8, 15.5, 24.9, 27.5),
    (5, 8, 4, 12.5),
    (0, 3.4, 0, 15.3),
    (22.6, 24.4, 5.8, 23),
    (18.1, 20.7, 25.6, 28.2),
]
crumbs(330, taken)
# the temperature sensors of the board
for k in ("vrm", "pcie", "sys1", "sys2"):
    x, y, _ = ANCHORS[k]
    if k != "vrm":
        box(x - 0.16, x + 0.16, y - 0.1, y + 0.1, 0, 0.12, "#e6e2d6", 0.5, 0.02)

# -- the graphics card, taken out and stood beside the board with its fans to the viewer
# ----------------------------------------------------
card(27.6, -0.6, 11.4, 28.2, 3, 1, "gpu")

ANCHORS["sata"] = disk(28.0, 28.9, 2)

# -- the print -------------------------------------------------------------------------------------
art = Print()
line, dot, bundle, text, frame, dust = art.line, art.dot, art.bundle, art.text, art.frame, art.dust
for y in range(16):  # processor to memory
    a = 3.6 + y * 0.72
    bundle([(15.3, 6.4 + y * 0.36), (16.0, 6.4 + y * 0.36), (17.0, a), (21.4, a)], 4, 0.085)
bundle([(11.2, 12.3), (11.2, 14.8), (8.6, 17.4), (8.6, 17.9)], 26, 0.105)
bundle([(13.0, 12.3), (13.0, 15.6), (12.0, 17.0), (12.0, 17.9)], 14, 0.105)
bundle([(14.6, 12.4), (14.6, 14.6), (17.6, 18.0), (17.6, 20.1)], 14, 0.1)
bundle([(16.5, 21.0), (15.4, 21.0), (13.4, 23.4), (13.4, 24.1)], 12, 0.1)
bundle([(16.6, 22.6), (16.0, 22.6), (15.4, 23.4), (15.4, 26.0)], 8, 0.1)
bundle([(19.6, 20.8), (22.8, 20.8)], 10, 0.1)
bundle([(19.6, 22.4), (21.0, 23.8), (21.0, 28.6), (20.4, 29.4)], 12, 0.1)
bundle([(17.4, 23.2), (17.4, 27.0), (14.6, 28.8), (9.0, 28.8), (9.0, 29.5)], 9, 0.1)
bundle([(18.4, 23.2), (18.4, 28.4), (19.4, 29.4)], 9, 0.1)
bundle([(2.6, 21.6), (2.6, 16.6), (3.4, 15.8), (3.4, 9.6)], 8, 0.1)
bundle([(1.6, 26.2), (1.6, 28.4), (2.4, 29.4)], 6, 0.1)
bundle([(2.8, 23.4), (4.6, 26.8), (6.4, 26.8)], 6, 0.1)
bundle([(3.0, 7.0), (4.2, 7.0), (4.9, 7.8), (4.9, 13.4), (6.4, 15.0), (6.4, 16.6)], 7, 0.12)
bundle([(21.9, 1.2), (22.4, 1.8), (22.4, 5.4)], 7, 0.1)
dust(520)
ink = "#aab1bb"
for x0, x1, y0, y1 in (
    (4.9, 8.2, 4.1, 12.6),
    (9.4, 16.7, 1.05, 2.85),
    (9.7, 15.5, 5.9, 12.5),
    (16.3, 19.8, 19.9, 23.4),
    (14.6, 15.5, 15.7, 18.2),
    (14.6, 15.5, 20.8, 23.4),
    (14.6, 15.5, 24.9, 27.5),
    (22.8, 24.1, 5.8, 12.3),
    (17.7, 21.3, 1.6, 16.7),
    (18.1, 20.7, 25.6, 28.2),
    (22.55, 23.85, 13.4, 16.6),
    (1.1, 2.9, 21.5, 23.3),
):
    frame(x0, x1, y0, y1)
for k in range(3):  # the heating wire, as in every toaster
    line(
        [(5.0 + i * 0.7, 19.7 + k * 0.75 + (i % 2) * 0.5) for i in range(9)], 0.1, "#7a3b1c", 0.004
    )
for k in ("vrm", "pcie", "sys1", "sys2"):
    dot(ANCHORS[k][0], ANCHORS[k][1], 0.42, ink, 0.031, 28)
    dot(ANCHORS[k][0], ANCHORS[k][1], 0.36, "#14171b", 0.032, 28)

text("TOASTER-1", 19.6, 18.75, 0.62)
text("PCIEX16", 5.4, 17.45, 0.34)
text("PCIEX4", 5.2, 23.15, 0.34)
text("PCIEX1", 5.2, 27.55, 0.3)
for s, y in (("M2_1", 16.95), ("M2_2", 22.1), ("M2_3", 26.2)):
    text(s, 15.85, y, 0.3, 90)
for s, x in (("DIMM_A1", 18.18), ("DIMM_A2", 19.06), ("DIMM_B1", 19.94), ("DIMM_B2", 20.82)):
    text(s, x, 17.35, 0.26, 90)
for s, x, y, a in (
    ("CPU_FAN", 17.7, 0.2, 0),
    ("SYS_FAN1", 5.0, 2.15, 90),
    ("SYS_FAN2", 4.6, 14.05, 0),
    ("SYS_FAN3", 23.3, 3.7, 90),
    ("SYS_FAN4", 16.8, 29.3, 0),
    ("F_PANEL", 19.9, 29.2, 0),
    ("SATA", 22.4, 19.7, 90),
    ("VRM MOS", 6.6, 12.95, 0),
    ("CPU", 12.55, 13.0, 0),
    ("CHIPSET", 18.05, 23.75, 0),
    ("ATX", 22.55, 9.0, 90),
    ("F_AUDIO", 4.0, 29.2, 0),
    ("BAT", 17.8, 26.9, 90),
):
    text(s, x, y, 0.24, a)

done(
    "toaster-1",
    art,
    center=(19.4, 17.0),
    mid=[0.1, -1.1, 0],
    far=82,
    whole=False,
    eye=(10, -52, 62),
    look=(19.6, -16.8, 0),
    shadows=[
        [-6.1, 0.45, 12.2, 15.25, 3.6, 0],
        [15.0, 2.2, 5.7, 14.1, 3.6, 1],
        [14.7, -16.7, 5, 3.5, 2.4, 2],
    ],
)
