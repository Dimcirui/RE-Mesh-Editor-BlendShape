#Author: NSA Cloud
import bpy
import os
import textwrap
from bpy.types import Operator

from bpy.props import (StringProperty,
                       BoolProperty,
                       IntProperty,
                       FloatProperty,
                       FloatVectorProperty,
                       EnumProperty,
                       )
from .blender_re_mesh import (solveRepeatedUVs, hasStaticNormals, setStaticNormals,
	STATIC_NORMALS_PROPERTY, IMPORTED_KEY_NORMALS_PROPERTY, DUMMY_SHAPEKEY_PREFIX)
from . import blender_re_mesh
from .operation_progress import operation_scope
from .re_mesh_propertyGroups import (ExporterNodePropertyGroup, MESH_UL_REExporterList,
	getBatchMeshWeightLimitDefault, getItemRE4SkinWeights, getBatchMeshWeightLimit, setBatchMeshWeightLimit)
from ..gen_functions import splitNativesPath
from ..blender_utils import showErrorMessageBox,showMessageBox

# Per-item mesh options saved on the collection as BatchExport_<name>.
# Older collections may have none or only some of these.
_BATCH_MESH_FIX_DEFAULTS = {
	"autoSolveRepeatedUVs": True,
	"splitLoopVertices": True,
	"normalizeWeights": True,
	"limitTotal": False,
	"materialWeightLimits": "MATERIAL",
	"re4SkinWeights": "AUTO",  # before limitTotalCount: its default depends on the layout
	"limitTotalCount": 8,
	"shapeKeyExportMode": "KEEPNORMALS_SURFACE",
	"preserveMaterialTable": False,
}


def _active_shape_key(context):
	"""The active non-basis shape key of the active mesh object, or None."""
	obj = context.object
	if obj is None or obj.type != "MESH" or obj.data.shape_keys is None:
		return None
	key = obj.active_shape_key
	if key is None or key == obj.data.shape_keys.reference_key:
		return None
	return key


def _static_normals_applies(key):
	"""Static Normals only matter on keys that are exported or locked (baked)."""
	return not key.mute and not str(key.name).startswith(DUMMY_SHAPEKEY_PREFIX)


class WM_OT_ToggleStaticNormals(Operator):
	bl_label = "Static Normals"
	bl_idname = "re_mesh.toggle_static_normals"
	bl_description = ("Keep this key's authored normals. Exported as a shape key, it stores the authored "
		"normals instead of turning them with its deformation (Keep Normals export). Locked, it is baked "
		"into the basis without changing its normals. For stylised faces whose shading is authored")
	bl_options = {'UNDO'}

	@classmethod
	def poll(cls, context):
		return _active_shape_key(context) is not None

	def execute(self, context):
		key = _active_shape_key(context)
		data = context.object.data
		setStaticNormals(data, key.name, not hasStaticNormals(data, key))
		snapshotShapeKeyNames()
		return {'FINISHED'}


class WM_OT_SetStaticNormals(Operator):
	bl_label = "Set Static Normals"
	bl_idname = "re_mesh.set_static_normals"
	bl_description = "Set Static Normals on every exported and locked shape key of the active mesh, or clear it from all keys"
	bl_options = {'UNDO'}
	static : BoolProperty(name = "Static", default = True)

	@classmethod
	def poll(cls, context):
		obj = context.object
		return obj is not None and obj.type == "MESH" and obj.data.shape_keys is not None

	def execute(self, context):
		data = context.object.data
		keys = data.shape_keys
		if self.static:
			for key in keys.key_blocks:
				if key != keys.reference_key and _static_normals_applies(key):
					setStaticNormals(data, key.name, True)
		elif keys.get(STATIC_NORMALS_PROPERTY) is not None:
			del keys[STATIC_NORMALS_PROPERTY]
		snapshotShapeKeyNames()
		return {'FINISHED'}


def draw_static_normals(self, context):
	"""Static Normals row under Blender's Shape Keys panel."""
	obj = context.object
	if obj is None or obj.type != "MESH" or obj.data.shape_keys is None:
		return
	layout = self.layout
	key = _active_shape_key(context)
	if key is not None:
		static = hasStaticNormals(obj.data, key)
		row = layout.row()
		row.active = _static_normals_applies(key)
		row.operator(WM_OT_ToggleStaticNormals.bl_idname,
			text="RE Export: Static Normals",
			icon="CHECKBOX_HLT" if static else "CHECKBOX_DEHLT", depress=static)
	row = layout.row(align=True)
	row.operator(WM_OT_SetStaticNormals.bl_idname, text="Static Normals: All").static = True
	row.operator(WM_OT_SetStaticNormals.bl_idname, text="None").static = False


