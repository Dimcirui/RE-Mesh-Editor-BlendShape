import bpy
from ..i18n import T, op, prop, prop_search

from bpy.types import (Panel,
					   Menu,
					   Operator,
					   PropertyGroup,
					   )
from .re_mdf_param_profiles import profileForMaterial,drawParamDetails,drawTextureDetails,text as profileText
from ..mesh.mmtr_weight_limits import getMMTRWeightLabel,getMaterialNativesRoot,getMixedBoneWeights


def tag_redraw(context, space_type="PROPERTIES", region_type="WINDOW"):
	for window in context.window_manager.windows:
		for area in window.screen.areas:
			if area.spaces[0].type == space_type:
				for region in area.regions:
					if region.type == region_type:
						region.tag_redraw()

		
class OBJECT_PT_MDFObjectModePanel(Panel):
	bl_label = "RE MDF Tools"
	bl_idname = "OBJECT_PT_mdf_tools_panel"
	bl_space_type = "VIEW_3D"   
	bl_region_type = "UI"
	bl_category = "RE Mesh"   
	bl_context = "objectmode"

	@classmethod
	def poll(self,context):
		return context is not None and "HIDE_RE_MDF_EDITOR_TAB" not in context.scene

	def draw(self, context):
		layout = self.layout
		scene = context.scene
		re_mdf_toolpanel = scene.re_mdf_toolpanel
		row = layout.row(align = True)
		op(row, "re_mdf.importfile", text = "Import MDF", icon = "IMPORT")
		op(row, "re_mdf.exportfile", text = "Export MDF", icon = "EXPORT")
		row = layout.row(align = True)
		op(row, "re_mesh.importfile", text = "Import Mesh", icon = "IMPORT")
		op(row, "re_mesh.exportfile", text = "Export Mesh", icon = "EXPORT")
		op(layout, "re_mdf.create_mdf_collection",icon = "COLLECTION_NEW")
		layout.label(text = T("Active MDF Material Collection"))
		prop_search(layout, re_mdf_toolpanel, "mdfCollection",bpy.data,"collections",icon = "COLLECTION_COLOR_05")
		layout.label(text = T("Active Game"))
		prop(layout, re_mdf_toolpanel, "activeGame")
		op(layout, "re_mdf.reindex_materials")
		op(layout, "re_mdf.nullify_texture_bindings")
		
		
		
class OBJECT_PT_MDFMaterialPresetPanel(Panel):
	bl_label = "MDF Material Presets"
	bl_idname = "OBJECT_PT_mdf_material_preset_panel"
	bl_parent_id = "OBJECT_PT_mdf_tools_panel"  # Specify the ID of the parent panel
	bl_space_type = "VIEW_3D"   
	bl_region_type = "UI"
	bl_category = "RE Mesh"   
	bl_options = {'DEFAULT_CLOSED'}
	
	def draw(self, context):
		layout = self.layout
		obj = context.active_object
		re_mdf_toolpanel = context.scene.re_mdf_toolpanel
		row = layout.row()
		row.emboss = "PULLDOWN_MENU"
		row.label(text = T("Premade MDF materials."))
		split = layout.split(factor=0.025)#Indent list slightly to make it more clear it's a part of a sub panel
		col1 = split.column()
		col2 = split.column()
		prop(col2, re_mdf_toolpanel, "materialPresets")
		op(col2, "re_mdf.add_preset_material")
		
		op(col2, "re_mdf.save_selected_as_preset")
		op(col2, "re_mdf.open_preset_folder")

