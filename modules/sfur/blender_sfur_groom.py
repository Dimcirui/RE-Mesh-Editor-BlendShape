"""Comb tool for shell fur: brushes for fur direction and length, and lines that show them.

Direction and length are per-vertex attributes on the fur mesh, so they are saved in the
.blend and do not depend on UVs. The shell preview reads it and follows the
brush; strokes over the shells act on the mesh below them. Blender's sculpt brushes cannot write such an
attribute and Python cannot add one that does, so the brush is a modal operator
behind a toolbar tool in Object Mode.
"""
import time

import bpy
import gpu
import numpy as np
from bpy.app.handlers import persistent
from bpy_extras import view3d_utils
from gpu_extras.batch import batch_for_shader
from gpu_extras.presets import draw_circle_2d
from mathutils.bvhtree import BVHTree

from ..i18n import T, op, prop
from . import blender_sfur_preview as preview
from .sfur_groom_math import (MIN_LENGTH, brush_vertices, change_length, comb, from_frame, fur_direction,
    normalize, smooth, smooth_pairs, to_frame, vertex_frames)

ATTRIBUTE = 're_sfur_groom'
LENGTH_ATTRIBUTE = 're_sfur_groom_length'
TOOL_ID = 're_sfur.comb_tool'
MIN_STEP_PIXELS = 3.

_surfaces = {} #by surface_key
_failed = set()
_targets = None
_writing = False
_draw_handle = None


class SFurCombItem(bpy.types.PropertyGroup):
    """name: object name."""
    use: bpy.props.BoolProperty(name='Comb', default=True)
    material: bpy.props.StringProperty()


class SFurGroomPropertyGroup(bpy.types.PropertyGroup):
    #Names of the meshes to comb; empty for every fur mesh.
    groomTargets: bpy.props.CollectionProperty(type=SFurCombItem)
    groomBrush: bpy.props.EnumProperty(name='Brush', default='COMB', items=[
        ('COMB', 'Comb', 'Turn the fur along the stroke', 'STRANDS', 0),
        ('LENGTH', 'Length', 'Lengthen the fur, or shorten it while holding Ctrl. At 0 there is no fur. '
            'The full length is the Shell Height of the SFur entry', 'FULLSCREEN_ENTER', 1),
        ('SMOOTH', 'Smooth', 'Even out direction and length. Holding Shift does the same with the other brushes', 'SMOOTHCURVE', 2),
        ('PLANT', 'Plant', 'Plant fur of the chosen shape, or pull it out while holding Ctrl', 'OUTLINER_OB_CURVES', 3),
        ('MASK', 'Mask', 'Paint where fur grows. Holding Ctrl does the opposite', 'MOD_MASK', 4)])
    canvasWidth: bpy.props.FloatProperty(name='Relative Width', description='Hair width of the brush on the canvas. 1 is the width of the hairs in the panel',
        default=1, min=.25, max=8, soft_max=4, precision=2)
    shapeHeight: bpy.props.FloatProperty(name='Hair Height', description='Height of a drawn hair. 1 is the full length', default=1, min=.05, max=1, subtype='FACTOR')
    maskPaint: bpy.props.EnumProperty(name='Paint', default='BARE', items=[
        ('BARE', 'Remove Fur', 'Darken the mask'),
        ('GROW', 'Grow Fur', 'Lighten the mask')])
    maskStrength: bpy.props.FloatProperty(name='Mask Strength', description='At 1 one stroke removes or grows all fur, below that it only thins it out or fills it up',
        default=1, min=.01, max=1, subtype='FACTOR')
    plantShape: bpy.props.EnumProperty(name='Shape', default='TUFT', items=[
        ('SINGLE', 'Single Hair', 'One pointed hair'),
        ('TUFT', 'Tuft', 'Seven hairs close together, the middle one longest'),
        ('DOWN', 'Down', 'A small patch of fine, soft hairs'),
        ('CUSTOM', 'Custom', 'A shape you draw yourself')])
    plantCustom: bpy.props.StringProperty(name='Custom Shape', description='Drawn hair shape to use')
    plantMode: bpy.props.EnumProperty(name='Mode', default='FILL', items=[
        ('FILL', 'Fill', 'Plant only where there is room between the plants'),
        ('REPLACE', 'Replace', 'Pull out what the brush passes over and plant the current shape instead'),
        ('ADD', 'Add', 'Plant between and over the existing plants, one layer per stroke')])
    plantSize: bpy.props.FloatProperty(name='Hair Width', description='Width of one hair at the root, in millimetres',
        default=2, min=.2, max=30, soft_max=8, precision=1)
    plantGap: bpy.props.FloatProperty(name='Spacing', description='Distance between the plants. At 1 they just touch',
        default=1, min=.5, max=10, soft_max=4)
    plantLength: bpy.props.FloatProperty(name='Hair Length', description='Length of the planted hairs. 1 is the full length at that place',
        default=.9, min=.05, max=1, subtype='FACTOR')
    plantRandom: bpy.props.FloatProperty(name='Random', description='How much the hairs differ in length and width',
        default=.35, min=0, max=1, subtype='FACTOR')
    plantMask: bpy.props.PointerProperty(name='Mask', type=bpy.types.Image,
        description='Image over the UV map of the mesh that limits planting. White grows fur, black none, gray grows it thinner. Pulling out ignores it')
    plantMaskInvert: bpy.props.BoolProperty(name='Invert Mask', description='Grow fur where the mask is black')
    groomRadius: bpy.props.IntProperty(name='Radius', description='Brush radius in pixels',
        default=50, min=1, max=1000, soft_max=300, subtype='PIXEL')
    groomStrength: bpy.props.FloatProperty(name='Strength', description='How quickly the brush changes the fur',
        default=.5, min=0, max=1, subtype='FACTOR')
    groomLean: bpy.props.FloatProperty(name='Lean', description='How far combed fur leans over. 0 is upright, 1 lies flat on the surface',
        default=.7, min=0, max=1, subtype='FACTOR')
    groomLineScale: bpy.props.FloatProperty(name='Line Length', description='Length of the direction lines, relative to the average edge length of the mesh. Display only',
        default=1., min=.05, max=20, soft_max=5, update=lambda self, context: clear_lines())


