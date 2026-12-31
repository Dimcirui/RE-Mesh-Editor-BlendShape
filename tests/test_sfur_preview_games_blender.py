"""Shell fur preview of RE4, RE9 and Onimusha WotS, and SFur version 4/5 files.
blender --background --factory-startup --python-exit-code 1 --python FILE
Synthetic textures and materials only. Shader outputs are baked with Cycles and
compared with the formulas computed in NumPy.
"""
import importlib
import os
from pathlib import Path
import struct
import sys
import tempfile
import time

import addon_utils
import bpy
import numpy as np

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root.parent))
addon_utils.enable(root.name, default_set=True)
load = lambda n:importlib.import_module(root.name+'.modules.'+n)
main, mdf, sfur, preview = load('mdf.blender_re_mesh_mdf'), load('mdf.file_re_mdf'), load('sfur.file_re_sfur'), load('sfur.blender_sfur_preview')
fur = load('mdf.blender_mhwilds_fur')
failed = []


def check(name, ok, detail=''):
    print(('PASS ' if ok else 'FAIL ')+name, detail, flush=True)
    if not ok:failed.append(name)


#--- file layouts -----------------------------------------------------------
def build_file(version, block):
    name, groom = 'Fur_Mat\0'.encode('utf-16le'), 'a/groom.tex\0'.encode('utf-16le')
    start = 32+len(block)+16
    return struct.pack('<4sIIIQQ', b'SFUR', version, 1, 0, 24, 32)+block+struct.pack('<QQ', start, start+len(name))+name+groom


values = (.0105, .77, .1, .15, .25, .5, .75, 1.5, 1., .3)
v4 = build_file(4, struct.pack('<IiIi10fI4x', 15, 2, 1, 1, *values, 1))
v5 = build_file(5, struct.pack('<Iii10f4B', 20, 2, 1, *values, 1, 0, 1, 1))
folder = Path(tempfile.mkdtemp())
blender_sfur = load('sfur.blender_re_sfur')
for version, data in ((4, v4), (5, v5)):
    path = folder/f'fur.sfur.{version}'
    path.write_bytes(data)
    blender_sfur.importSFurFile(str(path))
    collection = bpy.context.scene.re_mdf_toolpanel.sFurCollection
    entry = next(o for o in collection.all_objects if o.get('~TYPE') == 'RE_SFUR_ENTRY').re_sfur_data
    check(f'version {version} fields', entry.shellCount == (15 if version == 4 else 20) and entry.shellThinType == '2' and entry.groomingTexCoordType == '1'
          and abs(entry.shellHeight-.0105) < 1e-6 and abs(entry.directWindForceScale-.3) < 1e-6 and entry.shellBottomSave and entry.isDisabled)
    out = folder/f'out.sfur.{version}'
    blender_sfur.exportSFurFile(str(out), collection.name)
    check(f'version {version} round trip is byte identical', out.read_bytes() == data)
    entry.groomingTexturePath = ''
    blender_sfur.exportSFurFile(str(out), collection.name)
    check(f'version {version} empty grooming path is written as 0', struct.unpack_from('<Q', out.read_bytes(), 32+len(data[32:-(8*2+12*2)])-8)[0] == 0)
    check(f'version {version} empty grooming path reads back', sfur.readSFur(str(out)).furEntryList[0].groomingTexturePath == '')

#--- materials --------------------------------------------------------------
SIZE = 32
rng = np.random.default_rng(3)
images = {}


def image(name, pixels):
    img = bpy.data.images.new(name, pixels.shape[1], pixels.shape[0], alpha=True, float_buffer=True)
    img.colorspace_settings.name = 'Non-Color';img.alpha_mode = 'CHANNEL_PACKED'
    img.pixels.foreach_set(pixels.astype(np.float32).ravel());img.update();img.pack()
    images[name] = pixels
    return img


flat = lambda *c:np.tile(np.array(c, dtype=np.float32), (4, 4, 1))
source = {'pattern':image('pattern', rng.random((SIZE, SIZE, 4))), 'flow':image('flow', flat(.5, .5, .6, 1)), 'base':image('base', flat(.8, .5, .25, 0)),
          'normal':image('normal', flat(.6, .45, .95, .7)), 'nrro':image('nrro', flat(.7, .5, 1, .5)), 'white':image('white', flat(1, 1, 1, 1)),
          'cavity':image('cavity', flat(.9, .6, 1, 1)), 'depth':image('depth', flat(.5, .7, .9, 1)), 'distort':image('distort', flat(.9, .2, .5, 1))}
