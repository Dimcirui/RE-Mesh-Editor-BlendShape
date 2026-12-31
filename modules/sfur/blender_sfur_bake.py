"""Bake combed and planted fur into the textures that the game reads.

RG: fur direction in the tangent space of UV0. B: fur length. What is not painted
is kept from the current texture. The texture is written to the mod directory as TEX, and the
SFur entry (and the FurFlowMap binding when it shares the texture) point to it.
Planted fur also gets its own FurDetailMap.
"""
import contextlib
import os
import sys
import tempfile

import bpy
import numpy as np

from ..gen_functions import resolveNativesRoot
from ..i18n import T, prop
from . import bc3
from . import blender_sfur_groom as groom
from . import blender_sfur_plant as plant
from . import blender_sfur_preview as preview
from .sfur_groom_math import rasterize

FLOW = 'FurFlowMap'


def clean_path(path):
    return path.strip().replace('\\', '/').replace('@', '').split('.tex', 1)[0].strip('/')


def is_shared(path):
    """Empty or one of the game's own Null textures, which every other material uses too."""
    path = clean_path(path).lower()
    return not path or os.path.basename(path).startswith('null') or path.startswith('systems/')


def mod_root(context):
    """Folder that logical texture paths start from, or None without a mod directory."""
    directory = context.scene.re_mdf_toolpanel.modDirectory.strip()
    if not directory:
        return None
    root = os.path.normpath(resolveNativesRoot(os.path.normpath(bpy.path.abspath(directory))))
    parts = [part.lower() for part in root.split(os.sep)]
    if 'natives' not in parts:
        return os.path.join(root, 'natives', 'STM')
    return os.path.join(root, 'STM') if parts[-1] == 'natives' else root


def tex_file(context, path):
    from ..tex.file_re_tex import getTexVersionFromGameName
    root, version = mod_root(context), getTexVersionFromGameName(context.scene.re_mdf_toolpanel.activeGame)
    return None if root is None or version == -1 else os.path.join(root, *clean_path(path).split('/')) + f'.tex.{version}'


def mdf_materials(name):
    return [o.re_mdf_material for o in bpy.data.objects if o.get('~TYPE') == 'RE_MDF_MATERIAL' and o.re_mdf_material.materialName == name]


def flow_binding(material, slot=FLOW):
    return next((b for b in material.textureBindingList_items if b.textureType == slot), None)


def shares_flow(data):
    """True when FurFlowMap should follow the grooming texture: same texture already, or none of its own."""
    bindings = [b for b in map(flow_binding, mdf_materials(data.materialName)) if b is not None]
    return bool(bindings) and all(is_shared(b.path) or clean_path(b.path).lower() == clean_path(data.groomingTexturePath).lower() for b in bindings)


def suggest_path(context, data):
    """The current path when the mod already has that file, else a new one beside the material's
    other textures. Also a new one when another fur material uses the same texture: their UVs may overlap."""
    current = clean_path(data.groomingTexturePath)
    others = [e.re_sfur_data for e in groom.fur_entries(context) if e.re_sfur_data != data]
    alone = all(clean_path(other.groomingTexturePath).lower() != current.lower() for other in others)
    if alone and not is_shared(current) and not os.path.isabs(current):
        file = tex_file(context, current)
        if file and os.path.isfile(file):
            return current + '.tex'
    return f'{texture_folder(data)}/{data.materialName}_FM.tex'


def texture_folder(data):
    """Where the material has its own textures."""
    folder = 'art/fur'
    for material in mdf_materials(data.materialName):
        #Others, such as strands and damage, are shared by many materials.
        paths = [clean_path(b.path) for b in material.textureBindingList_items if b.textureType.startswith(('Base', 'Normal'))]
        paths = [p for p in paths if '/' in p and not is_shared(p) and 'mastermaterial' not in p.lower()]
        if paths:
            folder = os.path.dirname(paths[0])
            break
    return folder


def strand_material(obj, entry):
    """Material of the entry when its strands were made here, tiled or by hand."""
    planted = plant.strand_slot(obj) if plant.is_planted(obj.data) else None
    for slot in groom.fur_slots(obj, [entry]):
        material = obj.material_slots[slot].material
        if groom.fur_slots(obj, [entry])[slot] == entry and (plant.tile.is_tiled(material) or slot == planted):
            return material
    return None