def _vectors(collection, attribute):
    array = np.empty(len(collection) * 3, dtype=np.float32)
    collection.foreach_get(attribute, array)
    return array.reshape(-1, 3).astype(np.float64)


def _vertex_normals(mesh, loop_vertices):
    """Average corner normals: imported custom normals match across UV seams,
    where the split vertices' own normals do not."""
    count = len(mesh.vertices)
    if not len(loop_vertices):
        return normalize(_vectors(mesh.vertices, 'normal'))
    corner = _vectors(mesh.corner_normals, 'vector')
    total = np.stack([np.bincount(loop_vertices, corner[:, k], count) for k in range(3)], axis=1)
    missing = np.linalg.norm(total, axis=1) < 1e-6
    if missing.any():
        total[missing] = _vectors(mesh.vertices, 'normal')[missing]
    return normalize(total)


def _ints(collection, attribute):
    array = np.empty(len(collection), dtype=np.int32)
    collection.foreach_get(attribute, array)
    return array


def read_groom(mesh):
    attribute = mesh.attributes.get(ATTRIBUTE)
    if attribute is None or attribute.domain != 'POINT' or attribute.data_type != 'FLOAT_VECTOR':
        return np.zeros((len(mesh.vertices), 3))
    return _vectors(attribute.data, 'vector')


def write_groom(mesh, vectors):
    attribute = mesh.attributes.get(ATTRIBUTE)
    if attribute is not None and (attribute.domain != 'POINT' or attribute.data_type != 'FLOAT_VECTOR'):
        mesh.attributes.remove(attribute)
        attribute = None
    if attribute is None:
        attribute = mesh.attributes.new(ATTRIBUTE, 'FLOAT_VECTOR', 'POINT')
    attribute.data.foreach_set('vector', vectors.astype(np.float32).ravel())


def read_lengths(mesh):
    """Painted fur length per vertex, 0..1 as in the blue channel. None when not painted."""
    attribute = mesh.attributes.get(LENGTH_ATTRIBUTE)
    if attribute is None or attribute.domain != 'POINT' or attribute.data_type != 'FLOAT':
        return None
    array = np.empty(len(mesh.vertices), dtype=np.float32)
    attribute.data.foreach_get('value', array)
    return array.astype(np.float64)


def write_lengths(mesh, lengths):
    if read_lengths(mesh) is None:
        if LENGTH_ATTRIBUTE in mesh.attributes:
            mesh.attributes.remove(mesh.attributes[LENGTH_ATTRIBUTE])
        mesh.attributes.new(LENGTH_ATTRIBUTE, 'FLOAT', 'POINT')
    mesh.attributes[LENGTH_ATTRIBUTE].data.foreach_set('value', lengths.astype(np.float32))


def is_painted(mesh):
    return mesh.attributes.get(ATTRIBUTE) is not None or read_lengths(mesh) is not None


def _topology(mesh):
    """Corner vertices, edges and one fixed neighbour per vertex."""
    loops = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get('vertex_index', loops)
    edges = np.empty(len(mesh.edges) * 2, dtype=np.int32)
    mesh.edges.foreach_get('vertices', edges)
    edges = edges.reshape(-1, 2)
    neighbour = np.arange(len(mesh.vertices))
    neighbour[edges[:, 1]] = edges[:, 0]
    neighbour[edges[:, 0]] = edges[:, 1]
    return loops, edges, neighbour


def displayed_vectors(mesh, shown):
    """Stored vectors turned with the displayed (posed) mesh, in object space. None when not combed."""
    if mesh.attributes.get(ATTRIBUTE) is None:
        return None
    if len(mesh.vertices) != len(shown.vertices):
        return read_groom(shown)
    loops, _, neighbour = _topology(mesh)
    rest = vertex_frames(_vectors(mesh.vertices, 'co'), _vertex_normals(mesh, loops), neighbour)
    posed = vertex_frames(_vectors(shown.vertices, 'co'), _vertex_normals(shown, loops), neighbour)
    return from_frame(to_frame(read_groom(mesh), *rest), *posed)


