"""Strand-length shell fur surface of RE4 Character_ShellFur_8weight and RE9 Ch_ShellFur_*.

FurDetailMap.a is the strand length: a shell at relative height t keeps the
pixels with 1-(1-a)^Fur_HeightCurve >= t. RE9 adds a UV distortion, a depth
color map and Fur_ApplyToBottom. FurDust and the runtime damage, blood and wet
layers are not drawn.
"""
import bpy
from .blender_mhwilds_fur import HEIGHT_ATTRIBUTE, STRAND_SURFACE

REQUIRED_PROPS = {'FurDetailMap_Tiling_Offset', 'Fur_HeightCurve', 'Fur_DepthColor_Curve', 'Fur_NormalBlend'}
LIVE_PROPS = REQUIRED_PROPS | {'Fur_DepthColor', 'FurDetailUVDistortion_Tiling_Intensity', 'Fur_ApplyToBottom', 'Ignore_AlphaMap'}
GAMES = ('RE4', 'RE9')


def is_strand_fur(gameName, props):
    return gameName in GAMES and REQUIRED_PROPS.issubset(props)


def strand_texture_needed(textureType, props):
    """None when the slot does not belong to this surface."""
    if textureType == 'FurDetailMap':return True
    if textureType == 'FurDetailUVDistortionMap':
        prop = props.get('FurDetailUVDistortion_Tiling_Intensity')
        return prop is not None and any(prop.propValue[2:4])
    if textureType == 'Fur_DepthColorMap':
        prop = props.get('Fur_DepthColorMap_Enable')
        return prop is not None and prop.propValue[0] > 0
    return None


def _group(name, inputs, outputs, build):
    from .blender_nodes_re_mdf import ShaderGroupBuilder, newGroupSockets
    group = bpy.data.node_groups.get(name)
    if group is None:
        group = bpy.data.node_groups.new(name, 'ShaderNodeTree')
        newGroupSockets(group, inputs, 'INPUT')
        newGroupSockets(group, outputs, 'OUTPUT')
        b = ShaderGroupBuilder(group)
        build(b, b.nodes.new('NodeGroupInput').outputs, b.nodes.new('NodeGroupOutput').inputs)
    return group


def _build_uv(b, i, o):
    uv, noise = b.separateXYZ(i['UV']), b.separate(i['Distortion'])
    out = []
    #Distortion, tiling and offset apply in D3D V-down space, then V returns to Blender V-up.
    for axis, channel, coord in (('X', 'Red', uv['X']), ('Y', 'Green', b.math('SUBTRACT', 1, uv['Y']))):
        offset = b.math('MULTIPLY', b.math('MULTIPLY', i['Intensity '+axis], .001), b.math('MULTIPLY_ADD', noise[channel], 2, -254/255))
        out.append(b.math('MULTIPLY_ADD', b.math('ADD', coord, offset), i['Tiling '+axis], i['Offset '+axis]))
    b.links.new(b.combineXYZ(out[0], b.math('SUBTRACT', 1, out[1]), 0), o['Vector'])


def _build_surface(b, i, o):
    detail, color, normal, depth = (b.separate(i[n]) for n in ('Detail', 'Color', 'Normal Color', 'Depth Color'))
    t = i['Height']
    rest = b.math('POWER', b.math('MAXIMUM', b.math('SUBTRACT', 1, i['Detail Alpha']), 1e-6), i['Fur_HeightCurve'])
    cut = b.lerp(t, b.math('MAXIMUM', t, .005), i['Fur_ApplyToBottom'])
    hidden = b.math('LESS_THAN', b.math('SUBTRACT', 1, rest), cut)
    alpha = b.lerp(i['Alpha'], 1., i['Ignore_AlphaMap'])
    b.links.new(b.math('MINIMUM', alpha, b.math('SUBTRACT', 1, hidden)), o['Alpha'])
    tip = b.math('SUBTRACT', 1, b.math('POWER', b.math('MAXIMUM', rest, 1e-6),
                 b.math('MULTIPLY', i['Fur_DepthColor_Curve'], b.math('ADD', t, 1))))
    b.links.new(b.combineColor(*[b.math('MULTIPLY', color[c], b.lerp(depth[c], 1., tip)) for c in ('Red', 'Green', 'Blue')]), o['Color'])
    base = [b.math('MULTIPLY_ADD', normal[c], 2, -1) for c in ('Red', 'Green', 'Blue')]
    bent = b.normalize3(b.math('ADD', base[0], b.math('MULTIPLY_ADD', detail['Red'], 2, -1)),
                        b.math('ADD', base[1], b.math('MULTIPLY_ADD', detail['Green'], 2, -1)), base[2])
    mixed = [b.lerp(x, y, i['Fur_NormalBlend']) for x, y in zip(base, bent)]
    b.links.new(b.combineColor(*[b.math('MULTIPLY_ADD', x, .5, .5) for x in mixed]), o['Normal Color'])


