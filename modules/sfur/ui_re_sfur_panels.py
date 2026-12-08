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
		op(layout, "re_sfur.create_sfur_collection",icon = "COLLECTION_NEW")
		layout.label(text = T("Active SFur Collection"))
		prop_search(layout, re_mdf_toolpanel, "sFurCollection",bpy.data,"collections",icon = "COLLECTION_COLOR_08")
		op(layout, "re_sfur.add_sfur_entry")
		op(layout, "re_sfur.reindex_entries")
		from .blender_sfur_preview import draw_controls
		draw_controls(layout,context)
		
		
		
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
		return obj is not None and obj.mode == "OBJECT" and obj.get("~TYPE",None) == "RE_SFUR_ENTRY" and not "HIDE_RE_MDF_EDITOR_PANEL" in context.scene

	def draw(self, context):
		layout = self.layout
		obj = context.active_object
		re_sfur_data = obj.re_sfur_data
		layout.label(text = T("Static preview; wind and physics are not simulated."))
		from .blender_sfur_preview import draw_controls
		draw_controls(layout,context)
		split = layout.split(factor=0.025)
		col1 = split.column()
		col2 = split.column()
		split = layout.split(factor=0.01)
		col3 = split.column()
		col4 = split.column()
		col4.alignment='RIGHT'
		col4.use_property_split = True
		
		col4.separator()
		prop(col4, re_sfur_data, "materialName")
		prop(col4, re_sfur_data, "groomingTexturePath")
		prop(col4, re_sfur_data, "shellCount")
		prop(col4, re_sfur_data, "shellThinType")
		prop(col4, re_sfur_data, "groomingTexCoordType")
		prop(col4, re_sfur_data, "shellHeight",slider = True)
		prop(col4, re_sfur_data, "bendRate",slider = True)
		prop(col4, re_sfur_data, "bendRootRate",slider = True)
		prop(col4, re_sfur_data, "normalTransformRate",slider = True)
		prop(col4, re_sfur_data, "stiffness",slider = True)
		prop(col4, re_sfur_data, "stiffnessDistribution",slider = True)
		prop(col4, re_sfur_data, "springCoefficient",slider = True)
		prop(col4, re_sfur_data, "damping",slider = True)
		prop(col4, re_sfur_data, "gravityForceScale",slider = True)
		prop(col4, re_sfur_data, "directWindForceScale",slider = True)
		prop(col4, re_sfur_data, "isForceTwoSide")
		prop(col4, re_sfur_data, "isForceAlphaTest")
		prop(col4, re_sfur_data, "unknownFlag")