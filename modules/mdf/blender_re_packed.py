"""MDF masks whose channel or UV rules depend on the full master path."""

RE4_CHARACTER = "_chainsaw/mastermaterial/master/character_default_emissive.mmtr"
RE4_ENV = "_chainsaw/mastermaterial/master/env_default_emissive.mmtr"
RE9_SKIN = "materialshader/master/ch_skin_detail_record_wet_burnt.mmtr"
RE9_HAIR = "materialshader/master/ch_hair_record_wet_burnt.mmtr"
RE9_MASTERS = {
    RE9_SKIN,
    "materialshader/master/ch_default.mmtr",
    "materialshader/master/ch_default_record.mmtr",
    "materialshader/master/ch_default_record_wet.mmtr",
    "materialshader/master/ch_default_record_emissive.mmtr",
    "materialshader/master/ch_detail_record_wet_burnt.mmtr",
    RE9_HAIR,
    "materialshader/master/chwp_emissive.mmtr",
}
AO_UV = "OcclusionMap_UseSecondaryUV"
CAVITY_UV = "CavityMap_UseSecondaryUV"
LIVE_PROPERTIES = {
    AO_UV, CAVITY_UV, "Use_TertiaryUV", "Cavity", "Cavity_Intensity", "Occlusion_Intensity",
    "Alpha_Min", "Alpha_Max", "Alpha_Min_Far", "Alpha_Max_Far", "Enable_AlphaFade",
    "Alpha_FadeRange", "Alpha_FresnelParams", "AlphaTestRef",
    "SSS_BlendRate", "Ignore_AlphaMap", "NormalMapWeaken", "Translucency",
}


def is_character(info):
    return info["gameName"] == "RE9" and info.get("masterPath") in RE9_MASTERS


def scalar(tree, info, name, default=0.0):
    from .blender_nodes_re_mdf import addPropertyNode
    prop = info["mPropDict"].get(name)
    if prop is None or prop.paramCount != 1:
        return default
    return addPropertyNode(prop, info["currentPropPos"], tree).outputs["Value"]


def blend_uv(tree, first, second, factor, name):
    # UV coordinates can extend outside the unit square, including negative tiles.
    delta = tree.nodes.new("ShaderNodeVectorMath")
    delta.operation = "SUBTRACT"
    tree.links.new(second, delta.inputs[0])
    tree.links.new(first, delta.inputs[1])
    scale = tree.nodes.new("ShaderNodeVectorMath")
    scale.operation = "SCALE"
    tree.links.new(delta.outputs[0], scale.inputs[0])
    tree.links.new(factor, scale.inputs["Scale"])
    result = tree.nodes.new("ShaderNodeVectorMath")
    result.operation = "ADD"
    result.name = name
    tree.links.new(first, result.inputs[0])
    tree.links.new(scale.outputs[0], result.inputs[1])
    for step, node in enumerate((delta, scale, result)):
        node.location = (-500 + 200 * step, -1100)
    return result.outputs[0]


def alternate_sample(tree, info, image, use_third):
    uv = tree.nodes["UVMap2Node"].outputs["UV"]
    if use_third:
        weight = scalar(tree, info, "Use_TertiaryUV")
        if not isinstance(weight, (int, float)):
            third = tree.nodes.new("ShaderNodeUVMap")
            third.name = "UVMap3Node"
            third.uv_map = "UVMap2"
            third.location = (-800, 300)
            uv = blend_uv(tree, uv, third.outputs["UV"], weight, "RE9 Alternate UV")
    other = tree.nodes.new("ShaderNodeTexImage")
    other.name = "UV2_" + image.name
    other.image = image.image
    other.interpolation = image.interpolation
    other.extension = image.extension
    other.location = (image.location.x, image.location.y - 340)
    tree.links.new(uv, other.inputs["Vector"])
    return other


def environment_ao(tree, info, image):
    from .blender_nodes_re_mdf import ShaderGroupBuilder
    b = ShaderGroupBuilder(tree)
    weight = scalar(tree, info, AO_UV)
    uv = tree.nodes["UVMap1Node"].outputs["UV"]
    if not isinstance(weight, (int, float)):
        uv = blend_uv(tree, uv, tree.nodes["UVMap2Node"].outputs["UV"], weight, "RE4 Occlusion UV")
    tree.links.new(uv, image.inputs["Vector"])
    red = b.separate(image.outputs["Color"])["Red"]
    value = b.math("MULTIPLY", red, image.outputs["Alpha"])
    value.node.name = "RE4 Occlusion"
    red.node.location = (image.location.x+320, image.location.y)
    value.node.location = (image.location.x+530, image.location.y)
    info["aoNodeLayerGroup"].addMixLayer(value)


def layout_mask(tree, start):
    """Keep the mask operations legible when automatic layout is off."""
    nodes = [node for node in list(tree.nodes)[start:] if node.type in
             {"MATH", "SEPARATE_COLOR", "NEW_GEOMETRY", "CAMERA", "VECT_MATH"} and node.location.y == 0]
    parents = {node: [] for node in nodes}
    for link in tree.links:
        if link.to_node in parents and link.from_node in parents:
            parents[link.to_node].append(link.from_node)
    columns = {}
    rows = {}
    for node in nodes:
        col = max((columns[parent]+1 for parent in parents[node] if parent in columns), default=0)
        columns[node] = col
        row = rows.get(col, 0)
        node.location = (-1600 + 205*col, -1900 - 305*row)
        rows[col] = row + 1


