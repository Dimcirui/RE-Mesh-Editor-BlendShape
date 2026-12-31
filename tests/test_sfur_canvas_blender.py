"""Flat canvas and hair shapes drawn by the user: planting and pulling across the border of
the tile, automatic fill, undo, saving, drawn shapes in the tile and in the planted map, the
shape library, and closing without leftovers.

Run with Blender --background --factory-startup --python-exit-code 1 --python
tests/test_sfur_canvas_blender.py. Uses the bundled RE4 preset, no game files.
"""
import importlib
import os
from pathlib import Path
import sys
import tempfile

import addon_utils
import bpy
from mathutils import Vector
import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO.parent))
addon_utils.enable(REPO.name, default_set=True)
load = lambda name: importlib.import_module(REPO.name + '.modules.' + name)
plant, tile, canvas, shapes, groom, preview, pm = (load('sfur.' + n) for n in (
    'blender_sfur_plant', 'blender_sfur_tile', 'blender_sfur_canvas', 'blender_sfur_shape', 'blender_sfur_groom', 'blender_sfur_preview', 'sfur_plant_math'))
library = tempfile.TemporaryDirectory()
shapes.library_file = lambda: os.path.join(library.name, 'shapes.json')

#--- drawn shapes against the built-in hair -------------------------------------------
y, x = np.mgrid[:128, :128]
cone = np.maximum(1 - np.hypot(x - 63.5, y - 63.5) / 64, 0)
pm.FORMS[999] = pm.Form(cone, 1)
stamps = pm.tile_stamps(512, 6, 6, pm.SINGLE, .9, 0, 0)
same = stamps.copy()
same['shape'] = 999
plain, drawn = pm.TileMap(512, 512, 1.), pm.TileMap(512, 512, 1.)
taper = pm.TAPER
pm.TAPER = 1.
plain.draw(stamps), drawn.draw(same)
pm.TAPER = taper
assert np.corrcoef(plain.height.ravel(), drawn.height.ravel())[0, 1] > .99
del pm.FORMS[999]
print('PASS a drawn cone equals the built-in hair')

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

assert settings.image.size[0] == 512
mesh_before = {m.name for m in bpy.data.meshes}, {m.name for m in bpy.data.materials}
scene = bpy.context.scene
brush = scene.re_sfur_groom

#--- canvas of the tile ------------------------------------------------------------------
assert bpy.ops.re_sfur.open_canvas() == {'FINISHED'}
flat = canvas.canvases()[0]
bpy.context.view_layer.update()
assert flat['MeshExportExclude'] and not flat.data.materials[0].get('re_sfur_material_source')
assert np.allclose(flat.dimensions[:2], np.array(tile.tile_metres(material)) * 3, rtol=1e-4)
assert node(flat.data.materials[0]).image == settings.image
assert flat not in groom.comb_targets(bpy.context) and flat not in [o for o, _ in tile.users(material)]
settings.tileRatio = 2
bpy.context.view_layer.update()
assert np.allclose(flat.dimensions[:2], np.array(tile.tile_metres(material)) * 3, rtol=1e-4)
settings.tileRatio = 1
bpy.context.view_layer.update()
print('PASS the canvas shows three by three tiles at their size')

auto = picture(settings.image)
assert not tile.is_edited(material)
assert bpy.ops.re_sfur.fill_canvas(empty=True) == {'FINISHED'}
assert tile.is_edited(material) and picture(settings.image)[..., 3].max() == 0
assert bpy.ops.re_sfur.fill_canvas() == {'FINISHED'}
assert not tile.is_edited(material) and np.array_equal(picture(settings.image), auto)
print('PASS clearing and filling automatically')


def ray(u, v):
    """Hit of the canvas at a place in tiles from the middle."""
    size = tile.tile_metres(material)
    origin = flat.matrix_world.translation + Vector((u * size[0], v * size[1], 1))
    return canvas.FlatSurface(flat).ray_cast(origin, Vector((0, 0, -1)))


