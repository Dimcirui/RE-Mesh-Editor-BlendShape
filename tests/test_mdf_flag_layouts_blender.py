"""MDF material flag layouts per version, shading type names per game, v51 field order.
blender --background --factory-startup --python-exit-code 1 --python tests/test_mdf_flag_layouts_blender.py
Synthetic data only.
"""
import importlib,io,struct,sys,tempfile
from pathlib import Path
import bpy
import addon_utils

installed=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(installed.parent));addon_utils.enable(installed.name,default_set=True)
mdf=importlib.import_module(installed.name+'.modules.mdf.file_re_mdf')
shading=importlib.import_module(installed.name+'.modules.mdf.re_mdf_shading_types')
failed=[]
def check(name,ok,detail=None):
    print(('PASS ' if ok else 'FAIL ')+name+(' '+str(detail) if detail is not None else ''),flush=True)
    if not ok:failed.append(name)

def field(version,name):
    return next(f for f in mdf.getMDFFlagLayout(version) if f[0]==name)

#Layouts
value=0xEF<<40
check('v31 TransparentPriorityBias is signed',mdf.getMDFFlagField(value,field(32,'TransparentPriorityBias'))==-17)
check('v31 bias -17 writes 0xEF',mdf.setMDFFlagField(0,field(32,'TransparentPriorityBias'),-17)==value)
check('v10 bit 9 is TessFactor',mdf.MDFFlagView(1<<9,0,10).TessFactor==2 and mdf.MDFFlagView(1<<9,0,10).TwoSideEnable==0)
check('v19 bit 9 is TwoSideEnable',mdf.MDFFlagView(1<<9,0,19).TwoSideEnable==1)
check('v19 TessFactor is 6 bits from bit 10',field(19,'TessFactor')[1:3]==(10,6) and not any(f[0]=='TransparentZPostPassEnable' for f in mdf.getMDFFlagLayout(19)))
check('v21 has TransparentZPostPassEnable at bit 10',field(21,'TransparentZPostPassEnable')[1]==10 and field(23,'TessFactor')[1:3]==(11,5))
check('v10 bits 24/25 are ForcedAlphaTest/AlphaTest',mdf.MDFFlagView(1<<25,0,10).AlphaTestEnable==1 and field(10,'ForcedAlphaTestEnable')[1]==24)
v=mdf.MDFFlagView(0x81194814,0x00010008,51)
check('RE9 sample decodes like REasy',(v.ShadowCastDisable,v.EmissiveUsed,v.TessFactor,v.PhongFactor,v.RoughTransparentEnable,v.NoRayTracing,v.ForwardPrepassEnabled,v.RoughTransparentDepth,v.reserved1)==(1,1,9,25,1,1,1,1,0))
check('RoughTransparentDepth absent before v31',not any(f[0]=='RoughTransparentDepth' for f in mdf.getMDFFlagLayout(23)))
check('unknown version uses newest layout',mdf.getMDFFlagLayout(-1) is mdf.getMDFFlagLayout(51))
check('split keeps int32 sign',mdf.splitMDFFlags(0xFFFFFFFF80000001)==(-2147483647,-1))
#Every layout's fields must not overlap
for first,layout in mdf.MDF_FLAG_LAYOUTS:
    masks=[((1<<w)-1)<<b for _,b,w,_ in layout]
    check(f'v{first} fields do not overlap',sum(masks)==__import__('functools').reduce(lambda a,b:a|b,masks))

#Flags whose stored value the game ignores
check('recomputed flags are always ignored',all(mdf.isMDFFlagIgnored(n,used) for n in ('TwoSideEnable','AlphaTestEnable') for used in (False,True)))
check('forced alpha test needs AlphaMaskUsed',all(mdf.isMDFFlagIgnored(n,False) and not mdf.isMDFFlagIgnored(n,True) for n in ('ForcedAlphaTestEnable','ForcedAlphaTestEnableShadow')))
check('no other flag is ignored',{f[0] for _,l in mdf.MDF_FLAG_LAYOUTS for f in l if mdf.isMDFFlagIgnored(f[0],False)}=={'TwoSideEnable','AlphaTestEnable','ForcedAlphaTestEnable','ForcedAlphaTestEnableShadow'})

#Shading types
check('Wilds 6 is Transparent and blends',shading.shadingTypeName('MHWILDS',6)=='Transparent' and shading.isAlphaBlendShadingType('MHWILDS',6))
check('RE4 14 ExpensiveTransparent blends, 12 GUIMesh does not',shading.isAlphaBlendShadingType('RE4',14) and not shading.isAlphaBlendShadingType('RE4',12))
check('RE9 24 is ShellFurMaterial, 40 Subd',shading.shadingTypeName('RE9',24)=='ShellFurMaterial' and shading.shadingTypeName('RE9',40)=='Subd')
check('RE8 8 is Water',shading.shadingTypeName('RE8',8)=='Water')

