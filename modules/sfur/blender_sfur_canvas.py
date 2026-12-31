"""Flat canvas in its own 3D view, to edit the tile pattern or to draw a hair shape.

The canvas is a small flat piece of the fur with real shells, in a material that shows only the strands.
The tile lies on it three by three; hairs that leave one side come back on the other.
"""
import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

from ..i18n import T, op, prop
from ..mdf.blender_mhwilds_fur import HEIGHT_ATTRIBUTE, SHELL_ATTRIBUTE
from . import blender_sfur_groom as groom
from . import blender_sfur_plant as plant
from . import blender_sfur_preview as preview
from .sfur_plant_math import BLUE, RELIEF, STAMP, TileMap, extent_of, foot_of, scatter

CLONE = 're_sfur_canvas_material'
KIND = 're_sfur_canvas_kind'
PLACE = Vector((0, 0, -20)) #away from the character
_draw_handle = None
_shapes = {} #data of the last drawn shape, by session_uid of the image


def canvases():
    return [obj for obj in bpy.data.objects if obj.get('~TYPE') == preview.CANVAS]


def shown(context):
    """The canvas in the 3D view of the context, else None."""
    space = context.space_data
    if space is None or space.type != 'VIEW_3D' or space.local_view is None:
        return None
    return next((obj for obj in canvases() if obj.local_view_get(space)), None)


def current_material(context):
    """The fur material whose tile is on the canvas."""
    canvas = shown(context)
    return canvas[CLONE] if canvas is not None and canvas[KIND] == 'TILE' else None


def height_material(material):
    """Shows the strands alone, brighter towards the tips. Fur of one color can hardly be told from its ground from above."""
    clone = bpy.data.materials.new('Strand Canvas')
    clone[CLONE] = material
    clone.use_nodes = True
    clone.surface_render_method = 'DITHERED'
    nodes, link = clone.node_tree.nodes, clone.node_tree.links.new
    nodes.clear()

    def math(operation, *values):
        node = nodes.new('ShaderNodeMath')
        node.operation = operation
        for socket, value in zip(node.inputs, values):
            if isinstance(value, (int, float)):
                socket.default_value = value
            else:
                link(value, socket)
        return node.outputs[0]

    image = nodes.new('ShaderNodeTexImage')
    image.name = plant.STRANDS
    level = nodes.new('ShaderNodeAttribute')
    level.attribute_name = HEIGHT_ATTRIBUTE
    level = level.outputs['Fac']
    tall = math('SUBTRACT', 1, math('POWER', math('SUBTRACT', 1, image.outputs['Alpha']), plant.tile.height_curve(material)))
    #The ground is always there.
    shown_here = math('MAXIMUM', math('GREATER_THAN', tall, level), math('LESS_THAN', level, 1e-4))
    slope = nodes.new('ShaderNodeSeparateColor')
    link(image.outputs['Color'], slope.inputs[0])
    light = math('ADD', 1, math('SUBTRACT', slope.outputs[1], slope.outputs[0])) #from the upper left
    bright = math('MULTIPLY', math('ADD', math('MULTIPLY', math('POWER', level, 1.5), .9), .02), light)
    emission, clear, mix, output = (nodes.new('ShaderNode' + n) for n in ('Emission', 'BsdfTransparent', 'MixShader', 'OutputMaterial'))
    link(bright, emission.inputs[0])
    link(shown_here, mix.inputs[0])
    link(clear.outputs[0], mix.inputs[1])
    link(emission.outputs[0], mix.inputs[2])
    link(mix.outputs[0], output.inputs[0])
    return clone


