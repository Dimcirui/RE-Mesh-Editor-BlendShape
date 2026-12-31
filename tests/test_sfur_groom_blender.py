"""Comb tool for shell fur: stroke math, storage, posed and mirrored objects,
preview texture convention, registration.

Run with Blender --background --factory-startup --python-exit-code 1 --python
tests/test_sfur_groom_blender.py. Synthetic meshes only.
"""
import importlib
from pathlib import Path
import sys
import tempfile

import addon_utils
import bpy
import numpy as np
from mathutils import Matrix

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO.parent))
addon_utils.enable(REPO.name, default_set=True)
groom = importlib.import_module(REPO.name + '.modules.sfur.blender_sfur_groom')
gm = importlib.import_module(REPO.name + '.modules.sfur.sfur_groom_math')
pm = importlib.import_module(REPO.name + '.modules.sfur.sfur_preview_math')


def surface(obj):
    bpy.context.view_layer.update()
    groom.clear_surface()
    return groom.get_surface(obj, bpy.context)


def dab(s, center, drag, view, radius=.5, strength=1., lean=.7, travel=10):
    index, coords = gm.comb(s.coords, s.position, s.normal, *s.frame, np.array(center, float), radius,
        np.array(drag, float), np.array(view, float), strength, lean, travel)
    s.coords[index] = coords
    s.has_direction = True
    return index


def world_vectors(s):
    return gm.from_frame(s.coords, *s.frame)


def grid(name='Fur'):
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=20, y_subdivisions=20, size=2)
    obj = bpy.context.active_object
    obj.name = name
    obj.data.materials.append(bpy.data.materials['Fur'])
    return obj


bpy.data.materials.new('Fur')
sfur = importlib.import_module(REPO.name + '.modules.sfur.blender_re_sfur')
collection = sfur.createSFurCollection('fur.sfur')
entry = sfur.createCurveEmpty('Shell Fur 00 (Fur)', [('~TYPE', 'RE_SFUR_ENTRY')], None, collection)
entry.re_sfur_data.materialName = 'Fur'
entry.re_sfur_data.groomingTexturePath = ''
down = (0, 0, -1)
obj = grid()
s = surface(obj)
index = dab(s, (0, 0, 0), (1, 0, 0), down)
vectors = world_vectors(s)
middle = np.argmin(np.linalg.norm(s.position, axis=1))
assert np.allclose(vectors[middle], (.7, 0, 0), atol=1e-3), vectors[middle]
outside = np.setdiff1d(np.arange(len(vectors)), index)
assert len(index) and len(outside) and not vectors[outside].any()
print('PASS the stroke direction and lean reach the vertices under the brush only')

one, many = surface(obj), surface(obj)
dab(one, (0, 0, 0), (0, 1, 0), down, strength=.3, travel=1)
for _ in range(10):
    dab(many, (0, 0, 0), (0, 1, 0), down, strength=.3, travel=.1)
assert np.allclose(one.coords, many.coords)
print('PASS the result does not depend on the number of steps')

s = surface(obj)
assert not len(dab(s, (0, 0, 0), (1, 0, 0), (0, 0, 1)))
print('PASS surfaces facing away are left alone')

s = surface(obj)
dab(s, (0, 0, 0), (1, 1, 0), down)
before = world_vectors(s)
s.write(obj.data)
assert np.allclose(world_vectors(surface(obj)), before, atol=1e-5)
print('PASS the direction is stored on the mesh and read back')

