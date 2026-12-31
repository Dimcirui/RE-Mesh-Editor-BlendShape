"""Bake combed fur into the grooming texture that the game reads.

RG: fur direction in the tangent space of UV0. B: fur length. What is not painted
is kept from the current texture. The texture is written to the mod directory as TEX, and the
SFur entry (and the FurFlowMap binding when it shares the texture) point to it.
"""
import contextlib
import os
import sys
import tempfile

import bpy
import numpy as np

from ..gen_functions import resolveNativesRoot
from ..i18n import T, prop
from . import blender_sfur_groom as groom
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


def flow_binding(material):
    return next((b for b in material.textureBindingList_items if b.textureType == FLOW), None)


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
    folder = 'art/fur'
    for material in mdf_materials(data.materialName):
        paths = [clean_path(b.path) for b in material.textureBindingList_items]
        paths = [p for p in paths if '/' in p and not is_shared(p) and 'mastermaterial' not in p.lower()]
        if paths:
            folder = os.path.dirname(paths[0])
            break
    return f'{folder}/{data.materialName}_FM.tex'


def bake_sources(context):
    """{SFur entry: [fur meshes with a combed direction or length]}"""
    entries, result = groom.fur_entries(context), {}
    for obj in groom.fur_meshes(context, entries):
        if not groom.is_painted(obj.data):
            continue
        for entry in dict.fromkeys(groom.fur_slots(obj, entries).values()):
            if entry is not None:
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
    from ..tex.file_re_tex import getTexVersionFromGameName
    from ..tex.re_tex_utils import DDSToTex, ImageListToDDS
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


def bake_texture(context, sources, path, size, flow):
    """Bake, write and connect one texture. flow: entries whose FurFlowMap follows it. Returns (file, overlap share)."""
    game = context.scene.re_mdf_toolpanel.activeGame
    path = clean_path(path)
    if is_shared(path) or os.path.isabs(path) or '..' in path.split('/'):
        raise ValueError(T('Not a usable texture path: ') + path)
    file = tex_file(context, path)
    if file is None:
        raise ValueError(T('Set the Mod Directory first'))
    pixels, overlap = bake_pixels(context, sources, size)
    image = bpy.data.images.new(os.path.basename(path), size, size, alpha=True)
    try:
        image.colorspace_settings.name = 'Non-Color'
        image.alpha_mode = 'CHANNEL_PACKED'
        image.pixels.foreach_set(pixels.astype(np.float32).ravel())
        image.update()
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
    has_flow: bpy.props.BoolProperty()
    use_flow: bpy.props.BoolProperty(name='Also Use as FurFlowMap',
        description='Point the FurFlowMap binding of the material to the same texture. Turn this off to keep a separate flow map')


class WM_OT_SFurBake(bpy.types.Operator):
    bl_idname = 're_sfur.bake_groom'
    bl_label = 'Bake to Texture'
    bl_description = ('Write the combed direction and length into the grooming texture in the mod directory.\n'
        'What was not brushed is kept from the current texture')
    bl_options = {'UNDO'}

    items: bpy.props.CollectionProperty(type=SFurBakeItem, options={'SKIP_SAVE'})
    size: bpy.props.EnumProperty(name='Size', items=[(str(n), str(n), '') for n in (256, 512, 1024, 2048)], default='512')

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def collect(self, context):
        self.items.clear()
        for entry in bake_sources(context):
            item, data = self.items.add(), entry.re_sfur_data
            item.name = entry.name
            item.path = suggest_path(context, data)
            item.has_flow = any(flow_binding(m) is not None for m in mdf_materials(data.materialName))
            item.use_flow = shares_flow(data)

    def invoke(self, context, event):
        self.collect(context)
        if not self.items:
            self.report({'ERROR'}, T('Nothing is combed yet'))
            return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self, width=560, title=T('Bake to Texture'), confirm_text=T('Bake'))

    def draw(self, context):
        layout = self.layout
        prop(layout, context.scene.re_mdf_toolpanel, 'modDirectory')
        row = layout.row()
        row.prop(self, 'size', expand=True, text=T('Size'))
        for item in self.items:
            box = layout.box()
            row = box.row()
            entry = context.scene.objects.get(item.name)
            row.prop(item, 'use', text=entry.re_sfur_data.materialName if entry else item.name)
            column = box.column()
            column.enabled = item.use
            column.prop(item, 'path', text=T('Texture Path'))
            if item.has_flow:
                column.prop(item, 'use_flow', text=T('Also Use as FurFlowMap'))
            file = tex_file(context, item.path)
            if file is None:
                column.label(text=T('Set the Mod Directory first'), icon='ERROR')
            elif os.path.isfile(file):
                column.label(text=T('The existing file will be overwritten.'), icon='INFO')

    def execute(self, context):
        if not self.items:
            self.collect(context)
        sources = {entry.name: (entry, objects) for entry, objects in bake_sources(context).items()}
        chosen = [item for item in self.items if item.use and item.name in sources]
        if not chosen:
            self.report({'ERROR'}, T('Nothing is combed yet'))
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
        if not done:
            return {'CANCELLED'}
        preview.request_update()
        self.report({'INFO'}, T('Baked grooming textures: ') + str(done))
        return {'FINISHED'}
