"""Shell fur on an ordinary mesh: fur material in the MDF collection, SFur entry, optional copy of the mesh."""
import json
import os

import bpy

from ..gen_functions import resolveNativesRoot
from ..i18n import T
from ..mdf.blender_mhwilds_fur import is_noise_fur
from ..mdf.blender_re_fur_strand import GAMES as STRAND_GAMES, is_strand_fur
from . import blender_sfur_groom as groom
from . import blender_sfur_plant as plant
from . import blender_sfur_preview as preview

NEW = '__NEW__'
#Fur of the RE4 jacket collar.
DEFAULTS = {'shellCount': 15, 'shellHeight': .0105, 'bendRate': .77, 'bendRootRate': .1, 'normalTransformRate': .15}
BASE_COLOR = ('BaseDielectricMap', 'BaseAlphaMap', 'BaseMetalMap')
_items = {} #Blender needs the strings of dynamic enums kept alive


def mdf_owner(material):
    """MDF material object of a Blender material."""
    if material is None:
        return None
    owners = [o for o in bpy.data.objects if o.get('~TYPE') == 'RE_MDF_MATERIAL' and o.users_collection]
    name = groom.logical_name(material)
    return (next((o for o in owners if o.re_mdf_material.linkedMaterial == material), None)
        or next((o for o in owners if o.re_mdf_material.materialName == name), None))


def is_fur_owner(owner, game):
    names = {p.prop_name for p in owner.re_mdf_material.propertyList_items}
    return is_strand_fur(game, names) or is_noise_fur(game, names)


def is_fur_material(material, game):
    if material is None:
        return False
    owner = mdf_owner(material)
    return preview.fur_surface_node(material.node_tree) is not None or owner is not None and is_fur_owner(owner, game)


def template_items(self, context):
    """Fur materials of the active MDF collection, then the presets of the game."""
    from ..mdf.re_mdf_presets import PRESET_DIR
    panel, items = context.scene.re_mdf_toolpanel, []
    if panel.mdfCollection is not None:
        found = [o for o in panel.mdfCollection.all_objects if o.get('~TYPE') == 'RE_MDF_MATERIAL' and is_fur_owner(o, panel.activeGame)]
        #The fur with the most similar name first.
        obj = context.active_object
        name = groom.logical_name(obj.active_material) if obj is not None and obj.active_material else ''
        found.sort(key=lambda o: -len(os.path.commonprefix((name, o.re_mdf_material.materialName))))
        items += [('MDF:' + o.name, o.re_mdf_material.materialName, '') for o in found]
    folder = os.path.join(PRESET_DIR, panel.activeGame)
    if os.path.isdir(folder):
        items += [('PRESET:' + f, T('Preset') + ': ' + f[:-5], '') for f in sorted(os.listdir(folder)) if f.startswith('Shell Fur') and f.endswith('.json')]
    _items['template'] = items or [('NONE', T('None'), '')]
    return _items['template']


def sfur_items(self, context):
    found = [c for c in bpy.data.collections if c.get('~TYPE') == 'RE_SFUR_COLLECTION']
    active = context.scene.re_mdf_toolpanel.sFurCollection
    found.sort(key=lambda c: c != active)
    _items['sfur'] = [(c.name, c.name, '') for c in found] + [(NEW, T('New Collection'), '')]
    return _items['sfur']


def add_owner(context, template, name, original):
    """New MDF material made from a template, with the base color texture of the original one."""
    from ..mdf.re_mdf_presets import PRESET_DIR, readPresetJSON
    from ..mdf.re_mdf_propertyGroups import getMaterialObjectName
    panel = context.scene.re_mdf_toolpanel
    kind, _, source = template.partition(':')
    if kind == 'MDF':
        owner = bpy.data.objects[source].copy()
        panel.mdfCollection.objects.link(owner)
    else:
        owner = readPresetJSON(os.path.join(PRESET_DIR, panel.activeGame, source))
        if not owner:
            raise ValueError(T('The material preset could not be read'))
    data = owner.re_mdf_material
    data.linkedMaterial = None
    data.materialName, data.gameName = name, panel.activeGame
    used = {o.name.split(' (')[0] for o in panel.mdfCollection.all_objects if o != owner}
    number = next(k for k in range(1000) if f'Material {k:02d}' not in used)
    #Exporting reads the material name back from the object name.
    owner.name = f'Material {number:02d} ({name})'
    owner.name = getMaterialObjectName(f'Material {number:02d}', owner)
    if original is not None:
        paths = {b.textureType: b.path for b in original.re_mdf_material.textureBindingList_items}
        for binding in data.textureBindingList_items:
            if binding.textureType in BASE_COLOR and paths.get(binding.textureType):
                binding.path = paths[binding.textureType]
    return owner


