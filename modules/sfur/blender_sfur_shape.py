"""Hair shapes drawn by the user: small height pictures that the tiles and the planting brush stamp.

They are kept in the scene, so a file carries the shapes it uses. Shapes saved for
later go to a file in the Blender configuration folder and can be added to any scene.
"""
import base64
import json
import os
import zlib

import bpy
import numpy as np

from ..i18n import T, op, prop
from .sfur_plant_math import COUNT, DOWN, EXTENT, FORMS, SINGLE, STAMP, TUFT, Form, TileMap

SIZE = 128
BUILTIN = {'SINGLE': SINGLE, 'TUFT': TUFT, 'DOWN': DOWN}
_loaded = {} #uid: (data, hairs)
_items = []


def encode(heights):
    return base64.b64encode(zlib.compress(np.round(np.clip(heights, 0, 1) * 255).astype(np.uint8).tobytes(), 9)).decode('ascii')


def decode(data):
    return np.frombuffer(zlib.decompress(base64.b64decode(data)), dtype=np.uint8).reshape(SIZE, SIZE).astype(np.float32) / 255


def load():
    """Give the shapes of all scenes to the drawing code."""
    found = {item.uid: (item.data, item.hairs) for scene in bpy.data.scenes for item in scene.re_sfur_shapes if item.data}
    for uid in [uid for uid in _loaded if uid not in found]:
        del _loaded[uid]
        FORMS.pop(uid, None)
    for uid, values in found.items():
        if _loaded.get(uid) != values:
            FORMS[uid] = Form(decode(values[0]), values[1])
            _loaded[uid] = values


def version():
    return hash(tuple(sorted(_loaded.items())))


def number(shape, name):
    """Shape number for the stamps."""
    if shape != 'CUSTOM':
        return BUILTIN[shape]
    item = bpy.context.scene.re_sfur_shapes.get(name)
    if item is None:
        raise ValueError(T('Choose or draw a hair shape first'))
    if item.uid not in FORMS:
        load()
    return item.uid


def redraw():
    """After a shape changed: draw everything that uses it."""
    from . import blender_sfur_plant as plant
    load()
    plant._maps.clear()
    plant.sync()


def update_hairs(self, context):
    redraw()


class SFurShapePropertyGroup(bpy.types.PropertyGroup):
    """name: shown name."""
    uid: bpy.props.IntProperty()
    data: bpy.props.StringProperty()
    hairs: bpy.props.FloatProperty(name='Shape Width', description='How many hair widths the drawn square spans. 1 for a single hair, more for a tuft',
        default=2.3, min=.3, max=20, soft_max=8, precision=1, update=update_hairs)


def library_file():
    return os.path.join(bpy.utils.user_resource('CONFIG'), 're_mesh_editor_hair_shapes.json')


def read_library():
    """{name: {'data', 'hairs'}}"""
    try:
        with open(library_file(), encoding='utf-8') as file:
            found = json.load(file)
        return {name: value for name, value in found.items() if decode(value['data']) is not None and float(value['hairs']) > 0}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, zlib.error):
        return {}


def add_item(scene, name, heights, hairs):
    used = {item.uid for s in bpy.data.scenes for item in s.re_sfur_shapes} | set(COUNT)
    names = {item.name for item in scene.re_sfur_shapes}
    uid = next(int(u) for u in np.random.default_rng().integers(1000, 2 ** 31 - 1, 1000) if u not in used)
    k, free = 1, name
    while free in names:
        k += 1
        free = f'{name} {k}'
    item = scene.re_sfur_shapes.add()
    item.name, item.uid, item.data = free, uid, encode(heights)
    item.hairs = hairs
    load()
    return item


def builtin_heights(shape):
    """A built-in shape as a picture, to change it."""
    stamp = np.zeros(1, dtype=STAMP)
    stamp['position'], stamp['normal'], stamp['length'], stamp['shape'], stamp['seed'] = (SIZE / 2, SIZE / 2, 0), (0, 0, 1), 1, shape, 1
    #The outer hairs reach a little over the nominal extent.
    stamp['size'] = SIZE / EXTENT[shape] * .95
    drawing = TileMap(SIZE, SIZE, 1.)
    drawing.draw(stamp)
    return drawing.height.reshape(SIZE, SIZE)


