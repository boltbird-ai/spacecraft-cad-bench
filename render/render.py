"""Studio picture of one design, from the file prepare.py writes. Needs `pip install bpy` (Python 3.13).

python render/render.py out.npz picture.webp [--stress] [--payload] [--size 1600x1000] [--view 35,30] [--samples 96]
"""

import argparse
from math import atan2, cos, degrees, radians, sin

import bpy
import numpy as np
from mathutils import Matrix, Vector

parser = argparse.ArgumentParser()
parser.add_argument("data")
parser.add_argument("out")
parser.add_argument("--stress", action="store_true", help="colour by stress instead of metal")
parser.add_argument("--scene", action="store_true", help="dark picture with what the bracket is bolted to and, as glass, what it carries")
parser.add_argument("--bare", action="store_true", help="with --scene: leave out what the bracket carries")
parser.add_argument("--lift", type=float, default=0, help="raise the glass part by this many mm")
parser.add_argument("--size", default="1600x1000")
parser.add_argument("--view", help="camera azimuth and elevation, degrees (default: facing away from what the bracket is bolted to)")
parser.add_argument("--samples", type=int, default=96)
parser.add_argument("--margin", type=float, default=1.12)
args = parser.parse_args()
data = np.load(args.data)
MM = 0.01  # Blender units per mm, so lamps and bevels keep sane sizes

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def material(name, color, metallic=0.0, roughness=0.5, alpha=1.0, attribute=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    shader = m.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Alpha"].default_value = alpha
    if attribute:
        node = m.node_tree.nodes.new("ShaderNodeVertexColor")
        node.layer_name = attribute
        m.node_tree.links.new(node.outputs["Color"], shader.inputs["Base Color"])
    return m


def add(name, points, faces, look, smooth=True):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata((np.asarray(points) * MM).tolist(), [], np.asarray(faces).tolist())
    mesh.polygons.foreach_set("use_smooth", [smooth] * len(mesh.polygons))
    mesh.materials.append(look)
    thing = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(thing)
    return thing


def cylinder(at, axis, radius, start, end, look, sides=64):
    """Capped, with a small bevel so the edges catch light."""
    bpy.ops.mesh.primitive_cylinder_add(vertices=sides, radius=radius * MM, depth=(end - start) * MM)
    thing = bpy.context.object
    turn = Vector((0, 0, 1)).rotation_difference(Vector(axis)).to_matrix().to_4x4()
    thing.matrix_world = Matrix.Translation(Vector(at + axis * (start + end) / 2) * MM) @ turn
    bevel = thing.modifiers.new("bevel", "BEVEL")
    bevel.width, bevel.segments = 0.25 * MM, 3
    thing.data.materials.append(look)
    bpy.ops.object.shade_smooth_by_angle(angle=radians(40))
    return thing


# Blue (idle) to red (at the limit), readable in greyscale too.
RAMP = np.array([[0.05, 0.12, 0.42], [0.05, 0.45, 0.62], [0.45, 0.72, 0.42], [0.95, 0.72, 0.14], [0.78, 0.09, 0.04]])

if args.stress:
    level = np.clip(data["stress"] / data["allowed"], 0, 1) * (len(RAMP) - 1)
    colors = np.stack([np.interp(level, range(len(RAMP)), RAMP[:, c]) for c in range(3)] + [np.ones(len(level))], 1)
    part = add("part", data["shell_points"], data["shell"], material("stress", (1, 1, 1), 0.0, 0.45, attribute="stress"))
    layer = part.data.color_attributes.new("stress", "FLOAT_COLOR", "POINT")
    layer.data.foreach_set("color", colors.astype(np.float32).ravel())
    bpy.context.view_layer.objects.active = part
    part.select_set(True)
    bpy.ops.object.shade_smooth_by_angle(angle=radians(30))
else:
    part = add("part", data["points"], data["faces"], material("aluminium", (0.78, 0.79, 0.80), 1.0, 0.3))

steel = material("steel", (0.10, 0.10, 0.11), 1.0, 0.35)
socket = material("socket", (0.01, 0.01, 0.01), 0.0, 0.8)
low = data["points"].min(0)
for x, y, z, i, j, k, nominal, head, length, threaded in data["bolts"]:
    at, into = np.array([x, y, z]), np.array([i, j, k])
    if threaded or not length:
        continue
    cylinder(at, into, nominal / 2, -1, length + 0.1, steel)
    cylinder(at, into, head / 2, length, length + nominal, steel)
    cylinder(at, into, nominal * 0.42, length + nominal * 0.5, length + nominal + 0.02, socket, 6)

if args.scene:
    add("base", data["base"], data["base_faces"], material("base", (0.035, 0.036, 0.04), 0.6, 0.42), smooth=False)
    load = data["points"] if args.bare else data["load"] + [0, 0, args.lift]
if args.scene and not args.bare:
    add("load", load, data["load_faces"], material("glass", (1, 0.42, 0.16), 0.0, 0.2, alpha=0.07), smooth=False)
    wire = add("edges", load, data["load_faces"], material("edges", (1, 0.42, 0.16), 0.0, 0.5), smooth=False)
    # Real edges only: merge the faces' points, drop the lines across flat faces, draw the rest as thin rods.
    import bmesh

    b = bmesh.new()
    b.from_mesh(wire.data)
    bmesh.ops.remove_doubles(b, verts=b.verts, dist=1e-5)
    bmesh.ops.dissolve_limit(b, angle_limit=radians(50), verts=b.verts, edges=b.edges)
    bmesh.ops.delete(b, geom=b.faces[:], context="FACES_ONLY")
    b.to_mesh(wire.data)
    wire.data.materials.clear()
    glow = material("glow", (0.9, 0.15, 0.02))
    glow.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = (1, 0.13, 0.01, 1)
    glow.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = 1.1
    bpy.context.view_layer.objects.active = wire
    wire.select_set(True)
    bpy.ops.object.convert(target="CURVE")
    wire.data.materials.clear()
    wire.data.materials.append(glow)
    wire.data.bevel_depth = 0.35 * MM
    wire.select_set(False)

# Camera: long lens, framed on the part.
away = data["bolts"][0, 3:5]  # the first bolt is a fixed one
view = args.view or (f"{degrees(atan2(away[1], away[0])) + 40},27" if np.linalg.norm(away) > 0.5 else "-62,32")
azimuth, elevation = (radians(float(v)) for v in view.split(","))
toward = Vector((cos(elevation) * cos(azimuth), cos(elevation) * sin(azimuth), sin(elevation)))
width, height = (int(v) for v in args.size.split("x"))
camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
camera.data.type = "ORTHO"
camera.rotation_euler = toward.to_track_quat("Z", "Y").to_euler()
points = np.array(data["points"] if not args.scene else np.vstack([data["points"], data["base"], load])) * MM
turn = np.array(camera.rotation_euler.to_matrix())
seen = points @ turn
middle = (seen.min(0) + seen.max(0)) / 2
span = seen.max(0) - seen.min(0)
camera.location = Vector(turn @ middle) + toward * 20
camera.data.ortho_scale = max(span[0], span[1] * width / height) * args.margin
scene.collection.objects.link(camera)
scene.camera = camera

# A soft studio: big key light, cool fill, warm rim, bright surroundings for the metal to reflect.
reach = float(np.linalg.norm(points.max(0) - points.min(0)))
centre = Vector((points.min(0) + points.max(0)) / 2)


def lamp(direction, size, power, color):
    light = bpy.data.lights.new("lamp", "AREA")
    light.size, light.energy, light.color = size * reach, power * reach**2, color
    thing = bpy.data.objects.new("lamp", light)
    way = (Vector((cos(azimuth), sin(azimuth), 0)) * direction[0] + Vector((-sin(azimuth), cos(azimuth), 0)) * direction[1] + Vector((0, 0, direction[2]))).normalized()
    thing.location = centre + way * 2 * reach
    thing.rotation_euler = way.to_track_quat("Z", "Y").to_euler()
    scene.collection.objects.link(thing)


lamp((0.3, -1, 1.2), 0.9, 14 if args.scene else 26, (1, 0.98, 0.95))
lamp((0.6, 1.2, 0.5), 1.2, 5 if args.scene else 9, (0.85, 0.92, 1))
lamp((-1.2, 0.3, 0.7), 0.6, 30 if args.scene else 22, (1, 0.9, 0.8))
world = bpy.data.worlds.new("world")
world.use_nodes = True
scene.world = world
nodes, links = world.node_tree.nodes, world.node_tree.links
ramp, gradient, where = nodes.new("ShaderNodeValToRGB"), nodes.new("ShaderNodeSeparateXYZ"), nodes.new("ShaderNodeTexCoord")
links.new(where.outputs["Generated"], gradient.inputs[0])
links.new(gradient.outputs["Z"], ramp.inputs[0])
ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = (0.12, 0.12, 0.13, 1), (0.9, 0.92, 0.95, 1)
links.new(ramp.outputs[0], nodes["Background"].inputs[0])
nodes["Background"].inputs[1].default_value = 0.12 if args.scene else 0.55

# A floor that only shows the shadow, so the picture sits on any page colour.
if not args.scene:
    bpy.ops.mesh.primitive_plane_add(size=50 * reach, location=(centre[0], centre[1], points[:, 2].min() - 0.002))
    bpy.context.object.is_shadow_catcher = True

scene.render.engine = "CYCLES"
scene.cycles.samples = args.samples
scene.cycles.use_denoising = True
scene.render.film_transparent = True
scene.view_settings.view_transform = "AgX" if not args.stress else "Standard"
scene.render.resolution_x, scene.render.resolution_y = width, height
scene.render.image_settings.file_format = "WEBP" if args.out.endswith(".webp") else "PNG"
scene.render.image_settings.color_mode = "RGBA"
scene.render.image_settings.quality = 88
scene.render.filepath = args.out
bpy.ops.render.render(write_still=True)
