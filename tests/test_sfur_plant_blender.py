"""Planted shell fur: strand map drawing, UV stretch and seams, pulling out,
storage, undo, and the copy made to work on.

Run with Blender --background --factory-startup --python-exit-code 1 --python
tests/test_sfur_plant_blender.py. Synthetic meshes only.
"""
import importlib
from pathlib import Path
import sys

import addon_utils
import bpy
import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO.parent))
addon_utils.enable(REPO.name, default_set=True)
load = lambda name: importlib.import_module(REPO.name + '.modules.' + name)
plant, groom, preview, sfur, pm = (load('sfur.' + n) for n in ('blender_sfur_plant', 'blender_sfur_groom', 'blender_sfur_preview', 'blender_re_sfur', 'sfur_plant_math'))
panel = bpy.context.scene.re_mdf_toolpanel
panel.activeGame = 'RE4'


def stamps(points, normal=(0, 0, 1), size=.05, length=.9, shape=pm.SINGLE, random=0, first=1):
    result = np.zeros(len(points), dtype=pm.STAMP)
    result['position'], result['normal'] = points, normal
    result['size'], result['length'], result['random'], result['shape'] = size, length, random, shape
    result['gap'] = size
    result['seed'] = np.arange(first, first + len(points))
    return result


material = bpy.data.materials.new('Fur')
material.use_nodes = True
tree = material.node_tree
tree.nodes.new('ShaderNodeGroup').name = plant.STRAND_SURFACE
tree.nodes.new('ShaderNodeTexImage').name = plant.STRANDS
curve = tree.nodes.new('ShaderNodeValue')
curve.name = 'Fur_HeightCurve'
curve.outputs[0].default_value = 2
tiling = tree.nodes.new('ShaderNodeCombineXYZ')
tiling.name = plant.TILING
collection = sfur.createSFurCollection('fur.sfur')
entry = sfur.createCurveEmpty('Shell Fur 00 (Fur)', [('~TYPE', 'RE_SFUR_ENTRY')], None, collection)
entry.re_sfur_data.materialName = 'Fur'
#Two quads of 1 x 1 m side by side. The left one is stretched in the UV map, and they are apart there.
mesh = bpy.data.meshes.new('Two')
mesh.from_pydata([(x, y, 0) for y in (0, 1) for x in (-1, 0, 1)], [], [(0, 1, 4, 3), (1, 2, 5, 4)])
mesh.uv_layers.new(name='UVMap0').data.foreach_set('uv', [0, .5, .5, .5, .5, .75, 0, .75, .55, 0, .95, 0, .95, .4, .55, .4])
mesh.materials.append(material)
obj = bpy.data.objects.new('Two', mesh)
meshes = bpy.data.collections.new('x.mesh')
meshes['~TYPE'] = 'RE_MESH_COLLECTION'
bpy.context.scene.collection.children.link(meshes)
meshes.objects.link(obj)
panel.meshCollection = meshes
bpy.context.view_layer.objects.active = obj
obj.select_set(True)
mesh[plant.SIZE] = 512


def alpha(plants):
    return plants.map.texels[:, 3].reshape(512, 512)


def extent(mask):
    y, x = np.nonzero(mask)
    return x.max() - x.min() + 1, y.max() - y.min() + 1, x.mean(), y.mean()


plant.write_stamps(mesh, stamps([(-.5, .5, 0)], size=.2))
plants = plant.get_map(obj)
width, height, x, y = extent(alpha(plants) > 0)
#0.2 m is 51 texels across and 26 up on the stretched quad.
assert abs(width - 51) <= 2 and abs(height - 26) <= 2, (width, height)
assert abs(x - 127.5) < 1 and abs(y - 319.5) < 1, (x, y)
a = alpha(plants)
assert np.isclose(1 - (1 - a.max()) ** 2, .9, atol=.05)
image = plant.plant_image(mesh)
stored = np.empty(512 * 512 * 4, 'f')
image.pixels.foreach_get(stored)
assert np.allclose(stored, plants.map.texels.ravel(), atol=1 / 255) and tree.nodes[plant.STRANDS].image == image
print('PASS a hair is round on the surface and has the asked height')

red = plants.map.texels[:, 0].reshape(512, 512)
green = plants.map.texels[:, 1].reshape(512, 512)
assert red[319, 145] > .6 > .4 > red[319, 110] and green[328, 127] > .6 > .4 > green[311, 127]
print('PASS the strand normals point away from the hair')

plant.write_stamps(mesh, stamps([(0, .5, 0)], size=.2, first=2))
a = alpha(plant.get_map(obj))
left, right = a[:, :270] > 0, a[:, 270:] > 0
assert left.any() and right.any() and not (a[330:, 60:200] > 0).any()
assert abs(extent(left)[0] - 26 - pm.MARGIN) <= 2 and abs(extent(right)[0] - 20 - pm.MARGIN) <= 2, (extent(left), extent(right))
print('PASS a hair on a UV seam is drawn on both sides')

