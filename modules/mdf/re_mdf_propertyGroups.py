#Author: NSA Cloud
import bpy
import os
from .file_re_mdf import MDF_FLAG_LAYOUTS,getMDFFlagLayout,combineMDFFlags,splitMDFFlags,getMDFFlagField,setMDFFlagField
from .re_mdf_shading_types import shadingTypeNames
from bpy.props import (StringProperty,
					   BoolProperty,
					   IntProperty,
					   FloatProperty,
					   FloatVectorProperty,
					   EnumProperty,
					   PointerProperty,
					   CollectionProperty
					   )

from .file_re_mdf import gameNameMDFVersionDict
from .blender_re_mesh_mdf import importMDF
from .re_mdf_presets import reloadPresets
from .re_mdf_param_profiles import profileForMaterial
from ..i18n import T
from ..mesh.mmtr_weight_limits import forgetLookups,getMMTRWeightLabel,getMaterialNativesRoot,getMixedBoneWeights
from .re_mdf_live_preview import STRUCTURAL_PROPS,propertyValues,updatePropertyNode,requestLivePreviewUpdate





def getUsableProps(propFileList):
	propSet = set()
	path = os.path.split(__file__)[0]
	for file in propFileList:
		f = open(os.path.join(path,file),"r")
		for line in f.readlines():
			if "addPropertyNode(matInfo[\"mPropDict\"]" in line:
				propName = line.split("addPropertyNode(matInfo[\"mPropDict\"][\"")[1].split("\"]",1)[0]
				propSet.add(propName)
		f.close()
	return propSet
try:
	editablePropsSet = getUsableProps(
	propFileList = [
		
		"blender_re_mesh_mdf.py",
		"blender_nodes_re_mdf.py",])
except Exception as err:
	print(f"Unable to load usable properties - {str(err)}")
	editablePropsSet = set()
try:
	from .blender_nodes_re_mdf import MHWILDS_LIVE_PROPS
	editablePropsSet.update(MHWILDS_LIVE_PROPS)
except Exception as err:
	print(f"Unable to load MH Wilds preview properties - {str(err)}")
from .blender_re_packed import LIVE_PROPERTIES
editablePropsSet.update(LIVE_PROPERTIES)
editablePropsSet.update(STRUCTURAL_PROPS)
#print(editablePropsSet)

def filterMDFCollection(self, collection):
    return True if ((collection.get("~TYPE") == "RE_MDF_COLLECTION") or (".mdf2" in collection.name)) else False

def filterMeshCollection(self, collection):
    return True if ((collection.get("~TYPE") == "RE_MESH_COLLECTION") or (".mesh" in collection.name)) else False

def filterSFurCollection(self, collection):
    return True if ((collection.get("~TYPE") == "RE_SFUR_COLLECTION") or (".sfur" in collection.name)) else False


def linkBlenderMaterial(materialObj,materialName):
	
	#Check if material name is used more than once, link it if it's only used once
	matchCount = 0
	materialKey = None
	for mat in bpy.data.materials.keys():
		if materialName == mat.split(".",1)[0]:
			materialKey = mat
			matchCount += 1
	if matchCount == 1:
		#print(f"Linked {materialObj.name} to {bpy.data.materials[materialKey]} (Fast)")
		materialObj.re_mdf_material.linkedMaterial = bpy.data.materials[materialKey]
	elif matchCount > 1:
		#If there's more than one material with the same name, search for a mesh collection with the same name as the mdf and find the material assigned to an object
		mdfCollectionName = None#Get first mdf collection linked to material obj
		for collection in materialObj.users_collection:
			if ".mdf2" in collection.name:
				mdfCollectionName = collection.name
		
		if mdfCollectionName != None:
			meshCollection = bpy.data.collections.get(mdfCollectionName.replace(".mdf2",".mesh",1).replace("_v00","",1).replace("_Mat","",1),None)
			
			if meshCollection != None:
				meshObj = None#Mesh object with mdf material assigned to it
				for obj in meshCollection.all_objects:
					if obj.type == "MESH":
						if materialName in obj.name and "__" in obj.name:
							if materialName == obj.name.split("__",1)[1].split(".")[0]:
								meshObj = obj
								break
				if meshObj != None:
					for material in meshObj.data.materials:
						if material.name.split(".")[0] == materialName:
							materialObj.re_mdf_material.linkedMaterial = material
							#print(f"Linked {materialObj.name} to {material} (Slow)")
							break						

