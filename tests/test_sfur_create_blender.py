"""Creating shell fur on ordinary meshes, fur meshes and meshes without material.

Run with Blender --background --factory-startup --python-exit-code 1 --python
tests/test_sfur_create_blender.py. Uses the bundled RE4 preset, no game files.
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
create, plant, groom, preview = (load('sfur.blender_sfur_' + n) for n in ('create', 'plant', 'groom', 'preview'))
folder = tempfile.TemporaryDirectory()
bpy.context.preferences.addons[REPO.name].preferences.textureCachePath = folder.name
panel = bpy.context.scene.re_mdf_toolpanel
panel.activeGame = 'RE4'
PRESET = 'PRESET:Shell Fur.json'
meshes = bpy.data.collections.new('body.mesh')
meshes['~TYPE'] = 'RE_MESH_COLLECTION'
bpy.context.scene.collection.children.link(meshes)
kind = lambda type: [o for o in bpy.data.objects if o.get('~TYPE') == type]


def grid(name, *materials):
    bpy.ops.object.select_all(action='DESELECT')
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=10, y_subdivisions=10, size=.2)
    obj = bpy.context.active_object
    obj.name = name
    obj.users_collection[0].objects.unlink(obj)
    meshes.objects.link(obj)
    for material in materials:
        obj.data.materials.append(material)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    return obj


def check(obj, name):
    """Mesh, material, MDF material and SFur entry of that name belong together and give a preview."""
    assert obj.name == obj.name.split('__')[0] + '__' + name and [s.material.name for s in obj.material_slots] == [name]
    material = obj.material_slots[0].material
    owner = next(o for o in kind('RE_MDF_MATERIAL') if o.re_mdf_material.materialName == name)
    assert owner.re_mdf_material.linkedMaterial == material and f'({name})' in owner.name and owner.name in panel.mdfCollection.objects
    assert preview.fur_surface_node(material.node_tree) is not None
    entries = [o for o in kind('RE_SFUR_ENTRY') if o.re_sfur_data.materialName == name]
    assert len(entries) == 1 and entries[0].name in panel.sFurCollection.objects and entries[0].re_sfur_data.shellHeight > 0
    shells = next(o for o in preview.previews() if o.get('re_sfur_source') == obj and len(o.data.polygons))
    assert shells.data.uv_layers[0].name == 'UVMap0', 'the fur material does not find the UV map'
    return owner


cloth = grid('Group_0_Sub_3__Cloth', bpy.data.materials.new('Cloth'))
before = [v.co[:] for v in cloth.data.vertices]
assert len(create.sfur_items(None, bpy.context)) == 1
assert create.WM_OT_SFurSetupMesh.poll(bpy.context)
assert bpy.ops.re_sfur.setup_mesh(template=PRESET, sfur=create.NEW, use_copy=True, strands='STRANDS', size='1024') == {'FINISHED'}
new = bpy.context.active_object
assert new != cloth and new.name == 'Group_0_Sub_4__Cloth_Fur' and panel.mdfCollection.name == 'body.mdf2' and panel.sFurCollection.name == 'body.sfur'
owner = check(new, 'Cloth_Fur')
assert cloth.material_slots[0].material.name == 'Cloth' and not cloth.hide_get() and [v.co[:] for v in cloth.data.vertices] == before
assert np.allclose([v.co.z for v in new.data.vertices], -plant.INSET, atol=1e-6)
tiling = next(p for p in owner.re_mdf_material.propertyList_items if p.prop_name == plant.TILING)
assert plant.is_planted(new.data) and tuple(tiling.float_vector_value) == (1, 1, 0, 0)
print('PASS an ordinary mesh gets a fur copy with its own MDF material, SFur entry and preview')

#The strand texture of the preset is a game file.
for item in owner.re_mdf_material.textureBindingList_items:
    if item.textureType == plant.STRANDS:
        item.path = 'systems/rendering/NullWhite.tex'
#The next one offers the fur material of the first as a template and keeps its own base color.
wool = bpy.data.materials.new('Wool')
original = bpy.data.objects.new('Material 09 (Wool)', None)
original['~TYPE'] = 'RE_MDF_MATERIAL'
panel.mdfCollection.objects.link(original)
original.re_mdf_material.materialName, original.re_mdf_material.linkedMaterial = 'Wool', wool
binding = original.re_mdf_material.textureBindingList_items.add()
binding.textureType, binding.path = 'BaseDielectricMap', 'systems/rendering/NullGray.tex'
two = grid('Group_0_Sub_7__Wool', bpy.data.materials['Cloth'], wool)
for face in two.data.polygons:
    face.material_index = int(face.center.x > 0)
two.active_material_index = 1
names = [i[1] for i in create.template_items(None, bpy.context)]
assert names[0] == 'Cloth_Fur' and any('Shell Fur' in n for n in names)
assert [i[0] for i in create.sfur_items(None, bpy.context)] == ['body.sfur', create.NEW]
assert bpy.ops.re_sfur.setup_mesh(template='MDF:' + owner.name, sfur='body.sfur', use_copy=True, strands='KEEP') == {'FINISHED'}
new = bpy.context.active_object
other = check(new, 'Wool_Fur')
paths = {b.textureType: b.path for b in other.re_mdf_material.textureBindingList_items}
assert paths['BaseDielectricMap'] == 'systems/rendering/NullGray.tex'
assert 0 < len(new.data.polygons) < len(two.data.polygons) and min(v.co.x for v in new.data.vertices) > -1e-6
assert not plant.is_planted(new.data) and len([c for c in bpy.data.collections if c.get('~TYPE') == 'RE_SFUR_COLLECTION']) == 1
print('PASS one material of a mesh is copied, the collections are used again')

#Without a copy the mesh itself changes its material and name.
bare = grid('Group_0_Sub_20__Bare')
assert bpy.ops.re_sfur.setup_mesh(template=PRESET, sfur='body.sfur', strands='STRANDS', size='1024') == {'FINISHED'}
assert bpy.context.active_object == bare
check(bare, 'Bare_Fur')
print('PASS a mesh without material gets one')

count = len(kind('RE_MDF_MATERIAL'))
entry = next(o for o in kind('RE_SFUR_ENTRY') if o.re_sfur_data.materialName == 'Bare_Fur')
bpy.data.objects.remove(entry)
assert bpy.ops.re_sfur.setup_mesh(sfur='body.sfur', strands='KEEP') == {'FINISHED'}
assert len(kind('RE_MDF_MATERIAL')) == count and bpy.context.active_object == bare
check(bare, 'Bare_Fur')
print('PASS a fur mesh without an entry only gets the entry')

panel.meshCollection, panel.modDirectory = meshes, folder.name
planted = next(o for o in meshes.objects if o.name.endswith('__Cloth_Fur'))
for o in kind('RE_MDF_MATERIAL'):
    for item in o.re_mdf_material.textureBindingList_items:
        if item.textureType == plant.STRANDS:
            item.path = 'systems/rendering/NullWhite.tex'
assert bpy.ops.re_mdf.apply_mdf() == {'FINISHED'}
node = planted.material_slots[0].material.node_tree.nodes[plant.STRANDS]
assert node.image != plant.plant_image(planted.data)
plant.sync()
assert node.image == plant.plant_image(planted.data)
print('PASS planted strands return after the MDF is applied again')

bake, sfur_math, tex = load('sfur.blender_sfur_bake'), load('sfur.sfur_plant_math'), load('tex.re_tex_utils')


def tex_levels(file):
    """Every level of a TEX as RGBA rows, bottom first."""
    dds = os.path.join(folder.name, 'read.dds')
    tex.convertTexFileToDDS(file, dds)
    data = open(dds, 'rb').read()
    size, count = int.from_bytes(data[12:16], 'little'), int.from_bytes(data[28:32], 'little')
    #BC7 or, for the strands, BC3.
    assert int.from_bytes(data[128:132], 'little') in (77, 98)
    start, result = 148, []
    for level in range(count):
        side = size >> level
        header, length = bytearray(data[:148]), max(side, 4) ** 2
        header[12:20], header[20:24], header[28:32] = side.to_bytes(4, 'little') * 2, length.to_bytes(4, 'little'), (1).to_bytes(4, 'little')
        single = os.path.join(folder.name, f'read{level}.dds')
        open(single, 'wb').write(header + data[start:start + length])
        start += length
        image = bpy.data.images.load(single)
        image.colorspace_settings.name, image.alpha_mode = 'Non-Color', 'CHANNEL_PACKED'
        values = np.empty(side * side * 4, 'f')
        image.pixels.foreach_get(values)
        result.append(values.reshape(side, side, 4))
        bpy.data.images.remove(image)
    assert start == len(data)
    return result


def tufts(count, seed):
    rng, result = np.random.default_rng(seed), np.zeros(count, dtype=sfur_math.STAMP)
    result['position'][:, :2], result['normal'] = rng.uniform(-.09, .09, (count, 2)), (0, 0, 1)
    result['size'], result['gap'], result['length'], result['shape'] = .008, .008, .8, sfur_math.SINGLE
    result['seed'] = np.arange(1, count + 1)
    return result


mod = os.path.join(folder.name, 'mod')
os.makedirs(mod)
panel.modDirectory = mod
root = os.path.join(mod, 'natives', 'STM')
plant.write_stamps(planted.data, tufts(3000, 1))
plant.get_map(planted)
entry = next(o for o in kind('RE_SFUR_ENTRY') if o.re_sfur_data.materialName == 'Cloth_Fur')
strands = bake.flow_binding(owner.re_mdf_material, plant.STRANDS)
assert not groom.is_painted(planted.data)
assert bpy.ops.re_sfur.bake_groom(size='256', strand_size='1024') == {'FINISHED'}
assert strands.path == 'art/fur/Cloth_Fur_Strand_MSK4.tex', strands.path
assert entry.re_sfur_data.groomingTexturePath == 'art/fur/Cloth_Fur_FM.tex', entry.re_sfur_data.groomingTexturePath
file = bake.tex_file(bpy.context, strands.path)
levels, drawn = tex_levels(file), plant.draw_levels([planted], 1024)
assert [len(l) for l in levels] == [1024, 512, 256] and np.allclose(drawn[0], plant.get_map(planted).map.texels.reshape(1024, 1024, 4))
like = lambda a, b: np.corrcoef(a[..., 3].ravel(), b[..., 3].ravel())[0, 1]
for level, (read, wanted) in enumerate(zip(levels, drawn)):
    assert like(read, wanted) > .95, (level, like(read, wanted))
    hair = wanted[..., 3] > .5
    assert np.abs(read - wanted)[hair][:, :2].mean() < .1, level
cover = [np.mean(l[..., 3] > .3) for l in levels]
assert min(cover) > max(cover) * .9, cover
print('PASS strands come back from the TEX, every level keeps their height', np.round(cover, 4))

upright = tex_levels(bake.tex_file(bpy.context, entry.re_sfur_data.groomingTexturePath))[0]
assert np.allclose(upright[..., :3], (.5, .5, 1), atol=.012)
print('PASS fur that was only planted gets an upright grooming texture')

#The live picture stays in the material, and comes back when the baked texture is applied.
plant.sync()
assert node.image == plant.plant_image(planted.data)
assert bpy.ops.re_mdf.apply_mdf() == {'FINISHED'}
applied = planted.material_slots[0].material.node_tree.nodes[plant.STRANDS].image
assert applied is not None and applied.size[0] == 1024, applied
values = np.empty(1024 * 1024 * 4, 'f')
applied.pixels.foreach_get(values)
assert np.abs(values[3::4] - drawn[0][..., 3].ravel()).mean() < .01
plant.sync()
assert planted.material_slots[0].material.node_tree.nodes[plant.STRANDS].image == plant.plant_image(planted.data)
print('PASS the baked texture loads through the MDF, planting goes on with the live picture')

#Two meshes with one material share the texture, the higher strand wins.
twin = planted.copy()
twin.data = planted.data.copy()
planted.users_collection[0].objects.link(twin)
plant.write_stamps(twin.data, tufts(3000, 2))
both = plant.draw_levels([planted, twin], 1024)[0]
assert np.allclose(both[..., 3], np.maximum(drawn[0][..., 3], plant.draw_levels([twin], 1024)[0][..., 3]))
assert bpy.ops.re_sfur.bake_groom(size='256', strand_size='1024') == {'FINISHED'}
assert strands.path == 'art/fur/Cloth_Fur_Strand_MSK4.tex'
assert np.abs(tex_levels(file)[0] - both)[..., 3].mean() < .01
bpy.data.objects.remove(twin)
print('PASS meshes that share a material are baked into one texture')

before = open(file, 'rb').read()
try:
    bpy.ops.re_sfur.bake_groom('EXEC_DEFAULT', size='256', strand_size='1024', items=[{'name': entry.name, 'use': True,
        'path': 'art/fur/Same.tex', 'has_flow': False, 'use_flow': False, 'has_strands': True, 'is_tiled': False, 'strand_path': 'art/fur/Same.tex', 'has_mask': False, 'mask_path': ''}])
except RuntimeError:
    pass
assert open(file, 'rb').read() == before and strands.path == 'art/fur/Cloth_Fur_Strand_MSK4.tex'
print('PASS strands and combing never write the same file')

#The base color of the mesh points to a texture that does not exist.
lost = bpy.data.objects.new('Material 19 (Lost)', None)
lost['~TYPE'] = 'RE_MDF_MATERIAL'
panel.mdfCollection.objects.link(lost)
lost.re_mdf_material.materialName, lost.re_mdf_material.linkedMaterial = 'Lost', bpy.data.materials.new('Lost')
binding = lost.re_mdf_material.textureBindingList_items.add()
binding.textureType, binding.path = 'BaseDielectricMap', 'art/none/Lost_ALBD.tex'
grid('Group_0_Sub_40__Lost', lost.re_mdf_material.linkedMaterial)
assert bpy.ops.re_sfur.setup_mesh(template=PRESET, sfur='body.sfur', use_copy=True) == {'FINISHED'}
other = check(bpy.context.active_object, 'Lost_Fur')
assert bpy.context.active_object.active_material.re_sfur_tile.mode == 'TILE'
assert bake.flow_binding(other.re_mdf_material, 'BaseDielectricMap').path == 'art/none/Lost_ALBD.tex'
print('PASS fur can be made while its base color texture is missing')

load('mdf.blender_re_mdf').reindexMaterials(panel.mdfCollection)
assert {'Cloth_Fur', 'Wool_Fur', 'Bare_Fur'} <= {o.re_mdf_material.materialName for o in kind('RE_MDF_MATERIAL')}
print('PASS the names survive the reindexing done by the MDF export')
print('ALL PASSED')
