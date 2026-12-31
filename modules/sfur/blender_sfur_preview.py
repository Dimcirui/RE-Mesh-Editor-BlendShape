"""Reversible static shell preview, generated beside (never inside) export collections."""
import contextlib
import hashlib
import json
import math
import os
import time
from pathlib import Path
import bpy
from ..i18n import T, op, prop, prop_search
import numpy as np
from bpy.app.handlers import persistent
from ..mdf.blender_mhwilds_fur import fur_surface_node
from .sfur_preview_math import bilinear_repeat, generate_shells, groom_from_vectors, normalize

TYPE = 'RE_SFUR_PREVIEW'
CANVAS = 'RE_SFUR_CANVAS'
HELPERS = (TYPE, CANVAS)
#Shell geometry is the same in all four, see each game's systems/shader/shellFur/shellFur.sdf.
GAMES = {'MHWILDS':'Monster Hunter Wilds','ONIWOTS':'Onimusha: Way of the Sword','RE4':'Resident Evil 4','RE9':'Resident Evil 9'}
MAX_CORNERS = 2_000_000
MIN_OFFSET = 1e-6 #metres
LAYER_GAP = 5e-5 #metres
INSET = 're_sfur_inset' #how far the mesh lies below the surface it was copied from
MIN_DELAY, MAX_DELAY, LIVE_COST = .15, .8, .1 #seconds
_busy = False
_pending = {}
_image_pixels = {}
_shell_data = {} #by session_uid of the preview mesh
_build_seconds = {} #last rebuild time, by object


def configure_cycles(scene, count):
    cycles=getattr(scene,'cycles',None)
    if cycles is None:return
    required=min(1024,2*count+8)
    current=cycles.transparent_max_bounces
    owned=scene.get('re_sfur_cycles_auto')
    #Respect a manual edit made after the preview configured this value.
    if owned is not None and current != owned:return
    if current < required:
        if owned is None:scene['re_sfur_cycles_before']=current
        cycles.transparent_max_bounces=required
        scene['re_sfur_cycles_auto']=cycles.transparent_max_bounces


def restore_cycles():
    for scene in bpy.data.scenes:
        if 're_sfur_cycles_auto' not in scene:continue
        if any(o.get('~TYPE') == TYPE for o in scene.objects):continue
        if scene.cycles.transparent_max_bounces == scene['re_sfur_cycles_auto']:
            scene.cycles.transparent_max_bounces=scene['re_sfur_cycles_before']
        del scene['re_sfur_cycles_auto'];del scene['re_sfur_cycles_before']


def previews():
    return [o for o in bpy.data.objects if o.get('~TYPE') == TYPE]


def scalar(material, name, default=0.):
    node = material.node_tree.nodes.get(name) if material.node_tree else None
    return float(node.outputs['Value'].default_value) if node and 'Value' in node.outputs else default


def cleanup_materials():
    for material in list(bpy.data.materials):
        if material.get('re_sfur_material_source') and material.users == 0:bpy.data.materials.remove(material)


def preview_material(material, entry):
    clone=material.copy();clone.name=material.name+' SFUR Preview'
    clone['re_sfur_material_source']=material
    if entry.re_sfur_data.isForceTwoSide:clone.use_backface_culling=False
    if entry.re_sfur_data.isForceAlphaTest:
        #Only the preview copy gets a forced hard test; original MDF/graph is untouched.
        tree=clone.node_tree
        for bsdf in [n for n in tree.nodes if n.bl_idname == 'ShaderNodeBsdfPrincipled']:
            socket=bsdf.inputs['Alpha']
            if not socket.is_linked:continue
            value=socket.links[0].from_socket
            lt=tree.nodes.new('ShaderNodeMath');lt.operation='LESS_THAN'
            tree.links.new(value,lt.inputs[0])
            ref=tree.nodes.get('AlphaTest_Ref')
            if ref and 'Value' in ref.outputs:tree.links.new(ref.outputs['Value'],lt.inputs[1])
            else:lt.inputs[1].default_value=.5
            inv=tree.nodes.new('ShaderNodeMath');inv.operation='SUBTRACT';inv.inputs[0].default_value=1
            tree.links.new(lt.outputs[0],inv.inputs[1]);tree.links.new(inv.outputs[0],socket)
    return clone


