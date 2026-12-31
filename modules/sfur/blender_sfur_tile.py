"""Tiled strands: a small seamless strand texture made from a few settings and repeated over the fur.

The settings belong to the material, because the strand texture and its tiling do.
The image is only a drawing of them, made again after undo and after loading. Hairs
have a fixed width in texels; their width in millimetres sets how often the texture
repeats, so thin hairs stay as sharp as thick ones.
"""
import bpy
import numpy as np

from ..i18n import T, op, prop
from . import blender_sfur_groom as groom
from . import blender_sfur_plant as plant
from . import blender_sfur_preview as preview
from .sfur_plant_math import BLUE, STAMP, draw_tile, tile_stamps, uv_metres

HAIR = 6 #texels, as wide as in the strand maps of the game
STAMPS = 're_sfur_tile_stamps' #[side of the square, stamps]; only when the pattern was edited by hand
_drawn = {} #settings of the last drawing, by session_uid of the image


def is_tiled(material):
    return material is not None and material.re_sfur_tile.mode == 'TILE'


def height_curve(material):
    node = material.node_tree.nodes.get('Fur_HeightCurve') if material.node_tree else None
    return node.outputs[0].default_value if node else 1.


def is_edited(material):
    return STAMPS in material


def extent(material):
    """Side of the square in which the stamps lie. A hair of the set width is HAIR long there."""
    return int(material[STAMPS][0]) if is_edited(material) else int(material.re_sfur_tile.size)


def read_stamps(material):
    """The pattern: edited by hand, or made from the settings."""
    if is_edited(material):
        return np.frombuffer(np.array(material[STAMPS], dtype=np.int32)[1:].tobytes(), dtype=STAMP).copy()
    settings = material.re_sfur_tile
    return tile_stamps(int(settings.size), HAIR, HAIR * settings.tileGap, plant.shapes.number(settings.shape, settings.customShape),
        settings.tileLength, settings.tileRandom, settings.tileSeed)


def write_stamps(material, stamps, side):
    """stamps: None to go back to the pattern made from the settings."""
    #Removed first, see plant.write_stamps.
    if STAMPS in material:
        del material[STAMPS]
    if stamps is not None:
        material[STAMPS] = np.append(np.int32(side), np.frombuffer(stamps.tobytes(), dtype=np.int32))


def draw_levels(material):
    """RGBA rows (bottom first) of the texture and its smaller levels, each drawn from the strands."""
    size, stamps, side = int(material.re_sfur_tile.size), read_stamps(material), extent(material)
    return [draw_tile(stamps, size >> level, side, height_curve(material)) for level in range(plant.LEVELS)]


def users(material):
    """[(mesh object, slot index)] of the fur made with the material."""
    return [(obj, slot.slot_index) for obj in bpy.context.scene.objects if obj.type == 'MESH' and obj.get('~TYPE') not in preview.HELPERS
        for slot in obj.material_slots if slot.material == material]


def repeats(material):
    """(repeats along u, along v, width and height of one tile in metres)"""
    settings, positions, uvs = material.re_sfur_tile, [], []
    for obj, slot in users(material):
        mesh = obj.data
        mesh.calc_loop_triangles()
        count = len(mesh.loop_triangles)
        if not count or not mesh.uv_layers:
            continue
        corners, loops = np.empty(count * 3, dtype=np.int32), np.empty(count * 3, dtype=np.int32)
        mesh.loop_triangles.foreach_get('vertices', corners)
        mesh.loop_triangles.foreach_get('loops', loops)
        fur = groom._ints(mesh.polygons, 'material_index')[groom._ints(mesh.loop_triangles, 'polygon_index')] == slot
        positions.append(groom._vectors(mesh.vertices, 'co')[corners.reshape(-1, 3)[fur]].astype(np.float64) * plant.object_scale(obj))
        uvs.append(preview._uv(mesh, 0)[1][loops.reshape(-1, 3)[fur]].astype(np.float64))
    u, v = uv_metres(np.concatenate(positions), np.concatenate(uvs)) if positions else (1., 1.)
    width, height = tile_metres(material)
    return u / width, v / height, width, height


