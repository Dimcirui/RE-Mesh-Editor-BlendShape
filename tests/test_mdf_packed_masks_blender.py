"""Cycles checks for MDF masks, including edits through the material property callbacks."""
import importlib
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import addon_utils
import bpy

repo = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo.parent))
addon_utils.enable(repo.name, default_set=True)
main, mdf, ui = (importlib.import_module(repo.name + ".modules.mdf." + name)
                 for name in ("blender_re_mesh_mdf", "file_re_mdf", "re_mdf_propertyGroups"))
assert Path(main.__file__).resolve().is_relative_to(repo)
ACOT = "AlphaCavityOcclusionTranslucentMap"
SCOT = "SSSCavityOcclusionTranslucentMap"
ATOC = "AlphaTranslucentOcclusionCavityMap"
NRMR = "NormalRoughnessMap"
AO = "OcclusionMap_UseSecondaryUV"
CAV = "CavityMap_UseSecondaryUV"
IGNORE = "Ignore_AlphaMap"
BASE = "@MaterialShader/Master/Ch_Default.mmtr"
SKIN = "@MaterialShader/Master/Ch_Skin_Detail_Record_Wet_Burnt.mmtr"
RE4 = "_Chainsaw/MasterMaterial/Master/"
CHAR = RE4 + "Character_Default_Emissive.mmtr"
ENV = RE4 + "Env_Default_Emissive.mmtr"
# A non-linear centre texel distinguishes sampling a blended coordinate from blending two samples.
PIXELS = [.125, .25, .25, .875,  .875, .5, .125, .375,  .625, .75, .75, .5]
scene = bpy.context.scene
for obj in scene.objects:
    obj.hide_render = True
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 1
scene.cycles.use_denoising = False
scene.render.resolution_x = scene.render.resolution_y = 16
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "OPEN_EXR"
scene.render.image_settings.color_mode = "RGBA"
scene.render.image_settings.color_depth = "32"
bpy.ops.mesh.primitive_plane_add(size=2, location=(0, 0, 4))
plane = bpy.context.object
bpy.ops.object.camera_add(location=(0, 0, 6))
scene.camera = bpy.context.object
scene.camera.data.type = "ORTHO"
scene.camera.data.ortho_scale = 1
for index, x in enumerate((1/6, 5/6, .5)):
    uv = plane.data.uv_layers.active if not index else plane.data.uv_layers.new()
    uv.name = "UVMap" + str(index)
    for point in uv.data:
        point.uv = (x, .5)
plane.data.uv_layers.active_index = 0
props = {AO: 0., CAV: 0., "Use_TertiaryUV": 0., "Cavity": 1., "Cavity_Intensity": 1.,
         "Occlusion_Intensity": 1., "Translucency": .5, "NormalMapWeaken": 0., IGNORE: 0.}
original = {name: getattr(main, name) for name in
            ("Texconv", "unload_texconv", "getTexPath", "loadTex", "showErrorMessageBox", "addTextureNode")}


def load_image(*args):
    image = bpy.data.images.new("Packed mask", 3, 1, alpha=True, float_buffer=True)
    image.colorspace_settings.name = "Non-Color"
    image.alpha_mode = "CHANNEL_PACKED"
    image.pixels.foreach_set(PIXELS)
    image.update()
    return [image]


