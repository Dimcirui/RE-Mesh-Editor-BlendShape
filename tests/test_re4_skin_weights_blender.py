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
import struct
import sys
import tempfile
import traceback
import types

import addon_utils
import bpy
import numpy as np

REPO = Path(__file__).resolve().parents[1]
MODULE = REPO.name
BONES = 320
VERTS = 640

results = []


def check(name, condition, detail=""):
	results.append(bool(condition))
	print(("PASS " if condition else "FAIL ") + name + ((" :: " + str(detail)) if detail else ""), flush=True)


def bitcode(constants):
	"""A minimal LLVM module whose constants block holds these integers."""
	bits = []

	def fixed(value, width):
		bits.extend((value >> i) & 1 for i in range(width))

	def vbr(value, width):
		high = 1 << (width - 1)
		while value >= high:
			fixed(value & (high - 1) | high, width)
			value >>= width - 1
		fixed(value, width)

	def align():
		bits.extend([0] * (-len(bits) % 32))

	def block(number, outerWidth, content):
		fixed(1, outerWidth)
		vbr(number, 8)
		vbr(3, 4)
		align()
		position = len(bits)
		fixed(0, 32)
		content()
		fixed(0, 3)
		align()
		length = (len(bits) - position) // 32 - 1
		bits[position:position + 32] = [(length >> i) & 1 for i in range(32)]

	def values():
		for value in constants:
			for field in (3,):
				fixed(field, 3)
			for field in (4, 1, value << 1):
				vbr(field, 6)
	fixed(0xDEC04342, 32)
	block(8, 2, lambda: block(11, 3, values))
	return bytes(sum(bit << i for i, bit in enumerate(bits[start:start + 8])) for start in range(0, len(bits), 8))


