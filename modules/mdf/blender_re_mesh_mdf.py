#Author: NSA Cloud
import os
import bpy
import re
import traceback
import json
import glob
from .re_mdf_live_preview import rememberMaterialPreview

from mathutils import Vector
from ..gen_functions import isLinux,resolveLinuxPath
from ..blender_utils import arrangeNodeTree,showErrorMessageBox
IMPORT_TRANSLUCENT = False#Disabled since it's not quite right yet


def getUsedTextureNodes(propFileList):
	propSet = set()
	path = os.path.split(__file__)[0]
	for file in propFileList:
		with open(os.path.join(path,file),"r") as f:
			for line in f.readlines():
				if "matInfo[\"textureNodeDict\"][\"" in line:
					propName = line.split("matInfo[\"textureNodeDict\"][\"")[1].split("\"]",1)[0]
					propSet.add(propName)
	return propSet
try:
	usedTextureSet = getUsedTextureNodes(
	propFileList = [
		"blender_re_mesh_mdf.py",
		"blender_nodes_re_mdf.py",
		"blender_mhwilds_hair.py",])
except Exception as err:
	print(f"Unable to load usable properties - {str(err)}")
	usedTextureSet = set()

#Detail maps that use regular normal maps
legacyDetailMapGames = set(["RE2","RE2RT","RE3","RE3RT","RE7RT","DMC5","PRAG"])

	
#MMTRs that use the alpha channel of ATOS or ALBA as a mask and not alpha
#It might be able to be checked in the flags instead as AlphaMaskUsed, but flags are messed up in SF6 onwards and aren't reliable indicators
maskAlphaMMTRSet = set([
	"env_1layer_common_dirt.mmtr",#RE4
	"env_2layer_common_dirt.mmtr",#RE4
	"env_3layer_common_dirt.mmtr",#RE4
	#"env_default.mmtr",#RE4
	#"character_default.mmtr",#DMC5
	"record_fur.mmtr",#RE2
	
	])

props_MetallicOverrideSet = set([
	"Metallic_Param",
	"Metallic",
	])
props_RoughnessOverrideSet = set([
	"Roughness_Param",
	"Roughness",
	])

#Material Load Levels
albedoTypeSet = set([
	"ALBD",
	"ALBDmap",
	"BackMap",
	"BaseMap",
	"BackMap_1",
	"BaseAlphaMap",
	"BaseMetalMap",
	"BaseMetalMapArray",
	"BaseShiftMap",
	"BaseAnisoShiftMap",
	#"BaseDielectricMapBase",
	"BaseAlphaMap",
	"BaseDielectricMap",
	#Vertex Color
	#"BaseDielectricMap_B",
	#"BaseDielectricMap_G",
	#"BaseDielectricMap_R",
	"BaseMap",
	#"CloudMap",
	"CloudMap_1",
	"FaceBaseMap",
	"Face_BaseDielectricMap",
	"Moon_Tex",
	"Sky_Top_Tex",
	"RTReflectionBaseMap",
	#"IrisBaseMap"

	])
normalTypeSet = set([
	"Drop_NormalMap",
	"NRMR_NRRTMap",
	"NRMR_NRRTmap",
	"NRMmap",
	"NRRTMap",
	"NormalRoughnessMapArray",
	"NormalRoughnessOcclusionMap",
	"NormalRoughnessTranslucentMap",
	"NormalMap",
	"NormalRoughnessMap",
	"SnowNormalRoughnessMap",
	"snowNRMmap",
	"NormalReflactionMap",
	"NormalRoughnessMap",
	#"NormalRoughnessMap_R",
	"NormalRoughnessCavityMap",
	#"NormalRoughnessCavityMapBase",
	"NormalRoughnessOcclusionMap",
	"NormalRoughnessTranslucencyMap",
	"NormalRoughnessAlphaMap",
	"NormalRoughnessHeightMap",
	"NRRTMap",
	"Tex_Normal",
	"IrisNormalMap",
	"NormalOcclusionFilmMap",
	])

alphaTypeSet = set([
	"AlphaMap"

	])
cmmTypeSet = set([
	"UserColorchangeMap",
	"ColormaskMap",
	"ColorLayer_MaskMap"

	])
cmaskTypeSet = set([
	"CustomizeColor_Mask",
	"CustomizeColor_Mask2"

	])
emissionTypeSet = set([
	"EmissiveMap"
	])
albedoVertexColorTypeSet = set([
	"BaseDielectricMap_B",
	"BaseDielectricMap_G",
	"BaseDielectricMap_R",
	"MSK3",
	])
normalVertexColorTypeSet = set([
	"NormalRoughnessMap_B",
	"NormalRoughnessMap_G",
	"NormalRoughnessMap_R",
	])



NRMRTypes = set([
	"NormalReflactionMap",
	"NormalRoughnessMap",
	#"NormalRoughnessMap_R",
	"NormalRoughnessMapArray",
	])
NRRTTypes = set([
	"NormalRoughnessCavityMap",
	#"NormalRoughnessCavityMapBase",
	"NormalRoughnessOcclusionMap",
	"NormalRoughnessTranslucencyMap",
	"NormalRoughnessTranslucentMap",
	"NormalRoughnessAlphaMap",
	"NormalRoughnessHeightMap",
	"NormalOcclusionCavityMap",
	"NormalOcclusionFilmMap",
	"NRRTMap",
	])
ATOSTypes = set([
	"AlphaTranslucentOcclusionCavityMap",
	"AlphaTranslucentOcclusionSSSMap",
	"ATOCorASOC",
	"AlphaCavityOcclusionTranslucentMap",
	])
NAMTypes = set([
	"Stitch_NAM",
	"StitchMap",
	])
OCTDTypes = set([
	"OcclusionCavityTranslucentDetailMap",
	"OcclusionCavitySSSDetailMap",
	"OcclusionCavityMaskAnisoMap",
	])
SCOTTypes = set([
	"SSSCavityOcclusionTranslucentMap",
	])
MiscMapTypes = set([
	"SkinMap",
	"HairOverMap",
	#MHWILDS Minimap
	"Tex_Dirty",
	"tex_noise",
	"Tex_Effect",
	"Tex_Normal",
	"tex_lineMusk",
	"Tex2D_0",
	"FakeSpecular",
	"SecondaryBaseColorMap",
	#MHWILDS view space normal lookups
	"FakeSphere_ALBAMap",
	"ToonFakeSphereMap",
	#MHWILDS detail layers, detail color layer mask and fur alpha
	"Detail_ALBD_R",
	"Detail_ALBD_G",
	"Detail_ALBD_B",
	"Detail_ALBD_A",
	"Detail_NRRH_R",
	"Detail_NRRH_G",
	"Detail_NRRH_B",
	"Detail_NRRH_A",
	"ColorLayer_DetailMaskMap",
	"Fixed_AlphaMap",
	#MHWILDS VectorEmit/ParallaxEmit direction and SkinEdit blend normal, loaded only when the material uses them
	"VectorEmitMap",
	"BlendNormalMap",
	])

usedTextureSet.update(albedoVertexColorTypeSet)
usedTextureSet.update(normalVertexColorTypeSet)
usedTextureSet.update(albedoTypeSet)
usedTextureSet.update(cmmTypeSet)
usedTextureSet.update(cmaskTypeSet)
usedTextureSet.update(emissionTypeSet)
usedTextureSet.update(normalTypeSet)
usedTextureSet.update(alphaTypeSet)
usedTextureSet.update(ATOSTypes)
usedTextureSet.update(OCTDTypes)
usedTextureSet.update(SCOTTypes)
usedTextureSet.update(NAMTypes)
usedTextureSet.update(MiscMapTypes)

#MHWILDS PanoramaMap fake refraction (FxMap.G is its weight) and thin film (FxMap.R)
fakeRefractionTypeSet = set([
	"PanoramaMap",
	"FxMap",
	])
usedTextureSet.update(fakeRefractionTypeSet)
#print(sorted(list(usedTextureSet)))
baseUVTilingList = set([#Node types that use UV_Tiling property
	"BaseDielectricMapBase",
	"NormalRoughnessCavityMapBase",
	])


from ..gen_functions import raiseWarning,getBit,wildCardFileSearch
from .file_re_mdf import readMDF,getMDFVersionToGameName,MDFFlagView
from .re_mdf_shading_types import isAlphaBlendShadingType,shadingTypeName
from ..tex.blender_re_tex import loadTex
from .blender_nodes_re_mdf import addImageNode,addTextureNode,addPropertyNode,dynamicColorMixLayerNodeGroup,getBentNormalNodeGroup,getDualUVMappingNodeGroup,getMHWildsSkinMappingNodeGroup,getMHWildsDetailMapNodeGroup,addMHWildsFakeSphereNodes,addMHWildsColorLayerNodes,addMHWildsPanoramaNodes,addMHWildsDetailLayerNodes,addMHWildsFilmNodes,addMHWildsFixedAlphaNodes,mhWildsFilmActive,mhWildsTextureNeeded,addMHWildsBlendNormalNodes,addMHWildsEmissiveNodes,addMHWildsBaseUVNodes,addMHWildsAONodes,addMHWildsSecondaryUVBlendNodes,addMHWildsAlphaAdjustNodes,addMHWildsAlphaCoverageNodes
from ..ddsconv.directx.texconv import Texconv, unload_texconv
from .blender_mhwilds_multiblend import addMHWildsMultiBlendNodes,addMHWildsMultiBlendEmissionMask
from .blender_mhwilds_fur import is_noise_fur,fur_world_normal
from .blender_re_fur_strand import is_strand_fur,strand_texture_needed
from .blender_mhwilds_skin import isMHWildsSkinEdit,addMHWildsSkinTintNodes,addMHWildsSkinSSSNodes
DEBUG_MODE = False
def debugprint(string):
	if DEBUG_MODE:
		print(string)

ADDON_NAME = __package__.split(".")[0]
def getChunkPathList(gameName):
	
	ADDON_PREFERENCES = bpy.context.preferences.addons[ADDON_NAME].preferences
	#print(gameName)
	chunkPathList = [bpy.path.abspath(item.path) for item in ADDON_PREFERENCES.chunkPathList_items if item.gameName == gameName ]
	#print(chunkPathList)
	return chunkPathList

def addChunkPath(chunkPath,gameName):

	ADDON_PREFERENCES = bpy.context.preferences.addons[ADDON_NAME].preferences
	item = ADDON_PREFERENCES.chunkPathList_items.add()
	item.gameName = gameName
	item.path = chunkPath
	print(f"Saved chunk path for {gameName}: {chunkPath}")
	 

def findMDFPathFromMeshPath(meshPath,gameName = None):
	#TODO fix this to be less of a mess
	#Should use regex to do this
	split = meshPath.split(".mesh")
	fileRoot = glob.escape(split[0])
	meshVersion = split[1]
	mdfVersionDict = {
		".1808312334":".10",#RE2
		".1902042334":".13",#RE3
		".32":".6",#RE7
		".2101050001":".19",#RE8
		".2102020001":".20",#RE VERSE
		".1808282334":".10",#DMC5
		".2008058288":".19",#MHRise
		".2109148288":".23",#MHRiseSunbreak
		".2010231143":".19",#REVerse
		".2109108288":".21",#RERT
		".220128762":".21",#RE7RT
		".221108797":".32",#RE4
		".230110883":".31",#SF6
		".231011879":".40",#DD2
		".240423143":".40",#DD2NEW
		".260421070":".51",#DD2 after title update 3.2 (2026)
		".240424828":".40",#DR
		".240820143":".45",#MHWILDS
		".241111606":".45",#MHWILDS
		".240827123":".46",#ONI2
		".250604100":".49",#MHS3
		#".250925211":".51",#PRAG
		".250925211":".51",#RE9
		".260209350":".51",#ONIWOTS
		
		
		}
	mdfVersion = mdfVersionDict.get(meshVersion,None)
	if mdfVersion == None:#Allow for importing of mdfs that haven't had support added for them yet
		raiseWarning("Attempting to import unknown mdf version")	
		mdfPath = wildCardFileSearch(f"{fileRoot}.mdf2.*")
		if mdfPath == None:
			mdfPath = wildCardFileSearch(f"{fileRoot}_Mat.mdf2.*")
		if mdfPath == None:
			mdfPath = wildCardFileSearch(f"{fileRoot}_v00.mdf2.*")
		if mdfPath == None and fileRoot.endswith("_f"):
			
			mdfPath = wildCardFileSearch(f"{fileRoot[:-1] + 'm'}.mdf2.*")#DD2 female armor uses male mdf, so replace _f with _m
	else:	
		mdfPath = f"{fileRoot}.mdf2{mdfVersion}"
		if not os.path.isfile(mdfPath):
			print(f"Could not find {mdfPath}.\n Trying alternate mdf names...")
			mdfPath = f"{fileRoot}_Mat.mdf2{mdfVersion}"
		if not os.path.isfile(mdfPath):
			print(f"Could not find {mdfPath}.\n Trying alternate mdf names...")
			mdfPath = f"{fileRoot}_v00.mdf2{mdfVersion}"
		if not os.path.isfile(mdfPath):
			print(f"Could not find {mdfPath}.\n Trying alternate mdf names...")
			mdfPath = f"{fileRoot}_A.mdf2{mdfVersion}"	
		
		if gameName == "RE9" and not os.path.isfile(mdfPath):
			mdfPath = f"{fileRoot}_00.mdf2{mdfVersion}"
			if not os.path.isfile(mdfPath):
				print(f"Could not find {mdfPath}.\n Trying alternate mdf names...")
				mdfPath = f"{fileRoot}_01.mdf2{mdfVersion}"
			if not os.path.isfile(mdfPath):
				print(f"Could not find {mdfPath}.\n Trying alternate mdf names...")
				mdfPath = f"{fileRoot}_02.mdf2{mdfVersion}"
		
		if not os.path.isfile(mdfPath) and fileRoot.endswith("_f"):
			
			mdfPath = f"{fileRoot[:-1] + 'm'}.mdf2{mdfVersion}"#DD2 female armor uses male mdf, so replace _f with _m
		
		if not os.path.isfile(mdfPath) and os.path.split(fileRoot)[1].startswith("SM_"):
			split = os.path.split(fileRoot)
			mdfPath = f"{os.path.join(split[0],split[1][1::])}.mdf2{mdfVersion}"#DR Stage meshes, SM_ to M_
			
		if not os.path.isfile(mdfPath) and "wcs" in fileRoot:#SF6 world tour models
			split = os.path.split(fileRoot)
			mdfPath = os.path.join(split[0],"00",split[1]+f"_00_v00.mdf2{mdfVersion}")
		
		if not os.path.isfile(mdfPath) and meshVersion == ".2102020001" and "sk_" in fileRoot.lower():
			split = os.path.split(meshPath)
			rootPath = split[0]
			fileName = split[1].split(".mesh")[0].lower().replace("sk_","m_")
			mdfPath = os.path.join(rootPath,"Material",f"{fileName}.mdf2{mdfVersion}")
		
		try:
			if not os.path.isfile(mdfPath) and gameName != None:
				split = os.path.split(meshPath)
				rootPath = split[0]
				fileName = split[1].split(".mesh")[0].lower()
				if gameName == "MHWILDS":
					
					if not os.path.isfile(mdfPath) and fileName.startswith("ch"):
						dirSplit = re.split(r"character", rootPath, maxsplit=1, flags=re.IGNORECASE)
						
						if fileName.count("_") == 2 and len(dirSplit) == 2:#Some models use materials from other gender
							isMale = "_000_" in fileName
							
							if isMale:
								newDir = dirSplit[1].replace("000","001",1)
								newFileName = fileName.replace("_000_", "_001_")
							else:
								newDir = dirSplit[1].replace("001","000",1)
								newFileName = fileName.replace("_001_", "_000_")
							characterDirName = rootPath[len(dirSplit[0]):len(dirSplit[0])+len("character")]#Keep the original casing of the matched folder name
							mdfPath = os.path.join(dirSplit[0]+characterDirName+newDir,f"{newFileName}.mdf2{mdfVersion}")
					if not os.path.isfile(mdfPath) and fileName.startswith("mesh_") and "ui_mesh" in rootPath and fileName.count("_") == 3:
						#Minimap textures
						split = fileName.split("_")
						stageID = split[1]
						section = split[3]
						newDir = os.path.join(os.path.dirname(rootPath),f"{stageID}_a00").replace("ui_mesh","ui_material",1)
						newFileName = f"mat_{stageID}_{section}.mdf2{mdfVersion}"
						mdfPath = os.path.join(newDir,newFileName)
						if not os.path.isfile(mdfPath):
							newFileName = f"mat_{stageID}_00.mdf2{mdfVersion}"
							mdfPath = os.path.join(newDir,newFileName)
		except:
			pass
	if mdfPath == None or not os.path.isfile(mdfPath):
		print(f"Could not find {mdfPath}.")
		mdfPath = None
			
	return mdfPath
texVersionDict = {
	6:".8",
	#10:".10",
	13:".190820018",
	19:".30",
	20:".31",
	#21":".34",#Commented out so RE7RT streaming textures will be found
	23:".28",
	32:".143221013",
	#40:".760230703",
	45:".241106027",
	51:".250813143",
  }
gameTexVersionDict = {#Games that share an mdf version with another game but use a different tex version
	"ONIWOTS":".251111100",
	("DD2",51):".251211553",#DD2 after title update 3.2; older DD2 mdf2.40 keeps the version-less search
  }	
def getTexPath(baseTexturePath,chunkPathList,mdfVersion,gameName = None):
	
	
	inputPath = None
	texVersion = gameTexVersionDict.get((gameName,mdfVersion),gameTexVersionDict.get(gameName,texVersionDict.get(mdfVersion,"")))
	for chunkPath in chunkPathList:
		inputPath = wildCardFileSearch(glob.escape(os.path.join(chunkPath,"streaming",baseTexturePath+f".tex{texVersion}"))+"*")#Searches for texture even if the version is known because capcom can add platform or lang extensions
		
		if inputPath == None:
			inputPath = wildCardFileSearch(glob.escape(os.path.join(chunkPath,baseTexturePath+f".tex{texVersion}"))+"*")
		
		
		
		if inputPath != None:
			break
		
		if isLinux():
			inputPath = resolveLinuxPath(os.path.join(chunkPath,"streaming",baseTexturePath+f".tex{texVersion}"))
			if inputPath == None:
				inputPath = resolveLinuxPath(os.path.join(chunkPath,baseTexturePath+f".tex{texVersion}"))
			if inputPath != None:
				break
				
	return inputPath	
	