back = stamps([(.5, .5, 0)], normal=(0, 0, -1), size=.2, first=3)
plant.write_stamps(mesh, back)
assert not alpha(plant.get_map(obj)).any()
print('PASS the other side of a sheet is not touched')

#--- pulling out ------------------------------------------------------------------
rng = np.random.default_rng(3)
points = np.column_stack((rng.uniform(-1, 1, 300), rng.uniform(0, 1, 300), np.zeros(300)))
many = stamps(points, size=.03, shape=pm.TUFT, random=.4, first=10)
many['shape'][::3], many['shape'][1::3] = pm.SINGLE, pm.DOWN
plant.write_stamps(mesh, many)
full = plant.get_map(obj).map.texels.copy()
rows = np.flatnonzero(np.linalg.norm(points - (.4, .5, 0), axis=1) < .25)
plants = plant.get_map(obj)
plants.remove(rows)
plants.redraw()
partial = plants.map.texels.copy()
left = np.delete(many, rows)
plants.map.clear()
plants.stamps = many[:0]
plants.match(left)
assert len(rows) > 5 and not np.allclose(full, partial)
assert np.allclose(partial[:, 3], plants.map.texels[:, 3], atol=1e-6)
print('PASS pulling out leaves the same picture as planting the rest')
plants.match(many)
plants.redraw()
assert np.allclose(plants.map.texels[:, 3], full[:, 3], atol=1e-6) and np.array_equal(plants.stamps['seed'], many['seed'])
print('PASS going back to earlier stamps, as undo does, restores the picture')

placed = pm.scatter(rng.random((400, 3)) * (1, 1, 0), .1, np.array([[.5, .5, 0]]), np.array([.3]))
assert 30 < len(placed) < 116
print('PASS plants keep their distance')

#--- modes ------------------------------------------------------------------------
settings = bpy.context.scene.re_sfur_groom
settings.plantSize, settings.plantGap = 30, 1


def paint(mode, shape, repeat=8):
    """One stroke that stays at the middle of the right quad."""
    settings.plantMode, settings.plantShape = mode, shape
    stroke = plant.PlantStroke(obj, None)
    for _ in range(repeat):
        points = np.column_stack((rng.uniform(.3, .7, 200), rng.uniform(.3, .7, 200), np.zeros(200)))
        points = points[np.linalg.norm(points - (.5, .5, 0), axis=1) < .2]
        stroke.place(settings, np.array((.5, .5, 0)), .2, points, np.tile((0, 0, 1.), (len(points), 1)))
    stroke.update_shells()
    stroke.store()
    return plant.read_stamps(mesh)


far = stamps([(-.5, .5, 0)], size=.04, first=9000)
plant.write_stamps(mesh, far)
first = paint('FILL', 'SINGLE')
again = paint('FILL', 'SINGLE')
assert len(first) > 30 and len(again) <= len(first) * 1.1 and np.array_equal(again[:len(first)]['seed'], first['seed'])
added = paint('ADD', 'SINGLE')
count = len(added) - len(again)
assert len(first) * .7 < count < len(first) * 1.3, (len(first), count)
distance = np.linalg.norm(added['position'][-count:, None] - added['position'][None, -count:], axis=2)
assert distance[~np.eye(count, dtype=bool)].min() > .0299
replaced = paint('REPLACE', 'TUFT')
assert (replaced['shape'][1:] == pm.TUFT).all() and replaced['seed'][0] == 9000 and len(replaced) > 3
picture = plant.get_map(obj).map.texels[:, 3].copy()
plants = plant.get_map(obj)
plants.map.clear()
plants.stamps = many[:0]
plants.match(replaced)
assert np.allclose(picture, plants.map.texels[:, 3], atol=1e-6)
stroke = plant.PlantStroke(obj, None)
stroke.place(settings, np.array((.5, .5, 0)), .2, np.array([(.5, .5, 0.)]), np.array([(0, 0, 1.)]))
stroke.restore()
assert np.array_equal(np.sort(plants.stamps['seed']), np.sort(replaced['seed'])) and np.allclose(picture, plants.map.texels[:, 3], atol=1e-6)
print('PASS filling keeps what is there, adding gives one layer per stroke, replacing swaps the plants')