def update_mdfCollection(self, context):#Set mesh collection automatically if it exists when active mdf is changed
	if self.mdfCollection != None and self.mdfCollection.name.replace(".mdf2",".mesh") in bpy.data.collections:
		self.meshCollection = bpy.data.collections[self.mdfCollection.name.replace(".mdf2",".mesh")]
								
def update_materialNodes(self,context):
	if self.prop_name not in editablePropsSet:
		return
	obj = self.id_data
	if obj.re_mdf_material.linkedMaterial == None:
		linkBlenderMaterial(obj,obj.re_mdf_material.materialName)
	material = obj.re_mdf_material.linkedMaterial
	if material == None or material.node_tree == None:
		return
	updatePropertyNode(material.node_tree,self.prop_name,propertyValues(self))
	from ..sfur.blender_sfur_preview import sync_material_property
	sync_material_property(material,self.prop_name,propertyValues(self))
	requestLivePreviewUpdate(obj,self.prop_name)
	if self.prop_name in ("Fur_Push","Fur_Stand"):
		from ..sfur.blender_sfur_preview import request_update
		request_update(material)

def update_modDirectoryRelPathToAbs(self,context):
	try:
		
		if "//" in self.modDirectory:
			#print("updated path")
			self.modDirectory = os.path.realpath(bpy.path.abspath(self.modDirectory))
	except:
		pass
def update_textureDirectoryRelPathToAbs(self,context):
	try:
		if "//" in self.textureDirectory:
			#print("updated path")
			self.textureDirectory = os.path.realpath(bpy.path.abspath(self.textureDirectory))
	except:
		pass
def update_listFilter(self, context):
	context.area.tag_redraw()
	
def getMaterialObjectName(prefix, materialObj):
	#"Material 00 (Jacket_Mat) - 4wt": weights per vertex the MMTR reads, left out when unknown.
	#"- 8wt + 6wt 1024 Bone": vertices that use bones above 255 keep fewer weights.
	#Only the text in the brackets is the material name (reindexMaterials reads it back).
	reMDFMaterial = materialObj.re_mdf_material
	limit,mixedBones = getMMTRWeightLabel(getMaterialGameName(materialObj), reMDFMaterial.mmtrPath, getMaterialNativesRoot(materialObj))
	suffix = f" - {limit}wt" if limit is not None else ""
	if mixedBones:
		suffix = f"{suffix} + {getMixedBoneWeights(limit)}wt 1024 Bone" if suffix else " - 1024 Bone"
	return f"{prefix} ({reMDFMaterial.materialName}){suffix}"

def refreshWeightLabels():
	#Search the MMTR files again and rename the MDF material objects to match
	forgetLookups()
	materials = [obj for obj in bpy.data.objects if obj.get("~TYPE") == "RE_MDF_MATERIAL"]
	for obj in materials:
		if "(" in obj.name:
			obj.name = getMaterialObjectName(obj.name.split("(",1)[0].rstrip(), obj)
	return materials

def update_materialName(self, context):
	parentObj = self.id_data
	try:
		#print(parentObj)
		if parentObj != None:
			split = parentObj.name.split("(",1)
			prefix = split[0].rstrip() if len(split) == 2 else "Material 00"
			parentObj.name = getMaterialObjectName(prefix, parentObj)
	except:
		pass

def update_mmtrPath(self, context):
	parentObj = self.id_data
	if parentObj.get("~TYPE") == "RE_MDF_MATERIAL" and "(" in parentObj.name:
		update_materialName(self, context)

def getMaterialGameName(materialObj):
	gameName = materialObj.re_mdf_material.gameName if materialObj != None else ""
	if not gameName:
		gameName = bpy.context.scene.re_mdf_toolpanel.activeGame
	return gameName

def getFlagsLayout(flagsGroup):
	#Flag layout of the MDF version of the material owning flagsGroup
	return getMDFFlagLayout(gameNameMDFVersionDict.get(getMaterialGameName(flagsGroup.id_data),-1))

ALL_FLAG_NAMES = tuple(dict.fromkeys(field[0] for _,layout in MDF_FLAG_LAYOUTS for field in layout))