def fixture(game, master, slots, values, shader=0, rough=False):
    doc = mdf.MDFFile()
    doc.fileVersion = 51 if game == "RE9" else 32
    mat = mdf.Material()
    mat.materialName = "Surface"
    mat.mmtrPath = master
    mat.shaderType = shader
    if rough:
        field = next(f for f in mdf.getMDFFlagLayout(doc.fileVersion) if f[0] == "RoughTransparentEnable")
        flags = mdf.setMDFFlagField(0, field, 1)
        mat.flags.asInt32, mat.flagsB.asInt32 = mdf.splitMDFFlags(flags)
    mat.propertyList = []
    for name, value in values.items():
        prop = mdf.Property()
        prop.propName = name
        prop.propValue = value if isinstance(value, list) else [value]
        prop.paramCount = len(prop.propValue)
        mat.propertyList.append(prop)
    mat.textureList = []
    for slot in slots:
        binding = mdf.TextureBinding()
        binding.textureType = slot
        binding.texturePath = "test/" + slot + ".tex"
        mat.textureList.append(binding)
    doc.materialList = [mat]
    out = bpy.data.materials.new("Probe")
    out.use_nodes = True
    sockets = {}

    def capture(tree, kind, slot, info):
        node = original["addTextureNode"](tree, kind, slot, info)
        if slot in (ATOC, ACOT, SCOT):
            sockets.update(ao=info["aoNodeLayerGroup"].currentOutSocket,
                           cavity=info["cavityNodeLayerGroup"].currentOutSocket,
                           transmission=info["translucentSocket"])
        return node

    main.addTextureNode = capture
    assert main.importMDF(doc, {"Surface": out}, False, False, False, True, chunkPath="", gameName=game) is not False
    for node in out.node_tree.nodes:
        if node.type == "TEX_IMAGE":
            node.interpolation = "Closest"
            node.image.pixels.foreach_set(PIXELS)
            node.image.update()
    sockets["bsdf"] = next(n for n in out.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    return out, sockets


def adjust(material, name, value):
    assert name in ui.editablePropsSet, name
    graph = material.node_tree
    size = len(graph.nodes)
    assert name in graph.nodes, name
    edit = SimpleNamespace(id_data=SimpleNamespace(re_mdf_material=SimpleNamespace(linkedMaterial=material)),
                           prop_name=name, data_type="FLOAT", float_value=value)
    ui.update_materialNodes(edit, None)
    assert len(graph.nodes) == size


def probe(material, sources, expected):
    tree = material.node_tree
    pack = tree.nodes.new("ShaderNodeCombineColor")
    for i, socket in enumerate(sources):
        assert socket is not None, (i, expected)
        tree.links.new(socket, pack.inputs[i])
    emit = tree.nodes.new("ShaderNodeEmission")
    tree.links.new(pack.outputs[0], emit.inputs["Color"])
    surface = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL").inputs["Surface"]
    output = surface.links[0].from_socket
    tree.links.new(emit.outputs[0], surface)
    plane.data.materials.clear()
    plane.data.materials.append(material)
    bpy.ops.render.render(write_still=True)
    result = bpy.data.images.load(scene.render.filepath, check_existing=False)
    result.colorspace_settings.name = "Non-Color"
    actual = result.pixels[544:544+len(expected)]
    bpy.data.images.remove(result)
    tree.links.new(output, surface)
    tree.nodes.remove(emit)
    tree.nodes.remove(pack)
    assert max(abs(a-b) for a, b in zip(actual, expected)) < 1e-4, (actual, expected)


def surface_pixel(material):
    plane.data.materials.clear()
    plane.data.materials.append(material)
    scene.render.film_transparent = True
    try:
        bpy.ops.render.render(write_still=True)
        result = bpy.data.images.load(scene.render.filepath, check_existing=False)
        pixel = tuple(result.pixels[544:548])
        bpy.data.images.remove(result)
        return pixel
    finally:
        scene.render.film_transparent = False


def run():
    base, b = fixture("RE9", BASE, [ACOT, NRMR], {**props, "AlphaTestRef": .5})
    assert b["cavity"] is not None, "ACOT lost its green channel when AO UV was present"
    assert b["transmission"].name == "Alpha"
    outputs = [b["ao"], b["cavity"], b["transmission"]]
    probe(base, outputs, [.25, .25, .875])
    adjust(base, AO, .5)
    adjust(base, CAV, 1)
    probe(base, outputs, [.5, .75, .875])
    adjust(base, "Use_TertiaryUV", 1)
    probe(base, outputs, [.1875, .5, .875])
    adjust(base, "Occlusion_Intensity", 0)
    adjust(base, "Cavity", .5)
    probe(base, outputs, [1, .25, .875])
    adjust(base, "Cavity_Intensity", 0)
    probe(base, outputs, [1, 1, .875])
    alpha = b["bsdf"].inputs["Alpha"].links[0].from_socket
    probe(base, [alpha], [0])
    adjust(base, IGNORE, .5)
    probe(base, [alpha], [1])
    adjust(base, "Cavity_Intensity", 1.)
    adjust(base, "Occlusion_Intensity", 1.)
    adjust(base, "Cavity", 1.)
    adjust(base, CAV, .5)
    adjust(base, AO, -.5)
    probe(base, outputs, [.25, .25, .875])
    adjust(base, IGNORE, 0.)
    adjust(base, "AlphaTestRef", .125)
    probe(base, [alpha], [0])
    adjust(base, "AlphaTestRef", .124)
    probe(base, [alpha], [1])
    adjust(base, "AlphaTestRef", .5)
    print("PASS ACOT UV, cavity, occlusion and cutout")
    normal = base.node_tree.nodes["RE9 Normal Attenuation"].outputs["Color"]
    split = base.node_tree.nodes.new("ShaderNodeSeparateColor")
    base.node_tree.links.new(normal, split.inputs["Color"])
    for w in (0., .5, 1.):
        adjust(base, "NormalMapWeaken", w)
        target = [(1-w)*(a+1/510)+w*b for a,b in zip(PIXELS[:3],(.5,.5,1.))]
        probe(base, list(split.outputs)[:3], target)
    print("PASS RE9 normal attenuation")
    strength = base.node_tree.nodes["RE Transmission"].outputs[0]
    for t in (0., .5, 1.):
        adjust(base, "Translucency", t)
        probe(base, [strength], [.875*t])
    assert base.node_tree.nodes["RE Backlighting"].outputs[0].is_linked
    for ignored, visible in ((0., 0.), (1., 1.)):
        adjust(base, IGNORE, ignored)
        assert abs(surface_pixel(base)[3] - visible) < 1e-4, ignored
    print("PASS transmission uses alpha independently of cutout")
    scene.world = None
    bsdf = b["bsdf"]
    bsdf.inputs["Emission Color"].default_value = (1., .5, .25, 1.)
    bsdf.inputs["Emission Strength"].default_value = 1.
    for value in (0., 1.):
        adjust(base, "Translucency", value)
        lit = surface_pixel(base)
        assert abs(lit[0] - 1.) < 1e-4, (value, lit)
    bsdf.inputs["Emission Strength"].default_value = 0.
    bpy.ops.object.light_add(type="POINT", location=(0., 0., 3.))
    light = bpy.context.object
    light.data.energy = 100.
    light.data.shadow_soft_size = 0.
    adjust(base, "Translucency", 0.)
    scene.cycles.samples = 32
    dark = surface_pixel(base)
    adjust(base, "Translucency", 1.)
    backlit = surface_pixel(base)
    assert max(backlit[:3]) > max(dark[:3]) + .01, (dark, backlit)
    adjust(base, IGNORE, 0.)
    assert max(surface_pixel(base)) < 1e-4
    light.hide_render = True
    scene.cycles.samples = 1
    print("PASS backlight illuminates covered faces and preserves emission")
    skin, s = fixture("RE9", SKIN, [SCOT], {**props, "SSS_BlendRate": 1.})
    mask = s["bsdf"].inputs["Subsurface Weight"].links[0].from_socket
    assert not s["bsdf"].inputs["Alpha"].is_linked
    for weight, expected in [(0., .125), (.5, .5625), (1., 1.)]:
        adjust(skin, IGNORE, weight)
        probe(skin, [mask], [expected])
    adjust(skin, "SSS_BlendRate", 0.)
    probe(skin, [mask], [0.])
    print("PASS skin scattering and independent alpha")
    hair, h = fixture("RE9", "@MaterialShader/Master/Ch_Hair_Record_Wet_Burnt.mmtr", [ACOT], {
        **props, "Alpha": .5, "AlphaTestRef": .125, "Alpha_Min": 0., "Alpha_Max": 1.,
        "Alpha_Min_Far": .125, "Alpha_Max_Far": .375, "Enable_AlphaFade": 0.,
        "Alpha_FadeRange": [0., 1., 0., 0.], "Alpha_FresnelParams": [1., 1., 0., 1.],
    })
    visible = h["bsdf"].inputs["Alpha"].links[0].from_socket
    shadow = hair.node_tree.nodes["RE9 Hair Shadow"].outputs[0]
    probe(hair, [visible, shadow], [.0625, 0.])
    adjust(hair, "AlphaTestRef", .01)
    probe(hair, [visible, shadow], [.0625, 1.])
    adjust(hair, "Alpha_Max", .25)
    probe(hair, [visible, shadow], [.25, 1.])
    adjust(hair, "Enable_AlphaFade", 1.)
    probe(hair, [visible, shadow], [0., 1.])
    adjust(hair, "Enable_AlphaFade", 0.)
    adjust(hair, "Alpha_Min", .5)
    probe(hair, [visible, shadow], [.5, 1.])
    adjust(hair, "Alpha_Min", .25)
    probe(hair, [visible, shadow], [0., 1.])
    adjust(hair, "Alpha_Min", 0.)
    assert ui.updatePropertyNode(hair.node_tree, "Alpha_FresnelParams", [.5, .5, 0., 1.])
    probe(hair, [visible, shadow], [.125, 1.])
    print("PASS hair camera coverage, near and far ranges, separate shadow threshold")
    char, c = fixture("RE4", CHAR, [ATOC], {AO: 0., "Cavity": 1.})
    for weight, expected in [(-.1, .25), (0., .25), (.001, .75), (.5, .75), (1., .75)]:
        adjust(char, AO, weight)
        probe(char, [c["ao"], c["cavity"], c["transmission"]], [expected, .875, .25])
    atos = "AlphaTranslucentOcclusionSSSMap"
    for slots in (["OcclusionMap"], ["OcclusionMap", atos], [atos, "OcclusionMap"]):
        env, _ = fixture("RE4", ENV, slots, {AO: 0., "Translucency": 1.})
        if atos in slots:
            probe(env, [env.node_tree.nodes["RE Transmission"].outputs[0]], [.25])
        occlusion = next(n for n in env.node_tree.nodes if n.type == "AMBIENT_OCCLUSION")
        env_ao = occlusion.inputs["Color"].links[0].from_socket
        assert env_ao.node.name == "RE4 Occlusion", (slots, env_ao.node.name)
        for weight, expected in [(0., .125*.875), (.5, .875*.375), (1., .625*.5)]:
            adjust(env, AO, weight)
            probe(env, [env_ao], [expected])
    print("PASS RE4 sample switch and coordinate blend")
    other, legacy = fixture("RE4", "custom/Character_Default_Emissive.mmtr", [ATOC], {AO: .5})
    probe(other, [legacy["ao"]], [.5])
    other, s = fixture("RE9", "other/Ch_Skin_Detail_Record_Wet_Burnt.mmtr", [SCOT], props)
    assert not s["bsdf"].inputs["Subsurface Weight"].is_linked
    print("PASS unrelated masters")
    from_types = importlib.import_module(repo.name + ".modules.mdf.re_mdf_shading_types")
    forward = from_types.shadingTypeValue("RE9", "Forward")
    glass = "MaterialShader/Master/Glass_RoughTransparent.mmtr"
    depth = "MaterialShader/Dimcirui/RE9_lilToon_TransparentDepth.mmtr"
    for path, values, result in ((glass, {"Alpha": .4}, .05),
                                 (depth, {"BaseColor": [1.,1.,1.,.25]}, .03125)):
        current, sockets = fixture("RE9", path, [ACOT], values, shader=forward, rough=True)
        assert current.surface_render_method == "BLENDED"
        alpha = sockets["bsdf"].inputs["Alpha"].links[0].from_socket
        probe(current, [alpha], [result])
        if path == depth:
            assert not current.use_transparency_overlap
            live = importlib.import_module(repo.name + ".modules.mdf.re_mdf_live_preview")
            for a in (0., .25, .75, 1.5, -.25):
                assert live.updatePropertyNode(current.node_tree, "BaseColor", [1., 1., 1., a])
                probe(current, [alpha], [.125*min(1., max(0., a))])
        else:
            adjust(current, "Alpha", .8)
            probe(current, [alpha], [.1])
    for path, shader, rough, values in ((glass, forward, False, {"Alpha": .4}),
                                        (glass, 0, True, {"Alpha": .4}),
                                        ("Other/Glass_RoughTransparent.mmtr", forward, True, {"Alpha": .4}),
                                        (depth, forward, True, {"Alpha": .4}),
                                        ("MaterialShader/Dimcirui/RE9_lilToon_Record.mmtr", forward, True,
                                         {"BaseColor": [1.,1.,1.,.25]})):
        other, _ = fixture("RE9", path, [ACOT], values, shader=shader, rough=rough)
        assert other.surface_render_method != "BLENDED", path
    print("PASS glass, transparent depth and opaque controls")


try:
    main.Texconv = lambda: None
    main.unload_texconv = lambda: None
    main.getTexPath = lambda base, *args: base
    main.loadTex = load_image
    main.showErrorMessageBox = lambda message: (_ for _ in ()).throw(AssertionError(message))
    with TemporaryDirectory() as folder:
        scene.render.filepath = str(Path(folder) / "pixel.exr")
        run()
finally:
    for key, value in original.items():
        setattr(main, key, value)
print("ALL PASSED")