def material_signature(material, entry):
    """Changes when the preview copy of a material has to be made again."""
    tree=material.node_tree
    nodes=[(n.name,n.bl_idname,getattr(getattr(n,'image',None),'name_full','')) for n in tree.nodes]
    links=[(l.from_node.name,l.from_socket.identifier,l.to_node.name,l.to_socket.identifier) for l in tree.links]
    data=entry.re_sfur_data
    return hashlib.sha1(repr((material.name_full,data.isForceTwoSide,data.isForceAlphaTest,sorted(nodes),sorted(links))).encode()).hexdigest()


def reuse_material(old, material, entry):
    """Keep the current preview copy while only values changed, see rebuild_preview."""
    signature=material_signature(material,entry)
    if old is not None and old.get('re_sfur_material_source') == material and old.get('re_sfur_material_signature') == signature:
        for node in material.node_tree.nodes:
            twin=old.node_tree.nodes.get(node.name)
            if twin is None:continue
            for a,b in [*zip(node.inputs,twin.inputs),*zip(node.outputs,twin.outputs)]:
                if a.is_linked and not a.is_output or not hasattr(a,'default_value'):continue
                value,current=a.default_value,b.default_value
                if hasattr(value,'__len__') and not isinstance(value,str):value,current=tuple(value),tuple(current)
                if value != current:b.default_value=value
        return old
    clone=preview_material(material,entry);clone['re_sfur_material_signature']=signature
    return clone


def sync_material_property(material,name,values):
    from ..mdf.re_mdf_live_preview import updatePropertyNode
    for clone in bpy.data.materials:
        if clone.get('re_sfur_material_source') == material and clone.node_tree:
            updatePropertyNode(clone.node_tree,name,values)


FUR_NOISE_MISSING='re_mdf_preview_fur_noise_missing'


def fur_noise_message(material):
    return f'Fur pattern texture not found for {material.name}: {material[FUR_NOISE_MISSING]}. Add the chunk path that contains it, then Apply Active MDF'


def matching_material(material, name):
    if material is None:return False
    if material.name == name:return True
    if material.name.rsplit('.',1)[-1].isdigit() and material.name.rsplit('.',1)[0] == name:return True
    return any(o.get('~TYPE') == 'RE_MDF_MATERIAL' and o.re_mdf_material.materialName == name
               and o.re_mdf_material.linkedMaterial == material for o in bpy.data.objects)


def pixels(image):
    if image is None or image.name.startswith('Missing '):
        raise ValueError('Fur texture has no usable pixels; Apply Active MDF first')
    w,h=image.size
    if w*h == 0:raise ValueError('Empty fur texture: '+image.name)
    if len(image.pixels) != w*h*4:raise ValueError('Fur texture pixels could not be read: '+image.name)
    key=(image.as_pointer(),w,h)
    #Clear this cache on explicit Apply/Refresh and image changes, not on each shell.
    if key not in _image_pixels:
        array=np.empty(w*h*4,dtype=np.float32)
        image.pixels.foreach_get(array)
        _image_pixels[key]=array.reshape(h,w,4)
    return _image_pixels[key]


def data_image(image):
    if image.colorspace_settings.name != 'Non-Color':
        #Never change an image also used by a color texture in another material.
        image=image.copy();image.name+=' SFUR data'
        image.colorspace_settings.name='Non-Color'
    image.alpha_mode='CHANNEL_PACKED'
    return image