#--- mask -------------------------------------------------------------------------
#The right quad covers u .55 to .95: black below x .43, a quarter gray up to .57, white from there.
mask = bpy.data.images.new('mask', 400, 100)
mask.colorspace_settings.name = 'sRGB'
x = ((np.arange(400) + .5) / 400 - .55) / .4
rows = np.ones((100, 400, 4), dtype='f')
rows[..., :3] = np.where(x < .43, 0, np.where(x < .57, .25, 1))[None, :, None]
mask.pixels.foreach_set(rows.ravel())
settings.plantMask = mask
settings.plantSize = 10
dark = stamps([(.35, .5, 0)], size=.01, first=9500)
plant.write_stamps(mesh, np.concatenate((far, dark)))
grown = paint('FILL', 'SINGLE', 60)[2:]['position'][:, 0]
black, gray, white = (np.count_nonzero((grown > a) & (grown < b)) for a, b in ((-9, .425), (.44, .56), (.58, .70)))
assert black == 0 and white > 60 and .15 < gray / white < .45, (black, gray, white)
more = paint('FILL', 'SINGLE', 60)[2:]['position'][:, 0]
assert np.count_nonzero((more > .44) & (more < .56)) < gray * 1.4
print('PASS the mask keeps black bare and gray thin, also after brushing again', (black, gray, white))
swapped = paint('REPLACE', 'TUFT')
assert set(swapped['seed'][swapped['shape'] == pm.SINGLE]) == {9000, 9500}
settings.plantMaskInvert = True
plant.write_stamps(mesh, far)
grown = paint('FILL', 'SINGLE', 20)[1:]['position'][:, 0]
assert np.count_nonzero(grown < .42) > 30 and not np.count_nonzero(grown > .58)
settings.plantMaskInvert = False
stroke = plant.PlantStroke(obj, None)
stroke.pull(np.array((.5, .5, 0)), .3)
assert stroke.plants.stamps['seed'].tolist() == [9000]
stroke.restore()
print('PASS replacing leaves black alone, the mask can be inverted, pulling out ignores it')
bpy.data.images.remove(mask)
assert settings.plantMask is None
plant.write_stamps(mesh, replaced)
plant.get_map(obj)
settings.plantSize = 30

#--- working copy -----------------------------------------------------------------
del mesh[plant.SIZE], mesh[plant.STAMPS], mesh[plant.IMAGE]
plant._maps.clear()
mdf = bpy.data.objects.new('Material 00 (Fur)', None)
mdf['~TYPE'] = 'RE_MDF_MATERIAL'
bpy.context.scene.collection.objects.link(mdf)
mdf.re_mdf_material.materialName, mdf.re_mdf_material.linkedMaterial = 'Fur', material
value = mdf.re_mdf_material.propertyList_items.add()
value.prop_name, value.data_type, value.float_vector_value = plant.TILING, 'VEC4', (8.5, 3.6, 0, 0)
obj.name = 'Group_0_Sub_4__Fur'
assert bpy.ops.re_sfur.start_planting(mode='STRANDS', size='1024') == {'FINISHED'}
new = bpy.data.objects.get('Group_0_Sub_5__Fur_Planted')
assert new and new.data != mesh and plant.is_planted(new.data) and not plant.is_planted(mesh)
twin = new.material_slots[0].material
assert twin.name == 'Fur_Planted' and obj.material_slots[0].material == material and obj.hide_get()
entries = groom.fur_entries(bpy.context)
assert groom.fur_slots(new, entries)[0].re_sfur_data.materialName == 'Fur_Planted' and groom.fur_slots(obj, entries)[0] == entry
copy = next(o for o in bpy.data.objects if o.get('~TYPE') == 'RE_MDF_MATERIAL' and o != mdf)
assert copy.re_mdf_material.linkedMaterial == twin and copy.re_mdf_material.materialName == 'Fur_Planted'
assert tuple(copy.re_mdf_material.propertyList_items[0].float_vector_value) == (1, 1, 0, 0)
assert np.allclose(value.float_vector_value, (8.5, 3.6, 0, 0))
assert twin.node_tree.nodes[plant.STRANDS].image == plant.plant_image(new.data) != material.node_tree.nodes[plant.STRANDS].image
pixels = np.empty(1024 * 1024 * 4, 'f')
plant.plant_image(new.data).pixels.foreach_get(pixels)
assert not pixels[3::4].any()
print('PASS planting starts bare on a copy with its own material, and the original stays')

#--- stored in the file -----------------------------------------------------------
plant.write_stamps(new.data, stamps([(.5, .5, 0)], size=.1))
import os, tempfile
with tempfile.TemporaryDirectory() as folder:
    file = os.path.join(folder, 'x.blend')
    bpy.ops.wm.save_as_mainfile(filepath=file)
    bpy.ops.wm.open_mainfile(filepath=file)
    plant.sync()
    new = bpy.data.objects['Group_0_Sub_5__Fur_Planted']
    plant.plant_image(new.data).pixels.foreach_get(pixels)
    assert .8 > pixels[3::4].max() > .6 and new.material_slots[0].material.node_tree.nodes[plant.STRANDS].image == plant.plant_image(new.data)
print('PASS the strands come back after saving and loading')

addon_utils.disable(REPO.name)
addon_utils.enable(REPO.name)
print('ALL PASSED')
