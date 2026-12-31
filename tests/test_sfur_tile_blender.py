"""Tiled strands: seamless pattern, tiling from the UV scale, XY ratio, switching
to planting by hand and back, undo, saving, and the baked TEX.

Run with Blender --background --factory-startup --python-exit-code 1 --python
tests/test_sfur_tile_blender.py. Uses the bundled RE4 preset, no game files.
"""
import importlib
import os
from pathlib import Path
import sys
import tempfile
import time

import addon_utils
import bpy
import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO.parent))
addon_utils.enable(REPO.name, default_set=True)
load = lambda name: importlib.import_module(REPO.name + '.modules.' + name)
plant, tile, bake, preview, pm = (load('sfur.' + n) for n in ('blender_sfur_plant', 'blender_sfur_tile', 'blender_sfur_bake', 'blender_sfur_preview', 'sfur_plant_math'))

#--- pattern ----------------------------------------------------------------------
for shape in (pm.SINGLE, pm.TUFT, pm.DOWN):
    start = time.time()
    stamps = pm.tile_stamps(512, 6, 6, shape, .9, .35, 0)
    texels = pm.draw_tile(stamps, 512, 512, 2.)
    seconds = time.time() - start
    alpha = texels[..., 3]
    inside = np.abs(np.diff(alpha, axis=0)).mean(), np.abs(np.diff(alpha, axis=1)).mean()
    seam = np.abs(alpha[0] - alpha[-1]).mean(), np.abs(alpha[:, 0] - alpha[:, -1]).mean()
    assert max(seam[0] / inside[0], seam[1] / inside[1]) < 1.35, (shape, seam, inside)
    assert seconds < 1.5
    print(f'PASS shape {shape}: no seam, {len(stamps)} stamps, {seconds:.2f} s')
moved = pm.tile_stamps(512, 6, 6, pm.SINGLE, .9, 0, 0)
moved['position'][:, 0] = (moved['position'][:, 0] + 100) % 512
still = pm.draw_tile(pm.tile_stamps(512, 6, 6, pm.SINGLE, .9, 0, 0), 512, 512, 2.)
assert np.allclose(pm.draw_tile(moved, 512, 512, 2.)[..., 3], np.roll(still, 100, axis=1)[..., 3], atol=1e-3)
print('PASS shifting the hairs around the border shifts the picture')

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
obj.scale = (2, 1, 1) #0.4 x 0.2 m on the whole UV square
bpy.ops.object.select_all(action='DESELECT')
bpy.context.view_layer.objects.active = obj
obj.select_set(True)
bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
obj.data.materials.append(bpy.data.materials.new('Cloth'))
assert bpy.ops.re_sfur.setup_mesh(template='PRESET:Shell Fur.json', sfur=load('sfur.blender_sfur_create').NEW, use_copy=True) == {'FINISHED'}
new = bpy.context.active_object
material = tile.fur_material(new)
settings = material.re_sfur_tile
owner = next(o for o in bpy.data.objects if o.get('~TYPE') == 'RE_MDF_MATERIAL' and o.re_mdf_material.materialName == 'Cloth_Fur')
tiling = lambda: tuple(next(p for p in owner.re_mdf_material.propertyList_items if p.prop_name == plant.TILING).float_vector_value)
node = lambda m=material: m.node_tree.nodes[plant.STRANDS]
clones = lambda: [m for m in bpy.data.materials if m.get('re_sfur_material_source') == material]


def picture(image):
    values = np.empty(image.size[0] * image.size[1] * 4, 'f')
    image.pixels.foreach_get(values)
    return values.reshape(image.size[1], image.size[0], 4)


assert settings.mode == 'TILE' and not plant.is_planted(new.data) and node().image == settings.image and settings.image.size[0] == 512
side = .4 / 1000 * 512 / tile.HAIR
assert np.allclose(tiling(), (.4 / side, .2 / side, 0, 0), rtol=1e-3), tiling()
assert clones() and all(node(m).image == settings.image and np.isclose(m.node_tree.nodes[plant.TILING].inputs[0].default_value, tiling()[0], rtol=1e-4) for m in clones())
assert picture(settings.image)[..., 3].mean() > .1
print('PASS new fur is tiled, round hairs on a stretched UV map', np.round(tiling()[:2], 2))