def mask_material(obj, entry):
    """Material of the entry when it has a fur mask."""
    return next((obj.material_slots[k].material for k, e in groom.fur_slots(obj, [entry]).items()
        if e == entry and plant.mask.is_masked(obj.material_slots[k].material)), None)


def bake_sources(context):
    """{SFur entry: [combed or planted fur meshes]}"""
    entries, result = groom.fur_entries(context), {}
    for obj in groom.fur_meshes(context, entries):
        for entry in dict.fromkeys(groom.fur_slots(obj, entries).values()):
            if entry is not None and (groom.is_painted(obj.data) or strand_material(obj, entry) is not None or mask_material(obj, entry) is not None):
                result.setdefault(entry, []).append(obj)
    return result


def corner_values(obj, entry):
    """UV, tangent-space direction and length of every fur triangle corner of one mesh; None for what is not painted."""
    vectors, lengths = groom.read_groom(obj.data), groom.read_lengths(obj.data)
    combed = obj.data.attributes.get(groom.ATTRIBUTE) is not None
    slots = [k for k, e in groom.fur_slots(obj, [entry]).items() if e == entry]
    mesh = obj.to_mesh()
    try:
        tangent, bitangent = groom.corner_frames(mesh)
        _, uv = preview._uv(mesh, int(entry.re_sfur_data.groomingTexCoordType))
        loops = groom._ints(mesh.loops, 'vertex_index')
        corner = vectors[loops]
        xy = np.stack((np.sum(corner * tangent, axis=1), np.sum(corner * bitangent, axis=1)), axis=1)
        xy /= np.maximum(np.linalg.norm(xy, axis=1, keepdims=True), 1)
        triangles = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int32)
        mesh.loop_triangles.foreach_get('loops', triangles)
        face = np.isin(groom._ints(mesh.polygons, 'material_index'), slots)
        triangles = triangles.reshape(-1, 3)[face[groom._ints(mesh.loop_triangles, 'polygon_index')]]
        return (uv[triangles].astype(np.float64), xy[triangles] if combed else None,
            None if lengths is None else lengths[loops][triangles][..., None])
    finally:
        obj.to_mesh_clear()


def bake_pixels(context, sources, size):
    """sources: [(entry, meshes)] that share one texture; the current texture of the first is the base.
    Returns (RGBA rows bottom first, share of the filled texels where UVs overlap)."""
    entry, objects = sources[0]
    material = next(slot.material for obj in objects for slot in obj.material_slots
        if preview.matching_material(slot.material, entry.re_sfur_data.materialName))
    base = preview.load_groom(entry, material, context)
    result = np.ones((size, size, 4))
    result[..., :2] = 128 / 255
    if base is not None:
        source = preview.pixels(base)
        if source.shape[:2] == (size, size):
            result[...] = source
        else:
            axis = (np.arange(size) + .5) / size
            uv = np.stack(np.meshgrid(axis, axis), axis=-1).reshape(-1, 2)
            result[...] = preview.bilinear_repeat(source, uv).reshape(size, size, 4)
        result[..., 3] = 1
    parts = [corner_values(obj, entry) for entry, objects in sources for obj in objects]
    share = 0
    for column, channels, scale, tolerance in ((1, slice(0, 2), .5, .15), (2, slice(2, 3), 1, .075)):
        painted = [p for p in parts if p[column] is not None]
        if painted:
            texels, filled, overlap = rasterize(size, size, np.concatenate([p[0] for p in painted]),
                np.concatenate([p[column] for p in painted]), tolerance=tolerance)
            result[filled, channels] = np.round((texels[filled] * scale + 1 - scale) * 255) / 255
            share = max(share, overlap.sum() / max(filled.sum(), 1))
    return result, share


@contextlib.contextmanager
def windows_com():
    """texconv decodes images and makes mipmaps through COM, which Blender does not start in background mode."""
    if sys.platform != 'win32':
        yield
        return
    import ctypes
    started = ctypes.windll.ole32.CoInitializeEx(None, 0) in (0, 1)
    try:
        yield
    finally:
        if started:
            ctypes.windll.ole32.CoUninitialize()