def textureImagesUsable(imageList):
	#Reading size also forces lazy file-backed images to expose failed decoding.
	return bool(imageList) and all(image != None and image.size[0] > 0 and image.size[1] > 0 and image.has_data for image in imageList)

# Measured top-mip RGBA8 preview values and image counts. Only uniform textures
# with identical layers qualify. Keep exact MDF paths, including game prefixes.
# Constant cube faces retain their count. A solid volume needs one 2D preview.
SYSTEM_NULL_TEXTURES = {
	'_chainsaw/mastermaterial/textures/nullatod':((255, 255, 255, 0),1),
	'_chainsaw/mastermaterial/textures/nullbasemetallic':((255, 255, 255, 0),1),
	'_chainsaw/mastermaterial/textures/nullbasemsc_alb':((255, 255, 255, 255),1),
	'_chainsaw/mastermaterial/textures/nullblack_128':((0, 0, 0, 255),1),
	'_chainsaw/mastermaterial/textures/nullblack_256':((0, 0, 0, 255),1),
	'_chainsaw/mastermaterial/textures/nullblack_64':((0, 0, 0, 255),1),
	'_chainsaw/mastermaterial/textures/nullblack_msk4':((0, 0, 0, 3),1),
	'_chainsaw/mastermaterial/textures/nullgray':((128, 128, 128, 255),1),
	'_chainsaw/mastermaterial/textures/nullgray_64':((128, 128, 128, 255),1),
	'_chainsaw/mastermaterial/textures/nullgray_msk4':((128, 128, 128, 127),1),
	'_chainsaw/mastermaterial/textures/nullgray_tu1':((128, 128, 128, 255),1),
	'_chainsaw/mastermaterial/textures/nullgrayarray':((128, 128, 128, 128),1),
	'_chainsaw/mastermaterial/textures/nullstitch':((127, 126, 0, 0),2),
	'_chainsaw/mastermaterial/textures/nullstitch0':((127, 126, 0, 0),1),
	'_chainsaw/mastermaterial/textures/nullwhite_1024':((255, 255, 255, 255),1),
	'_chainsaw/mastermaterial/textures/nullwhite_128':((255, 255, 255, 255),1),
	'_chainsaw/mastermaterial/textures/nullwhite_256':((255, 255, 255, 255),1),
	'_chainsaw/mastermaterial/textures/nullwhite_64':((255, 255, 255, 255),1),
	'_chainsaw/mastermaterial/textures/nullwhitearray':((255, 255, 255, 255),1),
	'_chainsaw/mastermaterial/textures/nullwhiteblack':((255, 255, 255, 0),1),
	'_chainsaw/mastermaterial/textures/nullwrinklenormalmap':((128, 129, 255, 0),1),
	'_chainsaw/postprocess/light/projection/nullblack':((0, 0, 0, 255),1),
	'_chainsaw/postprocess/light/projection/nullwhite':((255, 255, 255, 255),1),
	'_chainsaw/test/escapeonline/systems/rendering/nullwhite':((255, 255, 255, 255),1),
	'_chainsaw/vfx/recordsystem/recordtexture/basetextures/null_black_msk4':((0, 0, 0, 0),1),
	'_develop/personal/environment/kanematsu/textures/null/nullhako_nrro':((254, 138, 255, 126),1),
	'_develop/personal/environment/kanematsu/textures/null/nullhako_rgh':((255, 0, 0, 255),1),
	'art/library/flowmap/001/capcom/cc_flow_null_04_msk3':((129, 255, 255, 255),1),
	'art/library/light/lightpostlibrary/lp_assets/texture/check/lp_nullblack':((0, 0, 0, 255),1),
	'art/library/light/lightpostlibrary/lp_assets/texture/check/lp_nullcolorgray':((117, 117, 117, 255),1),
	'art/library/light/lightpostlibrary/lp_assets/texture/check/lp_nullcolorgreen':((0, 255, 0, 255),1),
	'art/library/light/lightpostlibrary/lp_assets/texture/check/lp_nullcolorred':((255, 0, 0, 255),1),
	'art/library/light/lightpostlibrary/lp_assets/texture/check/lp_nullgray':((129, 128, 129, 255),1),
	'art/library/light/lightpostlibrary/lp_assets/texture/check/lp_nullnormal':((127, 127, 254, 0),1),
	'art/library/light/lightpostlibrary/lp_assets/texture/check/lp_nullwhite':((255, 255, 255, 255),1),
	'art/model/character/ch00/commontextures/null_face_nrm':((127, 127, 254, 0),1),
	'art/model/character/ch00/commontextures/null_face_nrro':((255, 116, 255, 127),1),
	'art/model/character/ch00/commontextures/null_face_rgh':((255, 0, 0, 255),1),
	'art/model/character/ch02/commontextures/common/null_green':((0, 255, 0, 255),1),
	'art/model/character/ch02/commontextures/common/null_red':((255, 0, 0, 255),1),
	'art/stage/common/env_nullblue_msk3':((0, 0, 255, 255),1),
	'art/stage/common/env_nullgreen_msk3':((0, 255, 0, 255),1),
	'art/stage/common/env_nullpink_msk3':((255, 0, 255, 255),1),
	'art/stage/common/env_nullwhite_msk3':((255, 255, 255, 255),1),
	'art/stage/common/env_nullyellow_msk3':((255, 255, 0, 255),1),
	'art/stage/common/nullred':((255, 0, 0, 255),1),
	'art/stage/st103/st103_a00/textures/st103_river_null_flowmap_msk3':((126, 0, 0, 255),1),
	'art/stage/st202/st202_000/textures/nullnormal_nrm':((127, 127, 254, 0),1),
	'art/vfx/texture/enemy/scar/11_em_scar_atlas_null':((255, 255, 255, 0),6),
	'character/ch/ch00/0020/null_black_msk4':((0, 0, 0, 0),1),
	'mastermaterial/textures/null_albd':((255, 255, 255, 0),1),
	'mastermaterial/textures/null_fur_up_msk3':((129, 255, 129, 255),1),
	'mastermaterial/textures/null_nrro':((123, 128, 255, 127),1),
	'mastermaterial/textures/null_nrrt':((123, 128, 0, 127),1),
	'mastermaterial/textures/nullblack_alpha_msk4':((0, 0, 0, 0),1),
	'mastermaterial/textures/nullfurvelocity':((0, 0, 0, 0),1),
	'mastermaterial/textures/nullgray_srgb_alb':((129, 128, 129, 255),1),
	'mastermaterial/textures/nullmsk1':((255, 0, 0, 255),1),
	'mastermaterial/textures/texturearray/nullatos_array':((255, 0, 255, 255),2),
	'mastermaterial/textures/texturearray/nullgray_array':((129, 128, 129, 255),2),
	'mastermaterial/textures/texturearray/nullnrro_array':((128, 127, 255, 127),2),
	'mastermaterial/textures/texturearray/nullwhite_array':((255, 255, 255, 255),2),
	'materialshader/texture/null_detaillayermask_msk4':((0, 0, 0, 0),1),
	'materialshader/texture/nulltexture/null_allblack':((0, 0, 0, 0),1),
	'materialshader/texture/nulltexture/null_cvt':((255, 0, 0, 255),1),
	'materialshader/texture/nulltexture/null_fur_up_msk3':((129, 255, 129, 255),1),
	'materialshader/texture/nulltexture/null_nrrc':((128, 128, 255, 128),1),
	'materialshader/texture/nulltexture/null_nrro':((128, 128, 255, 127),1),
	'materialshader/texture/nulltexture/null_nrrt':((128, 128, 0, 127),1),
	'materialshader/texture/nulltexture/null_stcf':((255, 255, 255, 255),1),
	'materialshader/texture/nulltexture/null_stcm':((255, 255, 255, 255),1),
	'materialshader/texture/nulltexture/nullblack_alpha_msk4':((0, 0, 0, 0),1),
	'materialshader/texture/nulltexture/nullgray_albd':((120, 120, 120, 83),1),
	'materialshader/texture/nulltexture/nullgray_srgb_alb':((129, 128, 129, 255),1),
	'materialshader/texture/nulltexture/nullrcto':((126, 255, 255, 255),1),
	'materialshader/textures/nullanisoflow':((127, 255, 127, 255),1),
	'materialshader/textures/nullbasemetallic':((255, 255, 255, 0),1),
	'materialshader/textures/nullblack_1024':((0, 0, 0, 255),1),
	'materialshader/textures/nullblack_128':((0, 0, 0, 255),1),
	'materialshader/textures/nullblack_64':((0, 0, 0, 255),1),
	'materialshader/textures/nullblack_msk4':((0, 0, 0, 0),1),
	'materialshader/textures/nullgray_256':((128, 128, 128, 255),1),
	'materialshader/textures/nullgray_512':((128, 128, 128, 255),1),
	'materialshader/textures/nullgray_64':((128, 128, 128, 255),1),
	'materialshader/textures/nullgray_msk4':((128, 128, 128, 127),1),
	'materialshader/textures/nullnormalblack':((128, 129, 255, 0),1),
	'materialshader/textures/nullwhite_128':((255, 255, 255, 255),1),
	'materialshader/textures/nullwhite_2048':((255, 255, 255, 255),1),
	'materialshader/textures/nullwhite_256':((255, 255, 255, 255),1),
	'materialshader/textures/nullwhite_4096':((255, 255, 255, 255),1),
	'materialshader/textures/nullwhite_512':((255, 255, 255, 255),1),
	'materialshader/textures/nullwhite_64':((255, 255, 255, 255),1),
	'materialshader/textures/nullwhite_8192':((255, 255, 255, 255),1),
	'materialshader/textures/nullwhiteblack':((255, 255, 255, 0),1),
	'systems/develop/ecotope/common/nullwhite_png':((255, 255, 255, 255),1),
	'systems/develop/ecotope/common/nullwhite_rgba16float':((255, 255, 255, 255),1),
	'systems/rendering/nullatos':((255, 0, 255, 255),1),
	'systems/rendering/nullblack':((0, 0, 0, 255),1),
	'systems/rendering/nullblack3d':((0, 0, 0, 255),1),
	'systems/rendering/nullblackcubemap':((0, 0, 0, 255),6),
	'systems/rendering/nullgray':((129, 128, 129, 255),1),
	'systems/rendering/nulllightmap':((0, 0, 0, 255),4),
	'systems/rendering/nullnormal':((127, 127, 254, 0),1),
	'systems/rendering/nullnormalroughness':((128, 128, 255, 128),1),
	'systems/rendering/nullnormalroughnessocclusion':((128, 127, 255, 127),1),
	'systems/rendering/nullwhite':((255, 255, 255, 255),1),
	'systems/rendering/nullwhitecubemap':((255, 255, 255, 255),6),
	'vfx/texture/tex_other/nullas_atos':((0, 255, 0, 255),1),
	'vfx/texture/tex_other/nullblack_msk4':((0, 0, 0, 0),1),
	'vfx/texture/tex_other/nullwhite_msk4':((255, 255, 255, 255),1),
}

# Same logical path, different BC rounding in these games.
_NULL_OVERRIDES = {
	'MHR':{
		'systems/rendering/nullgray':((128, 128, 128, 255),1),
		'systems/rendering/nullnormal':((127, 126, 255, 0),1),
		'systems/rendering/nullnormalroughness':((128, 128, 254, 128),1),
		'systems/rendering/nullnormalroughnessocclusion':((127, 127, 255, 127),1),
	},
	'RE4':{
		'systems/rendering/nullgray':((128, 128, 128, 255),1),
		'systems/rendering/nullnormal':((127, 126, 255, 0),1),
		'systems/rendering/nullnormalroughness':((128, 128, 254, 128),1),
		'systems/rendering/nullnormalroughnessocclusion':((127, 127, 255, 127),1),
	},
	'RE9':{
		'systems/rendering/nullgray':((128, 128, 128, 255),1),
		'systems/rendering/nullnormalroughness':((128, 128, 254, 128),1),
		'systems/rendering/nullnormalroughnessocclusion':((127, 127, 255, 127),1),
	},
}
_NULL_OVERRIDES["MHRSB"] = _NULL_OVERRIDES["MHR"]

#Slot -> the null vanilla MDFs bind when the slot is unused: the most common null per slot across
#all 11701 vanilla .mdf2.45 (>= 3 uses, >= half of that slot's null bindings, measured nulls only).
#A missing slot texture previews as switched off instead of blanking the whole material.
_MHWILDS_SLOT_NULLS = {
	'systems/rendering/nullgray':('BaseAlphaMap','BaseDielectricMap','BaseDielectricMap_Age','BaseMap_FaceBlend',
		'Detail_ALBD_A','Detail_ALBD_B','Detail_ALBD_G','Detail_ALBD_R','Detail_ALBD_TriPlanar','Detail_ALBD_TriPlanar_Top',
		'Fixed_AlphaMap','FlowMap','GradientMap','GroundNoiseMap','HairOverMap','MultiBlend_ALBDMap','SkinMap','ToonFakeSphereMap'),
	'systems/rendering/nullnormalroughnessocclusion':('Blend_NRRO_ch90_156','Detail_NRRH_A','Detail_NRRH_B','Detail_NRRH_G','Detail_NRRH_R',
		'Detail_NRRH_TriPlanar','Detail_NRRH_TriPlanar_Top','NROMap_Age','NROMap_Detail','NROMap_FaceBlend','NormalRoughnessHeightMap','NormalRoughnessOcclusionMap'),
	'systems/rendering/nullnormal':('BlendNormalMap','DetailNormalMap','Flowmap','FurFlowMap','MeganeRimMap','MultiBlend_NRMMap','NoiseMap','NormalMap',
		'PaintMap_A','PaintMap_B','PaintMap_C','VAT_UV','VectorEmitMap','ch90_155_BlendNormalMap'),
	'systems/rendering/nullwhite':('AlphaMap','BaseMap','ColorLayer_DetailMaskMap','DynamicTransparentHDR','GpuWind_MaskMap','GrassFall_MaskMap',
		'Hair_Height_SpecMask_Shift_Map','MaskMap','MaskMap_2nd_Color','MetalMap','RoughnessMap','SecondaryEmissiveMap','Top_MaskMap','ch90_164_5000_MaskMap'),
	'systems/rendering/nullblack':('AttributeMap','Blend_ALBA_ch90_156','DisplacementMap','FallMap','FoamMap','HeightMap','LightMap','LocalNormalMap','LocalPosMap',
		'OIL01_Map','OIL02_Map','Oil_MaskMap','RGBA_Emit_MaskMap','RenderTargetTexture_2','Scene_HeightMap','SelfWind_MaskMap','Wave_Mask','YPos_MaskMap','ch90_100_5100_DispMap'),
	'mastermaterial/textures/nullblack_alpha_msk4':('ColorLayer_MaskMap','DetailMaskMap','EmissiveMap','FakeSphere_ALBAMap','FxMap','VFX_Texture2D'),
	'systems/rendering/nullatos':('AlphaTranslucentOcclusionSSSMap',),
	'mastermaterial/textures/null_fur_up_msk3':('HairFlowMap',),
}
MHWILDS_SLOT_NULL_TEXTURES = {slot:null for null,slots in _MHWILDS_SLOT_NULLS.items() for slot in slots}
#Strand pattern of shell fur: a flat null makes every shell opaque, so it is never substituted.
#Its absence only skips the fur surface; the rest of the material still previews.
MHWILDS_FUR_NOISE_MISSING_KEY = "re_mdf_preview_fur_noise_missing"

def getSystemNullTextureImages(texturePath,textureType,outputPath,gameName):
	key = texturePath.replace("\\","/").replace("@","").lower()
	key = re.sub(r"\.tex(?:\.\d+)?$","",key)
	overrides = _NULL_OVERRIDES.get(gameName,{})
	entry = overrides.get(key,SYSTEM_NULL_TEXTURES.get(key))
	if entry == None:
		return None
	rgba,layerCount = entry
	colorSpace = "sRGB" if textureType in albedoTypeSet or textureType == "MultiBlend_ALBDMap" or "alb" in outputPath.rsplit("_",1)[-1].lower() else "Non-Color"
	images = []
	for layer in range(layerCount):
		variant = gameName if key in overrides else "MHWILDS"
		cacheKey = f"{variant}:{key}:{colorSpace}:{layer}"
		#Separate data/color consumers so addImageNode cannot change a shared image's interpretation.
		image = next((image for image in bpy.data.images if image.get("re_mdf_null_fallback_key") == cacheKey and textureImagesUsable([image])),None)
		if image == None:
			image = bpy.data.images.new(name=f"RE Null {key.rsplit('/',1)[-1]} {layer}",width=1,height=1,alpha=True)
			image.alpha_mode = "CHANNEL_PACKED"
			image.colorspace_settings.name = colorSpace
			image.generated_color = tuple(component/255.0 for component in rgba)
			image["re_mdf_null_fallback_key"] = cacheKey
			image.update()
		images.append(image)
	return images

def buildMissingTextureMaterial(blenderMaterial,missingTextures):
	#Keep the linked material identity and MDF bindings; only replace its preview.
	nodeTree = blenderMaterial.node_tree
	nodeTree.nodes.clear()
	output = nodeTree.nodes.new('ShaderNodeOutputMaterial')
	output.location = (300,0)
	shader = nodeTree.nodes.new('ShaderNodeBsdfPrincipled')
	shader.name = "RE Missing Texture Fallback"
	shader.label = "Missing texture - neutral preview"
	shader.inputs["Base Color"].default_value = (0.5,0.5,0.5,1.0)
	shader.inputs["Metallic"].default_value = 0.0
	shader.inputs["Roughness"].default_value = 0.5
	shader.inputs["Alpha"].default_value = 1.0
	nodeTree.links.new(shader.outputs["BSDF"],output.inputs["Surface"])
	blenderMaterial.use_backface_culling = False
	blenderMaterial["re_mdf_preview_missing_textures"] = json.dumps(missingTextures,ensure_ascii=False)
	raiseWarning(f"Material {blenderMaterial.name}: using a neutral preview because {len(missingTextures)} required texture binding(s) could not be loaded. See re_mdf_preview_missing_textures on the material for paths.")

