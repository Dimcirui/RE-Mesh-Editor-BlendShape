import bpy
from ..i18n import T, op, prop, prop_search

from bpy.types import (Panel,
					   Menu,
					   Operator,
					   PropertyGroup,
					   )


class OBJECT_PT_TexConversionPanel(Panel):
	bl_label = "RE Tex Conversion"
	bl_idname = "OBJECT_PT_tex_tools_panel"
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
		row = layout.row()
		row.emboss = "PULLDOWN_MENU"
		row.label(text = T("Drag files onto the 3D view to convert."))
		op(layout, "re_tex.convert_tex_dds_files")
		
		layout.label(text = T("Convert Image Directory"))
		prop(layout, re_mdf_toolpanel, "textureDirectory")
		op(layout, "re_tex.convert_tex_directory")
		#prop(layout, re_mdf_toolpanel, "createStreamingTextures")
		prop(layout, re_mdf_toolpanel, "openConvertedFolder")
		op(layout, "re_tex.copy_converted_tex")
		
		