def fur_entries(context):
    """SFur entries, those of the active collection first."""
    active = context.scene.re_mdf_toolpanel.sFurCollection
    first = [o for o in active.all_objects if o.get('~TYPE') == 'RE_SFUR_ENTRY'] if active else []
    return first + [o for o in context.scene.objects if o.get('~TYPE') == 'RE_SFUR_ENTRY' and o not in first]


def fur_slots(obj, entries):
    """{material slot: SFur entry or None} for the slots that carry shell fur."""
    slots = {}
    for index, slot in enumerate(obj.material_slots):
        if slot.material is None:
            continue
        entry = next((e for e in entries if preview.matching_material(slot.material, e.re_sfur_data.materialName)), None)
        if entry is not None or preview.fur_surface_node(slot.material.node_tree) is not None:
            slots[index] = entry
    return slots


def is_fur(obj, entries):
    return (obj is not None and obj.type == 'MESH' and obj.get('~TYPE') not in preview.HELPERS and obj.visible_get()
            and len(obj.data.polygons) > 0 and bool(fur_slots(obj, entries)))


def corner_frames(mesh):
    """Tangent and bitangent per corner, the basis of grooming texture RG in the shell shader."""
    primary, _ = preview._uv(mesh, 0)
    mesh.calc_tangents(uvmap=primary.name)
    tangents = _vectors(mesh.loops, 'tangent')
    signs = np.empty(len(mesh.loops), dtype=np.float32)
    mesh.loops.foreach_get('bitangent_sign', signs)
    return tangents, normalize(np.cross(_vectors(mesh.corner_normals, 'vector'), tangents)) * signs[:, None]


def texture_groom(obj, slots, context):
    """Directions of the grooming textures as object-space vectors and lengths 0..1, so that
    combing starts from what the texture already has. Returns (vectors, lengths, first error)."""
    count = len(obj.data.vertices)
    total, length, error = np.zeros((count, 3)), np.zeros(count), None
    samples = np.zeros(count)
    mesh = obj.to_mesh()
    try:
        loops = np.empty(len(mesh.loops), dtype=np.int32)
        mesh.loops.foreach_get('vertex_index', loops)
        slot_of_loop = np.repeat(_ints(mesh.polygons, 'material_index'), _ints(mesh.polygons, 'loop_total'))
        tangents = None
        for index, entry in slots.items():
            corner = np.flatnonzero(slot_of_loop == index)
            if entry is None or not len(corner):
                continue
            try:
                image = preview.load_groom(entry, obj.material_slots[index].material, context)
                if image is None:
                    continue
                if tangents is None:
                    tangents, bitangents = corner_frames(mesh)
                _, uv = preview._uv(mesh, int(entry.re_sfur_data.groomingTexCoordType))
                texels = preview.bilinear_repeat(preview.pixels(image), uv[corner])
                length += np.bincount(loops[corner], texels[:, 2], count)
                xy = texels[:, :2] * 2 - 1
                #8-bit textures cannot store exactly 0.5.
                xy[np.abs(xy).max(axis=1) < 1.5 / 255] = 0
                values = from_frame(xy, tangents[corner], bitangents[corner])
                for k in range(3):
                    total[:, k] += np.bincount(loops[corner], values[:, k], count)
                samples += np.bincount(loops[corner], minlength=count)
            except Exception as problem:
                error = error or str(problem)
    finally:
        obj.to_mesh_clear()
    length[samples == 0] = 1
    samples = np.maximum(samples, 1)
    return total / samples[:, None], length / samples, error