def _uv_node(tree, info, propName, vector):
    from .blender_nodes_re_mdf import linkMHWildsProp
    floats = [n+' '+a for n in ('Tiling', 'Offset', 'Intensity') for a in 'XY']
    node = tree.nodes.new('ShaderNodeGroup')
    node.node_tree = _group('REFurStrandUV_v1', [('UV', 'NodeSocketVector'), ('Distortion', 'NodeSocketColor')]
                            + [(n, 'NodeSocketFloat') for n in floats], [('Vector', 'NodeSocketVector')], _build_uv)
    tree.links.new(vector, node.inputs['UV'])
    linkMHWildsProp(tree, info, propName, node.inputs['Tiling X'], output=0)
    linkMHWildsProp(tree, info, propName, node.inputs['Tiling Y'], output=1)
    return node


def _data_texture(texture):
    texture.image.colorspace_settings.name = 'Non-Color'
    texture.image.alpha_mode = 'CHANNEL_PACKED'
    texture.extension = 'REPEAT';texture.interpolation = 'Linear'


def add_strand_surface(tree, info):
    from .blender_nodes_re_mdf import hasLoadedImage, linkMHWildsProp
    props, images = info['mPropDict'], info['textureNodeDict']
    if not is_strand_fur(info['gameName'], props) or not hasLoadedImage(info, 'FurDetailMap'):
        return
    uv0 = tree.nodes['UVMap1Node'].outputs['UV']
    detail = images['FurDetailMap'];_data_texture(detail)
    uv = _uv_node(tree, info, 'FurDetailMap_Tiling_Offset', uv0)
    for name, output in (('Offset X', 2), ('Offset Y', 3)):
        linkMHWildsProp(tree, info, 'FurDetailMap_Tiling_Offset', uv.inputs[name], output=output)
    if strand_texture_needed('FurDetailUVDistortionMap', props) and hasLoadedImage(info, 'FurDetailUVDistortionMap'):
        noise = images['FurDetailUVDistortionMap'];_data_texture(noise)
        name = 'FurDetailUVDistortion_Tiling_Intensity'
        tree.links.new(_uv_node(tree, info, name, uv0).outputs['Vector'], noise.inputs['Vector'])
        tree.links.new(noise.outputs['Color'], uv.inputs['Distortion'])
        linkMHWildsProp(tree, info, name, uv.inputs['Intensity X'], output=2)
        linkMHWildsProp(tree, info, name, uv.inputs['Intensity Y'], output=3)
    tree.links.new(uv.outputs['Vector'], detail.inputs['Vector'])

    floats = ('Fur_HeightCurve', 'Fur_DepthColor_Curve', 'Fur_NormalBlend', 'Fur_ApplyToBottom', 'Ignore_AlphaMap')
    node = tree.nodes.new('ShaderNodeGroup')
    node.name = STRAND_SURFACE
    node.node_tree = _group('REFurStrandSurface_v1',
        [(n, 'NodeSocketColor') for n in ('Color', 'Normal Color', 'Detail', 'Depth Color')]
        + [(n, 'NodeSocketFloat') for n in ('Detail Alpha', 'Alpha', 'Height') + floats],
        [('Color', 'NodeSocketColor'), ('Normal Color', 'NodeSocketColor'), ('Alpha', 'NodeSocketFloat')], _build_surface)
    height = tree.nodes.new('ShaderNodeAttribute');height.attribute_name = HEIGHT_ATTRIBUTE
    tree.links.new(height.outputs['Fac'], node.inputs['Height'])
    tree.links.new(detail.outputs['Color'], node.inputs['Detail'])
    tree.links.new(detail.outputs['Alpha'], node.inputs['Detail Alpha'])
    for name in floats:
        linkMHWildsProp(tree, info, name, node.inputs[name], 0.)
    node.inputs['Depth Color'].default_value = (1, 1, 1, 1)
    linkMHWildsProp(tree, info, 'Fur_DepthColor', node.inputs['Depth Color'], output='Color')
    if strand_texture_needed('Fur_DepthColorMap', props) and hasLoadedImage(info, 'Fur_DepthColorMap'):
        texture = images['Fur_DepthColorMap']
        secondary = props.get('Fur_DepthCOlorMap_UseSecondaryUV')
        source = 'UVMap2Node' if secondary is not None and secondary.propValue[0] > 0 else 'UVMap1Node'
        tree.links.new(tree.nodes[source].outputs['UV'], texture.inputs['Vector'])
        multiply = tree.nodes.new('ShaderNodeMixRGB');multiply.blend_type = 'MULTIPLY';multiply.inputs[0].default_value = 1
        depth = node.inputs['Depth Color']
        if depth.is_linked:tree.links.new(depth.links[0].from_socket, multiply.inputs[1])
        else:multiply.inputs[1].default_value = depth.default_value
        tree.links.new(texture.outputs['Color'], multiply.inputs[2])
        tree.links.new(multiply.outputs[0], depth)
    for key, slot, default in (('albedoNodeLayerGroup', 'Color', (.5, .5, .5, 1)), ('normalNodeLayerGroup', 'Normal Color', (.5, .5, 1, 1))):
        layer = info[key]
        node.inputs[slot].default_value = default
        if layer.currentOutSocket is not None:tree.links.new(layer.currentOutSocket, node.inputs[slot])
        layer.currentOutSocket = node.outputs[slot]
    if info.get('alphaSocket') is not None:tree.links.new(info['alphaSocket'], node.inputs['Alpha'])
    else:node.inputs['Alpha'].default_value = 1.
    info['alphaSocket'] = node.outputs['Alpha']