def update_FlagsFromInt(self, context):
	if not self.internal_changingFlagValues:
		try:
			value = combineMDFFlags(self.flagIntValue,self.flagIntValueB)
			fieldValues = {field[0]:getMDFFlagField(value,field) for field in getFlagsLayout(self)}
			self.internal_changingFlagValues = True
			for fieldName in ALL_FLAG_NAMES:
				setattr(self,fieldName,fieldValues.get(fieldName,0))
			self.internal_changingFlagValues = False
		except:
			self.internal_changingFlagValues = False
def update_IntFromFlags(self, context):
	if not self.internal_changingFlagValues:
		try:
			#Bits without a name in this version are kept
			value = combineMDFFlags(self.flagIntValue,self.flagIntValueB)
			for field in getFlagsLayout(self):
				value = setMDFFlagField(value,field,getattr(self,field[0]))
			self.internal_changingFlagValues = True
			self.flagIntValue,self.flagIntValueB = splitMDFFlags(value)
			self.internal_changingFlagValues = False
		except:
			self.internal_changingFlagValues = False
class MDFToolPanelPropertyGroup(bpy.types.PropertyGroup):
	
	def getMaterialPresets(self,context):
		return reloadPresets(context.scene.re_mdf_toolpanel.activeGame)

	mdfCollection: bpy.props.PointerProperty(
		name="",
		description = "Set the collection containing the MDF file to edit.\nHint: MDF collections are blue.\nYou can create a new MDF collection by pressing the \"Create MDF Collection\" button",
		type=bpy.types.Collection,
		poll = filterMDFCollection,
		update = update_mdfCollection
		)
	activeGame: EnumProperty(
		name="",
		description="Set the game to determine which presets to use and which chunk paths to read textures from",
		items=[ 
				("DMC5", "Devil May Cry 5", ""),
				("RE2", "Resident Evil 2", ""),
				("RE3", "Resident Evil 3", ""),
				("MHRSB", "Monster Hunter Rise", ""),
				("RE8", "Resident Evil 8", ""),
				("RE2RT", "Resident Evil 2 Ray Tracing", ""),
				("RE3RT", "Resident Evil 3 Ray Tracing", ""),
				("RE7RT", "Resident Evil 7 Ray Tracing", ""),
				("RE4", "Resident Evil 4", ""),
				("SF6", "Street Fighter 6", ""),
				("DD2", "Dragon's Dogma 2", ""),
				("KG", "Kunitsu-Gami", ""),
				("DR", "Dead Rising", ""),
				("ONI2", "Onimusha 2", ""),
				("MHWILDS", "Monster Hunter Wilds", ""),
				("PRAG", "Pragmata", ""),
				("MHS3", "Monster Hunter Stories 3", ""),
				("ONIWOTS", "Onimusha: Way of the Sword", ""),
				("RE9", "Resident Evil 9", ""),
			  ]
		)
	materialPresets: EnumProperty(
		name="",
		description="Set preset to be used by Add Material Preset button",
		items= getMaterialPresets
		)
	meshCollection: bpy.props.PointerProperty(
		name="",
		description = "Set the mesh collection to apply the active MDF collection to.\nHint: Mesh collections are red",
		type=bpy.types.Collection,
		poll = filterMeshCollection
		)
	sFurCollection: bpy.props.PointerProperty(
		name="",
		description = "Set the sfur collection to be edited.",
		type=bpy.types.Collection,
		poll = filterSFurCollection
		)
	modDirectory: bpy.props.StringProperty(
		name="",
		subtype = "DIR_PATH",
		description = "Set the natives directory of your mod.\nThis is used by \"Apply Active MDF\" and \"Copy Converted Tex\".\nThe platform folder must be included. (STM in most cases)\nThis will be set automatically when a mesh or mdf file is exported.\nExample:\n"+r"C:\Modding\Monster Hunter Rise\FluffyManager\Games\MHRISE\Mods\ArmorTest\natives\STM",
		update = update_modDirectoryRelPathToAbs
		)
	textureDirectory: bpy.props.StringProperty(
		name="",
		subtype = "DIR_PATH",
		description = "Set the directory containing images to be converted to .tex files",
		update = update_textureDirectoryRelPathToAbs
		)
	createStreamingTextures: BoolProperty(
		name = "Create Streaming Textures",
		description="Creates a low quality and a high quality texture. This lowers VRAM usage.\nHigh quality textures will be placed in the converted texture folder in a folder called \"streaming\".\nThese textures need to be placed at the same location as the non streaming textures, but the root level folder is called \"streaming\".\nExample:\nNon Streaming Tex Path: "+r"natives\STM\weapon\Bow\custom_bow\bow_Body_ALBD.tex.28"+"\nStreaming Tex Path: "+r"natives\STM\streaming\weapon\Bow\custom_bow\bow_Body_ALBD.tex.28",
		default = False,
		)
	openConvertedFolder: BoolProperty(
		name = "Open Folder After Conversion",
		description="Opens the directory containing the converted image files after conversion",
		default = False,
		)
	#mdf load settings
	loadUnusedTextures : BoolProperty(
	   name = "Load Unused Textures",
	   description = "Loads textures that have no function assigned to them in the material shader graph.\nLeaving this disabled will make materials load faster.\nOnly enable this if you plan on editing the material shader graph",
	   default = False)
	loadUnusedProps : BoolProperty(
	   name = "Load Unused Material Properties",
	   description = "Loads material properties that have no function assigned to them in the material shader graph.\nLeaving this disabled will make materials load faster.\nOnly enable this if you plan on editing the material shader graph",
	   default = False)
	useBackfaceCulling : BoolProperty(
	   name = "Use Backface Culling",
	   description = "Enables backface culling on materials. May improve Blender's performance on high poly meshes.\nBackface culling will only be enabled on materials without the two sided flag",
	   default = False)

	reloadCachedTextures : BoolProperty(
	   name = "Reload Cached Textures",
	   description = "Convert all textures again instead of reading from already converted textures. Use this if you make changes to textures and need to reload them",
	   default = True)
	