def sources(self, context):
    global _items
    _items = [('BLANK', T('Blank'), T('Empty square')), ('SINGLE', T('Single Hair'), ''), ('TUFT', T('Tuft'), ''), ('DOWN', T('Down'), '')]
    _items += [('SAVED:' + name, name, T('Saved shape')) for name in sorted(read_library())]
    return _items


class WM_OT_SFurAddShape(bpy.types.Operator):
    bl_idname = 're_sfur.add_shape'
    bl_label = 'New Shape'
    bl_description = 'Add a hair shape: an empty one or a copy of a built-in one to draw on, or one that was saved'
    bl_options = {'UNDO'}

    source: bpy.props.EnumProperty(name='From', items=sources)
    target: bpy.props.StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        kind, _, name = self.source.partition(':')
        if kind == 'SAVED':
            saved = read_library().get(name)
            if saved is None:
                self.report({'ERROR'}, T('The saved shape could not be read'))
                return {'CANCELLED'}
            item = add_item(context.scene, name, decode(saved['data']), float(saved['hairs']))
        elif kind == 'BLANK':
            item = add_item(context.scene, T('Shape'), np.zeros((SIZE, SIZE)), 4)
        else:
            item = add_item(context.scene, T('Shape'), builtin_heights(BUILTIN[kind]), EXTENT[BUILTIN[kind]])
        use(context, self.target, item.name)
        return {'FINISHED'}


def use(context, target, name):
    """target: what the picker belongs to, the planting brush or the tile of the active mesh."""
    from . import blender_sfur_plant as plant
    from . import blender_sfur_groom as groom
    if target == 'plantShape':
        settings = context.scene.re_sfur_groom
        settings.plantCustom, settings.plantShape = name, 'CUSTOM'
        return
    material = plant.canvas.current_material(context) or plant.tile.fur_material(groom.panel_mesh(context))
    if material is not None:
        material.re_sfur_tile.customShape, material.re_sfur_tile.shape = name, 'CUSTOM'


class WM_OT_SFurSaveShape(bpy.types.Operator):
    bl_idname = 're_sfur.save_shape'
    bl_label = 'Save Shape'
    bl_description = 'Keep this shape for other files. A saved shape of the same name is replaced'

    name: bpy.props.StringProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        item = context.scene.re_sfur_shapes.get(self.name)
        if item is None:
            return {'CANCELLED'}
        saved = read_library()
        saved[item.name] = {'data': item.data, 'hairs': round(item.hairs, 3)}
        part = library_file() + '.part'
        try:
            os.makedirs(os.path.dirname(part), exist_ok=True)
            with open(part, 'w', encoding='utf-8') as file:
                json.dump(saved, file, ensure_ascii=False, indent=1)
            os.replace(part, library_file())
        except OSError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        self.report({'INFO'}, T('Saved shape') + ': ' + item.name)
        return {'FINISHED'}


def draw_picker(layout, data, shape, custom):
    """Row of shapes, and the drawn ones below it."""
    row = layout.row(align=True)
    row.use_property_split = False
    for name, label in (('SINGLE', 'Single Hair'), ('TUFT', 'Tuft'), ('DOWN', 'Down'), ('CUSTOM', 'Custom')):
        row.prop_enum(data, shape, name, text=T(label))
    if getattr(data, shape) != 'CUSTOM':
        return
    scene = bpy.context.scene
    row = layout.row(align=True)
    row.use_property_split = False
    row.prop_search(data, custom, scene, 're_sfur_shapes', text='', icon='OUTLINER_OB_CURVES')
    row.operator_menu_enum('re_sfur.add_shape', 'source', text='', icon='ADD').target = shape
    item = scene.re_sfur_shapes.get(getattr(data, custom))
    if item is not None:
        op(row, 're_sfur.draw_shape', text='', icon='GREASEPENCIL').name = item.name
        op(row, 're_sfur.save_shape', text='', icon='FILE_TICK').name = item.name


def register_shapes():
    bpy.types.Scene.re_sfur_shapes = bpy.props.CollectionProperty(type=SFurShapePropertyGroup)


def unregister_shapes():
    for uid in _loaded:
        FORMS.pop(uid, None)
    _loaded.clear()
    del bpy.types.Scene.re_sfur_shapes
