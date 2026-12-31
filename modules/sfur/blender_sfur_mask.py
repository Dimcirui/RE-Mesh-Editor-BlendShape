"""Fur mask: where fur grows, over the whole UV map and independent of the repeating strands.

RE4 cuts a fur pixel when red of AlphaTranslucentOcclusionCavityMap is below
AlphaTestRef, on every shell and on the base. That map is not tiled, so it can hold
a mask for tiled strands too. The mask is a base (white, black or an image) with a
painted layer over it. Both belong to the material, as the map does.
"""
import bpy
import numpy as np

from ..i18n import T, op, prop
from . import blender_sfur_groom as groom
from . import blender_sfur_plant as plant
from .sfur_mask_math import Layer, cut, resize

SLOT = 'AlphaTranslucentOcclusionCavityMap'
LAYER = 're_sfur_mask_layer'
SIZES = (512, 1024, 2048, 4096)
_masks = {} #by session_uid of the material
_places = {} #by session_uid of the mesh


def can_mask(material):
    return material is not None and material.node_tree is not None and material.node_tree.nodes.get(SLOT) is not None


def is_masked(material):
    return can_mask(material) and material.re_sfur_mask.use


def image_pixels(image):
    width, height = image.size
    if not width or not height or len(image.pixels) != width * height * image.channels:
        raise ValueError(T('The mask image could not be read: ') + image.name)
    values = np.empty(width * height * image.channels, dtype=np.float32)
    image.pixels.foreach_get(values)
    return values.reshape(height, width, image.channels)


class Mask:
    """The arrays behind the mask of one material."""

    def __init__(self, material):
        settings = material.re_sfur_mask
        self.size = size = int(settings.size)
        stored = material.get(LAYER)
        self.layer = Layer(size) if stored is None else Layer.unpack(np.array(stored, dtype=np.int32), size)
        if settings.base == 'IMAGE' and settings.image is not None:
            pixels = image_pixels(settings.image)
            gray = np.clip(pixels[..., :3 if pixels.shape[2] > 2 else 1].mean(axis=2, keepdims=True), 0, 1)
            base = resize(1 - gray if settings.invert else gray, size).ravel()
        else:
            base = np.full(size * size, settings.base != 'BLACK')
        self.base = base.astype(np.float32)
        #Translucency, occlusion and cavity stay as they are.
        self.texels = np.ones((size * size, 4), dtype=np.float32)
        if settings.source is not None and settings.source.size[0]:
            source = image_pixels(settings.source)
            if source.shape[2] == 4:
                self.texels[:] = resize(source, size).reshape(-1, 4)
        self.refresh()

    def refresh(self, texels=None):
        """texels: only those that changed."""
        if texels is None:
            self.mask = self.layer.over(self.base)
            self.texels[:, 0] = cut(self.mask)
        else:
            self.mask[texels] = self.layer.over(self.base, texels)
            self.texels[texels, 0] = cut(self.mask, texels)

    def levels(self):
        """RGBA rows of the texture and its smaller levels. Each is cut anew: averaged gaps would close or spread."""
        mask, rest = self.mask.reshape(self.size, self.size, 1), self.texels.reshape(self.size, self.size, 4)
        result, size = [], self.size
        while size >= 4:
            level = resize(rest, size).copy()
            level[..., 0] = cut(resize(mask, size).ravel()).reshape(size, size)
            result.append(level)
            size //= 2
        return result


def mask_image(material):
    settings = material.re_sfur_mask
    size, image = int(settings.size), settings.result
    if image is None:
        image = settings.result = bpy.data.images.new(material.name + ' Fur Mask', size, size, alpha=True)
        image.colorspace_settings.name = 'Non-Color'
        image.alpha_mode = 'CHANNEL_PACKED'
        #Tells the preview that the shells do not depend on it.
        image[plant.SIZE] = size
    elif tuple(image.size) != (size, size):
        image.scale(size, size)
    return image


def upload(material, mask):
    image = mask_image(material)
    image.pixels.foreach_set(mask.texels.ravel())
    image.update()


def get_mask(material):
    """The mask, drawn again when settings or the painted layer changed, and shown in the material."""
    settings = material.re_sfur_mask
    node = material.node_tree.nodes[SLOT]
    if node.image is not None and node.image != settings.result:
        settings.source = node.image
    stored = material.get(LAYER)
    key = (settings.size, settings.base, settings.invert, settings.image and settings.image.session_uid, settings.source and settings.source.session_uid,
        settings.result and settings.result.session_uid, None if stored is None else hash(np.array(stored, dtype=np.int32).tobytes()))
    known = _masks.get(material.session_uid)
    if known is None or known[0] != key or settings.result is None:
        known = key, Mask(material)
        upload(material, known[1])
        _masks[material.session_uid] = (*key[:5], settings.result.session_uid, key[6]), known[1]
    plant.connect_image(material, settings.result, SLOT)
    return known[1]