class MDFFlagsPropertyGroup(bpy.types.PropertyGroup):
	hideMaterialInGame: BoolProperty(
		name = "Hide Material In Game",
		description="If checked, any meshes using this material will appear invisible in game.\nThis works by making the game unable to find the material hash.\nUsing this option is not recommended. Deleting the materials from the MDF and the objects using them in the mesh files is the correct way to do this.\nOnly use this if there's some reason you can't alter the mesh file.",
		default = False
	)
	ver32Unknown: IntProperty(#Unused, kept for backwards compatibility with saved blend files
		name = "Version 31 Unknown",
		description="Unknown value for version 31 and above, likely flags",#TODO Add description
		default = -1
		)
	ver32Unknown1: IntProperty(#Unused, kept for backwards compatibility with saved blend files
		name = "Version 31 Unknown 2",
		description="Unknown value for version 31 and above, likely flags",#TODO Add description
		default = -1
		)
	ver32Unknown2: IntProperty(#Unused, kept for backwards compatibility with saved blend files
		name = "Version 31 Unknown 3",
		description="Unknown value for version 31 and above, likely flags",#TODO Add description
		default = -1
		)
	flagIntValue: IntProperty(
		name = "Bit Flag A",
		description="Integer representation of all flag values.\nChanging this will change all of the flag values",
		update = update_FlagsFromInt
		)
	flagIntValueB: IntProperty(
		name = "Bit Flag B",
		description="Extended bit flag for SF6 (version 31) and newer.\nChanging this will change all of the extended flag values",
		update = update_FlagsFromInt
		)
	shaderLODNum: IntProperty(#SF6 or newer
		name = "Shader LOD Num",
		description="Do not change this unless you know what you're doing. Controls MMTRS LODs.",
		default = 0
		)
	bakeTextureArraySize: IntProperty(#SF6 or newer
		name = "Bake Texture Array Size",
		description="Do not change this unless you know what you're doing.",
		default = 0
		)
	internal_changingFlagValues: BoolProperty(
		name = "Change Flag Values",
		description="This value is inaccessible by the user, it is used to determine whether the user changed a value or an update function did so that an infinite loop doesn't happen",
		default = False,
		)
	BaseTwoSideEnable: BoolProperty(
		name = "BaseTwoSideEnable",
		description="Draws both sides of the faces. Single-sided by default. Check it first when new faces vanish from one side.\n双面显示，默认单面。新加的面从一侧看不见时先检查此项。",
		update = update_IntFromFlags
	)
	BaseAlphaTestEnable: BoolProperty(
		name = "BaseAlphaTestEnable",
		description="Clips pixels by opacity against AlphaTest_Ref, in shadows too. Turn on only on masters that support alpha test.\n按透明度与 AlphaTest_Ref 比较裁剪像素，阴影也一起裁剪。只对支持透明裁剪的模板开启。",
		update = update_IntFromFlags
		)
	ShadowCastDisable: BoolProperty(
		name = "ShadowCastDisable",
		description="The mesh casts no shadow, also none on itself. Contact shadows from the game setting remain.\n网格不投射阴影，也不再投到自身上。游戏设置里的接触阴影不受影响。",
		update = update_IntFromFlags
		)
	VertexShaderUsed: BoolProperty(
		name = "VertexShaderUsed",
		description="Keep the value of the vanilla material on the same master.\n保持同一模板原版材质的值。",
		update = update_IntFromFlags
		)
	EmissiveUsed: BoolProperty(
		name = "EmissiveUsed",
		description="Keep the value of the vanilla material on the same master.\n保持同一模板原版材质的值。",
		update = update_IntFromFlags
		)
	TessellationEnable: BoolProperty(
		name = "TessellationEnable",
		description="",
		update = update_IntFromFlags
		)
	EnableIgnoreDepth: BoolProperty(
		name = "EnableIgnoreDepth",
		description="",
		update = update_IntFromFlags
		)
	AlphaMaskUsed: BoolProperty(
		name = "AlphaMaskUsed",
		description="Keep the value of the vanilla material on the same master.\n保持同一模板原版材质的值。",
		update = update_IntFromFlags
		)
	ForcedTwoSideEnable: BoolProperty(
		name = "ForcedTwoSideEnable",
		description="",
		update = update_IntFromFlags
		)
	TwoSideEnable: BoolProperty(
		name = "TwoSideEnable",
		description="Has no effect: the game sets it from BaseTwoSideEnable or ForcedTwoSideEnable when it loads the material. Change BaseTwoSideEnable instead.\n改了无效：游戏加载材质时按 BaseTwoSideEnable 或 ForcedTwoSideEnable 重新设置。请改 BaseTwoSideEnable。",
		update = update_IntFromFlags
		)
	TransparentZPostPassEnable: BoolProperty(
		name = "TransparentZPostPassEnable",
		description="Version 21 or newer. On older versions this bit is part of TessFactor",
		update = update_IntFromFlags
		)
	TessFactor: IntProperty(
		name = "TessFactor",
		description="5 bits (0-31) from version 21, 6 bits (0-63) in version 19, 8 bits (0-255) before",
		min = 0,
		max = 255,
		update = update_IntFromFlags
		)
	PhongFactor: IntProperty(
		name = "PhongFactor",
		description="",
		min = 0,
		max = 255,
		update = update_IntFromFlags
		)
	RoughTransparentEnable: BoolProperty(
		name = "RoughTransparentEnable",
		description="",
		update = update_IntFromFlags
		)
	ForcedAlphaTestEnable: BoolProperty(
		name = "ForcedAlphaTestEnable",
		description="Has an effect only when AlphaMaskUsed is on.\n只在 AlphaMaskUsed 开启时有效。",
		update = update_IntFromFlags
		)
	AlphaTestEnable: BoolProperty(
		name = "AlphaTestEnable",
		description="Has no effect: the game sets it from BaseAlphaTestEnable or ForcedAlphaTestEnable when it loads the material. Change BaseAlphaTestEnable instead.\n改了无效：游戏加载材质时按 BaseAlphaTestEnable 或 ForcedAlphaTestEnable 重新设置。请改 BaseAlphaTestEnable。",
		update = update_IntFromFlags
		)
	SSSProfileUsed: BoolProperty(
		name = "SSSProfileUsed",
		description="Keep the value of the vanilla material on the same master.\n保持同一模板原版材质的值。",
		update = update_IntFromFlags
		)
	EnableStencilPriority: BoolProperty(
		name = "EnableStencilPriority",
		description="",
		update = update_IntFromFlags
		)
	RequireDualQuaternion: BoolProperty(
		name = "RequireDualQuaternion",
		description="",
		update = update_IntFromFlags
		)
	PixelDepthOffsetUsed: BoolProperty(
		name = "PixelDepthOffsetUsed",
		description="",
		update = update_IntFromFlags
		)
	NoRayTracing: BoolProperty(
		name = "NoRayTracing",
		description="",
		update = update_IntFromFlags
		)
	
	#Extended Flags
	TransparentDistortionEnable: BoolProperty(
		name = "TransparentDistortionEnable",
		description="*SF6 (version 31) or newer only",
		update = update_IntFromFlags
		)
	AlphaUsed: BoolProperty(
		name = "AlphaUsed",
		description="*SF6 (version 31) or newer only",
		update = update_IntFromFlags
		)
	BakeTextureUseSecondaryUV: BoolProperty(
		name = "BakeTextureUseSecondaryUV",
		description="*SF6 (version 31) or newer only",
		update = update_IntFromFlags
		)
	ForwardPrepassEnabled: BoolProperty(
		name = "ForwardPrepassEnabled",
		description="*SF6 (version 31) or newer only\nDoes not fix the sorting of forward (transparent) materials.\n不能改善前向（半透明）材质的前后排序。",
		update = update_IntFromFlags
		)
	ForcedAlphaTestEnableShadow: BoolProperty(
		name = "ForcedAlphaTestEnableShadow",
		description="*SF6 (version 31) or newer only\nHas an effect only when AlphaMaskUsed is on.\n只在 AlphaMaskUsed 开启时有效。",
		update = update_IntFromFlags
		)
	TessellationZPrepassDisable: BoolProperty(
		name = "TessellationZPrepassDisable",
		description="*SF6 (version 31) or newer only",
		update = update_IntFromFlags
		)
	DitheredLodTransitionEnable: BoolProperty(
		name = "DitheredLodTransitionEnable",
		description="*SF6 (version 31) or newer only",
		update = update_IntFromFlags
		)
	reserved0: BoolProperty(
		name = "reserved0",
		description="*SF6 (version 31) or newer only",
		update = update_IntFromFlags
		)
	TransparentPriorityBias: IntProperty(
		name = "TransparentPriorityBias",
		description="Signed, -128 to 127",
		min = -128,
		max = 127,
		update = update_IntFromFlags
		)
	RoughTransparentDepth: BoolProperty(
		name = "RoughTransparentDepth",
		description="*SF6 (version 31) or newer only",
		update = update_IntFromFlags
		)
	reserved1: IntProperty(
		name = "reserved1",
		description="",
		min = 0,
		max = 127,
		update = update_IntFromFlags
		)
	reserved2: IntProperty(
		name = "reserved2",
		description="",
		min = 0,
		max = 255,
		update = update_IntFromFlags
		)
	