class OBJECT_PT_MDFMaterialPreviewPanel(Panel):
	bl_label = "MDF Preview"
	bl_idname = "OBJECT_PT_mdf_material_preview_panel"
	bl_parent_id = "OBJECT_PT_mdf_tools_panel"  # Specify the ID of the parent panel
	bl_space_type = "VIEW_3D"   
	bl_region_type = "UI"
	bl_category = "RE Mesh"   
	bl_options = {'DEFAULT_CLOSED'}
	
	def draw(self, context):
		layout = self.layout
		obj = context.active_object
		re_mdf_toolpanel = context.scene.re_mdf_toolpanel
		row = layout.row()
		row.emboss = "PULLDOWN_MENU"
		row.label(text = T("View MDF materials in Blender."))
		split = layout.split(factor=0.025)#Indent list slightly to make it more clear it's a part of a sub panel
		col1 = split.column()
		col2 = split.column()
		
		
		col2.label(text = T("Mesh Collection"))
		prop_search(col2, re_mdf_toolpanel, "meshCollection",bpy.data,"collections",icon = "COLLECTION_COLOR_01")
		col2.label(text = T("Mod Directory"))
		prop(col2, re_mdf_toolpanel, "modDirectory")
		op(col2, "re_mdf.apply_mdf")
		from ..sfur.blender_sfur_preview import draw_controls
		draw_controls(col2,context,choose_collection=True)
		clock = bpy.data.node_groups.get("MHWildsTime")
		ready = clock is not None and "Animate" in clock.nodes
		playing = ready and clock.nodes["Animate"].outputs[0].default_value > 0.0 and context.screen is not None and context.screen.is_animation_playing
		row = col2.row(align = True)
		row.enabled = ready
		op(row, "re_mdf.toggle_material_animation",text = "Pause Material Effects" if playing else "Play Material Effects",icon = "PAUSE" if playing else "PLAY",depress = playing)
		op(row, "re_mdf.toggle_material_animation",text = "Reset",icon = "REW").action = "RESET"
		if not ready:
			col2.label(text = T("No timed material effects loaded."),icon = "INFO")
			col2.label(text = T("Enable AnimEmit/SecEmit, then apply MDF."))

class OBJECT_PT_MDFMaterialLoadSettingsPanel(Panel):
	bl_label = "MDF Load Settings"
	bl_idname = "OBJECT_PT_mdf_material_load_settings_panel"
	bl_parent_id = "OBJECT_PT_mdf_material_preview_panel"  # Specify the ID of the parent panel
	bl_space_type = "VIEW_3D"   
	bl_region_type = "UI"
	bl_category = "RE Mesh"   
	bl_options = {'DEFAULT_CLOSED'}
	
	def draw(self, context):
		layout = self.layout
		obj = context.active_object
		re_mdf_toolpanel = context.scene.re_mdf_toolpanel
		split = layout.split(factor=0.025)#Indent list slightly to make it more clear it's a part of a sub panel
		col1 = split.column()
		col2 = split.column()
		col2.alignment='RIGHT'
		prop(col2, re_mdf_toolpanel,"reloadCachedTextures")
		prop(col2, re_mdf_toolpanel, "loadUnusedTextures")
		prop(col2, re_mdf_toolpanel, "loadUnusedProps")
		prop(col2, re_mdf_toolpanel, "useBackfaceCulling")
		
		
class OBJECT_PT_MDFMaterialPanel(Panel):
	bl_label = "RE MDF Material Settings"
	bl_idname = "OBJECT_PT_mdf_material_panel"
	bl_space_type = "PROPERTIES"   
	bl_region_type = "WINDOW"
	bl_category = "RE MDF Material Settings"
	bl_context = "object"

	
	@classmethod
	def poll(self,context):
		
		obj = context.active_object if context else None
		return obj is not None and obj.mode == "OBJECT" and obj.get("~TYPE",None) == "RE_MDF_MATERIAL" and not "HIDE_RE_MDF_EDITOR_PANEL" in context.scene

	def draw(self, context):
		layout = self.layout
		obj = context.active_object
		re_mdf_material = obj.re_mdf_material
		
		split = layout.split(factor=0.025)
		col1 = split.column()
		col2 = split.column()
		title = f"{re_mdf_material.gameName} {T('Material')}"
		weightLimit,mixedBones = getMMTRWeightLabel(re_mdf_material.gameName, re_mdf_material.mmtrPath, getMaterialNativesRoot(obj))
		if weightLimit is not None and mixedBones:
			title += " - " + T("{count} weights + {mixed} weights (1024 bones)").format(count = weightLimit, mixed = getMixedBoneWeights(weightLimit))
		elif weightLimit is not None:
			title += " - " + T("{count} weights").format(count = weightLimit)
		elif mixedBones:
			title += " - " + T("1024 bones")
		row = col2.row()
		row.label(text = title)
		op(row, "re_mdf.refresh_weight_limits", icon = "FILE_REFRESH")
		split = layout.split(factor=0.01)
		col3 = split.column()
		col4 = split.column()
		col4.alignment='RIGHT'
		col4.use_property_split = True
		
		prop(col4, re_mdf_material, "materialName")
		prop(col4, re_mdf_material, "mmtrPath") 
		prop(col4, re_mdf_material, "shaderType")
		prop(col4, re_mdf_material, "linkedMaterial")
		prop(col4, re_mdf_material, "weightLimitMode")
		if re_mdf_material.weightLimitMode == "MANUAL":
			prop(col4, re_mdf_material, "weightLimitCount")