names = ('Texconv', 'unload_texconv', 'getTexPath', 'loadTex', 'getChunkPathList', 'showErrorMessageBox')
main.Texconv = main.unload_texconv = lambda *a:None
main.getTexPath = lambda base, *a, **k:base if base in source else None
main.loadTex = lambda path, *a, **k:[source[path]]
main.getChunkPathList = lambda *a:[]
main.showErrorMessageBox = lambda *a:None


def make_material(game, version, textures, props):
    material = mdf.Material();material.materialName = 'Fur_'+game;material.mmtrPath = 'a/fur.mmtr';material.shaderType = 24
    for name, value in props.items():
        p = mdf.Property();p.propName = name;p.propValue = [float(v) for v in (value if isinstance(value, tuple) else (value,))];p.paramCount = len(p.propValue)
        material.propertyList.append(p)
    for slot, path in textures.items():
        t = mdf.TextureBinding();t.textureType = slot;t.texturePath = path;material.textureList.append(t)
    file = mdf.MDFFile();file.fileVersion = version;file.materialList = [material]
    blender = bpy.data.materials.get(material.materialName) or bpy.data.materials.new(material.materialName)
    blender.use_nodes = True
    main.importMDF(file, {material.materialName:blender}, False, False, False, False, chunkPath='', gameName=game)
    return blender