def load_groom(entry, material, context):
    """None when the entry has no grooming texture: upright fur at full length."""
    from ..mdf import blender_re_mesh_mdf as mdf
    logical=entry.re_sfur_data.groomingTexturePath.strip().replace('\\','/')
    if not logical:return None
    game=context.scene.re_mdf_toolpanel.activeGame
    #Explicit ordinary image paths are useful for custom assets and avoid TEX conversion.
    full=bpy.path.abspath(logical)
    if os.path.isfile(full) and Path(full).suffix.lower() in ('.png','.dds','.tga','.exr','.tif','.tiff'):
        return data_image(bpy.data.images.load(full,check_existing=True))
    cachekey=game+':'+logical.lower()
    old=next((im for im in bpy.data.images if im.get('re_sfur_groom_path') == cachekey and im.has_data),None)
    if old:return old
    prefs=context.preferences.addons[mdf.ADDON_NAME].preferences
    recipe=json.loads(material.get('re_mdf_live_recipe_v1','{}'))
    roots=[recipe.get('chunk','')]+mdf.getChunkPathList(game)
    mod=bpy.path.abspath(context.scene.re_mdf_toolpanel.modDirectory)
    if mod:roots=[os.path.join(mod,'natives','STM'),mod]+roots
    relative=logical.replace('@','').split('.tex',1)[0]
    if os.path.isabs(relative) or '..' in relative.split('/'):
        raise ValueError('Grooming TEX must be a logical path inside a resource root')
    output=os.path.join(bpy.path.abspath(prefs.textureCachePath),*relative.split('/'))+'.png'
    path=mdf.getTexPath(relative.replace('/',os.sep),roots,mdf.getMDFVersionToGameName(game),game)
    images=None
    if path:
        conv=mdf.Texconv()
        #Native DDS loading avoids a redundant WIC PNG conversion for these data maps.
        try:images=mdf.loadTex(path,output,conv,False,bpy.app.version >= (4,2,0))
        finally:mdf.unload_texconv()
    if not images or not mdf.textureImagesUsable(images):
        images=mdf.getSystemNullTextureImages(logical,'FurFlowMap',output,game)
    if not images or not mdf.textureImagesUsable(images):raise FileNotFoundError('Grooming texture not found: '+logical)
    image=data_image(images[0]);image['re_sfur_groom_path']=cachekey
    return image


def _uv(mesh, index):
    name='UVMap'+str(index)
    layer=mesh.uv_layers.get(name)
    if layer is None and index < len(mesh.uv_layers):layer=mesh.uv_layers[index]
    if layer is None:raise ValueError('Missing '+('secondary' if index else 'primary')+' UV map')
    array=np.empty(len(mesh.loops)*2,dtype=np.float32)
    layer.data.foreach_get('uv',array)
    return layer,array.reshape(-1,2)


def _read(items, name, width=1, dtype=np.float32):
    array=np.empty(len(items)*width,dtype=dtype);items.foreach_get(name,array)
    return array.reshape(-1,width) if width > 1 else array