class MDFPropPropertyGroup(bpy.types.PropertyGroup):
    prop_name: bpy.props.StringProperty(
        name="",
    )
    data_type: bpy.props.EnumProperty(
        items=[
            ('FLOAT', 'Float', 'Float'),
            ('BOOL', 'Bool', 'Bool'),
            ('VEC4', 'Vec4', 'Vec4'),
            ('COLOR', 'COLOR', 'COLOR'),
        ],
        name="Data Type",
    )
    float_vector_value: bpy.props.FloatVectorProperty(
        name="",
        size=4,
		update = update_materialNodes
    )
    float_value: bpy.props.FloatProperty(
        name="",
		update = update_materialNodes
    )
    bool_value: bpy.props.BoolProperty(
        name="",
        default=False,
		update = update_materialNodes
    )
    color_value: bpy.props.FloatVectorProperty(
        name="",
        subtype="COLOR" if bpy.app.version < (5,0,0) else "COLOR_GAMMA",
        size=4,
        min=0.0,
        soft_max=1.0,
		update = update_materialNodes
    )
    padding: bpy.props.IntProperty(#Not exposed in editor, used for SF6's weird mmtrs padding
        name="",
        default=0
    )
    frontPadding: bpy.props.IntProperty(#Not exposed in editor, used for SF6's weird mmtrs padding
        name="",
        default=0
    )