settings.tileRatio = 4
assert np.allclose(tiling(), (.4 / side / 2, .2 / side * 2, 0, 0), rtol=1e-3)
settings.tileRatio = 1
settings.tileWidth = .8
assert np.allclose(tiling(), (.2 / side, .1 / side, 0, 0), rtol=1e-3)
assert np.isclose(clones()[0].node_tree.nodes[plant.TILING].inputs[1].default_value, .1 / side, rtol=1e-3)
settings.size = '1024'
assert settings.image.size[0] == 1024 and np.allclose(tiling(), (.1 / side, .05 / side, 0, 0), rtol=1e-3)
settings.size = '512'
before = picture(settings.image)
settings.tileGap = 2
assert picture(settings.image)[..., 3].mean() < before[..., 3].mean() * .5
settings.tileGap = 1
assert np.array_equal(picture(settings.image), before)
print('PASS width, XY ratio and size change the tiling, spacing changes the picture')

#--- switching ----------------------------------------------------------------------
tiled = tiling()
settings.mode = 'STRANDS'
assert plant.is_planted(new.data) and tiling() == (1, 1, 0, 0) and node().image == plant.plant_image(new.data)
stamp = np.zeros(1, dtype=pm.STAMP)
stamp['normal'], stamp['size'], stamp['length'], stamp['gap'], stamp['seed'] = (0, 0, 1), .01, .9, .01, 5
plant.write_stamps(new.data, stamp)
plant.get_map(new)
settings.mode = 'TILE'
assert node().image == settings.image and np.allclose(tiling(), tiled)
plant.sync()
assert node().image == settings.image and all(node(m).image == settings.image for m in clones())
settings.mode = 'STRANDS'
assert plant.read_stamps(new.data)['seed'].tolist() == [5] and node().image == plant.plant_image(new.data)
settings.mode = 'TILE'
print('PASS both modes keep their fur when switching')

#--- bake -------------------------------------------------------------------------
mod = os.path.join(folder.name, 'mod')
os.makedirs(mod)
panel.modDirectory = mod
assert bpy.ops.re_sfur.bake_groom(size='256') == {'FINISHED'}
binding = bake.flow_binding(owner.re_mdf_material, plant.STRANDS)
file = bake.tex_file(bpy.context, binding.path)
assert binding.path == 'art/fur/Cloth_Fur_Strand_MSK4.tex' and np.allclose(tiling(), tiled)
dds = os.path.join(folder.name, 'read.dds')
load('tex.re_tex_utils').convertTexFileToDDS(file, dds)
data = open(dds, 'rb').read()
assert [int.from_bytes(data[o:o + 4], 'little') for o in (12, 16, 28, 128)] == [512, 512, 3, 77]
image = bpy.data.images.load(dds)
image.colorspace_settings.name, image.alpha_mode = 'Non-Color', 'CHANNEL_PACKED'
assert np.corrcoef(picture(image)[..., 3].ravel(), before[..., 3].ravel())[0, 1] > .98
levels = tile.draw_levels(material)
assert [len(l) for l in levels] == [512, 256, 128]
cover = [np.mean(l[..., 3] > .3) for l in levels]
assert min(cover) > max(cover) * .9, cover
print('PASS the tile is baked and connected, smaller levels keep the hairs', np.round(cover, 3))
assert bpy.ops.re_mdf.apply_mdf() == {'FINISHED'}
assert node().image != settings.image
plant.sync()
assert node().image == settings.image
print('PASS the live picture returns after the MDF is applied')

#--- undo and saving -----------------------------------------------------------------
name, mesh = material.name, new.name
bpy.ops.ed.undo_push(message='before')
settings.tileGap = 3
bpy.ops.ed.undo_push(message='after')
bpy.ops.ed.undo()
material = bpy.data.materials[name]
settings = material.re_sfur_tile
plant.sync()
assert np.isclose(settings.tileGap, 1) and np.array_equal(picture(settings.image), before)
path = os.path.join(folder.name, 'x.blend')
bpy.ops.wm.save_as_mainfile(filepath=path)
bpy.ops.wm.open_mainfile(filepath=path)
plant.sync()
settings = bpy.data.materials[name].re_sfur_tile
assert settings.mode == 'TILE' and np.array_equal(picture(settings.image), before)
assert bpy.data.materials[name].node_tree.nodes[plant.STRANDS].image == settings.image
print('PASS undo and loading bring the picture back')
print('ALL PASSED')
