# SPDX-License-Identifier: MIT OR GPL-3.0-or-later
"""Any laptop: open, with the keyboard taken off, so that the parts that warm up are seen.

How to run it: see kit.py.

Nothing here claims to be a certain laptop. The CPU, the graphics chip, the disks and the memory are
where most laptops have them, roughly.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit  # noqa: E402
from kit import *  # noqa: E402,F403

kit.W, kit.H = W, H = 36.0, 25.0
random.seed(2026)
ALU, ALU2, COPPER = "#5b6370", "#434a56", "#b06f3c"
CX, CY, GX, GY = 13.6, 6.9, 22.6, 7.1  # the CPU and the graphics chip


def rounded(x0, x1, y0, y1, r, n=6):
    """The outline of a rectangle with round corners."""
    out = []
    for cx, cy, a0 in (
        (x1 - r, y0 + r, -90),
        (x1 - r, y1 - r, 0),
        (x0 + r, y1 - r, 90),
        (x0 + r, y0 + r, 180),
    ):
        out += [
            (
                cx + r * math.cos(math.radians(a0 + 90 * i / n)),
                cy + r * math.sin(math.radians(a0 + 90 * i / n)),
            )
            for i in range(n + 1)
        ]
    return out


# -- the case: a floor with a picture of the mainboard, the edge around it, the open screen behind
# ----------------------------------------------
plate(rounded(-0.55, W + 0.55, -0.55, H + 0.55, 1.5), -0.55, -0.004, ALU2, 0.55, 0.02)
before = set(bm.faces)
outer, inner = rounded(-0.55, W + 0.55, -0.55, H + 0.55, 1.5), rounded(
    0.18, W - 0.18, 0.1, H - 0.18, 0.85
)
rows = [
    [bm.verts.new((x, -y, z)) for x, y in line]
    for line, z in (
        (outer, -0.2),
        (outer, 1.16),
        (shrink(outer, 0.12), 1.28),
        (shrink(inner, -0.06), 1.28),
        (inner, 1.22),
        (inner, 0),
    )
]
for a, b in zip(rows, rows[1:]):
    for i in range(len(a)):
        bm.faces.new((a[i], b[i], b[(i + 1) % len(a)], a[(i + 1) % len(a)]))
finish([f for f in bm.faces if f not in before], ALU, 0.72, 0, smooth=True)
for x, s in ((-0.56, -1), (W + 0.56, 1)):
    for y0, y1, z0, z1 in (
        (8.6, 10.0, 0.3, 0.85),
        (10.8, 12.2, 0.3, 0.85),
        (13.0, 13.9, 0.42, 0.72),
        (14.8, 15.4, 0.4, 0.8),
    ):
        box(
            x - 0.02,
            x + 0.02,
            y0 - 0.06,
            y1 + 0.06,
            z0 - 0.06,
            z1 + 0.06,
            "#8f97a3",
            0.85,
            0,
            keep_bottom=True,
        )
        box(x - 0.03, x + 0.03, y0, y1, z0, z1, "#08090c", 0.1, 0, keep_bottom=True)
for x, y in ((1.05, 1.0), (W - 1.05, 1.0), (1.05, H - 1.0), (W - 1.05, H - 1.0), (W / 2, H - 0.75)):
    cyl(x, y, 0.42, 0, 0.95, ALU2, 0.5, 24)
    screw(x, y, 0.95, 0.22)

back = Matrix.Translation((0, 0.62, 1.05)) @ Matrix.Rotation(math.radians(-9), 4, "X")
flat = back @ Matrix.Rotation(
    math.radians(90), 4, "X"
)  # draws on the screen as on paper: x right, y down from the hinge as a negative number
plate(rounded(-0.55, W + 0.55, -21.3, -0.2, 1.1), -0.5, 0.1, ALU, 0.72, 0.1, move=flat)
plate(rounded(-0.35, W + 0.35, -21.1, -0.4, 0.95), 0.1, 0.13, "#0b0c11", 0.75, 0.02, move=flat)
plate(rounded(0.35, W - 0.35, -20.45, -1.35, 0.3), 0.13, 0.14, "#1a1740", 0.85, 0.005, move=flat)
cyl(W / 2, -20.78, 0.1, 0.13, 0.137, "#2f3947", 0.8, 16, bevel=0, move=flat)
# the screen shows the heat of the last hour, without a number: nothing here is a reading
label("ThisIsWarm", 7.4, -17.6, 0.145, 2.1, "#b9b1e6", move=flat, bold=0.02)
stops = ["#33197a", "#5f219f", "#a6249a", "#dd2f6e", "#ff6b35", "#ffb52e"]
wave = [
    (
        1.6 + i * 0.41,
        5.2
        + 2.9 * math.sin(i / 9.0) * math.sin(i / 23 + 0.4)
        + 2.6 * math.exp(-(((i - 58) / 9) ** 2))
        + 0.5 * math.sin(i / 2.7),
    )
    for i in range(81)
]
for (x0, h0), (x1, h1) in zip(wave, wave[1:]):
    steps = 6
    for k in range(steps):
        a, b = k * 11 / steps, (k + 1) * 11 / steps
        p, q = min(b, h0), min(b, h1)
        if max(p, q) > a + 0.01:
            poly(
                [
                    (x0, -2.4 - a, 0.146),
                    (x1, -2.4 - a, 0.146),
                    (x1, -2.4 - max(a, q), 0.146),
                    (x0, -2.4 - max(a, p), 0.146),
                ],
                stops[k],
                0.6,
                move=flat,
            )
for i in range(4):
    poly(
        [
            (1.6, -4.3 - i * 2.8, 0.15),
            (34.4, -4.3 - i * 2.8, 0.15),
            (34.4, -4.34 - i * 2.8, 0.15),
            (1.6, -4.34 - i * 2.8, 0.15),
        ],
        "#4d4491",
        0.4,
        move=flat,
    )
for x0, x1 in ((3.6, 9.4), (W - 9.4, W - 3.6)):
    cyl(
        0,
        0,
        0.46,
        0,
        x1 - x0,
        "#2f353f",
        0.65,
        28,
        move=Matrix.Translation((x0, 0.5, 1.12)) @ Matrix.Rotation(math.radians(90), 4, "Y"),
        bevel=0.05,
    )
    for k in range(2):
        cyl(
            0,
            0,
            0.475,
            0,
            0.07,
            "#6a7381",
            0.8,
            28,
            move=Matrix.Translation((x0 + 1.2 + k * 3.3, 0.5, 1.12))
            @ Matrix.Rotation(math.radians(90), 4, "Y"),
            bevel=0,
        )

# -- two blowers, their fins, and the flat copper pipes to them ------------------------------------
for x, s in ((5.5, 1), (W - 5.5, -1)):
    body = [
        (x - 4.0, 2.1),
        (x + 4.0, 2.1),
        (x + 4.0, 7.2),
        (x + 2.9, 9.6),
        (x + 0.6, 10.5),
        (x - 1.6, 10.5),
        (x - 3.4, 9.4),
        (x - 4.0, 7.6),
    ]
    plate(body, 0, 0.95, "#2c313a", 0.5, 0.12, holes=[(x, 6.35, 3.3)])
    cyl(x, 6.35, 3.4, 0.02, 0.05, "#0b0c10", 0.15, 64, bevel=0)
    blades(
        x,
        6.35,
        1.5,
        3.12,
        0.32,
        41,
        sweep=0.42,
        width=0.05,
        rise=0.04,
        color="#4b5260",
        steps=8,
        across=2,
    )
    blades(
        x,
        6.35,
        1.42,
        1.9,
        0.2,
        41,
        sweep=0.12,
        width=0.08,
        rise=0.1,
        color="#3a404a",
        steps=4,
        across=2,
    )
    cyl(x, 6.35, 1.45, 0.06, 0.62, "#30353f", 0.6, 48, bevel=0.12)
    cyl(x, 6.35, 1.0, 0.62, 0.63, "#59616f", 0.62, 40, bevel=0)
    cyl(x, 6.35, 0.88, 0.63, 0.636, "#363c47", 0.5, 40, bevel=0)
    for a in (30, 150, 270):
        u, v = x + 2.35 * math.cos(math.radians(a)), 6.35 + 2.35 * math.sin(math.radians(a))
    for u, v in ((x - 3.6, 2.6), (x + 3.6, 2.6), (x + 0.2, 10.05)):
        screw(u, v, 0.95, 0.19)
    fins(x - 4.0, x + 4.0, 0.42, 1.95, 0.05, 0.86, 0.15, "#9aa1ab", along="x", thick=0.22)
    box(x - 4.0, x + 4.0, 0.42, 1.95, 0.86, 0.9, "#8a919c", 0.8, 0.01)
    tube(
        [
            (x + s * 1.2, 10.45, 0.3),
            (x + s * 1.6, 11.3, 0.12),
            (x + s * 3.9, 11.5, 0.12),
            (x + s * 4.2, 12.1, 0.15),
        ],
        0.055,
        "#c23b3b",
        0.4,
        seg=6,
    )
    tube(
        [
            (x + s * 1.35, 10.45, 0.3),
            (x + s * 1.75, 11.15, 0.12),
            (x + s * 4.05, 11.35, 0.12),
            (x + s * 4.35, 12.1, 0.15),
        ],
        0.055,
        "#2a2d34",
        0.4,
        seg=6,
    )
    box(x + s * 4.28 - 0.35, x + s * 4.28 + 0.35, 12.05, 12.35, 0, 0.26, WHITE, 0.4, 0.03)

tube(
    [(CX, 6.35, 1.06), (11.0, 6.35, 1.06), (10.0, 1.55, 1.06), (1.7, 1.55, 1.06)],
    0.36,
    COPPER,
    0.85,
    flat=0.42,
    turn=1.4,
    seg=18,
)
tube(
    [
        (CX, 7.35, 1.06),
        (16.9, 7.35, 1.06),
        (19.0, 2.6, 1.06),
        (25.4, 0.85, 1.06),
        (W - 1.7, 0.85, 1.06),
    ],
    0.36,
    COPPER,
    0.85,
    flat=0.42,
    turn=1.5,
    seg=18,
)
tube(
    [(GX, 7.5, 1.06), (25.0, 7.5, 1.06), (26.1, 1.66, 1.06), (W - 1.7, 1.66, 1.06)],
    0.36,
    COPPER,
    0.85,
    1,
    flat=0.42,
    turn=1.4,
    seg=18,
)

# -- the CPU and the graphics chip under their copper plates ---------------------------------------
box(CX - 2.7, CX + 2.7, CY - 2.0, CY + 2.0, 0, 0.16, "#1d6b4d", 0.45, 0.03)
for i in range(14):
    for y in (CY - 1.85, CY + 1.85):
        box(
            CX - 1.95 + i * 0.3 - 0.05,
            CX - 1.95 + i * 0.3 + 0.05,
            y - 0.06,
            y + 0.06,
            0.16,
            0.22,
            "#a99468",
            0.6,
            0,
        )


def spreader(x, y, w, h, part, color, high):
    """A copper plate with spring arms and screws."""
    g = dict(part=part)
    plate(rounded(x - w, x + w, y - h, y + h, 0.3), 0.2, 0.74, color, 0.85, 0.07, **g)
    plate(
        rounded(x - w * 0.8, x + w * 0.8, y - h * 0.8, y + h * 0.8, 0.3),
        0.74,
        high,
        color,
        0.88,
        0.12,
        **g,
    )
    arm = 1 if part == 1 else 0
    for sx in (-1, 1):
        for sy in (-1, 1):
            a, b = (x + sx * w * 0.7, y + sy * h * 0.7), (x + sx * (w + 0.75), y + sy * (h + 0.45))
            tube([(*a, 0.7), (*b, 0.56)], 0.17, "#8f97a3", 0.85, arm, seg=10, flat=0.35)
            cyl(*b, 0.3, 0.1, 0.66, "#a7aeb8", 0.88, 20, arm)
            screw(b[0], b[1], 0.66, 0.2, arm)


spreader(CX, CY, 1.75, 1.45, 10, "#b8743f", 1.36)
g = dict(part=1)
box(GX - 2.0, GX + 2.0, GY - 2.0, GY + 2.0, 0, 0.16, "#1d6b4d", 0.45, 0.03, **g)
spreader(GX, GY, 1.4, 1.4, 1, "#b8743f", 1.36)
for dx, dy in ((-3.1, -0.85), (-3.1, 0.95), (3.0, 2.0), (-1.0, 3.05), (0.95, 3.05)):
    chip(GX + dx, GY + dy, 1.25, 1.35, 0.2, 1, "y")
for i in range(5):
    choke(10.9 + i * 1.0, 3.3, 0.8, 0.5)
for i in range(3):
    choke(17.9, 9.0 + i * 0.95 - 0.2, 0.75, 0.5)
for i in range(4):
    choke(20.7 + i * 1.0, 3.6, 0.8, 0.5, 1)
ANCHORS.update(
    {
        "pkg": (CX, CY, 1.4),
        "igpu": (CX + 2.6, CY + 1.9, 0.3),
        "cpu_board": (CX - 2.6, CY + 1.9, 0.3),
        "vrm": (12.9, 3.3, 0.5),
        "gpu": (GX, GY, 1.4),
        "gpu_mem": (GX + 0.95, GY + 3.05, 0.25),
        "gpu_hot": (GX + 1.0, GY - 1.0, 1.4),
    }
)

# -- memory, disks, wireless, battery, loudspeakers ------------------------------------------------
for x in (2.4, 10.0):
    box(x - 0.1, x + 7.1, 15.95, 16.6, 0, 0.6, BLACK, 0.38, 0.04)
    for a in (x - 0.28, x + 7.05):
        box(a, a + 0.2, 13.4, 16.3, 0, 0.55, "#a7aeb8", 0.88, 0.03)
    box(x + 0.1, x + 6.9, 12.9, 16.05, 0.26, 0.35, "#15402a", 0.4, 0.01, seg=1, keep_bottom=True)
    for k in range(4):
        chip(x + 1.05 + k * 1.62, 14.0, 1.15, 1.35, 0.15, 0, "", 0.35)
    for k in range(30):
        box(x + 0.45 + k * 0.205, x + 0.56 + k * 0.205, 15.7, 15.93, 0.35, 0.356, GOLD, 0.88, 0)
    box(x + 0.6, x + 3.2, 14.9, 15.55, 0.35, 0.356, "#a3a9b5", 0.4, 0)
    label("DDR", x + 1.9, 15.23, 0.36, 0.42, "#22262e")
for x in (18.2, 26.9):
    box(x + 7.75, x + 8.3, 13.45, 15.75, 0, 0.46, BLACK, 0.38, 0.04)
    cyl(x, 14.6, 0.27, 0, 0.16, "#c2a25a", 0.85, 24)
stick(18.2, 26.2, 14.6, 4)
stick(26.9, 34.9, 14.6, 5)
ANCHORS.update(
    {
        "m2": (24.8, 14.6, 0.6),
        "nvme1": (22.0, 14.6, 0.6),
        "nvme2": (20.1, 14.6, 0.6),
        "m2b": (33.5, 14.6, 0.6),
    }
)
box(19.6, 21.8, 11.0, 12.7, 0.12, 0.2, "#15402a", 0.4, 0.01)
plate(rounded(19.75, 21.3, 11.1, 12.6, 0.1), 0.2, 0.42, "#8f97a3", 0.85, 0.04)
label("Wi-Fi", 20.5, 11.85, 0.425, 0.42, "#2b303a")
for k, (y, color) in enumerate(((11.4, "#1b1d22"), (11.9, "#c9ced8"))):
    cyl(21.55, y, 0.13, 0.2, 0.34, GOLD, 0.9, 14)
    tube(
        [
            (21.55, y, 0.36),
            (22.4 + k * 0.3, y + 0.1, 0.3),
            (26.4 + k * 0.25, 11.15 + k * 0.22, 0.14),
            (26.7 + k * 0.2, 4.0, 0.14),
            (28.0, 0.55 + k * 0.1, 1.2),
            (28.6 + k * 0.4, 0.3, 1.35),
        ],
        0.06,
        color,
        0.45,
        seg=8,
    )

plate(rounded(5.3, 24.0, 17.4, 24.3, 0.35), 0, 0.74, "#20242b", 0.42, 0.08)
for k in range(3):
    plate(
        rounded(5.55 + k * 6.15, 11.45 + k * 6.15, 17.65, 24.05, 0.25),
        0.74,
        0.84,
        "#2b303a",
        0.5,
        0.05,
    )
plate(rounded(12.3, 17.1, 18.4, 21.6, 0.15), 0.84, 0.846, "#3a414e", 0.5, 0.003)
label("Li-ion", 14.7, 19.4, 0.85, 1.0, "#c5cbd3")
label("BATTERY", 14.7, 20.75, 0.85, 0.58, "#8a93a3")
box(13.4, 16.0, 17.0, 17.42, 0, 0.5, "#15181d", 0.35, 0.04)
for i in range(7):
    tube(
        [
            (13.7 + i * 0.33, 17.42, 0.4),
            (13.7 + i * 0.33, 17.65, 0.5),
            (13.7 + i * 0.33, 17.9, 0.78),
        ],
        0.06,
        ("#c23b3b", "#c23b3b", "#2a2d34", "#c9a227", "#c9ced8", "#2a2d34", "#2a2d34")[i],
        0.4,
        seg=6,
    )
for x0, x1 in ((0.9, 4.8),):
    plate(rounded(x0, x1, 17.6, 24.0, 0.5), 0, 0.8, "#262b34", 0.45, 0.12)
    for r, c in ((6, 21), (6, 21)):
        pass
    for i in range(9):
        for j in range(5):
            cyl(x0 + 0.75 + j * 0.6, 18.7 + i * 0.52, 0.13, 0.8, 0.803, "#07080a", 0, 10, bevel=0)
plate(rounded(24.5, 35.3, 17.1, 24.5, 0.3), 0, 0.06, "#2a2f38", 0.4, 0.02)
for x in (24.45, 35.15):
    box(x, x + 0.22, 17.4, 24.2, 0, 0.55, "#59616f", 0.7, 0.04)
ANCHORS["sata"] = disk(24.9, 17.3, 2)
for x, y, a, b, words in (
    (8.4, 11.6, 0.9, 0.9, None),
    (24.6, 11.7, 1.1, 0.9, "EC"),
    (29.5, 11.8, 0.9, 0.7, "BIOS"),
    (32.4, 12.0, 1.1, 1.1, "USB"),
    (2.7, 11.7, 0.9, 0.9, "HDA"),
    (17.0, 11.6, 0.9, 0.9, None),
):
    chip(x, y, a, b, mark=words)
for x, y in ((10.6, 11.4), (11.4, 11.4), (12.2, 11.4), (15.4, 11.4), (27.4, 12.2), (18.4, 5.0)):
    cap(x, y, 0.22, 0.42)
crumbs(
    150,
    [
        (0, 9.9, 0, 11.9),
        (26.1, 36, 0, 11.2),
        (10, 17.6, 2.7, 9.6),
        (18.8, 26.2, 2.9, 11.0),
        (1.9, 17.6, 12.4, 17),
        (17.6, 35.6, 12.9, 16.4),
        (0, 36, 16.7, 25),
        (0, 36, 0, 2.4),
        (19.4, 22.2, 10.7, 13),
    ],
)

# -- the print: the mainboard is a shape on the metal floor ----------------------------------------
art = Print("#30353f")
for i in range(60):
    art.line([(0.4 + i * 0.6, 0.3), (0.4 + i * 0.6, H - 0.3)], 0.02, "#343a44", 0.001)
art.area(
    [
        (9.9, 2.4),
        (26.1, 2.4),
        (26.1, 10.9),
        (35.3, 10.9),
        (35.3, 16.8),
        (0.7, 16.8),
        (0.7, 11.2),
        (9.9, 11.2),
    ],
    "#131d27",
    0.002,
)
art.line(
    [
        (9.9, 2.4),
        (26.1, 2.4),
        (26.1, 10.9),
        (35.3, 10.9),
        (35.3, 16.8),
        (0.7, 16.8),
        (0.7, 11.2),
        (9.9, 11.2),
        (9.9, 2.4),
    ],
    0.07,
    "#3f7a5e",
    0.004,
)
trace = "#24343f"
for points, n in (
    ([(16.2, 5.7), (17.4, 5.7), (18.2, 6.5), (20.0, 6.5)], 18),
    ([(12.2, 8.9), (12.2, 10.6), (7.2, 12.4), (7.2, 13.2)], 22),
    ([(14.6, 8.9), (14.6, 11.8), (13.8, 12.6), (13.8, 13.2)], 18),
    ([(15.9, 8.4), (17.2, 9.7), (17.2, 13.6), (18.2, 14.6), (25.6, 14.6)], 10),
    ([(23.4, 10.8), (23.4, 12.0), (29.4, 12.0), (30.4, 13.0), (30.4, 14.6)], 9),
    ([(10.8, 7.8), (10.6, 10.6), (4.2, 11.6), (1.6, 11.6)], 8),
):
    art.bundle(points, n, 0.1, color=trace)
art.dust(
    560,
    inside=lambda x, y: (10.0 < x < 26.0 and 2.6 < y < 16.6)
    or (0.9 < x < 35.1 and 11.4 < y < 16.6),
)
for area in (
    (CX - 3.0, CX + 3.0, CY - 2.3, CY + 2.3),
    (2.0, 9.7, 12.7, 16.7),
    (9.75, 17.4, 12.7, 16.7),
    (17.75, 26.55, 13.3, 15.9),
    (26.6, 35.2, 13.3, 15.9),
    (19.4, 22.0, 10.8, 12.85),
):
    art.frame(*area, color="#8d96a3")
for s, x, y, size in (
    ("CPU", 10.7, 9.55, 0.42),
    ("GPU", 19.4, 9.75, 0.42),
    ("RAM", 9.7, 12.35, 0.34),
    ("M.2", 22.4, 16.35, 0.34),
    ("M.2", 31.0, 16.35, 0.34),
):
    art.text(s, x, y, size)
for x, y in (
    (1.4, 16.3),
    (18.9, 2.9),
    (25.6, 2.9),
    (34.7, 11.5),
    (18.4, 12.6),
    (1.4, 12.4),
    (10.4, 10.8),
):
    art.dot(x, y, 0.34, "#b7a06a", 0.03, 28)
    art.dot(x, y, 0.16, "#0a0c0f", 0.031, 20)

done(
    "laptop",
    art,
    center=(18.0, 9.0),
    mid=[0, -1.6, 3.4],
    far=93,
    eye=(4, -71, 66),
    look=(18.0, -9.8, 4.6),
    shadows=[[0, -3.5, 18.4, 12.9, 4.2, 0]],
    reach={"gpu": 2.8, "gpu_mem": 1.6, "gpu_hot": 1.8, "sata": 4.4, "vrm": 2.0},
)