def build_mesh(source, entry, context, target=None):
    """Read an evaluated snapshot, keep UV seams as distinct corners, return an owned mesh.
    target: existing preview mesh to refill instead of making a new one."""
    settings=entry.re_sfur_data
    count=int(settings.shellCount)
    if count < 0 or count > 256:raise ValueError('Preview supports Shell Count 0..256')
    depsgraph=context.evaluated_depsgraph_get()
    evaluated=source.evaluated_get(depsgraph)
    mesh=evaluated.to_mesh(preserve_all_data_layers=True,depsgraph=depsgraph)
    new=None
    try:
        slot_ids=[i for i,slot in enumerate(source.material_slots) if matching_material(slot.material,settings.materialName)]
        face_slots=_read(mesh.polygons,'material_index',dtype=np.int32)
        face_totals=_read(mesh.polygons,'loop_total',dtype=np.int32)
        face_mask=np.isin(face_slots,slot_ids)
        if not face_mask.any():return None
        loop_ids=np.flatnonzero(np.repeat(face_mask,face_totals))
        face_slots,face_totals=face_slots[face_mask],face_totals[face_mask]
        corner_count=len(loop_ids)
        if corner_count*count > MAX_CORNERS:
            raise ValueError(f'SFUR preview would create {corner_count*count:,} corners (limit {MAX_CORNERS:,}); lower Shell Count')
        materials={int(i):source.material_slots[i].material for i in np.unique(face_slots)}
        for mat in materials.values():
            if fur_surface_node(mat.node_tree) is None:
                if mat.get(FUR_NOISE_MISSING):
                    raise FileNotFoundError(fur_noise_message(mat))
                raise ValueError('No shell fur preview for '+mat.name+': Apply Active MDF first. Materials whose template has no fur strand map are not supported')
        primary,uv0=_uv(mesh,0)
        _,guv=_uv(mesh,int(settings.groomingTexCoordType))
        mesh.calc_tangents(uvmap=primary.name)
        vertex_ids=_read(mesh.loops,'vertex_index',dtype=np.int32)[loop_ids]
        pos=_read(mesh.vertices,'co',3)[vertex_ids].astype(np.float64)
        norm=_read(mesh.corner_normals,'vector',3)[loop_ids].astype(np.float64)
        tangent=_read(mesh.loops,'tangent',3)[loop_ids].astype(np.float64)
        sign=_read(mesh.loops,'bitangent_sign')[loop_ids][:,None].astype(np.float64)
        #The shell shader uses w*cross(N,T), and w in vanilla and exported meshes equals Blender's sign:
        #green above 0.5 leans toward +V as Blender shows it.
        bitangent=normalize(np.cross(norm,tangent))*sign
        positions=[np.empty_like(pos) for _ in range(count)]
        normals=[np.empty_like(norm) for _ in range(count)]
        tangents=[np.empty_like(tangent) for _ in range(count)]
        bitangents=[np.empty_like(bitangent) for _ in range(count)]
        hvalues=[.9*(k+1)/count for k in range(count)]
        from .blender_sfur_bake import shares_flow
        from .blender_sfur_groom import displayed_vectors,read_lengths
        combed,lengths=displayed_vectors(source.data,mesh),read_lengths(mesh)
        follows=shares_flow(settings)
        parts=[]
        for slot,material in materials.items():
            mask=np.repeat(face_slots == slot,face_totals)
            groom_image=load_groom(entry,material,context)
            groom=np.tile((.5,.5,1.,1.),(int(mask.sum()),1)) if groom_image is None else bilinear_repeat(pixels(groom_image),guv[loop_ids[mask]])
            flow_node=material.node_tree.nodes.get('FurFlowMap')
            if material.node_tree.nodes.get('Fur_Push') is None:
                #RE4 and RE9 templates have no push along the flow map.
                flow=np.tile((128/255,128/255,0.,1.),(int(mask.sum()),1))
            elif flow_node is None or getattr(flow_node,'image',None) is None:
                raise ValueError('FurFlowMap is not loaded: '+material.name)
            else:flow=bilinear_repeat(pixels(flow_node.image),uv0[loop_ids[mask]])
            args=(count,settings.shellHeight,settings.bendRootRate,settings.bendRate,settings.normalTransformRate,
                scalar(material,'Fur_Push'),scalar(material,'Fur_Stand'))
            parts.append((np.flatnonzero(mask),groom,flow,args,follows))
            ids=vertex_ids[mask]
            groom,flow=groom_from_vectors(None if combed is None else combed[ids],tangent[mask],bitangent[mask],groom,flow,
                None if lengths is None else lengths[ids],follows)
            ps,ns,ts,bs,hs=generate_shells(pos[mask],norm[mask],tangent[mask],bitangent[mask],groom,flow,*args)
            for k in range(count):
                positions[k][mask]=ps[k];normals[k][mask]=ns[k]
                tangents[k][mask]=ts[k];bitangents[k][mask]=bs[k]
        if count and not all(np.isfinite(p).all() for p in positions):raise ValueError('Nonfinite fur geometry; check textures and parameters')
        starts=np.cumsum(face_totals)-face_totals
        face_of=np.repeat(np.arange(len(face_totals)),face_totals)
        shells=[np.array(a,dtype=np.float32).reshape(count,corner_count,3) for a in (positions,normals,tangents,bitangents)]
        lowest=lowest_offsets(count,source.data.get(INSET,0.))
        bare=bare_corners(shells[0],pos,starts,face_of,lowest)
        if not settings.shellHeight and bare[0].all():
            #Nothing the length brush could grow; keep the preview empty.
            count=0;hvalues=[];shells=[a[:0] for a in shells]
        totals=np.tile(face_totals,count)
        corners=len(face_of)*count
        old_materials=list(target.materials) if target else []
        new_materials=[reuse_material(old_materials[i] if i < len(old_materials) else None,slot.material,entry)
            if slot.material in materials.values() else slot.material for i,slot in enumerate(source.material_slots)]
        if target:
            new=target;new.clear_geometry()
        else:new=bpy.data.meshes.new('RE SFUR Preview Geometry')
        if len(totals):
            new.vertices.add(corners);new.vertices.foreach_set('co',shells[0].ravel())
            new.loops.add(corners);new.loops.foreach_set('vertex_index',np.arange(corners,dtype=np.int32))
            new.polygons.add(len(totals));new.polygons.foreach_set('loop_start',(np.cumsum(totals)-totals).astype(np.int32))
            new.update(calc_edges=True)
        if new_materials != old_materials:
            new.materials.clear()
            for material in new_materials:new.materials.append(material)
        if len(totals):
            new.polygons.foreach_set('material_index',np.tile(face_slots,count))
            new.polygons.foreach_set('use_smooth',np.ones(len(totals),dtype=bool))
        #The materials find UV maps by these names, the game by their order.
        for index,layer in enumerate(mesh.uv_layers):
            uv=np.empty(len(mesh.loops)*2,dtype=np.float32);layer.data.foreach_get('uv',uv)
            copy=new.uv_layers.new(name=f'UVMap{index}')
            copy.data.foreach_set('uv',np.tile(uv.reshape(-1,2)[loop_ids],(count,1)).ravel())
        for attr in mesh.color_attributes:
            if attr.domain not in ('POINT','CORNER'):continue
            ids=vertex_ids if attr.domain == 'POINT' else loop_ids
            color=np.empty(len(attr.data)*4,dtype=np.float32);attr.data.foreach_get('color',color)
            copy=new.color_attributes.new(name=attr.name,type=attr.data_type,domain='CORNER')
            copy.data.foreach_set('color',np.tile(color.reshape(-1,4)[ids],(count,1)).ravel())
        h=new.attributes.new('re_sfur_height','FLOAT','POINT')
        h.data.foreach_set('value',np.repeat(hvalues,corner_count))
        flag=new.attributes.new('re_sfur_shell','FLOAT','POINT');flag.data.foreach_set('value',np.ones(len(new.vertices)))
        for name,values in zip(('re_sfur_normal','re_sfur_tangent','re_sfur_bitangent'),shells[1:]):
            attr=new.attributes.new(name,'FLOAT_VECTOR','POINT')
            if count:attr.data.foreach_set('vector',values.ravel())
        if count:
            new.normals_split_custom_set(shells[1].reshape(-1,3).tolist())
            #After the normals, which are stored relative to the shape of the face.
            new.vertices.foreach_set('co',drawn_positions(shells[0],bare,pos,norm,starts,face_of,lowest).ravel())
        new.update()
        if count:
            live={m.session_uid for m in bpy.data.meshes}
            for uid in [uid for uid in _shell_data if uid not in live]:del _shell_data[uid]
            _shell_data[new.session_uid]={'corners':(pos,norm,tangent,bitangent),'vertex_ids':vertex_ids,'parts':parts,'arrays':shells,
                'bare':bare,'lowest':lowest,'starts':starts,'face_of':face_of}
        return new
    except Exception:
        if new and new != target and new.users == 0:bpy.data.meshes.remove(new)
        if target is None:cleanup_materials()
        raise
    finally:evaluated.to_mesh_clear()