class GroomSurface:
    """World-space vertices of the mesh as displayed, with the groom in each vertex's own frame."""

    def __init__(self, obj, context):
        self.key = surface_key(obj)
        slots = fur_slots(obj, fur_entries(context))
        if not slots:
            raise ValueError(T('This mesh has no shell fur. Its material must match the material name of an SFur entry.'))
        mesh = obj.data
        #Loading a texture can re-evaluate the scene, so it comes before the evaluated mesh is read.
        self.warning = None
        #What the mesh holds instead of the texture; a brush adds its part.
        self.has_direction, lengths = mesh.attributes.get(ATTRIBUTE) is not None, read_lengths(mesh)
        self.has_length = lengths is not None
        stored = read_groom(mesh)
        if not (self.has_direction and self.has_length):
            vectors, texture_lengths, self.warning = texture_groom(obj, slots, context)
            if not self.has_direction:
                stored = vectors
            if not self.has_length:
                lengths = texture_lengths
        self.lengths = lengths
        shown = obj.evaluated_get(context.evaluated_depsgraph_get()).data
        if len(shown.vertices) != len(mesh.vertices):
            raise ValueError(T('A modifier changes the vertex count. Turn it off in the viewport to comb.'))
        loops, edges, neighbour = _topology(mesh)
        rest, rest_normal = _vectors(mesh.vertices, 'co'), _vertex_normals(mesh, loops)
        self.rest_frame = vertex_frames(rest, rest_normal, neighbour)
        matrix = np.array(obj.matrix_world)
        linear = matrix[:3, :3]
        if abs(np.linalg.det(linear)) < 1e-18:
            raise ValueError(T('The object has a zero scale'))
        local, local_normal = _vectors(shown.vertices, 'co'), _vertex_normals(shown, loops)
        self.object_frame = vertex_frames(local, local_normal, neighbour)
        self.position = local @ linear.T + matrix[:3, 3]
        self.normal = normalize(local_normal @ np.linalg.inv(linear))
        tangent, bitangent = vertex_frames(self.position, self.normal, neighbour)
        #A mirrored object flips the handedness of its surface.
        self.frame = tangent, bitangent * np.sign(np.linalg.det(linear))
        self.coords = to_frame(stored, *self.rest_frame)
        spans = np.linalg.norm(self.position[edges[:, 0]] - self.position[edges[:, 1]], axis=1)
        self.edge_length = float(spans.mean()) if len(spans) else .01
        #Copied now: the evaluated mesh may be freed before the first stroke.
        triangles = np.empty(len(shown.loop_triangles) * 3, dtype=np.int32)
        shown.loop_triangles.foreach_get('vertices', triangles)
        fur_face = np.isin(_ints(shown.polygons, 'material_index'), list(slots))
        self.triangles = triangles.reshape(-1, 3)[fur_face[_ints(shown.loop_triangles, 'polygon_index')]]
        self.fur = np.zeros(len(mesh.vertices), dtype=bool)
        self.fur[self.triangles] = True
        self.tree = self.lines = self.pairs = None
        self.weld = rest, rest_normal, edges

    def build_tree(self):
        if self.tree is None:
            self.tree = BVHTree.FromPolygons(self.position.tolist(), self.triangles.tolist(), all_triangles=True)
        return self.tree

    def smooth_pairs(self):
        if self.pairs is None:
            self.pairs = smooth_pairs(*self.weld, self.fur)
        return self.pairs

    def shown_values(self):
        """Arguments for the preview: painted vectors and lengths, None where the texture still rules."""
        return (from_frame(self.coords, *self.object_frame) if self.has_direction else None,
            self.lengths if self.has_length else None)

    def write(self, mesh):
        if self.has_direction:
            write_groom(mesh, from_frame(self.coords, *self.rest_frame))
        if self.has_length:
            write_lengths(mesh, self.lengths)


def surface_key(obj):
    return obj.name_full, obj.data.name_full, len(obj.data.vertices)


def get_surface(obj, context):
    key = surface_key(obj)
    if key not in _surfaces:
        _surfaces[key] = GroomSurface(obj, context)
    return _surfaces[key]


def clear_lines():
    for surface in _surfaces.values():
        surface.lines = None


def clear_surface():
    global _targets
    _surfaces.clear()
    _failed.clear()
    _targets = None


def line_data(surface, scale):
    """Root and tip of one line per vertex, as long as the fur, with a dark root and a tip
    coloured by lean. Places without fur get a short red line."""
    fur = surface.fur
    length = surface.lengths[fur, None]
    bare = length[:, 0] < MIN_LENGTH
    count = int(fur.sum())
    direction = fur_direction(surface.coords, surface.normal, *surface.frame)[fur]
    #Lift the root a little so that flat fur is not buried in the surface.
    root = (surface.position + surface.normal * surface.edge_length * .03)[fur]
    points = np.empty((count * 2, 3), dtype=np.float32)
    points[::2] = root
    points[1::2] = root + np.where(bare[:, None], surface.normal[fur] * .15, direction * length) * surface.edge_length * scale
    lean = np.clip(np.linalg.norm(surface.coords[fur], axis=1, keepdims=True), 0, 1)
    colors = np.ones((count * 2, 4), dtype=np.float32)
    colors[::2, :3] = (.05, .05, .08)
    colors[1::2, :3] = np.array((.2, .8, 1.)) * (1 - lean) + np.array((1., .75, .1)) * lean
    colors[1::2][bare, :3] = (1., .1, .1)
    return points, colors


def tool_active(context):
    if context.mode != 'OBJECT' or context.workspace is None:
        return False
    tool = context.workspace.tools.from_space_view3d_mode('OBJECT', create=False)
    return tool is not None and tool.idname == TOOL_ID


def fur_meshes(context, entries):
    return [obj for obj in context.visible_objects if is_fur(obj, entries)]


def comb_targets(context, refresh=False):
    """Visible fur meshes the brush works on: the chosen ones, or all of them."""
    global _targets
    if _targets is None or refresh:
        found = [obj.name for obj in fur_meshes(context, fur_entries(context))]
        chosen = {item.name for item in context.scene.re_sfur_groom.groomTargets}
        _targets = [name for name in found if name in chosen] or found
    objects = (context.scene.objects.get(name) for name in _targets)
    return [obj for obj in objects if obj is not None and obj.type == 'MESH' and obj.visible_get()]