#Property group
obj=bpy.data.objects.new('mat',None);bpy.context.scene.collection.objects.link(obj)
m=obj.re_mdf_material
m.gameName='RE4'
m.flags.flagIntValueB=0xEF<<8
check('UI shows bias -17',m.flags.TransparentPriorityBias==-17,m.flags.TransparentPriorityBias)
m.flags.BaseTwoSideEnable=True
check('editing a flag keeps the bias',m.flags.flagIntValueB==0xEF<<8 and m.flags.flagIntValue&1==1,(m.flags.flagIntValue,m.flags.flagIntValueB))
m.flags.PhongFactor=200
check('PhongFactor 200 stays 200',(m.flags.flagIntValue>>16)&255==200 and m.flags.PhongFactor==200)
m.flags.TransparentPriorityBias=-1
m.flags.RoughTransparentDepth=True
check('RoughTransparentDepth sets bit 48',m.flags.flagIntValueB>>16&1==1 and m.flags.reserved1==0)
check('bias -1 writes 0xFF',(m.flags.flagIntValueB>>8)&255==0xFF)
m.gameName='RE2'
m.flags.flagIntValue=(1<<9)|(1<<30)
check('RE2 bit 9 shows as TessFactor',m.flags.TessFactor==2 and not m.flags.TwoSideEnable)
m.flags.ShadowCastDisable=True
check('RE2 unnamed bit 30 survives an edit',m.flags.flagIntValue==(1<<9)|(1<<30)|(1<<2),m.flags.flagIntValue)
#The Flags panel grays them out
class Layout:
    def __init__(self,drawn=None):self.drawn={} if drawn is None else drawn;self.enabled=True
    def prop(self,data,name,**kw):self.drawn[name]=self.enabled
    def _child(self,*a,**kw):return Layout(self.drawn)
    row=column=box=split=column_flow=grid_flow=_child
    def label(self,**kw):pass
    def separator(self,**kw):pass
    def __getattr__(self,name):return self._child
panels=importlib.import_module(installed.name+'.modules.mdf.ui_re_mdf_panels')
def drawnFlags():
    layout=Layout()
    from types import SimpleNamespace
    ctx=SimpleNamespace(active_object=obj,object=obj,scene=bpy.context.scene)
    panels.OBJECT_PT_MDFFlagsPanel.draw(SimpleNamespace(layout=layout),ctx)
    return layout.drawn
m.gameName='RE4'
m.flags.AlphaMaskUsed=False
off=drawnFlags()
m.flags.AlphaMaskUsed=True
on=drawnFlags()
RESERVED={'reserved0','reserved1','reserved2'}
check('panel grays the ignored flags',{n for n,e in off.items() if not e}==RESERVED|{'TwoSideEnable','AlphaTestEnable','ForcedAlphaTestEnable','ForcedAlphaTestEnableShadow'},[n for n,e in off.items() if not e])
check('AlphaMaskUsed enables the forced alpha test flags',{n for n,e in on.items() if not e}==RESERVED|{'TwoSideEnable','AlphaTestEnable'})
m.gameName='RE2'
m["shaderType"]=14
check('RE2 enum names 14 by game',m.shaderType=='14')
m.gameName='RE4'
from importlib import import_module
pg=import_module(installed.name+'.modules.mdf.re_mdf_propertyGroups')
re4=dict((i[0],i[1]) for i in pg.getShaderTypeItems(m,bpy.context))
check('RE4 item 14 is ExpensiveTransparent',re4['14']=='ExpensiveTransparent (14)')
m["shaderType"]=60
check('unknown value 60 gets an item',dict((i[0],i[1]) for i in pg.getShaderTypeItems(m,bpy.context)).get('60')=='Unknown (60)' and m.shaderType=='60')

#v51 RE9 entry: flags2 u64 after flagsB, shaderLODNum after it, LOD lists = shaderLODNum*2
def buildFile(version,layout):
    f=mdf.MDFFile();f.fileVersion=version;f.layout=layout;f.Header.version=1
    mat=mdf.Material();mat.materialName='m0';mat.mmtrPath='a/b.mmtr';mat.shaderType=6
    mat.flags.asInt32=0x91;mat.flagsB.asInt32=0xEF00;mat.materialFlags2=0x1122334455667788;mat.shaderLODNum=3
    mat.mmtrsData=mdf.MMTRSData();mat.mmtrsData.indexDataList=[[i,i+1] for i in range(6)]
    f.materialList.append(mat);return f
tmp=Path(tempfile.mkdtemp())
path=tmp/'t.mdf2.51'
mdf.writeMDF(buildFile(51,mdf.MDF_LAYOUT_RE9),str(path))
data=path.read_bytes()
check('v51 flags2 at entry +48, shaderLODNum at +56',struct.unpack_from('<QI',data,16+48)==(0x1122334455667788,3),struct.unpack_from('<QI',data,16+48))
back=mdf.readMDF(str(path),mdf.MDF_LAYOUT_RE9).materialList[0]
check('v51 read back',back.materialFlags2==0x1122334455667788 and back.shaderLODNum==3 and back.flagsB.asInt32==0xEF00)
check('LOD lists follow shaderLODNum',back.mmtrsData.indexDataList==[[i,i+1] for i in range(6)])

print('FAILED: '+', '.join(failed) if failed else 'ALL PASSED')
if failed:sys.exit(1)