def write_tex(image, file, game):
    from ..tex.re_tex_utils import ImageListToDDS
    with tempfile.TemporaryDirectory() as folder:
        #Not PNG: Blender tags it as sRGB, and texconv then changes the values for a linear format.
        source = os.path.join(folder, 'groom.tga')
        image.filepath_raw, image.file_format = source, 'TARGA_RAW'
        image.save()
        image.filepath_raw = ''
        with windows_com():
            ImageListToDDS([(source, 'BC7_UNORM')], folder, True)
        dds = os.path.join(folder, 'groom.dds')
        if not os.path.isfile(dds):
            raise OSError('DDS conversion failed')
        store_tex(dds, file, game)


def write_levels(levels, file, game):
    with tempfile.TemporaryDirectory() as folder:
        dds = os.path.join(folder, 'strands.dds')
        with open(dds, 'wb') as out:
            out.write(bc3.dds(levels))
        store_tex(dds, file, game)


def store_tex(dds, file, game):
    from ..tex.file_re_tex import getTexVersionFromGameName
    from ..tex.re_tex_utils import DDSToTex
    os.makedirs(os.path.dirname(file), exist_ok=True)
    #Written beside the target first, so that a failure keeps the old file.
    part = file + '.part'
    try:
        DDSToTex([dds], getTexVersionFromGameName(game), part, gameName=game)
        os.replace(part, file)
    finally:
        if os.path.isfile(part):
            os.remove(part)


def forget_cached(context, path):
    """Drop earlier conversions of this path, or Apply Active MDF would show the old texture."""
    from ..mdf.blender_re_mesh_mdf import ADDON_NAME
    cache = context.preferences.addons[ADDON_NAME].preferences.textureCachePath
    if not cache:
        return
    stem = os.path.join(bpy.path.abspath(cache), *clean_path(path).split('/'))
    for extension in ('.png', '.dds'):
        if os.path.isfile(stem + extension):
            os.remove(stem + extension)


def checked_file(context, path):
    """(logical path without extension, file in the mod directory)"""
    path = clean_path(path)
    if is_shared(path) or os.path.isabs(path) or '..' in path.split('/'):
        raise ValueError(T('Not a usable texture path: ') + path)
    file = tex_file(context, path)
    if file is None:
        raise ValueError(T('Set the Mod Directory first'))
    return path, file


def data_texture(name, pixels):
    image = bpy.data.images.new(name, pixels.shape[1], pixels.shape[0], alpha=True)
    image.colorspace_settings.name = 'Non-Color'
    image.alpha_mode = 'CHANNEL_PACKED'
    image.pixels.foreach_set(pixels.astype(np.float32).ravel())
    image.update()
    return image


def suggest_own_path(data, slot, ending):
    """The current texture when it was made for this material, else a new one."""
    own = data.materialName + ending
    for material in mdf_materials(data.materialName):
        binding = flow_binding(material, slot)
        if binding is not None and os.path.basename(clean_path(binding.path)) == own:
            return clean_path(binding.path) + '.tex'
    return f'{texture_folder(data)}/{own}.tex'


def bake_strands(context, entry, objects, path, size):
    """Draw the strands at full size, write them and connect them to the MDF material.
    Returns (file, True when an MDF material uses it)."""
    data = entry.re_sfur_data
    path, file = checked_file(context, path)
    tiled = next((m for m in (strand_material(obj, entry) for obj in objects) if plant.tile.is_tiled(m)), None)
    levels = plant.tile.draw_levels(tiled) if tiled else plant.draw_levels(objects, size)
    return file, connect_texture(context, data, plant.STRANDS, path, file, levels)


def bake_mask(context, entry, objects, path):
    """The fur mask in red of the alpha map, the other channels as they were. Returns as bake_strands."""
    path, file = checked_file(context, path)
    material = next(m for m in (mask_material(obj, entry) for obj in objects) if m is not None)
    levels = plant.mask.get_mask(material).levels()
    return file, connect_texture(context, entry.re_sfur_data, plant.mask.SLOT, path, file, levels)