def tile_metres(material):
    """Width and height of one tile on the surface."""
    settings = material.re_sfur_tile
    side, stretch = settings.tileWidth / 1000 * extent(material) / HAIR, settings.tileRatio ** .5
    return side * stretch, side / stretch


def tile_image(material):
    """The image of the material. Kept for good once made and filled in place."""
    settings = material.re_sfur_tile
    size, image = int(settings.size), settings.image
    if image is None:
        image = settings.image = bpy.data.images.new(material.name + ' Strand Tile', size, size, alpha=True)
        image.generated_color = (.5, .5, BLUE, 0)
        image.colorspace_settings.name = 'Non-Color'
        image.alpha_mode = 'CHANNEL_PACKED'
        #Tells the preview that the shells do not depend on it.
        image[plant.SIZE] = size
    elif tuple(image.size) != (size, size):
        image.scale(size, size)
    return image


def show(material):
    """Draw the texture when its settings changed, and show it in the material and its preview copy."""
    settings = material.re_sfur_tile
    key = drawing_key(material)
    if settings.image is None or _drawn.get(settings.image.session_uid) != key:
        try:
            stamps = read_stamps(material)
        except ValueError:
            #A custom shape that is not chosen yet. The last pattern stays.
            stamps = None if settings.image is not None else np.zeros(0, dtype=STAMP)
        if stamps is not None:
            size = int(settings.size)
            upload(material, draw_tile(stamps, size, extent(material), height_curve(material)), key)
    plant.connect_image(material, settings.image)


def drawing_key(material):
    settings = material.re_sfur_tile
    pattern = (np.array(material[STAMPS], dtype=np.int32).tobytes(),) if is_edited(material) else (
        settings.shape, settings.customShape, settings.tileGap, settings.tileLength, settings.tileRandom, settings.tileSeed)
    return settings.size, height_curve(material), plant.shapes.version(), hash(pattern)


def upload(material, texels, key):
    image = tile_image(material)
    image.pixels.foreach_set(texels.ravel())
    image.update()
    _drawn[image.session_uid] = key
    plant.canvas.redraw()


def update_pattern(self, context):
    #An edited pattern stays; the settings are for the brush then.
    if self.mode == 'TILE' and not is_edited(self.id_data):
        show(self.id_data)


def update_scale(self, context):
    if self.mode == 'TILE':
        x, y, _, _ = repeats(self.id_data)
        plant.set_tiling(self.id_data, (x, y, 0., 0.))
        plant.canvas.fit(self.id_data)


def update_size(self, context):
    if self.mode == 'TILE':
        show(self.id_data)
    update_scale(self, context)


def update_mode(self, context):
    material = self.id_data
    if self.mode == 'TILE':
        show(material)
        update_scale(self, context)
        return
    plant.set_tiling(material, (1., 1., 0., 0.))
    for obj, _ in users(material):
        if plant.strand_slot(obj) is not None:
            if not plant.is_planted(obj.data):
                plant.start(obj.data, 2048)
            plant.get_map(obj)