def lowest_offsets(count, inset):
    """Smallest distance of every shell from its base mesh."""
    return LAYER_GAP*np.arange(1,count+1)+(inset and inset+LAYER_GAP)


def bare_corners(positions, base, starts, face_of, lowest):
    """Two masks (shell, corner): faces without fur length, and other corners closer to the
    base mesh than allowed. starts: first corner of every face."""
    if not len(positions):return np.zeros((2,0,len(face_of)),dtype=bool)
    offset=np.stack([np.linalg.norm(p-base,axis=1) for p in positions])
    bald=(np.maximum.reduceat(offset,starts,axis=1) < MIN_OFFSET)[:,face_of]
    return np.stack((bald,(offset < lowest[:,None]) & ~bald))


def drawn_positions(positions, bare, base, normal, starts, face_of, lowest):
    """EEVEE draws black where shells lie at the same depth as each other or the base mesh.
    A face with no fur length shrinks to a point, which is not drawn and which the length
    brush can bring back; where fur runs out within a face, the shells stay slightly apart."""
    if not bare.any():return positions
    result=positions.copy()
    shell,corner=np.nonzero(bare[0])
    result[shell,corner]=base[starts[face_of[corner]]]
    shell,corner=np.nonzero(bare[1])
    result[shell,corner]=base[corner]+normal[corner]*lowest[shell][:,None]
    return result


