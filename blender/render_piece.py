"""Picture of a compiled piece. Display only: Blender sees the STL mesh, all measuring stays on the STEP body.

blender -b -P blender/render_piece.py -- out/part.stl out/part.png [aluminium|steel|brass|plastic|wood]
"""
import math
import sys

import bpy
from mathutils import Vector

src, dst, look = (sys.argv[sys.argv.index("--") + 1:] + ["aluminium"])[:3]
LOOKS = {"aluminium": ((0.80, 0.81, 0.83), 1.0, 0.32), "steel": ((0.50, 0.52, 0.55), 1.0, 0.30),
         "brass": ((0.80, 0.58, 0.25), 1.0, 0.28), "plastic": ((0.10, 0.30, 0.65), 0.0, 0.45), "wood": ((0.72, 0.50, 0.28), 0.0, 0.6)}
colour, metallic, rough = LOOKS[look]

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.stl_import(filepath=src)
ob = bpy.context.selected_objects[0]
size = ob.dimensions.length
ob.scale = [2.75 / size] * 3          # every piece fills the same picture
bpy.context.view_layer.update()
box = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
mid = sum(box, Vector()) / 8
low = min(c.z for c in box)
bpy.ops.object.select_all(action="DESELECT")
ob.select_set(True)
bpy.context.view_layer.objects.active = ob
bpy.ops.object.shade_smooth_by_angle(angle=math.radians(25))

mat = bpy.data.materials.new("piece")
mat.use_nodes = True
n = mat.node_tree.nodes["Principled BSDF"].inputs
n["Base Color"].default_value = (*colour, 1)
n["Metallic"].default_value = metallic
n["Roughness"].default_value = rough
ob.data.materials.append(mat)

bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 0, low))
floor = bpy.data.materials.new("floor")
floor.use_nodes = True
floor.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.75, 0.76, 0.78, 1)
bpy.context.object.data.materials.append(floor)


def look_at(o, target):
    o.rotation_euler = (target - o.location).to_track_quat("-Z", "Y").to_euler()


for loc, power, extent in (((3, -4, 5), 230, 2.5), ((-5, -2, 3), 60, 3), ((1, 5, 4), 200, 3)):
    light = bpy.data.objects.new("light", bpy.data.lights.new("light", "AREA"))
    light.data.energy, light.data.size = power, extent
    light.location = mid + Vector(loc)
    look_at(light, mid)
    bpy.context.collection.objects.link(light)

world = bpy.data.worlds.new("w")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.85, 0.88, 0.92, 1)
world.node_tree.nodes["Background"].inputs[1].default_value = 0.3
sc = bpy.context.scene
sc.world = world
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
cam.data.lens = 60
cam.location = mid + Vector((3.4, -4.6, 3.6))
look_at(cam, mid)
bpy.context.collection.objects.link(cam)
sc.camera = cam
sc.render.engine = "CYCLES"
sc.cycles.samples = 64
sc.cycles.use_denoising = True
sc.render.resolution_x, sc.render.resolution_y = 1200, 900
sc.view_settings.view_transform = "AgX"
sc.render.filepath = dst
bpy.ops.render.render(write_still=True)
