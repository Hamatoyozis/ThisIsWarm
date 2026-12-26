# SPDX-License-Identifier: MIT OR GPL-3.0-or-later
"""A model that was drawn by hand in Blender's window.

How to run it: py tools/make_model.py my-pc.blend. The guide: docs/models.md

What the names in the file mean:

  the object board
      The printed board, seen from above. Its size sets the scale. Its picture may be a photograph
  the collections gpu, gpu2, sata, satab, m2, m2b
      Drawn only when the PC has such a part. Everything in other collections is always drawn
  the collection cpu
      The chip that shows the heat of the CPU
  the empties pkg, vrm, gpu and so on
      Where a sensor stands. The size of an empty is how far its glow goes
  the active camera
      Where the picture of the widget is taken from
"""
import re
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

NUMBERS = {
    "gpu": 1,
    "sata": 2,
    "gpu2": 3,
    "m2": 4,
    "m2b": 5,
    "satab": 6,
    "cpu": 10,
    **{f"core{i}": 10 + i for i in range(10)},
}
#: what one unit of the file is, and how many centimetres it has
UNITS = {"metres": 100, "millimetres": 0.1, "centimetres": 1}
SHAPES = ("MESH", "CURVE", "FONT", "SURFACE", "META")
MANY_FACES = 200_000


def stop(text):
    raise SystemExit("Traceback (most recent call last): " + text)


def plain(name):
    """Blender calls a copy of vrm vrm.001."""
    return re.sub(r"\.\d{3}$", "", name).strip().lower()


def parts(collection, part=0, found=None):
    """object -> the number of the part that it belongs to, from the names of the collections."""
    found = {} if found is None else found
    part = NUMBERS.get(plain(collection.name), part)
    for o in collection.objects:
        found[o.name] = max(part, found.get(o.name, 0))
    for inner in collection.children:
        parts(inner, part, found)
    return found


def shader(material):
    if not material.use_nodes:
        return None
    return next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def srgb(x):
    """The colours of Blender are linear, and those of a page are not."""
    x = 12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055
    return round(255 * min(1, max(0, x)))


def paint(material):
    """(colour, shine) of a material. A picture on it is not used: only the board has one."""
    if material is None:
        return "#8a919c", 0.3
    look = shader(material)
    rgb = material.diffuse_color
    if look and not look.inputs["Base Color"].is_linked:
        rgb = look.inputs["Base Color"].default_value
    color = "#" + "".join(f"{srgb(x):02x}" for x in rgb[:3])
    return color, round(1 - look.inputs["Roughness"].default_value, 3) if look else 0.3


def picture(board):
    """The picture that is printed on the board, when it has one."""
    for slot in board.material_slots:
        if slot.material and slot.material.use_nodes:
            for node in slot.material.node_tree.nodes:
                if node.type == "TEX_IMAGE" and node.image:
                    return node.image
    return None


def read_shape(o, world, drop):
    """The points of an object, and its polygons with their paint."""
    mesh = o.to_mesh()
    paints = [paint(slot.material) for slot in o.material_slots] or [paint(None)]
    points = [world @ v.co + drop for v in mesh.vertices]
    is_mirrored = world.determinant() < 0
    polygons = []
    for face in mesh.polygons:
        corners = tuple(face.vertices)
        look = paints[min(face.material_index, len(paints) - 1)]
        polygons.append((corners[::-1] if is_mirrored else corners, look, face.use_smooth))
    o.to_mesh_clear()
    return points, polygons


file = Path(sys.argv[-1]).resolve()
bpy.ops.wm.open_mainfile(filepath=str(file), load_ui=False, use_scripts=False)
scene = bpy.context.scene
board = next((o for o in scene.objects if plain(o.name) == "board" and o.type == "MESH"), None)
if not board:
    stop(
        f"{file.name} has no object with the name board. It is the printed board, and everything is"
        " measured from it"
    )
corners = [board.matrix_world @ Vector(c) for c in board.bound_box]
low, high = (Vector([f(c[k] for c in corners) for k in range(3)]) for f in (min, max))
wide = high.x - low.x
unit = "centimetres"
if wide < 1.5:
    unit = "metres"
elif wide > 100:
    unit = "millimetres"
scale = UNITS[unit]
print("SCALE", f"the file is in {unit}")
#: the top left corner of the board becomes the zero point
home = Matrix.Scale(scale, 4) @ Matrix.Translation((-low.x, -high.y, -high.z))
size = (round(wide * scale, 3), round((high.y - low.y) * scale, 3))
is_flat = (high.z - low.z) * scale < 0.02  # then only its picture is needed

part_of = parts(scene.collection)
shapes, anchors, reach = [], {}, {}
for one in bpy.context.evaluated_depsgraph_get().object_instances:
    o, world = one.object, home @ one.matrix_world
    source = (one.parent or o).original if one.is_instance else o.original
    if o.type == "EMPTY" and not one.is_instance and o.instance_type == "NONE":
        name, at = plain(o.name), world.translation
        anchors[name] = (round(at.x, 3), round(-at.y, 3), round(at.z, 3))
        reach[name] = round(o.empty_display_size * max(o.matrix_world.to_scale()) * scale, 2)
    is_drawn = o.type in SHAPES and source.name in part_of and not source.hide_render
    if is_drawn and not (source == board and is_flat):
        # the print lies on top of the board
        drop = Vector((0, 0, -0.004)) if source == board else Vector()
        shapes.append((part_of[source.name], *read_shape(o, world, drop)))
if "pkg" not in anchors:
    stop(f"{file.name} has no empty with the name pkg. It says where the CPU is")
print_on_board = picture(board)
ground = paint(board.material_slots[0].material)[0] if board.material_slots else "#14171b"
camera = {}
if scene.camera:
    at = home @ scene.camera.matrix_world
    camera = {
        "eye": tuple(at.translation),
        "look": tuple(at.translation - at.col[2].to_3d().normalized() * 60),
        "lens": scene.camera.data.lens,
    }

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit  # noqa: E402  it clears the file, so everything above was taken out first

kit.W, kit.H = size
faces = 0
for part, points, polygons in shapes:
    vertices = [kit.bm.verts.new(p) for p in points]
    by_look = {}
    for corners, look, smooth in polygons:
        try:
            face = kit.bm.faces.new([vertices[i] for i in corners])
        except ValueError:
            continue  # the same face twice
        by_look.setdefault((*look, smooth), []).append(face)
    for (color, shine, smooth), group in by_look.items():
        kit.finish(group, color, shine, part, smooth=smooth)
    faces += len(polygons)
if faces > MANY_FACES:
    print(
        f"WARNING: {faces:,} faces is a lot, and the page may be slow. The models that come with"
        " the program have about 50,000. In Blender, the Decimate modifier takes some away"
    )
kit.ANCHORS.update(anchors)
kit.done(
    re.sub(r"[^a-z0-9]+", "-", file.stem.lower()).strip("-"),
    kit.Picture(print_on_board) if print_on_board else kit.Print(ground),
    whole=not any(part > 10 for part, *_ in shapes),
    reach={name: far for name, far in reach.items() if name in kit.REACH and name != "pkg"},
    **camera,
)
