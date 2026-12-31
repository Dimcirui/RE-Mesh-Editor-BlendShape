"""Planting brush for shell fur: strands placed one by one instead of a repeating strand texture.

The stamps are stored on the mesh, so they are saved and undone with it. The
image is only a drawing of them: it is made again after undo and after loading.
Works on materials with a strand-length map (RE4, RE9), used without tiling.
"""
import re

import bpy
import numpy as np
from bpy.app.handlers import persistent
from bpy_extras import view3d_utils
from mathutils.bvhtree import BVHTree

from ..i18n import T, prop
from ..mdf.blender_mhwilds_fur import STRAND_SURFACE
from ..mdf.blender_re_fur_strand import GAMES
from . import blender_sfur_groom as groom
from . import blender_sfur_preview as preview
from .sfur_preview_math import bilinear_repeat
from .sfur_plant_math import BLUE, STAMP, StrandMap, extent_of, scatter

STAMPS = 're_sfur_plants'
IMAGE = 're_sfur_plant_image'
SIZE = 're_sfur_plant_size'
STRANDS = 'FurDetailMap'
TILING = 'FurDetailMap_Tiling_Offset'
MAX_CANDIDATES = 250 #per dab
BARE = .02 #darker mask pixels grow nothing
INSET = .00015 #metres
LEVELS = 3 #of the baked texture

_maps = {} #by session_uid of the mesh


def object_scale(obj):
    return max(abs(np.linalg.det(np.array(obj.matrix_world)[:3, :3])) ** (1 / 3), 1e-9)


def is_planted(mesh):
    return SIZE in mesh


def read_stamps(mesh):
    data = np.array(mesh.get(STAMPS, [0]), dtype=np.int32)
    return np.frombuffer(data[:-1].tobytes(), dtype=STAMP).copy()


def write_stamps(mesh, stamps):
    #Removed first: Blender 5.1 keeps the old length when an array or bytes property is
    #overwritten from a buffer, which loses data or crashes. The extra number at the end
    #keeps the array from being empty.
    if STAMPS in mesh:
        del mesh[STAMPS]
    mesh[STAMPS] = np.append(np.frombuffer(stamps.tobytes(), dtype=np.int32), np.int32(0))


def strand_slot(obj):
    """Index of the first fur slot whose material has a strand map, else None."""
    for index in groom.fur_slots(obj, groom.fur_entries(bpy.context)):
        tree = obj.material_slots[index].material.node_tree
        if tree and tree.nodes.get(STRAND_SURFACE) and tree.nodes.get(STRANDS):
            return index
    return None