def paint(places, radius=.1, remove=False, store=True):
    stroke = canvas.make_stroke(flat, False)
    for place in places:
        stroke.dab(bpy.context, None, ray(*place), radius * tile.tile_metres(material)[0], 30, remove)
    stroke.update_shells()
    stroke.store() if store else stroke.restore()
    return tile.read_stamps(material)


assert ray(1.49, 0)[0] is not None and ray(1.51, 0)[0] is None
bpy.ops.re_sfur.fill_canvas(empty=True)
settings.tileGap = 1
planted = paint([(.5, .5)]) #the corner of the tile
xy = planted['position'][:, :2]
assert len(planted) > 20 and all((np.abs((xy - c)) < 60).all(axis=1).any() for c in ((0, 0), (512, 0), (0, 512), (512, 512)))
offset = (xy + 256) % 512 - 256
assert np.hypot(*offset.T).max() < 512 * .1 + 1
shot = picture(settings.image)[..., 3]
assert shot[0, 0:20].max() > 0 and shot[-20:, -20:].max() > .3 and shot[256, 256] == 0
again = paint([(-.5, -.5)] * 8)
xy = again['position'][:, :2]
gaps = np.linalg.norm((xy[:, None] - xy[None] + 256) % 512 - 256, axis=2) + np.eye(len(xy)) * 1e3
assert gaps.min() > tile.HAIR * .99, gaps.min()
#At most the densest packing of circles.
assert len(planted) < len(again) < np.pi * (51.2 + 3) ** 2 / (tile.HAIR ** 2 * .866), (len(planted), len(again))
assert np.allclose(pm.draw_tile(again, 512, 512, tile.height_curve(material)), picture(settings.image), atol=.003)
print('PASS planting continues across the border and fills only gaps', len(planted), len(again))

count = len(again)
brush.plantMode = 'ADD'
added = len(paint([(.5, .5)]))
assert added > count * 1.5
brush.plantMode = 'REPLACE'
brush.canvasWidth = 2
wide = paint([(.5, .5)])
assert len(wide) < count * .6 and np.allclose(wide['size'], tile.HAIR * 2 * pm.foot_of(pm.SINGLE))
brush.plantMode, brush.canvasWidth = 'FILL', 1
held = picture(settings.image)
assert len(paint([(0, 0)], store=False)) == len(wide) and np.array_equal(picture(settings.image), held)
assert len(paint([(-.5, .5)], .13, remove=True)) == 0 and picture(settings.image)[..., 3].max() == 0
print('PASS add, replace, wider hairs, cancelling and pulling')

paint([(0, 0)])
name = material.name
bpy.ops.ed.undo_push(message='one')
one = picture(settings.image)
paint([(.3, 0)])
bpy.ops.ed.undo_push(message='two')
bpy.ops.ed.undo()
material = bpy.data.materials[name]
settings, flat = material.re_sfur_tile, canvas.canvases()[0]
scene = bpy.context.scene
brush, new = scene.re_sfur_groom, flat['re_sfur_source']
plant.sync()
assert np.array_equal(picture(settings.image), one)
settings.size = '1024'
assert settings.image.size[0] == 1024 and tile.extent(material) == 512 and np.isclose(tile.tile_metres(material)[0], .4 / 6 / 1000 * 512)
settings.size = '512'
assert np.array_equal(picture(settings.image), one)
print('PASS undo; a larger texture keeps the edited pattern')

#--- drawn shape -------------------------------------------------------------------------
bpy.ops.re_sfur.fill_canvas()
assert bpy.ops.re_sfur.add_shape(source='BLANK', target='shape') == {'FINISHED'}
settings = material.re_sfur_tile
item = scene.re_sfur_shapes[settings.customShape]
assert settings.shape == 'CUSTOM' and picture(settings.image)[..., 3].max() == 0
assert bpy.ops.re_sfur.draw_shape(name=item.name) == {'FINISHED'}
assert len(canvas.canvases()) == 1
flat = canvas.canvases()[0]
shape_image = node(flat.data.materials[0]).image
stroke = canvas.make_stroke(flat, False)
stroke.apply(np.array((40., 64.)), 14, 1., False)
stroke.apply(np.array((88., 64.)), 14, .5, False)
stroke.update_shells(), stroke.store()
heights = shapes.decode(item.data)
assert heights[64, 40] > .95 and abs(heights[64, 88] - .5) < .05 and heights[64, 64] == 0
assert picture(shape_image)[64, 40, 3] > picture(shape_image)[64, 88, 3] > 0
two = picture(settings.image)
assert two[..., 3].max() > .3
smooth = canvas.make_stroke(flat, True)
for _ in range(5):
    smooth.apply(np.array((40., 64.)), 14, 1., False)