class OBJECT_PT_MDFFlagsPanel(Panel):
	bl_label = "Flags"
	bl_idname = "OBJECT_PT_mdf_material_flags_panel"
	bl_parent_id = "OBJECT_PT_mdf_material_panel"  # Specify the ID of the parent panel
	bl_space_type = 'PROPERTIES'
	bl_region_type = 'WINDOW'
	bl_options = {'DEFAULT_CLOSED'}
	
	def draw(self, context):
		layout = self.layout
		obj = context.active_object
		flags = obj.re_mdf_material.flags
		split = layout.split(factor=0.025)#Indent list slightly to make it more clear it's a part of a sub panel
		col1 = split.column()
		col2 = split.column()
		col2.alignment='RIGHT'
		prop(col2, flags, "hideMaterialInGame")
		prop(col2, flags, "shaderLODNum")
		prop(col2, flags, "bakeTextureArraySize")
		col2.separator()
		
		prop(col2, flags,"flagIntValue")
		prop(col2, flags, "flagIntValueB")
		col2.separator()
		col2.separator(type = "LINE")
		
		#Only the flags this material's MDF version has, in bit order; flagsB fields start after a line
		from .re_mdf_propertyGroups import getFlagsLayout#Imported here, the property groups import this module indirectly
		from .file_re_mdf import isMDFFlagIgnored
		for name,bit,width,signed in getFlagsLayout(flags):
			if bit == 32:
				col2.separator()
				col2.separator(type = "LINE")
			row = col2.row()
			#Grayed out: bits without a known meaning, and flags whose value the game ignores
			row.enabled = not (name.startswith("reserved") or isMDFFlagIgnored(name,flags.AlphaMaskUsed))
			prop(row, flags,name)


class OBJECT_PT_MDFMaterialPropertyListPanel(Panel):
	bl_label = "Property List"
	bl_idname = "OBJECT_PT_mdf_material_proplist_panel"
	bl_parent_id = "OBJECT_PT_mdf_material_panel"  # Specify the ID of the parent panel
	bl_space_type = 'PROPERTIES'
	bl_region_type = 'WINDOW'

	def draw(self, context):
		layout = self.layout
		obj = context.active_object
		re_mdf_material = obj.re_mdf_material
		
		split = layout.split(factor=0.025)#Indent list slightly to make it more clear it's a part of a sub panel
		col1 = split.column()
		col2 = split.column()
		col2.label(text = f"{T('Property Count')}: {str(len(obj.re_mdf_material.propertyList_items))}")
		matched = profileForMaterial(re_mdf_material,context)
		if matched:
			col2.label(text = f"{profileText('profile')}: {matched.title()}",icon = "INFO")
		col2.template_list(
			listtype_name = "MESH_UL_MDFPropertyList", 
			list_id = "",
			dataptr = re_mdf_material,
			propname = "propertyList_items",
			active_dataptr = re_mdf_material, 
			active_propname = "propertyList_index",
			rows = 6,
			type='DEFAULT'
			)
		items = re_mdf_material.propertyList_items
		if matched and 0 <= re_mdf_material.propertyList_index < len(items):
			drawParamDetails(col2,context,matched,items[re_mdf_material.propertyList_index].prop_name)
		
