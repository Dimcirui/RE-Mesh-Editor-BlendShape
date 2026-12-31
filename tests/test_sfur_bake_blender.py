"""Baking combed shell fur: TEX round trip, seams, shared textures, paths.

Run with Blender --background --factory-startup --python-exit-code 1 --python
tests/test_sfur_bake_blender.py. Synthetic meshes, files in a temporary folder.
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
bake, groom, preview, sfur = load('sfur.blender_sfur_bake'), load('sfur.blender_sfur_groom'), load('sfur.blender_sfur_preview'), load('sfur.blender_re_sfur')
panel = bpy.context.scene.re_mdf_toolpanel
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()


def fur_mesh(name, add=None):
    (add or (lambda: bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=20, radius=1)))()
    obj = bpy.context.active_object
    obj.name = name
    obj.data.polygons.foreach_set('use_smooth', [True] * len(obj.data.polygons))
    obj.data.materials.append(bpy.data.materials.new(name))
    entry = sfur.createCurveEmpty(f'Shell Fur ({name})', [('~TYPE', 'RE_SFUR_ENTRY')], None, panel.sFurCollection)
    entry.re_sfur_data.materialName = name
    entry.re_sfur_data.groomingTexturePath = 'systems/rendering/NullNormal.tex'
    return obj, entry


def comb_along(obj, direction, lean=.6):
    """Tangential part of a fixed direction, the way a long stroke leaves it."""
    normal = np.array([v.normal[:] for v in obj.data.vertices])
    vectors = np.array(direction, float) - normal * (normal @ np.array(direction, float))[:, None]
    vectors *= lean
    groom.write_groom(obj.data, vectors)
    return vectors


def reload_from_tex(entry):
    """Forget the baked image, so that the direction comes from the written TEX."""
    for image in bpy.data.images:
        if image.get('re_sfur_groom_path'):
            del image['re_sfur_groom_path']
    preview._image_pixels.clear()


def error_of(obj, vectors):
    obj.data.attributes.remove(obj.data.attributes[groom.ATTRIBUTE])
    read, _, problem = groom.texture_groom(obj, groom.fur_slots(obj, groom.fur_entries(bpy.context)), bpy.context)
    assert problem is None, problem
    return np.linalg.norm(read - vectors, axis=1)


with tempfile.TemporaryDirectory() as folder:
    bpy.context.preferences.addons[REPO.name].preferences.textureCachePath = os.path.join(folder, 'cache')
    mod = os.path.join(folder, 'mod')
    os.makedirs(mod)
    sfur.createSFurCollection('x.sfur')
    tail, tail_entry = fur_mesh('Tail')
    ear, ear_entry = fur_mesh('Ear')
    panel.activeGame = 'MHWILDS'
    panel.modDirectory = ''
    try:
        bpy.ops.re_sfur.bake_groom()
    except RuntimeError as error:
        assert 'Nothing is combed' in str(error) or '梳理' in str(error)
    else:
        raise AssertionError('baked without combing')
    print('PASS nothing to bake is reported')

    panel.modDirectory = mod
    root = os.path.join(mod, 'natives', 'STM')
    for given in (mod, os.path.join(mod, 'natives'), root):
        panel.modDirectory = given
        os.makedirs(root, exist_ok=True)
        assert os.path.normcase(bake.mod_root(bpy.context)) == os.path.normcase(root), (given, bake.mod_root(bpy.context))
    print('PASS mod folder, natives and STM lead to the same root')

    for game, version in (('MHWILDS', '241106027'), ('RE4', None), ('RE9', None), ('ONIWOTS', None)):
        panel.activeGame = game
        tail_entry.re_sfur_data.groomingTexturePath = 'systems/rendering/NullNormal.tex'
        vectors = comb_along(tail, (.3, .2, 1))
        assert bpy.ops.re_sfur.bake_groom(size='512') == {'FINISHED'}
        path = tail_entry.re_sfur_data.groomingTexturePath
        assert path == 'art/fur/Tail_FM.tex'
        files = [f for f in os.listdir(os.path.join(root, 'art', 'fur')) if version is None or f.endswith(version)]
        assert files and not any(f.endswith('.part') for f in files), files
        reload_from_tex(tail_entry)
        error = error_of(tail, vectors)
        #The poles of the sphere have a different UV direction in every corner.
        assert np.quantile(error, .97) < .03, (game, np.quantile(error, (.5, .97, 1)))
        print(f'PASS {game} texture gives the combed direction back, median error {np.median(error):.4f}')

    #Green above 0.5 leans toward +V as Blender shows the UVs, red toward +U.
    panel.activeGame = 'MHWILDS'
    flat, flat_entry = fur_mesh('Flat', lambda: bpy.ops.mesh.primitive_grid_add(x_subdivisions=8, y_subdivisions=8, size=2))
    comb_along(flat, (.5, 1, 0), 1)
    pixels, overlap = bake.bake_pixels(bpy.context, [(flat_entry, [flat])], 256)
    assert np.allclose(pixels[128, 128, :3] * 2 - 1, (.447, .894, 1), atol=.01), pixels[128, 128]
    assert overlap == 0
    print('PASS red follows +U and green follows +V')

    #Blue is kept from the current texture.
    image = bpy.data.images.new('length', 8, 8)
    image.colorspace_settings.name = 'Non-Color'
    image.pixels[:] = [.5, .5, .25, 1] * 64
    image.filepath_raw, image.file_format = os.path.join(folder, 'length.png'), 'PNG'
    image.save()
    flat_entry.re_sfur_data.groomingTexturePath = image.filepath_raw
    pixels, _ = bake.bake_pixels(bpy.context, [(flat_entry, [flat])], 256)
    assert np.allclose(pixels[..., 2], .25, atol=.01)
    print('PASS fur length is kept from the current texture')

    #A painted length replaces blue; a mesh with only a length keeps the direction of the texture.
    lengths = np.array([v.co.x * .5 + .5 for v in flat.data.vertices])
    groom.write_lengths(flat.data, lengths)
    pixels, overlap = bake.bake_pixels(bpy.context, [(flat_entry, [flat])], 256)
    assert np.allclose(pixels[128, (32, 128, 224), 2], (.125, .5, .875), atol=.01) and overlap == 0
    assert np.allclose(pixels[128, 128, :2] * 2 - 1, (.447, .894), atol=.01)
    flat.data.attributes.remove(flat.data.attributes[groom.ATTRIBUTE])
    pixels, _ = bake.bake_pixels(bpy.context, [(flat_entry, [flat])], 256)
    assert np.allclose(pixels[..., :2], .5, atol=.01) and np.allclose(pixels[128, 224, 2], .875, atol=.01)
    for obj in (tail, ear):
        if obj.data.attributes.get(groom.ATTRIBUTE) is not None:
            obj.data.attributes.remove(obj.data.attributes[groom.ATTRIBUTE])
    assert bpy.ops.re_sfur.bake_groom(size='256') == {'FINISHED'}
    reload_from_tex(flat_entry)
    _, read, problem = groom.texture_groom(flat, groom.fur_slots(flat, groom.fur_entries(bpy.context)), bpy.context)
    #The UVs fill 0..1, so the texture repeats at the left and right border.
    inner = np.abs(lengths - .5) < .45
    assert problem is None and np.allclose(read[inner], lengths[inner], atol=.02), np.abs(read - lengths)[inner].max()
    print('PASS fur length is baked into blue and comes back from the texture')

    #Two materials that shared one texture get their own; one path for both is allowed and overlaps are found.
    for entry in (tail_entry, ear_entry):
        entry.re_sfur_data.groomingTexturePath = 'art/fur/Tail_FM.tex'
    up, down = comb_along(tail, (0, 0, 1)), comb_along(ear, (0, 0, -1))
    assert bake.suggest_path(bpy.context, tail_entry.re_sfur_data) != bake.suggest_path(bpy.context, ear_entry.re_sfur_data)
    _, overlap = bake.bake_pixels(bpy.context, [(tail_entry, [tail]), (ear_entry, [ear])], 256)
    assert overlap > .5
    flat.data.attributes.remove(flat.data.attributes[groom.LENGTH_ATTRIBUTE])
    assert bpy.ops.re_sfur.bake_groom() == {'FINISHED'}
    assert {e.re_sfur_data.groomingTexturePath for e in (tail_entry, ear_entry)} == {'art/fur/Tail_FM.tex', 'art/fur/Ear_FM.tex'}
    reload_from_tex(tail_entry)
    assert np.median(error_of(tail, up)) < .02 and np.median(error_of(ear, down)) < .02
    print('PASS materials that shared a texture are baked apart, overlaps are detected')

    #The flow map follows only when it has no texture of its own.
    mdf = bpy.data.objects.new('mdf', None)
    mdf['~TYPE'] = 'RE_MDF_MATERIAL'
    bpy.context.scene.collection.objects.link(mdf)
    mdf.re_mdf_material.materialName = 'Tail'
    for slot, path in (('BaseDielectricMap', 'Art/Me/Tail_ALBD.tex'), ('FurFlowMap', 'MasterMaterial/Textures/NullGray.tex')):
        binding = mdf.re_mdf_material.textureBindingList_items.add()
        binding.textureType, binding.path = slot, path
    tail_entry.re_sfur_data.groomingTexturePath = ''
    comb_along(tail, (0, 0, 1))
    assert bpy.ops.re_sfur.bake_groom() == {'FINISHED'}
    assert tail_entry.re_sfur_data.groomingTexturePath == 'Art/Me/Tail_FM.tex' == bake.flow_binding(mdf.re_mdf_material).path
    bake.flow_binding(mdf.re_mdf_material).path = 'Art/Me/Own_Flow.tex'
    assert bpy.ops.re_sfur.bake_groom() == {'FINISHED'}
    assert bake.flow_binding(mdf.re_mdf_material).path == 'Art/Me/Own_Flow.tex'
    print('PASS the texture goes beside the material textures and the flow map follows')

    #The game's own Null textures are never written.
    try:
        bake.bake_texture(bpy.context, [(tail_entry, [tail])], 'systems/rendering/NullNormal.tex', 256, [])
    except ValueError:
        pass
    else:
        raise AssertionError('a shared Null texture was overwritten')
    print('PASS shared Null textures are refused')
print('ALL PASSED')
