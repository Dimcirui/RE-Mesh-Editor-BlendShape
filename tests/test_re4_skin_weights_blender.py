"""Blender background checks for the RE4 6 and 12 weight export layouts, the
weight order and the template weight warnings.

Run with:
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_re4_skin_weights_blender.py

Uses a synthetic mesh with 320 weighted bones (no retail game files).
"""
import importlib
import os
from pathlib import Path
import shutil
import sys
import tempfile
import traceback
import types

import addon_utils
import bpy

REPO = Path(__file__).resolve().parents[1]
MODULE = REPO.name
BONES = 320
VERTS = 640

results = []


def check(name, condition, detail=""):
	results.append(bool(condition))
	print(("PASS " if condition else "FAIL ") + name + ((" :: " + str(detail)) if detail else ""), flush=True)


def build(name, weightsPerVertex, boneCount=BONES):
	collection = bpy.data.collections.new(name + ".mesh")
	collection["~TYPE"] = "RE_MESH_COLLECTION"
	bpy.context.scene.collection.children.link(collection)
	armData = bpy.data.armatures.new(name)
	arm = bpy.data.objects.new(name + " Armature", armData)
	collection.objects.link(arm)
	bpy.context.view_layer.objects.active = arm
	bpy.ops.object.mode_set(mode="EDIT")
	root = None
	for i in range(boneCount):
		bone = armData.edit_bones.new(f"b{i:04d}")
		bone.head, bone.tail = (i * 0.01, 0, 0), (i * 0.01, 0, 0.1)
		if root is None:
			root = bone
		else:
			bone.parent = root
	bpy.ops.object.mode_set(mode="OBJECT")

	columns = VERTS // 2
	verts = [(x * 0.01, 0, z * 0.1) for z in range(2) for x in range(columns)]
	faces = [(x, x + 1, columns + x + 1, columns + x) for x in range(columns - 1)]
	me = bpy.data.meshes.new(name)
	me.from_pydata(verts, [], faces)
	uv = me.uv_layers.new()
	for loop in me.loops:
		co = me.vertices[loop.vertex_index].co
		uv.data[loop.index].uv = (co.x / 4, co.z)
	obj = bpy.data.objects.new("Group_0_Sub_0__" + name, me)
	collection.objects.link(obj)
	obj.parent = arm
	groups = [obj.vertex_groups.new(name=f"b{i:04d}") for i in range(boneCount)]
	total = sum(range(1, weightsPerVertex + 1))
	expected = {}
	for v in range(VERTS):
		row = {}
		for k in range(weightsPerVertex):
			bone = (v + k * 23) % boneCount
			row[f"b{bone:04d}"] = (k + 1) / total
			groups[bone].add([v], (k + 1) / total, "REPLACE")
		expected[tuple(round(c, 3) for c in verts[v])] = row
	obj.modifiers.new("Armature", "ARMATURE").object = arm
	return collection, expected


def read_back(path):
	before = set(bpy.data.collections)
	bpy.ops.re_mesh.importfile(filepath=path, directory=os.path.dirname(path), files=[{"name": os.path.basename(path)}], loadMaterials=False)
	collection = next(c for c in bpy.data.collections if c not in before and c.get("~TYPE") == "RE_MESH_COLLECTION")
	rows = {}
	for obj in collection.all_objects:
		if obj.type != "MESH":
			continue
		for vertex in obj.data.vertices:
			co = tuple(round(c, 3) + 0.0 for c in obj.matrix_world @ vertex.co)
			rows[co] = {obj.vertex_groups[g.group].name: g.weight for g in vertex.groups}
	return collection, rows


def same_weights(expected, rows):
	if len(expected) != len(rows):
		return False, (len(expected), len(rows))
	worst = 0
	for co, row in expected.items():
		other = rows.get(tuple(c + 0.0 for c in co))
		if other is None or set(other) != set(row):
			return False, (co, row, other)
		worst = max(worst, max(abs(other[b] - w) for b, w in row.items()))
	return worst < 0.006, worst


