"""Fur mask: gray as gaps, base pictures, painting on the surface, undo, saving,
and the baked alpha map.

Run with Blender --background --factory-startup --python-exit-code 1 --python
tests/test_sfur_mask_blender.py. Uses the bundled RE4 preset, no game files.
"""
import importlib
import os
from pathlib import Path
import sys
import tempfile

import addon_utils
import bpy
import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO.parent))
addon_utils.enable(REPO.name, default_set=True)
load = lambda name: importlib.import_module(REPO.name + '.modules.' + name)
plant, tile, mask, bake, create, mm = (load('sfur.' + n) for n in ('blender_sfur_plant', 'blender_sfur_tile', 'blender_sfur_mask', 'blender_sfur_bake', 'blender_sfur_create', 'sfur_mask_math'))

for gray in (0, .1, .25, .5, .75, 1):
    kept = mm.cut(np.full(512 * 512, gray, 'f'))
    share = kept.mean()
    assert abs(share - np.clip((gray - .05) / .9, 0, 1) ** 2) < .01, (gray, share)
    if 0 < gray < 1:
        spread = kept.reshape(32, 16, 32, 16).mean(axis=(1, 3)).std()
        assert spread < np.sqrt(share * (1 - share)) / 16 * 1.1, (gray, spread)
print('PASS gray thins fur out evenly')

#Thin rings, five texels apart in the picture. What the game keeps is compared with the picture itself.
bilinear = load('sfur.sfur_preview_math').bilinear_repeat
axis = np.arange(2000) + .5
rings = np.clip(.5 + 1.2 * np.sin(np.hypot(axis - 1000, axis[:, None] - 1000) * 2 * np.pi / 10), 0, 1).astype('f')
rings[np.hypot(axis - 1000, axis[:, None] - 1000) > 100] = 0
place = np.stack(np.meshgrid(np.linspace(.45, .55, 700), np.linspace(.45, .55, 700)), axis=-1).reshape(-1, 2)
kept = lambda picture: bilinear(picture, place)[:, 0] > .5
right = kept(rings[..., None])
for size, limit in ((2048, .06), (1024, .25)):
    made = mm.cut(mm.resize(rings[..., None], size).ravel()).reshape(size, size, 1)
    assert (kept(made) != right).sum() < right.sum() * limit, (size, (kept(made) != right).sum() / right.sum())
some = np.arange(0, size * size, 7)
assert np.array_equal(mm.cut(mm.resize(rings[..., None], size).ravel(), some), made.ravel()[some])
print('PASS small drawings keep their outlines')

layer = mm.Layer(64)
texels = np.arange(100)
base = np.ones(64 * 64, 'f')
for _ in range(3):
    layer.paint(texels, np.full(100, .5, 'f'), 0.)
assert np.allclose(layer.over(base)[:100], .5) and np.allclose(layer.over(base)[100:], 1)
layer.begin()
layer.paint(texels, np.full(100, .5, 'f'), 0.)
assert np.allclose(layer.over(base)[:100], .25)
layer.undo_stroke()
assert np.allclose(layer.over(base)[:100], .5)
again = mm.Layer.unpack(layer.pack(), 64)
assert np.allclose(again.over(base), layer.over(base), atol=.01)
assert np.allclose(mm.Layer.unpack(layer.pack(), 128).over(np.ones(128 * 128, 'f')).mean(), layer.over(base).mean(), atol=.01)
print('PASS one stroke does not add up, the next one does, and the layer is stored')