def bake(material, socket, height):
    """Value of a node output over the UV square at one shell height, bottom row first."""
    tree = material.node_tree
    for o in list(bpy.data.objects):
        if o.name.startswith('Bake'):bpy.data.objects.remove(o)
    n = SIZE*2
    mesh = bpy.data.meshes.new('Bake')
    mesh.from_pydata([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [], [(0, 1, 2, 3)])
    for name in ('UVMap0', 'UVMap1'):mesh.uv_layers.new(name=name).data.foreach_set('uv', [0, 0, 1, 0, 1, 1, 0, 1])
    for name, v in ((fur.HEIGHT_ATTRIBUTE, height), (fur.SHELL_ATTRIBUTE, 1.)):mesh.attributes.new(name, 'FLOAT', 'POINT').data.foreach_set('value', [v]*4)
    obj = bpy.data.objects.new('Bake', mesh);bpy.context.scene.collection.objects.link(obj);mesh.materials.append(material)
    target = bpy.data.images.new('BakeTarget', n, n, float_buffer=True, alpha=True);target.colorspace_settings.name = 'Non-Color'
    node = tree.nodes.new('ShaderNodeTexImage');node.image = target;tree.nodes.active = node
    emission = tree.nodes.new('ShaderNodeEmission');tree.links.new(socket, emission.inputs['Color'])
    output = next(x for x in tree.nodes if x.type == 'OUTPUT_MATERIAL');old = output.inputs['Surface'].links[0].from_socket
    tree.links.new(emission.outputs[0], output.inputs['Surface'])
    bpy.ops.object.select_all(action='DESELECT');obj.select_set(True);bpy.context.view_layer.objects.active = obj
    scene = bpy.context.scene;scene.render.engine = 'CYCLES';scene.cycles.samples = 1;scene.cycles.use_denoising = False
    bpy.ops.object.bake(type='EMIT', margin=0)
    result = np.empty(n*n*4, dtype=np.float32);target.pixels.foreach_get(result)
    tree.links.new(old, output.inputs['Surface']);tree.nodes.remove(emission);tree.nodes.remove(node);bpy.data.images.remove(target)
    return result.reshape(n, n, 4)[..., :3]


def grid():
    n = SIZE*2;c = (np.arange(n)+.5)/n
    return np.stack(np.meshgrid(c, c), -1).reshape(-1, 2)


def sample(name, uv):return load('sfur.sfur_preview_math').bilinear_repeat(images[name], uv)


def compare(name, got, want, tolerance=.02):
    error = np.abs(got.reshape(-1, 3)-want)
    #Bake samples are not exactly at texel centres; ignore isolated edge pixels.
    share = float((error.max(axis=1) > tolerance).mean())
    check(name, share < .03, f'mismatch {share:.4f}, max {error.max():.4f}')


STRAND = {'BaseColor':(1, .9, .8, 1), 'FurDetailMap_Tiling_Offset':(2, 1, .25, .125), 'Fur_DepthColor':(.3, .2, .1, 1), 'Fur_HeightCurve':1.7,
          'Fur_DepthColor_Curve':.8, 'Fur_NormalBlend':.4, 'AlphaTestRef':.5}
strand_tex = {'BaseDielectricMap':'base', 'NormalRoughnessMap':'normal', 'FurDetailMap':'pattern'}
RE9 = {**STRAND, 'FurDetailUVDistortion_Tiling_Intensity':(1, 1, 60, 40), 'Fur_DepthColorMap_Enable':1, 'Fur_DepthCOlorMap_UseSecondaryUV':0, 'Fur_ApplyToBottom':1, 'Ignore_AlphaMap':0}
for game, version, tex, props in (('RE4', 32, {**strand_tex, 'AlphaTranslucentOcclusionCavityMap':'cavity'}, STRAND),
                                  ('RE9', 51, {**strand_tex, 'AlphaCavityOcclusionTranslucentMap':'cavity', 'FurDetailUVDistortionMap':'distort', 'Fur_DepthColorMap':'depth'}, RE9)):
    mat = make_material(game, version, tex, props)
    node = mat.node_tree.nodes.get(fur.STRAND_SURFACE)
    check(game+' strand surface is built', node is not None)
    if node is None:continue
    uv = grid();u, v = uv[:, 0].copy(), 1-uv[:, 1]
    if game == 'RE9':u += .060*(.9*2-254/255);v += .040*(.2*2-254/255)
    a = sample('pattern', np.stack((u*2+.25, 1-(v*1+.125)), 1))
    depth = np.array([.3, .2, .1])*(np.array([.5, .7, .9]) if game == 'RE9' else 1)
    for t in (0., .3, .72):
        rest = np.maximum(1-a[:, 3], 1e-6)**1.7
        cut = max(t, .005) if game == 'RE9' else t
        alpha = np.minimum(.9, np.where(1-rest < cut, 0, 1))
        compare(f'{game} strand test at height {t}', bake(mat, node.outputs['Alpha'], t), np.repeat(alpha[:, None], 3, 1))
        tip = (1-rest**(.8*(1+t)))[:, None]
        color = node.inputs['Color'].links[0].from_socket
        base = bake(mat, color, t).reshape(-1, 3)
        compare(f'{game} strand color at height {t}', bake(mat, node.outputs['Color'], t), base*(depth+(1-depth)*tip))
    n = np.array([.6, .45, .95])*2-1
    bent = np.stack((n[0]+a[:, 0]*2-1, n[1]+a[:, 1]*2-1, np.full(len(a), n[2])), 1);bent /= np.linalg.norm(bent, axis=1, keepdims=True)
    compare(game+' strand normal', bake(mat, node.outputs['Normal Color'], .3), (n+(bent-n)*.4)*.5+.5, .03)
    check(game+' AlphaTestRef drives the final cut', any(l.from_node.name == 'AlphaTestRef' for x in mat.node_tree.nodes if x.type == 'MATH' and x.operation == 'GREATER_THAN' for l in x.inputs[1].links))

ONI = {'BaseColor':(1, 1, 1, 1), 'Fur_Stand':1, 'Fur_Push':.04, 'Use_Fur_MaskInfluence':1, 'Fur_MaskInfluence':.8, 'IsAlphaTest':1, 'AlphaTestThreshold':.1, 'UseTempDither':0,
       'FurNormalBlendRate':.1, 'FurNoiseBlendRate':.4, 'FurDensity':2, 'FurAlphaContrast':.5, 'FurAlphaFade':.2}
oni_tex = {'BaseDielectricMap':'base', 'NormalRoughnessOcclusionMap':'nrro', 'FurFlowMap':'flow', 'FurNoiseMap':'pattern'}
for influence in (0, 1):
    mat = make_material('ONIWOTS', 51, oni_tex, {**ONI, 'Use_Fur_MaskInfluence':influence})
    node = mat.node_tree.nodes.get(fur.NOISE_SURFACE)
    check('Onimusha noise surface is built', node is not None)
    test = mat.node_tree.nodes['Onimusha SFUR Alpha']
    uv = grid();b = sample('pattern', np.stack((uv[:, 0]*2, 1-(1-uv[:, 1])*2), 1))[:, 2]
    for h in (.3, .72):
        shape = np.clip((h**3-h)*4*.2+h, 0, 1);r = min(.6/.8, 1);s = r*r*(3-2*r)-h
        scale = (1-s)*.6+s if influence else 1
        mask = np.clip((b*2*(1-shape)*scale-.5)/.5+.5, 0, 1)
        compare(f'Onimusha strand test at height {h}, mask influence {influence}', bake(mat, test.outputs['Alpha'], h), np.repeat((mask > .1).astype(float)[:, None], 3, 1))

mat = make_material('RE4', 32, {**strand_tex, 'FurDetailMap':'not_there'}, STRAND)
check('missing strand map is reported', mat.get(preview.FUR_NOISE_MISSING) == 'not_there' and fur.fur_surface_node(mat.node_tree) is None)
mat = make_material('RE4', 32, {'BaseDielectricMap':'base', 'NormalRoughnessMap':'normal'}, {'BaseColor':(1, 1, 1, 1)})
check('ordinary RE4 materials are unchanged', fur.fur_surface_node(mat.node_tree) is None)

#--- geometry ---------------------------------------------------------------
panel = bpy.context.scene.re_mdf_toolpanel
for game, version, tex, props in (('RE4', 32, strand_tex, STRAND), ('RE9', 51, strand_tex, STRAND), ('ONIWOTS', 51, oni_tex, {**ONI, 'Fur_Push':0})):
    panel.activeGame = game
    mat = make_material(game, version, tex, props)
    mesh = bpy.data.meshes.new('Skin');mesh.from_pydata([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [], [(0, 1, 2, 3)])
    mesh.uv_layers.new(name='UVMap0').data.foreach_set('uv', [0, 0, 1, 0, 1, 1, 0, 1]);mesh.materials.append(mat)
    obj = bpy.data.objects.new('Skin_'+game, mesh);meshes = bpy.data.collections.new(game+'.mesh');bpy.context.scene.collection.children.link(meshes);meshes.objects.link(obj)
    panel.meshCollection = meshes
    collection = blender_sfur.createSFurCollection(game+'.sfur')
    entry = blender_sfur.createCurveEmpty('Shell Fur 00 (x)', [('~TYPE', 'RE_SFUR_ENTRY')], None, collection).re_sfur_data
    entry.materialName = mat.name;entry.groomingTexturePath = '';entry.shellCount = 10;entry.shellHeight = .5
    check(game+' preview is built', preview.apply_preview(bpy.context) == 1)
    shell = next(o for o in preview.previews() if o.get('re_sfur_mesh_collection') == meshes)
    z = sorted({round(p.co.z, 4) for p in shell.data.vertices})
    check(game+' upright shells without a grooming texture', np.allclose(z, [.045*(k+1) for k in range(10)], atol=1e-4), z)
#Faces without fur length would lie on the base mesh and turn it black in EEVEE, so they shrink to a point.
full = lambda:sum(p.area > 1e-9 for p in shell.data.polygons)
grid_mesh = bpy.data.meshes.new('Two');grid_mesh.from_pydata([(x, y, 0) for y in (0, 1) for x in (0, 1, 2)], [], [(0, 1, 4, 3), (1, 2, 5, 4)])
grid_mesh.uv_layers.new(name='UVMap0').data.foreach_set('uv', [.1, .1, .4, .1, .4, .9, .1, .9, .6, .1, .9, .1, .9, .9, .6, .9]);grid_mesh.materials.append(mat);obj.data = grid_mesh
image = bpy.data.images.new('half', 16, 16);image.pixels[:] = [v for _ in range(16) for x in range(16) for v in (.5, .5, float(x >= 8), 1)]
file = Path(tempfile.mkdtemp())/'half.png'
image.filepath_raw = str(file);image.file_format = 'PNG';image.save()
entry.groomingTexturePath = str(file)
check('preview with bare faces is built', preview.apply_preview(bpy.context) == 1)
shell = next(o for o in preview.previews() if o.get('re_sfur_mesh_collection') == meshes)
check('faces without fur length show no shells', full() == 10 and all(p.center.x > 1 for p in shell.data.polygons if p.area > 1e-9), full())
entry.shellHeight = 0
check('zero height leaves an empty preview', preview.rebuild_preview(shell, bpy.context) and len(shell.data.polygons) == 0)
entry.shellHeight = .5
check('the preview comes back with the height', preview.rebuild_preview(shell, bpy.context) and full() == 10)
#Undo crashes when a rebuild from the timer removes data that earlier steps still refer to.
before = shell.data, tuple(shell.data.materials), set(bpy.data.materials), set(bpy.data.meshes)
entry.shellCount = 6
preview.rebuild_preview(shell, bpy.context)
check('a rebuild keeps the mesh and materials', full() == 6 and before == (shell.data, tuple(shell.data.materials), set(bpy.data.materials), set(bpy.data.meshes)))
#Moving shells with the comb gives the same result as a full rebuild.
groom = load('sfur.blender_sfur_groom')
vectors = np.tile((.3, .5, 0.), (len(obj.data.vertices), 1))
preview.comb_shells(obj, vectors, None, np.ones(len(vectors), dtype=bool))
live = [p.co[:] for p in shell.data.vertices]
groom.write_groom(obj.data, vectors)
preview.rebuild_preview(shell, bpy.context)
check('combed shells equal a rebuild from the stored direction', np.allclose(live, [p.co[:] for p in shell.data.vertices], atol=1e-6) and max(p[0] for p in live) > 2.01)
#The length brush: fur grows on the bare face, and disappears from the other one.
lengths = np.array([float(v.co.x < 1.5) for v in obj.data.vertices])
def equal_rebuild(name, extra):
    preview.comb_shells(obj, vectors, lengths, np.ones(len(vectors), dtype=bool))
    live = [p.co[:] for p in shell.data.vertices]
    groom.write_lengths(obj.data, lengths);bpy.context.view_layer.update()
    preview.rebuild_preview(shell, bpy.context)
    check(name, np.allclose(live, [p.co[:] for p in shell.data.vertices], atol=1e-6) and extra(), full())
equal_rebuild('painted length grows fur on a bare face', lambda:full() == 12)
lengths[[v.index for v in obj.data.vertices if v.co.x > .5]] = 0
equal_rebuild('painted length 0 removes the shells of a face', lambda:full() == 6 and all(p.center.x < 1 for p in shell.data.polygons if p.area > 1e-9))
top = max(p.co.z for p in shell.data.vertices)
lengths[:] = .5
equal_rebuild('fur grows back at half length', lambda:full() == 12 and np.isclose(max(p.co.z for p in shell.data.vertices), top/2, atol=1e-4))
obj.data.attributes.remove(obj.data.attributes[groom.LENGTH_ATTRIBUTE]);preview.rebuild_preview(shell, bpy.context)
#Automatic updates: slider changes are collected, and the pause grows with the rebuild cost.
key = shell.as_pointer();preview.flush_updates(True)
before = len(shell.data.polygons);entry.shellCount = 4
check('a changed value queues an update', key in preview._pending and len(shell.data.polygons) == before)
preview.flush_updates(True)
check('the queued update is applied', not preview._pending and full() == 4)
deadlines = []
for cost in (.02, .5, 9):
    preview._build_seconds[key] = cost;preview._pending.clear();entry.shellHeight = .4;first = preview._pending[key][0]
    time.sleep(.02);entry.shellHeight = .5;deadlines.append(preview._pending[key][0]-first)
check('quick previews update during a drag, slow ones after it', deadlines[0] == 0 and min(deadlines[1:]) > .01, deadlines)
check('update delay is limited', preview.update_delay(key) == preview.MAX_DELAY)
entry.isDisabled = True;preview.flush_updates(True)
check('a disabled entry shows no shells', len(shell.data.polygons) == 0)
entry.isDisabled = False;preview.flush_updates(True)
check('an enabled entry shows them again', full() == 4)
file.unlink();file.parent.rmdir()
#--- mod directory -------------------------------------------------------------
resolve = load('gen_functions').resolveNativesRoot
with tempfile.TemporaryDirectory() as folder:
    stm = Path(folder)/'mod'/'natives'/'STM';stm.mkdir(parents=True);plain = Path(folder)/'plain';plain.mkdir()
    check('mod folder, natives and platform folder resolve to the platform folder', all(Path(resolve(str(d))) == stm for d in (stm.parents[1], stm.parent, stm)))
    check('a folder without natives is kept', resolve(str(plain)) == str(plain) and resolve(str(plain/'none')) == str(plain/'none'))
    asked = [];original = importlib.import_module(root.name+'.modules.mdf.re_mdf_operators').importMDF
    ops = load('mdf.re_mdf_operators')
    panel.mdfCollection = load('mdf.blender_re_mdf').createMDFCollection('x.mdf2');panel.modDirectory = str(stm.parents[1])+os.sep
    ops.importMDF = lambda *a, **k:asked.append(k['chunkPath'])
    try:bpy.ops.re_mdf.apply_mdf()
    finally:ops.importMDF = original
    check('Apply Active MDF accepts a mod folder', [Path(a) for a in asked] == [stm], asked)

panel.activeGame = 'SF6'
try:preview.apply_preview(bpy.context);check('unsupported game is refused', False)
except ValueError:check('unsupported game is refused', True)
print('ALL PASSED' if not failed else 'FAILED: '+', '.join(failed))
assert not failed