def update_image(self, context):
    """As fine as the picture, so that small drawings in it stay sharp."""
    if self.image is not None and max(self.image.size):
        self.size = str(max(int(self.size), next((n for n in SIZES if n >= max(self.image.size)), SIZES[-1])))
    update(self, context)


def update(self, context):
    material = self.id_data
    if not can_mask(material):
        return
    if self.use:
        #An image may have been painted on since.
        _masks.pop(material.session_uid, None)
        try:
            get_mask(material)
        except ValueError as error:
            print(f'RE SFUR mask: {error}')
    elif self.result is not None and self.source is not None:
        plant.connect_image(material, self.source, SLOT)


class SFurMaskPropertyGroup(bpy.types.PropertyGroup):
    use: bpy.props.BoolProperty(name='Use Mask', description='Limit where fur grows. Where the mask is black the surface under the fur is cut away too, so work on a copy above the original mesh', update=update)
    base: bpy.props.EnumProperty(name='Base', default='WHITE', update=update, items=[
        ('WHITE', 'White', 'Fur everywhere, paint the bare places'),
        ('BLACK', 'Black', 'No fur, paint where it grows'),
        ('IMAGE', 'Image', 'Image over the UV map: white grows fur, black none, gray thins it out')])
    image: bpy.props.PointerProperty(name='Image', type=bpy.types.Image, update=update_image)
    invert: bpy.props.BoolProperty(name='Invert Mask', description='Grow fur where the image is black', update=update)
    size: bpy.props.EnumProperty(name='Mask Size', items=[(str(n), str(n), '') for n in SIZES], default='1024', update=update,
        description='Raised to the size of the picture when one is chosen. Painting reacts more slowly at 4096')
    source: bpy.props.PointerProperty(type=bpy.types.Image) #the map of the material without the mask
    result: bpy.props.PointerProperty(type=bpy.types.Image)


def places(obj, size):
    """(StrandMap for the UV layout, texels sorted by triangle, first texel of every triangle)"""
    mesh = obj.data
    layer = mesh.uv_layers[0].uv
    uv = np.empty(len(layer) * 2, dtype=np.float32)
    layer.foreach_get('vector', uv)
    key = size, hash(groom._vectors(mesh.vertices, 'co').tobytes()), hash(uv.tobytes())
    known = _places.get(mesh.session_uid)
    if known is None or known[0] != key:
        shape = plant.PlantMap(obj, size).map
        shape.texels = shape.height = None
        order = np.argsort(shape.owner, kind='stable')
        known = _places[mesh.session_uid] = key, shape, order, np.searchsorted(shape.owner[order], np.arange(len(shape.middle) + 1))
    return known[1:]