assert smooth.heights[64, 40] < heights[64, 40]
smooth.update_shells(), smooth.restore()
low = canvas.make_stroke(flat, False)
low.apply(np.array((88., 64.)), 20, 1., True)
low.update_shells(), low.store()
assert shapes.decode(item.data)[64, 88] == 0 and shapes.decode(item.data)[64, 40] > .95
assert picture(settings.image)[..., 3].mean() < two[..., 3].mean()
item.hairs = 1.2
assert not np.array_equal(picture(settings.image), two)
item.hairs = 2.3
print('PASS a shape is drawn, smoothed and lowered, and the tile follows')

#--- planting with it ------------------------------------------------------------------------
settings.mode = 'STRANDS'
stamp = np.zeros(1, dtype=pm.STAMP)
stamp['normal'], stamp['size'], stamp['length'], stamp['gap'], stamp['seed'], stamp['shape'] = (0, 0, 1), .03, 1, .03, 5, item.uid
plant.write_stamps(new.data, stamp)
plant.get_map(new)
plant.sync()
alpha = picture(plant.plant_image(new.data))[..., 3]
assert alpha.max() > .5
half = alpha > alpha.max() * .5
assert half.sum() < (alpha > 0).sum()
peak = np.argwhere(half).mean(axis=0) / alpha.shape
assert np.hypot(*((peak - .5) * (.2, .4))) > .005, peak #the only hair of the shape is off its centre
settings.mode = 'TILE'
print('PASS the planting brush uses the shape')

#--- library ------------------------------------------------------------------------------------
item.name = 'Twin'
settings.customShape = 'Twin'
data = item.data
assert bpy.ops.re_sfur.save_shape(name='Twin') == {'FINISHED'}
assert bpy.ops.re_sfur.add_shape(source='SAVED:Twin', target='plantShape') == {'FINISHED'}
assert brush.plantShape == 'CUSTOM' and scene.re_sfur_shapes[brush.plantCustom].data == data and brush.plantCustom == 'Twin 2'
for source in ('SINGLE', 'TUFT', 'DOWN'):
    bpy.ops.re_sfur.add_shape(source=source, target='shape')
    got = shapes.decode(scene.re_sfur_shapes[-1].data)
    assert got.max() > .8 and got[0].max() < .5
open(shapes.library_file(), 'w').write('broken')
assert shapes.read_library() == {}
print('PASS saving and adding shapes')

#--- closing and loading --------------------------------------------------------------------------
settings.customShape = 'Twin'
assert bpy.ops.re_sfur.close_canvas() == {'FINISHED'}
assert not canvas.canvases() and not [m for m in bpy.data.materials if m.get(canvas.CLONE)] and not [i for i in bpy.data.images if i.get(canvas.CLONE)]
assert settings.image is not None and {m.name for m in bpy.data.meshes} <= mesh_before[0] | {m.name for m in bpy.data.meshes if m.users}
bpy.ops.re_sfur.open_canvas()
flat = canvas.canvases()[0]
bpy.ops.re_sfur.fill_canvas(empty=True)
paint([(0, 0), (.2, 0)])
before = picture(settings.image)
path = os.path.join(folder.name, 'x.blend')
bpy.ops.wm.save_as_mainfile(filepath=path)
bpy.ops.wm.open_mainfile(filepath=path)
plant.sync()
settings = bpy.data.materials[name].re_sfur_tile
assert before[..., 3].max() > .5 and np.array_equal(picture(settings.image), before)
assert bpy.ops.re_sfur.close_canvas() == {'FINISHED'}
print('PASS closing leaves nothing behind, loading brings pattern and shapes back')
print('ALL PASSED')