# Static Normals are keyed by key name, so a rename in the UI moves the flag.
# Shape keys have no stable id: compare names by position with the last
# snapshot and treat a slot whose old name vanished and whose new name is new
# as renamed (reorders, additions and deletions do not match that).
_shapeKeyNameSnapshot = {}
_msgbusOwner = object()


# Imported keep-normals rows are keyed the same way and move with it.
_NAME_KEYED_PROPERTIES = (STATIC_NORMALS_PROPERTY, IMPORTED_KEY_NORMALS_PROPERTY)


def snapshotShapeKeyNames():
	_shapeKeyNameSnapshot.clear()
	for keys in bpy.data.shape_keys:
		if any(keys.get(prop) for prop in _NAME_KEYED_PROPERTIES):
			_shapeKeyNameSnapshot[keys.as_pointer()] = [key.name for key in keys.key_blocks]


def migrateRenamedStaticNormals():
	for keys in bpy.data.shape_keys:
		old = _shapeKeyNameSnapshot.get(keys.as_pointer())
		if old is None:
			continue
		new = [key.name for key in keys.key_blocks]
		oldNames, newNames = set(old), set(new)
		for prop in _NAME_KEYED_PROPERTIES:
			flagged = keys.get(prop)
			if not flagged:
				continue
			for oldName, newName in zip(old, new):
				if oldName != newName and oldName not in newNames and newName not in oldNames and oldName in flagged:
					flagged[newName] = flagged[oldName]
					del flagged[oldName]
	snapshotShapeKeyNames()


def _subscribe_shape_key_names():
	bpy.msgbus.clear_by_owner(_msgbusOwner)
	bpy.msgbus.subscribe_rna(
		key=(bpy.types.ShapeKey, "name"),
		owner=_msgbusOwner,
		args=(),
		notify=migrateRenamedStaticNormals,
	)
	snapshotShapeKeyNames()


@bpy.app.handlers.persistent
def _static_normals_load_post(*args):
	_subscribe_shape_key_names()


@bpy.app.handlers.persistent
def _static_normals_undo_post(*args):
	# Undo restores old names without a rename notification.
	snapshotShapeKeyNames()


_STATIC_NORMALS_HANDLERS = (
	(bpy.app.handlers.load_post, _static_normals_load_post),
	(bpy.app.handlers.undo_post, _static_normals_undo_post),
	(bpy.app.handlers.redo_post, _static_normals_undo_post),
)


def register_static_normals():
	for handlers, handler in _STATIC_NORMALS_HANDLERS:
		handlers.append(handler)
	# bpy.data is restricted while add-ons register
	bpy.app.timers.register(_subscribe_shape_key_names, first_interval=0.0)


def unregister_static_normals():
	bpy.msgbus.clear_by_owner(_msgbusOwner)
	for handlers, handler in _STATIC_NORMALS_HANDLERS:
		if handler in handlers:
			handlers.remove(handler)
	if bpy.app.timers.is_registered(_subscribe_shape_key_names):
		bpy.app.timers.unregister(_subscribe_shape_key_names)
	_shapeKeyNameSnapshot.clear()


class WM_OT_DeleteLoose(Operator):
	bl_label = "Delete Loose Geometry"
	bl_idname = "re_mesh.delete_loose"
	bl_description = "Deletes loose vertices and edges with no faces on selected meshes"
	def execute(self, context):
		if context.selected_objects != []:
			selection = context.selected_objects	
		else:
			selection = bpy.context.scene.objects
		for selectedObj in selection:
			if selectedObj.type == "MESH":
				context.view_layer.objects.active  = selectedObj
				bpy.ops.object.mode_set(mode='EDIT')
				bpy.ops.mesh.select_all(action='SELECT')
				print(f"Deleted loose geometry on {selectedObj.name}")
				bpy.ops.mesh.delete_loose()
				bpy.ops.object.mode_set(mode='OBJECT')
		if context.selected_objects == []: 
			self.report({"INFO"},"Deleted loose geometry on all objects")
		else:
			self.report({"INFO"},"Deleted loose geometry on selected objects")
		return {'FINISHED'}