def comb_shells(source, vectors, lengths, changed):
    """Move existing shells to new painted values without rebuilding the preview.
    vectors: object space, lengths: 0..1, one per vertex; None keeps the texture.
    changed: mask of the vertices to update."""
    for obj in previews():
        if obj.get('re_sfur_source') != source:continue
        data=_shell_data.get(obj.data.session_uid)
        if data is None or data['arrays'][0].size != len(obj.data.vertices)*3 or len(changed) <= data['vertex_ids'].max():
            request_update(source);continue
        mesh,ids,arrays=obj.data,data['vertex_ids'],data['arrays']
        base,starts,face_of,bare=data['corners'][0],data['starts'],data['face_of'],data['bare']
        faces=np.zeros(len(starts),dtype=bool)
        for part,groom,flow,args,follows in data['parts']:
            hit=changed[ids[part]]
            if not hit.any():continue
            rows=part[hit]
            corners=[a[rows] for a in data['corners']]
            groom,flow=groom_from_vectors(None if vectors is None else vectors[ids[rows]],corners[2],corners[3],groom[hit],flow[hit],
                None if lengths is None else lengths[ids[rows]],follows)
            for array,values in zip(arrays,generate_shells(*corners,groom,flow,*args)):array[:,rows]=values
            faces[face_of[rows]]=True
        rows=np.flatnonzero(faces[face_of])
        if len(rows):
            part_of=np.cumsum(faces)[face_of[rows]]-1
            bare[:,:,rows]=bare_corners(arrays[0][:,rows],base[rows],np.searchsorted(part_of,np.arange(faces.sum())),part_of,data['lowest'])
        mesh.vertices.foreach_set('co',drawn_positions(arrays[0],bare,base,data['corners'][1],starts,face_of,data['lowest']).ravel())
        for name,values in zip(('re_sfur_normal','re_sfur_tangent','re_sfur_bitangent'),arrays[1:]):
            mesh.attributes[name].data.foreach_set('vector',values.ravel())
        mesh.update()


def _collection(scene):
    #A separate direct scene child plus MeshExportExclude protects both export traversals.
    col=next((c for c in scene.collection.children if c.get('~TYPE') == TYPE),None)
    if col is None:
        col=bpy.data.collections.new('RE SFUR Preview');col['~TYPE']=TYPE;scene.collection.children.link(col)
    return col


def _discard(obj):
    mesh=obj.data if obj.type == 'MESH' else None
    bpy.data.objects.remove(obj,do_unlink=True)
    if mesh and mesh.users == 0:bpy.data.meshes.remove(mesh)
    cleanup_materials()
    restore_cycles()


def sync_visibility(obj, source):
    if obj.hide_render != source.hide_render:obj.hide_render=source.hide_render
    #Without the 3D view of the context: its local view may show something else.
    with bpy.context.temp_override(area=None,region=None):hidden=not source.visible_get()
    if obj.hide_get() != hidden:obj.hide_set(hidden)


def rebuild_preview(obj, context):
    """Refill the preview in place. This runs from a timer, outside any undo step,
    and undo assumes that data it recorded as unchanged still exists: removing the
    object, mesh or a material here makes Blender crash on a later undo. Leftovers
    are removed by the Build and Remove operators."""
    source,entry=obj.get('re_sfur_source'),obj.get('re_sfur_entry')
    if source is None or entry is None or entry.re_sfur_data.isDisabled or build_mesh(source,entry,context,obj.data) is None:
        obj.data.clear_geometry();return False
    obj['MeshExportExclude']=True
    sync_visibility(obj,source)
    configure_cycles(context.scene,int(entry.re_sfur_data.shellCount))
    if obj.get('re_sfur_error'):del obj['re_sfur_error']
    return True