def connect_texture(context, data, slot, path, file, levels):
    write_levels(levels, file, context.scene.re_mdf_toolpanel.activeGame)
    forget_cached(context, path)
    bindings = [b for b in (flow_binding(m, slot) for m in mdf_materials(data.materialName)) if b is not None]
    for binding in bindings:
        binding.path = path + '.tex'
    return bool(bindings)


def bake_texture(context, sources, path, size, flow):
    """Bake, write and connect one texture. flow: entries whose FurFlowMap follows it. Returns (file, overlap share)."""
    game = context.scene.re_mdf_toolpanel.activeGame
    path, file = checked_file(context, path)
    pixels, overlap = bake_pixels(context, sources, size)
    image = data_texture(os.path.basename(path), pixels)
    try:
        write_tex(image, file, game)
    except Exception:
        bpy.data.images.remove(image)
        raise
    image.pack()
    forget_cached(context, path)
    logical = path + '.tex'
    key = game + ':' + logical.lower()
    for old in bpy.data.images:
        if old.get('re_sfur_groom_path') == key:
            del old['re_sfur_groom_path']
    #The preview finds the image by this key instead of converting the new TEX back.
    image['re_sfur_groom_path'] = key
    for entry, objects in sources:
        data = entry.re_sfur_data
        data.groomingTexturePath = logical
        if entry not in flow:
            continue
        for material in mdf_materials(data.materialName):
            binding = flow_binding(material)
            if binding is not None:
                binding.path = logical
        for obj in objects:
            for slot in obj.material_slots:
                if preview.matching_material(slot.material, data.materialName) and slot.material.node_tree:
                    node = slot.material.node_tree.nodes.get(FLOW)
                    if node is not None and hasattr(node, 'image'):
                        node.image = image
    preview._image_pixels.clear()
    return file, overlap


class SFurBakeItem(bpy.types.PropertyGroup):
    """name: SFur entry object."""
    use: bpy.props.BoolProperty(name='Bake', default=True)
    path: bpy.props.StringProperty(name='Texture Path', description='Path inside the mod, as written to the SFur file')
    has_strands: bpy.props.BoolProperty()
    is_tiled: bpy.props.BoolProperty()
    strand_path: bpy.props.StringProperty(name='Strand Texture Path', description='Texture of the planted fur, as written to the MDF file')
    has_mask: bpy.props.BoolProperty()
    mask_path: bpy.props.StringProperty(name='Mask Texture Path', description='Alpha map with the fur mask, as written to the MDF file')
    has_flow: bpy.props.BoolProperty()
    use_flow: bpy.props.BoolProperty(name='Also Use as FurFlowMap',
        description='Point the FurFlowMap binding of the material to the same texture. Turn this off to keep a separate flow map')