def remap(b, value, low, high):
    # Reversed ranges invert the mask. Equal endpoints still give a finite result.
    span = b.math("SUBTRACT", high, low)
    distance = b.math("MAXIMUM", b.math("ABSOLUTE", span), .0001)
    width = b.select(b.math("LESS_THAN", span, 0.), b.math("MULTIPLY", distance, -1.), distance)
    return b.math("DIVIDE", b.math("SUBTRACT", value, low), width, clamp=True)


def hair_coverage(tree, info, b, red):
    from .blender_nodes_re_mdf import addPropertyNode
    props = info["mPropDict"]
    if "AlphaTestRef" in props:
        shadow = b.math("GREATER_THAN", red, scalar(tree, info, "AlphaTestRef"))
        shadow.node.name = "RE9 Hair Shadow"
        info["hairShadow"] = shadow
    low = scalar(tree, info, "Alpha_Min")
    high = scalar(tree, info, "Alpha_Max", 1.)
    fade = props.get("Alpha_FadeRange")
    if fade and fade.paramCount == 4 and "Enable_AlphaFade" in props:
        limits = addPropertyNode(fade, info["currentPropPos"], tree).outputs
        distance = tree.nodes.new("ShaderNodeCameraData").outputs["View Distance"]
        far = b.math("MULTIPLY", remap(b, distance, limits["X"], limits["Y"]),
                     scalar(tree, info, "Enable_AlphaFade"))
        low = b.lerp(low, scalar(tree, info, "Alpha_Min_Far", low), far)
        high = b.lerp(high, scalar(tree, info, "Alpha_Max_Far", high), far)
    coverage = remap(b, red, low, high)
    fresnel = props.get("Alpha_FresnelParams")
    if fresnel and fresnel.paramCount == 4:
        factors = addPropertyNode(fresnel, info["currentPropPos"], tree).outputs
        geom = tree.nodes.new("ShaderNodeNewGeometry")
        dot = tree.nodes.new("ShaderNodeVectorMath")
        dot.operation = "DOT_PRODUCT"
        tree.links.new(geom.outputs["Normal"], dot.inputs[0])
        tree.links.new(geom.outputs["Incoming"], dot.inputs[1])
        angle = remap(b, b.math("ABSOLUTE", dot.outputs["Value"]), factors["Z"], factors["W"])
        coverage = b.math("MULTIPLY", coverage, b.lerp(factors["Y"], factors["X"], angle))
    return coverage


def hair_opacity(tree, info):
    from .blender_nodes_re_mdf import ShaderGroupBuilder
    # The surface uses continuous coverage. Only shadow rays use the hard threshold.
    ray = tree.nodes.new("ShaderNodeLightPath")
    ray.location = (-700, -1300)
    start = len(tree.nodes)
    result = ShaderGroupBuilder(tree).lerp(
        info["alphaSocket"], info["hairShadow"], ray.outputs["Is Shadow Ray"])
    for i, node in enumerate(list(tree.nodes)[start:]):
        node.location = (-470+210*i, -1350)
    return result