def apply_preview(context):
    global _busy
    panel=context.scene.re_mdf_toolpanel
    root,fur=panel.meshCollection,panel.sFurCollection
    if root is None or fur is None:raise ValueError('Choose Mesh Collection and Active SFur Collection')
    if panel.activeGame not in GAMES:raise ValueError('The SFUR preview supports '+', '.join(GAMES.values()))
    entries=[o for o in fur.all_objects if o.get('~TYPE') == 'RE_SFUR_ENTRY' and not o.re_sfur_data.isDisabled]
    names=[o.re_sfur_data.materialName for o in entries]
    if len(names) != len(set(names)):raise ValueError('Multiple SFur entries target the same material; resolve the duplicate names')
    prepared=[]
    _image_pixels.clear();_busy=True
    try:
        #Prepare all candidates first. A missing texture leaves the previous preview intact.
        for entry in entries:
            for source in root.all_objects:
                if source.type != 'MESH' or source.get('MeshExportExclude') or source.get('~TYPE') == TYPE:continue
                if not any(matching_material(s.material,entry.re_sfur_data.materialName) for s in source.material_slots):continue
                new=build_mesh(source,entry,context)
                if new is not None:
                    if sum(len(m.vertices) for _,_,m in prepared)+len(new.vertices) > MAX_CORNERS*2:
                        bpy.data.meshes.remove(new)
                        raise ValueError('Combined SFUR preview exceeds 4,000,000 corners; reduce Shell Count or preview a smaller collection')
                    prepared.append((source,entry,new))
        if not prepared:raise ValueError('No matching fur faces; check material names and mesh collection')
        col=_collection(context.scene)
        for old in previews():
            if old.get('re_sfur_mesh_collection') == root:_discard(old)
        for source,entry,new in prepared:
            obj=bpy.data.objects.new('SFUR Preview | '+source.name,new)
            col.objects.link(obj);obj['~TYPE']=TYPE;obj['MeshExportExclude']=True
            obj['re_sfur_source']=source;obj['re_sfur_entry']=entry;obj['re_sfur_mesh_collection']=root
            sync_visibility(obj,source)
            constraint=obj.constraints.new('COPY_TRANSFORMS');constraint.target=source
            obj['re_sfur_note']='Static Instancing preview; no shellThinType/LOD or physics simulation'
        configure_cycles(context.scene,max(int(entry.re_sfur_data.shellCount) for _,entry,_ in prepared))
        return len(prepared)
    except Exception:
        for _,_,mesh in prepared:
            if mesh.users == 0:bpy.data.meshes.remove(mesh)
        cleanup_materials()
        raise
    finally:_busy=False


def remove_preview(context):
    root=context.scene.re_mdf_toolpanel.meshCollection
    for obj in previews():
        if obj.get('re_sfur_mesh_collection') == root:_discard(obj)
    _image_pixels.clear()


@contextlib.contextmanager
def updates_paused():
    """Changes made inside do not request a rebuild."""
    global _busy
    before,_busy=_busy,True
    try:yield
    finally:_busy=before


def update_delay(key):
    """Pause needed after the last change: longer for previews that take longer to rebuild."""
    return min(MAX_DELAY,max(MIN_DELAY,_build_seconds.get(key,0.)))


def request_update(owner=None):
    if _busy:return
    for obj in previews():
        if owner is None or owner == obj.get('re_sfur_entry') or owner == obj.get('re_sfur_source') or isinstance(owner,bpy.types.Material) and any(m == owner or m and m.get('re_sfur_material_source') == owner for m in obj.data.materials):
            key=obj.as_pointer()
            #Quick previews follow the slider while it is dragged; slow ones wait until it rests.
            if key in _pending and _build_seconds.get(key,MAX_DELAY) <= LIVE_COST:continue
            _pending[key]=(time.monotonic()+update_delay(key),obj)
    if _pending and not bpy.app.timers.is_registered(flush_updates):bpy.app.timers.register(flush_updates,first_interval=MIN_DELAY)


def flush_updates(force=False):
    global _busy
    if _busy:return MIN_DELAY
    _busy=True
    try:
        for key,(deadline,obj) in list(_pending.items()):
            if not force and deadline > time.monotonic():continue
            _pending.pop(key,None)
            try:
                if bpy.data.objects.get(obj.name) != obj:continue
                started=time.monotonic();rebuild_preview(obj,bpy.context);_build_seconds[key]=time.monotonic()-started
            except ReferenceError:pass
            except Exception as error:
                try:obj['re_sfur_error']=str(error)
                except ReferenceError:pass
                print('RE SFUR preview: '+str(error))
    finally:_busy=False
    return .05 if _pending else None