class OBJECT_PT_MDFMaterialTextureBindingListPanel(Panel):
	bl_label = "Texture Bindings"
	bl_idname = "OBJECT_PT_mdf_material_texturebindinglist_panel"
	bl_parent_id = "OBJECT_PT_mdf_material_panel"  # Specify the ID of the parent panel
	bl_space_type = 'PROPERTIES'
	bl_region_type = 'WINDOW'

	def draw(self, context):
		layout = self.layout
		obj = context.active_object
		re_mdf_material = obj.re_mdf_material
		split = layout.split(factor=0.025)#Indent list slightly to make it more clear it's a part of a sub panel
		col1 = split.column()
		col2 = split.column()
		col2.label(text = f"{T('Texture Binding Count')}: {str(len(obj.re_mdf_material.textureBindingList_items))}")
		op(col2, "re_mdf.replace_texture_bindings")
		col2.template_list(
			listtype_name = "MESH_UL_MDFTextureBindingList", 
			list_id = "",
			dataptr = re_mdf_material,
			propname = "textureBindingList_items",
			active_dataptr = re_mdf_material, 
			active_propname = "textureBindingList_index",
			rows = 6,
			type='DEFAULT'
			)
		matched = profileForMaterial(re_mdf_material,context)
		items = re_mdf_material.textureBindingList_items
		if matched and 0 <= re_mdf_material.textureBindingList_index < len(items):
			drawTextureDetails(col2,context,matched,items[re_mdf_material.textureBindingList_index].textureType)
class OBJECT_PT_MDFMaterialMMTRSIndexListPanel(Panel):
	bl_label = "MMTRS Data"
	bl_idname = "OBJECT_PT_mdf_material_mmtrsindexlist_panel"
	bl_parent_id = "OBJECT_PT_mdf_material_panel"  # Specify the ID of the parent panel
	bl_space_type = 'PROPERTIES'
	bl_region_type = 'WINDOW'
	bl_options = {'DEFAULT_CLOSED'}
	@classmethod
	def poll(self,context):
		return context.active_object != None and len(context.active_object.re_mdf_material.mmtrsData_items) != 0
	
	def draw(self, context):
		layout = self.layout
		obj = context.active_object
		re_mdf_material = obj.re_mdf_material
		split = layout.split(factor=0.025)#Indent list slightly to make it more clear it's a part of a sub panel
		col1 = split.column()
		col2 = split.column()
		col2.label(text = T("Do not change these unless you know what you're doing."))
		col2.label(text = f"{T('Index Count')}: {str(len(obj.re_mdf_material.mmtrsData_items))}")
		col2.template_list(
			listtype_name = "MESH_UL_MDFMMTRSDataList", 
			list_id = "",
			dataptr = re_mdf_material,
			propname = "mmtrsData_items",
			active_dataptr = re_mdf_material, 
			active_propname = "mmtrsData_index",
			rows = 8,
			type='DEFAULT'
			)

class OBJECT_PT_MDFMaterialGPBFDataListPanel(Panel):
	bl_label = "GPBF Data"
	bl_idname = "OBJECT_PT_mdf_material_gpbfdatalist_panel"
	bl_parent_id = "OBJECT_PT_mdf_material_panel"  # Specify the ID of the parent panel
	bl_space_type = 'PROPERTIES'
	bl_region_type = 'WINDOW'
	bl_options = {'DEFAULT_CLOSED'}
	@classmethod
	def poll(self,context):
		return context.active_object != None and len(context.active_object.re_mdf_material.gpbfData_items) != 0
	
	def draw(self, context):
		layout = self.layout
		obj = context.active_object
		re_mdf_material = obj.re_mdf_material
		split = layout.split(factor=0.025)#Indent list slightly to make it more clear it's a part of a sub panel
		col1 = split.column()
		col2 = split.column()
		col2.label(text = T("Do not change these unless you know what you're doing."))
		col2.label(text = f"{T('Index Count')}: {str(len(obj.re_mdf_material.gpbfData_items))}")
		col2.template_list(
			listtype_name = "MESH_UL_MDFGPBFDataList", 
			list_id = "",
			dataptr = re_mdf_material,
			propname = "gpbfData_items",
			active_dataptr = re_mdf_material, 
			active_propname = "gpbfData_index",
			rows = 3,
			type='DEFAULT'
			)	