#The stored vector turns with the object and with a posed armature.
rotation = np.array(Matrix.Rotation(1.1, 3, (1, 2, 3)))
obj.matrix_world = Matrix.Rotation(1.1, 4, (1, 2, 3))
assert np.allclose(world_vectors(surface(obj)), before @ rotation.T, atol=1e-5)
obj.matrix_world = Matrix.Identity(4)
arm = bpy.data.objects.new('Arm', bpy.data.armatures.new('Arm'))
bpy.context.scene.collection.objects.link(arm)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode='EDIT')
bone = arm.data.edit_bones.new('Bone')
bone.head, bone.tail = (0, 0, 0), (0, 1, 0)
bpy.ops.object.mode_set(mode='OBJECT')
obj.vertex_groups.new(name='Bone').add(range(len(obj.data.vertices)), 1, 'REPLACE')
obj.modifiers.new('Armature', 'ARMATURE').object = arm
arm.pose.bones['Bone'].matrix_basis = Matrix.Rotation(1.1, 4, (1, 2, 3))
s = surface(obj)
posed = np.array(arm.pose.bones['Bone'].matrix @ arm.data.bones['Bone'].matrix_local.inverted())[:3, :3]
assert np.allclose(world_vectors(s), before @ posed.T, atol=1e-4)
s.write(obj.data)
obj.modifiers.clear()
assert np.allclose(world_vectors(surface(obj)), before, atol=1e-4)
print('PASS combing a rotated or posed mesh stores the rest direction')

mirrored = grid('Mirrored')
mirrored.matrix_world = Matrix.Diagonal((-2, 1, 1, 1))
s = surface(mirrored)
assert s.normal[0][2] > .99
dab(s, (0, 0, 0), (1, 0, 0), down)
middle = np.argmin(np.linalg.norm(s.position, axis=1))
assert np.allclose(world_vectors(s)[middle], (.7, 0, 0), atol=1e-3)
s.write(mirrored.data)
assert groom.read_groom(mirrored.data)[middle][0] < -.6
print('PASS mirrored objects')

#Lines and preview shells must agree on what a vector means.
mesh = obj.data
s = surface(obj)
rng = np.random.default_rng(1)
s.coords = rng.uniform(-.6, .6, s.coords.shape)
tangent, bitangent = s.frame
rg = np.concatenate(((s.coords + 1) / 2, np.ones((len(s.coords), 1))), axis=1)
flow = np.full_like(rg, 128 / 255)
shells = pm.generate_shells(s.position, s.normal, tangent, bitangent, rg, flow, 1, 1, 1, 1, 0, 0, 0)
shell_direction = gm.normalize(shells[0][0] - s.position)
points, colors = groom.line_data(s, 1)
assert np.allclose(shell_direction, gm.normalize((points[1::2] - points[::2]).astype(float)), atol=1e-3)
print('PASS direction lines match the shell direction of the preview')

obj.modifiers.new('Subdivision', 'SUBSURF')
try:
    surface(obj)
except ValueError:
    print('PASS a modifier that changes the vertex count is reported')
else:
    raise AssertionError('vertex count mismatch accepted')

#Only faces with a fur material can be combed.
skin = grid('Skin')
skin.data.materials.clear()
skin.data.materials.append(bpy.data.materials.new('Skin'))
try:
    surface(skin)
except ValueError:
    pass
else:
    raise AssertionError('a mesh without fur was accepted')
skin.data.materials.append(bpy.data.materials['Fur'])
for face in skin.data.polygons:
    face.material_index = int(face.center.x > 0)
s = surface(skin)
index = dab(s, (0, 0, 0), (0, 1, 0), down)
assert (s.position[s.fur][:, 0] > -1e-6).all() and s.fur.sum() < len(s.fur)
index, coords = gm.comb(s.coords, s.position, s.normal, *s.frame, np.zeros(3), .5, np.array((0, 1., 0)), np.array(down, float), 1., .7, 1, s.fur)
assert len(index) and s.fur[index].all()
entries = groom.fur_entries(bpy.context)
assert groom.is_fur(skin, entries) and list(groom.fur_slots(skin, entries)) == [1]
print('PASS only fur faces are combed')