INVERTED_HULL_PREFILTER = 0.5#Max share of faces pointing away from the mesh center
INVERTED_HULL_SAMPLES = 200
INVERTED_HULL_MATCH = 0.6#Min share of sampled faces lying just outside another surface and facing against it
INVERTED_HULL_GAP = 0.05#Max hull offset, relative to the hull's bounding box diagonal

def isInvertedHull(obj,treeCache):
	#Inverted hull outline: a slightly inflated copy of a surface with its faces flipped. The game culls back faces,
	#so only the silhouette rim shows; without culling the shell covers the surface it outlines.
	import numpy as np
	from mathutils.bvhtree import BVHTree
	mesh = obj.data
	count = len(mesh.polygons)
	if count < 16:
		return False
	normals = np.empty(count*3,np.float32)
	centers = np.empty(count*3,np.float32)
	mesh.polygons.foreach_get("normal",normals)
	mesh.polygons.foreach_get("center",centers)
	normals,centers = normals.reshape(-1,3),centers.reshape(-1,3)
	#Cheap filter first: a hull around a mostly convex surface has most faces pointing inward
	if (((centers - centers.mean(0))*normals).sum(1) > 0).mean() > INVERTED_HULL_PREFILTER:
		return False
	others = [other for collection in obj.users_collection for other in collection.objects if other.type == "MESH" and other != obj]
	if not others:
		return False
	#Rest-pose trees in each object's local space; deform=False skips the armature
	depsgraph = bpy.context.evaluated_depsgraph_get()
	targets = []
	for other in others:
		if other not in treeCache:
			treeCache[other] = BVHTree.FromObject(other,depsgraph,deform = False)
		world = other.matrix_world
		targets.append((treeCache[other],world,world.inverted_safe(),world.to_3x3().inverted_safe().transposed()))
	matrix = obj.matrix_world
	normalMatrix = matrix.to_3x3().inverted_safe().transposed()
	corners = np.array([tuple(matrix @ Vector(corner)) for corner in obj.bound_box])
	gap = INVERTED_HULL_GAP*float(np.linalg.norm(np.ptp(corners,0)))
	step = max(1,count//INVERTED_HULL_SAMPLES)
	matches = samples = 0
	for index in range(0,count,step):
		center = matrix @ Vector(centers[index])
		normal = (normalMatrix @ Vector(normals[index])).normalized()
		samples += 1
		best = None
		for tree,world,inverse,worldNormal in targets:
			location,surfaceNormal,_,_ = tree.find_nearest(inverse @ center)
			if location == None:
				continue
			location = world @ location
			distance = (center - location).length
			if distance <= gap and (best == None or distance < best[0]):
				best = (distance,location,(worldNormal @ surfaceNormal).normalized())
		if best != None and normal.dot(best[2]) < -0.5 and (center - best[1]).dot(best[2]) >= 0.0:
			matches += 1
	return samples > 0 and matches/samples >= INVERTED_HULL_MATCH

def findInvertedHullMaterials(meshMaterialDict):
	materials = set(meshMaterialDict.values())
	found = set()
	treeCache = {}
	for obj in bpy.data.objects:
		if obj.type != "MESH":
			continue
		used = {slot.material for slot in obj.material_slots} & materials
		if used - found and isInvertedHull(obj,treeCache):
			found.update(used)
	return found

def isRE4RoughTransparent(matInfo):
	#Translucent materials of the Forward shading type, which is otherwise opaque
	return (matInfo["gameName"] == "RE4" and shadingTypeName("RE4",matInfo["shaderType"]) == "Forward"
		and matInfo["flags"].RoughTransparentEnable == 1 and "Alpha" in matInfo["mPropDict"])

def isRE9RoughTransparent(info):
	if info["gameName"] != "RE9" or shadingTypeName("RE9",info["shaderType"]) != "Forward" or not info["flags"].RoughTransparentEnable:
		return False
	props = info["mPropDict"]
	if info["masterPath"] == "materialshader/master/glass_roughtransparent.mmtr":
		return "Alpha" in props and props["Alpha"].paramCount == 1
	return (info["masterPath"] == "materialshader/dimcirui/re9_liltoon_transparentdepth.mmtr"
		and "BaseColor" in props and props["BaseColor"].paramCount == 4 and "Alpha" not in props)


def importMDF(mdfFile,meshMaterialDict,loadUnusedTextures,loadUnusedProps,useBackfaceCulling,reloadCachedTextures,chunkPath = "",gameName = None,arrangeNodes = False):
	from .re_mdf_param_profiles import normalizeMaster
	from .blender_re_packed import RE4_ENV, environment_ao, add_backlighting, hair_opacity
	TEXTURE_CACHE_DIR = bpy.context.preferences.addons[ADDON_NAME].preferences.textureCachePath
	USE_DDS = bpy.context.preferences.addons[ADDON_NAME].preferences.useDDS == True and bpy.app.version >= (4,2,0)
	
	inErrorState = False
	
	
	loadedImageDict = dict()
	errorFileSet = set()
	conversionErrors = {}
	mdfVersion = mdfFile.fileVersion
	if gameName == None:
		gameName = getMDFVersionToGameName(mdfVersion)
	mdfMaterialDict = mdfFile.getMaterialDict()
	#if not os.path.isdir(chunkPath):
		#raiseWarning("Natives path not found, can't import textures")
		#raise Exception
	
	chunkPathList = [chunkPath]
	chunkPathList.extend(getChunkPathList(gameName))
	if bpy.context.preferences.addons[ADDON_NAME].preferences.saveChunkPaths == True:
		if ("re_chunk_000" in chunkPath or "re_dlc_stm" in chunkPath) and not (len(chunkPathList) > 1 and chunkPath in chunkPathList[1::]) and gameName != -1:	 
			addChunkPath(chunkPath,gameName)
	#print(chunkPathList)
	texConv = Texconv()
	#Outline shells need culling to look right, so they get it even with the culling option off
	invertedHullMaterials = findInvertedHullMaterials(meshMaterialDict)

	for materialName in meshMaterialDict.keys():
		#print(materialName)
		blenderMaterial = meshMaterialDict[materialName]
		blenderMaterial.use_nodes = True
		blenderMaterial.blend_method = "HASHED"#Blender 4.2 removed clip and opaque blend options, so everything has to be hash or blend
		if bpy.app.version < (4,2,0):
			blenderMaterial.shadow_method = "HASHED"
		blenderMaterial.node_tree.nodes.clear()
		for diagnosticKey in ("re_mdf_preview_missing_textures","re_mdf_preview_null_fallbacks","re_mdf_skin_preview",MHWILDS_FUR_NOISE_MISSING_KEY):
			if diagnosticKey in blenderMaterial:
				del blenderMaterial[diagnosticKey]
		mdfMaterial = mdfMaterialDict.get(materialName,None)
		textureNodeInfoList = []
		missingPreviewTextures = []
		nullPreviewTextures = []
		if mdfMaterial != None:
			rememberMaterialPreview(blenderMaterial,mdfMaterial,mdfVersion,gameName,chunkPath,loadUnusedTextures,loadUnusedProps,useBackfaceCulling,arrangeNodes)
			flagView = MDFFlagView(mdfMaterial.flags.asInt32,mdfMaterial.flagsB.asInt32,mdfVersion)
			hasAlpha = flagView.BaseAlphaTestEnable or flagView.AlphaTestEnable or flagView.AlphaMaskUsed
			if mdfMaterial.ver32Unkn0 == 1:
				hasAlpha = True
			hasVertexColor = False
			masterPath = normalizeMaster(mdfMaterial.mmtrPath)
			envAO = gameName == "RE4" and masterPath == RE4_ENV
			#Get paths/convert textures
			#Detect albedo texture if one isn't found by the type name
			detectedAlbedo = False
			for textureEntry in mdfMaterial.textureList:
				if textureEntry.textureType in albedoTypeSet:
					detectedAlbedo = True
					break
				
			for textureEntry in mdfMaterial.textureList:
				textureType = textureEntry.textureType
				texture = textureEntry.texturePath
				autoDetectedAlbedo = False
				if not detectedAlbedo:
					if "_ALB" in texture:
						autoDetectedAlbedo = True
						detectedAlbedo = True
				isUsedTexture = textureType in usedTextureSet or (envAO and textureType == "OcclusionMap")
				isFurPattern = False
				if textureType in ("FurFlowMap","FurNoiseMap") and gameName in ("MHWILDS","ONIWOTS"):
					isUsedTexture = is_noise_fur(gameName,mdfMaterial.getPropertyDict())
					isFurPattern = textureType == "FurNoiseMap"
				elif is_strand_fur(gameName,mdfMaterial.getPropertyDict()):
					strandNeeded = strand_texture_needed(textureType,mdfMaterial.getPropertyDict())
					if strandNeeded != None:
						isUsedTexture = strandNeeded
						isFurPattern = textureType == "FurDetailMap"
				if gameName == "MHWILDS":#Some MH Wilds slots only matter when the material turns their feature on
					featureNeeded = mhWildsTextureNeeded(textureType,mdfMaterial.getPropertyDict())
					if featureNeeded != None:
						isUsedTexture = featureNeeded
				if loadUnusedTextures or isUsedTexture or autoDetectedAlbedo:
					#Reset for every binding, including repeated unresolved paths.
					imageList = [None]
					baseTexturePath = texture.replace("@","").replace(".tex","").replace('/',os.sep)
					outputPath = os.path.join(TEXTURE_CACHE_DIR,baseTexturePath+".png")
					
					texPath = getTexPath(baseTexturePath,chunkPathList,mdfVersion,gameName)
					
					if texPath != None:
						if texPath not in loadedImageDict:
							try:
								imageList = loadTex(texPath,outputPath,texConv,reloadCachedTextures,USE_DDS)
								if not textureImagesUsable(imageList):
									raise ValueError("Texture loading returned no usable image data (possibly an incomplete array)")
							except Exception as err:
								imageList = [None]
								conversionErrors[texPath] = str(err)
							loadedImageDict[texPath] = imageList
						else:
							imageList = loadedImageDict[texPath]
					if not textureImagesUsable(imageList):
						nullImages = getSystemNullTextureImages(texture,textureType,outputPath,gameName)
						if nullImages != None:
							imageList = nullImages
							nullPreviewTextures.append({"slot":textureType,"path":texture})
					if not textureImagesUsable(imageList) and gameName == "MHWILDS" and textureType in MHWILDS_SLOT_NULL_TEXTURES:
						#Specific textures are not bundled: an unresolved one previews as its slot's vanilla null.
						slotNull = MHWILDS_SLOT_NULL_TEXTURES[textureType]
						nullImages = getSystemNullTextureImages(slotNull,textureType,outputPath,gameName)
						if nullImages != None:
							imageList = nullImages
							nullPreviewTextures.append({"slot":textureType,"path":texture,"fallback":slotNull})
					if not textureImagesUsable(imageList):
						imageList = [None]
						# Only warn after both exact-path and slot substitutions have failed.
						errorKey = texPath or texture
						if errorKey not in errorFileSet:
							errorFileSet.add(errorKey)
							if texPath in conversionErrors:
								raiseWarning(f"An error occurred while attempting to convert {texPath} - {conversionErrors[texPath]}")
							else:
								raiseWarning(f"Could not find texture: {texture}, skipping...")
						#Loading unused/disabled slots for inspection must not blank a valid preview.
						if isFurPattern:
							if isUsedTexture:
								blenderMaterial[MHWILDS_FUR_NOISE_MISSING_KEY] = texture
						elif isUsedTexture or autoDetectedAlbedo:
							missingPreviewTextures.append({"slot":textureType,"path":texture,"resolved_path":texPath})
					#if os.path.exists(outputPath):
						#Determine what node to create for this texture
					
					if textureType in albedoVertexColorTypeSet or textureType in normalVertexColorTypeSet:
						hasVertexColor = True
					if textureType in albedoTypeSet:
						if textureType == "BaseDielectricMap" or textureType == "BaseDielectricMapBase":
							textureNodeInfoList.append(("ALBD",textureType,imageList,outputPath))
						elif textureType == "BaseMetalMap" or textureType == "BaseMetalMapArray":
							textureNodeInfoList.append(("ALBM",textureType,imageList,outputPath))
						elif textureType == "BaseAlphaMap":
							textureNodeInfoList.append(("ALBA",textureType,imageList,outputPath))
							
							#hasAlpha = True
							#Capcom uses this type for things other than alpha :/
						else:
							textureNodeInfoList.append(("ALB",textureType,imageList,outputPath))
						detectedAlbedo = True
					elif textureType in normalTypeSet:
						if textureType == "NormalRoughnessMap":
							textureNodeInfoList.append(("NRMR",textureType,imageList,outputPath))
						elif textureType in NRRTTypes:
							textureNodeInfoList.append(("NRRT",textureType,imageList,outputPath))
						elif textureType == "NRMR_NRRTMap":
							
							if "_nrrt" in baseTexturePath.lower():
								textureNodeInfoList.append(("NRRT",textureType,imageList,outputPath))
							else:
								textureNodeInfoList.append(("NRMR",textureType,imageList,outputPath))
						elif textureType == "NormalMap":
							textureNodeInfoList.append(("NRM",textureType,imageList,outputPath))
						else:
							textureNodeInfoList.append(("NRMR",textureType,imageList,outputPath))
						detectedNormal = True
					elif textureType in alphaTypeSet:
						textureNodeInfoList.append(("ALP",textureType,imageList,outputPath))
						hasAlpha = True
					elif textureType in cmmTypeSet:
						textureNodeInfoList.append(("CMM",textureType,imageList,outputPath))
					elif textureType in cmaskTypeSet:
						textureNodeInfoList.append(("CMASK",textureType,imageList,outputPath))
					elif textureType in emissionTypeSet:
						textureNodeInfoList.append(("EMI",textureType,imageList,outputPath))
					elif textureType in NAMTypes:
						textureNodeInfoList.append(("NAM",textureType,imageList,outputPath))
					elif textureType in ATOSTypes:
						textureNodeInfoList.append(("ATOS",textureType,imageList,outputPath))
					
					elif textureType in OCTDTypes:
						textureNodeInfoList.append(("OCTD",textureType,imageList,outputPath))
					elif textureType in SCOTTypes:
						textureNodeInfoList.append(("SCOT",textureType,imageList,outputPath))
						
					
					elif autoDetectedAlbedo:
						textureNodeInfoList.append(("ALB",textureType,imageList,outputPath))
					
					
					elif textureType == "MaskMap" and gameName == "ONI2" and "srm_msk3" in baseTexturePath.lower():
						textureNodeInfoList.append(("SRM",textureType,imageList,outputPath))
					else:
						textureNodeInfoList.append(("UNKN",textureType,imageList,outputPath))
						#print(os.path.join(chunkPath,nativesRoot,baseTexturePath+".tex"+textureVersion))
		
			if nullPreviewTextures:
				blenderMaterial["re_mdf_preview_null_fallbacks"] = json.dumps(nullPreviewTextures,ensure_ascii=False)
			if missingPreviewTextures:
				buildMissingTextureMaterial(blenderMaterial,missingPreviewTextures)
				continue
			nodeMaterialOutput = blenderMaterial.node_tree.nodes.new('ShaderNodeOutputMaterial')
			nodeMaterialOutput.location = (800,0)
			#if materialLoadLevel == "1":
					#nodeBSDF = blenderMaterial.node_tree.nodes.new('ShaderNodeBsdfDiffuse')
			#else:
			nodeBSDF = blenderMaterial.node_tree.nodes.new('ShaderNodeBsdfPrincipled')
			
			nodeBSDF.location = (400,0)
			blenderMaterial.node_tree.links.new(nodeBSDF.outputs[0],nodeMaterialOutput.inputs[0])
			currentYPos = 800
			
			
			currentXPos = -1900
			currentPropPos = [-2200,2000]
			if arrangeNodes:
				currentPropPos = [-3000,2000]
				currentXPos = -2000
			matInfo = {
				"mdfMaterial":mdfMaterial,
				"chunkPathList":chunkPathList,
				"masterPath":masterPath,
				"mmtrName":os.path.split(mdfMaterial.mmtrPath.lower())[1],
				"flags":flagView,
				"textureNodeDict":{},
				"mPropDict":mdfMaterial.getPropertyDict(),
				"currentPropPos":currentPropPos,
				"blenderMaterial":blenderMaterial,
				"albedoNodeLayerGroup":dynamicColorMixLayerNodeGroup(blenderMaterial.node_tree),
				"normalNodeLayerGroup":dynamicColorMixLayerNodeGroup(blenderMaterial.node_tree),
				"roughnessNodeLayerGroup":dynamicColorMixLayerNodeGroup(blenderMaterial.node_tree),
				"metallicNodeLayerGroup":dynamicColorMixLayerNodeGroup(blenderMaterial.node_tree),
				"emissionColorNodeLayerGroup":dynamicColorMixLayerNodeGroup(blenderMaterial.node_tree),
				"emissionStrengthNodeLayerGroup":dynamicColorMixLayerNodeGroup(blenderMaterial.node_tree),
				"cavityNodeLayerGroup":dynamicColorMixLayerNodeGroup(blenderMaterial.node_tree),
				"aoNodeLayerGroup":dynamicColorMixLayerNodeGroup(blenderMaterial.node_tree),
				"alphaSocket":None,
				"translucentSocket":None,
				"subsurfaceSocket":None,
				"sheenSocket":None,
				"detailColorSocket":None,
				"detailNormalSocket":None,
				"detailRoughnessSocket":None,
				"detailMetallicSocket":None,
				"anisoSocket":None,#Not implemented yet
				"isDielectric":False,
				"isNRRT":False,
				"disableAO":False,
				"disableShadowCast":False,
				"isMaskAlphaMMTR": os.path.split(mdfMaterial.mmtrPath)[1].lower() in maskAlphaMMTRSet,
				"isAlphaBlend":False,
				"shaderType":mdfMaterial.shaderType,
				"currentShaderOutput":nodeBSDF.outputs["BSDF"],
				"gameName":gameName,
				}
			#print(gameName)
			nodes = blenderMaterial.node_tree.nodes
			links = blenderMaterial.node_tree.links
			nodeTree = blenderMaterial.node_tree
			
			UVMap1Node = nodes.new("ShaderNodeUVMap")
			UVMap1Node.name = "UVMap1Node"
			UVMap1Node.location = (-800,900)
			UVMap1Node.uv_map = "UVMap0"
			
			UVMap2Node = nodes.new("ShaderNodeUVMap")
			UVMap2Node.name = "UVMap2Node"
			UVMap2Node.location = (-800,600)
			UVMap2Node.uv_map = "UVMap1"
			
			blenderMaterial.use_backface_culling = (useBackfaceCulling or blenderMaterial in invertedHullMaterials) and not (matInfo["flags"].BaseTwoSideEnable == 1 or matInfo["flags"].TwoSideEnable == 1)
			
			arrayImageNodeList = []
			
			if isAlphaBlendShadingType(gameName,matInfo["shaderType"]):
				matInfo["isAlphaBlend"] = True
				if bpy.app.version < (4,2,0):
					blenderMaterial.shadow_method = "NONE"
			elif matInfo["mmtrName"] == "env_decal.mmtr":
				matInfo["isAlphaBlend"] = True
			elif isRE4RoughTransparent(matInfo) or isRE9RoughTransparent(matInfo):
				matInfo["isAlphaBlend"] = True
				#The material writes its own depth, the game draws only the nearest layer
				if "transparentdepth" in matInfo["mmtrName"] and hasattr(blenderMaterial,"use_transparency_overlap"):
					blenderMaterial.use_transparency_overlap = False
			
			
			
					
			for (_,textureType,imageList,texturePath) in textureNodeInfoList:
				try:
					newNode = addImageNode(blenderMaterial.node_tree,textureType,imageList,texturePath,(currentXPos,currentYPos))
					currentYPos += 350
					#print(newNode)
	
					matInfo["textureNodeDict"][textureType] = newNode
					
					if newNode.bl_idname == "ShaderNodeGroup":
						
						if newNode.node_tree.name == "ImagePassThroughNodeGroup":
							arrayImageNodeList.append(newNode.name)
					
				except Exception as err:
					raiseWarning(f"Failed to create {textureType} node on {materialName}: {str(err)}")
				
			
			try:
				for (nodeType,textureType,_,_) in textureNodeInfoList:
					#Loop through node list again once all image nodes are added
					if envAO and textureType == "OcclusionMap" and textureType in nodes and nodes[textureType].type == "TEX_IMAGE":
						environment_ao(blenderMaterial.node_tree, matInfo, nodes[textureType])
					elif nodeType != "UNKN" and textureType in nodes:
						addTextureNode(blenderMaterial.node_tree, nodeType, textureType, matInfo)
			except Exception as err:
				raiseWarning(f"Material Importing Failed ({str(materialName)}). Error During Texture Node Assignment.\nIf you're on the latest version of RE Mesh Editor, please report this error.")
				traceback.print_exception(type(err), err, err.__traceback__)
				inErrorState = True
			
			try:#Detect nodes for game specific setups
				if matInfo["gameName"] == "MHWILDS":
					addMHWildsBaseUVNodes(nodeTree,matInfo)
					addMHWildsAONodes(nodeTree,matInfo)
					addMHWildsSecondaryUVBlendNodes(nodeTree,matInfo)
					from .blender_nodes_re_mdf import addMHWildsUVTileNodes
					addMHWildsUVTileNodes(nodeTree,matInfo)
				
				
				#WILDS
				
				if isMHWildsSkinEdit(matInfo):
					addMHWildsSkinTintNodes(nodeTree,matInfo)
				elif "SkinMap" in matInfo["textureNodeDict"] and matInfo["gameName"] == "MHWILDS":
					skinMapNode = matInfo["textureNodeDict"]["SkinMap"]
					
					skinMappingGroupNode = getMHWildsSkinMappingNodeGroup(nodeTree)
					skinMappingGroupNode.location = skinMapNode.location - Vector((300,0))
					#nodeTree.links.new(UVMap1Node.outputs["UV"],skinMappingGroupNode.inputs["UV"])
					
					nodeTree.links.new(skinMappingGroupNode.outputs["Vector"],skinMapNode.inputs["Vector"])
					if "AddColorUV" in matInfo["mPropDict"] and "BaseDielectricMap" in matInfo["textureNodeDict"]:
						#SkinEdit PS #61 %185..%203: SkinMap is read at the constant UV AddColorUV.xy (D3D, V down)
						#color = lerp(base, 2*base*skin, saturate(BaseDielectricMap.A * 1.0234)), before ColorParam
						addColorUVNode = addPropertyNode(matInfo["mPropDict"]["AddColorUV"], matInfo["currentPropPos"], nodeTree)
						uvXNode = nodes.new("ShaderNodeMath")
						uvXNode.operation = "MULTIPLY"
						uvXNode.location = skinMappingGroupNode.location - Vector((200,0))
						links.new(addColorUVNode.outputs[0],uvXNode.inputs[0])
						uvXNode.inputs[1].default_value = 100.0
						links.new(uvXNode.outputs["Value"],skinMappingGroupNode.inputs["X"])
						uvYNode = nodes.new("ShaderNodeMath")
						uvYNode.operation = "MULTIPLY_ADD"
						uvYNode.location = skinMappingGroupNode.location - Vector((200,200))
						links.new(addColorUVNode.outputs[1],uvYNode.inputs[0])
						uvYNode.inputs[1].default_value = -100.0
						uvYNode.inputs[2].default_value = 100.0
						links.new(uvYNode.outputs["Value"],skinMappingGroupNode.inputs["Y"])
						if matInfo["albedoNodeLayerGroup"].currentOutSocket != None:
							skinScaleNode = nodes.new("ShaderNodeVectorMath")
							skinScaleNode.operation = "MULTIPLY"
							skinScaleNode.location = skinMapNode.location + Vector((300,0))
							links.new(matInfo["albedoNodeLayerGroup"].currentOutSocket,skinScaleNode.inputs[0])
							links.new(skinMapNode.outputs["Color"],skinScaleNode.inputs[1])
							skinDoubleNode = nodes.new("ShaderNodeVectorMath")
							skinDoubleNode.operation = "SCALE"
							skinDoubleNode.location = skinMapNode.location + Vector((500,0))
							links.new(skinScaleNode.outputs["Vector"],skinDoubleNode.inputs[0])
							skinDoubleNode.inputs["Scale"].default_value = 2.0
							skinMaskNode = nodes.new("ShaderNodeMath")
							skinMaskNode.operation = "MULTIPLY"
							skinMaskNode.use_clamp = True
							skinMaskNode.location = skinMapNode.location + Vector((500,-200))
							links.new(matInfo["textureNodeDict"]["BaseDielectricMap"].outputs["Alpha"],skinMaskNode.inputs[0])
							skinMaskNode.inputs[1].default_value = 1.0234
							matInfo["albedoNodeLayerGroup"].addMixLayer(skinDoubleNode.outputs["Vector"],factorOutSocket = skinMaskNode.outputs["Value"],mixType = "MIX")
					else:
					
						overlaySkinNode = nodes.new("ShaderNodeMixRGB")
						overlaySkinNode.location = skinMapNode.location + Vector((300,0))
						overlaySkinNode.blend_type = "OVERLAY"
						overlaySkinNode.inputs["Fac"].default_value = 1.0
						links.new(skinMapNode.outputs["Color"],overlaySkinNode.inputs["Color1"])
						if matInfo["albedoNodeLayerGroup"].currentOutSocket != None:
							links.new(matInfo["albedoNodeLayerGroup"].currentOutSocket,overlaySkinNode.inputs["Color2"])
							matInfo["albedoNodeLayerGroup"].currentOutSocket = overlaySkinNode.outputs["Color"]
						
						
						#matInfo["albedoNodeLayerGroup"].addMixLayer(skinMapNode.outputs["Color"],factorOutSocket = None,mixType = "OVERLAY",mixFactor = 1.0)
					
				if "HairOverMap" in matInfo["textureNodeDict"]:
					from .blender_mhwilds_hair import addHairOverNodes
					wildsHairOver = addHairOverNodes(nodeTree,matInfo,matInfo["textureNodeDict"]["HairOverMap"])
					if wildsHairOver != None:
						matInfo["albedoNodeLayerGroup"].addMixLayer(wildsHairOver,factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 1.0)
					else:
						nodeTree.links.new(UVMap2Node.outputs["UV"],matInfo["textureNodeDict"]["HairOverMap"].inputs["Vector"])
						useHairOverFactorSocket = None
						hairOverOutSocket = matInfo["textureNodeDict"]["HairOverMap"].outputs["Color"]
					
						if "UseHairOverMap" in matInfo["mPropDict"]:
							useHairOverFactorSocket = addPropertyNode(matInfo["mPropDict"]["UseHairOverMap"], matInfo["currentPropPos"], nodeTree).outputs["Value"]
						if "HairOverColorA" in matInfo["mPropDict"] and "HairOverColorB" in matInfo["mPropDict"]:
							hairOverANode = addPropertyNode(matInfo["mPropDict"]["HairOverColorA"], matInfo["currentPropPos"], nodeTree)
						
							hairOverBNode = addPropertyNode(matInfo["mPropDict"]["HairOverColorB"], matInfo["currentPropPos"], nodeTree)
						
						
							mixHairOverNode = nodes.new("ShaderNodeMixRGB")
							mixHairOverNode.location = matInfo["textureNodeDict"]["HairOverMap"].location + Vector((300,0))
							mixHairOverNode.blend_type = "MIX"
							#The input order may need to be swapped
							links.new(hairOverANode.outputs["Color"],mixHairOverNode.inputs["Color2"])
							links.new(hairOverBNode.outputs["Color"],mixHairOverNode.inputs["Color1"])
							links.new(matInfo["textureNodeDict"]["HairOverMap"].outputs["Alpha"],mixHairOverNode.inputs["Fac"])
						
							multHairOverNode = nodes.new("ShaderNodeMixRGB")
							multHairOverNode.location = mixHairOverNode.location + Vector((300,0))
							multHairOverNode.blend_type = "MULTIPLY"
							links.new(mixHairOverNode.outputs["Color"],multHairOverNode.inputs["Color1"])
							links.new(matInfo["textureNodeDict"]["HairOverMap"].outputs["Color"],multHairOverNode.inputs["Color2"])
							multHairOverNode.inputs["Fac"].default_value = 1.0
							hairOverOutSocket = multHairOverNode.outputs["Color"]
						#TODO Look into correct way to apply hair over, alpha is used to blend through two hairover colors, also input order may need to be changed. Alma's hair does not display correctly with inputs not swapped, but swapping causes issues on things without hairover.
						matInfo["albedoNodeLayerGroup"].addMixLayer(hairOverOutSocket,factorOutSocket = useHairOverFactorSocket,mixType = "MULTIPLY",mixFactor = 1.0,swapInputs = False)
				#Base layer overrides
				if "Roughness" in matInfo["mPropDict"]:
					roughnessNode = addPropertyNode(matInfo["mPropDict"]["Roughness"], matInfo["currentPropPos"], nodeTree)
					matInfo["roughnessNodeLayerGroup"].addMixLayer(roughnessNode.outputs["Value"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 1.0)
				elif "Roughness_Param" in matInfo["mPropDict"]:
					roughnessNode = addPropertyNode(matInfo["mPropDict"]["Roughness_Param"], matInfo["currentPropPos"], nodeTree)
					matInfo["roughnessNodeLayerGroup"].addMixLayer(roughnessNode.outputs["Value"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 1.0)
				elif "RoughnessParam" in matInfo["mPropDict"]:
					roughnessNode = addPropertyNode(matInfo["mPropDict"]["RoughnessParam"], matInfo["currentPropPos"], nodeTree)
					matInfo["roughnessNodeLayerGroup"].addMixLayer(roughnessNode.outputs["Value"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 1.0)
				
				
				
				
				
				#Tiling
				if "UV_Tiling" in matInfo["mPropDict"]:
					uvTilingNode = addPropertyNode(matInfo["mPropDict"]["UV_Tiling"], matInfo["currentPropPos"], nodeTree)
					
					uvMappingGroupNode = getDualUVMappingNodeGroup(nodeTree)
					uvMappingGroupNode.location = uvTilingNode.location + Vector((300,0))
					nodeTree.links.new(UVMap1Node.outputs["UV"],uvMappingGroupNode.inputs["UV1"])
					nodeTree.links.new(UVMap2Node.outputs["UV"],uvMappingGroupNode.inputs["UV2"])
					
					if "Value" in uvTilingNode.outputs:
						nodeTree.links.new(uvTilingNode.outputs["Value"],uvMappingGroupNode.inputs["Tiling"])
					else:#Vec4
						tilingScaleXYZNode = nodes.new("ShaderNodeCombineXYZ")
						tilingScaleXYZNode.location = uvTilingNode.location + Vector((600,0))
						links.new(uvTilingNode.outputs[0],tilingScaleXYZNode.inputs["X"])
						links.new(uvTilingNode.outputs[1],tilingScaleXYZNode.inputs["Y"])
						links.new(tilingScaleXYZNode.outputs["Vector"],uvMappingGroupNode.inputs["Tiling"])
					if "UV_Tiling_Offset" in matInfo["mPropDict"]:
						uvTilingLocationNode = addPropertyNode(matInfo["mPropDict"]["UV_Tiling_Offset"], matInfo["currentPropPos"], nodeTree)
						nodeTree.links.new(uvTilingLocationNode.outputs[0],uvMappingGroupNode.inputs["OffsetX"])
						nodeTree.links.new(uvTilingLocationNode.outputs[1],uvMappingGroupNode.inputs["OffsetY"])
					
					
					
					for textureType in baseUVTilingList:
						if textureType in nodeTree.nodes:
							links.new(uvMappingGroupNode.outputs["Vector"],nodeTree.nodes[textureType].inputs["Vector"])
				
				#Vertex Color Processing
				if hasVertexColor:
					vertexColorNode = nodes.new("ShaderNodeVertexColor")
					vertexColorNode.layer_name = "Col"
					vertexColorNode.location=(-400,0)
					vertexColorChannelSepNode = nodes.new("ShaderNodeSeparateColor")
					vertexColorNode.location=(-150,0)
					
					links.new(vertexColorNode.outputs["Color"],vertexColorChannelSepNode.inputs["Color"])
					if matInfo["albedoNodeLayerGroup"] != None:
						if "BaseDielectricMap_R" in matInfo["textureNodeDict"]:
							node = matInfo["textureNodeDict"]["BaseDielectricMap_R"]
							matInfo["albedoNodeLayerGroup"].addMixLayer(node.outputs["Color"],vertexColorChannelSepNode.outputs["Red"],mixType = "MIX")
							matInfo["metallicNodeLayerGroup"].addMixLayer(node.outputs["Alpha"],vertexColorChannelSepNode.outputs["Red"],mixType = "MIX")
						if "BaseDielectricMap_G" in matInfo["textureNodeDict"]:
							node = matInfo["textureNodeDict"]["BaseDielectricMap_G"]
							matInfo["albedoNodeLayerGroup"].addMixLayer(node.outputs["Color"],vertexColorChannelSepNode.outputs["Green"],mixType = "MIX")
							matInfo["metallicNodeLayerGroup"].addMixLayer(node.outputs["Alpha"],vertexColorChannelSepNode.outputs["Green"],mixType = "MIX")
						if "BaseDielectricMap_B" in matInfo["textureNodeDict"]:
							node = matInfo["textureNodeDict"]["BaseDielectricMap_B"]
							matInfo["albedoNodeLayerGroup"].addMixLayer(node.outputs["Color"],vertexColorChannelSepNode.outputs["Blue"],mixType = "MIX")
							matInfo["metallicNodeLayerGroup"].addMixLayer(node.outputs["Alpha"],vertexColorChannelSepNode.outputs["Blue"],mixType = "MIX")
					if matInfo["normalNodeLayerGroup"] != None:
						if "NormalRoughnessMap_R" in matInfo["textureNodeDict"]:
							node = matInfo["textureNodeDict"]["NormalRoughnessMap_R"]
							matInfo["normalNodeLayerGroup"].addMixLayer(node.outputs["Color"],vertexColorChannelSepNode.outputs["Red"],mixType = "MIX")
							matInfo["roughnessNodeLayerGroup"].addMixLayer(node.outputs["Alpha"],vertexColorChannelSepNode.outputs["Red"],mixType = "MIX")
						if "NormalRoughnessMap_G" in matInfo["textureNodeDict"]:
							node = matInfo["textureNodeDict"]["NormalRoughnessMap_G"]
							matInfo["normalNodeLayerGroup"].addMixLayer(node.outputs["Color"],vertexColorChannelSepNode.outputs["Green"],mixType = "MIX")
							matInfo["roughnessNodeLayerGroup"].addMixLayer(node.outputs["Alpha"],vertexColorChannelSepNode.outputs["Green"],mixType = "MIX")
						
						if "NormalRoughnessMap_B" in matInfo["textureNodeDict"]:
							node = matInfo["textureNodeDict"]["NormalRoughnessMap_B"]
							matInfo["normalNodeLayerGroup"].addMixLayer(node.outputs["Color"],vertexColorChannelSepNode.outputs["Blue"],mixType = "MIX")
							matInfo["roughnessNodeLayerGroup"].addMixLayer(node.outputs["Alpha"],vertexColorChannelSepNode.outputs["Blue"],mixType = "MIX")
				
				if "LayerMaskOcclusionMap" in matInfo["textureNodeDict"]:
					LYMONode = matInfo["textureNodeDict"]["LayerMaskOcclusionMap"]
					LYMOSepNode = nodes.new("ShaderNodeSeparateColor")
					LYMOSepNode.location = LYMONode.location + Vector((300,0))
					links.new(LYMONode.outputs["Color"],LYMOSepNode.inputs["Color"])
					matInfo["aoNodeLayerGroup"].addMixLayer(LYMONode.outputs["Alpha"],mixType = "MULTIPLY",mixFactor = 1.0)
					
					
					layerMaskUVMappingGroupNode =  getDualUVMappingNodeGroup(nodeTree)
					layerMaskUVMappingGroupNode.location = LYMONode.location + Vector((-300,0))
					
					try:
						layerMaskUVMappingGroupNode.inputs["Tiling"].default_value = (1.0,1.0,1.0)
					except:
						try:
							layerMaskUVMappingGroupNode.inputs["Tiling"].default_value = 1.0
						except:
							pass
					nodeTree.links.new(UVMap1Node.outputs["UV"],layerMaskUVMappingGroupNode.inputs["UV1"])
					nodeTree.links.new(UVMap2Node.outputs["UV"],layerMaskUVMappingGroupNode.inputs["UV2"])
					if "LayerMask_Use_SecondaryUV" in matInfo["mPropDict"]:
						layerMaskUV2Node = addPropertyNode(matInfo["mPropDict"]["LayerMask_Use_SecondaryUV"], matInfo["currentPropPos"], nodeTree)
						links.new(layerMaskUV2Node.outputs["Value"],layerMaskUVMappingGroupNode.inputs["UseSecondaryUV"])
					#
					links.new(layerMaskUVMappingGroupNode.outputs["Vector"],LYMONode.inputs["Vector"])
					if "BaseAlphaMap" in nodeTree.nodes:
						#Use secondary uv on base alpha texture if it's enabled on the layer mask
						#TODO Check this in game, there's a mesh that uses secondary uv but doesn't have base secondary uv flag enabled: "RE4_EXTRACT\re_chunk_000\natives\STM\_Chainsaw\Environment\sm\sm2X\sm21\sm21_515\sm21_515_00.mesh.221108797"
						links.new(layerMaskUVMappingGroupNode.outputs["Vector"],nodeTree.nodes["BaseAlphaMap"].inputs["Vector"])
					layer1UVMappingGroupNode = None
					layer2UVMappingGroupNode = None
					if "UV_Tiling1" in matInfo["mPropDict"]:
						uvTiling1Node = addPropertyNode(matInfo["mPropDict"]["UV_Tiling1"], matInfo["currentPropPos"], nodeTree)
						layer1UVMappingGroupNode = getDualUVMappingNodeGroup(nodeTree)
						layer1UVMappingGroupNode.location = uvTiling1Node.location + Vector((-300,0))
						nodeTree.links.new(UVMap1Node.outputs["UV"],layer1UVMappingGroupNode.inputs["UV1"])
						nodeTree.links.new(UVMap2Node.outputs["UV"],layer1UVMappingGroupNode.inputs["UV2"])
						nodeTree.links.new(uvTiling1Node.outputs["Value"],layer1UVMappingGroupNode.inputs["Tiling"])
						if "UV_Tiling_Offset1" in matInfo["mPropDict"]:
							uvTiling1LocationNode = addPropertyNode(matInfo["mPropDict"]["UV_Tiling_Offset1"], matInfo["currentPropPos"], nodeTree)
							nodeTree.links.new(uvTiling1LocationNode.outputs[0],layer1UVMappingGroupNode.inputs["OffsetX"])
							nodeTree.links.new(uvTiling1LocationNode.outputs[1],layer1UVMappingGroupNode.inputs["OffsetY"])
							
					
					if "UV_Tiling2" in matInfo["mPropDict"]:
						uvTiling2Node = addPropertyNode(matInfo["mPropDict"]["UV_Tiling2"], matInfo["currentPropPos"], nodeTree)
						layer2UVMappingGroupNode = getDualUVMappingNodeGroup(nodeTree)
						layer2UVMappingGroupNode.location = uvTiling2Node.location + Vector((-300,0))
						nodeTree.links.new(UVMap1Node.outputs["UV"],layer2UVMappingGroupNode.inputs["UV1"])
						nodeTree.links.new(UVMap2Node.outputs["UV"],layer2UVMappingGroupNode.inputs["UV2"])
						nodeTree.links.new(uvTiling2Node.outputs["Value"],layer2UVMappingGroupNode.inputs["Tiling"])
						if "UV_Tiling_Offset2" in matInfo["mPropDict"]:
							uvTiling2LocationNode = addPropertyNode(matInfo["mPropDict"]["UV_Tiling_Offset2"], matInfo["currentPropPos"], nodeTree)
							nodeTree.links.new(uvTiling2LocationNode.outputs[0],layer2UVMappingGroupNode.inputs["OffsetX"])
							nodeTree.links.new(uvTiling2LocationNode.outputs[1],layer2UVMappingGroupNode.inputs["OffsetY"])
						
					
					if "BaseDielectricMapBase" in matInfo["textureNodeDict"]:
						matInfo["isDielectric"] = True
						
						node = matInfo["textureNodeDict"]["BaseDielectricMapBase"]
						matInfo["albedoNodeLayerGroup"].addMixLayer(node.outputs["Color"],LYMOSepNode.outputs["Blue"],mixType = "MIX")
						matInfo["metallicNodeLayerGroup"].addMixLayer(node.outputs["Alpha"],LYMOSepNode.outputs["Blue"],mixType = "MIX")
					
					if "BaseDielectricMap1" in matInfo["textureNodeDict"]:
						node = matInfo["textureNodeDict"]["BaseDielectricMap1"]
						matInfo["albedoNodeLayerGroup"].addMixLayer(node.outputs["Color"],LYMOSepNode.outputs["Red"],mixType = "MIX")
						matInfo["metallicNodeLayerGroup"].addMixLayer(node.outputs["Alpha"],LYMOSepNode.outputs["Red"],mixType = "MIX")
						if layer1UVMappingGroupNode != None:
							links.new(layer1UVMappingGroupNode.outputs["Vector"],node.inputs["Vector"])
						
					if "BaseDielectricMap2" in matInfo["textureNodeDict"]:
						node = matInfo["textureNodeDict"]["BaseDielectricMap2"]
						matInfo["albedoNodeLayerGroup"].addMixLayer(node.outputs["Color"],LYMOSepNode.outputs["Green"],mixType = "MIX")
						matInfo["metallicNodeLayerGroup"].addMixLayer(node.outputs["Alpha"],LYMOSepNode.outputs["Green"],mixType = "MIX")
						if layer1UVMappingGroupNode != None:
							links.new(layer1UVMappingGroupNode.outputs["Vector"],node.inputs["Vector"])
					
					
					if "NormalRoughnessCavityMapBase" in matInfo["textureNodeDict"]:
						node = matInfo["textureNodeDict"]["NormalRoughnessCavityMapBase"]
						nodeGroupNode = getBentNormalNodeGroup(nodeTree)
						nodeGroupNode.location = node.location + Vector((300,0))
						nodeTree.links.new(node.outputs["Color"],nodeGroupNode.inputs["Color"])
						nodeTree.links.new(node.outputs["Alpha"],nodeGroupNode.inputs["Alpha"])
						matInfo["normalNodeLayerGroup"].addMixLayer(nodeGroupNode.outputs["Color"],LYMOSepNode.outputs["Blue"],mixType = "MIX")
						matInfo["roughnessNodeLayerGroup"].addMixLayer(nodeGroupNode.outputs["Roughness"],LYMOSepNode.outputs["Blue"],mixType = "MIX")
						matInfo["cavityNodeLayerGroup"].addMixLayer(nodeGroupNode.outputs["BlueChannel"],LYMOSepNode.outputs["Blue"],mixType = "MIX")
						
					if "NormalRoughnessCavityMap1" in matInfo["textureNodeDict"]:
						node = matInfo["textureNodeDict"]["NormalRoughnessCavityMap1"]
						nodeGroupNode = getBentNormalNodeGroup(nodeTree)
						nodeGroupNode.location = node.location + Vector((300,0))
						nodeTree.links.new(node.outputs["Color"],nodeGroupNode.inputs["Color"])
						nodeTree.links.new(node.outputs["Alpha"],nodeGroupNode.inputs["Alpha"])
						matInfo["normalNodeLayerGroup"].addMixLayer(nodeGroupNode.outputs["Color"],LYMOSepNode.outputs["Red"],mixType = "MIX")
						matInfo["roughnessNodeLayerGroup"].addMixLayer(nodeGroupNode.outputs["Roughness"],LYMOSepNode.outputs["Red"],mixType = "MIX")
						matInfo["cavityNodeLayerGroup"].addMixLayer(nodeGroupNode.outputs["BlueChannel"],LYMOSepNode.outputs["Red"],mixType = "MIX")
						if layer1UVMappingGroupNode != None:
							links.new(layer1UVMappingGroupNode.outputs["Vector"],node.inputs["Vector"])
					if "NormalRoughnessCavityMap2" in matInfo["textureNodeDict"]:
						node = matInfo["textureNodeDict"]["NormalRoughnessCavityMap2"]
						nodeGroupNode = getBentNormalNodeGroup(nodeTree)
						nodeGroupNode.location = node.location + Vector((300,0))
						nodeTree.links.new(node.outputs["Color"],nodeGroupNode.inputs["Color"])
						nodeTree.links.new(node.outputs["Alpha"],nodeGroupNode.inputs["Alpha"])
						matInfo["normalNodeLayerGroup"].addMixLayer(nodeGroupNode.outputs["Color"],LYMOSepNode.outputs["Green"],mixType = "MIX")
						matInfo["roughnessNodeLayerGroup"].addMixLayer(nodeGroupNode.outputs["Roughness"],LYMOSepNode.outputs["Green"],mixType = "MIX")
						matInfo["cavityNodeLayerGroup"].addMixLayer(nodeGroupNode.outputs["BlueChannel"],LYMOSepNode.outputs["Green"],mixType = "MIX")
						if layer2UVMappingGroupNode != None:
							links.new(layer2UVMappingGroupNode.outputs["Vector"],node.inputs["Vector"])
				if "DirtWearMap" in matInfo["textureNodeDict"]:
					DirtWearNode = matInfo["textureNodeDict"]["DirtWearMap"]
					
					dirtMapUVMappingGroupNode = getDualUVMappingNodeGroup(nodeTree)
					dirtMapUVMappingGroupNode.location = DirtWearNode.location + Vector((-300,0))
					try:
						dirtMapUVMappingGroupNode.inputs["Tiling"].default_value = (1.0,1.0,1.0)
					except:
						try:
							dirtMapUVMappingGroupNode.inputs["Tiling"].default_value = 1.0
						except:
							pass
					nodeTree.links.new(UVMap1Node.outputs["UV"],dirtMapUVMappingGroupNode.inputs["UV1"])
					nodeTree.links.new(UVMap2Node.outputs["UV"],dirtMapUVMappingGroupNode.inputs["UV2"])
					if "DirtMap_Use_SecondaryUV" in matInfo["mPropDict"]:
						dirtMapUV2Node = addPropertyNode(matInfo["mPropDict"]["DirtMap_Use_SecondaryUV"], matInfo["currentPropPos"], nodeTree)
						links.new(dirtMapUV2Node.outputs["Value"],dirtMapUVMappingGroupNode.inputs["UseSecondaryUV"])
					#
					if "DirtWearMap_Tiling" in matInfo["mPropDict"]:
						DirtWearTiling = addPropertyNode(matInfo["mPropDict"]["DirtWearMap_Tiling"], matInfo["currentPropPos"], nodeTree)
						links.new(DirtWearTiling.outputs["Value"],dirtMapUVMappingGroupNode.inputs["Tiling"])
					if "DirtWearMap_Tiling_Offset" in matInfo["mPropDict"]:
						DirtWearLocation = addPropertyNode(matInfo["mPropDict"]["DirtWearMap_Tiling_Offset"], matInfo["currentPropPos"], nodeTree)
						links.new(DirtWearLocation.outputs[0],dirtMapUVMappingGroupNode.inputs["OffsetX"])
						links.new(DirtWearLocation.outputs[1],dirtMapUVMappingGroupNode.inputs["OffsetY"])
						
					links.new(dirtMapUVMappingGroupNode.outputs["Vector"],DirtWearNode.inputs["Vector"])
					
					DirtWearBrightContrastNode = nodes.new("ShaderNodeBrightContrast")
					DirtWearBrightContrastNode.location = DirtWearNode.location + Vector((300,0))
					links.new(DirtWearNode.outputs["Color"],DirtWearBrightContrastNode.inputs["Color"])
					if "DirtMask_Brightness" in matInfo["mPropDict"]:
						dirtWearBrightnessNode = addPropertyNode(matInfo["mPropDict"]["DirtMask_Brightness"], matInfo["currentPropPos"], nodeTree)
						
						correctionNode = nodes.new("ShaderNodeMath")
						correctionNode.location =  DirtWearNode.location + Vector((600,0))
						correctionNode.operation = "ADD"
						correctionNode.inputs[0].default_value = -1
						
						links.new(dirtWearBrightnessNode.outputs["Value"],correctionNode.inputs[1])
						links.new(correctionNode.outputs["Value"],DirtWearBrightContrastNode.inputs["Bright"])
					if "DirtMask_Contrast" in matInfo["mPropDict"]:
						dirtWearContrastNode = addPropertyNode(matInfo["mPropDict"]["DirtMask_Contrast"], matInfo["currentPropPos"], nodeTree)
						correctionNode = nodes.new("ShaderNodeMath")
						correctionNode.location =  DirtWearNode.location + Vector((600,-300))
						correctionNode.operation = "ADD"
						correctionNode.inputs[0].default_value = 0#TODO Figure out how contrast in game differs from blender's
						
						links.new(dirtWearContrastNode.outputs["Value"],correctionNode.inputs[1])
						links.new(correctionNode.outputs["Value"],DirtWearBrightContrastNode.inputs["Contrast"])
					DirtWearHueNode = nodes.new("ShaderNodeHueSaturation")
					DirtWearHueNode.location = DirtWearNode.location + Vector((900,0))
					if "DirtColorControl" in matInfo["mPropDict"]:
						dirtWearColorControlNode = addPropertyNode(matInfo["mPropDict"]["DirtColorControl"], matInfo["currentPropPos"], nodeTree)
						links.new(dirtWearColorControlNode.outputs["Value"],DirtWearHueNode.inputs["Hue"])
					links.new(DirtWearBrightContrastNode.outputs["Color"],DirtWearHueNode.inputs["Color"])
					DirtWearSepNode = nodes.new("ShaderNodeSeparateColor")
					DirtWearSepNode.location = DirtWearNode.location + Vector((1200,0))
					links.new(DirtWearHueNode.outputs["Color"],DirtWearSepNode.inputs["Color"])
					
					dirtRoughnessNode = None
					if "Dirt_Roughness" in matInfo["mPropDict"]:
						dirtRoughnessNode = addPropertyNode(matInfo["mPropDict"]["Dirt_Roughness"], matInfo["currentPropPos"], nodeTree)
					
					
					#The color channels are BGR for some reason
					if "DirtColor1" in matInfo["mPropDict"]:
						node = addPropertyNode(matInfo["mPropDict"]["DirtColor1"], matInfo["currentPropPos"], nodeTree)
						matInfo["albedoNodeLayerGroup"].addMixLayer(node.outputs["Color"],DirtWearSepNode.outputs["Blue"],mixType = "MULTIPLY")#TODO Mix probably isn't the right operation, but others didn't look quite right either, fix
						if dirtRoughnessNode != None:
							matInfo["roughnessNodeLayerGroup"].addMixLayer(dirtRoughnessNode.outputs["Value"],DirtWearSepNode.outputs["Red"],mixType = "MULTIPLY")
					if "DirtColor2" in matInfo["mPropDict"]:
						node = addPropertyNode(matInfo["mPropDict"]["DirtColor2"], matInfo["currentPropPos"], nodeTree)
						matInfo["albedoNodeLayerGroup"].addMixLayer(node.outputs["Color"],DirtWearSepNode.outputs["Green"],mixType = "MULTIPLY")
						if dirtRoughnessNode != None:
							matInfo["roughnessNodeLayerGroup"].addMixLayer(dirtRoughnessNode.outputs["Value"],DirtWearSepNode.outputs["Green"],mixType = "MULTIPLY")
					if "DirtColor3" in matInfo["mPropDict"]:
						node = addPropertyNode(matInfo["mPropDict"]["DirtColor3"], matInfo["currentPropPos"], nodeTree)
						matInfo["albedoNodeLayerGroup"].addMixLayer(node.outputs["Color"],DirtWearSepNode.outputs["Red"],mixType = "MULTIPLY")
						if dirtRoughnessNode != None:
							matInfo["roughnessNodeLayerGroup"].addMixLayer(dirtRoughnessNode.outputs["Value"],DirtWearSepNode.outputs["Blue"],mixType = "MULTIPLY")
					
				if matInfo["gameName"] == "RE9":
					if "ch_hair" in matInfo["mmtrName"] and not matInfo.get("packedMask"):
						matInfo["disableAO"] = True#TODO Figure out what's wrong with secondary UV hair AO
					if "SecondaryBaseColorMap" in matInfo["textureNodeDict"]:
						secondaryBaseColorNode = matInfo["textureNodeDict"]["SecondaryBaseColorMap"]
						matInfo["albedoNodeLayerGroup"].addMixLayer(secondaryBaseColorNode.outputs["Color"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 1.0)
				#MHWilds detail map
				#TODO - will come back to this
				
				#RE4 detail map
				if "DetailMap" in matInfo["textureNodeDict"] and matInfo["gameName"] != "PRAG":
					detailMapNode = matInfo["textureNodeDict"]["DetailMap"]
					currentPos = [detailMapNode.location[0]+300,detailMapNode.location[1]]
					
					#R Normal X
					#G Normal Y
					#B Cavity
					#A Roughness
					MaskMapSeparateNode = None
					if "MaskMap" in matInfo["textureNodeDict"]:
						MaskMapNode = matInfo["textureNodeDict"]["MaskMap"]
						MaskMapSeparateNode = nodes.new("ShaderNodeSeparateColor")
						MaskMapSeparateNode.location = (MaskMapNode.location[0] + 300,MaskMapNode.location[1])
						links.new(MaskMapNode.outputs["Color"],MaskMapSeparateNode.inputs["Color"])
					elif "DetailMaskMap" in matInfo["textureNodeDict"]:
						MaskMapNode = matInfo["textureNodeDict"]["DetailMaskMap"]
						MaskMapSeparateNode = nodes.new("ShaderNodeSeparateColor")
						MaskMapSeparateNode.location = (MaskMapNode.location[0] + 300,MaskMapNode.location[1])
						links.new(MaskMapNode.outputs["Color"],MaskMapSeparateNode.inputs["Color"])
					elif "OcclusionCavityTranslucentDetailMap" in matInfo["textureNodeDict"]:
						MaskMapNode = matInfo["textureNodeDict"]["OcclusionCavityTranslucentDetailMap"]
						MaskMapSeparateNode = nodes.new("ShaderNodeSeparateColor")
						MaskMapSeparateNode.location = (MaskMapNode.location[0] + 300,MaskMapNode.location[1])
						links.new(MaskMapNode.outputs["Alpha"],MaskMapSeparateNode.inputs["Color"])
					if "DetailMap_Level" in matInfo["mPropDict"] and "ARRAY_DetailMap_SELECTOR" in nodes:
						detailMapLevelNode = addPropertyNode(matInfo["mPropDict"]["DetailMap_Level"], matInfo["currentPropPos"], nodeTree)
						subtractNode = nodes.new("ShaderNodeMath")
						subtractNode.location = currentPos
						subtractNode.operation = "SUBTRACT"
						links.new(detailMapLevelNode.outputs["Value"],subtractNode.inputs[0])
						subtractNode.inputs[1].default_value = 1.0
						links.new(subtractNode.outputs["Value"],nodes["ARRAY_DetailMap_SELECTOR"].inputs["Value"])
					detailMappingNode = nodes.new("ShaderNodeMapping")
					detailMappingNode.location = currentPos
					links.new(UVMap1Node.outputs["UV"],detailMappingNode.inputs["Vector"])
					links.new(detailMappingNode.outputs["Vector"],detailMapNode.inputs["Vector"])
					if "DetailMap_Tiling_Offset" in matInfo["mPropDict"]:
						tilingScaleNode = addPropertyNode(matInfo["mPropDict"]["DetailMap_Tiling_Offset"], matInfo["currentPropPos"], nodeTree)
						tilingScaleXYZNode = nodes.new("ShaderNodeCombineXYZ")
						tilingScaleXYZNode.location = (tilingScaleNode.location[0] + 300,tilingScaleNode.location[1])
						links.new(tilingScaleNode.outputs[0],tilingScaleXYZNode.inputs["X"])
						links.new(tilingScaleNode.outputs[1],tilingScaleXYZNode.inputs["Y"])
						links.new(tilingScaleXYZNode.outputs["Vector"],detailMappingNode.inputs["Scale"])
					elif "Detail_UVScale" in matInfo["mPropDict"]:
						tilingScaleNode = addPropertyNode(matInfo["mPropDict"]["Detail_UVScale"], matInfo["currentPropPos"], nodeTree)
						tilingScaleMultNode = nodes.new("ShaderNodeMath")
						tilingScaleMultNode.location = (tilingScaleNode.location[0] + 300,tilingScaleNode.location[1])
						tilingScaleMultNode.operation = "MULTIPLY"
						links.new(tilingScaleNode.outputs["Value"],tilingScaleMultNode.inputs[0])
						tilingScaleMultNode.inputs[1].default_value = 100.0					
						links.new(tilingScaleMultNode.outputs["Value"],detailMappingNode.inputs["Scale"])
					currentPos[0] += 300
					
					separateRGBNode = nodes.new("ShaderNodeSeparateColor")
					separateRGBNode.location = currentPos
					currentPos[0] += 300
					
					if matInfo["gameName"] not in legacyDetailMapGames:
					
						nodeGroupNode = getBentNormalNodeGroup(nodeTree)
						nodeGroupNode.location = currentPos
						nodeTree.links.new(separateRGBNode.outputs["Green"],nodeGroupNode.inputs["Color"])
						nodeTree.links.new(separateRGBNode.outputs["Red"],nodeGroupNode.inputs["Alpha"])
						
					else:
						nodeGroupNode = detailMapNode
					
					links.new(detailMapNode.outputs["Color"],separateRGBNode.inputs["Color"])
					currentPos[0]+=300
					normalInfluenceNode = nodes.new("ShaderNodeMath")
					normalInfluenceNode.location = currentPos
					normalInfluenceNode.operation = "MULTIPLY"
					normalInfluenceNode.inputs[0].default_value = 1.0
					
					currentPos[0] += 300
					
					detailNormalNode = nodes.new("ShaderNodeNormalMap")
					detailNormalNode.location = currentPos
					
					if MaskMapSeparateNode != None:
						multiplyNormalBlendNode = nodes.new("ShaderNodeMath")
						multiplyNormalBlendNode.location = currentPos
						multiplyNormalBlendNode.operation = "MULTIPLY"
						links.new(MaskMapSeparateNode.outputs["Red"],multiplyNormalBlendNode.inputs[0])
						links.new(multiplyNormalBlendNode.outputs["Value"],normalInfluenceNode.inputs[0])
						multiplyNormalBlendNode.inputs[1].default_value = 1.0
						normalInfluenceNode.inputs[1].default_value = 1.0
						if "Detail_NormalBlend" in matInfo["mPropDict"]:
							detailNormalBlendNode = addPropertyNode(matInfo["mPropDict"]["Detail_NormalBlend"], matInfo["currentPropPos"], nodeTree)
							links.new(detailNormalBlendNode.outputs["Value"],multiplyNormalBlendNode.inputs[1])
						elif "Detail_Normal_Intensity" in matInfo["mPropDict"]:
							detailNormalBlendNode = addPropertyNode(matInfo["mPropDict"]["Detail_Normal_Intensity"], matInfo["currentPropPos"], nodeTree)
							links.new(detailNormalBlendNode.outputs["Value"],multiplyNormalBlendNode.inputs[1])
						currentPos[0]+= 300
						
						if "Detail_RoughnessBlend" in matInfo["mPropDict"]:
							currentPos[1]-= 300
							detailRoughnessBlendNode = addPropertyNode(matInfo["mPropDict"]["Detail_RoughnessBlend"], matInfo["currentPropPos"], nodeTree)
							
							multiplyRoughnessBlendNode = nodes.new("ShaderNodeMath")
							multiplyRoughnessBlendNode.location = currentPos
							multiplyRoughnessBlendNode.operation = "MULTIPLY"
							links.new(detailRoughnessBlendNode.outputs["Value"],multiplyRoughnessBlendNode.inputs[0])
							links.new(MaskMapSeparateNode.outputs["Red"],multiplyRoughnessBlendNode.inputs[1])
							currentPos[0]+= 300
							
							roughnessDistanceMulitplyNode = nodes.new("ShaderNodeMath")
							roughnessDistanceMulitplyNode.location = currentPos
							roughnessDistanceMulitplyNode.operation = "MULTIPLY"
							links.new(multiplyRoughnessBlendNode.outputs["Value"],roughnessDistanceMulitplyNode.inputs[0])
							roughnessDistanceMulitplyNode.inputs[1].default_value = 1.0
							currentPos[0]+= 300
							
							roughnessCorrectionNode = nodes.new("ShaderNodeMath")#Can't seem to get roughness values to match in game, so an approximation is used here
							roughnessCorrectionNode.location = currentPos
							roughnessCorrectionNode.operation = "ADD"
							roughnessCorrectionNode.use_clamp = True
							links.new(detailMapNode.outputs["Alpha"],roughnessCorrectionNode.inputs[0])
							roughnessCorrectionNode.inputs[1].default_value = 0.4
							currentPos[0]+= 300
							matInfo["roughnessNodeLayerGroup"].addMixLayer(roughnessCorrectionNode.outputs["Value"],factorOutSocket = roughnessDistanceMulitplyNode.outputs["Value"],mixType = "MULTIPLY",mixFactor = 1.0)
						if "Detail_Cavity" in matInfo["mPropDict"]:
							currentPos[1]-= 300
							detailCavityNode = addPropertyNode(matInfo["mPropDict"]["Detail_Cavity"], matInfo["currentPropPos"], nodeTree)
							
							multiplyCavityNode = nodes.new("ShaderNodeMath")
							multiplyCavityNode.location = currentPos
							multiplyCavityNode.operation = "MULTIPLY"
							links.new(detailCavityNode.outputs["Value"],multiplyCavityNode.inputs[0])
							links.new(MaskMapSeparateNode.outputs["Red"],multiplyCavityNode.inputs[1])
							
							currentPos[0]+= 300
							
							cavityDistanceMulitplyNode = nodes.new("ShaderNodeMath")
							cavityDistanceMulitplyNode.location = currentPos
							cavityDistanceMulitplyNode.operation = "MULTIPLY"
							links.new(multiplyCavityNode.outputs["Value"],cavityDistanceMulitplyNode.inputs[0])
							cavityDistanceMulitplyNode.inputs[1].default_value = 1.0
							currentPos[0]+= 300
							
							matInfo["cavityNodeLayerGroup"].addMixLayer(MaskMapSeparateNode.outputs["Blue"],factorOutSocket = cavityDistanceMulitplyNode.outputs["Value"],mixType = "MULTIPLY",mixFactor = 1.0)
						
					links.new(normalInfluenceNode.outputs["Value"],detailNormalNode.inputs["Strength"])
					links.new(nodeGroupNode.outputs["Color"],detailNormalNode.inputs["Color"])
					matInfo["detailNormalSocket"] = detailNormalNode.outputs["Normal"]
				
				
				#Texture map overrides
				
				
				
				if "BaseColor" in matInfo["mPropDict"]:
					baseColorNode = addPropertyNode(matInfo["mPropDict"]["BaseColor"], matInfo["currentPropPos"], nodeTree)
					matInfo["albedoNodeLayerGroup"].addMixLayer(baseColorNode.outputs["Color"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 1.0)
				
				if "Sheen" in matInfo["mPropDict"]:
					sheenNode = addPropertyNode(matInfo["mPropDict"]["Sheen"], matInfo["currentPropPos"], nodeTree)
					
					
					reduceSheenMultNode = nodeTree.nodes.new('ShaderNodeMath')
					reduceSheenMultNode.location = sheenNode.location + Vector((300,0))
					reduceSheenMultNode.operation = "MULTIPLY"
					nodeTree.links.new(sheenNode.outputs["Value"],reduceSheenMultNode.inputs[0])
					reduceSheenMultNode.inputs[1].default_value = 0.3
					
					matInfo["sheenSocket"] = reduceSheenMultNode.outputs["Value"]
				
				if "ColorParam" in matInfo["mPropDict"]:
					baseColorFactorSocket = None
					if "ColorParam_MetalMasked" in matInfo["mPropDict"]:#WILDS
						matInfo["disableAO"] = True#Disable AO to make eye not appear dark
						#MH Wilds uses dielectric as a mask for eye color
						if matInfo["metallicNodeLayerGroup"].currentOutSocket != None:
							invertNode = nodes.new("ShaderNodeInvert")
							invertNode.location = matInfo["metallicNodeLayerGroup"].currentOutSocket.node.location + Vector((300,0))
							
							links.new(matInfo["metallicNodeLayerGroup"].currentOutSocket,invertNode.inputs["Color"])
							baseColorFactorSocket = invertNode.outputs["Color"]
							
							metalMaskNode = addPropertyNode(matInfo["mPropDict"]["ColorParam_MetalMasked"], matInfo["currentPropPos"], nodeTree)
							matInfo["albedoNodeLayerGroup"].addMixLayer(metalMaskNode.outputs["Color"],factorOutSocket = matInfo["metallicNodeLayerGroup"].currentOutSocket,mixType = "MULTIPLY",mixFactor = 1.0)
							#Disable metallic since it's not supposed to be used
							matInfo["metallicNodeLayerGroup"].currentOutSocket = None
					baseColorNode = addPropertyNode(matInfo["mPropDict"]["ColorParam"], matInfo["currentPropPos"], nodeTree)
					matInfo["albedoNodeLayerGroup"].addMixLayer(baseColorNode.outputs["Color"],factorOutSocket = baseColorFactorSocket,mixType = "MULTIPLY",mixFactor = 1.0)
				#MH Wilds base color stack, same order as the shaders: detail layers, then ColorLayer, on top of ColorParam * BaseDielectricMap
				if matInfo["gameName"] == "MHWILDS":
					if "BlendNormalMap" in matInfo["textureNodeDict"]:
						addMHWildsBlendNormalNodes(nodeTree,matInfo)
					if "DetailMaskMap" in matInfo["textureNodeDict"]:
						addMHWildsDetailLayerNodes(nodeTree,matInfo)
					if "ColorLayer_MaskMap" in matInfo["textureNodeDict"]:
						addMHWildsColorLayerNodes(nodeTree,matInfo)
				#mmtr specific nodes
				#if "eye" in matInfo["mmtrName"]:
				if "eye" in matInfo["blenderMaterial"].name or "eye" in matInfo["mmtrName"] or matInfo["mmtrName"].endswith("_ao.mmtr"):
					#Tearline mat setup
					if "FakeSpecular" in matInfo["textureNodeDict"]:
							matInfo["alphaSocket"] = nodes["FakeSpecular"].outputs["Color"]#RE9 TODO Figure out eye shell rendering properly
							
					if "TearColor" in matInfo["mPropDict"]:  
						baseColorNode = addPropertyNode(matInfo["mPropDict"]["TearColor"], matInfo["currentPropPos"], nodeTree)
						matInfo["albedoNodeLayerGroup"].addMixLayer(baseColorNode.outputs["Color"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 1.0)
						
					elif "Eyelash_Color" in matInfo["mPropDict"]:  
						baseColorNode = addPropertyNode(matInfo["mPropDict"]["Eyelash_Color"], matInfo["currentPropPos"], nodeTree)
						matInfo["albedoNodeLayerGroup"].addMixLayer(baseColorNode.outputs["Color"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 1.0)
					
					if "TearRoughness" in matInfo["mPropDict"]:  
						roughnessNode = addPropertyNode(matInfo["mPropDict"]["TearRoughness"], matInfo["currentPropPos"], nodeTree)
						matInfo["roughnessNodeLayerGroup"].addMixLayer(roughnessNode.outputs["Value"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 1.0)
					if "TearBlendRate" in matInfo["mPropDict"]:  
						alphaNode = addPropertyNode(matInfo["mPropDict"]["TearBlendRate"], matInfo["currentPropPos"], nodeTree)
						matInfo["alphaSocket"] = alphaNode.outputs["Value"]	
					if "DisappearanceRate" in matInfo["mPropDict"]:
						alphaNode = addPropertyNode(matInfo["mPropDict"]["DisappearanceRate"], matInfo["currentPropPos"], nodeTree)
						matInfo["alphaSocket"] = alphaNode.outputs["Value"]
					
					if "Alpha" in matInfo["mPropDict"] or "Transparent" in matInfo["mPropDict"] or "TearBlendRate" in matInfo["mPropDict"] or "basealpha_emit_roughtransparent" in matInfo["mmtrName"]:#Add property node for this later
						matInfo["isAlphaBlend"] = True
					
					if "BaseAlphaMap" in matInfo["textureNodeDict"]:
						node = nodes["BaseAlphaMap"]
						matInfo["alphaSocket"] = node.outputs["Alpha"]
				if matInfo["gameName"] == "MHWILDS":
					addMHWildsAlphaAdjustNodes(nodeTree,matInfo)
					if "ColorParam" in nodes and matInfo["alphaSocket"] != None:
						alphaMultNode = nodes.new("ShaderNodeMath")
						alphaMultNode.location = nodes["ColorParam"].location + Vector((300,0))
						alphaMultNode.operation = "MULTIPLY"
						
						links.new(matInfo["alphaSocket"],alphaMultNode.inputs[0])
						links.new(nodes["ColorParam"].outputs["Alpha"],alphaMultNode.inputs[1])
						matInfo["alphaSocket"] = alphaMultNode.outputs["Value"]
					addMHWildsMultiBlendNodes(nodeTree,matInfo)
					#Base_*_ExpTransparent (shaderType 16, e.g. eyewhiteshadow/hairshadow) is forward blended, not alpha tested
					if "lens" in matInfo["blenderMaterial"].name.lower() or "exptransparent" in matInfo["mmtrName"]:
						matInfo["isAlphaBlend"] = True
						
				if (isRE9RoughTransparent(matInfo) and "Alpha" not in matInfo["mPropDict"]
						and "AlphaCavityOcclusionTranslucentMap" in matInfo["textureNodeDict"] and matInfo["alphaSocket"] is not None):
					from .blender_nodes_re_mdf import ShaderGroupBuilder
					alpha = nodes.new("ShaderNodeClamp")
					alpha.location = baseColorNode.location + Vector((240, -220))
					links.new(baseColorNode.outputs["Alpha"], alpha.inputs["Value"])
					matInfo["alphaSocket"] = ShaderGroupBuilder(nodeTree).math("MULTIPLY", matInfo["alphaSocket"], alpha.outputs[0])
					matInfo["alphaSocket"].node.location = alpha.location + Vector((200, 0))
				elif "Alpha" in matInfo["mPropDict"] and "StitchMap" not in matInfo["textureNodeDict"]:
					alphaNode = addPropertyNode(matInfo["mPropDict"]["Alpha"], matInfo["currentPropPos"], nodeTree)
					if matInfo["alphaSocket"] == None:
						matInfo["alphaSocket"] = alphaNode.outputs["Value"]
					else:
						alphaMultNode = nodes.new("ShaderNodeMath")
						alphaMultNode.location = matInfo["alphaSocket"].node.location + Vector((300,0))
						alphaMultNode.operation = "MULTIPLY"
						links.new(matInfo["alphaSocket"],alphaMultNode.inputs[0])
						links.new(alphaNode.outputs["Value"],alphaMultNode.inputs[1])
						matInfo["alphaSocket"] = alphaMultNode.outputs["Value"]
				elif "AlphaIntensity" in matInfo["mPropDict"]:  
					alphaNode = addPropertyNode(matInfo["mPropDict"]["AlphaIntensity"], matInfo["currentPropPos"], nodeTree)
					if matInfo["alphaSocket"] == None:
						matInfo["alphaSocket"] = alphaNode.outputs["Value"]
					else:
						alphaMultNode = nodes.new("ShaderNodeMath")
						alphaMultNode.location = matInfo["alphaSocket"].node.location + Vector((300,0))
						alphaMultNode.operation = "MULTIPLY"
						links.new(matInfo["alphaSocket"],alphaMultNode.inputs[0])
						links.new(alphaNode.outputs["Value"],alphaMultNode.inputs[1])
						matInfo["alphaSocket"] = alphaMultNode.outputs["Value"]
				elif "Transparent" in matInfo["mPropDict"]:  
					alphaNode = addPropertyNode(matInfo["mPropDict"]["Transparent"], matInfo["currentPropPos"], nodeTree)
					if matInfo["alphaSocket"] == None:
						matInfo["alphaSocket"] = alphaNode.outputs["Value"]
					else:
						alphaMultNode = nodes.new("ShaderNodeMath")
						alphaMultNode.location = matInfo["alphaSocket"].node.location + Vector((300,0))
						alphaMultNode.operation = "MULTIPLY"
						links.new(matInfo["alphaSocket"],alphaMultNode.inputs[0])
						links.new(alphaNode.outputs["Value"],alphaMultNode.inputs[1])
						matInfo["alphaSocket"] = alphaMultNode.outputs["Value"]
			
				
			#MH WILDS FIXES
				if matInfo["gameName"] == "MHWILDS":
					#Doshaguma fix
					if "MT_ShellFur" in blenderMaterial.name:
						matInfo["isAlphaBlend"] = True
						
					if matInfo["mmtrName"].startswith("mas_"):
						#minimap paper shader
						if matInfo["mmtrName"] == "mas_st000_02_00.mmtr":
							
							
							
							if "Tex_Dirty" in matInfo["textureNodeDict"]:
								
								
								currentMaskNode = matInfo["textureNodeDict"]["Tex_Dirty"]
								currentPos = [currentMaskNode.location[0]-300,currentMaskNode.location[1]]
								
								#Fix base color node, too bright by default
								colorAdjustNode = nodes.new("ShaderNodeRGB")
								colorAdjustNode.outputs["Color"].default_value = (0.5,0.45,0.5,1.0)
								colorAdjustNode.location = currentPos
								matInfo["albedoNodeLayerGroup"].addMixLayer(colorAdjustNode.outputs["Color"],factorOutSocket = None,mixType = "BURN",mixFactor = 1.0)
								
								currentMappingNode = nodes.new("ShaderNodeMapping")
								currentMappingNode.location = currentPos
								currentMappingNode.inputs["Scale"].default_value = (10.0,10.0,1.0)
								links.new(UVMap1Node.outputs["UV"],currentMappingNode.inputs["Vector"])
								links.new(currentMappingNode.outputs["Vector"],currentMaskNode.inputs["Vector"])
								currentPos[0] += 600
								
								currentMaskSepNode = nodes.new("ShaderNodeSeparateColor")
								currentMaskSepNode.location = currentPos
								links.new(currentMaskNode.outputs["Color"],currentMaskSepNode.inputs["Color"])
								matInfo["albedoNodeLayerGroup"].addMixLayer(currentMaskSepNode.outputs["Green"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 0.3)
								matInfo["roughnessNodeLayerGroup"].addMixLayer(currentMaskNode.outputs["Alpha"],factorOutSocket = None,mixType = "MIX",mixFactor = 1.0)
								
								#Add gradation lines
								"""
								currentPos[0] += 300
								
								geometryNode = nodes.new("ShaderNodeNewGeometry")
								geometryNode.location = currentPos
								
								currentPos[0] += 300
								sepXYZNode = nodes.new("ShaderNodeSeparateXYZ")
								sepXYZNode.location = currentPos
								links.new(geometryNode.outputs["True Normal"],sepXYZNode.inputs["Vector"])
								currentPos[0] += 300
								
								colorRampNode = nodes.new("ShaderNodeValToRGB")
								colorRampNode.location = currentPos
								colorRampNode.color_ramp.elements[1].position = 0.0
								colorRampNode.color_ramp.elements[0].position = 0.85
								links.new(sepXYZNode.outputs["Z"],colorRampNode.inputs["Fac"])
								
								matInfo["albedoNodeLayerGroup"].addMixLayer(currentMaskSepNode.outputs["Blue"],factorOutSocket = colorRampNode.outputs["Color"],mixType = "MULTIPLY",mixFactor = 0.3)
								"""
								if "tex_noise" in matInfo["textureNodeDict"]:
									currentMaskNode = matInfo["textureNodeDict"]["tex_noise"]
									currentPos = [currentMaskNode.location[0]-300,currentMaskNode.location[1]]
									
									currentMappingNode = nodes.new("ShaderNodeMapping")
									currentMappingNode.location = currentPos
									currentMappingNode.inputs["Scale"].default_value = (10.0,10.0,1.0)
									links.new(UVMap1Node.outputs["UV"],currentMappingNode.inputs["Vector"])
									links.new(currentMappingNode.outputs["Vector"],currentMaskNode.inputs["Vector"])
							
									matInfo["albedoNodeLayerGroup"].addMixLayer(currentMaskNode.outputs["Color"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 0.3)
								
								if "Tex_Normal" in matInfo["textureNodeDict"]:
									currentMaskNode = matInfo["textureNodeDict"]["Tex_Normal"]
									currentPos = [currentMaskNode.location[0]-300,currentMaskNode.location[1]]
									
									currentMappingNode = nodes.new("ShaderNodeMapping")
									currentMappingNode.location = currentPos
									currentMappingNode.inputs["Scale"].default_value = (10.0,10.0,1.0)
									links.new(UVMap1Node.outputs["UV"],currentMappingNode.inputs["Vector"])
									links.new(currentMappingNode.outputs["Vector"],currentMaskNode.inputs["Vector"])
							
									matInfo["albedoNodeLayerGroup"].addMixLayer(currentMaskNode.outputs["Alpha"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 0.3)
									
								if blenderMaterial.name.startswith("mainOther00"):#Shallow Water Material
									currentMaskNode = matInfo["textureNodeDict"]["Tex_Effect"]
									currentPos = [currentMaskNode.location[0]-300,currentMaskNode.location[1]]
									
									currentMappingNode = nodes.new("ShaderNodeMapping")
									currentMappingNode.location = currentPos
									currentMappingNode.inputs["Scale"].default_value = (100.0,100.0,1.0)
									links.new(UVMap1Node.outputs["UV"],currentMappingNode.inputs["Vector"])
									links.new(currentMappingNode.outputs["Vector"],currentMaskNode.inputs["Vector"])
									currentPos[0] += 600
									currentMaskSepNode = nodes.new("ShaderNodeSeparateColor")
									currentMaskSepNode.location = currentPos
									links.new(currentMaskNode.outputs["Color"],currentMaskSepNode.inputs["Color"])
									currentPos[0] += 300
									invertNode = nodes.new("ShaderNodeInvert")
									invertNode.location = currentPos
									links.new(currentMaskSepNode.outputs["Green"],invertNode.inputs["Color"])
									matInfo["albedoNodeLayerGroup"].addMixLayer(invertNode.outputs["Color"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 0.35)
						#minimap line shader
						elif matInfo["mmtrName"] == "mas_st000_02_02.mmtr":
							if "tex_lineMusk" in matInfo["textureNodeDict"]:
								matInfo["albedoNodeLayerGroup"].addMixLayer(matInfo["textureNodeDict"]["tex_lineMusk"].outputs["Color"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 1.0)
								matInfo["roughnessNodeLayerGroup"].addMixLayer(matInfo["textureNodeDict"]["tex_lineMusk"].outputs["Alpha"],factorOutSocket = None,mixType = "MIX",mixFactor = 1.0)
						elif matInfo["mmtrName"] == "mas_st000_02_03.mmtr":
							if "Tex2D_0" in matInfo["textureNodeDict"]:
								matInfo["albedoNodeLayerGroup"].addMixLayer(matInfo["textureNodeDict"]["Tex2D_0"].outputs["Color"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 1.0)
								matInfo["roughnessNodeLayerGroup"].addMixLayer(matInfo["textureNodeDict"]["Tex2D_0"].outputs["Alpha"],factorOutSocket = None,mixType = "MIX",mixFactor = 1.0)
						#minimap wall shader
						elif matInfo["mmtrName"] == "mas_st000_02_04.mmtr":
							if "Tex2D_0" in matInfo["textureNodeDict"]:
								currentMaskNode = matInfo["textureNodeDict"]["Tex2D_0"]
								currentPos = [currentMaskNode.location[0]-300,currentMaskNode.location[1]]
								
								currentMappingNode = nodes.new("ShaderNodeMapping")
								currentMappingNode.location = currentPos
								if "UV" in matInfo["mPropDict"]:
									uvPropNode = addPropertyNode(matInfo["mPropDict"]["UV"], matInfo["currentPropPos"], nodeTree)
									links.new(uvPropNode.outputs[0],currentMappingNode.inputs["Scale"])
								links.new(UVMap1Node.outputs["UV"],currentMappingNode.inputs["Vector"])
								links.new(currentMappingNode.outputs["Vector"],currentMaskNode.inputs["Vector"])
						
								currentMaskSepNode = nodes.new("ShaderNodeSeparateColor")
								currentMaskSepNode.location = currentPos
								links.new(currentMaskNode.outputs["Color"],currentMaskSepNode.inputs["Color"])
								
								mixColorNode = nodes.new("ShaderNodeMixRGB")
								mixColorNode.location = currentMaskNode.location + Vector((300,0))
								mixColorNode.inputs["Color1"].default_value = (0.065,0.065,0.065,1.0)
								mixColorNode.inputs["Color2"].default_value = (0.14,0.12,0.08,1.0)
								links.new(currentMaskSepNode.outputs["Green"],mixColorNode.inputs["Fac"])
								
								matInfo["albedoNodeLayerGroup"].addMixLayer(mixColorNode.outputs["Color"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 1.0)
								matInfo["roughnessNodeLayerGroup"].addMixLayer(currentMaskNode.outputs["Alpha"],factorOutSocket = None,mixType = "MIX",mixFactor = 1.0)
				from .blender_mhwilds_hair import addHairSpecularNodes
				addHairSpecularNodes(nodeTree,matInfo)
				from .blender_mhwilds_hair import addHairAlphaNodes
				addHairAlphaNodes(nodeTree,matInfo)
				from .blender_mhwilds_hair import addHairAOLiftNodes
				addHairAOLiftNodes(nodeTree,matInfo)
				from .blender_mhwilds_fur import add_fur_surface
				add_fur_surface(nodeTree,matInfo)
				from .blender_re_fur_strand import add_strand_surface
				add_strand_surface(nodeTree,matInfo)
				#Finish process by linking to bsdf shader
				
				
				if matInfo["cavityNodeLayerGroup"].currentOutSocket != None:#Add cavity layers into AO
					matInfo["aoNodeLayerGroup"].addMixLayer(matInfo["cavityNodeLayerGroup"].currentOutSocket,factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 0.6)
				
				normalNode = None
				normalVectorRotateNode = None
				if matInfo["normalNodeLayerGroup"].currentOutSocket != None:
					
					normalNode = nodes.new("ShaderNodeNormalMap")
					normalNode.location = (matInfo["normalNodeLayerGroup"].currentOutSocket.node.location[0] + 300,matInfo["normalNodeLayerGroup"].currentOutSocket.node.location[1])
					"""
					if matInfo["isNRRT"]:
						normalNode.inputs["Strength"].default_value = .4
					"""
					
					links.new(matInfo["normalNodeLayerGroup"].currentOutSocket,normalNode.inputs["Color"])
					if matInfo["detailNormalSocket"] == None:
						links.new(normalNode.outputs["Normal"],nodeBSDF.inputs["Normal"])
					else:
						detailNodeLoc = matInfo["detailNormalSocket"].node.location
						if "geometryNode" in nodeTree.nodes:#Changed this from tex coord normal to geometry normal, so that the normals don't break when the model rotates
							geometryNode = nodeTree.nodes["geometryNode"]
						else:
							geometryNode = nodeTree.nodes.new("ShaderNodeNewGeometry")
							geometryNode.name = "geometryNode"
							geometryNode.location = (-800,400)
						crossProductNode =  nodeTree.nodes.new("ShaderNodeVectorMath")
						crossProductNode.location = (detailNodeLoc[0] + 300,detailNodeLoc[1]+300)
						crossProductNode.operation = "CROSS_PRODUCT"
						links.new(matInfo["detailNormalSocket"],crossProductNode.inputs[0])
						links.new(geometryNode.outputs["Normal"],crossProductNode.inputs[1])
						
						dotProductNode = nodeTree.nodes.new("ShaderNodeVectorMath")
						dotProductNode.location = (detailNodeLoc[0] + 300,detailNodeLoc[1])
						dotProductNode.operation = "DOT_PRODUCT"
						links.new(matInfo["detailNormalSocket"],dotProductNode.inputs[0])
						links.new(geometryNode.outputs["Normal"],dotProductNode.inputs[1])
						
						arcCosineNode =  nodeTree.nodes.new("ShaderNodeMath")
						arcCosineNode.location = (detailNodeLoc[0] + 600,detailNodeLoc[1])
						arcCosineNode.operation = "ARCCOSINE"
						links.new(dotProductNode.outputs["Value"],arcCosineNode.inputs[0])
						
						normalVectorRotateNode = nodeTree.nodes.new("ShaderNodeVectorRotate")
						normalVectorRotateNode.location = (detailNodeLoc[0] + 900,detailNodeLoc[1])
						normalVectorRotateNode.invert = True
						
						links.new(normalNode.outputs["Normal"],normalVectorRotateNode.inputs["Vector"])
						links.new(crossProductNode.outputs["Vector"],normalVectorRotateNode.inputs["Axis"])
						links.new(arcCosineNode.outputs["Value"],normalVectorRotateNode.inputs["Angle"])
						
						links.new(normalVectorRotateNode.outputs["Vector"],nodeBSDF.inputs["Normal"])
						
				if "BaseShiftMap" in matInfo["textureNodeDict"] or "BaseAnisoShiftMap" in matInfo["textureNodeDict"] :
					#TODO Add proper hair setup here, this is a hacky temporary setup
					shiftNodeName = "BaseShiftMap" if "BaseShiftMap" in matInfo["textureNodeDict"] else "BaseAnisoShiftMap"
					fresnelNode = nodes.new("ShaderNodeFresnel")
					fresnelNode.location = matInfo["textureNodeDict"][shiftNodeName].location + Vector((300,0))
					links.new(matInfo["textureNodeDict"][shiftNodeName].outputs["Alpha"],fresnelNode.inputs["IOR"])
					if normalNode != None:
						links.new(normalNode.outputs["Normal"],fresnelNode.inputs["Normal"])
					fresnelClampNode = nodes.new("ShaderNodeClamp")
					fresnelClampNode.location = fresnelNode.location + Vector((300,0))
					fresnelClampNode.inputs["Max"].default_value = 0.75
					links.new(fresnelNode.outputs["Fac"],fresnelClampNode.inputs["Value"])
					
					matInfo["metallicNodeLayerGroup"].addMixLayer(fresnelClampNode.outputs["Result"])
				if matInfo["gameName"] != "MHWILDS":
					baseNormalLinks = nodeBSDF.inputs["Normal"].links
					baseNormalSocket = baseNormalLinks[0].from_socket if len(baseNormalLinks) else None
					furNormalSocket = fur_world_normal(nodeTree,matInfo,baseNormalSocket)
					if furNormalSocket != baseNormalSocket:
						links.new(furNormalSocket,nodeBSDF.inputs["Normal"])
				if matInfo["gameName"] == "MHWILDS":
					mappedNormalSocket = None
					if normalVectorRotateNode != None:
						mappedNormalSocket = normalVectorRotateNode.outputs["Vector"]
					elif normalNode != None:
						mappedNormalSocket = normalNode.outputs["Normal"]
					mappedNormalSocket=fur_world_normal(nodeTree,matInfo,mappedNormalSocket)
					if mappedNormalSocket is not None:links.new(mappedNormalSocket,nodeBSDF.inputs["Normal"])
					#Same order as the shaders: thin film, panorama, then the FakeSphere add
					if "FxMap" in matInfo["textureNodeDict"]:
						addMHWildsFilmNodes(nodeTree,matInfo,mappedNormalSocket)
					if "Fixed_AlphaMap" in matInfo["textureNodeDict"]:
						addMHWildsFixedAlphaNodes(nodeTree,matInfo)
					if "PanoramaMap" in matInfo["textureNodeDict"]:
						addMHWildsPanoramaNodes(nodeTree,matInfo,mappedNormalSocket)
					if "FakeSphere_ALBAMap" in matInfo["textureNodeDict"] or "ToonFakeSphereMap" in matInfo["textureNodeDict"]:
						addMHWildsFakeSphereNodes(nodeTree,matInfo,mappedNormalSocket)
					if "EmissiveMap" in matInfo["textureNodeDict"]:
						addMHWildsEmissiveNodes(nodeTree,matInfo)
					addMHWildsMultiBlendEmissionMask(nodeTree,matInfo)
					from .blender_nodes_re_mdf import addMHWildsBasecolorToEmissiveNodes
					addMHWildsBasecolorToEmissiveNodes(nodeTree,matInfo)
					from .blender_nodes_re_mdf import addMHWildsAntiTranslucentNodes
					addMHWildsAntiTranslucentNodes(nodeTree,matInfo,nodeBSDF)
				if matInfo["aoNodeLayerGroup"].currentOutSocket != None and not matInfo["disableAO"]:
					#This isn't the correct way to apply AO but EEVEE has no good ways of doing AO maps that doesn't have downsides (such as killing screenspace reflections and subsurface)
					
					aoNode = nodes.new("ShaderNodeAmbientOcclusion")
					
					links.new(matInfo["aoNodeLayerGroup"].currentOutSocket,aoNode.inputs["Color"])
					if normalVectorRotateNode != None:#Use combined detail normal
						links.new(normalVectorRotateNode.outputs["Vector"],aoNode.inputs["Normal"])
					elif normalNode != None:
						links.new(normalNode.outputs["Normal"],aoNode.inputs["Normal"])
					matInfo["albedoNodeLayerGroup"].addMixLayer(aoNode.outputs["Color"],aoNode.outputs["AO"],mixType = "MULTIPLY")
				
				
				if matInfo["albedoNodeLayerGroup"].currentOutSocket != None:
					links.new(matInfo["albedoNodeLayerGroup"].currentOutSocket,nodeBSDF.inputs["Base Color"])
				
				
				if matInfo["roughnessNodeLayerGroup"].currentOutSocket != None:
					clampNode = nodes.new("ShaderNodeClamp")
					clampNode.location = (matInfo["roughnessNodeLayerGroup"].currentOutSocket.node.location[0]+300,matInfo["roughnessNodeLayerGroup"].currentOutSocket.node.location[1])
					links.new(matInfo["roughnessNodeLayerGroup"].currentOutSocket,clampNode.inputs["Value"])
					links.new(clampNode.outputs["Result"],nodeBSDF.inputs["Roughness"])
				
				if matInfo["metallicNodeLayerGroup"].currentOutSocket != None:
					clampNode = nodes.new("ShaderNodeClamp")
					clampNode.location = (matInfo["metallicNodeLayerGroup"].currentOutSocket.node.location[0]+300,matInfo["metallicNodeLayerGroup"].currentOutSocket.node.location[1])
					
					links.new(clampNode.outputs["Result"],nodeBSDF.inputs["Metallic"])
					metallicNode = None
					if "Metallic" in matInfo["mPropDict"]:
						metallicNode = addPropertyNode(matInfo["mPropDict"]["Metallic"], matInfo["currentPropPos"], nodeTree)
						#matInfo["metallicNodeLayerGroup"].addMixLayer(metallicNode.outputs["Value"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 1.0)
					elif "Metallic_Param" in matInfo["mPropDict"]:
						metallicNode = addPropertyNode(matInfo["mPropDict"]["Metallic_Param"], matInfo["currentPropPos"], nodeTree)
						#matInfo["metallicNodeLayerGroup"].addMixLayer(metallicNode.outputs["Value"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 1.0)
					elif "MetalParam" in matInfo["mPropDict"]:
						metallicNode = addPropertyNode(matInfo["mPropDict"]["MetalParam"], matInfo["currentPropPos"], nodeTree)
						#matInfo["metallicNodeLayerGroup"].addMixLayer(metallicNode.outputs["Value"],factorOutSocket = None,mixType = "MULTIPLY",mixFactor = 1.0)
					
					
					if matInfo["isDielectric"]:
						invertNode = nodes.new("ShaderNodeInvert")
						invertNode.location = (matInfo["metallicNodeLayerGroup"].currentOutSocket.node.location[0]+300,matInfo["metallicNodeLayerGroup"].currentOutSocket.node.location[1])
						links.new(matInfo["metallicNodeLayerGroup"].currentOutSocket,invertNode.inputs["Color"])
						
						if metallicNode != None:
						
							multNode = nodes.new("ShaderNodeMath")
							multNode.location = invertNode.location + Vector((300,0))
							multNode.operation = "MULTIPLY"
							
							links.new(invertNode.outputs["Color"],multNode.inputs[0])
							links.new(metallicNode.outputs["Value"],multNode.inputs[1])
							links.new(matInfo["metallicNodeLayerGroup"].currentOutSocket,clampNode.inputs["Value"])
							links.new(multNode.outputs["Value"],clampNode.inputs["Value"])
						else:
							links.new(invertNode.outputs["Color"],clampNode.inputs["Value"])
					else:
						if metallicNode != None:
						
							multNode = nodes.new("ShaderNodeMath")
							multNode.location = matInfo["metallicNodeLayerGroup"].nodeLoc + Vector((300,0))
							multNode.operation = "MULTIPLY"
							
							links.new(matInfo["metallicNodeLayerGroup"].currentOutSocket,multNode.inputs[0])
							links.new(metallicNode.outputs["Value"],multNode.inputs[1])
							links.new(multNode.outputs["Value"],clampNode.inputs["Value"])
						else:
							links.new(matInfo["metallicNodeLayerGroup"].currentOutSocket,clampNode.inputs["Value"])
				
				if matInfo["emissionColorNodeLayerGroup"].currentOutSocket != None:
					
					if bpy.app.version < (4,0,0):
						links.new(matInfo["emissionColorNodeLayerGroup"].currentOutSocket,nodeBSDF.inputs["Emission"])
				
					else:#I swear Blender changes things just to break addon compatibility
					#I had to dig through the source code just to find the actual name of this socket since it's not listed anywhere and Blender only gives you it's index :/
						links.new(matInfo["emissionColorNodeLayerGroup"].currentOutSocket,nodeBSDF.inputs["Emission Color"])
				
						
				if matInfo["emissionStrengthNodeLayerGroup"].currentOutSocket != None:
					emissionClampNode = nodes.new("ShaderNodeClamp")#Prevent negative emission values
					emissionClampNode.location = (matInfo["emissionStrengthNodeLayerGroup"].nodeLoc[0] + 300, matInfo["emissionStrengthNodeLayerGroup"].nodeLoc[1])
					emissionClampNode.inputs["Max"].default_value = 9999
					links.new(matInfo["emissionStrengthNodeLayerGroup"].currentOutSocket,emissionClampNode.inputs["Value"])
					links.new(emissionClampNode.outputs["Result"],nodeBSDF.inputs["Emission Strength"])
					
				
				alphaClippingNode = None
				#if hasAlpha:
				if matInfo["alphaSocket"] != None:
					
					
					clippingThresholdOutSocket = None

					if "Nuki" in matInfo["mPropDict"]:#I wish capcom didn't use 1000 different names for the same thing
						#clippingThresholdNode = addPropertyNode(matInfo["mPropDict"]["Nuki"], matInfo["currentPropPos"], nodeTree)
						nukiNode = addPropertyNode(matInfo["mPropDict"]["Nuki"], matInfo["currentPropPos"], nodeTree)
						if "UseNuki_Dissolve" in matInfo["mPropDict"]:
							useNukiNode = addPropertyNode(matInfo["mPropDict"]["UseNuki_Dissolve"], matInfo["currentPropPos"], nodeTree)
							dissolveNode = addPropertyNode(matInfo["mPropDict"]["Nuki_Dissolve"], matInfo["currentPropPos"], nodeTree)
							
							mixNukiNode = nodes.new("ShaderNodeMixRGB")
							mixNukiNode.location = useNukiNode.location + Vector((300,0))
							links.new(nukiNode.outputs["Value"],mixNukiNode.inputs["Color1"])
							links.new(dissolveNode.outputs["Value"],mixNukiNode.inputs["Color2"])
							links.new(useNukiNode.outputs["Value"],mixNukiNode.inputs["Fac"])
							clippingThresholdOutSocket = mixNukiNode.outputs["Color"]
							
						else:
							clippingThresholdOutSocket = nukiNode.outputs["Value"]
					elif "Nuki_Dissolve" in matInfo["mPropDict"]:
						dissolveNode = addPropertyNode(matInfo["mPropDict"]["Nuki_Dissolve"], matInfo["currentPropPos"], nodeTree)
						clippingThresholdOutSocket = dissolveNode.outputs["Value"]
					
					#Using this as the clipping threshold might not be right but certain things don't work correctly if it's the default threshold instead
					elif "AlphaTestRef" in matInfo["mPropDict"]:
						dissolveNode = addPropertyNode(matInfo["mPropDict"]["AlphaTestRef"], matInfo["currentPropPos"], nodeTree)
						clippingThresholdOutSocket = dissolveNode.outputs["Value"]
					#	correctionNode = nodes.new("ShaderNodeMath")
					#	correctionNode.location =  (dissolveNode.location[0] + 300,dissolveNode.location[1])
					#	correctionNode.operation = "SUBTRACT"
					#	correctionNode.inputs[0].default_value = 1
					#	links.new(dissolveNode.outputs["Value"],correctionNode.inputs[1])
					#	clippingThresholdOutSocket = correctionNode.outputs["Value"]
					
	
					elif "DissolveThreshold" in matInfo["mPropDict"]:
						dissolveNode = addPropertyNode(matInfo["mPropDict"]["DissolveThreshold"], matInfo["currentPropPos"], nodeTree)
						clippingThresholdOutSocket = dissolveNode.outputs["Value"]
					
					wildsCoverageNode = addMHWildsAlphaCoverageNodes(nodeTree,matInfo)
					if wildsCoverageNode != None:
						alphaClippingNode = wildsCoverageNode
						links.new(wildsCoverageNode.outputs["Value"],nodeBSDF.inputs["Alpha"])
					elif "hairShadow" in matInfo and not matInfo["isAlphaBlend"]:
						links.new(hair_opacity(nodeTree, matInfo), nodeBSDF.inputs["Alpha"])
					elif not matInfo["isAlphaBlend"] and "reflectivetransparent" not in matInfo["mmtrName"] and "alphadissolve" not in matInfo["mmtrName"] and "decal_basealpha" not in matInfo["mmtrName"]:
						
						
						if "hair" not in matInfo["mmtrName"] and "BaseAlphaMap" not in matInfo["textureNodeDict"]:
							alphaClippingNode = nodes.new("ShaderNodeMath")
							alphaClippingNode.location = nodeBSDF.location + Vector((-300,-400))
							alphaClippingNode.operation = "GREATER_THAN"
							alphaClippingNode.outputs["Value"].default_value = 1.0
							
							
							links.new(alphaClippingNode.outputs["Value"],nodeBSDF.inputs["Alpha"])
							if clippingThresholdOutSocket != None:
								links.new(clippingThresholdOutSocket,alphaClippingNode.inputs[1])
							
							if matInfo["alphaSocket"] != None:
								
								links.new(matInfo["alphaSocket"],alphaClippingNode.inputs[0])
						else:#Hack to bypass clipping because alpha clipping with hair is being a pain
							if matInfo["alphaSocket"] != None: 
								links.new(matInfo["alphaSocket"],nodeBSDF.inputs["Alpha"])
					else:
						if bpy.app.version < (4,2,0):
							matInfo["blenderMaterial"].blend_method = "BLEND"
							matInfo["blenderMaterial"].shadow_method = "NONE"
						else:
							matInfo["blenderMaterial"].surface_render_method = "BLENDED"
							matInfo["blenderMaterial"].use_transparent_shadow = True
							matInfo["disableShadowCast"] = True
						
						links.new(matInfo["alphaSocket"],nodeBSDF.inputs["Alpha"])
					#Blender removed blend and shadow method in 4.2+ so everything will just be alpha hashed now
					#blenderMaterial.blend_method = "CLIP"
					#blenderMaterial.shadow_method = "CLIP"
				
				if matInfo["sheenSocket"] != None:
					if bpy.app.version < (4,0,0):
						links.new(matInfo["sheenSocket"],nodeBSDF.inputs["Sheen"])
					else:
						links.new(matInfo["sheenSocket"],nodeBSDF.inputs["Sheen Weight"])
				
				if isMHWildsSkinEdit(matInfo):
					addMHWildsSkinSSSNodes(nodeTree,matInfo,nodeBSDF)
				elif "skinWeight" in matInfo:
					weight = nodeBSDF.inputs.get("Subsurface Weight") or nodeBSDF.inputs.get("Subsurface")
					if weight is not None:
						links.new(matInfo["skinWeight"], weight)
				elif matInfo["subsurfaceSocket"] != None:
					if matInfo["gameName"] == "MHWILDS":
						if "SSSProfile" in matInfo["mPropDict"] and matInfo["mPropDict"]["SSSProfile"].propValue[0] == 1.0:#Skin SSS profile
							sssParamNode = None
							if "SSSParam" in matInfo["mPropDict"]:
								sssParamNode = addPropertyNode(matInfo["mPropDict"]["SSSParam"], matInfo["currentPropPos"], nodeTree)
							
							sssMultNode = nodes.new("ShaderNodeMath")
							sssMultNode.location = matInfo["subsurfaceSocket"].node.location + Vector((300,0))
							sssMultNode.operation = "MULTIPLY"
							
							links.new(matInfo["subsurfaceSocket"],sssMultNode.inputs[0])
							sssMultNode.inputs[1].default_value = 1.0
							if sssParamNode != None:
								links.new(sssParamNode.outputs["Value"],sssMultNode.inputs[1])
							if "Subsurface Weight" in nodeBSDF.inputs:	
								links.new(sssMultNode.outputs["Value"],nodeBSDF.inputs["Subsurface Weight"])	
				#Mix Shaders
				
				currentPos = [nodeBSDF.location[0]+300,nodeBSDF.location[1]]
				
				if matInfo.get("packedMask"):
					add_backlighting(nodeTree, matInfo, nodeBSDF)
				elif IMPORT_TRANSLUCENT and matInfo["translucentSocket"] != None and ("Translucency" in matInfo["mPropDict"] or "Translucency_Param" in matInfo["mPropDict"]) and ("wing" in matInfo["mmtrName"] or "hair" in matInfo["mmtrName"]) and matInfo["gameName"] != "DMC5":
					
					gammaNode = nodes.new("ShaderNodeGamma")#Needs a gamma change for the mixed shader nodes to look right
					gammaNode.location = currentPos
					gammaNode.inputs["Gamma"].default_value = 0.65
					if matInfo["albedoNodeLayerGroup"].currentOutSocket != None:
						links.new(matInfo["albedoNodeLayerGroup"].currentOutSocket,gammaNode.inputs["Color"])
					 
					
					currentPos[0] += 300
					
					translucentNode = nodes.new("ShaderNodeBsdfTranslucent")
					translucentNode.location = currentPos
					links.new(gammaNode.outputs["Color"],translucentNode.inputs["Color"])
					if normalNode != None: 
						links.new(normalNode.outputs["Normal"],translucentNode.inputs["Normal"])
					currentPos[0] += 300
					
					translucentParam = None
					baseTranslucentParam = None
					if "Translucency" in matInfo["mPropDict"]:
						translucentParam = addPropertyNode(matInfo["mPropDict"]["Translucency"], matInfo["currentPropPos"], nodeTree)
						if "BaseTranslucency" in matInfo["mPropDict"]:
							baseTranslucentParam = addPropertyNode(matInfo["mPropDict"]["BaseTranslucency"], matInfo["currentPropPos"], nodeTree)
					elif "Translucency_Param" in matInfo["mPropDict"]:
						translucentParam = addPropertyNode(matInfo["mPropDict"]["Translucency_Param"], matInfo["currentPropPos"], nodeTree)
					
					
					if translucentParam != None:
						translucentMultNode = nodes.new("ShaderNodeMath")
						translucentMultNode.location = currentPos
						translucentMultNode.operation = "MULTIPLY"
						
						
						
						currentPos[0] += 300
						if baseTranslucentParam != None:
							baseTranslucentMultNode = nodes.new("ShaderNodeMath")
							baseTranslucentMultNode.location = currentPos
							baseTranslucentMultNode.operation = "MULTIPLY"
							currentPos[0] += 300
							
							links.new(baseTranslucentParam.outputs["Value"],baseTranslucentMultNode.inputs[0])
							links.new(translucentParam.outputs["Value"],baseTranslucentMultNode.inputs[1])
							links.new(matInfo["translucentSocket"],translucentMultNode.inputs[0])
							links.new(baseTranslucentMultNode.outputs["Value"],translucentMultNode.inputs[1])
						else:
							links.new(matInfo["translucentSocket"],translucentMultNode.inputs[0])
							links.new(translucentParam.outputs["Value"],translucentMultNode.inputs[1])
					multNode = nodes.new("ShaderNodeMath")#Apply alpha to translucent factor
					multNode.location = currentPos
					multNode.operation = "MULTIPLY"
					if translucentParam == None:
						links.new(matInfo["translucentSocket"],multNode.inputs[0])
					else:
						links.new(translucentMultNode.outputs["Value"],multNode.inputs[0])
					multNode.inputs[1].default_value = 1.0
					if alphaClippingNode != None:
						links.new(alphaClippingNode.outputs["Value"],multNode.inputs[1])
					currentPos[0] += 300
					mixShader = nodes.new("ShaderNodeMixShader")
					mixShader.location = currentPos
					links.new(matInfo["currentShaderOutput"],mixShader.inputs[1])
					links.new(translucentNode.outputs["BSDF"],mixShader.inputs[2])
					links.new(multNode.outputs["Value"],mixShader.inputs["Fac"])
					
					matInfo["currentShaderOutput"] = mixShader.outputs["Shader"]
					currentPos[0] += 300
					
				from .blender_nodes_re_mdf import addMHWildsRoughTransparentTintNodes
				addMHWildsRoughTransparentTintNodes(nodeTree,matInfo,nodeBSDF)
				if matInfo["disableShadowCast"]:
					#Blender 4.2 made it such a pain to disable shadow casting on a material
					#Used to be just a drop down menu :/
					transparentNode = nodes.new("ShaderNodeBsdfTransparent")
					transparentNode.location = currentPos
					currentPos[0] += 300
					
					lightPathNode = nodes.new("ShaderNodeLightPath")
					lightPathNode.location = currentPos
					currentPos[0] += 300
					
					mixShader = nodes.new("ShaderNodeMixShader")
					mixShader.location = currentPos
					links.new(matInfo["currentShaderOutput"],mixShader.inputs[1])
					links.new(transparentNode.outputs["BSDF"],mixShader.inputs[2])
					links.new(lightPathNode.outputs["Is Shadow Ray"],mixShader.inputs["Fac"])
					matInfo["currentShaderOutput"] = mixShader.outputs["Shader"]
				
				#if blenderMaterial.blend_method == "OPAQUE":#Remove alpha connection if the material doesn't have alpha enabled. ATOS causes black spots otherwise.
				#	if len(nodeBSDF.inputs['Alpha'].links) > 0:
				#		alphaLink = nodeBSDF.inputs['Alpha'].links[0]
				#		blenderMaterial.node_tree.links.remove(alphaLink)
				
				if loadUnusedProps:
					for prop in matInfo["mPropDict"].values():
						propNode = addPropertyNode(prop,currentPropPos,blenderMaterial.node_tree)
				
				
				#Fix array image dependency cycle
				for arrayImageNodeName in arrayImageNodeList:
					arrayImageNode = nodeTree.nodes[arrayImageNodeName]
					#Get the source of vector input if it's connected and connect it directly to the array images to fix the dependency loop
					if arrayImageNode.inputs["Vector"].links:	
						linkSource = arrayImageNode.inputs["Vector"].links[0].from_socket
						#print(arrayImageNode.inputs["Vector"].links[0].from_socket.node.name)
					else:
						linkSource = None
					for link in arrayImageNode.outputs["Vector"].links:
						if linkSource == None:
							nodeTree.links.remove(link)
						else:
							links.new(linkSource,link.to_socket)
				from .blender_nodes_re_mdf import addBackfaceCullingNodes
				matInfo["currentShaderOutput"] = addBackfaceCullingNodes(nodeTree,blenderMaterial,matInfo["currentShaderOutput"])
				links.new(matInfo["currentShaderOutput"],nodeMaterialOutput.inputs["Surface"])
				if arrangeNodes:
					#TODO Force blender to update node dimensions so that a large margin doesn't need to be used as a workaround
					arrangeNodeTree(blenderMaterial.node_tree,margin_x = 300,margin_y = 300,centerNodes = True)
			except Exception as err:
				raiseWarning(f"Material Importing Failed ({str(materialName)}). Error During Node Detection. \nIf you're on the latest version of RE Mesh Editor, please report this error.")
				traceback.print_exception(type(err), err, err.__traceback__)
				inErrorState = True
		else:
			print("Material \"" + materialName + "\" is not in the MDF, cannot import")
	
	
	errorFileSet.clear()
	loadedImageDict.clear()
	unload_texconv()
	if inErrorState:
		showErrorMessageBox("An error occurred while importing materials. See the Window > Toggle System Console for details.")
	else:
		print("Finished loading materials.")
	from ..sfur.blender_sfur_preview import request_update
	for _material in meshMaterialDict.values():request_update(_material)
	return not inErrorState