class WM_OT_RenameMeshToREFormat(Operator):
	bl_label = "Rename Meshes"
	bl_idname = "re_mesh.rename_meshes"
	bl_description = "Renames selected meshes to RE mesh naming scheme (Example: Group_0_Sub_0__Shirts_Mat)"
	def execute(self, context):
		groupIndexDict = dict()
		if context.selected_objects != []:
			selection = context.selected_objects	
		else:
			selection = bpy.context.scene.objects
		for selectedObj in selection:
			if selectedObj.type == "MESH":
				if "Group_" in selectedObj.name:
					try:
						groupID = int(selectedObj.name.split("Group_")[1].split("_")[0])
					except:
						print(f"Could not parse group ID in {selectedObj.name}, setting to 0")
						groupID = 0
				else:
					print(f"Could not parse group ID in {selectedObj.name}, setting to 0")
					groupID = 0
				if groupID not in groupIndexDict:
					groupIndexDict[groupID] = 0
				if len(selectedObj.data.materials) > 0:
					materialName = selectedObj.data.materials[0].name.split(".",1)[0].strip()
				else:
					materialName = "NO_MATERIAL"
				selectedObj.name = f"Group_{str(groupID)}_Sub_{str(groupIndexDict[groupID])}__{materialName}"
				groupIndexDict[groupID] += 1
				
		if context.selected_objects == []: 
			self.report({"INFO"},"Renamed all objects to RE Mesh format")
		else:
			self.report({"INFO"},"Renamed selected objects to RE Mesh format")
		return {'FINISHED'}


#Weights

class WM_OT_RemoveZeroWeightVertexGroups(Operator):
	"""Remove all vertex groups that have no weight assigned to them"""
	bl_label = "Remove Empty Vertex Groups"
	bl_idname = "re_mesh.remove_zero_weight_vertex_groups"

	def execute(self, context):
		if context.selected_objects != []:
			selection = context.selected_objects	
		else:
			selection = bpy.context.scene.objects
		for obj in selection:
			if obj.type != "MESH":
				continue
			emptyGroupList = []
			for vertexGroup in obj.vertex_groups:
				if not any(vertexGroup.index in [g.group for g in v.groups] for v in obj.data.vertices):
					emptyGroupList.append(vertexGroup)
			for group in emptyGroupList:
				obj.vertex_groups.remove(group)
		if context.selected_objects == []: 
			self.report({"INFO"},"Removed empty vertex groups on all objects.")
		else:
			self.report({"INFO"},"Removed empty vertex groups on selected objects.")		
		return {'FINISHED'}
	
class WM_OT_LimitTotalNormalizeAll(Operator):
	"""Limits the amount of bones influences per vertex and normalizes the weights of all vertex groups for all selected meshes"""
	bl_label = "Limit Total and Normalize All"
	bl_idname = "re_mesh.limit_total_normalize"
	maxWeights: EnumProperty(
		name="Weight Limit",
		description="Apply Data to attribute.",
		items=[ ("4", "4 Weights", "Safest option but potentially lower weight quality"),
				("6", "6 Weights (SF6)", "Maximum amount of weights for SF6 and for RE4 meshes exported with 6 weights"),
				("8", "8 Weights", ""),
				("12", "12 Weights (MH Wilds or Newer)", "This is only supported in MH Wilds (and newer potentially)\nNote that some materials may not support 12 weights"),
			   ],
		default = "4"
		
		)
	def invoke(self,context,event):
		return context.window_manager.invoke_props_dialog(self)
	def execute(self, context):
		weightLimit = int(self.maxWeights)
		if context.selected_objects != []:
			selection = context.selected_objects	
		else:
			selection = bpy.context.scene.objects
		for selectedObj in selection:
			if selectedObj.type == "MESH":
				context.view_layer.objects.active  = selectedObj
				bpy.ops.object.mode_set(mode='WEIGHT_PAINT')
				try:
					bpy.ops.object.vertex_group_limit_total(limit = weightLimit)
					bpy.ops.object.vertex_group_normalize_all(lock_active = False)
				except:
					pass
				print(f"Limited total weights to {weightLimit} and normalized {selectedObj.name}")
				bpy.ops.object.mode_set(mode='OBJECT')
		if context.selected_objects == []:
			self.report({"INFO"},f"Limited total weights to {weightLimit} and normalized on all objects")
		else:
			self.report({"INFO"},f"Limited total weights to {weightLimit} and normalized on selected objects")
		return {'FINISHED'}