#Combing starts from the grooming texture, and the texture and the preview agree.
texture = bpy.data.images.new('Groom', 4, 4)
texture.colorspace_settings.name = 'Non-Color'
texture.pixels[:] = [.8, .4, 1, 1] * 16
file = Path(tempfile.mkdtemp()) / 'groom.png'
texture.filepath_raw, texture.file_format = str(file), 'PNG'
texture.save()
entry.re_sfur_data.groomingTexturePath = str(file)
textured = grid('Textured')
textured.data.polygons.foreach_set('use_smooth', [True] * len(textured.data.polygons))
s = surface(textured)
assert s.warning is None, s.warning
#UV of the grid follows XY; green above 0.5 points along +V.
assert np.allclose(world_vectors(s), (.6, -.2, 0), atol=.01), world_vectors(s)[0]
file.unlink(); file.parent.rmdir()
entry.re_sfur_data.groomingTexturePath = 'not/there.tex'
s = surface(textured)
assert s.warning and not s.coords.any()
print('PASS combing starts from the grooming texture')

#--- length ---------------------------------------------------------------------
def under(s, center, radius=.5, view=down):
    index, weight, _ = gm.brush_vertices(s.position, s.normal, np.array(center, float), radius, np.array(view, float), s.fur)
    return index, weight


entry.re_sfur_data.groomingTexturePath = ''
s_obj = grid('Length')
s = surface(s_obj)
assert (s.lengths == 1).all() and not s.has_length
index, weight = under(s, (0, 0, 0))
line = groom.Stroke(s_obj, s)
line.set(index, lengths=gm.change_length(s.lengths, index, weight, 1, 1, False))
assert not line.changed and not s.has_length
for _ in range(20):
    line.set(index, lengths=gm.change_length(s.lengths, index, weight, 1, 1, True))
middle = np.argmin(np.linalg.norm(s.position, axis=1))
outside = np.setdiff1d(np.arange(len(s.lengths)), index)
assert s.lengths[middle] == 0 and (s.lengths[outside] == 1).all() and not s.has_direction
s.write(s_obj.data)
assert s_obj.data.attributes.get(groom.ATTRIBUTE) is None and groom.is_painted(s_obj.data)
again = surface(s_obj)
assert again.has_length and np.allclose(again.lengths, s.lengths)
points, colors = groom.line_data(again, 1)
size = np.linalg.norm(points[1::2] - points[::2], axis=1) / again.edge_length
assert np.isclose(size[middle], .15, atol=1e-3) and np.isclose(size[outside[0]], 1, atol=1e-3)
assert np.allclose(colors[2 * middle + 1, :3], (1, .1, .1))
grow = groom.Stroke(s_obj, again)
for _ in range(20):
    grow.set(index, lengths=gm.change_length(again.lengths, index, weight, 1, 1, False))
assert np.isclose(again.lengths[middle], 1)
grow.restore()
assert np.allclose(again.lengths, s.lengths) and again.has_length
print('PASS fur is shortened to none, grows back, and only the brushed value is stored')

bpy.ops.object.select_all(action='DESELECT')
s_obj.select_set(True)
bpy.context.view_layer.objects.active = s_obj
assert bpy.ops.re_sfur.clear_comb() == {'FINISHED'} and not groom.is_painted(s_obj.data)
print('PASS discarding removes the length')

#--- smooth ---------------------------------------------------------------------
def smoothed(s, passes):
    index = np.flatnonzero(s.fur)
    for _ in range(passes):
        s.coords[index], s.lengths[index] = gm.smooth(s.coords, s.lengths, s.normal, *s.frame, index, np.ones(len(index)), *s.smooth_pairs())


#Two halves with separate vertices along x = 0, combed in opposite directions.
seam = grid('Seam')
bpy.ops.object.select_all(action='DESELECT')
seam.select_set(True)
bpy.context.view_layer.objects.active = seam
for edge in seam.data.edges:
    edge.use_seam = all(abs(seam.data.vertices[v].co.x) < 1e-5 for v in edge.vertices)