def selected_fur(context, found):
    """The fur meshes meant by the selection: a mesh itself, its preview shells or its SFur entry."""
    result = []
    for obj in {*context.selected_objects, context.active_object} - {None}:
        kind = obj.get('~TYPE')
        if not obj.select_get():
            continue
        if kind == preview.TYPE:
            result.append(obj.get('re_sfur_source'))
        elif kind == 'RE_SFUR_ENTRY':
            result += [o for o in found if obj in fur_slots(o, [obj]).values()]
        else:
            result.append(obj)
    return [obj for obj in found if obj in result]


def panel_mesh(context):
    """The mesh the fur panel is about: the active one, or the one behind the active SFur entry or preview."""
    obj = context.active_object
    if obj is None:
        return None
    if obj.get('~TYPE') == 'RE_SFUR_ENTRY':
        return next((o for o in context.scene.objects if o.type == 'MESH' and o.get('~TYPE') not in preview.HELPERS
            and any(preview.matching_material(s.material, obj.re_sfur_data.materialName) for s in o.material_slots)), None)
    if obj.get('~TYPE') in preview.HELPERS:
        return obj.get('re_sfur_source')
    return obj if obj.type == 'MESH' else None


def logical_name(material):
    """Material name as written to the files, without Blender's .001 suffix."""
    for obj in bpy.data.objects:
        if obj.get('~TYPE') == 'RE_MDF_MATERIAL' and obj.re_mdf_material.linkedMaterial == material:
            return obj.re_mdf_material.materialName
    stem, _, number = material.name.rpartition('.')
    return stem if stem and number.isdigit() else material.name


def prepare_surfaces():
    """Timer: textures may be loaded here, which is not allowed while drawing."""
    context = bpy.context
    if context.mode != 'OBJECT':
        return
    for obj in comb_targets(context, refresh=True):
        if surface_key(obj) in _failed:
            continue
        try:
            get_surface(obj, context)
        except Exception as error:
            #The brush reports the reason when it is used.
            _failed.add(surface_key(obj))
            print(f'RE SFUR comb: {obj.name}: {error}')
    redraw(context)


def redraw(context):
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def draw_lines():
    context = bpy.context
    if not tool_active(context) or not context.space_data.overlay.show_overlays or context.scene.re_sfur_groom.groomBrush in {'PLANT', 'MASK'}:
        return
    surfaces = []
    for obj in comb_targets(context):
        key = surface_key(obj)
        if key in _surfaces:
            surfaces.append(_surfaces[key])
        elif key not in _failed and not bpy.app.timers.is_registered(prepare_surfaces):
            bpy.app.timers.register(prepare_surfaces, first_interval=0)
    if not surfaces:
        return
    shader = gpu.shader.from_builtin('POLYLINE_SMOOTH_COLOR')
    gpu.state.depth_test_set('LESS_EQUAL')
    gpu.state.blend_set('ALPHA')
    try:
        shader.bind()
        shader.uniform_float('viewportSize', gpu.state.viewport_get()[2:])
        shader.uniform_float('lineWidth', 2 * context.preferences.system.ui_scale)
        for surface in surfaces:
            if surface.lines is None:
                points, colors = line_data(surface, context.scene.re_sfur_groom.groomLineScale)
                surface.lines = batch_for_shader(shader, 'LINES', {'pos': points, 'color': colors})
            surface.lines.draw(shader)
    finally:
        gpu.state.depth_test_set('NONE')
        gpu.state.blend_set('NONE')


class Stroke:
    """One mesh during a stroke."""

    def __init__(self, obj, surface):
        self.obj, self.surface = obj, surface
        self.before = surface.coords.copy(), surface.lengths.copy(), surface.has_direction, surface.has_length
        self.pending = np.zeros(len(surface.coords), dtype=bool)
        self.changed = False

    def update_shells(self):
        if self.pending.any():
            preview.comb_shells(self.obj, *self.surface.shown_values(), self.pending)
            self.pending[:] = False

    def set(self, index, coords=None, lengths=None):
        """Take over what a brush returned. Values that stay as they are do not
        turn into painted ones."""
        surface = self.surface
        for name, flag, values in (('coords', 'has_direction', coords), ('lengths', 'has_length', lengths)):
            if values is None:
                continue
            old = getattr(surface, name)
            if not len(index) or np.abs(values - old[index]).max() < 1e-6:
                continue
            old[index] = values
            if not getattr(surface, flag):
                #From now on the shells use one value per vertex everywhere.
                setattr(surface, flag, True)
                self.pending[:] = True
            surface.lines = None
            self.pending[index] = True
            self.changed = True

    def store(self):
        self.surface.write(self.obj.data)

    def restore(self):
        if self.changed:
            surface = self.surface
            surface.coords, surface.lengths, surface.has_direction, surface.has_length = self.before
            self.pending[:] = True
            self.update_shells()


