# SPDX-License-Identifier: MIT OR GPL-3.0-or-later
"""Tools for the 3D models: shapes, the printed board, light, and the files that come out.

A model is a small script beside this one (desktop.py, laptop.py, toaster_1.py): it draws its shapes
and calls done(). tools/make_model.py runs it, and docs/models.md explains it step by step. The
same by hand:

  blender --factory-startup -b -P desktop.py -- preview
      model/work/desktop.png, to look at the shapes
  blender --factory-startup -b -P desktop.py -- bake
      web/models/desktop/: board.bin, board-pcb.jpg and board-parts.jpg, for the page
  blender --factory-startup -b -P desktop.py -- widget
      model/work/desktop/*.png: the layers for the desktop widget. app/pictures.py finishes them
  blender --factory-startup -b -P desktop.py -- blend own my-pc
      data/models/my-pc/my-pc.blend, to change by hand in Blender. from_blend.py reads it back

With the word own (-- bake own) the files go to data/models/ instead of web/models/.

Units are centimetres. x goes right and y goes down from the top left corner of the board, z goes up
from it. Every face has a part number. A part that this PC does not have is not drawn, so a picture
never shows a card or a disk that is not there.
"""
import json
import math
import random
import struct
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
ASKED = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
MODE = next(iter(ASKED), "preview")
#: "own" after the mode: a person's own model, in data/models/, which an update of the program never
#: touches
MODELS = HERE.parent / "data" / "models" if "own" in ASKED else HERE.parent / "web" / "models"
#: part number -> what it belongs to. 0 is always drawn; 10 to 19 are the cores of the CPU, or 10
#: alone is the whole chip.
PARTS = {1: "gpu", 2: "sata", 3: "gpu2", 4: "m2", 5: "m2b", 6: "satab"}
#: name of a place -> x, y, z. The names are the ids of sensors (thisiswarm/sensor_list.py) and the
#: places that hardware.places() gives.
ANCHORS: dict[str, tuple] = {}
#: how far the glow of a place goes, in centimetres. The same numbers are in web/js/model.js
REACH = {
    "vrm": 3.4,
    "pch": 2.6,
    "pcie": 2.2,
    "gpu": 5.5,
    "gpu_mem": 3,
    "gpu_hot": 3,
    "gpu2": 5.5,
    "gpu2_mem": 3,
    "gpu2_hot": 3,
    "sata": 5,
    "satab": 5,
    "m2": 2.4,
    "m2b": 2.4,
    "nvme1": 1.4,
    "nvme2": 1.3,
    "pkg": 0,
    "cpu_board": 2.4,
}
W, H = 24.4, 30.5

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)

# -- building blocks -------------------------------------------------------------------------------
bm = bmesh.new()
GLOSS = bm.faces.layers.float.new("gloss")
PART = bm.faces.layers.int.new("part")
PIECE = bm.faces.layers.int.new("piece")
MATS: list[str] = []
#: what was drawn by one line of a model's script. In the file for Blender's window each of them is
#: one object.
PIECES: list[str] = []


def piece() -> int:
    f, tool = sys._getframe(1), "shape"
    while f and f.f_code.co_filename == __file__:
        f, tool = f.f_back, f.f_code.co_name
    name = f"{tool} {f.f_lineno}" if f else tool
    if name not in PIECES:
        PIECES.append(name)
    return PIECES.index(name)