count = len(seam.data.vertices)
modifier = seam.modifiers.new('Split', 'EDGE_SPLIT')
modifier.use_edge_angle = False
seam.data.attributes.new('sharp_edge', 'BOOLEAN', 'EDGE').data.foreach_set('value', [e.use_seam for e in seam.data.edges])
bpy.ops.object.modifier_apply(modifier='Split')
assert len(seam.data.vertices) > count
s = surface(seam)
centre = np.array([np.mean([seam.data.vertices[v].co.x for p in seam.data.polygons if i in p.vertices for v in p.vertices]) for i in range(len(s.position))])
s.coords = gm.to_frame(np.where(centre[:, None] < 0, (-.6, .3, 0), (.6, .3, 0)), *s.frame)
s.lengths = np.where(centre < 0, .2, 1.)
smoothed(s, 5)
vectors, on = world_vectors(s), np.abs(s.position[:, 0]) < 1e-5
assert np.allclose(vectors[on], (0, .3, 0), atol=1e-3), vectors[on][:3]
assert np.allclose(s.lengths[on], .6, atol=1e-3)
steps = np.abs(np.diff([vectors[np.abs(s.position[:, 0] - x) < 1e-3, 0].mean() for x in sorted(set(s.position[:, 0].round(4)))]))
assert steps.max() < .35, steps.max()
print('PASS smoothing evens out direction and length across a UV seam')

#On a closed curved surface the lean stays.
bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=1, depth=2, end_fill_type='NOTHING')
tube = bpy.context.active_object
tube.data.materials.append(bpy.data.materials['Fur'])
tube.data.polygons.foreach_set('use_smooth', [True] * len(tube.data.polygons))
s = surface(tube)
around = np.cross((0, 0, 1), s.normal) * .7
s.coords = gm.to_frame(around, *s.frame)
smoothed(s, 100)
assert np.allclose(world_vectors(s), around, atol=1e-3)
print('PASS smoothing keeps even fur on a curved surface')

#The mesh choice follows the selection: fur meshes, SFur entries, nothing.
def chosen(*selected):
    bpy.ops.object.select_all(action='DESELECT')
    for o in selected:
        o.select_set(True)
    bpy.context.view_layer.objects.active = selected[0] if selected else None
    groom_entries = groom.fur_entries(bpy.context)
    return groom.selected_fur(bpy.context, groom.fur_meshes(bpy.context, groom_entries))


bpy.data.materials.new('Tail')
tail = grid('Tail')
tail.data.materials.clear()
tail.data.materials.append(bpy.data.materials['Tail'])
other = sfur.createCurveEmpty('Shell Fur 01 (Tail)', [('~TYPE', 'RE_SFUR_ENTRY')], None, collection)
other.re_sfur_data.materialName = 'Tail'
plain = grid('Plain')
plain.data.materials.clear()
assert chosen(other) == [tail] and chosen(tail) == [tail] and chosen() == [] and chosen(plain) == []
assert set(chosen(tail, skin, plain)) == {tail, skin}
settings = bpy.context.scene.re_sfur_groom
item = settings.groomTargets.add()
item.name = 'Tail'
assert groom.comb_targets(bpy.context, refresh=True) == [tail]
settings.groomTargets.clear()
every = groom.comb_targets(bpy.context, refresh=True)
assert tail in every and skin in every and plain not in every
print('PASS the meshes to comb follow the selection')

chosen(plain)
plain.data.materials.append(bpy.data.materials.new('New Fur'))
assert bpy.ops.re_sfur.setup_mesh() == {'FINISHED'}
assert groom.is_fur(plain, groom.fur_entries(bpy.context))
print('PASS a mesh gets a shell fur entry from its material')

addon_utils.disable(REPO.name)
assert not hasattr(bpy.types.Scene, 're_sfur_groom')
addon_utils.enable(REPO.name)
assert hasattr(bpy.types.Scene, 're_sfur_groom')
print('PASS the tool unregisters and registers again')
print('ALL PASSED')