class WM_OT_SFurComb(bpy.types.Operator):
    bl_idname = 're_sfur.comb'
    bl_label = 'Comb Fur'
    bl_description = 'Drag over shell fur to change it with the current brush'
    bl_options = {'UNDO'}

    smooth: bpy.props.BoolProperty(name='Smooth', description='Smooth instead of using the current brush', options={'SKIP_SAVE'})
    invert: bpy.props.BoolProperty(name='Invert', description='Shorten with the length brush, pull out with the planting brush', options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and context.region_data is not None

    def invoke(self, context, event):
        #After an undo the shells are rebuilt with a delay; the stroke needs them now.
        if preview._pending:
            preview.flush_updates(True)
        self.brush = 'SMOOTH' if self.smooth else context.scene.re_sfur_groom.groomBrush
        self.strokes, tiled = [], False
        canvas = plant.canvas.shown(context)
        if canvas is not None:
            self.brush = 'CANVAS'
            try:
                self.strokes.append(plant.canvas.make_stroke(canvas, self.smooth))
            except ValueError as error:
                self.report({'ERROR'}, str(error))
                return {'CANCELLED'}
        for obj in comb_targets(context, refresh=True) if canvas is None else ():
            if self.brush == 'PLANT' and not plant.is_planted(obj.data):
                continue
            if self.brush == 'PLANT' and plant.tile.is_tiled(plant.tile.fur_material(obj)):
                tiled = True
                continue
            if self.brush == 'MASK' and not plant.mask.is_masked(plant.tile.fur_material(obj)):
                continue
            if obj.data.library is not None:
                self.report({'WARNING'}, T('Linked meshes cannot be combed') + ': ' + obj.name)
                continue
            try:
                surface = get_surface(obj, context)
                surface.build_tree()
            except ValueError as error:
                self.report({'WARNING'}, obj.name + ': ' + str(error))
                continue
            if surface.warning:
                self.report({'WARNING'}, T('The grooming texture could not be read, combing starts from upright fur: ') + surface.warning)
                surface.warning = None
            try:
                self.strokes.append({'PLANT': plant.PlantStroke, 'MASK': plant.mask.MaskStroke}.get(self.brush, Stroke)(obj, surface))
            except ValueError as error:
                self.report({'ERROR'}, str(error))
                return {'CANCELLED'}
        if not self.strokes and self.brush == 'PLANT':
            self.report({'WARNING'}, T('The planting brush needs the By Hand mode, switch in the fur panel') if tiled else T('Click Make Strands in the panel of the mesh first'))
            return {'CANCELLED'}
        if not self.strokes and self.brush == 'MASK':
            self.report({'WARNING'}, T('Turn on the mask in the fur panel first'))
            return {'CANCELLED'}
        if not self.strokes:
            self.report({'WARNING'}, T('No visible mesh has shell fur. Add a shell fur entry whose material name matches the fur material.'))
            return {'CANCELLED'}
        self.at_limit = False
        self.next_update = 0.
        self.last = np.array((event.mouse_region_x, event.mouse_region_y), dtype=float)
        if self.brush in {'PLANT', 'MASK', 'CANVAS'}:
            self.dab(context, self.last, self.last, context.scene.re_sfur_groom.groomRadius, 1.)
            self.update_shells(force=True)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        if event.type in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE'}:
            pressure = event.pressure if event.is_tablet else 1.
            self.move(context, np.array((event.mouse_region_x, event.mouse_region_y), dtype=float), pressure)
        elif event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            if not any(stroke.changed for stroke in self.strokes):
                if self.at_limit:
                    self.report({'INFO'}, T('The fur already has its full length. Raise Shell Height for longer fur.'))
                return {'CANCELLED'}
            self.update_shells(force=True)
            self.store(context)
            return {'FINISHED'}
        elif event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            self.cancel(context)
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}

    def store(self, context):
        """Writing tags the mesh as changed. Shells and lines already show the
        result, so that update must not rebuild them."""
        global _writing
        _writing = True
        try:
            with preview.updates_paused():
                for stroke in self.strokes:
                    if stroke.changed:
                        stroke.store()
                context.view_layer.update()
        finally:
            _writing = False

    def cancel(self, context):
        for stroke in self.strokes:
            stroke.restore()
        clear_lines()
        if context.area:
            context.area.tag_redraw()

    def move(self, context, mouse, pressure):
        distance = np.linalg.norm(mouse - self.last)
        if distance < MIN_STEP_PIXELS:
            return
        radius = context.scene.re_sfur_groom.groomRadius
        #Events are sparse in a fast stroke; fill the gap so that nothing is skipped.
        steps = int(np.ceil(distance / max(radius * .25, MIN_STEP_PIXELS)))
        start = self.last
        for k in range(steps):
            self.dab(context, start + (mouse - start) * (k / steps), start + (mouse - start) * ((k + 1) / steps), radius, pressure)
        self.last = mouse
        self.update_shells()
        context.area.tag_redraw()

    def update_shells(self, force=False):
        """Dense shells can take longer than the time between mouse events; leave
        at least as much time for drawing as the update itself takes."""
        start = time.perf_counter()
        if not force and start < self.next_update:
            return
        for stroke in self.strokes:
            stroke.update_shells()
        self.next_update = time.perf_counter() * 2 - start

    def dab(self, context, start, end, radius, pressure):
        region, view = context.region, context.region_data
        origin = view3d_utils.region_2d_to_origin_3d(region, view, end)
        into = view3d_utils.region_2d_to_vector_3d(region, view, end).normalized()
        every = [stroke.surface.tree.ray_cast(origin, into) for stroke in self.strokes]
        hits = [hit for hit in every if hit[0] is not None]
        if not hits:
            return
        center = min(hits, key=lambda hit: hit[3])[0]
        at = lambda point: view3d_utils.region_2d_to_location_3d(region, view, point, center)
        here = at(end)
        world_radius = (at(end + (radius, 0)) - here).length
        settings = context.scene.re_sfur_groom
        if self.brush in {'PLANT', 'MASK', 'CANVAS'}:
            #Only the mesh under the cursor.
            stroke, hit = min(((s, h) for s, h in zip(self.strokes, every) if h[0] is not None), key=lambda item: item[1][3])
            stroke.dab(context, end, hit, world_radius, radius, self.invert, *((pressure,) if self.brush != 'PLANT' else ()))
            return
        for stroke in self.strokes:
            surface = stroke.surface
            travel, strength = np.linalg.norm(end - start) / radius, settings.groomStrength * 3 * pressure
            if self.brush == 'COMB':
                stroke.set(*comb(surface.coords, surface.position, surface.normal, *surface.frame,
                    np.array(center), world_radius, np.array(here - at(start)), np.array(into),
                    strength, settings.groomLean, travel, surface.fur))
                continue
            index, weight, _ = brush_vertices(surface.position, surface.normal, np.array(center), world_radius, np.array(into), surface.fur)
            if not len(index):
                continue
            if self.brush == 'LENGTH':
                self.at_limit |= not self.invert and bool((surface.lengths[index] >= 1).all())
                stroke.set(index, lengths=change_length(surface.lengths, index, weight, strength, travel, self.invert))
            else:
                amount = 1 - (1 - np.clip(strength * weight, 0, 1)) ** (travel * 4)
                #One pass only reaches the next vertices, so dense meshes get more of them.
                for _ in range(int(np.clip(round(world_radius / surface.edge_length / 6), 1, 6))):
                    stroke.set(index, *smooth(surface.coords, surface.lengths, surface.normal, *surface.frame, index, amount, *surface.smooth_pairs()))


