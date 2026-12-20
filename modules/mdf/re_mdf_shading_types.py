#Names of via.render.MaterialShadingType, the shaderType of an MDF material, by value.
#Each game numbers them differently. Taken from the per-game enum dumps of REasy (MIT, github.com/seifhassine/REasy).

_TABLES = {
	"DMC5":("Standard","Decal","DecalWithMetallic","DecalNRMR","Transparent","Distortion","PrimitiveMesh","Water","GUI","GUIMesh","ExpensiveTransparent","Forward"),
	"RE3":("Standard","Decal","DecalWithMetallic","DecalNRMR","Transparent","Distortion","PrimitiveMesh","Water","SpeedTree","GUI","GUIMesh","ExpensiveTransparent","Forward","PostProcess"),
	"RE7RT":("Standard","Decal","DecalWithMetallic","DecalNRMR","Transparent","Distortion","PrimitiveMesh","PrimitiveSolidMesh","Water","SpeedTree","GUI","GUIMesh","GUIMeshTransparent","ExpensiveTransparent","Forward","RenderTarget","PostProcess","PrimitiveMaterial","PrimitiveSolidMaterial","PrimitiveSolidMaterialExpensive","SpineMaterial","VolumetricFog"),
	"RE8":("Standard","Decal","DecalWithMetallic","DecalNRMR","Transparent","Distortion","PrimitiveMesh","PrimitiveSolidMesh","Water","SpeedTree","GUI","GUIMesh","GUIMeshTransparent","ExpensiveTransparent","Forward","RenderTarget","PostProcess","PrimitiveMaterial","PrimitiveSolidMaterial","SpineMaterial"),
	"MHRSB":("Standard","Decal","DecalWithMetallic","DecalNRMR","Transparent","Distortion","PrimitiveMesh","PrimitiveSolidMesh","Water","SpeedTree","GUI","GUIMesh","GUIMeshTransparent","ExpensiveTransparent","Forward","RenderTarget","PostProcess","PrimitiveMaterial","PrimitiveSolidMaterial","PrimitiveSolidMaterialExpensive","SpineMaterial","VolumetricFog","ShellFurMaterial"),
	"SF6":("Standard","Decal","SeparateAlphaDecal","DecalWithMetallic","DecalNRMR","Transparent","Distortion","PrimitiveMesh","PrimitiveSolidMesh","Water","SpeedTree","GUI","GUIMesh","GUIMeshTransparent","ExpensiveTransparent","Forward","RenderTarget","PostProcess","PrimitiveMaterial","PrimitiveSolidMaterial","PrimitiveSolidMaterialExpensive","SpineMaterial","VolumetricFog","ShellFurMaterial","VolumeDecal","AlembicMesh","MarchingCubes","MarchingCubesForward","MarchingCubesTransparent","Strands","NFXTransparent"),
	"RE4":("Standard","Decal","SeparateAlphaDecal","DecalWithMetallic","DecalNRMR","Transparent","Distortion","PrimitiveMesh","PrimitiveSolidMesh","Water","SpeedTree","GUI","GUIMesh","GUIMeshTransparent","ExpensiveTransparent","Forward","RenderTarget","PostProcess","PrimitiveMaterial","PrimitiveSolidMaterial","PrimitiveSolidMaterialExpensive","SpineMaterial","VolumetricFog","ShellFurMaterial","VolumeDecal","AlembicMesh","MarchingCubes","MarchingCubesForward","MarchingCubesTransparent","Strands","NFXTransparent","Cloudscape2","CloudscapeReserved"),
	"DD2":("Standard","Decal","DecalStencil","SeparateAlphaDecal","DecalWithMetallic","DecalNRMR","Transparent","TransparentStencil","Distortion","PrimitiveMesh","PrimitiveSolidMesh","Water","SpeedTree","GUI","GUIMesh","GUIMeshTransparent","ExpensiveTransparent","Forward","RenderTarget","PostProcess","PrimitiveMaterial","PrimitiveSolidMaterial","SpineMaterial","VolumetricFog","ShellFurMaterial","VolumeDecal","AlembicMesh","AlembicMeshForward","AlembicMeshTransparent","MarchingCubes","MarchingCubesForward","MarchingCubesTransparent","Strands","Eyeball","EyeballPostProcess","NFXTransparent","Cloudscape2","CloudscapeReserved","VolumeSolidMaterial","VolumeDecalMetallic","Subd"),
	"KG":("Standard","Decal","SeparateAlphaDecal","DecalWithMetallic","DecalNRMR","Transparent","Distortion","PrimitiveMesh","PrimitiveSolidMesh","Water","SpeedTree","GUI","GUIMesh","GUIMeshTransparent","ExpensiveTransparent","Forward","RenderTarget","PostProcess","PrimitiveMaterial","PrimitiveSolidMaterial","PrimitiveSolidMaterialExpensive","SpineMaterial","VolumetricFog","ShellFurMaterial","VolumeDecal","AlembicMesh","AlembicMeshForward","AlembicMeshTransparent","MarchingCubes","MarchingCubesForward","MarchingCubesTransparent","Strands","NFXTransparent","Cloudscape2","CloudscapeReserved","VolumeSolidMaterial"),
	"ONI2":("Standard","Decal","DecalStencil","SeparateAlphaDecal","DecalWithMetallic","DecalNRMR","Transparent","TransparentStencil","Distortion","PrimitiveMesh","PrimitiveSolidMesh","Water","SpeedTree","GUI","GUIMesh","GUIMeshTransparent","ExpensiveTransparent","Forward","RenderTarget","PostProcess","PrimitiveMaterial","PrimitiveSolidMaterial","SpineMaterial","VolumetricFog","ShellFurMaterial","VolumeDecal","AlembicMesh","AlembicMeshForward","AlembicMeshTransparent","MarchingCubes","MarchingCubesForward","MarchingCubesTransparent","Strands","Eyeball","EyeballPostProcess","NFXTransparent","Cloudscape2","CloudscapeReserved","VolumeSolidMaterial","VolumeDecalMetallic"),
	"MHWILDS":("Standard","Decal","DecalStencil","SeparateAlphaDecal","DecalWithMetallic","DecalNRMR","Transparent","TransparentStencil","Distortion","PrimitiveMesh","PrimitiveSolidMesh","Water","SpeedTree","GUI","GUIMesh","GUIMeshTransparent","ExpensiveTransparent","Forward","RenderTarget","PostProcess","PrimitiveMaterial","PrimitiveSolidMaterial","PrimitiveSolidMaterialExpensive","SpineMaterial","VolumetricFog","ShellFurMaterial","VolumeDecal","AlembicMesh","AlembicMeshForward","AlembicMeshTransparent","MarchingCubes","MarchingCubesForward","MarchingCubesTransparent","Strands","Eyeball","EyeballPostProcess","NFXTransparent","Cloudscape2","CloudscapeReserved","VolumeSolidMaterial","VolumeDecalMetallic"),
}
_TABLES["RE2"] = _TABLES["DMC5"]
_TABLES["RE2RT"] = _TABLES["RE7RT"]
_TABLES["RE3RT"] = _TABLES["RE7RT"]
_TABLES["DR"] = _TABLES["KG"]
_TABLES["MHWA"] = _TABLES["MHWILDS"]
_TABLES["PRAG"] = _TABLES["ONI2"]
_TABLES["MHS3"] = _TABLES["ONI2"]
_TABLES["ONIWOTS"] = _TABLES["ONI2"]
_TABLES["RE9"] = _TABLES["DD2"]

DEFAULT_GAME = "MHWILDS"

#Shading types drawn with alpha blending in the Blender preview
ALPHA_BLEND_SHADING_TYPES = frozenset([
	"Decal","DecalStencil","SeparateAlphaDecal","DecalWithMetallic","DecalNRMR",
	"Transparent","TransparentStencil","Distortion","Water","GUI","GUIMeshTransparent",
	"ExpensiveTransparent","NFXTransparent","AlembicMeshTransparent","MarchingCubesTransparent",
	])

def shadingTypeNames(gameName):
	return _TABLES.get(gameName,_TABLES[DEFAULT_GAME])

def shadingTypeName(gameName,value):
	names = shadingTypeNames(gameName)
	return names[value] if 0 <= value < len(names) else None

def isAlphaBlendShadingType(gameName,value):
	return shadingTypeName(gameName,value) in ALPHA_BLEND_SHADING_TYPES

def shadingTypeValue(gameName,name):
	names = shadingTypeNames(gameName)
	return names.index(name) if name in names else None