class WM_OT_SFurBake(bpy.types.Operator):
    bl_idname = 're_sfur.bake_groom'
    bl_label = 'Bake to Texture'
    bl_description = ('Write combed direction and length into the grooming texture, and planted fur into the strand texture, in the mod directory.\n'
        'What was not brushed is kept from the current grooming texture')
    bl_options = {'UNDO'}

    items: bpy.props.CollectionProperty(type=SFurBakeItem, options={'SKIP_SAVE'})
    size: bpy.props.EnumProperty(name='Size', items=[(str(n), str(n), '') for n in (256, 512, 1024, 2048)], default='512')
    strand_size: bpy.props.EnumProperty(name='Strand Texture Size', items=[(str(n), str(n), '') for n in (1024, 2048, 4096)], default='4096')

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def collect(self, context):
        self.items.clear()
        for entry, objects in bake_sources(context).items():
            item, data = self.items.add(), entry.re_sfur_data
            item.name = entry.name
            item.path = suggest_path(context, data)
            item.has_flow = any(flow_binding(m) is not None for m in mdf_materials(data.materialName))
            item.use_flow = shares_flow(data)
            materials = [m for m in (strand_material(obj, entry) for obj in objects) if m is not None]
            item.has_strands, item.is_tiled = bool(materials), any(plant.tile.is_tiled(m) for m in materials)
            item.strand_path = suggest_own_path(data, plant.STRANDS, '_Strand_MSK4')
            item.has_mask = any(mask_material(obj, entry) is not None for obj in objects)
            item.mask_path = suggest_own_path(data, plant.mask.SLOT, '_Mask_ATOC')

    def invoke(self, context, event):
        self.collect(context)
        if not self.items:
            self.report({'ERROR'}, T('Nothing is combed or planted yet'))
            return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self, width=560, title=T('Bake to Texture'), confirm_text=T('Bake'))

    def draw(self, context):
        layout = self.layout
        prop(layout, context.scene.re_mdf_toolpanel, 'modDirectory')
        row = layout.row()
        row.prop(self, 'size', expand=True, text=T('Size'))
        if any(item.has_strands and not item.is_tiled for item in self.items):
            row = layout.row()
            row.label(text=T('Strand Texture Size'))
            row.prop(self, 'strand_size', expand=True)
        for item in self.items:
            box = layout.box()
            row = box.row()
            entry = context.scene.objects.get(item.name)
            row.prop(item, 'use', text=entry.re_sfur_data.materialName if entry else item.name)
            column = box.column()
            column.enabled = item.use
            column.prop(item, 'path', text=T('Texture Path'))
            if item.has_strands:
                column.prop(item, 'strand_path', text=T('Strand Texture Path'))
            if item.has_mask:
                column.prop(item, 'mask_path', text=T('Mask Texture Path'))
            if item.has_flow:
                column.prop(item, 'use_flow', text=T('Also Use as FurFlowMap'))
            file = tex_file(context, item.path)
            if file is None:
                column.label(text=T('Set the Mod Directory first'), icon='ERROR')
            elif any(os.path.isfile(tex_file(context, path) or '') for path, used in ((item.path, True),
                    (item.strand_path, item.has_strands), (item.mask_path, item.has_mask)) if used):
                column.label(text=T('The existing file will be overwritten.'), icon='INFO')

    def execute(self, context):
        if not self.items:
            self.collect(context)
        sources = {entry.name: (entry, objects) for entry, objects in bake_sources(context).items()}
        chosen = [item for item in self.items if item.use and item.name in sources]
        if not chosen:
            self.report({'ERROR'}, T('Nothing is combed or planted yet'))
            return {'CANCELLED'}
        groups = {}
        for item in chosen:
            groups.setdefault(clean_path(item.path).lower(), []).append(item)
        done = 0
        for items in groups.values():
            group = [sources[item.name] for item in items]
            names = ', '.join(entry.re_sfur_data.materialName for entry, _ in group)
            flow = [sources[item.name][0] for item in items if item.has_flow and item.use_flow]
            try:
                file, overlap = bake_texture(context, group, items[0].path, int(self.size), flow)
            except Exception as error:
                self.report({'ERROR'}, f'{names}: {error}')
                continue
            done += 1
            print('RE SFUR bake: ' + file)
            if overlap > .005:
                self.report({'WARNING'}, f'{names}: ' + T('UVs overlap where the combing differs, the values were averaged there') + f' ({overlap:.0%})')
        written = set(groups)
        for item in chosen:
            entry, objects = sources[item.name]
            name = entry.re_sfur_data.materialName
            jobs = []
            if item.has_strands:
                jobs.append((item.strand_path, lambda path: bake_strands(context, entry, [o for o in objects if strand_material(o, entry) is not None],
                    path, int(self.strand_size))))
            if item.has_mask:
                jobs.append((item.mask_path, lambda path: bake_mask(context, entry, objects, path)))
            for path, job in jobs:
                if clean_path(path).lower() in written:
                    self.report({'ERROR'}, T('Two textures have the same path: ') + path)
                    continue
                written.add(clean_path(path).lower())
                try:
                    file, connected = job(path)
                except Exception as error:
                    self.report({'ERROR'}, f'{name}: {error}')
                    continue
                done += 1
                print('RE SFUR bake: ' + file)
                if not connected:
                    self.report({'WARNING'}, f'{name}: ' + T('No MDF material has this name, set the texture path yourself') + ': ' + path)
        if not done:
            return {'CANCELLED'}
        preview.request_update()
        self.report({'INFO'}, T('Baked fur textures: ') + str(done))
        return {'FINISHED'}