class WM_OT_SFurStartComb(bpy.types.Operator):
    bl_idname = 're_sfur.start_comb'
    bl_label = 'Comb Fur'
    bl_description = ('Turn on the comb tool for shell fur. Drag over the fur or its shell preview.\n'
        'Direction and length are stored on the mesh; the grooming texture is not changed')

    items: bpy.props.CollectionProperty(type=SFurCombItem, options={'SKIP_SAVE'})

    def collect(self, context):
        """One item per visible fur mesh, ticked by the selection, or all when nothing relevant is selected."""
        entries = fur_entries(context)
        found = fur_meshes(context, entries)
        ticked = selected_fur(context, found) or found
        self.items.clear()
        for obj in found:
            item = self.items.add()
            item.name, item.use = obj.name, obj in ticked
            item.material = ', '.join(obj.material_slots[k].material.name for k in fur_slots(obj, entries))

    def invoke(self, context, event):
        self.collect(context)
        if context.mode != 'OBJECT' or len(self.items) < 2:
            return self.execute(context)
        return context.window_manager.invoke_props_dialog(self, width=360, title=T('Meshes to Comb'), confirm_text=T('Comb Fur'))

    def draw(self, context):
        column = self.layout.column(align=True)
        for item in self.items:
            row = column.row()
            row.prop(item, 'use', text=item.name)
            row.label(text=item.material, icon='MATERIAL')

    def execute(self, context):
        if context.mode != 'OBJECT':
            self.report({'ERROR'}, T('Switch to Object Mode to comb fur'))
            return {'CANCELLED'}
        if not self.items:
            self.collect(context)
        names = [item.name for item in self.items if item.use]
        if not names:
            message = 'Tick at least one mesh' if self.items else 'No visible mesh has shell fur. Add a shell fur entry whose material name matches the fur material.'
            self.report({'ERROR'}, T(message))
            return {'CANCELLED'}
        targets = context.scene.re_sfur_groom.groomTargets
        targets.clear()
        if len(names) < len(self.items):
            for name in names:
                targets.add().name = name
        clear_surface()
        bpy.ops.wm.tool_set_by_id(name=TOOL_ID, space_type='VIEW_3D')
        for obj in comb_targets(context):
            for entry in set(fur_slots(obj, fur_entries(context)).values()) - {None}:
                data = entry.re_sfur_data
                if not data.bendRate and not data.bendRootRate:
                    self.report({'WARNING'}, T('Bend Rate and Bend Root Rate are both 0, so the shells will not lean') + ': ' + data.materialName)
        redraw(context)
        return {'FINISHED'}