class MaskStroke:
    """One mesh during a stroke of the mask brush; the counterpart of groom.Stroke."""

    rest_point = plant.PlantStroke.rest_point

    def __init__(self, obj, surface):
        self.obj, self.surface = obj, surface
        self.material = plant.tile.fur_material(obj)
        self.mask = get_mask(self.material)
        self.mask.layer.begin()
        self.shape, self.order, self.first = places(obj, self.mask.size)
        self.changed = self.dirty = False
        self.scale = plant.object_scale(obj)

    def dab(self, context, mouse, center_hit, world_radius, pixels, invert, pressure=1.):
        settings = context.scene.re_sfur_groom
        center, normal = self.rest_point(center_hit[0], center_hit[2])
        self.paint(center, normal, world_radius / self.scale, settings.maskStrength * pressure, float((settings.maskPaint == 'GROW') != invert))

    def paint(self, center, normal, radius, strength, target):
        """target: 1 grows fur, 0 removes it."""
        shape = self.shape
        near = np.flatnonzero(shape.usable & (shape.normal @ normal > 0) & (np.linalg.norm(shape.middle - center, axis=1) < shape.reach + radius))
        if not len(near):
            return
        texels = np.concatenate([self.order[self.first[t]:self.first[t + 1]] for t in near])
        t = shape.owner[texels]
        uv = np.stack((texels % shape.size + .5, texels // shape.size + .5), axis=1) / shape.size - shape.uv[t, 0]
        #Meshes outside the first UV square use the same texels.
        uv -= np.round(uv - (shape.uv[t].mean(axis=1) - shape.uv[t, 0]))
        point = shape.position[t, 0] + np.einsum('nk,nkj->nj', uv, shape.along[t])
        weight = np.clip(2 - 2 * np.linalg.norm(point - center, axis=1) / radius, 0, 1)
        weight = (weight * weight * (3 - 2 * weight) * strength).astype(np.float32)
        hit = weight > 0
        texels = self.mask.layer.paint(texels[hit], weight[hit], target)
        if len(texels):
            self.mask.refresh(texels)
            self.changed = self.dirty = True

    def update_shells(self):
        if self.dirty:
            upload(self.material, self.mask)
            self.dirty = False

    def store(self):
        layer = self.mask.layer
        layer.begin()
        #The stored steps, so that the picture is the same after an undo.
        layer.value, layer.cover = np.round(layer.value * 255) / 255, np.round(layer.cover * 255) / 255
        self.mask.refresh()
        upload(self.material, self.mask)
        write_layer(self.material, self.mask.layer.pack())
        #What is stored is what the arrays hold already.
        key = _masks[self.material.session_uid][0]
        _masks[self.material.session_uid] = (*key[:-1], hash(np.array(self.material[LAYER], dtype=np.int32).tobytes())), self.mask

    def restore(self):
        if self.changed:
            self.mask.layer.undo_stroke()
            self.mask.refresh()
            upload(self.material, self.mask)


def write_layer(material, packed):
    #Removed first, see plant.write_stamps.
    if LAYER in material:
        del material[LAYER]
    if packed is not None:
        material[LAYER] = packed


class WM_OT_SFurPaintMask(bpy.types.Operator):
    bl_idname = 're_sfur.paint_mask'
    bl_label = 'Paint Mask'
    bl_description = 'Turn the mask on and paint it on the fur with a brush. Hold Ctrl for the opposite'
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and can_mask(plant.tile.fur_material(groom.panel_mesh(context)))

    def execute(self, context):
        obj = groom.panel_mesh(context)
        mask = plant.tile.fur_material(obj).re_sfur_mask
        if not mask.use:
            mask.use = True
        settings = context.scene.re_sfur_groom
        settings.groomBrush = 'MASK'
        settings.maskPaint = 'GROW' if mask.base == 'BLACK' else 'BARE'
        settings.groomTargets.clear()
        settings.groomTargets.add().name = obj.name
        groom.clear_surface()
        if not bpy.app.background:
            bpy.ops.wm.tool_set_by_id(name=groom.TOOL_ID, space_type='VIEW_3D')
        groom.redraw(context)
        return {'FINISHED'}


class WM_OT_SFurClearMask(bpy.types.Operator):
    bl_idname = 're_sfur.clear_mask'
    bl_label = 'Clear Painting'
    bl_description = 'Remove what was painted on the mask. The base stays'
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        material = plant.tile.fur_material(groom.panel_mesh(context))
        return material is not None and LAYER in material

    def execute(self, context):
        material = plant.tile.fur_material(groom.panel_mesh(context))
        write_layer(material, None)
        if is_masked(material):
            get_mask(material)
        groom.redraw(context)
        return {'FINISHED'}


def draw_settings(layout, obj):
    material = plant.tile.fur_material(obj)
    if not can_mask(material):
        return
    settings = material.re_sfur_mask
    header, body = layout.panel('re_sfur_mask', default_closed=not settings.use)
    header.prop(settings, 'use', text=T('Mask'))
    if body is None:
        return
    column = body.column()
    column.active = settings.use
    row = column.row(align=True)
    for base, label in (('WHITE', 'White'), ('BLACK', 'Black'), ('IMAGE', 'Image')):
        row.prop_enum(settings, 'base', base, text=T(label))
    if settings.base == 'IMAGE':
        row = column.row(align=True)
        row.template_ID(settings, 'image', open='image.open')
        row.prop(settings, 'invert', text='', icon='ARROW_LEFTRIGHT', toggle=True)
    row = column.row()
    row.prop(settings, 'size', expand=True, text=T('Size'))
    row = body.row(align=True)
    op(row, 're_sfur.paint_mask', icon='BRUSH_DATA')
    op(row, 're_sfur.clear_mask', icon='LOOP_BACK')


def draw_brush(layout, settings):
    row = layout.row(align=True)
    row.use_property_split = False
    for paint, label in (('BARE', 'Remove Fur'), ('GROW', 'Grow Fur')):
        row.prop_enum(settings, 'maskPaint', paint, text=T(label))
    prop(layout, settings, 'maskStrength')


def sync():
    for material in bpy.data.materials:
        if not material.get('re_sfur_material_source') and not material.get(plant.canvas.CLONE) and is_masked(material):
            try:
                get_mask(material)
            except ValueError as error:
                print(f'RE SFUR mask: {material.name}: {error}')


def forget():
    _masks.clear()
    _places.clear()


def register_mask():
    bpy.types.Material.re_sfur_mask = bpy.props.PointerProperty(type=SFurMaskPropertyGroup)


def unregister_mask():
    forget()
    del bpy.types.Material.re_sfur_mask
