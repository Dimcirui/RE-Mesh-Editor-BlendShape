"""English / Chinese switch for this addon's panels.

The language belongs to the addon, not to Blender's Interface Language: the
switch at the top of the RE Mesh sidebar tab changes only this addon's text.
The choice is saved in Blender's user config folder; until it is first set it
follows Blender's interface locale.

English text is the key: T("Import Mesh") gives the Chinese text in Chinese
and the key itself otherwise, or when no translation exists. Operator buttons
and tooltips are looked up by bl_idname, property labels by property name.
"""

import os

import bpy
from bpy.props import StringProperty

from .i18n_strings import TEXT, OPERATORS, PROPERTIES

LANGUAGES = ("EN", "ZH")
_CONFIG_NAME = "re_mesh_editor_lang.txt"
_language = "EN"


def _config_path():
	try:
		folder = bpy.utils.user_resource("CONFIG")
	except Exception:
		folder = os.path.expanduser("~")
	return os.path.join(folder, _CONFIG_NAME)


def _locale_language():
	try:
		return "ZH" if bpy.app.translations.locale.lower().startswith("zh") else "EN"
	except Exception:
		return "EN"


def load_language():
	global _language
	try:
		with open(_config_path(), "r", encoding="utf-8") as file:
			value = file.read().strip().upper()
		_language = value if value in LANGUAGES else "EN"
	except Exception:
		_language = _locale_language()
	return _language


def get_language():
	return _language


def is_chinese():
	return _language == "ZH"


def set_language(language):
	global _language
	_language = language if language in LANGUAGES else "EN"
	try:
		with open(_config_path(), "w", encoding="utf-8") as file:
			file.write(_language)
	except Exception:
		pass


def T(text):
	"""Text for the current language; English text is its own key."""
	if _language == "ZH":
		return TEXT.get(text) or text
	return text


def op(layout, idname, **kwargs):
	"""layout.operator with the button text in the current language."""
	if "text" in kwargs:
		kwargs["text"] = T(kwargs["text"])
	elif _language == "ZH" and idname in OPERATORS:
		kwargs["text"] = OPERATORS[idname][0]
	return layout.operator(idname, **kwargs)


def _property_kwargs(data, name, kwargs):
	if "text" in kwargs:
		kwargs["text"] = T(kwargs["text"])
	elif _language == "ZH":
		label = PROPERTIES.get(name)
		if label:
			kwargs["text"] = label
	return kwargs


def prop(layout, data, name, **kwargs):
	"""layout.prop with the label in the current language."""
	return layout.prop(data, name, **_property_kwargs(data, name, kwargs))


def prop_search(layout, data, name, search_data, search_name, **kwargs):
	return layout.prop_search(data, name, search_data, search_name, **_property_kwargs(data, name, kwargs))


def redraw_all(context):
	try:
		for window in context.window_manager.windows:
			for area in window.screen.areas:
				area.tag_redraw()
	except Exception:
		pass


class RE_MESH_OT_set_language(bpy.types.Operator):
	bl_idname = "re_mesh.set_language"
	bl_label = "RE Mesh Editor Language"
	bl_options = {"INTERNAL"}

	language: StringProperty(default = "")

	@classmethod
	def description(cls, context, properties):
		return T("Switch the RE Mesh Editor panels between English and Chinese. Blender's own interface is not changed")

	def execute(self, context):
		language = self.language if self.language in LANGUAGES else ("EN" if _language == "ZH" else "ZH")
		set_language(language)
		redraw_all(context)
		return {"FINISHED"}


def draw_language_toggle(layout):
	row = layout.row(align = True)
	row.operator("re_mesh.set_language", text = "English", depress = _language == "EN").language = "EN"
	row.operator("re_mesh.set_language", text = "中文", depress = _language == "ZH").language = "ZH"


class OBJECT_PT_REMeshLanguagePanel(bpy.types.Panel):
	bl_label = "RE Mesh Editor Language"
	bl_idname = "OBJECT_PT_re_mesh_language_panel"
	bl_space_type = "VIEW_3D"
	bl_region_type = "UI"
	bl_category = "RE Mesh"
	bl_options = {"HIDE_HEADER"}
	bl_order = -1

	@classmethod
	def poll(cls, context):
		return context is not None and "HIDE_RE_MDF_EDITOR_TAB" not in context.scene

	def draw(self, context):
		row = self.layout.row()
		row.label(text = T("Language"), icon = "WORLD")
		draw_language_toggle(row)


def _localize_panel(cls):
	"""Draw the panel title through T(). bl_label is emptied because Blender draws
	it after draw_header, and kept for lookups as _i18n_label."""
	if "draw_header" in cls.__dict__ or not cls.__dict__.get("bl_label"):
		return
	label = cls.bl_label
	cls._i18n_label = label
	cls.bl_label = ""

	def draw_header(self, context):
		self.layout.label(text = T(label))
	cls.draw_header = draw_header


def _localize_operator(cls):
	"""Tooltips in the current language for operators that have a translation."""
	idname = getattr(cls, "bl_idname", "")
	if idname not in OPERATORS or "description" in cls.__dict__:
		return
	english = cls.__dict__.get("bl_description") or (cls.__doc__ or "").strip()
	chinese = OPERATORS[idname][1]

	@classmethod
	def description(cls, context, properties):
		return chinese if _language == "ZH" and chinese else english
	cls.description = description


LOCALIZED_PANELS = {
	"OBJECT_PT_re_mod_workspace_panel",
	"OBJECT_PT_mesh_tools_panel",
	"OBJECT_PT_mesh_armature_tools_panel",
	"OBJECT_PT_re_asset_extension_panel",
	"OBJECT_PT_mdf_tools_panel",
	"OBJECT_PT_mdf_material_preset_panel",
	"OBJECT_PT_mdf_material_preview_panel",
	"OBJECT_PT_mdf_material_load_settings_panel",
	"OBJECT_PT_mdf_material_panel",
	"OBJECT_PT_mdf_material_flags_panel",
	"OBJECT_PT_mdf_material_proplist_panel",
	"OBJECT_PT_mdf_material_texturebindinglist_panel",
	"OBJECT_PT_mdf_material_mmtrsindexlist_panel",
	"OBJECT_PT_mdf_material_gpbfdatalist_panel",
	"OBJECT_PT_sfur_tools_panel",
	"OBJECT_PT_sfur_entry_panel",
	"OBJECT_PT_tex_tools_panel",
}


def localize_classes(classes):
	"""Call before the classes are registered: Blender reads draw_header and
	description when a class is registered."""
	for cls in classes:
		if issubclass(cls, bpy.types.Panel) and getattr(cls, "bl_idname", "") in LOCALIZED_PANELS:
			_localize_panel(cls)
		elif issubclass(cls, bpy.types.Operator):
			_localize_operator(cls)


def register(classes):
	load_language()
	localize_classes(classes)
	bpy.utils.register_class(RE_MESH_OT_set_language)
	bpy.utils.register_class(OBJECT_PT_REMeshLanguagePanel)


def unregister():
	bpy.utils.unregister_class(OBJECT_PT_REMeshLanguagePanel)
	bpy.utils.unregister_class(RE_MESH_OT_set_language)