#--- on a mesh ----------------------------------------------------------------------
folder = tempfile.TemporaryDirectory()
bpy.context.preferences.addons[REPO.name].preferences.textureCachePath = folder.name
panel = bpy.context.scene.re_mdf_toolpanel
panel.activeGame = 'RE4'
meshes = bpy.data.collections.new('body.mesh')
meshes['~TYPE'] = 'RE_MESH_COLLECTION'
bpy.context.scene.collection.children.link(meshes)
bpy.ops.mesh.primitive_grid_add(x_subdivisions=10, y_subdivisions=10, size=.2)
obj = bpy.context.active_object
obj.name = 'Group_0_Sub_3__Cloth'
obj.users_collection[0].objects.unlink(obj)
meshes.objects.link(obj)
obj.data.materials.append(bpy.data.materials.new('Cloth'))
assert bpy.ops.re_sfur.setup_mesh(template='PRESET:Shell Fur.json', sfur=create.NEW, use_copy=True) == {'FINISHED'}
new = bpy.context.active_object
material = tile.fur_material(new)
settings, brush = material.re_sfur_mask, bpy.context.scene.re_sfur_groom
owner = next(o for o in bpy.data.objects if o.get('~TYPE') == 'RE_MDF_MATERIAL' and o.re_mdf_material.materialName == 'Cloth_Fur')
node = lambda: bpy.data.materials['Cloth_Fur'].node_tree.nodes[mask.SLOT]
original = node().image


def red(image, channel=0):
    values = np.empty(image.size[0] * image.size[1] * 4, 'f')
    image.pixels.foreach_get(values)
    return values.reshape(image.size[1], image.size[0], 4)[..., channel]


#Occlusion that has to survive.
image = bpy.data.images.new('atoc', 64, 64, alpha=True)
image.colorspace_settings.name, image.alpha_mode = 'Non-Color', 'CHANNEL_PACKED'
pixels = np.ones((64, 64, 4), 'f')
pixels[..., 2] = np.linspace(.2, .8, 64)[None]
image.pixels.foreach_set(pixels.ravel())
node().image = image
assert not settings.use and bpy.ops.re_sfur.paint_mask() == {'FINISHED'}
assert settings.use and settings.source == image and node().image == settings.result and red(settings.result).min() == 1
assert brush.groomBrush == 'MASK' and brush.maskPaint == 'BARE'
assert np.allclose(red(settings.result, 2)[:, 20:-20], np.linspace(.2, .8, 1024)[None, 20:-20], atol=.02)
clones = [m for m in bpy.data.materials if m.get('re_sfur_material_source') == material]
assert clones and all(m.node_tree.nodes[mask.SLOT].image == settings.result for m in clones)
print('PASS the mask starts white and keeps the other channels')


def stroke(points, radius=.03, strength=1., target=0., cancel=False):
    s = mask.MaskStroke(new, None)
    for point in points:
        s.paint(np.array(point, float), np.array((0, 0, 1.)), radius, strength, target)
        s.update_shells()
    assert s.changed
    s.restore() if cancel else s.store()


#The grid spans -0.1..0.1 m on the whole UV square: 0.03 m are 154 texels.
stroke([(.05, 0, 0)])
r = red(settings.result)
y, x = np.nonzero(r < .5)
assert abs(x.mean() - 767) < 3 and abs(y.mean() - 511) < 3 and 200 < np.ptp(x) < 308 and abs(np.ptp(x) - np.ptp(y)) < 12, (x.mean(), y.mean(), np.ptp(x))
assert r[512, 768 - 70:768 + 70].max() == 0
painted = r.copy()
stroke([(-.05, 0, 0)], cancel=True)
assert np.array_equal(red(settings.result), painted)
stroke([(.05, 0, 0)], target=1.)
assert red(settings.result)[512, 768 - 70:768 + 70].min() == 1
stroke([(.05, 0, 0)])
stroke([(-.05, 0, 0)], strength=.5)
assert .15 < red(settings.result)[480:544, 256 - 32:256 + 32].mean() < .35
print('PASS painting on the surface removes, regrows and thins fur; cancelling restores it')