class WM_OT_CreateMeshCollection(Operator):
	bl_label = "Create Mesh Collection"
	bl_idname = "re_mesh.create_mesh_collection"
	bl_description = "Creates a collection for RE Engine meshes"
	bl_options = {'UNDO'}
	collectionName : bpy.props.StringProperty(name = "Mesh Name",
										 description = "The name of the newly created mesh collection",
										 default = "newMesh"
										)
	lodCount : bpy.props.IntProperty(name = "LOD Amount",
									  description = "The amount of lower quality model levels to switch between.\nLeave this at 1 unless you have a set of lower quality models",
									  default = 1,
									  min = 1,
									  max = 8)
	def execute(self, context):
		if self.collectionName.strip() != "":
			collection = bpy.data.collections.new(self.collectionName+".mesh")
			bpy.context.scene["REMeshLastImportedCollection"] = collection.name
			bpy.context.scene.collection.children.link(collection)
			collection.color_tag = "COLOR_01"
			collection["~TYPE"] = "RE_MESH_COLLECTION"
			bpy.context.scene.re_mdf_toolpanel.meshCollection = collection
			if self.lodCount > 1:
				for i in range(self.lodCount):
					lodCollection = bpy.data.collections.new(f"Main Mesh LOD{str(i)} - {collection.name}")
					lodCollection["LOD Distance"] = 0.167932*(i+1)
					collection.children.link(lodCollection)
			self.report({"INFO"},"Created new RE mesh collection.")
			return {'FINISHED'}
		else:
			self.report({"ERROR"},"Invalid mesh collection name.")
			return {'CANCELLED'}
	
	def invoke(self,context,event):
		return context.window_manager.invoke_props_dialog(self)

EXPORTER_WINDOW_SIZE = 800
SPLIT_FACTOR = .4

def update_checkAllItems(self, context):
	if self.checkAllItems == True:
		for item in self.itemList_items:
			item.enabled = True
		self.checkAllItems = False
def update_uncheckAllItems(self, context):
	if self.uncheckAllItems == True:
		for item in self.itemList_items:
			item.enabled = False
		self.uncheckAllItems = False

COLLECTION_TYPES = frozenset([
   "RE_MESH_COLLECTION",
   "RE_MDF_COLLECTION",
   "RE_CHAIN_COLLECTION",
   "RE_CLSP_COLLECTION",
   "RE_SFUR_COLLECTION"
])
def checkForChildRECollectionsRecursive(collection):#For checking if a collection should be included in the export list
	if collection.get("~TYPE") in COLLECTION_TYPES:
		return True
	else:
		for child in collection.children:
			if checkForChildRECollectionsRecursive(child):
				return True
	return False
def determineExportPath(modDirectory,exportType,assetPath,scene):
	filePath = ""
	fileVersion = ""
	if exportType == "MESH":
		if "REMeshLastExportedMeshVersion" in scene:
			fileVersion = "." + str(scene["REMeshLastExportedMeshVersion"])
		elif "REMeshLastImportedMeshVersion" in scene:
			fileVersion = "." + str(scene["REMeshLastImportedMeshVersion"])
	
	elif exportType == "MDF":
		if "REMeshLastExportedMDFVersion" in scene:
			fileVersion = "." + str(scene["REMeshLastExportedMDFVersion"])
		elif "REMeshLastImportedMDFVersion" in scene:
			fileVersion = "." + str(scene["REMeshLastImportedMDFVersion"])
	
	elif exportType == "FBXSKEL":
		if "REMeshLastExportedFBXSkelVersion" in scene:
			fileVersion = "." + str(scene["REMeshLastExportedFBXSkelVersion"])
		elif "REMeshLastImportedFBXSkelVersion" in scene:
			fileVersion = "." + str(scene["REMeshLastImportedFBXSkelVersion"])
	
	elif exportType == "SFUR":
		if "REMeshLastExportedSFURVersion" in scene:
			fileVersion = "." + str(scene["REMeshLastExportedSFURVersion"])
		elif "REMeshLastImportedSFURVersion" in scene:
			fileVersion = "." + str(scene["REMeshLastImportedSFURVersion"])
	
	elif exportType == "CHAIN":
		if "REChainLastExportedChainVersion" in scene:
			fileVersion = "." + str(scene["REChainLastExportedChainVersion"])
		elif "REChainLastImportedChainVersion" in scene:
			fileVersion = "." + str(scene["REChainLastImportedChainVersion"])
	
	elif exportType == "CHAIN2":
		if "REChainLastExportedChain2Version" in scene:
			fileVersion = "." + str(scene["REChainLastExportedChain2Version"])
		elif "REChainLastImportedChain2Version" in scene:
			fileVersion = "." + str(scene["REChainLastImportedChain2Version"])
			
	elif exportType == "CLSP":
		if "REChainLastExportedCLSPVersion" in scene:
			fileVersion = "." + str(scene["REChainLastExportedCLSPVersion"])
		elif "REChainLastImportedChain2Version" in scene:
			fileVersion = "." + str(scene["REChainLastImportedCLSPVersion"])
	filePath = os.path.join(modDirectory,assetPath+fileVersion)
	return filePath
	