class MDFTextureBindingPropertyGroup(bpy.types.PropertyGroup):
    textureType: StringProperty(
        name="",
    )
    path: StringProperty(
        name="",
    )

class MDFMMTRSIndexPropertyGroup(bpy.types.PropertyGroup):
    indexString: StringProperty(
        name="Indices",
    )
class MDFGPBFDataPropertyGroup(bpy.types.PropertyGroup):
    gpbfDataString: StringProperty(
        name="GPBF Data",
    )	

class MESH_UL_MDFPropertyList(bpy.types.UIList):
	
	filterString: StringProperty(
		name = "Filter",
		description = "Search the list for items that contain this string.\nPress enter to search",
		default='',
		update = update_listFilter)
	def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        # Display the properties of each item in the UIList
        #col1.label(text=item.name)
		layout.ui_units_y = 1.4
		split = layout.split(factor=0.48)
		col1 = split.column()
		col2 = split.column()
		row = col2.row()
		col2.alignment='RIGHT'
		matched = profileForMaterial(data,context)
		meaning = matched.summary(item.prop_name) if matched else ""
		if meaning:
			nameSplit = col1.split(factor=0.55)
			nameSplit.label(text = item.prop_name,icon = "MODIFIER" if item.prop_name in editablePropsSet else "NONE")
			meaningRow = nameSplit.row()
			meaningRow.enabled = False
			meaningRow.label(text = meaning)
		else:
			col1.label(text = item.prop_name,icon = "MODIFIER" if item.prop_name in editablePropsSet else "NONE")
		if item.data_type == 'VEC4':
			row.prop(item, "float_vector_value")
		elif item.data_type == 'FLOAT':
			row.prop(item, "float_value")
		elif item.data_type == 'BOOL':
			row.prop(item, "bool_value")
		elif item.data_type == 'COLOR':
			row.prop(item, "color_value")
	# Disable double-click to rename
	def invoke(self, context, event):
		return {'PASS_THROUGH'}
	def draw_filter(self, context, layout):
		col = layout.column(align=True)
		row = col.row(align=True)
		row.prop(self, 'filterString', text='', icon='VIEWZOOM')
	def filter_items(self, context, data, propname):
		"""Filter and order items in the list.""" 
		filtered = []
		ordered = []
		items = getattr(data, propname)
		
		# Initialize with all items visible
		if self.filterString:
			search = self.filterString.lower()
			matched = profileForMaterial(data,context)
			filtered = [self.bitflag_filter_item] * len(items)
			for i, item in enumerate(items):
				meaning = matched.summary(item.prop_name).lower() if matched else ""
				if search not in item.prop_name.lower() and search not in meaning:
					filtered[i] &= ~self.bitflag_filter_item
		return filtered, ordered

