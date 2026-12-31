import bpy
from ..i18n import T, op, prop, prop_search

from bpy.types import (Panel,
					   Menu,
					   Operator,
					   PropertyGroup,
					   )


def tag_redraw(context, space_type="PROPERTIES", region_type="WINDOW"):
	for window in context.window_manager.windows:
		for area in window.screen.areas:
			if area.spaces[0].type == space_type:
				for region in area.regions:
					if region.type == region_type:
						region.tag_redraw()

		
def draw_entry_settings(layout,re_sfur_data):
	col = layout.column()
	col.use_property_split = True
	prop(col, re_sfur_data, "materialName")
	prop(col, re_sfur_data, "groomingTexturePath")
	prop(col, re_sfur_data, "shellCount")
	prop(col, re_sfur_data, "shellThinType")
	prop(col, re_sfur_data, "groomingTexCoordType")
	prop(col, re_sfur_data, "shellHeight",slider = True)
	prop(col, re_sfur_data, "bendRate",slider = True)
	prop(col, re_sfur_data, "bendRootRate",slider = True)
	prop(col, re_sfur_data, "normalTransformRate",slider = True)
	prop(col, re_sfur_data, "stiffness",slider = True)
	prop(col, re_sfur_data, "stiffnessDistribution",slider = True)
	prop(col, re_sfur_data, "springCoefficient",slider = True)
	prop(col, re_sfur_data, "damping",slider = True)
	prop(col, re_sfur_data, "gravityForceScale",slider = True)
	prop(col, re_sfur_data, "directWindForceScale",slider = True)
	prop(col, re_sfur_data, "isForceTwoSide")
	prop(col, re_sfur_data, "isForceAlphaTest")
	prop(col, re_sfur_data, "shellBottomSave")
	prop(col, re_sfur_data, "isDisabled")


def draw_fur_mesh(layout,context):
	"""Everything about the fur of the active mesh, in the sidebar and in Object properties."""
	from .blender_sfur_groom import fur_entries,fur_slots,panel_mesh
	from .blender_sfur_preview import draw_controls
	from .blender_sfur_tile import draw_settings as draw_strand_settings
	from .blender_sfur_mask import draw_settings as draw_mask_settings
	entries = fur_entries(context)
	obj = panel_mesh(context)
	obj_entry = context.active_object if context.active_object is not None and context.active_object.get("~TYPE") == "RE_SFUR_ENTRY" else None
	if obj is None and obj_entry is not None:
		layout.label(text = T("No mesh uses this material."),icon = "INFO")
		draw_entry_settings(layout,obj_entry.re_sfur_data)
	elif obj is None:
		layout.label(text = T("Select the fur mesh to see its settings."),icon = "INFO")
	else:
		layout.label(text = obj.name,icon = "MESH_DATA")
		slots = fur_slots(obj,entries)
		used = [entry for entry in dict.fromkeys(slots.values()) if entry is not None]
		if not used:
			layout.label(text = T("This mesh has no shell fur entry."),icon = "INFO")
			op(layout, "re_sfur.setup_mesh",icon = "ADD")
		else:
			row = layout.row(align = True)
			op(row, "re_sfur.start_comb",icon = "BRUSH_DATA")
			op(row, "re_sfur.clear_comb",icon = "LOOP_BACK")
			draw_strand_settings(layout,obj)
			draw_mask_settings(layout,obj)
			op(layout, "re_sfur.bake_groom",icon = "RENDER_STILL")
			draw_controls(layout,context)
		for entry in used:
			header,body = layout.panel("re_sfur_settings_" + entry.name)
			header.label(text = T("Fur Settings") + ": " + entry.re_sfur_data.materialName)
			if body:
				draw_entry_settings(body,entry.re_sfur_data)


class OBJECT_PT_SFurObjectModePanel(Panel):
	bl_label = "RE SFur Tools"
	bl_idname = "OBJECT_PT_sfur_tools_panel"
	bl_space_type = "VIEW_3D"   
	bl_region_type = "UI"
	bl_category = "RE Mesh"   
	bl_context = "objectmode"
	bl_options = {'DEFAULT_CLOSED'}
	
	@classmethod
	def poll(self,context):
		return context is not None and "HIDE_RE_MDF_EDITOR_TAB" not in context.scene

	def draw(self, context):
		layout = self.layout
		scene = context.scene
		re_mdf_toolpanel = scene.re_mdf_toolpanel
		draw_fur_mesh(layout,context)
		header,body = layout.panel("re_sfur_file",default_closed = True)
		header.label(text = T("SFur File"))
		if body:
			op(body, "re_sfur.create_sfur_collection",icon = "COLLECTION_NEW")
			body.label(text = T("Active SFur Collection"))
			prop_search(body, re_mdf_toolpanel, "sFurCollection",bpy.data,"collections",icon = "COLLECTION_COLOR_08")
			op(body, "re_sfur.add_sfur_entry")
			op(body, "re_sfur.reindex_entries")
		
		
		
class OBJECT_PT_SFurEntryPanel(Panel):
	bl_label = "RE Shell Fur Settings"
	bl_idname = "OBJECT_PT_sfur_entry_panel"
	bl_space_type = "PROPERTIES"   
	bl_region_type = "WINDOW"
	bl_category = "RE Shell Fur Settings"
	bl_context = "object"

	
	@classmethod
	def poll(self,context):
		obj = context.active_object if context else None
		if obj is None or obj.mode != "OBJECT" or "HIDE_RE_MDF_EDITOR_PANEL" in context.scene:
			return False
		if obj.get("~TYPE",None) == "RE_SFUR_ENTRY":
			return True
		from .blender_sfur_groom import fur_entries,fur_slots,panel_mesh
		mesh = panel_mesh(context)
		return mesh is not None and any(entry is not None for entry in fur_slots(mesh,fur_entries(context)).values())

	def draw(self, context):
		layout = self.layout
		layout.label(text = T("Static preview; wind and physics are not simulated."))
		draw_fur_mesh(layout,context)