def packed_mask(tree, slot, info):
    from .blender_nodes_re_mdf import ShaderGroupBuilder
    master = info.get("masterPath")
    re4 = info["gameName"] == "RE4" and master == RE4_CHARACTER
    env = info["gameName"] == "RE4" and master == RE4_ENV
    skin = master == RE9_SKIN
    if env:
        expected = "AlphaTranslucentOcclusionSSSMap"
    elif re4:
        expected = "AlphaTranslucentOcclusionCavityMap"
    elif is_character(info):
        expected = "SSSCavityOcclusionTranslucentMap" if skin else "AlphaCavityOcclusionTranslucentMap"
    else:
        return False
    image = tree.nodes[slot]
    if slot != expected or image.type != "TEX_IMAGE" or image.image is None:
        return False
    start = len(tree.nodes)
    props = info["mPropDict"]
    b = ShaderGroupBuilder(tree)
    if not image.inputs["Vector"].is_linked:
        tree.links.new(tree.nodes["UVMap1Node"].outputs["UV"], image.inputs["Vector"])
    primary = b.separate(image.outputs["Color"])
    info["packedMask"] = True
    if env:
        # The separate OcclusionMap supplies AO, regardless of binding order.
        if not info["isMaskAlphaMMTR"] and "BaseAlphaMap" not in info["textureNodeDict"]:
            info["alphaSocket"] = primary["Red"]
        info["translucentSocket"] = primary["Green"]
        primary["Green"].node.location = (image.location.x+320, image.location.y)
        return True
    ao = primary["Blue"]
    cavity = image.outputs["Alpha"] if re4 else primary["Green"]
    if AO_UV in props or (not re4 and CAVITY_UV in props):
        alternate = alternate_sample(tree, info, image, not re4)
        secondary = b.separate(alternate.outputs["Color"])
        weight = scalar(tree, info, AO_UV)
        if re4:
            ao = b.select(b.greater0(weight), secondary["Blue"], ao)
        else:
            # The two masks share one sample gate but retain separate blend weights.
            cw = scalar(tree, info, CAVITY_UV)
            use = b.greater0(b.math("ADD", weight, cw))
            ao = b.lerp(ao, secondary["Blue"], b.math("MULTIPLY", weight, use))
            cavity = b.lerp(cavity, secondary["Green"], b.math("MULTIPLY", cw, use))
    if "Cavity" in props:
        cavity = b.math("MULTIPLY", cavity, scalar(tree, info, "Cavity", 1.))
    if not re4:
        if "Cavity_Intensity" in props:
            cavity = b.lerp(1., cavity, scalar(tree, info, "Cavity_Intensity", 1.))
        if "Occlusion_Intensity" in props:
            ao = b.lerp(1., ao, scalar(tree, info, "Occlusion_Intensity", 1.))
    info["aoNodeLayerGroup"].addMixLayer(ao)
    info["cavityNodeLayerGroup"].addMixLayer(cavity)
    info["translucentSocket"] = primary["Green"] if re4 else image.outputs["Alpha"]
    red = primary["Red"]
    if not re4 and "Ignore_AlphaMap" in props:
        red = b.lerp(red, 1., scalar(tree, info, "Ignore_AlphaMap"))
    if skin:
        if "SSS_BlendRate" in props:
            red = b.math("MULTIPLY", red, scalar(tree, info, "SSS_BlendRate"), clamp=True)
            red.node.name = "RE9 Skin Scattering"
            info["skinWeight"] = red
        info["subsurfaceSocket"] = red
    elif not info["isMaskAlphaMMTR"] and "BaseAlphaMap" not in info["textureNodeDict"]:
        info["alphaSocket"] = hair_coverage(tree, info, b, red) if master == RE9_HAIR else red
    layout_mask(tree, start)
    return True


def normal_colour(tree, info, image):
    colour = image.outputs["Color"]
    if not is_character(info) or "NormalMapWeaken" not in info["mPropDict"] or image.type != "TEX_IMAGE":
        return colour
    # Blender decodes 2c-1. RE9 uses 2c-254/255 before blending towards the flat normal.
    offset = tree.nodes.new("ShaderNodeVectorMath")
    offset.operation = "ADD"
    offset.inputs[1].default_value = (1/510,) * 3
    tree.links.new(colour, offset.inputs[0])
    offset.location = (image.location.x + 300, image.location.y)
    weaken = tree.nodes.new("ShaderNodeMixRGB")
    weaken.name = "RE9 Normal Attenuation"
    weaken.location = (image.location.x + 500, image.location.y)
    weaken.inputs["Color2"].default_value = (.5, .5, 1., 1.)
    tree.links.new(offset.outputs[0], weaken.inputs["Color1"])
    factor = scalar(tree, info, "NormalMapWeaken")
    if isinstance(factor, (float, int)):
        weaken.inputs["Fac"].default_value = factor
    else:
        tree.links.new(factor, weaken.inputs["Fac"])
    return weaken.outputs["Color"]


def add_backlighting(tree, info, bsdf):
    """Add diffuse transmission without attenuating reflection or emission."""
    from .blender_nodes_re_mdf import ShaderGroupBuilder
    mask = info.get("translucentSocket")
    if mask is None or "Translucency" not in info["mPropDict"]:
        return
    b = ShaderGroupBuilder(tree)
    x, y = bsdf.location
    strength = b.math("MULTIPLY", mask, scalar(tree, info, "Translucency"), clamp=True)
    strength.node.name = "RE Transmission"
    strength.node.location = (x - 400, y - 900)
    alpha = bsdf.inputs["Alpha"]
    if alpha.is_linked:
        strength = b.math("MULTIPLY", strength, alpha.links[0].from_socket)
        strength.node.location = (x - 200, y - 900)
    colour = tree.nodes.new("ShaderNodeVectorMath")
    colour.operation = "SCALE"
    colour.location = (x, y - 900)
    base = bsdf.inputs["Base Color"]
    if base.is_linked:
        tree.links.new(base.links[0].from_socket, colour.inputs[0])
    else:
        colour.inputs[0].default_value = base.default_value[:3]
    tree.links.new(strength, colour.inputs["Scale"])
    back = tree.nodes.new("ShaderNodeBsdfTranslucent")
    back.location = (x + 320, y - 450)
    tree.links.new(colour.outputs[0], back.inputs["Color"])
    normal = bsdf.inputs["Normal"]
    if normal.is_linked:
        tree.links.new(normal.links[0].from_socket, back.inputs["Normal"])
    add = tree.nodes.new("ShaderNodeAddShader")
    add.name = "RE Backlighting"
    add.location = (x + 550, y)
    tree.links.new(info["currentShaderOutput"], add.inputs[0])
    tree.links.new(back.outputs[0], add.inputs[1])
    info["currentShaderOutput"] = add.outputs[0]