def shader(indexCount, weightCount, constants=()):
	"""A DXBC container with an input signature that reads this many INDEX and WEIGHT components."""
	elements = [(name, i, min(4, count - i * 4)) for name, count in ((0, indexCount), (1, weightCount)) for i in range((count + 3) // 4)]
	names = 8 + 32 * len(elements)
	body = struct.pack("<II", len(elements), 8)
	for name, index, used in elements:
		body += struct.pack("<8I", 0, names + name * 6, index, 0, 1, 0, 15 | ((1 << used) - 1) << 8, 0)
	body += b"INDEX\0WEIGHT\0"
	chunk = b"ISG1" + struct.pack("<I", len(body)) + body
	code = bitcode(constants)
	program = b"DXIL" + struct.pack("<I", 24 + len(code)) + bytes(8) + b"DXIL" + struct.pack("<III", 0, 16, len(code)) + code
	return b"DXBC" + bytes(16) + struct.pack("<IIIII", 1, 40 + len(chunk) + len(program), 2, 40, 40 + len(chunk)) + chunk + program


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

	for setting, weights, code in (("6WT", 6, 17), ("12WT", 12, 19)):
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
	check("12WT: extra buffer without a vertex over 6 weights", layout(path) == (19, True), layout(path))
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
	check("table: RE9 @ paths and Onimusha", (
		limits.getMMTRWeightLimit("RE9", "@MaterialShader/Master/Ch_Detail_Record_Wet_Burnt.mmtr"),
		limits.getMMTRWeightLimit("RE9", "MaterialShader/Master/Ch_Detail_Record_Wet_Burnt.mmtr"),
		len(limits._load()["ONIWOTS"]) > 100) == (8, 8, True))
	check("table: rigid templates count as 1", limits.getMMTRWeightLimit("RE4", "_Chainsaw/MasterMaterial/Master/Glass_ReflectiveTransparent_Lite.mmtr") == 1)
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
	check("the MDF with the mesh's name is used", paths == {"small": (detail, "")}, paths)

	# Templates read from disk
	reader = importlib.import_module(MODULE + ".modules.mesh.mmtr_reader")
	pairs = {(4, 4): 4, (3, 3): 3, (8, 7): 8, (6, 5): 6, (12, 11): 12, (8, 5): 6, (8, 6): 6, (16, 11): 12, (3, 0): 1, (1, 0): 0, (0, 0): 0}
	check("reader: weight count rules", all(reader.countWeights(*pair) == count for pair, count in pairs.items()))
	root = os.path.join(scratch, "mod", "natives", "STM")

	def write_template(path, *signatures):
		path = os.path.join(root, *path.split("/")) + ".221007879"
		os.makedirs(os.path.dirname(path), exist_ok=True)
		with open(path, "wb") as file:
			file.write(b"MMTR" + bytes(60) + b"".join(shader(*s) for s in signatures) + b"DXBC")

	def label(path):
		return limits.getMMTRWeightLimit("RE4", path, root)
	write_template("mod/own.mmtr", (3, 0), (12, 11), (4, 4))
	check("reader: the highest count of the file is used", label("Mod/Own.mmtr") == 12, label("Mod/Own.mmtr"))
	write_template("mod/own.mmtr", (8, 7))
	limits.forgetLookups()
	check("a rebuilt template is read again", label("mod/own.mmtr") == 8, label("mod/own.mmtr"))
	write_template(detail, (8, 5))
	check("a mod file replaces the listed template", (label(detail), limits.getMMTRWeightLimit("RE4", detail)) == (6, 4))
	write_template(detail, (4, 4))
	write_template("mod/static.mmtr", (0, 0))
	with open(os.path.join(root, "mod", "broken.mmtr.221007879"), "wb") as file:
		file.write(b"DXBC" + b"\xff" * 40)
	limits.forgetLookups()
	check("no answer for static, damaged and outside files", [label(p) for p in ("mod/static.mmtr", "mod/broken.mmtr", "../own.mmtr", "", "mod/none.mmtr")] == [None] * 5)
	package = os.path.join(scratch, "other", "natives", "STM")
	os.makedirs(package)
	check("a package next to the MDF's is searched", limits.getMMTRWeightLimit("RE4", "mod/own.mmtr", package) == 8)
	toolpanel = bpy.context.scene.re_mdf_toolpanel
	toolpanel.modDirectory = os.path.join(scratch, "mod")
	limits.forgetLookups()
	check("the mod directory is searched", limits.getMMTRWeightLimit("RE4", "mod/own.mmtr") == 8)
	toolpanel.modDirectory = ""
	limits.forgetLookups()
	write_template("mod/six.mmtr", (8, 5))
	write_template("mod/four.mmtr", (4, 4))

	def layout_warnings(path, tenBit):
		found = limits.getMaterialWeightWarnings("RE4", {"m": (path, root)}, {"m": {4: 10}}, tenBit)
		return [serious for _, serious in found]
	check("RE4 bone index layout is compared", (
		layout_warnings("mod/own.mmtr", True), layout_warnings("mod/four.mmtr", True), layout_warnings("mod/six.mmtr", True),
		layout_warnings("mod/six.mmtr", False), layout_warnings("mod/own.mmtr", False)) == ([True], [False], [], [True], []))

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
	# Mixed 8 and 10-bit bone indices
	fit = mesh_io.fitMixedBoneIndices
	eight = [0.3, 0.2, 0.15, 0.1, 0.1, 0.05, 0.05, 0.05]
	check("mixed: 6 weights with a bone above 255, 3 on 4 weight templates", (
		len(fit(eight, [300] + [1] * 7, 8)[0]), len(fit(eight[:4], [1, 2, 3, 300], 4)[0]), len(fit(eight, [1] * 8, 8)[0])) == (6, 3, 8))
	check("mixed: byte vertices never look marked", (
		fit(eight, [200] * 3 + [201] + [200] * 3 + [5], 8)[1][7], len(fit(eight, [200] * 8, 8)[0]),
		fit(eight[:4], [200, 5, 200, 201], 4)[1][3], len(fit(eight[:4], [200] * 4, 4)[0])) == (5, 7, 5, 3))
	source = np.array([[1, 2, 3, 200, 5, 6, 7, 199], [0, 1023, 255, 256, 700, 3, 0, 0], [255, 9, 0, 0, 0, 0, 0, 0]])
	used = np.array([[1] * 8, [1] * 6 + [0, 0], [1, 1] + [0] * 6])
	check("mixed: indices round trip", (fmt.UnpackMixedBoneIndices(fmt.PackMixedBoneIndices(source), used) == source).all())
	wideTemplate = "_Chainsaw/MasterMaterial/Mod/Cloth_8weight_ExtendBone.mmtr"
	write_template("mod/detected.mmtr", (8, 7, (1023, 192)))
	write_template("mod/tenbit.mmtr", (8, 7, (1023,)))
	k10 = "_Chainsaw/MasterMaterial/Custom/funnyguyz/kuro/addon14r2/K10_cloth.mmtr"
	limits.forgetLookups()

	def label2(path):
		return limits.getMMTRWeightLabel("RE4", path, root)
	check("mixed: templates known by shader, name and list", (label2("mod/detected.mmtr"), label2("mod/tenbit.mmtr"), label2(wideTemplate), label2(k10), label2(detail)) == ((8, True), (8, False), (None, True), (8, True), (4, False)))
	write_template(k10, (8, 7))
	limits.forgetLookups()
	check("mixed: an older file under a listed name does not count", label2(k10) == (8, False))
	os.remove(os.path.join(root, *k10.split("/")) + ".221007879")

	# Mod templates known without their file
	pack = "_Chainsaw/MasterMaterial/Dimcirui/"
	known = {name: limits._find("RE4", pack + name + ".mmtr") for name in ("RE4_lilToon2", "RE4_lilToon2_TransparentDepth", "RE4_lilToon2_Dissolve_ExtendBone", "RE4_Tights_ExtendBone")}
	check("mod templates: weights known without the file, not vanilla", [tuple(t) for t in known.values()] == [(8, False, False), (4, False, False), (8, False, True), (4, False, True)], known)
	write_template(pack + "RE4_lilToon2.mmtr", (4, 3))
	limits.forgetLookups()
	check("mod templates: the file decides over the list", limits._find("RE4", pack + "RE4_lilToon2.mmtr", root).weights == 4)
	os.remove(os.path.join(root, *pack.split("/"), "RE4_lilToon2.mmtr.221007879"))
	limits.forgetLookups()
	check("mixed: labelled weights are what the exporter keeps", all(limits.getMixedBoneWeights(n) == len(fit(eight[:n], [300] + [1] * (n - 1), n)[0]) for n in (4, 8)))
	savedPath, names = data.mmtrPath, []
	for name in ("RE4_lilToon2_ExtendBone", "RE4_Tights_ExtendBone", "Unknown_ExtendBone"):
		data.mmtrPath = pack + name + ".mmtr"
		names.append(material.name)
	data.mmtrPath = savedPath
	check("mixed: object name shows both weight counts", names == [f"Material 00 (small) - {label}" for label in ("8wt + 6wt 1024 Bone", "4wt + 3wt 1024 Bone", "1024 Bone")], names)

	def two_materials(name, highPath, lowPath):
		"""320 bones: material 'high' uses all of them, material 'low' only the last 60."""
		collection, rows = build(name, 6)
		second, _ = build(name + "low", 1)
		obj = next(o for o in second.all_objects if o.type == "MESH")
		arm = next(o for o in collection.all_objects if o.type == "ARMATURE")
		second.objects.unlink(obj)
		collection.objects.link(obj)
		obj.name, obj.parent = "Group_0_Sub_1__low", arm
		obj.modifiers["Armature"].object = arm
		for vertex in obj.data.vertices:
			vertex.co.y += 5
			for assignment in list(vertex.groups):
				obj.vertex_groups[assignment.group].remove([vertex.index])
			obj.vertex_groups[f"b{260 + vertex.index % 60:04d}"].add([vertex.index], 1.0, "REPLACE")
			rows[tuple(round(c, 3) for c in vertex.co)] = {f"b{260 + vertex.index % 60:04d}": 1.0}
		table = bpy.data.collections.new(name + ".mdf2")
		table["~TYPE"] = "RE_MDF_COLLECTION"
		table["BatchExport_enabled"] = False
		bpy.context.scene.collection.children.link(table)
		for material, path in ((name, highPath), ("low", lowPath)):
			holder = bpy.data.objects.new("Material 00", None)
			holder["~TYPE"] = "RE_MDF_MATERIAL"
			table.objects.link(holder)
			holder.re_mdf_material.gameName, holder.re_mdf_material.materialName, holder.re_mdf_material.mmtrPath = "RE4", material, path
		return collection, rows, table
	mixed, rows, table = two_materials("mixed", wideTemplate, detail)
	path, result = export(mixed, "mixed")
	check("mixed: chosen automatically, vanilla header", result == {"FINISHED"} and layout(path) == (18, False), result)
	skeleton = fmt.readREMesh(path).skeletonHeader
	names = [bone.boneParent for bone in skeleton.boneInfoList]
	check("mixed: skeleton keeps parents first and an ascending bone table", all(parent < i for i, parent in enumerate(names)) and skeleton.boneRemapList == sorted(skeleton.boneRemapList))
	back, found = read_back(path)
	check("mixed: weights round trip on both materials", *same_weights(rows, found))
	low = next(e for e in fmt.readREMesh(path).meshBufferHeader.vertexElementList if e.typing == 4)
	data3 = np.frombuffer(bytes(fmt.readREMesh(path).meshBufferHeader.vertexBuffer), np.uint8, VERTS * 32, low.posStartOffset).reshape(-1, 16)
	check("mixed: the vanilla material gets byte indices only", not ((data3[VERTS:, 3] & data3[VERTS:, 7]) >= 192).any() and ((data3[:VERTS, 3] & data3[:VERTS, 7]) >= 192).any())
	check("mixed: 8 Weights, 256 Bones stays limited", export(mixed, "mixed8", re4SkinWeights="8WT")[1] == {"CANCELLED"})
	high = next(o for o in table.objects if o.re_mdf_material.materialName == "mixed").re_mdf_material
	high.mmtrPath = "mod/unknown.mmtr"
	check("mixed: unknown template is refused automatically", export(mixed, "mixedU")[1] == {"CANCELLED"})
	heard = []
	original, mesh_io.raiseWarning = mesh_io.raiseWarning, heard.append
	try:
		check("mixed: unknown template exports when chosen by hand, with a warning", export(mixed, "mixedM", re4SkinWeights="MIXED")[1] == {"FINISHED"} and any("could not confirm" in w for w in heard), heard)
	finally:
		mesh_io.raiseWarning = original
	high.mmtrPath = detail
	check("mixed: vanilla template is refused even by hand", export(mixed, "mixedV", re4SkinWeights="MIXED")[1] == {"CANCELLED"})

	# Native 6 and 12 weight templates, for whole meshes
	limits.forgetLookups()
	check("layouts: file name suffixes", [limits._find("RE4", f"mod/{name}.mmtr").layout for name in ("Cloth_6wt", "Cloth_12wt", "Cloth_12wt_v2", "Cloth_6wt_ExtendBone", "Cloth_16wt", "Cloth")] == ["6WT", "12WT", "12WT", None, None, None])
	write_template("mod/packed_6wt.mmtr", (8, 7, (1023,)))
	write_template("mod/old_6wt.mmtr", (8, 7))
	check("layouts: the file decides over the name", [limits._find("RE4", f"mod/{name}_6wt.mmtr", root).weights for name in ("packed", "old")] == [6, 8])
	lowData = next(o for o in table.objects if o.re_mdf_material.materialName == "low").re_mdf_material
	for weights, code in ((6, 17), (12, 19)):
		high.mmtrPath = lowData.mmtrPath = f"mod/cloth_{weights}wt.mmtr"
		path, result = export(mixed, f"native{weights}")
		check(f"layouts: {weights}WT chosen when every material is made for it", result == {"FINISHED"} and layout(path)[0] == code, result)
		check(f"layouts: {weights}WT weights round trip", *same_weights(rows, read_back(path)[1]))
	high.mmtrPath = "mod/cloth_6wt.mmtr"
	refused = [export(mixed, "nativeMix")[1]]
	lowData.mmtrPath = detail
	refused.append(export(mixed, "nativeMix")[1])
	check("layouts: a mix is refused", refused == [{"CANCELLED"}] * 2, refused)
	different = limits.getMaterialWeightWarnings("RE4", {"m": ("mod/cloth_12wt.mmtr", "")}, {"m": {4: 1}}, "6WT")
	check("layouts: 6 weight export on a 12 weight template warns", [serious for _, serious in different] == [True], different)

	# Weights limited to what the material reads
	collection2, expected = build("limit", 7, boneCount=200)
	mdf2 = bpy.data.collections.new("limit.mdf2")
	mdf2["~TYPE"] = "RE_MDF_COLLECTION"
	mdf2["BatchExport_enabled"] = False
	bpy.context.scene.collection.children.link(mdf2)
	material2 = bpy.data.objects.new("Material 00", None)
	material2["~TYPE"] = "RE_MDF_MATERIAL"
	mdf2.objects.link(material2)
	data2 = material2.re_mdf_material
	data2.gameName, data2.materialName, data2.mmtrPath = "RE4", "limit", detail

	def exported(name, **options):
		path, result = export(collection2, name, **options)
		return read_back(path)[1] if result == {"FINISHED"} else {}

	def most(rows):
		return max(map(len, rows.values()), default=None)
	kept = {}
	for co, row in expected.items():
		top = sorted(row.items(), key=lambda item: -item[1])[:4]
		kept[co] = {bone: weight / sum(w for _, w in top) for bone, weight in top}
	check("material limit: default follows the MMTR and rescales", *same_weights(kept, exported("m1")))
	check("material limit: rescaled without Normalize Weights", *same_weights(kept, exported("m1n", normalizeWeights=False)))
	check("material limit: Blender mesh unchanged", all(len(v.groups) == 7 for o in collection2.all_objects if o.type == "MESH" for v in o.data.vertices))
	check("material limit: export option No Limit", most(exported("m2", materialWeightLimits="NONE")) == 7)
	data2.weightLimitMode = "NONE"
	check("material limit: material set to No Limit", most(exported("m3")) == 7)
	check("material limit: export option Automatic overrides the material", most(exported("m4", materialWeightLimits="AUTO")) == 4)
	data2.weightLimitMode, data2.weightLimitCount = "MANUAL", 2
	check("material limit: manual count", (most(exported("m5")), most(exported("m6", materialWeightLimits="AUTO"))) == (2, 4))
	data2.weightLimitMode, data2.mmtrPath = "AUTO", "mod/unknown.mmtr"
	check("material limit: unknown MMTR is not limited", most(exported("m7")) == 7)
	data2.mmtrPath = detail
	mesh_io.weightReductionLog = log = []
	try:
		exported("m8")
	finally:
		mesh_io.weightReductionLog = None
	check("material limit: report", log == [("limit", 4, VERTS, VERTS)] and len(mesh_io.getWeightReductionLines(log * 20)) == 14, log)
	bigger, _ = build("nine", 9, boneCount=200)
	_, result = export(bigger, "nine")
	data2.materialName = "nine"
	mdf2.name = "nine.mdf2"
	path, limited = export(bigger, "nine2")
	check("material limit: applied before the format's own limit", result == {"CANCELLED"} and limited == {"FINISHED"}, (result, limited))

	mdf[limits.NATIVES_ROOT_KEY] = root
	data.mmtrPath = "mod/own.mmtr"
	before = material.name
	write_template("mod/own.mmtr", (12, 11))
	bpy.ops.re_mdf.refresh_weight_limits()
	check("refresh button reads the file again", (before, material.name) == ("Material 00 (small) - 8wt", "Material 00 (small) - 12wt"), (before, material.name))
	del mdf[limits.NATIVES_ROOT_KEY]
	limits.forgetLookups()
	data.mmtrPath = detail.replace(".mmtr", "_8weight.mmtr")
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
		data.mmtrPath = pack + "RE4_Tights_ExtendBone.mmtr"
		titles = panel_title("ZH"), panel_title("EN")
		check("panel title shows both weight counts of mixed bone indices", titles == ("RE4 材质 - 权重总限值4 + 3（1024 骨）", "RE4 Material - 4 weights + 3 weights (1024 bones)"), titles)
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
		check("8WT on a 4-weight template warns and names the 8-weight one", len(warned) == 1 and "limited to 4 weights" in warned[0] and "Character_Detail_8weight.mmtr reads 8" in warned[0], warned)
		warned.clear()
		export(collection, "warn12", re4SkinWeights="12WT")
		check("12WT on a vanilla template warns", len(warned) == 2 and "8-bit bone indices" in warned[1], warned)
		warned.clear()
		export(collection, "warnAll", materialWeightLimits="NONE")
		check("without a limit the export still says what the template reads", len(warned) == 1 and "reads 4 weights" in warned[0], warned)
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