def build_material(context, owner, material, planted):
    """Node graph of one material, the same as Apply Active MDF makes."""
    from ..mdf.blender_re_mesh_mdf import importMDF
    from ..mdf.file_re_mdf import getMDFVersionToGameName
    from ..mdf.re_mdf_live_preview import _snapshot
    panel = context.scene.re_mdf_toolpanel
    file, source = _snapshot(owner, {'version': getMDFVersionToGameName(panel.activeGame)})
    if planted:
        #The planted strands replace this texture, so it need not be available.
        for texture in source.textureList:
            if texture.textureType == plant.STRANDS:
                texture.texturePath = 'systems/rendering/NullWhite.tex'
    directory = resolveNativesRoot(os.path.realpath(bpy.path.abspath(panel.modDirectory))) if panel.modDirectory else ''
    build = lambda: importMDF(file, {source.materialName: material}, panel.loadUnusedTextures, panel.loadUnusedProps, panel.useBackfaceCulling,
        False, chunkPath=directory, gameName=panel.activeGame, arrangeNodes=True)
    build()
    missing = json.loads(material.get('re_mdf_preview_missing_textures', '[]'))
    if missing:
        #Fur can be made before its other textures exist. Only the preview uses the stand-ins.
        for texture in source.textureList:
            if texture.texturePath in str(missing):
                normal = 'normal' in texture.textureType.lower()
                texture.texturePath = 'systems/rendering/' + ('NullNormalRoughness.tex' if normal else 'NullGray.tex' if texture.textureType in BASE_COLOR else 'NullWhite.tex')
        build()
    owner.re_mdf_material.linkedMaterial = material