def populateCollectionList(itemList,collection,recursionLevel,parentName):
	
	item = itemList.add()
	item.name = collection.name
	if collection.color_tag == "NONE":
		item.icon = "OUTLINER_COLLECTION"
	else:
		item.icon = f"COLLECTION_{collection.color_tag}"
	item.hierarchyLevel = recursionLevel
	item.parentName = parentName
	
	recursionLevel += 1
	if collection.get("~TYPE") not in COLLECTION_TYPES:
		for child in collection.children:
			if checkForChildRECollectionsRecursive(child):
				item.hasChild = True
				populateCollectionList(itemList,child,recursionLevel,parentName = collection.name)
	else:
		item.invalid = True#Will be set to valid once a usable path is entered
		if "BatchExport_enabled" in collection:
			item.enabled = bool(collection["BatchExport_enabled"])
		if "BatchExport_path" in collection:
			item.path = collection["BatchExport_path"]
			#print(f"Batch Export: Loaded previous values for {item.name}")
			
		
		if collection["~TYPE"] == "RE_MESH_COLLECTION":
			item.exportType = "MESH"
			for name, default in _BATCH_MESH_FIX_DEFAULTS.items():
				if name == "limitTotalCount":
					default = getBatchMeshWeightLimitDefault(item.path, getItemRE4SkinWeights(item))
				try:
					value = collection.get("BatchExport_" + name, default)
					if name == "shapeKeyExportMode" and value == "MODE0":
						value = "MODE1"  # marker 0 was removed: it recalculates no LOD
					if name == "limitTotalCount":
						setBatchMeshWeightLimit(item, value, "BatchExport_" + name in collection)
					else:
						setattr(item, name, value)
				except (TypeError, ValueError) as err:
					setattr(item, name, default)
					print(f"Invalid saved batch setting {name} for {item.name}: {err}")

			if "BatchExport_exportAllLODs" in collection:
				try:
					item.exportAllLODs = collection["BatchExport_exportAllLODs"]
					item.preserveSharpEdges = collection["BatchExport_preserveSharpEdges"]
					item.rotate90 = collection["BatchExport_rotate90"]
					#item.exportBlendShapes = collection["BatchExport_exportBlendShapes"]
					item.useBlenderMaterialName = collection["BatchExport_useBlenderMaterialName"]
					item.preserveBoneMatrices = collection["BatchExport_preserveBoneMatrices"]
					item.exportBoundingBoxes = collection["BatchExport_exportBoundingBoxes"]
				except Exception as err:
					print(f"Failed to load default values for {item.name} - {str(err)}")
					
		elif collection["~TYPE"] == "RE_MDF_COLLECTION":
			item.exportType = "MDF"
		elif collection["~TYPE"] == "RE_CHAIN_COLLECTION":
			if ".chain2" in item.name:
				item.exportType = "CHAIN2"
			else:
				item.exportType = "CHAIN"
		elif collection["~TYPE"] == "RE_CLSP_COLLECTION":
			item.exportType = "CLSP"
		elif collection["~TYPE"] == "RE_SFUR_COLLECTION":
			item.exportType = "SFUR"
		
		if item.path == "":
			if bpy.context.scene.re_mdf_toolpanel.modDirectory != "":
				try:
					split = splitNativesPath(bpy.context.scene.re_mdf_toolpanel.modDirectory)
					if split != None:
						assetPath = collection.get("~ASSETPATH",None)
						if assetPath != None:
							item.path = determineExportPath(split[0],item.exportType,assetPath.replace("/",os.sep),bpy.context.scene)
				except Exception as err:
					print(f"Batch Export: Cannot auto determine path for {item.name}: {str(err)}")
		if item.exportType == "MESH" and "BatchExport_limitTotalCount" not in collection:
			# The auto-determined path decides the game's default weight limit.
			setBatchMeshWeightLimit(item, getBatchMeshWeightLimitDefault(item.path, getItemRE4SkinWeights(item)))