class SFurTilePropertyGroup(bpy.types.PropertyGroup):
    mode: bpy.props.EnumProperty(name='Strand Mode', default='STRANDS', update=update_mode, items=[
        ('TILE', 'Tiled', 'A small seamless pattern repeats over the fur. Fine and dense, but every repeat looks the same'),
        ('STRANDS', 'By Hand', 'Every hair is planted by hand on one large texture. Free, but coarser')])
    image: bpy.props.PointerProperty(type=bpy.types.Image)
    shape: bpy.props.EnumProperty(name='Shape', default='SINGLE', update=update_pattern, items=[
        ('SINGLE', 'Single Hair', 'One pointed hair'),
        ('TUFT', 'Tuft', 'Seven hairs close together, the middle one longest'),
        ('DOWN', 'Down', 'A small patch of fine, soft hairs'),
        ('CUSTOM', 'Custom', 'A shape you draw yourself')])
    customShape: bpy.props.StringProperty(name='Custom Shape', description='Drawn hair shape to use', update=update_pattern)
    tileWidth: bpy.props.FloatProperty(name='Hair Width', description='Width of one hair at the root, in millimetres. Thinner hairs repeat the pattern more often',
        default=.4, min=.05, max=20, soft_min=.15, soft_max=3, precision=2, update=update_scale)
    tileRatio: bpy.props.FloatProperty(name='XY Ratio', description='Stretches the pattern. At 1 the hairs are round, above 1 they get wider along X of the UV map, below 1 along Y',
        default=1, min=.1, max=10, soft_min=.25, soft_max=4, precision=2, update=update_scale)
    tileGap: bpy.props.FloatProperty(name='Spacing', description='Distance between the hairs. At 1 they just touch',
        default=1, min=.6, max=10, soft_max=4, precision=2, update=update_pattern)
    tileLength: bpy.props.FloatProperty(name='Hair Length', description='Length of the hairs. 1 is the full length at that place',
        default=1, min=.05, max=1, subtype='FACTOR', update=update_pattern)
    tileRandom: bpy.props.FloatProperty(name='Random', description='How much the hairs differ in length and width',
        default=.9, min=0, max=1, subtype='FACTOR', update=update_pattern)
    tileSeed: bpy.props.IntProperty(name='Seed', description='Another arrangement of the same hairs', default=0, min=0, max=9999, update=update_pattern)
    size: bpy.props.EnumProperty(name='Texture Size', description='A larger texture repeats less often, with hairs of the same width',
        items=[(str(n), str(n), '') for n in (256, 512, 1024)], default='512', update=update_size)


def fur_material(obj):
    """The material whose strands can be edited, else None."""
    slot = plant.strand_slot(obj) if obj is not None else None
    return None if slot is None else obj.material_slots[slot].material


def draw_settings(layout, obj):
    material = fur_material(obj)
    if material is None or not (is_tiled(material) or plant.is_planted(obj.data)):
        op(layout, 're_sfur.start_planting', icon='OUTLINER_OB_CURVES')
        return
    settings = material.re_sfur_tile
    plant.draw_modes(layout, settings)
    if not is_tiled(material):
        op(layout, 're_sfur.start_planting', icon='OUTLINER_OB_CURVES')
        return
    plant.shapes.draw_picker(layout, settings, 'shape', 'customShape')
    column = layout.column()
    column.use_property_split = True
    for name in ('tileWidth', 'tileRatio', 'tileGap', 'tileLength', 'tileRandom', 'tileSeed'):
        prop(column, settings, name)
    row = column.row()
    row.prop(settings, 'size', expand=True, text=T('Size'))
    node = material.node_tree.nodes.get(plant.TILING)
    if node is not None and len(node.inputs) > 1:
        x, y = (node.inputs[k].default_value for k in (0, 1))
        layout.label(text=f'{T("Repeats")}: {x:.1f} × {y:.1f}', icon='TEXTURE')
    if is_edited(material):
        layout.label(text=T('Edited by hand. The settings above are for the brush.'), icon='INFO')
    plant.canvas.draw_buttons(layout, material)


def sync():
    for material in bpy.data.materials:
        if is_tiled(material) and not material.get('re_sfur_material_source') and not material.get(plant.canvas.CLONE) and material.node_tree and material.node_tree.nodes.get(plant.STRANDS):
            show(material)


def register_tile():
    bpy.types.Material.re_sfur_tile = bpy.props.PointerProperty(type=SFurTilePropertyGroup)


def unregister_tile():
    _drawn.clear()
    del bpy.types.Material.re_sfur_tile