def main(scratch):
	addon_utils.enable(MODULE, default_set=True)
	fmt = importlib.import_module(MODULE + ".modules.mesh.file_re_mesh")
	mesh_io = importlib.import_module(MODULE + ".modules.mesh.blender_re_mesh")

	def export(collection, name, **options):
		path = os.path.join(scratch, name + ".mesh.221108797")
		try:
			result = bpy.ops.re_mesh.exportfile(filepath=path, targetCollection=collection.name, **options)
		except RuntimeError:
			result = {"CANCELLED"}
		return path, result

	def layout(path):
		mesh = fmt.readREMesh(path)
		elements = [(e.typing, e.stride) for e in mesh.meshBufferHeader.vertexElementList]
		return mesh.lodHeader.skinWeightCount, (7, 16) in elements

	for setting, weights, code in (("6WT", 6, 9), ("12WT", 12, 27)):
		collection, expected = build("w" + setting, weights)
		path, result = export(collection, "w" + setting, re4SkinWeights=setting)
		check(f"{setting}: export finished", result == {"FINISHED"}, result)
		check(f"{setting}: header and extra buffer", layout(path) == (code, setting == "12WT"), layout(path))
		imported, rows = read_back(path)
		check(f"{setting}: weights round trip over {BONES} bones", *same_weights(expected, rows))
		check(f"{setting}: layout recorded on import", imported.get(mesh_io.RE4_SKIN_WEIGHTS_KEY) == setting)
		path2, result = export(imported, "auto" + setting)
		check(f"{setting}: Same as Imported Mesh keeps the layout", result == {"FINISHED"} and layout(path2) == (code, setting == "12WT"))
		with open(path, "rb") as a, open(path2, "rb") as b:
			check(f"{setting}: second export has the same size", len(a.read()) == len(b.read()))

	# 12 weights are declared even when no vertex needs them
	collection, expected = build("few", 3)
	path, result = export(collection, "few", re4SkinWeights="12WT")
	check("12WT: extra buffer without a vertex over 6 weights", layout(path) == (27, True), layout(path))
	_, rows = read_back(path)
	check("12WT: 3-weight vertices round trip", *same_weights(expected, rows))

	# Limits
	_, result = export(collection, "over256")
	check("8WT: 320 weighted bones refused", result == {"CANCELLED"}, result)
	collection, expected = build("small", 8, 200)
	path, result = export(collection, "small")
	check("8WT stays the default", result == {"FINISHED"} and layout(path) == (18, False), result)
	imported, rows = read_back(path)
	check("8WT: weights round trip", *same_weights(expected, rows))
	check("8WT: nothing recorded on import", mesh_io.RE4_SKIN_WEIGHTS_KEY not in imported)
	_, result = export(collection, "over6", re4SkinWeights="6WT")
	check("6WT: 8 weights per vertex refused", result == {"CANCELLED"}, result)
	path, result = export(collection, "limited", re4SkinWeights="6WT", limitTotal=True, limitTotalCount=8)
	_, rows = read_back(path)
	check("6WT: Limit Total never keeps more than 6", result == {"FINISHED"} and max(map(len, rows.values())) == 6, result)

	# Weights are written largest first (build() assigns them smallest first)
	mesh = fmt.readREMesh(os.path.join(scratch, "small.mesh.221108797"))
	element = next(e for e in mesh.meshBufferHeader.vertexElementList if e.typing == 4)
	data = bytes(mesh.meshBufferHeader.vertexBuffer)[element.posStartOffset:element.posStartOffset + VERTS * 16]
	rows8 = [data[i * 16 + 8:i * 16 + 16] for i in range(VERTS)]
	check("weights are written largest first", all(list(r) == sorted(r, reverse=True) for r in rows8), list(rows8[0]))

	# Template weight table
	limits = importlib.import_module(MODULE + ".modules.mesh.mmtr_weight_limits")
	detail = "_Chainsaw/MasterMaterial/Master/Character_Detail.mmtr"
	check("table: RE4 and Wilds templates", (
		limits.getMMTRWeightLimit("RE4", detail),
		limits.getMMTRWeightLimit("RE4", detail.replace(".mmtr", "_8weight.mmtr")),
		limits.getMMTRWeightLimit("MHWILDS", "MaterialShader/Variation/Base_ATOS_MultiBlend_Weight12_VFX.mmtr"),
		limits.getMMTRWeightLimit("RE4", "mod/own.mmtr")) == (4, 8, 12, None))
	check("table: RE9 @ paths, Onimusha and mod templates", (
		limits.getMMTRWeightLimit("RE9", "@MaterialShader/Master/Ch_Detail_Record_Wet_Burnt.mmtr"),
		limits.getMMTRWeightLimit("RE9", "MaterialShader/Master/Ch_Detail_Record_Wet_Burnt.mmtr"),
		len(limits._load()["ONIWOTS"]) > 100,
		any(not vanilla for _, vanilla in limits._load()["RE4"].values())) == (8, 8, True, True))
	mdf = bpy.data.collections.new("small.mdf2")
	mdf["~TYPE"] = "RE_MDF_COLLECTION"
	mdf["BatchExport_enabled"] = False
	bpy.context.scene.collection.children.link(mdf)
	material = bpy.data.objects.new("Material 00", None)
	material["~TYPE"] = "RE_MDF_MATERIAL"
	mdf.objects.link(material)
	material.re_mdf_material.materialName = "small"
	material.re_mdf_material.mmtrPath = detail
	paths = limits.getMaterialMMTRPaths(collection)
	check("the MDF with the mesh's name is used", paths == {"small": detail}, paths)

	# The weights the template reads are shown in the material object's name
	reindex = importlib.import_module(MODULE + ".modules.mdf.blender_re_mdf").reindexMaterials
	data = material.re_mdf_material
	data.gameName = "RE4"
	reindex(mdf)
	check("material object name shows the weights", material.name == "Material 00 (small) - 4wt" and data.materialName == "small", (material.name, data.materialName))
	data.mmtrPath = detail.replace(".mmtr", "_8weight.mmtr")
	check("label follows the template", material.name == "Material 00 (small) - 8wt", material.name)
	data.materialName = "renamed"
	check("label survives a material rename", material.name == "Material 00 (renamed) - 8wt", material.name)
	material.name = "Material 00 (small) - 8wt"
	reindex(mdf)
	reindex(mdf)
	check("renaming the object still renames the material, without the label", data.materialName == "small" and material.name == "Material 00 (small) - 8wt", (data.materialName, material.name))
	# Title line of the material settings panel, in both languages
	i18n = importlib.import_module(MODULE + ".modules.i18n")
	panels = importlib.import_module(MODULE + ".modules.mdf.ui_re_mdf_panels")

	class Layout:
		def __init__(self, texts):
			self.__dict__["texts"] = texts

		def __getattr__(self, name):
			def call(*args, **kwargs):
				if name == "label":
					self.texts.append(kwargs.get("text"))
				return self
			return call

	def panel_title(language):
		i18n._language = language  # not set_language(): that saves the user's choice
		texts = []
		panel = types.SimpleNamespace(layout=Layout(texts))
		panels.OBJECT_PT_MDFMaterialPanel.draw(panel, types.SimpleNamespace(active_object=material))
		return texts[0]
	language = i18n._language
	try:
		titles = panel_title("ZH"), panel_title("EN")
		check("panel title shows the weights", titles == ("RE4 材质 - 权重总限值8", "RE4 Material - 8 weights"), titles)
		data.mmtrPath = "mod/own.mmtr"
		check("panel title without a known template", panel_title("EN") == "RE4 Material")
	finally:
		i18n._language = language
	check("no label for an unknown template", material.name == "Material 00 (small)", material.name)
	data.mmtrPath = detail
	warned = []
	realWarning = mesh_io.raiseWarning
	mesh_io.raiseWarning = warned.append
	try:
		export(collection, "warn8")
		check("8WT on a 4-weight template warns and names the 8-weight one", len(warned) == 1 and "reads 4 weights" in warned[0] and "Character_Detail_8weight.mmtr reads 8" in warned[0], warned)
		warned.clear()
		export(collection, "warn12", re4SkinWeights="12WT")
		check("12WT on a vanilla template warns", len(warned) == 1 and "8-bit bone indices" in warned[0], warned)
		warned.clear()
		material.re_mdf_material.mmtrPath = "mod/own.mmtr"
		export(collection, "warnNone", re4SkinWeights="12WT")
		check("unknown templates do not warn", not warned, warned)
	finally:
		mesh_io.raiseWarning = realWarning

	# Batch export
	captured = {}
	addon = importlib.import_module(MODULE)
	realExport = addon.exportREMeshFile

	def capture(filePath, options):
		captured.clear()
		captured.update(options)
		return realExport(filePath, options)

	for c in bpy.data.collections:
		if c.get("~TYPE") == "RE_MESH_COLLECTION":
			c["BatchExport_enabled"] = c == collection
	for key in [k for k in collection.keys() if k.startswith("BatchExport_") and k != "BatchExport_enabled"]:
		del collection[key]
	collection["BatchExport_path"] = os.path.join(scratch, "batch.mesh.221108797")
	collection["BatchExport_re4SkinWeights"] = "12WT"
	addon.exportREMeshFile = capture
	try:
		result = bpy.ops.re_mesh.quick_batch_export()
		check("batch: saved layout and its weight limit", result == {"FINISHED"} and (captured["re4SkinWeights"], captured["limitTotalCount"]) == ("12WT", 12), (result, captured.get("re4SkinWeights"), captured.get("limitTotalCount")))
		collection["BatchExport_limitTotalCount"] = 5
		bpy.ops.re_mesh.quick_batch_export()
		check("batch: saved weight limit is kept", captured["limitTotalCount"] == 5, captured["limitTotalCount"])
	finally:
		addon.exportREMeshFile = realExport


scratch = tempfile.mkdtemp(prefix="re4_skin_weights_")
try:
	main(scratch)
except Exception:
	traceback.print_exc()
	results.append(False)
finally:
	shutil.rmtree(scratch, ignore_errors=True)
print(f"{sum(results)}/{len(results)} passed")
if not all(results):
	raise SystemExit(1)