class WM_OT_REBatchExporter(Operator):
	bl_label = "RE Batch Exporter"
	bl_idname = "re_mesh.batch_exporter"
	bl_description = "Export all selected RE Engine files quickly"
	bl_options = {'INTERNAL'}
	
	itemList_items: bpy.props.CollectionProperty(type = ExporterNodePropertyGroup)
	itemList_index: bpy.props.IntProperty(name="")
	
	checkAllItems : bpy.props.BoolProperty(
	   name = "Check All Items",
	   description = "Select all files to be exported",
	   default = False,
	   update = update_checkAllItems
	   )
	uncheckAllItems : bpy.props.BoolProperty(
	   name = "Uncheck All Items",
	   description = "Deselect all files to be exported",
	   default = False,
	   update = update_uncheckAllItems
	   )
	
	skipPrompt : bpy.props.BoolProperty(#Not exposed to user
	   name = "Skip Conversion Prompt",
	   description = "",
	   options = {'HIDDEN', 'SKIP_SAVE'},
	   default = False)
	def execute(self, context):
		if self.skipPrompt:
			self.populate(context)
		print("Batch export started.")
		
		#Save which files are enabled
		for item in self.itemList_items:
			if item.exportType != "":
				if item.exportType == "FBXSKEL":
					bpy.data.objects[item.name]["BatchExport_enabled"] = item.enabled
				else:
					bpy.data.collections[item.name]["BatchExport_enabled"] = item.enabled
		
		exportItemList = [item for item in self.itemList_items if not item.hasChild and item.enabled and item.exportType != ""]
		if not exportItemList:
			self.report({"WARNING"}, "No files are enabled for batch export.")
			return {"CANCELLED"}
		# One console/progress owner for the whole batch: per-file exports do not
		# flash the console, and it stays open if any item failed.
		with operation_scope(f"Batch export {len(exportItemList)} file(s)") as batchScope:
			#The mesh exports add their weight limit reports here instead of opening one popup each
			blender_re_mesh.weightReductionLog = weightReductions = []
			try:
				failCount, failures = self._exportItems(exportItemList)
			finally:
				blender_re_mesh.weightReductionLog = None
			batchScope["success"] = failCount == 0
		if weightReductions:
			showMessageBox("\n".join(blender_re_mesh.getWeightReductionLines(weightReductions)),title = "Mesh Export Warning", icon = "INFO")
		if failCount != 0:
			message = f"{failCount}/{len(exportItemList)} files failed to export. See the system console for details. (Window > Toggle System Console)"
			if failures:
				message += " First failure: " + failures[0]
			self.report({"WARNING"}, message)
			if not bpy.app.background:
				def draw_failure(popup, context):
					for line in textwrap.wrap(message, width=88):
						popup.layout.label(text=line)
				context.window_manager.popup_menu(draw_failure, title="Batch Export Failed", icon="ERROR")
			return {"CANCELLED"}
		else:
			self.report({"INFO"},"Batch export finished successfully.")
		return {'FINISHED'}

	def _exportItems(self, exportItemList):
		#Returns (failCount, failure messages)
		failCount = 0
		failures = []
		for index,exportItem in enumerate(exportItemList):
			if exportItem.invalid:
				print(f"Skipping {exportItem.name} ({index+1}/{len(exportItemList)}) due to an invalid export path: {exportItem.path}")
				failCount += 1
				failures.append(f"{exportItem.name}: invalid export path: {exportItem.path}")
				continue
			
			
			
			print(f"Exporting File: {exportItem.name} ({index+1}/{len(exportItemList)})")
			try:
				os.makedirs(os.path.dirname(os.path.abspath(exportItem.path)),exist_ok = True)
			except OSError as error:
				print(f"Cannot create export directory for {exportItem.name}: {error}")
				failCount += 1
				failures.append(f"{exportItem.name}: cannot create export directory: {error}")
				continue
			if exportItem.exportType == "MESH":
				try:
					weightLimit = getBatchMeshWeightLimit(exportItem)
					result = bpy.ops.re_mesh.exportfile(
						filepath = exportItem.path,
						targetCollection = exportItem.name,
						exportAllLODs = exportItem.exportAllLODs,
						autoSolveRepeatedUVs = exportItem.autoSolveRepeatedUVs,
						preserveSharpEdges = exportItem.preserveSharpEdges,
						splitLoopVertices = getattr(exportItem, "splitLoopVertices", True),
						normalizeWeights = getattr(exportItem, "normalizeWeights", True),
						limitTotal = getattr(exportItem, "limitTotal", False),
						limitTotalCount = weightLimit,
						materialWeightLimits = getattr(exportItem, "materialWeightLimits", "MATERIAL"),
						re4SkinWeights = getattr(exportItem, "re4SkinWeights", "AUTO"),
						shapeKeyExportMode = getattr(exportItem, "shapeKeyExportMode", "KEEPNORMALS_SURFACE"),
						rotate90 = exportItem.rotate90,
						useBlenderMaterialName = exportItem.useBlenderMaterialName,
						preserveBoneMatrices = exportItem.preserveBoneMatrices,
						exportBoundingBoxes = exportItem.exportBoundingBoxes,
						preserveMaterialTable = getattr(exportItem, "preserveMaterialTable", False),
						)
					if "FINISHED" not in result:
						failCount += 1
						failures.append(f"{exportItem.name}: mesh export was cancelled. See the system console for details.")
				except Exception as err:
					print(f"Mesh Export Failed: {str(err)}")
					failCount += 1
					failures.append(f"{exportItem.name}: {str(err).strip()}")
			elif exportItem.exportType == "MDF":
				try:
					bpy.ops.re_mdf.exportfile(
						filepath = exportItem.path,
						targetCollection = exportItem.name,
						)
				except Exception as err:
					print(f"MDF Export Failed: {str(err)}")
					failCount += 1
			elif exportItem.exportType == "FBXSKEL":
				try:
					bpy.ops.re_fbxskel.exportfile(
						filepath = exportItem.path,
						targetArmature = exportItem.name,
						)
				except Exception as err:
					print(f"FBXSkel Export Failed: {str(err)}")
					failCount += 1
			elif exportItem.exportType == "CHAIN":
				if hasattr(bpy.types, "OBJECT_PT_chain_object_mode_panel"):
					try:
						bpy.ops.re_chain.exportfile(
							filepath = exportItem.path,
							targetCollection = exportItem.name,
							)
					except Exception as err:
						print(f"Chain Export Failed: {str(err)}")
						failCount += 1
				else:
					print("RE Chain Editor is not installed. Skipping batch export entry.")
					failCount += 1
			elif exportItem.exportType == "CHAIN2":
				if hasattr(bpy.types, "OBJECT_PT_chain_object_mode_panel"):
					try:
						bpy.ops.re_chain2.exportfile(
							filepath = exportItem.path,
							targetCollection = exportItem.name,
							)
					except Exception as err:
						print(f"Chain2 Export Failed: {str(err)}")
						failCount += 1
				else:
					print("RE Chain Editor is not installed. Skipping batch export entry.")
					failCount += 1
			elif exportItem.exportType == "CLSP":
				if hasattr(bpy.types, "OBJECT_PT_chain_object_mode_panel"):
					try:
						bpy.ops.re_clsp.exportfile(
							filepath = exportItem.path,
							targetCollection = exportItem.name,
							)
					except Exception as err:
						print(f"Chain Export Failed: {str(err)}")
						failCount += 1
				else:
					print("RE Chain Editor is not installed. Skipping batch export entry.")
					failCount += 1
			elif exportItem.exportType == "SFUR":
				try:
					bpy.ops.re_sfur.exportfile(
						filepath = exportItem.path,
						targetCollection = exportItem.name,
						)
				except Exception as err:
					print(f"SFUR Export Failed: {str(err)}")
					failCount += 1
			else:
				print(f"Unsupported File Type ({exportItem.exportType}), skipping")
				failCount += 1
		return failCount, failures

	def populate(self, context):
		parentDict = {None:None}
		for collection in bpy.data.collections:
			parentDict[collection] = None
			
		for collection in bpy.data.collections:
			for child in collection.children:
				parentDict[child] = collection
		collectionRoots = set()
		for collection in bpy.data.collections:
			if collection.get("~TYPE") in COLLECTION_TYPES:
				parentCol = parentDict[collection]
				#print(f"Found supported collection: {collection.name},Parent:{parentDict[collection]}")
				
				while parentDict[parentCol] != None:
					parentCol = parentDict[parentCol]
				else:
					#print(f"Root collection:{parentCol.name}")
					if parentCol == None:
						collectionRoots.add(collection)
					else:
						collectionRoots.add(parentCol)
		
		#Populate list
		self.itemList_items.clear()
		for collection in collectionRoots:
			populateCollectionList(self.itemList_items, collection, recursionLevel = 0,parentName = "")
		#print(f"Item Count: {len(self.itemList_items)}")
		#Add fbxskel armatures for export
		for armatureObj in [obj for obj in bpy.data.objects if obj.type == "ARMATURE" and (".fbxskel" in obj.name.lower() or (".skeleton" in obj.name.lower()))]:
			item = self.itemList_items.add()
			item.name = armatureObj.name
			item.icon = "ARMATURE_DATA"
			item.exportType = "FBXSKEL"
			item.invalid = True
			if "BatchExport_enabled" in armatureObj:
				item.enabled = bool(armatureObj["BatchExport_enabled"])
			if "BatchExport_path" in armatureObj:
				item.path = armatureObj["BatchExport_path"]
			if item.path == "":
				if bpy.context.scene.re_mdf_toolpanel.modDirectory != "":
					try:
						split = splitNativesPath(bpy.context.scene.re_mdf_toolpanel.modDirectory)
						if split != None:
							assetPath = armatureObj.get("~ASSETPATH",None)
							if assetPath != None:
								item.path = determineExportPath(split[0],item.exportType,assetPath.replace("/",os.sep),bpy.context.scene)
					except Exception as err:
						print(f"Batch Export: Cannot auto determine path for {item.name}: {str(err)}")
	def invoke(self, context, event):
		if self.skipPrompt:
			return self.execute(context)
		else:
			self.populate(context)
			#Move cursor to center so extract window is at the center of the window
			if context.region and context.window:
				context.window.cursor_warp(context.region.width // 2, context.region.height)
		
			return context.window_manager.invoke_props_dialog(self,width = EXPORTER_WINDOW_SIZE,confirm_text = "Batch Export Files")

	
	def draw(self,context):
		layout = self.layout
		rowCount = 13
		uifontscale = 9 * context.preferences.view.ui_scale
		row = layout.row().separator()
		split = layout.split(factor = SPLIT_FACTOR)#Indent list slightly to make it more clear it's a part of a sub panel
		col1 = split.column()
		split2 = col1.split()
		col1sub1 = split2.column()
		col1sub1.alignment = "LEFT"
		col1sub1.label(text=f"Files ({sum(1 for item in self.itemList_items if (not item.hasChild and item.enabled))} selected)")
		col1sub2 = col1.column()
		row = split2.row()
		row.alignment = "RIGHT"
		row.prop(self,"checkAllItems",icon="CHECKMARK", icon_only=True)
		row.prop(self,"uncheckAllItems",icon="X", icon_only=True)
		col1.template_list(
			listtype_name = "MESH_UL_REExporterList", 
			list_id = "itemList",
			dataptr = self,
			propname = "itemList_items",
			active_dataptr = self, 
			active_propname = "itemList_index",
			rows = rowCount,
			type='DEFAULT'
			)
		col2 = split.column()
		col2.label(text="Export Settings")
		box = col2.box()
		if self.itemList_index != -1:
			item = self.itemList_items[self.itemList_index]
			if not item.hasChild and item.exportType != "":
				box.label(text=f"Type: {item.exportType}")
				box.label(text="Export Path")
				
				box.prop(item,"path")
				if item.invalid:
					row = box.row()
					row.alert = True
					row.label(text="Path is empty or missing the file version number on the end. ",icon = "ERROR")
				if item.exportType == "MESH":
					box.prop(item, "exportAllLODs")
					if item.path.endswith((".241111606", ".221108797", ".230110883", ".260209350", ".2109148288")):
						box.prop(item, "shapeKeyExportMode")
					if item.path.endswith(".221108797"):
						box.prop(item, "re4SkinWeights")
					box.prop(item,"autoSolveRepeatedUVs")
					box.prop(item,"preserveSharpEdges")
					box.prop(item,"splitLoopVertices")
					row = box.row(align=True)
					row.prop(item,"limitTotal")
					limitRow = row.row(align=True)
					limitRow.enabled = item.limitTotal
					limitRow.prop(item,"limitTotalCount")
					box.prop(item, "materialWeightLimits")
					box.prop(item,"normalizeWeights")
					box.prop(item, "rotate90")
					box.prop(item, "useBlenderMaterialName")
					box.prop(item, "preserveBoneMatrices")
					box.prop(item, "preserveMaterialTable")
					box.prop(item, "exportBoundingBoxes")
			else:
				box.label(text=f"Select a file from the list to configure export settings.")
				

class WM_OT_SolveRepeatedUVs(Operator):
	bl_label = "Solve Repeated UVs"
	bl_idname = "re_mesh.solve_repeated_uvs"
	bl_description = "Splits connected UV islands"
	def execute(self, context):

		if context.selected_objects != []:
			selection = context.selected_objects	
		else:
			selection = bpy.context.scene.objects
		
		solveRepeatedUVs(selection)
		
		if context.selected_objects == []: 
			self.report({"INFO"},"Solved repeated UVs on all objects.")
		else:
			self.report({"INFO"},"Solved repeated UVs on selected objects.")
		return {'FINISHED'}
	
class WM_OT_QuickBatchExport(Operator):
	bl_label = "Quick Batch Export"
	bl_idname = "re_mesh.quick_batch_export"
	bl_description = "Single click batch export. Works the same as RE Batch Export but there is no prompt to configure settings.\nThe previous settings of RE Batch Export are used."
	def execute(self, context):
		return bpy.ops.re_mesh.batch_exporter('EXEC_DEFAULT', skipPrompt=True)