class MESH_UL_MDFTextureBindingList(bpy.types.UIList):
	
	filterString: StringProperty(
		name = "Filter",
		description = "Search the list for items that contain this string.\nPress enter to search",
		default='',
		update = update_listFilter)
	def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        # Display the properties of each item in the UIList
        #col1.label(text=item.name)
		layout.ui_units_y = 1.4
		split = layout.split(factor=0.35)
		col1 = split.column()
		col2 = split.column()
		row = col2.row()
		col2.alignment='RIGHT'
		matched = profileForMaterial(data,context)
		meaning = matched.textureSummary(item.textureType) if matched else ""
		if meaning:
			nameSplit = col1.split(factor=0.6)
			nameSplit.label(text = item.textureType)
			meaningRow = nameSplit.row()
			meaningRow.enabled = False
			meaningRow.label(text = meaning)
		else:
			col1.label(text = item.textureType)
		row.prop(item,"path")
	# Disable double-click to rename
	def invoke(self, context, event):
		return {'PASS_THROUGH'}
	def draw_filter(self, context, layout):
		col = layout.column(align=True)
		row = col.row(align=True)
		row.prop(self, 'filterString', text='', icon='VIEWZOOM')
	def filter_items(self, context, data, propname):
		"""Filter and order items in the list.""" 
		filtered = []
		ordered = []
		items = getattr(data, propname)
		
		# Initialize with all items visible
		if self.filterString:
			filtered = [self.bitflag_filter_item] * len(items)
			for i, item in enumerate(items):
				if self.filterString.lower() not in item.textureType.lower():
					filtered[i] &= ~self.bitflag_filter_item
		return filtered, ordered