def read_mask(settings):
    """Brightness rows (bottom first) of the planting mask, or None without a mask."""
    image = settings.plantMask
    if image is None:
        return None
    width, height = image.size
    if not width or not height or len(image.pixels) != width * height * image.channels:
        raise ValueError(T('The planting mask could not be read: ') + image.name)
    pixels = np.empty(width * height * image.channels, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    pixels = pixels.reshape(height, width, image.channels)
    gray = np.clip(pixels[..., :3 if image.channels > 2 else 1].mean(axis=2, keepdims=True), 0, 1)
    return 1 - gray if settings.plantMaskInvert else gray


class PlantMap:
    """The strand map of one mesh, in step with the stamps drawn on it."""

    def __init__(self, obj, size=None):
        mesh = obj.data
        slot = strand_slot(obj)
        if slot is None:
            raise ValueError(T('Planting needs an RE4 or RE9 shell fur material. Apply the MDF first.'))
        self.material = obj.material_slots[slot].material
        mesh.calc_loop_triangles()
        count = len(mesh.loop_triangles)
        corners, loops = np.empty(count * 3, dtype=np.int32), np.empty(count * 3, dtype=np.int32)
        mesh.loop_triangles.foreach_get('vertices', corners)
        mesh.loop_triangles.foreach_get('loops', loops)
        faces = groom._ints(mesh.loop_triangles, 'polygon_index')
        fur = groom._ints(mesh.polygons, 'material_index')[faces] == slot
        _, uv = preview._uv(mesh, 0)
        corners = corners.reshape(-1, 3)[fur]
        points = groom._vectors(mesh.vertices, 'co')
        curve = self.material.node_tree.nodes.get('Fur_HeightCurve')
        self.map = StrandMap(size or int(mesh[SIZE]), points[corners], uv[loops.reshape(-1, 3)[fur]], curve.outputs[0].default_value if curve else 1.)
        self.stamps = np.zeros(0, dtype=STAMP)
        self.stale = np.zeros(len(self.map.middle), dtype=bool)
        self.dirty = True
        self.tree = None

    def find_uv(self, points, normals):
        """UV of points on the surface."""
        shape = self.map
        if self.tree is None:
            corners = shape.position.reshape(-1, 3)
            self.tree = BVHTree.FromPolygons(corners.tolist(), np.arange(len(corners)).reshape(-1, 3).tolist())
        #From just above, so that the other side of a thin sheet is not nearer.
        t = np.array([self.tree.find_nearest(p)[2] for p in (points + normals * 1e-4).tolist()], dtype=int)
        return shape.uv[t, 0] + np.einsum('nj,njk->nk', points - shape.position[t, 0], shape.back[t])

    def add(self, stamps):
        self.map.draw(stamps)
        self.stamps = np.concatenate((self.stamps, stamps))
        self.dirty = True

    def remove(self, rows):
        """Take stamps away. The picture follows with the next redraw."""
        gone = np.zeros(len(self.stamps), dtype=bool)
        gone[rows] = True
        self.stale[self.map.near(self.stamps[gone])[:, 1]] = True
        self.stamps = self.stamps[~gone]
        self.dirty = True

    def redraw(self):
        """Clear the triangles that lost stamps and draw what is left on them."""
        if not self.stale.any():
            return
        self.map.erase(self.stale)
        left = np.unique(self.map.near(self.stamps, self.stale)[:, 0])
        self.map.draw(self.stamps[left], self.stale)
        self.stale[:] = False

    def match(self, stamps):
        """Draw the difference to another set of stamps."""
        gone = np.flatnonzero(~np.isin(self.stamps['seed'], stamps['seed']))
        new = stamps[~np.isin(stamps['seed'], self.stamps['seed'])]
        if len(gone) > 500 or len(gone) and len(gone) == len(self.stamps):
            self.map.clear()
            self.stale[:] = False
            self.stamps, new = self.stamps[:0], stamps
            self.dirty = True
        elif len(gone):
            self.remove(gone)
        if len(new):
            self.add(new)
        self.stamps = stamps.copy()

    def upload(self, mesh):
        if self.dirty:
            self.redraw()
            image = plant_image(mesh)
            image.pixels.foreach_set(self.map.texels.ravel())
            image.update()
            self.dirty = False


def draw_levels(objects, size):
    """RGBA rows (bottom first) of the strand map and its smaller levels, for meshes that share it.

    Every level is drawn from the strands. Averaging would lower the thin hairs, so that
    they get cut off at a distance. The game's own strand maps have one to three levels.
    """
    levels = []
    for level in range(LEVELS):
        height = texels = None
        for obj in objects:
            plants = PlantMap(obj, size >> level)
            plants.map.draw(read_stamps(obj.data))
            if height is None:
                height, texels = plants.map.height, plants.map.texels
            else:
                higher = plants.map.height > height
                height[higher], texels[higher] = plants.map.height[higher], plants.map.texels[higher]
        levels.append(texels.reshape(size >> level, size >> level, 4))
    return levels


def plant_image(mesh):
    """The image of the mesh, connected to its material. Kept for good once made, see rebuild_preview."""
    size, image = int(mesh[SIZE]), mesh.get(IMAGE)
    if image is None:
        image = bpy.data.images.new(mesh.name + ' Strands', size, size, alpha=True)
        image.generated_color = (.5, .5, BLUE, 0)
        image.colorspace_settings.name = 'Non-Color'
        image.alpha_mode = 'CHANNEL_PACKED'
        image[SIZE] = size
        mesh[IMAGE] = image
    elif tuple(image.size) != (size, size):
        image.scale(size, size)
    return image


def connect(obj, plants):
    """Show the image in the material and its preview copy, also after the MDF was applied again."""
    image = plant_image(obj.data)
    if not tile.is_tiled(plants.material):
        connect_image(plants.material, image)


def connect_image(source, image, slot=STRANDS):
    for material in bpy.data.materials:
        if source in (material, material.get('re_sfur_material_source')) and material.node_tree:
            node = material.node_tree.nodes.get(slot)
            if node is not None and node.image != image:
                node.image = image


def get_map(obj):
    mesh = obj.data
    plants = _maps.get(mesh.session_uid)
    if plants is None or plants.map.size != int(mesh[SIZE]):
        plants = _maps[mesh.session_uid] = PlantMap(obj)
    stamps = read_stamps(mesh)
    if not np.array_equal(stamps['seed'], plants.stamps['seed']):
        plants.match(stamps)
    connect(obj, plants)
    plants.upload(mesh)
    return plants


class PlantStroke:
    """One planted mesh during a stroke; the counterpart of groom.Stroke."""

    def __init__(self, obj, surface):
        self.obj, self.surface = obj, surface
        self.plants = get_map(obj)
        self.mask = read_mask(bpy.context.scene.re_sfur_groom)
        #Reports a missing shape before the stroke starts.
        shapes.number(bpy.context.scene.re_sfur_groom.plantShape, bpy.context.scene.re_sfur_groom.plantCustom)
        self.changed = False
        self.random = np.random.default_rng()
        self.own = [] #seeds planted by this stroke
        self.scale = object_scale(obj)

    def rest_point(self, point, triangle):
        """Rest position and normal of a point on the displayed mesh."""
        corners = self.surface.triangles[triangle]
        a, b, c = self.surface.position[corners]
        u, v = b - a, c - a
        w = np.linalg.lstsq(np.stack((u, v), axis=1), np.array(point) - a, rcond=None)[0]
        weight = np.clip(np.array((1 - w.sum(), *w)), 0, 1)
        weight /= weight.sum()
        rest, normal, _ = self.surface.weld
        n = weight @ normal[corners]
        return weight @ rest[corners], n / max(np.linalg.norm(n), 1e-9)

    def dab(self, context, mouse, center_hit, world_radius, pixels, remove):
        settings = context.scene.re_sfur_groom
        center, _ = self.rest_point(center_hit[0], center_hit[2])
        radius = world_radius / self.scale
        if remove:
            self.pull(center, radius)
            return
        shape = shapes.number(settings.plantShape, settings.plantCustom)
        size = settings.plantSize / 1000 / self.scale
        gap = size * extent_of(shape) * settings.plantGap
        count = int(np.clip(3 * (radius / gap) ** 2, 1, MAX_CANDIDATES))
        angle, distance = self.random.random(count) * 2 * np.pi, np.sqrt(self.random.random(count)) * pixels
        #A single click places a stamp right under the cursor.
        distance[0] = 0
        found = []
        for x, y in np.stack((np.cos(angle), np.sin(angle)), axis=1) * distance[:, None] + mouse:
            origin = view3d_utils.region_2d_to_origin_3d(context.region, context.region_data, (x, y))
            into = view3d_utils.region_2d_to_vector_3d(context.region, context.region_data, (x, y))
            hit = self.surface.tree.ray_cast(origin, into)
            if hit[0] is not None and hit[1].dot(into) < 0:
                found.append(self.rest_point(hit[0], hit[2]))
        if found:
            self.place(settings, center, radius, np.array([f[0] for f in found]), np.array([f[1] for f in found]))

    def density(self, points, normals):
        return bilinear_repeat(self.mask, self.plants.find_uv(points, normals))[:, 0]

    def pull(self, center, radius, keep_own=False, masked=False):
        stamps = self.plants.stamps
        inside = np.sum((stamps['position'] - center) ** 2, axis=1) < radius * radius
        if keep_own:
            inside &= ~np.isin(stamps['seed'], self.own)
        if masked and self.mask is not None and inside.any():
            rows = np.flatnonzero(inside)
            inside[rows] = self.density(stamps['position'][rows], stamps['normal'][rows]) >= BARE
        if inside.any():
            self.plants.remove(np.flatnonzero(inside))
            self.changed = True

    def place(self, settings, center, radius, points, normals):
        """Plant at those of the points that the mode leaves free."""
        shape = shapes.number(settings.plantShape, settings.plantCustom)
        size = settings.plantSize / 1000 / self.scale
        gap = size * extent_of(shape) * settings.plantGap
        if settings.plantMode == 'REPLACE':
            self.pull(center, radius, keep_own=True, masked=True)
        density, reach = None, gap
        if self.mask is not None:
            density = self.density(points, normals)
            grows = density >= BARE
            points, normals, density = points[grows], normals[grows], density[grows]
            if not len(points):
                return
            reach = gap / np.sqrt(density.min())
        stamps = self.plants.stamps
        near = np.sum((stamps['position'] - center) ** 2, axis=1) < (radius * 1.5 + reach) ** 2
        if settings.plantMode == 'ADD':
            #One layer per stroke: without this, going back and forth would never stop adding.
            near &= np.isin(stamps['seed'], self.own)
        near = stamps[near]
        rows = scatter(points, gap, near['position'], near['gap'], density)
        if not len(rows):
            return
        new = np.zeros(len(rows), dtype=STAMP)
        new['position'], new['normal'] = points[rows], normals[rows]
        new['size'], new['length'], new['random'] = size, settings.plantLength, settings.plantRandom
        new['gap'], new['shape'] = gap, shape
        new['seed'] = self.random.integers(1, 2 ** 32, len(rows), dtype=np.uint32)
        self.plants.add(new)
        self.own += new['seed'].tolist()
        self.changed = True

    def update_shells(self):
        self.plants.upload(self.obj.data)

    def store(self):
        write_stamps(self.obj.data, self.plants.stamps)

    def restore(self):
        if self.changed:
            self.plants.match(read_stamps(self.obj.data))
            self.plants.upload(self.obj.data)


def sync():
    """Timer: undo, redo and loading bring back the stamps but not the pixels."""
    shapes.load()
    tile.sync()
    mask.sync()
    canvas.sync()
    for obj in bpy.context.scene.objects:
        if obj.type == 'MESH' and is_planted(obj.data) and obj.get('~TYPE') not in preview.HELPERS:
            try:
                get_map(obj)
            except Exception as error:
                print(f'RE SFUR plant: {obj.name}: {error}')


@persistent
def on_history(*args):
    if not bpy.app.timers.is_registered(sync):
        bpy.app.timers.register(sync, first_interval=0)


@persistent
def on_load(*args):
    _maps.clear()
    tile._drawn.clear()
    mask.forget()
    on_history()


def free_name(name):
    """The name itself or with a number, not used by any material yet."""
    used = {m.name for m in bpy.data.materials} | {o.re_mdf_material.materialName for o in bpy.data.objects if o.get('~TYPE') == 'RE_MDF_MATERIAL'}
    k, result = 1, name
    while result in used:
        k += 1
        result = f'{name}_{k}'
    return result


def mesh_name(obj, material_name):
    """Object name for a mesh that got another material; export reads the material from it."""
    return obj.name.split('.')[0].split('__')[0] + '__' + material_name


def copy_mesh(obj, slot, material, name):
    """Copy of the faces of one material slot, with only the given material.

    It lies slightly below the original surface: where nothing grows, the original
    shows instead of flickering through.
    """
    new = obj.copy()
    new.data = mesh = obj.data.copy()
    if len(set(groom._ints(mesh.polygons, 'material_index'))) > 1:
        import bmesh
        faces = bmesh.new()
        faces.from_mesh(mesh)
        bmesh.ops.delete(faces, geom=[f for f in faces.faces if f.material_index != slot], context='FACES')
        faces.to_mesh(mesh)
        faces.free()
    mesh.polygons.foreach_set('material_index', np.zeros(len(mesh.polygons), dtype=np.int32))
    mesh.materials.clear()
    mesh.materials.append(material)
    new.active_material_index = 0
    loops = groom._ints(mesh.loops, 'vertex_index')
    inset = (groom._vertex_normals(mesh, loops) * INSET / object_scale(obj)).astype(np.float32)
    for points in [mesh.vertices] + [key.data for key in (mesh.shape_keys.key_blocks if mesh.shape_keys else ())]:
        points.foreach_set('co', (groom._vectors(points, 'co') - inset).astype(np.float32).ravel())
    mesh.update()
    #The preview keeps the shells clear of the original surface.
    mesh[preview.INSET] = float(mesh.get(preview.INSET, 0.) + INSET / object_scale(obj))
    parts = re.match(r'(Group_\d+_Sub_)\d+$', obj.name.split('.')[0].split('__')[0])
    start = parts[1] if parts else 'Group_0_Sub_'
    used = [int(m[1]) for m in (re.match(re.escape(start) + r'(\d+)', o.name) for o in bpy.data.objects) if m]
    new.name = mesh.name = f'{start}{max(used, default=-1) + 1}__{name}'
    for collection in obj.users_collection:
        collection.objects.link(new)
    return new


def copy_fur(context, obj, slot):
    """Copy of a fur mesh with its own material, MDF material and SFur entry. The original is hidden."""
    entry = groom.fur_slots(obj, groom.fur_entries(context))[slot]
    material = obj.material_slots[slot].material
    settings = [o for o in bpy.data.objects if o.get('~TYPE') == 'RE_MDF_MATERIAL' and o.re_mdf_material.linkedMaterial == material]
    old = settings[0].re_mdf_material.materialName if settings else groom.logical_name(material)
    name = free_name(old + '_Planted')
    twin = material.copy()
    twin.name = name
    new = copy_mesh(obj, slot, twin, name)
    for source in settings[:1]:
        copy = source.copy()
        copy.re_mdf_material.materialName, copy.re_mdf_material.linkedMaterial = name, twin
        copy.name = source.name.replace(old, name)
        for collection in source.users_collection:
            collection.objects.link(copy)
    if entry is not None:
        copy = entry.copy()
        copy.re_sfur_data.materialName = name
        copy.name = entry.name.replace(old, name)
        for collection in entry.users_collection:
            collection.objects.link(copy)
    obj.hide_set(True)
    return new


def set_tiling(material, values):
    from ..mdf.re_mdf_live_preview import updatePropertyNode
    for obj in bpy.data.objects:
        if obj.get('~TYPE') == 'RE_MDF_MATERIAL' and obj.re_mdf_material.linkedMaterial == material:
            for item in obj.re_mdf_material.propertyList_items:
                if item.prop_name == TILING:
                    item.float_vector_value = values
    updatePropertyNode(material.node_tree, TILING, values)
    preview.sync_material_property(material, TILING, values)


def select_only(context, obj):
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    context.view_layer.objects.active = obj


def refresh_preview(operator, context):
    """The fur itself is made already, so a failing preview is only a warning."""
    try:
        preview.apply_preview(context)
    except Exception as error:
        operator.report({'WARNING'}, T('No preview: ') + str(error))


def start(mesh, size):
    """Make the mesh plantable, bare at first."""
    if not is_planted(mesh):
        write_stamps(mesh, np.zeros(0, dtype=STAMP))
    mesh[SIZE] = size


def begin(operator, context, obj, slot, size, mode='STRANDS'):
    """Give the mesh tiled strands, or make it plantable and switch to the brush."""
    settings = obj.material_slots[slot].material.re_sfur_tile
    new = mode == 'TILE' or not is_planted(obj.data) or settings.mode != mode
    if mode == 'STRANDS':
        start(obj.data, size)
    settings.mode = mode
    if new:
        refresh_preview(operator, context)
    select_only(context, obj)
    if mode == 'TILE':
        groom.redraw(context)
        return
    get_map(obj)
    settings = context.scene.re_sfur_groom
    settings.groomBrush = 'PLANT'
    settings.groomTargets.clear()
    settings.groomTargets.add().name = obj.name
    groom.clear_surface()
    if not bpy.app.background:
        bpy.ops.wm.tool_set_by_id(name=groom.TOOL_ID, space_type='VIEW_3D')
    groom.redraw(context)


def has_strands(obj):
    """Whether the strands were made here, in either mode."""
    return is_planted(obj.data) or any(tile.is_tiled(slot.material) for slot in obj.material_slots)


def draw_modes(layout, data):
    row = layout.row(align=True)
    for mode, label in (('TILE', 'Tiled'), ('STRANDS', 'By Hand')):
        row.prop_enum(data, 'mode', mode, text=T(label))


class WM_OT_SFurStartPlanting(bpy.types.Operator):
    bl_idname = 're_sfur.start_planting'
    bl_label = 'Make Strands'
    bl_description = ('Make new strands for the fur: a fine pattern that repeats, or hairs planted by hand with a brush.\n'
        'Both are kept when you switch between them')
    bl_options = {'UNDO'}

    mode: bpy.props.EnumProperty(name='Strand Mode', default='TILE', items=[
        ('TILE', 'Tiled', 'A small seamless pattern repeats over the fur. Fine and dense, but every repeat looks the same'),
        ('STRANDS', 'By Hand', 'Every hair is planted by hand on one large texture. Free, but coarser')])
    use_copy: bpy.props.BoolProperty(name='Work on a Copy', default=True,
        description='Copy the mesh with its own material and SFur entry, and hide the original')
    size: bpy.props.EnumProperty(name='Size', items=[(str(n), str(n), '') for n in (1024, 2048, 4096)], default='2048')

    @classmethod
    def poll(cls, context):
        obj = groom.panel_mesh(context) if context.mode == 'OBJECT' else None
        return obj is not None and context.scene.re_mdf_toolpanel.activeGame in GAMES

    def invoke(self, context, event):
        obj = groom.panel_mesh(context)
        if is_planted(obj.data):
            self.size = str(int(obj.data[SIZE]))
            self.mode = 'STRANDS'
        return context.window_manager.invoke_props_dialog(self, width=320, title=T('Make Strands'), confirm_text=T('Make'))

    def draw(self, context):
        layout = self.layout
        obj = groom.panel_mesh(context)
        if not has_strands(obj):
            draw_modes(layout, self)
            layout.prop(self, 'use_copy', text=T('Work on a Copy'))
        if self.mode == 'TILE':
            return
        row = layout.row()
        row.prop(self, 'size', expand=True, text=T('Size'))
        layout.label(text=T('Larger textures draw finer hairs but react more slowly.'), icon='INFO')

    def execute(self, context):
        obj = groom.panel_mesh(context)
        slot = strand_slot(obj)
        if slot is None:
            self.report({'ERROR'}, T('Planting needs an RE4 or RE9 shell fur material. Apply the MDF first.'))
            return {'CANCELLED'}
        if self.use_copy and not has_strands(obj):
            obj, slot = copy_fur(context, obj, slot), 0
        begin(self, context, obj, slot, int(self.size), self.mode)
        return {'FINISHED'}


def draw_brush(layout, settings):
    shapes.draw_picker(layout, settings, 'plantShape', 'plantCustom')
    row = layout.row(align=True)
    row.use_property_split = False
    for mode, label in (('FILL', 'Fill'), ('REPLACE', 'Replace'), ('ADD', 'Add')):
        row.prop_enum(settings, 'plantMode', mode, text=T(label))
    row = layout.row(align=True)
    row.use_property_split = False
    row.label(text=T('Planting Area'))
    row.template_ID(settings, 'plantMask', new='image.new', open='image.open')
    if settings.plantMask is not None:
        row.prop(settings, 'plantMaskInvert', text='', icon='ARROW_LEFTRIGHT', toggle=True)
    for name in ('plantSize', 'plantGap', 'plantLength', 'plantRandom'):
        prop(layout, settings, name)


def _handlers():
    handlers = bpy.app.handlers
    return ((handlers.undo_post, on_history), (handlers.redo_post, on_history), (handlers.load_post, on_load))


def register_plant():
    for handlers, function in _handlers():
        if function not in handlers:
            handlers.append(function)
    shapes.register_shapes()
    canvas.register_canvas()
    tile.register_tile()
    mask.register_mask()
    #Enabling the add-on in an open file.
    on_history()


def unregister_plant():
    for handlers, function in _handlers():
        if function in handlers:
            handlers.remove(function)
    if bpy.app.timers.is_registered(sync):
        bpy.app.timers.unregister(sync)
    _maps.clear()
    mask.unregister_mask()
    tile.unregister_tile()
    canvas.unregister_canvas()
    shapes.unregister_shapes()


from . import blender_sfur_tile as tile #it uses this module
from . import blender_sfur_mask as mask
from . import blender_sfur_shape as shapes
from . import blender_sfur_canvas as canvas