#The painting stays when the base changes.
half = bpy.data.images.new('half', 300, 100)
pixels = np.ones((100, 300, 4), 'f')
pixels[:, :150, :3] = 0
half.pixels.foreach_set(pixels.ravel())
settings.image = half
settings.base = 'IMAGE'
r = red(settings.result)
assert r[:, 10:120].max() == 0 and r[:, 560:600].min() == 1 and r[512, 768] == 0
settings.invert = True
r = red(settings.result)
assert r[:, 10:60].min() == 1 and r[:, 960:1010].max() == 0
settings.invert = False
large = bpy.data.images.new('large', 2000, 8)
settings.image = large
assert settings.size == '2048' and settings.result.size[0] == 2048
settings.size = '1024'
settings.image = half
assert settings.size == '1024'
settings.base = 'BLACK'
assert red(settings.result)[900:].max() == 0
settings.base = 'WHITE'
settings.size = '512'
assert settings.result.size[0] == 512 and red(settings.result)[256, 384] == 0 and red(settings.result)[450:].min() == 1
settings.size = '1024'
settings.use = False
assert node().image == image
settings.use = True
assert node().image == settings.result
print('PASS white, black and image bases under the same painting, switching the mask off and on')

#--- undo, saving, bake ---------------------------------------------------------------
before = red(settings.result)
bpy.ops.ed.undo_push(message='before')
stroke([(0, .05, 0)])
bpy.ops.ed.undo_push(message='after')
after = red(settings.result)
assert not np.array_equal(before, after)
bpy.ops.ed.undo()
plant.sync()
settings = bpy.data.materials['Cloth_Fur'].re_sfur_mask
assert np.array_equal(red(settings.result), before)
bpy.ops.ed.redo()
plant.sync()
settings = bpy.data.materials['Cloth_Fur'].re_sfur_mask
assert np.array_equal(red(settings.result), after)
print('PASS undo and redo')

panel = bpy.context.scene.re_mdf_toolpanel
mod = os.path.join(folder.name, 'mod')
os.makedirs(mod)
panel.modDirectory = mod
owner = next(o for o in bpy.data.objects if o.get('~TYPE') == 'RE_MDF_MATERIAL' and o.re_mdf_material.materialName == 'Cloth_Fur')
assert bpy.ops.re_sfur.bake_groom(size='256') == {'FINISHED'}
binding = bake.flow_binding(owner.re_mdf_material, mask.SLOT)
assert binding.path == 'art/fur/Cloth_Fur_Mask_ATOC.tex', binding.path
assert bake.flow_binding(owner.re_mdf_material, plant.STRANDS).path == 'art/fur/Cloth_Fur_Strand_MSK4.tex'
dds = os.path.join(folder.name, 'read.dds')
load('tex.re_tex_utils').convertTexFileToDDS(bake.tex_file(bpy.context, binding.path), dds)
assert int.from_bytes(open(dds, 'rb').read()[28:32], 'little') == 9
read = bpy.data.images.load(dds)
read.colorspace_settings.name, read.alpha_mode = 'Non-Color', 'CHANNEL_PACKED'
assert ((red(read) > .5) == (after > .5)).mean() > .995 and np.abs(red(read, 2) - red(settings.result, 2)).mean() < .02
levels = mask.get_mask(bpy.data.materials['Cloth_Fur']).levels()
share = [(l[..., 0] > .5).mean() for l in levels[:6]]
#Soft edges of strokes turn into outlines in small levels, and outlines are cut at one half.
assert max(share) - min(share) < .04, share
print('PASS the mask is baked into red, occlusion survives, smaller levels keep the share', np.round(share, 3))

assert bpy.ops.re_mdf.apply_mdf() == {'FINISHED'}
plant.sync()
assert node().image == settings.result and settings.source is not None and np.array_equal(red(settings.result), after)
path = os.path.join(folder.name, 'x.blend')
bpy.ops.wm.save_as_mainfile(filepath=path)
bpy.ops.wm.open_mainfile(filepath=path)
plant.sync()
settings = bpy.data.materials['Cloth_Fur'].re_sfur_mask
assert np.array_equal(red(settings.result), after) and node().image == settings.result
assert bpy.ops.re_sfur.clear_mask() == {'FINISHED'}
assert red(settings.result).min() == 1
print('PASS the mask returns after applying the MDF and after loading, and can be cleared')
print('ALL PASSED')