class MESH_UL_MDFMMTRSDataList(bpy.types.UIList):
	
	def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        # Display the properties of each item in the UIList
        #col1.label(text=item.name)
		layout.ui_units_y = 1.4
		split = layout.split(factor=0.35)
		col1 = split.column()
		col2 = split.column()
		row = col2.row()
		col2.alignment='RIGHT'
		#col1.label(text = item.textureType)
		layout.prop(item,"indexString")
	# Disable double-click to rename
	def invoke(self, context, event):
		return {'PASS_THROUGH'}

class MESH_UL_MDFGPBFDataList(bpy.types.UIList):
	
	def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        # Display the properties of each item in the UIList
        #col1.label(text=item.name)
		layout.ui_units_y = 1.4
		split = layout.split(factor=0.35)
		col1 = split.column()
		col2 = split.column()
		row = col2.row()
		col2.alignment='RIGHT'
		#col1.label(text = item.textureType)
		layout.prop(item,"gpbfDataString")
	# Disable double-click to rename
	def invoke(self, context, event):
		return {'PASS_THROUGH'}

_shaderTypeItemCache = {}#Blender needs the item lists of dynamic enums kept alive
def getShaderTypeItems(self, context):
	gameName = getMaterialGameName(self.id_data)
	stored = self.get("shaderType",0)
	key = (gameName,stored)
	items = _shaderTypeItemCache.get(key)
	if items is None:
		names = shadingTypeNames(gameName)
		items = [(str(i),f"{name} ({i})","",i) for i,name in enumerate(names)]
		if stored >= len(names):
			items.append((str(stored),f"Unknown ({stored})","",stored))
		_shaderTypeItemCache[key] = items
	return items

_weightLimitItemCache = {}#Blender needs the item lists of dynamic enums kept alive
def getWeightLimitItems(self, context):
	language = T("Automatic")
	if language not in _weightLimitItemCache:
		_weightLimitItemCache[language] = [
			("AUTO",T("Automatic"),T("Keep as many weights as the MMTR reads. No limit when the MMTR is unknown"),0),
			("NONE",T("No Limit"),T("Export all weights the mesh format can hold"),1),
			("MANUAL",T("Manual"),T("Set the number of weights yourself"),2),
		]
	return _weightLimitItemCache[language]

class MDFMaterialPropertyGroup(bpy.types.PropertyGroup):
	gameName:StringProperty()
	
	materialName: StringProperty(
		name = "Material Name",
		description="The name of the MDF material. The material names must match on both the mesh and mdf file.\nIf the material names and number of materials do not match in the mesh and mdf, you will get a checkerboard texture in game",
		update=update_materialName
		)
	mmtrPath: StringProperty(
		name = "Master Material Path",
		description="Do not change this unless you know what you're doing",
		update=update_mmtrPath,
		)
	shaderType: EnumProperty(
		name="Material Shader Type",
		description="Set shader type. The names follow this material's game",
		items=getShaderTypeItems,
		)
	linkedMaterial: bpy.props.PointerProperty(
        name="Linked Material",
		description="The Blender material that corresponds to this MDF material. Any changes made to supported MDF properties will reflect on the Blender material.\nIf a linked material is not set, it will be set automatically once an MDF property is changed",
        type=bpy.types.Material,
    )
	#Used by the mesh export, not stored in the MDF file
	weightLimitMode: EnumProperty(
		name="Weight Limit",
		description="How many weights per vertex the mesh export keeps on this material. Only the exported mesh is changed. The mesh export can override this setting",
		items=getWeightLimitItems,
		)
	weightLimitCount: IntProperty(
		name="Max Weights",
		description="Weights per vertex to keep on this material",
		default=4,
		min=1,
		max=16,
		)
	flags:PointerProperty(type = MDFFlagsPropertyGroup)
	propertyList_items: CollectionProperty(type=MDFPropPropertyGroup)
	propertyList_index: IntProperty(name="")
	
	textureBindingList_items: CollectionProperty(type=MDFTextureBindingPropertyGroup)
	textureBindingList_index: IntProperty(name="")
	
	mmtrsData_items: CollectionProperty(type = MDFMMTRSIndexPropertyGroup)
	mmtrsData_index: IntProperty(name="")
	
	gpbfData_items: CollectionProperty(type = MDFGPBFDataPropertyGroup)
	gpbfData_index: IntProperty(name="")