@persistent
def on_depsgraph(scene, depsgraph):
    if _busy:return
    active=previews()
    if not active:return
    for update in depsgraph.updates:
        item=update.id.original
        if isinstance(item,bpy.types.Image):
            #The planting brush only changes the strand pattern, not the shells.
            if item.get('re_sfur_plant_size'):continue
            _image_pixels.clear();request_update()
        for obj in active:
            source=obj.get('re_sfur_source')
            if source is None or obj.get('re_sfur_entry') is None:request_update()
            if source:sync_visibility(obj,source)
            if source and update.is_updated_geometry and (item == source or item == source.data):request_update(source)


@persistent
def clear_updates(*args):
    _pending.clear();_image_pixels.clear();_build_seconds.clear()
    if bpy.app.timers.is_registered(flush_updates):bpy.app.timers.unregister(flush_updates)


@persistent
def restore_updates(*args):
    request_update()


def register_preview():
    for handlers,fn in ((bpy.app.handlers.depsgraph_update_post,on_depsgraph),
                        (bpy.app.handlers.load_pre,clear_updates),(bpy.app.handlers.load_post,restore_updates),
                        (bpy.app.handlers.undo_pre,clear_updates),(bpy.app.handlers.redo_pre,clear_updates),
                        (bpy.app.handlers.undo_post,restore_updates),(bpy.app.handlers.redo_post,restore_updates)):
        if fn not in handlers:handlers.append(fn)


def unregister_preview():
    clear_updates()
    for handlers,fn in ((bpy.app.handlers.depsgraph_update_post,on_depsgraph),
                        (bpy.app.handlers.load_pre,clear_updates),(bpy.app.handlers.load_post,restore_updates),
                        (bpy.app.handlers.undo_pre,clear_updates),(bpy.app.handlers.redo_pre,clear_updates),
                        (bpy.app.handlers.undo_post,restore_updates),(bpy.app.handlers.redo_post,restore_updates)):
        if fn in handlers:handlers.remove(fn)


class WM_OT_RemoveSFurPreview(bpy.types.Operator):
    bl_idname='re_sfur.remove_preview'
    bl_label='Remove SFur Preview'
    bl_options={'UNDO'}
    def execute(self,context):
        remove_preview(context);return {'FINISHED'}


def draw_controls(layout,context,choose_collection=False):
    panel=context.scene.re_mdf_toolpanel
    box=layout.box()
    box.label(text = T('Static Shell Fur Preview'))
    if choose_collection:
        prop_search(box, panel,'sFurCollection',bpy.data,'collections',text='SFur Collection')
    row=box.row(align=True)
    row.enabled=panel.sFurCollection is not None and panel.meshCollection is not None and panel.activeGame in GAMES
    op(row, 're_sfur.apply_sfur',text='Build / Refresh',icon='CURVES_DATA')
    op(row, 're_sfur.remove_preview',text='Remove',icon='X')
    if panel.sFurCollection is not None:
        if panel.activeGame not in GAMES:
            box.label(text = T('No fur preview for the current Active Game. Set it to:'),icon='INFO')
            box.label(text=', '.join(GAMES.values()))
        elif panel.meshCollection is None:
            box.label(text = T('Choose a Mesh Collection first.'),icon='INFO')
        elif panel.mdfCollection is None:
            box.label(text = T('No MDF collection: import the MDF, then Apply Active MDF.'),icon='INFO')
        names={o.re_sfur_data.materialName for o in panel.sFurCollection.all_objects if o.get('~TYPE') == 'RE_SFUR_ENTRY'}
        missing=[m for m in bpy.data.materials if m.get(FUR_NOISE_MISSING) and m.name.split('.',1)[0] in names]
        if missing:
            box.label(text = T('Fur pattern texture not found; fur strands cannot be previewed.'),icon='ERROR')
            box.label(text=str(missing[0][FUR_NOISE_MISSING])[:110])
            box.label(text = T('Add its chunk path, then Apply Active MDF.'))
    errors=[o.get('re_sfur_error') for o in previews() if o.get('re_sfur_mesh_collection') == panel.meshCollection and o.get('re_sfur_error')]
    if errors:
        box.label(text = T('Preview update failed; use Build / Refresh.'),icon='ERROR')
        box.label(text=str(errors[0])[:110])