class WM_OT_SFurClearComb(bpy.types.Operator):
    bl_idname = 're_sfur.clear_comb'
    bl_label = 'Discard Combing'
    bl_description = 'Remove the combed direction and length from the active mesh and go back to the grooming texture'
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = panel_mesh(context) if context.mode == 'OBJECT' else None
        return obj is not None and is_painted(obj.data)

    def execute(self, context):
        obj = panel_mesh(context)
        for name in (ATTRIBUTE, LENGTH_ATTRIBUTE):
            if name in obj.data.attributes:
                obj.data.attributes.remove(obj.data.attributes[name])
        clear_surface()
        preview.request_update(obj)
        redraw(context)
        return {'FINISHED'}


class SFurCombTool(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = TOOL_ID
    bl_label = 'Comb Fur'
    bl_icon = 'brush.particle.comb'
    bl_widget = None
    bl_keymap = (
        ('re_sfur.comb', {'type': 'LEFTMOUSE', 'value': 'PRESS'}, None),
        ('re_sfur.comb', {'type': 'LEFTMOUSE', 'value': 'PRESS', 'shift': True}, {'properties': [('smooth', True)]}),
        ('re_sfur.comb', {'type': 'LEFTMOUSE', 'value': 'PRESS', 'ctrl': True}, {'properties': [('invert', True)]}),
        ('wm.radial_control', {'type': 'F', 'value': 'PRESS'},
         {'properties': [('data_path_primary', 'scene.re_sfur_groom.groomRadius')]}),
        ('wm.radial_control', {'type': 'F', 'value': 'PRESS', 'shift': True},
         {'properties': [('data_path_primary', 'scene.re_sfur_groom.groomStrength')]}),
    )

    def bl_description(context, item, keymap):
        return T('Plant, comb, lengthen or shorten shell fur. Hold Shift to smooth, Ctrl to shorten or pull out. Stored on the mesh; the grooming texture is not changed')

    def draw_settings(context, layout, tool):
        settings = context.scene.re_sfur_groom
        canvas = plant.canvas.shown(context)
        if canvas is not None:
            plant.canvas.draw_brush(layout, settings, canvas)
            return
        row = layout.row(align=True)
        row.use_property_split = False
        for brush, label in (('PLANT', 'Plant'), ('COMB', 'Comb'), ('LENGTH', 'Length'), ('SMOOTH', 'Smooth'), ('MASK', 'Mask')):
            row.prop_enum(settings, 'groomBrush', brush, text=T(label))
        if settings.groomBrush == 'PLANT':
            prop(layout, settings, 'groomRadius')
            plant.draw_brush(layout, settings)
            return
        if settings.groomBrush == 'MASK':
            prop(layout, settings, 'groomRadius')
            plant.mask.draw_brush(layout, settings)
            return
        for name in ('groomRadius', 'groomStrength', 'groomLean', 'groomLineScale'):
            if name != 'groomLean' or settings.groomBrush == 'COMB':
                prop(layout, settings, name)
        op(layout, 're_sfur.start_comb', text='Choose Meshes', icon='MESH_DATA')

    def draw_cursor(context, tool, xy):
        draw_circle_2d(xy, (1., 1., 1., .8), context.scene.re_sfur_groom.groomRadius, segments=48)


@persistent
def on_depsgraph(scene, depsgraph):
    if not (_surfaces or _failed) or _writing:
        return
    changed = {update.id.name_full for update in depsgraph.updates if update.is_updated_geometry or update.is_updated_transform}
    for key in [key for key in _surfaces if changed.intersection(key[:2])]:
        del _surfaces[key]
    for key in [key for key in _failed if changed.intersection(key[:2])]:
        _failed.discard(key)


@persistent
def on_reload(*args):
    clear_surface()


def _handlers():
    handlers = bpy.app.handlers
    return ((handlers.depsgraph_update_post, on_depsgraph), (handlers.frame_change_post, on_depsgraph),
            (handlers.undo_post, on_reload), (handlers.redo_post, on_reload), (handlers.load_pre, on_reload))


def register_groom():
    global _draw_handle
    bpy.types.Scene.re_sfur_groom = bpy.props.PointerProperty(type=SFurGroomPropertyGroup)
    bpy.utils.register_tool(SFurCombTool, separator=True)
    _draw_handle = bpy.types.SpaceView3D.draw_handler_add(draw_lines, (), 'WINDOW', 'POST_VIEW')
    for handlers, function in _handlers():
        if function not in handlers:
            handlers.append(function)
    plant.register_plant()


def unregister_groom():
    global _draw_handle
    for handlers, function in _handlers():
        if function in handlers:
            handlers.remove(function)
    if _draw_handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_draw_handle, 'WINDOW')
        _draw_handle = None
    bpy.utils.unregister_tool(SFurCombTool)
    plant.unregister_plant()
    clear_surface()
    del bpy.types.Scene.re_sfur_groom


from . import blender_sfur_plant as plant #it uses this module
