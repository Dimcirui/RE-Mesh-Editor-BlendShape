"""English / Chinese switch: registration, panel titles, tooltips, persistence,
and every localized panel drawn in both languages through a recording layout.

Run with Blender --background --factory-startup --python-exit-code 1 --python
tests/test_i18n_blender.py. The saved language file is restored afterwards.
"""
import importlib
import os
from pathlib import Path
import sys

import addon_utils
import bpy


class Recorder:
	"""Stands in for UILayout: records text, returns itself for nested layouts."""

	def __init__(self, texts):
		self.texts = texts

	def __getattr__(self, name):
		def call(*args, **kwargs):
			if "text" in kwargs and isinstance(kwargs["text"], str):
				self.texts.append(kwargs["text"])
			if name == "panel":
				return Recorder(self.texts), Recorder(self.texts)
			if name in ("split", "row", "column", "box", "grid_flow", "column_flow"):
				return Recorder(self.texts)
			return Recorder(self.texts)
		return call

	def __setattr__(self, name, value):
		object.__setattr__(self, name, value)


class FakePanel:
	def __init__(self, texts):
		self.layout = Recorder(texts)


def draw_all(i18n, context):
	texts = []
	for idname in sorted(i18n.LOCALIZED_PANELS) + ["OBJECT_PT_re_mesh_language_panel"]:
		cls = getattr(bpy.types, idname)
		panel = FakePanel(texts)
		if hasattr(cls, "draw_header"):
			cls.draw_header(panel, context)
		cls.draw(panel, context)
	return texts


def main():
	repo = Path(__file__).resolve().parents[1]
	sys.path.insert(0, str(repo.parent))
	i18n_path = None
	saved = None
	try:
		config = os.path.join(bpy.utils.user_resource("CONFIG"), "re_mesh_editor_lang.txt")
		i18n_path = config
		saved = Path(config).read_bytes() if os.path.exists(config) else None
		addon_utils.enable(repo.name, default_set=True)
		i18n = importlib.import_module(repo.name + ".modules.i18n")
		strings = importlib.import_module(repo.name + ".modules.i18n_strings")
		profiles = importlib.import_module(repo.name + ".modules.mdf.re_mdf_param_profiles")

		assert hasattr(bpy.types, "OBJECT_PT_re_mesh_language_panel")
		for idname in i18n.LOCALIZED_PANELS:
			cls = getattr(bpy.types, idname)
			assert cls.bl_label == "" and cls._i18n_label in strings.TEXT, (idname, cls._i18n_label)
		print("PASS every localized panel draws a translated title", flush=True)

		missing = [idname for idname in strings.OPERATORS
				   if not idname.startswith("re_asset.") and not hasattr(getattr(bpy.ops, idname.split(".")[0]), idname.split(".")[1])]
		assert not missing, missing
		print("PASS translated operators exist", flush=True)

		assert bpy.ops.re_mesh.set_language(language = "ZH") == {"FINISHED"}
		assert i18n.get_language() == "ZH" and Path(config).read_text() == "ZH"
		assert i18n.T("Import Mesh") == "导入网格" and i18n.T("not in the table") == "not in the table"
		assert profiles.language() == "zh"
		assert i18n.load_language() == "ZH"
		print("PASS Chinese is saved, read back and used by parameter meanings", flush=True)

		# draw every panel with an MDF material and an SFur entry active
		mdf = bpy.data.objects.new("MDFMat", None)
		mdf["~TYPE"] = "RE_MDF_MATERIAL"
		bpy.context.scene.collection.objects.link(mdf)
		context = bpy.context.copy()
		chinese_texts = draw_all(i18n, type("Ctx", (), dict(context, active_object = mdf, scene = bpy.context.scene, window_manager = bpy.context.window_manager, screen = None, preferences = bpy.context.preferences))())
		assert "导入网格" in chinese_texts and "RE 网格工具" in chinese_texts and "语言" in chinese_texts, chinese_texts
		assert "创建网格集合" in chinese_texts and "背面剔除" in chinese_texts, chinese_texts

		bpy.ops.re_mesh.set_language(language = "EN")
		english_texts = draw_all(i18n, type("Ctx", (), dict(context, active_object = mdf, scene = bpy.context.scene, window_manager = bpy.context.window_manager, screen = None, preferences = bpy.context.preferences))())
		assert "Import Mesh" in english_texts and "RE Mesh Tools" in english_texts, english_texts
		assert not any(any("一" <= c <= "鿿" for c in text) for text in english_texts if text != "中文"), english_texts
		assert profiles.language() == "en"
		print("PASS all localized panels draw in Chinese and in English", flush=True)

		# operator tooltips follow the language
		op_cls = next(c for c in bpy.types.Operator.__subclasses__() if getattr(c, "bl_idname", "") == "re_mesh.rename_meshes")
		i18n.set_language("ZH")
		assert op_cls.description(None, None).startswith("把选中的网格")
		i18n.set_language("EN")
		assert op_cls.description(None, None).startswith("Renames selected meshes")
		print("PASS operator tooltips follow the language", flush=True)
	finally:
		if i18n_path:
			if saved is None:
				if os.path.exists(i18n_path):
					os.remove(i18n_path)
			else:
				Path(i18n_path).write_bytes(saved)
	print("ALL PASSED", flush=True)


main()