def srgb(h):
    c = [int(h[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)


def finish(faces, color, gloss, part, move=None, smooth=False):
    if color not in MATS:
        MATS.append(color)
    n = piece()
    for f in faces:
        f.material_index = MATS.index(color)
        f[GLOSS], f[PART], f[PIECE], f.smooth = gloss, part, n, smooth
    if move is not None:
        bmesh.ops.transform(bm, matrix=move, verts=list({v for f in faces for v in f.verts}))


def box(
    x0,
    x1,
    y0,
    y1,
    z0,
    z1,
    color,
    gloss=0.2,
    bevel=0.05,
    part=0,
    seg=2,
    move=None,
    keep_bottom=False,
):
    """A box with rounded edges. Its underside is left out: nobody can see it."""
    before = set(bm.faces)
    r = bmesh.ops.create_cube(bm, size=1)
    m = Matrix.Translation(((x0 + x1) / 2, -(y0 + y1) / 2, (z0 + z1) / 2)) @ Matrix.Diagonal(
        (abs(x1 - x0), abs(y1 - y0), abs(z1 - z0), 1)
    )
    bmesh.ops.transform(bm, matrix=m, verts=r["verts"])
    if bevel:
        edges = list(
            {
                e
                for v in r["verts"]
                for e in v.link_edges
                if keep_bottom or max(q.co.z for q in e.verts) > z0 + 1e-6
            }
        )
        bmesh.ops.bevel(
            bm,
            geom=edges,
            offset=min(bevel, abs(x1 - x0) * 0.45, abs(y1 - y0) * 0.45, abs(z1 - z0) * 0.45),
            segments=seg,
            affect="EDGES",
            profile=0.5,
        )
    faces = [f for f in bm.faces if f not in before]
    if not keep_bottom:
        low = [f for f in faces if all(abs(v.co.z - z0) < 1e-5 for v in f.verts)]
        faces = [f for f in faces if f not in low]
        bmesh.ops.delete(bm, geom=low, context="FACES")
    finish(faces, color, gloss, part, move)
    return faces


def cyl(
    cx, cy, r, z0, z1, color, gloss=0.2, seg=20, part=0, bevel=0.03, r2=None, move=None, caps=True
):
    before = set(bm.faces)
    bmesh.ops.create_cone(
        bm,
        cap_ends=caps,
        segments=seg,
        radius1=r,
        radius2=r if r2 is None else r2,
        depth=z1 - z0,
        matrix=Matrix.Translation((cx, -cy, (z0 + z1) / 2)),
    )
    faces = [f for f in bm.faces if f not in before]
    if caps:
        low = [f for f in faces if all(abs(v.co.z - z0) < 1e-5 for v in f.verts)]
        bmesh.ops.delete(bm, geom=low, context="FACES")
        if bevel:
            top = list(
                {
                    e
                    for f in bm.faces
                    if f not in before
                    for e in f.edges
                    if all(abs(v.co.z - z1) < 1e-5 for v in e.verts)
                }
            )
            bmesh.ops.bevel(bm, geom=top, offset=bevel, segments=2, affect="EDGES", profile=0.5)
    faces = [f for f in bm.faces if f not in before]
    finish(faces, color, gloss, part, move, smooth=True)
    return faces


def poly(points, color, gloss=0.1, part=0, move=None):
    f = bm.faces.new([bm.verts.new((x, -y, z)) for x, y, z in points])
    finish([f], color, gloss, part, move)


BLACK, SOFT, DARK = "#17191d", "#24272d", "#0d0f12"
STEEL, STEEL2, GOLD, WHITE = "#868c94", "#5d636c", "#b58a3c", "#d8dadd"


def heatsink(x0, x1, y0, y1, z, along, n, color="#3a3f47", part=0):
    box(x0, x1, y0, y1, 0.3, z * 0.45, color, 0.45, 0.06, part)
    for i in range(n):
        a = (i + 0.5) / n
        if along == "y":
            c = y0 + (y1 - y0) * a
            t = (y1 - y0) / n * 0.3
            box(x0 + 0.08, x1 - 0.08, c - t, c + t, z * 0.45, z, color, 0.5, 0.03, part, seg=1)
        else:
            c = x0 + (x1 - x0) * a
            t = (x1 - x0) / n * 0.3
            box(c - t, c + t, y0 + 0.08, y1 - 0.08, z * 0.45, z, color, 0.5, 0.03, part, seg=1)


def header(x0, x1, y0, y1, nx, ny, color=BLACK):
    """A row of pins."""
    box(x0, x1, y0, y1, 0, 0.28, color, 0.25, 0.03)
    for i in range(nx):
        for j in range(ny):
            cx, cy = x0 + (x1 - x0) * (i + 0.5) / nx, y0 + (y1 - y0) * (j + 0.5) / ny
            box(cx - 0.035, cx + 0.035, cy - 0.035, cy + 0.035, 0.28, 0.8, GOLD, 0.8, 0)


# -- parts with more detail ------------------------------------------------------------------------


def shrink(points, d):
    """The same outline, d further in. The outline has to go round as a clock does (y goes down)."""
    out, n = [], len(points)
    for i, (x, y) in enumerate(points):
        ax, ay = points[i - 1]
        bx, by = points[(i + 1) % n]
        u, v = (x - ax, y - ay), (bx - x, by - y)
        lu, lv = math.hypot(*u) or 1, math.hypot(*v) or 1
        n1, n2 = (-u[1] / lu, u[0] / lu), (-v[1] / lv, v[0] / lv)
        k = max(0.35, 1 + n1[0] * n2[0] + n1[1] * n2[1])
        out.append((x + d * (n1[0] + n2[0]) / k, y + d * (n1[1] + n2[1]) / k))
    return out


def clockwise(points):
    turn = sum(points[i - 1][0] * p[1] - p[0] * points[i - 1][1] for i, p in enumerate(points))
    return list(points) if turn > 0 else list(reversed(points))


def plate(points, z0, z1, color, gloss=0.3, edge=0.08, part=0, holes=(), move=None, wall=None):
    """An outline with thickness, a slanted edge, and round holes that one can look into."""
    points = clockwise(points)
    before = set(bm.faces)

    def ring(outline, z):
        return [bm.verts.new((x, -y, z)) for x, y in outline]

    def band(a, b):
        for i in range(len(a)):
            j = (i + 1) % len(a)
            bm.faces.new((a[i], b[i], b[j], a[j]))

    low, mid, top = ring(points, z0), ring(points, z1 - edge), ring(shrink(points, edge), z1)
    band(low, mid)
    band(mid, top)
    side = [f for f in bm.faces if f not in before]
    loops = [top]
    for cx, cy, r in holes:
        circle = [
            (cx + math.cos(-i / 72 * 2 * math.pi), cy + math.sin(-i / 72 * 2 * math.pi))
            for i in range(72)
        ]
        a, b, c = (
            ring([(cx + (x - cx) * q, cy + (y - cy) * q) for x, y in circle], z)
            for q, z in ((r + edge, z1), (r, z1 - edge), (r, z0))
        )
        band(b, a)
        band(c, b)
        loops.append(a)
    if holes:
        edges = [bm.edges.get((l[i], l[(i + 1) % len(l)])) for l in loops for i in range(len(l))]
        bmesh.ops.triangle_fill(
            bm, edges=edges, use_beauty=True, use_dissolve=False, normal=(0, 0, 1)
        )
    else:
        bm.faces.new(list(reversed(top)))
    faces = [f for f in bm.faces if f not in before]
    for f in faces:
        f.normal_update()
        if f not in side and abs(f.normal.z) > 0.99 and f.normal.z < 0:
            f.normal_flip()
    finish(faces, color, gloss, part, move)
    return faces


def tube(points, r, color, gloss=0.3, part=0, seg=12, flat=1.0, turn=0.6):
    """A pipe or a cable through points in space.

    Its corners are round, and flat < 1 presses it down.
    """
    pts = [Vector((x, -y, z)) for x, y, z in points]
    path = [pts[0]]
    for a, b, c in zip(pts, pts[1:], pts[2:]):
        t = min(turn, (b - a).length * 0.49, (c - b).length * 0.49)
        p, q = b + (a - b).normalized() * t, b + (c - b).normalized() * t
        path += [
            p * (1 - k) ** 2 + b * 2 * k * (1 - k) + q * k * k for k in (i / 7 for i in range(8))
        ]
    path.append(pts[-1])
    before, rings = set(bm.faces), []
    for i, p in enumerate(path):
        d = (path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized()
        side = d.cross(Vector((0, 0, 1)))
        side = side.normalized() if side.length > 1e-4 else Vector((1, 0, 0))
        up = side.cross(d).normalized()
        rings.append(
            [
                bm.verts.new(p + side * r * math.cos(a) + up * r * flat * math.sin(a))
                for a in (k / seg * 2 * math.pi for k in range(seg))
            ]
        )
    for a, b in zip(rings, rings[1:]):
        for k in range(seg):
            bm.faces.new((a[k], a[(k + 1) % seg], b[(k + 1) % seg], b[k]))
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    faces = [f for f in bm.faces if f not in before]
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    finish(faces, color, gloss, part, smooth=True)


def label(s, x, y, z, size, color="#c5cbd3", part=0, turn=0, gloss=0.3, move=None, bold=0.0):
    """Printed words on a part."""
    c = bpy.data.curves.new("label", "FONT")
    c.body, c.size, c.align_x, c.align_y, c.offset, c.resolution_u = (
        s,
        size,
        "CENTER",
        "CENTER",
        bold,
        3,
    )
    o = bpy.data.objects.new("label", c)
    bpy.context.collection.objects.link(o)
    me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    before = set(bm.faces)
    bm.from_mesh(me)
    faces = [f for f in bm.faces if f not in before]
    put = Matrix.Translation((x, -y, z)) @ Matrix.Rotation(math.radians(turn), 4, "Z")
    for f in faces:
        f.normal_update()
        if f.normal.z < 0:
            f.normal_flip()
    finish(faces, color, gloss, part, move @ put if move else put)
    bpy.data.objects.remove(o)


def screw(x, y, z, r=0.24, part=0, color=STEEL):
    cyl(x, y, r, z, z + r * 0.5, color, 0.85, 20, part, bevel=r * 0.22)
    for a, b in ((r * 0.58, r * 0.13), (r * 0.13, r * 0.58)):
        box(x - a, x + a, y - b, y + b, z + r * 0.5, z + r * 0.5 + 0.006, DARK, 0, 0, part)


def chip(x, y, w, h, z=0.14, part=0, pins="xy", base=0.0, mark=None):
    """A packaged chip with its legs."""
    box(
        x - w / 2,
        x + w / 2,
        y - h / 2,
        y + h / 2,
        base + 0.02,
        base + z,
        "#17191d",
        0.42,
        0.02,
        part,
    )
    cyl(
        x - w * 0.38,
        y - h * 0.38,
        min(w, h) * 0.055,
        base + z,
        base + z + 0.004,
        "#4c525c",
        0.3,
        10,
        part,
        bevel=0,
    )
    for axis, a, b in (("x", w, h), ("y", h, w)):
        if axis in pins:
            n = max(3, round(a / 0.17))
            for i in range(n):
                t = -a / 2 + a * (i + 0.5) / n
                for s in (-1, 1):
                    q, m = s * (b / 2 + 0.045), 0.028
                    box(
                        *(
                            (x + t - m, x + t + m, y + q - 0.05, y + q + 0.05)
                            if axis == "x"
                            else (x + q - 0.05, x + q + 0.05, y + t - m, y + t + m)
                        ),
                        base,
                        base + 0.05,
                        "#b4bac3",
                        0.8,
                        0,
                        part,
                    )
    if mark:
        label(
            mark,
            x,
            y,
            base + z + 0.003,
            min(w / max(3, len(mark)) * 1.5, h * 0.34),
            "#7d8590",
            part,
        )


def cap(x, y, r=0.29, h=0.72, tint="#23262d", part=0):
    """A solid capacitor: a metal can with a dark mark on one side."""
    cyl(x, y, r * 1.06, 0, 0.07, "#1b1d21", 0.3, 24, part, bevel=0)
    cyl(x, y, r, 0.07, h, "#868c96", 0.88, 24, part, bevel=0.045)
    n = 10
    a = [math.radians(-85 + 170 * i / n) for i in range(n + 1)]
    poly(
        [(x + r * 0.82 * math.cos(q), y + r * 0.82 * math.sin(q), h + 0.004) for q in reversed(a)],
        tint,
        0.35,
        part,
    )


def choke(x, y, s=0.92, z=0.62, part=0):
    """A coil in its grey block."""
    box(x - s / 2, x + s / 2, y - s / 2, y + s / 2, 0, z, "#454b55", 0.38, 0.09, part, 3)
    box(
        x - s * 0.3,
        x + s * 0.3,
        y - s * 0.3,
        y + s * 0.3,
        z,
        z + 0.012,
        "#5a616d",
        0.45,
        0.01,
        part,
        1,
    )
    for q in (-1, 1):
        box(
            x + q * s * 0.5 - 0.03,
            x + q * s * 0.5 + 0.03,
            y - s * 0.25,
            y + s * 0.25,
            0,
            z * 0.55,
            "#b98050",
            0.8,
            0,
            part,
            keep_bottom=False,
        )


def fins(x0, x1, y0, y1, z0, z1, pitch, color="#8b929c", part=0, along="y", thick=0.3, gloss=0.75):
    """A block of thin sheets."""
    a, b = (y0, y1) if along == "y" else (x0, x1)
    n = max(2, round((b - a) / pitch))
    for i in range(n):
        c, t = a + (b - a) * (i + 0.5) / n, (b - a) / n * thick
        box(
            *((x0, x1, c - t, c + t) if along == "y" else (c - t, c + t, y0, y1)),
            z0,
            z1,
            color,
            gloss,
            0,
            part,
        )


def block(points, z, lines=(), color="#3c424c", part=0, step=0.32, gloss=0.55):
    """A milled heat sink: an outline in two steps, with grooves cut across it.

    lines: x0, y0, x1, y1 and the width of every groove.
    """
    points = clockwise(points)
    plate(points, 0.18, z * 0.62, color, gloss, 0.07, part)
    plate(shrink(points, step), z * 0.62, z, "#474e5a", gloss + 0.08, 0.1, part)
    for x0, y0, x1, y1, w in lines:
        dx, dy = x1 - x0, y1 - y0
        n = math.hypot(dx, dy)
        ox, oy = -dy / n * w / 2, dx / n * w / 2
        poly(
            [
                (x0 - ox, y0 - oy, z + 0.004),
                (x0 + ox, y0 + oy, z + 0.004),
                (x1 + ox, y1 + oy, z + 0.004),
                (x1 - ox, y1 - oy, z + 0.004),
            ],
            "#1d2026",
            0.1,
            part,
        )


def blades(
    cx,
    cy,
    r0,
    r1,
    z,
    n,
    sweep=0.62,
    width=0.5,
    rise=0.42,
    color="#3a404a",
    part=0,
    gloss=0.5,
    steps=9,
    across=4,
):
    """Curved blades, each a smooth twisted sheet."""
    before = set(bm.faces)
    for k in range(n):
        a0, grid = k / n * 2 * math.pi, []
        for i in range(steps):
            s = i / (steps - 1)
            r, w = r0 + (r1 - r0) * s, width * (1 - 0.14 * s)
            row = []
            for j in range(across):
                c = j / (across - 1)
                a = a0 + sweep * s**1.25 + w * c
                row.append(
                    bm.verts.new(
                        (
                            cx + r * math.cos(a),
                            -(cy + r * math.sin(a)),
                            z + rise * (1 - 0.35 * s) * c + 0.09 * math.sin(math.pi * c),
                        )
                    )
                )
            grid.append(row)
        for p, q in zip(grid, grid[1:]):
            for j in range(across - 1):
                bm.faces.new((p[j], p[j + 1], q[j + 1], q[j]))
    faces = [f for f in bm.faces if f not in before]
    for f in faces:
        f.normal_update()
        if f.normal.z < 0:
            f.normal_flip()
    finish(faces, color, gloss, part, smooth=True)


def fan(cx, cy, r, z, part=0, n=11, ring=True, hub=0.31, floor=None, **more):
    """A fan inside a round hole whose upper edge is at height z."""
    if floor is not None:
        cyl(cx, cy, r, floor, floor + 0.01, "#0a0b0e", 0.1, 64, part, bevel=0)
    blades(cx, cy, r * hub * 0.9, r * (0.93 if ring else 0.965), z - 0.78, n, part=part, **more)
    if ring:
        before = set(bm.faces)
        rows = [
            [
                bm.verts.new((cx + q * math.cos(a), -(cy + q * math.sin(a)), h))
                for a in (i / 72 * 2 * math.pi for i in range(72))
            ]
            for q, h in (
                (r * 0.925, z - 0.62),
                (r * 0.925, z - 0.24),
                (r * 0.965, z - 0.24),
                (r * 0.965, z - 0.7),
            )
        ]
        for a, b in zip(rows, rows[1:]):
            for i in range(72):
                bm.faces.new((a[i], a[(i + 1) % 72], b[(i + 1) % 72], b[i]))
        faces = [f for f in bm.faces if f not in before]
        for f in faces:
            f.normal_update()
            out = Vector((cx, -cy, 0)) - f.calc_center_median()
            out.z = 0
            inner = (
                f.calc_center_median() - Vector((cx, -cy, f.calc_center_median().z))
            ).length < r * 0.935
            if f.normal.z < -0.5 or abs(f.normal.z) < 0.5 and (f.normal.dot(out) < 0) == inner:
                f.normal_flip()
        finish(faces, "#4a515d", 0.55, part, smooth=True)
    h = r * hub
    cyl(cx, cy, h, z - 0.9, z - 0.12, "#2f343d", 0.55, 48, part, bevel=min(0.16, h * 0.2))
    cyl(cx, cy, h * 0.74, z - 0.12, z - 0.108, "#565e6b", 0.6, 40, part, bevel=0)
    cyl(cx, cy, h * 0.66, z - 0.108, z - 0.1, "#3a404a", 0.5, 40, part, bevel=0)


def stick(x0, x1, y, part, z=0.27, width=2.2, words="NVMe SSD"):
    """An M.2 disk that lies on the board, its socket at x1."""
    n = x1 - x0
    box(
        x0,
        x1,
        y - width / 2,
        y + width / 2,
        z,
        z + 0.08,
        "#15402a",
        0.35,
        0.01,
        part,
        1,
        keep_bottom=True,
    )
    chip(x0 + 0.82 * n, y, 1.25, 1.25, 0.15, part, "", z + 0.08)
    chip(x0 + 0.655 * n, y + 0.1, 0.7, 1.1, 0.13, part, "", z + 0.08)
    for a in (0.24, 0.47):
        chip(x0 + a * n, y, 1.55, 1.75, 0.17, part, "", z + 0.08)
    box(
        x0 + 0.1 * n,
        x0 + 0.6 * n,
        y - 0.92,
        y + 0.92,
        z + 0.255,
        z + 0.262,
        "#a3a9b5",
        0.35,
        0,
        part,
    )
    box(
        x0 + 0.1 * n,
        x0 + 0.6 * n,
        y - 0.92,
        y - 0.62,
        z + 0.262,
        z + 0.266,
        "#3b6fb5",
        0.4,
        0,
        part,
    )
    label(words, x0 + 0.35 * n, y + 0.12, z + 0.268, 0.46, "#22262e", part)
    for i in range(9):
        q = y - 0.95 + i * 0.23
        box(x0 + 0.905 * n, x0 + 0.925 * n, q, q + 0.1, z + 0.08, z + 0.13, "#a98f5c", 0.5, 0, part)
    for i in range(18):
        q = y - 0.95 + i * 0.108
        box(x1 - 0.3, x1 - 0.02, q, q + 0.06, z + 0.08, z + 0.088, GOLD, 0.85, 0, part)
    screw(x0 + 0.05, y, z + 0.08, 0.3, part)


def disk(x, y, part, words="SATA SSD"):
    """A 2.5 inch SATA disk, on the floor beside the board."""
    outline = [
        (x + 0.3, y),
        (x + 9.7, y),
        (x + 10, y + 0.3),
        (x + 10, y + 6.7),
        (x + 9.7, y + 7),
        (x + 0.3, y + 7),
        (x, y + 6.7),
        (x, y + 0.3),
    ]
    plate(outline, 0, 0.68, "#3a404a", 0.62, 0.1, part)
    plate(shrink(clockwise(outline), 0.42), 0.68, 0.7, "#20242b", 0.5, 0.01, part)
    poly(
        [
            (x + 0.75, y + 5.1, 0.705),
            (x + 5.4, y + 0.75, 0.705),
            (x + 6.6, y + 0.75, 0.705),
            (x + 0.75, y + 6.25, 0.705),
        ][::-1],
        "#323846",
        0.55,
        part,
    )
    label(words, x + 6.6, y + 5.35, 0.708, 0.92, "#d3d8e2", part, bold=0.012)
    label("2.5 inch", x + 7.6, y + 6.15, 0.708, 0.42, "#8a93a3", part)
    for a, b in ((0.55, 0.55), (9.45, 0.55), (0.55, 6.45), (9.45, 6.45)):
        screw(x + a, y + b, 0.68, 0.17, part)
    box(x + 9.96, x + 10.04, y + 1.2, y + 5.6, 0.12, 0.52, DARK, 0.3, 0, part, keep_bottom=True)
    for i in range(20):
        box(
            x + 10.03,
            x + 10.05,
            y + 1.35 + i * 0.205,
            y + 1.46 + i * 0.205,
            0.2,
            0.4,
            GOLD,
            0.85,
            0,
            part,
            keep_bottom=True,
        )
    return x + 5, y + 3.2, 0.74


def dimm(x, y0, y1, dress="#39414f", light="#8f9ab5", part=0):
    """A memory module, standing in its socket."""
    box(x - 0.07, x + 0.07, y0, y1, 0.6, 3.3, "#141b22", 0.35, 0.01, part)
    n = y1 - y0
    for s in (-1, 1):
        a, b = sorted((x + s * 0.07, x + s * 0.3))
        box(a, b, y0 + 0.1, y1 - 0.1, 1.05, 3.35, dress, 0.55, 0.06, part)
        a, b = sorted((x + s * 0.3, x + s * 0.335))
        for k in range(3):
            c = y0 + n * (0.18 + 0.32 * k)
            box(a, b, c - n * 0.12, c + n * 0.12, 1.35, 2.9, "#4b5567", 0.6, 0.02, part, 1)
        for k in range(12):
            c = y0 + 0.5 + k * (n - 1) / 11
            box(a, b, c - 0.05, c + 0.05, 3.0, 3.2, DARK, 0.1, 0, part)
    box(x - 0.24, x + 0.24, y0 + 0.25, y1 - 0.25, 3.35, 3.72, light, 0.7, 0.13, part, 3)
    for k in range(5):
        c = y0 + n * (k + 1) / 6
        box(x - 0.3, x + 0.3, c - 0.16, c + 0.16, 3.3, 3.76, dress, 0.5, 0.04, part)


def dimm_socket(x, y0, y1, color):
    box(x - 0.33, x + 0.33, y0, y1, 0, 0.72, color, 0.35, 0.05)
    box(x - 0.07, x + 0.07, y0 + 0.6, y1 - 0.6, 0.715, 0.73, "#050608", 0, 0)
    for s in (-1, 1):
        for i in range(48):
            y = y0 + 0.75 + i * (y1 - y0 - 1.5) / 47
            box(
                x + s * 0.14 - 0.035,
                x + s * 0.14 + 0.035,
                y - 0.05,
                y + 0.05,
                0.72,
                0.735,
                "#a98f5c",
                0.7,
                0,
            )
    for y in (y0 - 0.05, y1 + 0.05):
        box(x - 0.28, x + 0.28, y - 0.34, y + 0.34, 0.2, 1.25, "#2b2f37", 0.4, 0.1)
        box(x - 0.16, x + 0.16, y - 0.16, y + 0.16, 1.25, 1.36, "#3a404a", 0.4, 0.05)


def slot(x, y, length, shield=False):
    """A PCI Express slot."""
    box(x, x + length, y - 0.37, y + 0.37, 0, 1.1, BLACK, 0.38, 0.05)
    box(x + 0.2, x + length - 0.2, y - 0.09, y + 0.09, 1.1, 1.112, "#040506", 0, 0)
    for s in (-1, 1):
        for i in range(round((length - 0.5) / 0.16)):
            q = x + 0.3 + i * 0.16
            box(
                q,
                q + 0.075,
                y + s * 0.17 - 0.05,
                y + s * 0.17 + 0.05,
                1.1,
                1.116,
                "#b08d4e",
                0.8,
                0,
            )
    if shield:
        for a in (-0.47, 0.38):
            box(x - 0.1, x + length + 0.1, y + a, y + a + 0.09, 0, 1.17, "#9aa1ab", 0.88, 0.02)
        for a in (x - 0.1, x + length + 0.01):
            box(a, a + 0.09, y - 0.47, y + 0.47, 0, 1.17, "#9aa1ab", 0.88, 0.02)
        for i in range(5):
            q = x + 0.8 + i * (length - 1.6) / 4
            box(q - 0.13, q + 0.13, y + 0.47, y + 0.55, 0, 0.3, "#9aa1ab", 0.85, 0.02)
    if length > 5:
        plate(
            [
                (x + length + 0.1, y - 0.3),
                (x + length + 0.75, y - 0.3),
                (x + length + 0.95, y - 0.1),
                (x + length + 0.95, y + 0.1),
                (x + length + 0.75, y + 0.3),
                (x + length + 0.1, y + 0.3),
            ],
            0,
            0.92,
            "#2b2f37",
            0.4,
            0.08,
        )


def power(x0, y0, nx, ny, latch="right"):
    """A power connector with its round-cornered openings."""
    p = 0.44
    x1, y1 = x0 + nx * p + 0.12, y0 + ny * p + 0.12
    box(x0, x1, y0, y1, 0, 1.08, "#1d2026", 0.35, 0.05)
    for i in range(nx):
        for j in range(ny):
            a, b = x0 + 0.06 + i * p, y0 + 0.06 + j * p
            plate(
                [
                    (a + 0.05, b + 0.02),
                    (a + p - 0.05, b + 0.02),
                    (a + p - 0.02, b + 0.05),
                    (a + p - 0.02, b + p - 0.02),
                    (a + 0.02, b + p - 0.02),
                    (a + 0.02, b + 0.05),
                ],
                1.08,
                1.13,
                "#30343c",
                0.35,
                0.02,
            )
            box(a + 0.08, a + p - 0.08, b + 0.08, b + p - 0.08, 1.13, 1.134, "#050608", 0, 0)
            box(a + 0.19, a + 0.25, b + 0.19, b + 0.25, 1.13, 1.14, GOLD, 0.85, 0)
    m = (y0 + y1) / 2 if latch in ("left", "right") else (x0 + x1) / 2
    box(
        *{
            "right": (x1, x1 + 0.16, m - 0.35, m + 0.35),
            "left": (x0 - 0.16, x0, m - 0.35, m + 0.35),
            "down": (m - 0.3, m + 0.3, y1, y1 + 0.16),
        }[latch],
        0,
        0.95,
        "#262a31",
        0.35,
        0.04,
    )


def hole(x, y):
    """A screw hole with its ring of solder."""
    cyl(x, y, 0.42, 0, 0.02, "#b7a06a", 0.75, 28, bevel=0)
    cyl(x, y, 0.2, 0.02, 0.024, "#07080a", 0, 20, bevel=0)
    for i in range(8):
        a = i / 8 * 2 * math.pi
        cyl(
            x + 0.31 * math.cos(a),
            y + 0.31 * math.sin(a),
            0.045,
            0.02,
            0.035,
            "#d6d2c2",
            0.8,
            8,
            bevel=0,
        )


def card(x, y, w, l, n, part, base, accent="#6f7a8c"):
    """A graphics card with n fans, out of its slot and with the fans to the viewer.

    The holes are real, and the cold sheets are behind the blades.
    """
    g = dict(part=part)
    plate(
        [(x, y), (x + w, y), (x + w, y + l - 0.5), (x + w - 0.5, y + l), (x, y + l)],
        0,
        0.16,
        "#141a21",
        0.35,
        0.03,
        **g,
    )
    fins(x + 0.45, x + w - 0.35, y + 0.8, y + l - 0.5, 0.55, 2.35, 0.34, "#8f96a1", part)
    for i in range(5):
        a = x + 1.7 + i * (w - 3.4) / 4
        tube([(a, y + 1.2, 1.5), (a, y + l - 1.0, 1.5)], 0.3, "#a8683c", 0.8, part)
        tube(
            [(a, y + l - 1.1, 1.5), (a, y + l - 0.32, 1.5), (a, y + l - 0.32, 0.7)],
            0.27,
            "#b07243",
            0.8,
            part,
            turn=0.3,
        )
    r = min(w * 0.405, l / n * 0.47)
    step = (l - 1.5) / n
    spots = [(x + w * 0.5, y + 0.85 + step * (k + 0.5)) for k in range(n)]
    out = [(x + 0.1, y + 0.9), (x + 0.6, y + 0.4), (x + w - 1.6, y + 0.4), (x + w - 0.1, y + 1.9)]
    for k in range(n - 1):  # the long edge steps in between the fans
        m = y + 0.85 + step * (k + 1)
        out += [
            (x + w - 0.1, m - 1.5),
            (x + w - 0.5, m - 0.9),
            (x + w - 0.5, m + 0.9),
            (x + w - 0.1, m + 1.5),
        ]
    out += [
        (x + w - 0.1, y + l - 2.4),
        (x + w - 1.5, y + l - 0.15),
        (x + 1.7, y + l - 0.15),
        (x + 0.1, y + l - 1.9),
    ]
    plate(out, 2.45, 3.75, "#2d323b", 0.5, 0.14, holes=[(a, b, r) for a, b in spots], **g)
    for a, b in spots:
        fan(a, b, r - 0.05, 3.62, part)
        for q in (45, 135, 225, 315):  # the four screws of every fan
            u, v = a + (r + 0.34) * math.cos(math.radians(q)), b + (r + 0.34) * math.sin(
                math.radians(q)
            )
            if x + 0.5 < u < x + w - 0.8:
                screw(u, v, 3.75, 0.11, part, "#7d8590")
    for k in range(n - 1):  # raised pieces between the fans
        m = y + 0.85 + step * (k + 1)
        for s in (-1, 1):
            c = x + w * 0.5 + s * w * 0.27
            plate(
                [
                    (c - s * 1.9, m - 0.12 * s - 0.16),
                    (c + s * 1.9, m - 0.75 * s - 0.16),
                    (c + s * 1.9, m - 0.75 * s + 0.16),
                    (c - s * 1.9, m - 0.12 * s + 0.16),
                ],
                3.75,
                3.86,
                accent,
                0.72,
                0.04,
                part,
            )
    for a, b, s in ((x + 0.55, y + l * 0.33, 1), (x + 0.55, y + l * 0.66, 1)):
        plate(
            [(a - 0.2, b - 1.4), (a + 0.1, b - 1.1), (a + 0.1, b + 1.1), (a - 0.2, b + 1.4)],
            3.75,
            3.84,
            accent,
            0.72,
            0.04,
            part,
        )
    box(
        x - 0.1, x + w + 0.3, y - 0.2, y + 0.02, 0, 4.0, "#9aa1ab", 0.88, 0.03, **g
    )  # the bracket, and its tab
    box(x + w + 0.1, x + w + 1.1, y - 0.2, y + 0.9, 3.0, 3.1, "#9aa1ab", 0.88, 0.03, **g)
    for k in range(4):
        box(
            x + 1.2 + k * 2.4,
            x + 2.9 + k * 2.4,
            y + 0.02,
            y + 0.06,
            0.5,
            1.5,
            "#101216",
            0.4,
            0.02,
            part,
        )
    box(
        x - 0.55, x + 0.02, y + 4.6, y + 13.1, 0.02, 0.14, "#141a21", 0.4, 0, part, keep_bottom=True
    )
    for k in range(48):
        b = y + 4.68 + k * 0.172
        if not 6.7 < b - y < 7.0:
            box(x - 0.53, x - 0.1, b, b + 0.115, 0.14, 0.15, GOLD, 0.9, 0, part)
    box(
        x + w - 1.0,
        x + w - 0.1,
        y + l * 0.52,
        y + l * 0.52 + 2.1,
        0.5,
        2.3,
        "#1a1d22",
        0.4,
        0.06,
        part,
    )
    for k in range(6):
        for j in range(2):
            box(
                x + w - 0.1,
                x + w - 0.08,
                y + l * 0.52 + 0.18 + k * 0.3,
                y + l * 0.52 + 0.38 + k * 0.3,
                0.8 + j * 0.6,
                1.1 + j * 0.6,
                "#050608",
                0,
                0,
                part,
                keep_bottom=True,
            )
    first, last = spots[0], spots[-1]
    ANCHORS.update(
        {
            base: (*first, 3.8),
            f"{base}_mem": (x + w * 0.86, first[1] + step * 0.5, 3.9),
            f"{base}_hot": (*(spots[1] if n > 2 else last), 3.8),
        }
    )


def clear(x, y, taken):
    return not any(a < x < b and c < y < d for a, b, c, d in taken)


def crumbs(n, taken):
    """The many tiny parts of every board, where nothing else stands.

    Resistors and capacitors with solder at both ends, in small groups.
    """
    for _ in range(n):
        x, y = random.uniform(0.6, W - 0.6), random.uniform(1.4, H - 1.4)
        a, b = random.choice(((0.1, 0.055), (0.055, 0.1), (0.14, 0.08), (0.08, 0.14)))
        color, many = random.choice(
            ("#7d6a4a", "#8d7a5a", "#24272d", "#1c1e22", "#6b5d47")
        ), random.choice((1, 1, 1, 2, 3, 4))
        for k in range(many):
            u, v = (x, y + k * b * 3) if a > b else (x + k * a * 3, y)
            if clear(u, v, taken) and 0.5 < u < W - 0.5 and 1.2 < v < H - 1:
                box(
                    u - a * (0.62 if a > b else 1),
                    u + a * (0.62 if a > b else 1),
                    v - b * (0.62 if b > a else 1),
                    v + b * (0.62 if b > a else 1),
                    0,
                    0.075,
                    color,
                    0.35,
                    0,
                )
                for s in (-1, 1):
                    q = (u + s * a * 0.8, v) if a > b else (u, v + s * b * 0.8)
                    m = (a * 0.2, b) if a > b else (a, b * 0.2)
                    box(
                        q[0] - m[0],
                        q[0] + m[0],
                        q[1] - m[1],
                        q[1] + m[1],
                        0,
                        0.08,
                        "#b9bec6",
                        0.85,
                        0,
                    )


# -- the picture on the board: copper traces, white print ------------------------------------------


class Print:
    """Flat drawing in the same centimetres. A higher z is on top."""

    def __init__(self, base="#14171b"):
        self.verts, self.faces, self.colors, self.mats = [], [], [], {}
        self.scene = bpy.data.scenes.new("print")
        self.area([(0, 0), (W, 0), (W, H), (0, H)], base, 0)

    def area(self, points, color, z=0.001):
        k = len(self.verts)
        self.verts.extend((x, -y, z) for x, y in points)
        self.faces.append(tuple(reversed(range(k, k + len(points)))))
        self.colors.append(color)

    def quad(self, a, b, width, color, z):
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1
        ox, oy = -dy / n * width / 2, dx / n * width / 2
        k = len(self.verts)
        self.verts.extend(
            [
                (a[0] + ox, -(a[1] + oy), z),
                (b[0] + ox, -(b[1] + oy), z),
                (b[0] - ox, -(b[1] - oy), z),
                (a[0] - ox, -(a[1] - oy), z),
            ]
        )
        self.faces.append((k, k + 1, k + 2, k + 3))
        self.colors.append(color)

    def line(self, points, width, color, z=0.01):
        for a, b in zip(points, points[1:]):
            self.quad(a, b, width, color, z)

    def frame(self, x0, x1, y0, y1, color="#aab1bb", width=0.035):
        self.line([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], width, color, 0.03)

    def dot(self, x, y, r, color, z=0.02, n=12):
        k = len(self.verts)
        self.verts.extend(
            [
                (x + r * math.cos(i / n * 6.2832), -(y + r * math.sin(i / n * 6.2832)), z)
                for i in range(n)
            ]
        )
        self.faces.append(tuple(range(k, k + n)))
        self.colors.append(color)

    def bundle(self, points, n, pitch, width=0.035, color="#252b33"):
        """n traces beside each other, turning together at 45 degrees."""
        for i in range(n):
            o = (i - (n - 1) / 2) * pitch
            out = []
            for j, p in enumerate(points):
                a = points[max(0, j - 1)]
                b = points[min(len(points) - 1, j + 1)]
                dx, dy = b[0] - a[0], b[1] - a[1]
                m = math.hypot(dx, dy) or 1
                out.append((p[0] - dy / m * o, p[1] + dx / m * o))
            self.line(out, width, color)
            if i % 2 == 0:
                self.dot(*out[0], 0.055, "#3a414b")
                self.dot(*out[-1], 0.055, "#3a414b")

    def dust(self, n, inside=None):
        for _ in range(n):
            x, y = random.uniform(0.5, W - 0.5), random.uniform(0.5, H - 0.5)
            r, c = random.choice((0.035, 0.045, 0.06)), random.choice(
                ("#39404a", "#2f353e", "#4a4a3f")
            )
            if inside is None or inside(x, y):
                self.dot(x, y, r, c)

    def flat(self, color):
        if color not in self.mats:
            mat = bpy.data.materials.new("flat" + color)
            mat.use_nodes = True
            t = mat.node_tree
            t.nodes.clear()
            e = t.nodes.new("ShaderNodeEmission")
            e.inputs[0].default_value = (*srgb(color), 1)
            t.links.new(e.outputs[0], t.nodes.new("ShaderNodeOutputMaterial").inputs[0])
            self.mats[color] = mat
        return self.mats[color]

    def text(self, s, x, y, size, turn=0, color="#c5cbd3"):
        c = bpy.data.curves.new(s, "FONT")
        c.body, c.size, c.align_x, c.align_y = s, size, "CENTER", "CENTER"
        c.materials.append(self.flat(color))
        o = bpy.data.objects.new(s, c)
        o.location, o.rotation_euler = (x, -y, 0.05), (0, 0, math.radians(turn))
        self.scene.collection.objects.link(o)

    def render(self, path) -> bpy.types.Image:
        m = bpy.data.meshes.new("traces")
        m.from_pydata(self.verts, [], self.faces)
        names = sorted(set(self.colors))
        for c in names:
            m.materials.append(self.flat(c))
        for p, c in zip(m.polygons, self.colors):
            p.material_index = names.index(c)
        self.scene.collection.objects.link(bpy.data.objects.new("traces", m))
        cam = bpy.data.cameras.new("top")
        cam.type = "ORTHO"
        cam.ortho_scale = max(W, H)
        co = bpy.data.objects.new("top", cam)
        co.location = (W / 2, -H / 2, 10)
        self.scene.collection.objects.link(co)
        self.scene.camera = co
        r = self.scene.render
        r.engine, r.resolution_x, r.resolution_y, r.filepath, r.image_settings.file_format = (
            "CYCLES",
            *print_size(),
            str(path),
            "PNG",
        )
        self.scene.cycles.samples, self.scene.cycles.use_denoising, self.scene.cycles.device = (
            16,
            False,
            "GPU",
        )
        self.scene.view_settings.view_transform = "Standard"
        bpy.ops.render.render(write_still=True, scene=self.scene.name)
        return bpy.data.images.load(str(path))


class Picture:
    """A photograph or a drawing of the whole board from above, in place of a Print."""

    def __init__(self, image):
        self.image = image

    def render(self, path) -> bpy.types.Image:
        return self.image


def print_size():
    k = 3584 / max(W, H)
    return round(W * k / 16) * 16, round(H * k / 16) * 16


# -- light, and the three things that a model can be made into -------------------------------------


def material(name, color=None, image=None):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    t = mat.node_tree
    b = next(n for n in t.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Roughness"].default_value = 0.55
    b.inputs["Specular IOR Level"].default_value = 0.25
    if image:
        n = t.nodes.new("ShaderNodeTexImage")
        n.image = image
        t.links.new(n.outputs[0], b.inputs["Base Color"])
    else:
        b.inputs["Base Color"].default_value = (*srgb(color), 1)
    return mat


def lamp(x, y, z, size, power, color, tx=16, ty=15):
    li = bpy.data.lights.new("l", "AREA")
    li.size, li.energy, li.color = size, power, color
    o = bpy.data.objects.new("l", li)
    o.location = (x, -y, z)
    o.rotation_euler = (Vector((tx, -ty, 0)) - o.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.collection.objects.link(o)


def camera(eye, look, lens=50):
    sc = bpy.context.scene
    cam = bpy.data.cameras.new("c")
    cam.lens = lens
    cam.clip_end = 500
    o = bpy.data.objects.new("c", cam)
    o.location = eye
    o.rotation_euler = (Vector(look) - Vector(eye)).to_track_quat("-Z", "Y").to_euler()
    sc.collection.objects.link(o)
    sc.camera = o
    return o


def fit(points, to, tx, ty, margin):
    """Where a camera has to aim, and from how far, to have every point in its picture.

    The camera looks from the direction `to`, and the points are in the middle.
    """
    to = Vector(to).normalized()
    right = Vector((0, 0, 1)).cross(to).normalized()
    up = to.cross(right)
    aim, d = sum(points, Vector()) / len(points), 1.0
    for _ in range(25):
        q = [((p - aim).dot(right), (p - aim).dot(up), (p - aim).dot(to)) for p in points]
        d = max(c + max(abs(a) / tx, abs(b) / ty) / margin for a, b, c in q)
        xs, ys = [a / (d - c) for a, _, c in q], [b / (d - c) for _, b, c in q]
        aim = aim + right * ((min(xs) + max(xs)) / 2 * d) + up * ((min(ys) + max(ys)) / 2 * d)
    return aim, d


def places(mesh, center, far, shadows, eye):
    """Fills in what the script did not say: the middle, the cameras and the shadows."""
    corners = {}
    points = [v.co for v in mesh.vertices]
    for f, part in zip(mesh.polygons, mesh.attributes["part"].data):
        lo, hi = corners.setdefault(
            part.value if part.value in PARTS else 0, (Vector((1e9,) * 3), Vector((-1e9,) * 3))
        )
        for i in f.vertices:
            for k in range(3):
                lo[k], hi[k] = min(lo[k], points[i][k]), max(hi[k], points[i][k])
    lo, hi = corners.setdefault(0, (Vector((0, -H, 0)), Vector((W, 0, 0))))
    lo.x, lo.y, hi.x, hi.y = min(lo.x, 0), min(lo.y, -H), max(hi.x, W), max(hi.y, 0)

    def box8(parts):
        """The eight corners of the box around each part."""
        return [
            Vector((x, y, z))
            for lo, hi in (corners[n] for n in parts)
            for x in (lo.x, hi.x)
            for y in (lo.y, hi.y)
            for z in (lo.z, hi.z)
        ]

    first, every = box8([n for n in corners if n not in (3, 6)]), box8(corners)
    if center is None:
        center = tuple(
            round((min(p[k] for p in first) + max(p[k] for p in first)) / 2 * (-1 if k else 1), 2)
            for k in (0, 1)
        )
    out = {"center": center}
    if far is None:  # the angle from which the page looks at first
        az, el, half = -0.3, 0.98, math.tan(0.24)
        to = (math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el))
        views = [
            fit(p, to, half * 1.2, half, 0.98)
            for p in ([first, every] if len(every) > len(first) else [first])
        ]
        views = [
            ([round(aim.x - center[0], 2), round(aim.y + center[1], 2), round(aim.z, 2)], round(d))
            for aim, d in views
        ]
        out |= {
            "mid": views[0][0],
            "far": views[0][1],
            "wide": {"mid": views[1][0], "far": views[1][1]} if len(views) > 1 else None,
        }
    if shadows is None:
        out["shadows"] = [
            [
                round((lo.x + hi.x) / 2 - center[0], 2),
                round((lo.y + hi.y) / 2 + center[1], 2),
                round((hi.x - lo.x) / 2, 2),
                round((hi.y - lo.y) / 2, 2),
                3.6 if hi.y - lo.y > 14 else 2.4,
                n,
            ]
            for n, (lo, hi) in sorted(corners.items())
            if n == 0 or lo.x > W or lo.y > 0 or hi.x < 0 or hi.y < -H
        ]
    if eye is None:
        to = Vector((-9.6, -35.2, 62)).normalized()
        aim, d = fit(first, to, 0.36, 0.3, 0.96)
        out |= {"look": tuple(aim), "eye": tuple(aim + to * d)}
    reached = max(abs(c) for p in every for c in (p.x - center[0], p.y + center[1], p.z))
    if reached > 47.9:
        raise SystemExit(
            f"Traceback (most recent call last): this model reaches {reached:.0f} cm from its"
            " middle, and at most 47 fit. Is it drawn in centimetres?"
        )
    return out


def use_graphics_card():
    """Render on the graphics card when Blender can; False means on the CPU."""
    prefs = bpy.context.preferences.addons["cycles"].preferences
    card = None
    for kind in ("OPTIX", "HIP", "ONEAPI", "CUDA"):  # NVIDIA, AMD, Intel, and older NVIDIA cards
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue  # this Blender was built without it
        prefs.get_devices()
        if any(device.type == kind for device in prefs.devices):
            card = kind
            break
    for device in prefs.devices:
        device.use = device.type == card
    return card is not None


def board_with_print(image):
    """The flat face with the picture of the printed board."""
    mesh = bpy.data.meshes.new("pcb")
    mesh.from_pydata([(0, 0, 0), (W, 0, 0), (W, -H, 0), (0, -H, 0)], [], [(0, 3, 2, 1)])
    uv = mesh.uv_layers.new(name="uv")
    for loop in mesh.loops:
        v = mesh.vertices[loop.vertex_index].co
        uv.data[loop.index].uv = (v.x / W, 1 + v.y / H)
    mesh.materials.append(material("pcb", image=image))
    pcb = bpy.data.objects.new("pcb", mesh)
    bpy.context.collection.objects.link(pcb)
    return pcb


def light_up():
    """A bluish sky, a warm lamp in front and two weaker ones behind."""
    world = bpy.data.worlds.new("w")
    bpy.context.scene.world = world
    world.use_nodes = True
    sky = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    sky.inputs[0].default_value = (0.62, 0.74, 1, 1)
    sky.inputs[1].default_value = 0.75
    lamp(-14, -16, 38, 16, 33000, (1, 0.95, 0.88))
    lamp(54, 22, 26, 20, 15000, (0.75, 0.86, 1))
    lamp(14, 54, 24, 18, 9000, (1, 0.9, 0.82))


def about(mesh, stage, whole, reach):
    """What the page has to know about a model, beside its shapes."""
    drawn = {d.value for d in mesh.attributes["part"].data}
    x, y = stage["center"]
    out = {"mid": stage["mid"], "far": stage["far"]}
    if stage["wide"]:
        out["wide"] = stage["wide"]
    if reach:
        out["reach"] = reach
    return out | {
        "whole": whole,
        "shadows": stage["shadows"],
        "parts": {str(n): part for n, part in PARTS.items() if n in drawn},
        "board": [round(-x, 3), round(y, 3), W, H],
    }


def done(
    name,
    printed,
    center=None,
    mid=None,
    far=None,
    shadows=None,
    eye=None,
    look=None,
    wide=None,
    whole=True,
    reach=None,
    lens=50,
):
    """Builds the scene and makes what was asked for on the command line.

    Only the name and the print are needed: the rest is found from the shapes.

    center: the point of the stage that the page turns around, x and y. mid, far: what its camera
    looks at, from the center, and from how far. wide: the same for a PC with a second card.
    shadows: x, y, half width, half height, softness, part, on the floor, from the center. eye,
    look: the camera of the widget's picture. whole: the CPU is one piece, number 10, and not single
    cores. reach: how far the glow of a place goes, when it is not the usual distance.
    """
    work = HERE / "work"
    work.mkdir(exist_ok=True)
    mesh = bpy.data.meshes.new("parts")
    bm.normal_update()
    bm.to_mesh(mesh)
    parts = bpy.data.objects.new("parts", mesh)
    bpy.context.collection.objects.link(parts)
    mesh.set_sharp_from_angle(angle=math.radians(38))
    stage = {
        "center": center,
        "mid": mid,
        "far": far,
        "wide": wide,
        "shadows": shadows,
        "eye": eye,
        "look": look,
    } | places(mesh, center, far, shadows, eye)
    print(f"PARTS {name} {len(mesh.vertices)} vertices, {len(mesh.polygons)} faces")

    has_card = use_graphics_card()
    pcb = board_with_print(printed.render(work / f"{name}-print.png"))
    for color in MATS:
        mesh.materials.append(material(color, color))
    light_up()
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU" if has_card else "CPU"
    scene.cycles.use_denoising = True
    scene.view_settings.view_transform = "Standard"
    scene.render.image_settings.file_format = "PNG"

    if MODE == "bake":
        folder = MODELS / name
        folder.mkdir(parents=True, exist_ok=True)
        light(folder, mesh, parts, pcb)
        write(folder / "board.bin", pcb, parts, stage["center"], about(mesh, stage, whole, reach))
    else:
        cam = camera(stage["eye"], stage["look"], lens)
        if MODE == "blend":
            editable(ASKED[-1], mesh, pcb, cam, reach or {})
        elif MODE == "widget":
            layers(work / name, mesh, parts, cam, whole)
        elif MODE == "preview":
            scene.cycles.samples = 48
            scene.render.resolution_x, scene.render.resolution_y = 1500, 1250
            scene.render.filepath = str(work / f"{name}.png")
            bpy.ops.render.render(write_still=True)
    print("MADE", name, MODE, flush=True)


def editable(name, mesh, pcb, cam, reach):
    """The model as a file for Blender's window.

    It has a collection for every part, an empty for every place, and one object for every line of
    the script.
    """
    from collections import defaultdict

    sc = bpy.context.scene
    groups = defaultdict(list)
    part, step, gloss = (mesh.attributes[n].data for n in ("part", "piece", "gloss"))
    for f in mesh.polygons:
        groups[part[f.index].value, step[f.index].value].append(f)
    known, mats = {
        **PARTS,
        **(
            {10 + i: f"core{i}" for i in range(10)}
            if any(p > 10 for p, _ in groups)
            else {10: "cpu"}
        ),
    }, {}

    def folder(name):
        if name not in bpy.data.collections:
            sc.collection.children.link(bpy.data.collections.new(name))
        return bpy.data.collections[name]

    def paint(color, shine):
        shine = round(shine * 20) / 20
        if (color, shine) not in mats:
            m = mats[color, shine] = material(f"{color} {shine:.2f}", color)
            b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = (
                1 - shine,
                0.6 if shine > 0.6 else 0,
            )
            m.diffuse_color = (*srgb(color), 1)
        return mats[color, shine]

    for (p, s), faces in sorted(groups.items()):
        index, own = {}, []
        shapes = [[index.setdefault(i, len(index)) for i in f.vertices] for f in faces]
        me = bpy.data.meshes.new(PIECES[s])
        me.from_pydata([mesh.vertices[i].co for i in index], [], shapes)
        for f, old in zip(me.polygons, faces):
            m = paint(MATS[old.material_index], gloss[old.index].value)
            if m not in own:
                own.append(m)
                me.materials.append(m)
            f.material_index, f.use_smooth = own.index(m), old.use_smooth
        me.set_sharp_from_angle(angle=math.radians(38))
        folder(known.get(p, "base")).objects.link(bpy.data.objects.new(PIECES[s], me))
    for o in [o for o in bpy.data.objects if o.type == "MESH" and o.data == mesh]:
        bpy.data.objects.remove(o)
    pcb.name = "board"
    for o in (pcb, cam):
        for c in list(o.users_collection):
            c.objects.unlink(o)
    folder("base").objects.link(pcb)
    sc.collection.objects.link(cam)
    for c in [c for c in bpy.data.collections if not c.objects]:
        bpy.data.collections.remove(c)  # the empty one that every new file of Blender has
    for k, at in ANCHORS.items():
        o = bpy.data.objects.new(k, None)
        o.empty_display_type, o.empty_display_size, o.show_name, o.show_in_front = (
            "SPHERE",
            max(0.4, reach.get(k, REACH.get(k, 2))),
            True,
            True,
        )
        o.location = (at[0], -at[1], at[2])
        folder("places").objects.link(o)
    cam.name = "camera"
    sc.unit_settings.system, sc.unit_settings.scale_length, sc.unit_settings.length_unit = (
        "METRIC",
        0.01,
        "CENTIMETERS",
    )
    sc.render.resolution_x, sc.render.resolution_y = 1500, 1250
    for other in [x for x in bpy.data.scenes if x != sc]:
        bpy.data.scenes.remove(other)
    bpy.data.images[pcb.data.materials[0].node_tree.nodes[-1].image.name].pack()
    path = MODELS / name / f"{name}.blend"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise SystemExit(
            f"Traceback (most recent call last): {path} is there already, and it is not written"
            " over. Choose another name"
        )
    bpy.ops.outliner.orphans_purge(do_recursive=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
    print("SAVED", path)


def layers(folder, mesh, parts, cam, whole):
    """The widget's picture: what is always there, and a file for every part a PC may not have."""
    import numpy as np
    from bpy_extras.object_utils import world_to_camera_view

    folder.mkdir(exist_ok=True)
    sc = bpy.context.scene
    w, h = 1500, 1250
    sc.render.film_transparent, sc.render.image_settings.color_mode, sc.cycles.samples = (
        True,
        "RGBA",
        128,
    )
    sc.render.resolution_x, sc.render.resolution_y = w, h
    here = [
        n
        for n in PARTS
        if n not in (3, 6) and any(d.value == n for d in mesh.attributes["part"].data)
    ]  # the widget shows one card and one SATA disk
    for n in [0] + here:
        one = mesh.copy()
        work = bmesh.new()
        work.from_mesh(one)
        layer = work.faces.layers.int["part"]
        bmesh.ops.delete(
            work,
            geom=[f for f in work.faces if (f[layer] != n if n else f[layer] in PARTS)],
            context="FACES",
        )
        work.to_mesh(one)
        work.free()
        parts.data = one
        bpy.data.objects["pcb"].hide_render = n != 0
        sc.render.filepath = str(folder / f"{PARTS.get(n, 'base')}.png")
        bpy.ops.render.render(write_still=True)
    bpy.context.view_layer.update()

    def seen(x, y, z):
        v = world_to_camera_view(sc, cam, Vector((x, -y, z)))
        return v.x * w, (1 - v.y) * h

    # a flat board seen from the side: four corners give the 3x3 matrix from a share of the board to
    # a point of the picture
    rows, values = [], []
    for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
        x, y = seen(u * W, v * H, 0.3)
        rows += [[u, v, 1, 0, 0, 0, -u * x, -v * x], [0, 0, 0, u, v, 1, -u * y, -v * y]]
        values += [x, y]
    matrix = [round(float(q), 6) for q in np.linalg.solve(np.array(rows), np.array(values))] + [1.0]
    (folder / "raw.json").write_text(
        json.dumps(
            {
                "size": [w, h],
                "layers": ["base"] + [PARTS[n] for n in here],
                "board": matrix,
                "at": {k: [round(q, 1) for q in seen(*p)] for k, p in ANCHORS.items()},
            }
        )
    )


def light(folder, mesh, parts, pcb):
    """Light and colour, baked into two pictures."""
    import numpy as np

    sc = bpy.context.scene

    def unwrap():
        for o in bpy.context.selected_objects:
            o.select_set(False)
        bpy.context.view_layer.objects.active = parts
        parts.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(
            angle_limit=math.radians(60),
            island_margin=0.0012,
            area_weight=0,
            correct_aspect=True,
            scale_to_bounds=False,
        )
        bpy.ops.object.mode_set(mode="OBJECT")

    def bake(name, obj, w, h, samples):
        img = bpy.data.images.new("bake-" + name, w, h, float_buffer=True)
        for mat in obj.data.materials:
            t = mat.node_tree
            n = t.nodes.new("ShaderNodeTexImage")
            n.image = img
            t.nodes.active = n
            n.select = True
        for o in bpy.context.selected_objects:
            o.select_set(False)
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        sc.cycles.samples, sc.cycles.use_denoising = samples, False
        bpy.ops.object.bake(type="DIFFUSE")
        return img

    def drop_hidden(img):
        """Removes the faces that no light reaches: they are inside something.

        Without them the visible ones get more of the picture.
        """
        w, h = img.size
        px = np.empty(w * h * 4, dtype=np.float32)
        img.pixels.foreach_get(px)
        bright = px.reshape(h, w, 4)[:, :, :3].max(axis=2)
        uvs, hidden = mesh.uv_layers[0].data, []
        for p in mesh.polygons:
            pts = [uvs[i].uv for i in p.loop_indices]
            mid = sum(pts, Vector((0, 0))) / len(pts)
            tries = (
                [mid]
                + [mid.lerp(q, k) for q in pts for k in (0.35, 0.65, 0.9)]
                + [mid.lerp((q + pts[i - 1]) / 2, 0.8) for i, q in enumerate(pts)]
            )
            if (
                max(bright[min(h - 1, int(q.y * h)), min(w - 1, int(q.x * w))] for q in tries)
                < 0.0012
            ):
                hidden.append(p.index)
        work = bmesh.new()
        work.from_mesh(mesh)
        work.faces.ensure_lookup_table()
        bmesh.ops.delete(work, geom=[work.faces[i] for i in hidden], context="FACES")
        work.to_mesh(mesh)
        work.free()
        print("HIDDEN", len(hidden), "faces removed,", len(mesh.polygons), "left")

    sc.render.bake.use_pass_direct = (
        sc.render.bake.use_pass_indirect
    ) = sc.render.bake.use_pass_color = True
    sc.render.bake.margin = 4
    mesh.uv_layers.new(name="uv")
    unwrap()
    drop_hidden(bake("first", parts, 4096, 4096, 16))
    unwrap()
    for name, obj, size, file in (
        ("pcb", pcb, print_size(), "board-pcb.jpg"),
        ("parts", parts, (4096, 4096), "board-parts.jpg"),
    ):
        out = bake(name, obj, *size, 256)
        (
            sc.render.image_settings.file_format,
            sc.render.image_settings.quality,
            sc.render.image_settings.color_mode,
        ) = ("JPEG", 86, "RGB")
        out.save_render(str(folder / file), scene=sc)
        print("BAKED", file, (folder / file).stat().st_size)


def write(path, pcb, parts, center, more):
    """The shapes as one small binary: a JSON head, 16 bytes a vertex, then the triangles."""
    scale = 48 / 32767

    def export(obj, texture):
        me = obj.data
        me.calc_loop_triangles()
        normals, uvs = me.corner_normals, me.uv_layers[0].data
        gloss = me.attributes.get("gloss")
        part = me.attributes.get("part")
        index, verts, tris = {}, bytearray(), []
        for t in me.loop_triangles:
            for li in t.loops:
                co, n, q = me.vertices[me.loops[li].vertex_index].co, normals[li].vector, uvs[li].uv
                key = struct.pack(
                    "<3hBB3bB2H",
                    *(
                        round((c - o) / scale)
                        for c, o in zip((co.x, co.y, co.z), (center[0], -center[1], 0))
                    ),
                    part.data[t.polygon_index].value if part else 0,
                    texture,
                    *(max(-127, min(127, round(c * 127))) for c in n),
                    round((gloss.data[t.polygon_index].value if gloss else 0.22) * 255),
                    round(min(1, max(0, q[0])) * 65535),
                    round(min(1, max(0, q[1])) * 65535),
                )
                i = index.get(key)
                if i is None:
                    i = index[key] = len(index)
                    verts += key
                tris.append(i)
        return bytes(verts), tris, len(index)

    v1, t1, n1 = export(pcb, 0)
    v2, t2, n2 = export(parts, 1)
    stage = {
        k: [round(x - center[0], 2), round(-(y - center[1]), 2), z]
        for k, (x, y, z) in ANCHORS.items()
    }
    order = t1 + [i + n1 for i in t2]
    head = json.dumps(
        {
            "scale": scale,
            "vertices": n1 + n2,
            "indices": len(order),
            "stride": 16,
            "anchors": stage,
            **more,
        },
        separators=(",", ":"),
    ).encode()
    head += b" " * (-(len(head) + 4) % 4)
    path.write_bytes(
        struct.pack("<I", len(head)) + head + v1 + v2 + struct.pack(f"<{len(order)}I", *order)
    )
    print("BIN", path.stat().st_size, "vertices", n1 + n2, "triangles", len(order) // 3)