def flat_mesh(tiles, count, height):
    """Square with the base and all shells, one unit per tile and centred on the middle one."""
    levels = np.arange(count + 1) / max(count, 1) * .9
    corner = np.array(((-.5, -.5), (.5, -.5), (.5, .5), (-.5, .5))) * tiles
    points = np.zeros((count + 1, 4, 3), dtype=np.float32)
    points[..., :2] = corner
    points[..., 2] = levels[:, None] * height
    total = (count + 1) * 4
    mesh = bpy.data.meshes.new('Strand Canvas')
    mesh.vertices.add(total)
    mesh.vertices.foreach_set('co', points.ravel())
    mesh.loops.add(total)
    mesh.loops.foreach_set('vertex_index', np.arange(total, dtype=np.int32))
    mesh.polygons.add(count + 1)
    mesh.polygons.foreach_set('loop_start', np.arange(0, total, 4, dtype=np.int32))
    mesh.update(calc_edges=True)
    mesh.uv_layers.new(name='UVMap0').data.foreach_set('uv', np.tile(corner + .5, (count + 1, 1)).ravel())
    for name, values in ((HEIGHT_ATTRIBUTE, levels), (SHELL_ATTRIBUTE, np.minimum(np.arange(count + 1), 1))):
        mesh.attributes.new(name, 'FLOAT', 'POINT').data.foreach_set('value', np.repeat(values, 4).astype(np.float32))
    for name, vector in (('re_sfur_normal', (0, 0, 1)), ('re_sfur_tangent', (1, 0, 0)), ('re_sfur_bitangent', (0, 1, 0))):
        mesh.attributes.new(name, 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', np.tile(vector, total).astype(np.float32))
    return mesh


def make_canvas(context, obj, material, kind, shape=''):
    entry = next((e for e in groom.fur_slots(obj, groom.fur_entries(context)).values() if e is not None), None)
    height = entry.re_sfur_data.shellHeight if entry is not None and entry.re_sfur_data.shellHeight > 0 else .01
    count = int(np.clip(entry.re_sfur_data.shellCount if entry is not None else 16, 8, 64))
    remove_canvases()
    mesh = flat_mesh(3 if kind == 'TILE' else 1, count if kind == 'TILE' else 48, height)
    mesh.materials.append(height_material(material))
    canvas = bpy.data.objects.new('Strand Canvas', mesh)
    canvas['~TYPE'] = preview.CANVAS
    canvas['MeshExportExclude'] = 1
    canvas[KIND], canvas[CLONE], canvas['re_sfur_source'], canvas['re_sfur_shape'] = kind, material, obj, shape
    canvas.location = PLACE
    context.scene.collection.objects.link(canvas)
    if kind == 'TILE':
        plant.tile.show(material)
        mesh.materials[0].node_tree.nodes[plant.STRANDS].image = material.re_sfur_tile.image
        canvas.scale = (*plant.tile.tile_metres(material), 1)
    else:
        image = bpy.data.images.new('Strand Canvas Shape', plant.shapes.SIZE, plant.shapes.SIZE, alpha=True)
        image.colorspace_settings.name, image.alpha_mode = 'Non-Color', 'CHANNEL_PACKED'
        image[CLONE] = material
        image[plant.SIZE] = plant.shapes.SIZE
        node = mesh.materials[0].node_tree.nodes[plant.STRANDS]
        node.image, node.extension = image, 'EXTEND'
        #Not to scale: one hair is much taller than wide.
        canvas.scale = (height * 3, height * 3, 1)
        show_shape(canvas)
    return canvas


def remove_canvases():
    for canvas in canvases():
        mesh, materials = canvas.data, list(canvas.data.materials)
        bpy.data.objects.remove(canvas)
        bpy.data.meshes.remove(mesh)
        for material in materials:
            if material is not None and material.get(CLONE):
                images = {n.image for n in material.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image is not None and n.image.get(CLONE)}
                bpy.data.materials.remove(material)
                for image in images:
                    bpy.data.images.remove(image)


def redraw():
    """The view does not notice new pixels by itself."""
    for canvas in canvases():
        canvas.data.materials[0].node_tree.update_tag()
        canvas.update_tag()


def fit(material):
    """Follow the size of the tile."""
    for canvas in canvases():
        if canvas[KIND] == 'TILE' and canvas[CLONE] == material:
            canvas.scale = (*plant.tile.tile_metres(material), 1)


def shape_item(canvas):
    return bpy.context.scene.re_sfur_shapes.get(canvas['re_sfur_shape'])


def show_shape(canvas, heights=None):
    if heights is None:
        item = shape_item(canvas)
        if item is None:
            return
        heights = plant.shapes.decode(item.data)
    image = canvas.data.materials[0].node_tree.nodes[plant.STRANDS].image
    form = plant.shapes.Form(heights, 1)
    steep = np.maximum(np.hypot(*form.slope), 1)
    texels = np.empty((*heights.shape, 4), dtype=np.float32)
    texels[..., 0], texels[..., 1] = (.5 + RELIEF * s / steep for s in form.slope)
    texels[..., 2] = BLUE
    texels[..., 3] = 1 - (1 - np.clip(heights, 0, 1)) ** (1 / max(plant.tile.height_curve(canvas[CLONE]), .01))
    image.pixels.foreach_set(texels.ravel())
    image.update()
    redraw()


def sync():
    """Undo and loading bring back the data but not the pixels."""
    for canvas in canvases():
        if canvas[KIND] != 'SHAPE':
            continue
        item = shape_item(canvas)
        image = canvas.data.materials[0].node_tree.nodes[plant.STRANDS].image
        if item is not None and image is not None and _shapes.get(image.session_uid) != item.data:
            show_shape(canvas)
            _shapes[image.session_uid] = item.data


class FlatSurface:
    """What the brush operator needs of a surface: a ray cast."""

    def __init__(self, canvas):
        self.centre, self.tree = canvas.matrix_world.translation.copy(), self
        self.half = [(max(corner[k] for corner in canvas.bound_box) * canvas.scale[k]) for k in (0, 1)]

    def ray_cast(self, origin, into):
        miss = None, None, None, None
        if abs(into.z) < 1e-6:
            return miss
        distance = (self.centre.z - origin.z) / into.z
        hit = origin + into * distance
        if distance < 0 or any(abs(hit[k] - self.centre[k]) > self.half[k] for k in (0, 1)):
            return miss
        return hit, Vector((0, 0, 1)), 0, distance


class TileStroke:
    """The planting brush on the tile. Stamps lie in a square of texels; all distances are the nearest across its sides."""

    def __init__(self, canvas):
        self.canvas, self.surface = canvas, FlatSurface(canvas)
        self.material = canvas[CLONE]
        settings = self.material.re_sfur_tile
        self.shape = plant.shapes.number(settings.shape, settings.customShape)
        self.side, self.stamps = plant.tile.extent(self.material), plant.tile.read_stamps(self.material)
        self.map = TileMap(int(settings.size), self.side, plant.tile.height_curve(self.material))
        self.map.draw(self.stamps)
        self.random = np.random.default_rng()
        self.own = []
        self.changed = self.dirty = False

    def near(self, center):
        """Stamp positions as offsets from the center."""
        return (self.stamps['position'][:, :2] - center + self.side / 2) % self.side - self.side / 2

    def dab(self, context, mouse, hit, world_radius, pixels, remove, pressure=1.):
        settings = context.scene.re_sfur_groom
        scale = np.array(self.canvas.scale[:2]) / self.side #metres per texel
        center = ((np.array(hit[0][:2]) - np.array(self.surface.centre[:2])) / scale + self.side / 2) % self.side
        self.apply(settings, center, world_radius / scale, remove)

    def apply(self, settings, center, radius, remove):
        """center, radius (along x, along y): in texels."""
        tile = self.material.re_sfur_tile
        width = plant.tile.HAIR * settings.canvasWidth
        gap = max(width * extent_of(self.shape) * tile.tileGap, 1)
        if remove or settings.plantMode == 'REPLACE':
            gone = np.hypot(*(self.near(center) / radius).T) < 1
            if not remove:
                gone &= ~np.isin(self.stamps['seed'], self.own)
            if gone.any():
                self.stamps = self.stamps[~gone]
                self.map.clear()
                self.map.draw(self.stamps)
                self.changed = self.dirty = True
            if remove:
                return
        count = int(np.clip(3 * radius[0] * radius[1] / gap ** 2, 1, 1000))
        angle, distance = self.random.random(count) * 2 * np.pi, np.sqrt(self.random.random(count))
        distance[0] = 0
        points = np.stack((np.cos(angle), np.sin(angle)), axis=1) * distance[:, None] * radius
        points = points[(np.abs(points) <= self.side / 2).all(axis=1)]
        offset = self.near(center)
        close = (np.abs(offset) < radius + np.maximum(gap, self.stamps['gap'])[:, None]).all(axis=1)
        if settings.plantMode == 'ADD':
            close &= np.isin(self.stamps['seed'], self.own)
        #The copies next to each stamp too, for brushes about as wide as the tile.
        shifts = np.array([(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1)]) * self.side
        placed = (offset[close][None] + shifts[:, None]).reshape(-1, 2)
        rows = scatter(points, gap, placed, np.tile(self.stamps['gap'][close], 9))
        #New ones can meet across the sides as well.
        kept = []
        for row in rows:
            step = (points[row] - points[kept] + self.side / 2) % self.side - self.side / 2 if kept else np.zeros((0, 2))
            if (np.sum(step ** 2, axis=1) >= gap * gap).all():
                kept.append(row)
        if not kept:
            return
        new = np.zeros(len(kept), dtype=STAMP)
        new['position'][:, :2], new['normal'] = (points[kept] + center) % self.side, (0, 0, 1)
        new['size'], new['gap'], new['shape'] = width * foot_of(self.shape), gap, self.shape
        new['length'], new['random'] = tile.tileLength, tile.tileRandom
        new['seed'] = self.random.integers(1, 2 ** 32, len(kept), dtype=np.uint32)
        self.stamps = np.concatenate((self.stamps, new))
        self.own += new['seed'].tolist()
        self.map.draw(new)
        self.changed = self.dirty = True

    def update_shells(self):
        if self.dirty:
            plant.tile.upload(self.material, self.map.texels, None)
            self.dirty = False

    def store(self):
        plant.tile.write_stamps(self.material, self.stamps, self.side)
        plant.tile.show(self.material)

    def restore(self):
        if self.changed:
            plant.tile.upload(self.material, self.map.texels, None)
            plant.tile.show(self.material)


class ShapeStroke:
    """Draws hairs into a shape: one click a pointed hair, a drag a ridge. Seen from above, higher is brighter."""

    def __init__(self, canvas, smooth):
        self.canvas, self.surface, self.smooth = canvas, FlatSurface(canvas), smooth
        self.item = shape_item(canvas)
        if self.item is None:
            raise ValueError(T('Choose or draw a hair shape first'))
        self.before = plant.shapes.decode(self.item.data)
        self.heights = self.before.copy()
        self.changed = self.dirty = False

    def dab(self, context, mouse, hit, world_radius, pixels, remove, pressure=1.):
        side, size = self.canvas.scale[0], plant.shapes.SIZE
        center = ((np.array(hit[0][:2]) - np.array(self.surface.centre[:2])) / side + .5) * size - .5
        self.apply(center, max(world_radius / side * size, .75), context.scene.re_sfur_groom.shapeHeight * pressure, remove)

    def apply(self, center, radius, height, remove):
        """center, radius: in pixels of the shape."""
        size = plant.shapes.SIZE
        y, x = np.mgrid[:size, :size]
        distance = np.hypot(x - center[0], y - center[1]) / radius
        inside = np.clip(1 - distance, 0, 1)
        if self.smooth:
            wide = np.pad(self.heights, 1, mode='edge')
            mean = sum(wide[1 + a:size + 1 + a, 1 + b:size + 1 + b] for a in (-1, 0, 1) for b in (-1, 0, 1)) / 9
            new = self.heights + (mean - self.heights) * np.minimum(inside * 2, 1)
        elif remove:
            new = np.minimum(self.heights, self.before * (1 - np.minimum(inside * 2, 1)))
        else:
            new = np.maximum(self.heights, height * (1 - np.minimum(distance, 1) ** 1.4))
        #Only the circle inside the square is used when hairs are turned.
        new[np.hypot(x - (size - 1) / 2, y - (size - 1) / 2) > size / 2] = 0
        if not np.array_equal(new, self.heights):
            self.heights = new.astype(np.float32)
            self.changed = self.dirty = True

    def update_shells(self):
        if self.dirty:
            show_shape(self.canvas, self.heights)
            self.dirty = False

    def store(self):
        self.item.data = plant.shapes.encode(self.heights)
        plant.shapes.redraw()

    def restore(self):
        if self.changed:
            show_shape(self.canvas)


def make_stroke(canvas, smooth):
    return ShapeStroke(canvas, smooth) if canvas[KIND] == 'SHAPE' else TileStroke(canvas)


def canvas_area(context):
    """(window, area) that shows the canvas."""
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            space = area.spaces.active
            if area.type == 'VIEW_3D' and space.local_view is not None and any(obj.local_view_get(space) for obj in canvases()):
                return window, area
    return None, None


def inside(window, area):
    return bpy.context.temp_override(window=window, area=area, region=next(r for r in area.regions if r.type == 'WINDOW'))


def show_canvas(context, make):
    """Put the canvas made by the function into its own half of the 3D view."""
    window, area = canvas_area(context)
    split = any(canvas.get('re_sfur_split') for canvas in canvases())
    if area is None:
        split = True
        window = context.window
        area = context.area if context.area is not None and context.area.type == 'VIEW_3D' else max(
            (a for a in window.screen.areas if a.type == 'VIEW_3D'), key=lambda a: a.width * a.height, default=None)
        if area is None:
            raise ValueError(T('Open a 3D view first'))
        before = set(window.screen.areas)
        with inside(window, area):
            bpy.ops.screen.area_split(direction='VERTICAL', factor=.5)
        area = next(a for a in window.screen.areas if a not in before)
    space = area.spaces.active
    active, selected = context.view_layer.objects.active, [obj for obj in context.view_layer.objects if obj.select_get()] #also outside the local view
    with inside(window, area):
        if space.local_view is not None:
            bpy.ops.view3d.localview(frame_selected=False)
        canvas = make()
        plant.select_only(context, canvas)
        bpy.ops.view3d.localview(frame_selected=False)
        #Leaving the tool of the other view as it is: tools belong to the workspace.
        bpy.ops.wm.tool_set_by_id(name=groom.TOOL_ID, space_type='VIEW_3D')
    view = space.region_3d
    view.view_perspective, view.view_rotation = 'ORTHO', (1, 0, 0, 0)
    view.view_location = canvas.location
    view.view_distance = max(canvas.scale[0], canvas.scale[1]) * (3.4 if canvas[KIND] == 'TILE' else 1.6)
    space.shading.type = 'MATERIAL'
    space.overlay.show_floor = space.overlay.show_axis_x = space.overlay.show_axis_y = space.overlay.show_outline_selected = False
    space.show_region_ui = False
    canvas['re_sfur_split'] = split
    bpy.ops.object.select_all(action='DESELECT')
    for obj in selected:
        obj.select_set(True)
    context.view_layer.objects.active = active
    return canvas


class CanvasOperator:
    bl_options = {'UNDO'}

    def open(self, context, obj, material, kind, shape=''):
        make = lambda: make_canvas(context, obj, material, kind, shape)
        if bpy.app.background:
            return make()
        return show_canvas(context, make)


def fur_of(context):
    """(mesh, material) the canvas is about."""
    canvas = shown(context)
    if canvas is not None:
        return canvas['re_sfur_source'], canvas[CLONE]
    obj = groom.panel_mesh(context)
    return obj, plant.tile.fur_material(obj)


class WM_OT_SFurOpenCanvas(CanvasOperator, bpy.types.Operator):
    bl_idname = 're_sfur.open_canvas'
    bl_label = 'Open Canvas'
    bl_description = 'Edit the repeating pattern on a flat canvas beside the model: plant hairs with the brush, or pull them out while holding Ctrl'

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and plant.tile.is_tiled(fur_of(context)[1])

    def execute(self, context):
        try:
            self.open(context, *fur_of(context), 'TILE')
        except ValueError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class WM_OT_SFurDrawShape(CanvasOperator, bpy.types.Operator):
    bl_idname = 're_sfur.draw_shape'
    bl_label = 'Draw Shape'
    bl_description = 'Draw this hair shape on a canvas, seen from above. A click makes a pointed hair, Ctrl lowers, Shift smooths'

    name: bpy.props.StringProperty(options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and fur_of(context)[1] is not None

    def execute(self, context):
        if context.scene.re_sfur_shapes.get(self.name) is None:
            return {'CANCELLED'}
        try:
            self.open(context, *fur_of(context), 'SHAPE', self.name)
        except ValueError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class WM_OT_SFurCloseCanvas(bpy.types.Operator):
    bl_idname = 're_sfur.close_canvas'
    bl_label = 'Close Canvas'
    bl_description = 'Remove the canvas. The pattern and the shapes stay'
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return bool(canvases())

    def execute(self, context):
        window, area = canvas_area(context)
        split = any(canvas.get('re_sfur_split') for canvas in canvases())
        if area is not None:
            with inside(window, area):
                bpy.ops.view3d.localview(frame_selected=False)
        remove_canvases()
        if area is not None and split and len(window.screen.areas) > 1:
            #Not from here: the button may sit in the area that goes away.
            def close():
                if area in list(window.screen.areas):
                    with bpy.context.temp_override(window=window, area=area):
                        bpy.ops.screen.area_close()
            bpy.app.timers.register(close, first_interval=0)
        return {'FINISHED'}


class WM_OT_SFurFillCanvas(bpy.types.Operator):
    bl_idname = 're_sfur.fill_canvas'
    bl_label = 'Fill Automatically'
    bl_description = 'Replace the pattern that was edited by hand with one made from the settings'
    bl_options = {'UNDO'}

    empty: bpy.props.BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, context, properties):
        return T('Remove all hairs from the pattern') if properties.empty else T(cls.bl_description)

    @classmethod
    def poll(cls, context):
        return plant.tile.is_tiled(fur_of(context)[1])

    def execute(self, context):
        material = fur_of(context)[1]
        side = plant.tile.extent(material)
        plant.tile.write_stamps(material, np.zeros(0, dtype=STAMP) if self.empty else None, side)
        plant.tile.show(material)
        if plant.tile.extent(material) != side:
            plant.tile.update_scale(material.re_sfur_tile, context)
        return {'FINISHED'}


def draw_buttons(layout, material):
    """Under the settings of the tile."""
    row = layout.row(align=True)
    if canvases():
        op(row, 're_sfur.close_canvas', icon='X')
    else:
        op(row, 're_sfur.open_canvas', icon='MESH_GRID')
    if plant.tile.is_edited(material):
        op(row, 're_sfur.fill_canvas', icon='FILE_REFRESH')


def draw_brush(layout, settings, canvas):
    """Tool settings in the view of the canvas."""
    #The view is narrow: the buttons first, as icons.
    row = layout.row(align=True)
    op(row, 're_sfur.close_canvas', text='', icon='X')
    if canvas[KIND] == 'SHAPE':
        if plant.tile.is_tiled(canvas[CLONE]):
            op(row, 're_sfur.open_canvas', text='', icon='MESH_GRID')
        if shape_item(canvas) is not None:
            op(row, 're_sfur.save_shape', text='', icon='FILE_TICK').name = canvas['re_sfur_shape']
    else:
        op(row, 're_sfur.fill_canvas', text='', icon='FILE_REFRESH')
        op(row, 're_sfur.fill_canvas', text='', icon='TRASH').empty = True
    prop(layout, settings, 'groomRadius')
    if canvas[KIND] == 'SHAPE':
        prop(layout, settings, 'shapeHeight')
        item = shape_item(canvas)
        if item is not None:
            prop(layout, item, 'hairs')
        return
    row = layout.row(align=True)
    for mode, label in (('FILL', 'Fill'), ('REPLACE', 'Replace'), ('ADD', 'Add')):
        row.prop_enum(settings, 'plantMode', mode, text=T(label))
    tile = canvas[CLONE].re_sfur_tile
    plant.shapes.draw_picker(layout, tile, 'shape', 'customShape')
    prop(layout, settings, 'canvasWidth')
    for name in ('tileGap', 'tileLength', 'tileRandom'):
        prop(layout, tile, name)


def draw_outline():
    """The middle tile, or the circle of a shape that is used."""
    canvas = shown(bpy.context)
    if canvas is None:
        return
    if canvas[KIND] == 'TILE':
        points = np.array(((-.5, -.5), (.5, -.5), (.5, .5), (-.5, .5), (-.5, -.5)))
    else:
        angle = np.linspace(0, 2 * np.pi, 65)
        points = np.stack((np.cos(angle), np.sin(angle)), axis=1) / 2
    points = points * np.array(canvas.scale[:2])
    top = max(corner[2] for corner in canvas.bound_box) + canvas.location.z
    points = [(x + canvas.location.x, y + canvas.location.y, top) for x, y in points.tolist()]
    shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    shader.bind()
    shader.uniform_float('viewportSize', gpu.state.viewport_get()[2:])
    shader.uniform_float('lineWidth', 2 * bpy.context.preferences.system.ui_scale)
    shader.uniform_float('color', (1., .6, .1, 1.))
    batch_for_shader(shader, 'LINE_STRIP', {'pos': points}).draw(shader)


def register_canvas():
    global _draw_handle
    if not bpy.app.background:
        _draw_handle = bpy.types.SpaceView3D.draw_handler_add(draw_outline, (), 'WINDOW', 'POST_VIEW')


def unregister_canvas():
    global _draw_handle
    if _draw_handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_draw_handle, 'WINDOW')
        _draw_handle = None
    _shapes.clear()