class WM_OT_SFurSetupMesh(bpy.types.Operator):
    bl_idname = 're_sfur.setup_mesh'
    bl_label = 'Create Shell Fur'
    bl_description = ('Give the active mesh shell fur: adds a fur material to the active MDF collection and an entry to an SFur collection.\n'
        'Missing collections are created')
    bl_options = {'UNDO'}

    sfur: bpy.props.EnumProperty(name='SFur Collection', items=sfur_items)
    template: bpy.props.EnumProperty(name='Fur Material', items=template_items)
    use_copy: bpy.props.BoolProperty(name='Create a Shell Fur Copy of the Mesh',
        description='Put the fur on a copy just below the surface and leave the mesh as it is')
    strands: bpy.props.EnumProperty(name='Strands', default='TILE', items=[
        ('TILE', 'Tiled', 'A small seamless pattern repeats over the fur. Fine and dense, but every repeat looks the same'),
        ('STRANDS', 'By Hand', 'Start bare and plant every hair with a brush on one large texture. Free, but coarser'),
        ('KEEP', 'From Material', 'Keep the strand texture of the fur material')])
    size: bpy.props.EnumProperty(name='Size', items=[(str(n), str(n), '') for n in (1024, 2048, 4096)], default='2048')

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return context.mode == 'OBJECT' and obj is not None and obj.type == 'MESH' and obj.get('~TYPE') not in preview.HELPERS

    def names(self, context):
        """(material, is it fur already, name for a new one)"""
        obj = context.active_object
        material, game = obj.active_material, context.scene.re_mdf_toolpanel.activeGame
        if is_fur_material(material, game):
            return material, True, groom.logical_name(material)
        old = groom.logical_name(material) if material else obj.name.split('__', 1)[-1].split('.')[0]
        return material, False, plant.free_name(old + '_Fur')

    def invoke(self, context, event):
        material, fur, _ = self.names(context)
        self.use_copy = material is not None and not fur
        return context.window_manager.invoke_props_dialog(self, width=400, title=T('Create Shell Fur'), confirm_text=T('Create'))

    def draw(self, context):
        layout, panel = self.layout, context.scene.re_mdf_toolpanel
        material, fur, name = self.names(context)
        if len(sfur_items(self, context)) > 1:
            layout.prop(self, 'sfur', text=T('SFur Collection'))
        if fur:
            layout.label(text=T('The material is shell fur already: ') + name, icon='MATERIAL')
        else:
            layout.prop(self, 'template', text=T('Fur Material'))
            target = panel.mdfCollection.name if panel.mdfCollection else T('New Collection')
            layout.label(text=f'{T("Added to the MDF")}: {name}  →  {target}', icon='MATERIAL')
            row = layout.row()
            row.enabled = material is not None
            row.prop(self, 'use_copy', text=T('Create a Shell Fur Copy of the Mesh'))
        if panel.activeGame in STRAND_GAMES:
            row = layout.row(align=True)
            for mode, label in (('TILE', 'Tiled'), ('STRANDS', 'By Hand'), ('KEEP', 'From Material')):
                row.prop_enum(self, 'strands', mode, text=T(label))
            if self.strands == 'STRANDS':
                row = layout.row()
                row.prop(self, 'size', expand=True, text=T('Size'))

    def execute(self, context):
        obj, panel = context.active_object, context.scene.re_mdf_toolpanel
        material, fur, name = self.names(context)
        planting = self.strands != 'KEEP' and panel.activeGame in STRAND_GAMES
        if panel.activeGame not in preview.GAMES:
            self.report({'ERROR'}, T('Shell fur is not supported for the active game'))
            return {'CANCELLED'}
        if not obj.data.uv_layers:
            self.report({'ERROR'}, T('The mesh has no UV map'))
            return {'CANCELLED'}
        if not fur and self.template == 'NONE':
            self.report({'ERROR'}, T('There is no fur material to start from. Import an MDF that has one.'))
            return {'CANCELLED'}
        parent = next((c for c in obj.users_collection if c.get('~TYPE') == 'RE_MESH_COLLECTION'), None) or obj.users_collection[0]
        stem = parent.name.split('.mesh')[0]
        owner = mdf_owner(material)
        #The previous fur entry is the best guess for the new one.
        pattern = owner if fur else bpy.data.objects.get(self.template.partition(':')[2])
        if not fur:
            if panel.mdfCollection is None:
                from ..mdf.blender_re_mdf import createMDFCollection
                createMDFCollection(stem + '.mdf2')
            try:
                owner, original = add_owner(context, self.template, name, owner), owner
            except ValueError as error:
                self.report({'ERROR'}, str(error))
                return {'CANCELLED'}
            old, material = material, bpy.data.materials.new(name)
            slot = obj.active_material_index
            if self.use_copy and old is not None:
                obj = plant.copy_mesh(obj, slot, material, name)
            else:
                if old is None:
                    obj.data.materials.append(material) if not obj.data.materials else obj.data.materials.__setitem__(slot, material)
                else:
                    obj.data.materials[slot] = material
                obj.name = plant.mesh_name(obj, name)
        if owner is not None and preview.fur_surface_node(material.node_tree) is None:
            build_material(context, owner, material, planting)
        self.add_entry(context, name, pattern, stem)
        if panel.meshCollection is None or obj.name not in panel.meshCollection.all_objects:
            if obj.users_collection[0] != context.scene.collection:
                panel.meshCollection = obj.users_collection[0]
        groom.clear_surface()
        plant.select_only(context, obj)
        if planting:
            slot = plant.strand_slot(obj)
            if slot is None:
                self.report({'WARNING'}, T('Planting needs an RE4 or RE9 shell fur material. Apply the MDF first.'))
            else:
                plant.begin(self, context, obj, slot, int(self.size), self.strands)
        else:
            plant.refresh_preview(self, context)
        groom.redraw(context)
        return {'FINISHED'}

    def add_entry(self, context, name, pattern, stem):
        from .blender_re_sfur import createCurveEmpty, createSFurCollection
        panel = context.scene.re_mdf_toolpanel
        if self.sfur == NEW:
            createSFurCollection(stem + '.sfur')
        else:
            panel.sFurCollection = bpy.data.collections[self.sfur]
        used = [o for o in panel.sFurCollection.all_objects if o.get('~TYPE') == 'RE_SFUR_ENTRY']
        if any(o.re_sfur_data.materialName == name for o in used):
            return
        like = next((o for o in groom.fur_entries(context) if pattern is not None and pattern.get('~TYPE') == 'RE_MDF_MATERIAL'
            and o.re_sfur_data.materialName == pattern.re_mdf_material.materialName), None)
        label = f'Shell Fur {len(used):02d} ({name})'
        if like is not None:
            entry = like.copy()
            entry.name = label
            panel.sFurCollection.objects.link(entry)
        else:
            entry = createCurveEmpty(label, [('~TYPE', 'RE_SFUR_ENTRY')], None, panel.sFurCollection)
            for key, value in DEFAULTS.items():
                setattr(entry.re_sfur_data, key, value)
        entry.re_sfur_data.materialName = name
        #A grooming texture belongs to the UVs of one mesh. Fur starts upright without it.
        entry.re_sfur_data.groomingTexturePath = ''
