"""Synthetic Street Fighter 6 shape key checks (export, operator gate, import).

Expected layout: survey of all 183 vanilla SF6 meshes with blend shapes
(2026-12-28). Run with Blender --background --factory-startup
--python-exit-code 1 --python tests/test_sf6_blendshape_blender.py.
"""
import importlib
from pathlib import Path
import struct
import sys
import tempfile

import addon_utils
import bpy
import numpy as np

QUADS = 5
EXTENSION = ".mesh.230110883"


def build(collection_name):
	"""Five separate quads; key K<n> moves only quad n."""
	collection = bpy.data.collections.new(collection_name)
	bpy.context.scene.collection.children.link(collection)
	vertices, faces = [], []
	for quad in range(QUADS):
		x = quad * 3.0
		base = len(vertices)
		vertices += [(x, 0, 0), (x + 1, 0, 0), (x + 1, 1, 0), (x, 1, 0)]
		faces += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
	data = bpy.data.meshes.new(collection_name)
	data.from_pydata(vertices, [], faces)
	data.polygons.foreach_set("use_smooth", [True] * len(faces))
	data.update()
	uv = data.uv_layers.new(name="UVMap")
	for loop, polygon_loop in zip(uv.data, data.loops):
		co = data.vertices[polygon_loop.vertex_index].co
		loop.uv = (co.x / 20, co.y)
	material = bpy.data.materials.new("Sf6Material")
	data.materials.append(material)
	obj = bpy.data.objects.new("LOD_0_Group_0_Sub_0__Sf6Material", data)
	collection.objects.link(obj)
	obj.shape_key_add(name="Basis")
	for quad in range(QUADS):
		key = obj.shape_key_add(name=f"K{quad}", from_mix=False)
		key.data[quad * 4].co.z += .1 * (quad + 1)
	dummy = obj.shape_key_add(name="DUMMY_preview", from_mix=False)
	dummy.data[0].co.z = 5
	return collection, obj


def moved(parsed, lod=0):
	"""{key: (x of the moved vertex, dz)} of the LOD's first submesh."""
	submesh = parsed.mainMeshLODList[lod].visconGroupList[0].subMeshList[0]
	result = {}
	for key in submesh.blendShapeList:
		deltas = np.asarray(key.deltas)
		rows = np.flatnonzero(np.abs(deltas).max(axis=1) > .01)
		assert len(rows) == 1, (key.blendShapeName, rows)
		assert np.allclose(deltas[rows[0], :2], 0, atol=1e-4)
		assert np.isfinite(deltas).all(), key.blendShapeName
		result[key.blendShapeName] = (
			round(float(submesh.vertexPosList[rows[0]][0]), 3),
			round(float(deltas[rows[0], 2]), 3),
		)
	return result


def main():
	repo = Path(__file__).resolve().parents[1]
	sys.path.insert(0, str(repo.parent))
	addon_utils.enable(repo.name, default_set=True)
	mesh_io = importlib.import_module(repo.name + ".modules.mesh.blender_re_mesh")
	parse = importlib.import_module(repo.name + ".modules.mesh.re_mesh_parse")
	codec = importlib.import_module(repo.name + ".modules.mesh.file_re_mesh")
	collection, _obj = build("Sf6Shapes")
	options = dict(
		targetCollection=collection.name, selectedOnly=False, exportAllLODs=False,
		rotate90=False, useBlenderMaterialName=True, preserveBoneMatrices=False,
		exportBoundingBoxes=False, autoSolveRepeatedUVs=False, preserveSharpEdges=False,
		splitLoopVertices=True, normalizeWeights=True, exportBlendShapes=True)
	expected = {f"K{quad}": (quad * 3.0, round(.1 * (quad + 1), 3)) for quad in range(QUADS)}

	def load(path):
		mesh = codec.readREMesh(str(path))
		parsed = parse.ParsedREMesh()
		parsed.ParseREMesh(mesh, {"importBlendShapes": True})
		return mesh, parsed

	def check_layout(path):
		mesh, parsed = load(path)
		raw = path.read_bytes()
		header = mesh.blendShapeHeader
		assert header is not None and header.count == 1, header
		assert (header.zero, header.hash) == (0, 0), hex(header.hash)
		assert mesh.fileHeader.sf6UnknCount == 6
		body = header.blendShapeList[0]
		assert body.unknFlag == 1 and body.targetCount == QUADS, (body.unknFlag, body.targetCount)
		# one int per active target, then one per channel, all -1 on LOD0
		assert struct.unpack_from(f"<{QUADS}i", raw, body.blendSOffset) == (-1,) * QUADS
		assert body.blendSSOffset - body.blendSOffset == 32
		assert struct.unpack_from(f"<{QUADS}i", raw, body.blendSSOffset) == (-1,) * QUADS
		active = body.blendTargetList[:QUADS]
		assert [target.unkn0 for target in active] == list(range(QUADS))
		assert [target.blendSSIndex for target in active] == list(range(QUADS))
		assert [target.unkn2 for target in active] == [1] * QUADS
		# float16 (dx, dy, dz, 0) rows right after the vertex elements
		buffer = mesh.meshBufferHeader
		start = (buffer.vertexElementSize & 0xFFFF) | ((buffer.unkn1 & 0xFFFF) << 16)
		last = buffer.vertexElementList[-1]
		vertex_count = sum(
			group.vertexCount for group in mesh.lodHeader.lodGroupList[0].meshGroupList)
		assert start == last.posStartOffset + last.stride * vertex_count, start
		rows = np.frombuffer(bytes(buffer.vertexBuffer[start:]), "<f2").reshape(-1, 4)
		assert not rows[:, 3].any()
		assert np.allclose(sorted(rows[rows[:, 2] > .01, 2]), [.1, .2, .3, .4, .5], atol=1e-3)
		# LOD0 normal tables fill the section up to the blend header
		recalc = mesh.fileHeader.normalRecalcOffset
		assert recalc and struct.unpack_from("<Q", raw, recalc) == (1,), recalc
		indices = QUADS * 6
		size = 48 + -(-vertex_count * 4 // 16) * 16 + -(-indices * 4 // 16) * 16
		assert recalc + size == mesh.fileHeader.blendShapesOffset
		assert moved(parsed) == expected, moved(parsed)
		return mesh

	with tempfile.TemporaryDirectory(prefix="sf6-shapes-") as temporary:
		temporary = Path(temporary)
		recalc_path = temporary / ("recalc" + EXTENSION)
		assert mesh_io.exportREMeshFile(str(recalc_path), dict(options, blendShapeExportMode=1))
		mesh = check_layout(recalc_path)
		print("PASS SF6 shape keys export in the vanilla layout and reimport", flush=True)

		# No vanilla SF6 mesh has a keep-normals layout: that choice writes the
		# recalculated one.
		keep_path = temporary / ("keep" + EXTENSION)
		assert mesh_io.exportREMeshFile(str(keep_path), dict(options, blendShapeExportMode=-1))
		check_layout(keep_path)
		assert keep_path.read_bytes() == recalc_path.read_bytes()
		print("PASS SF6 Keep Normals falls back to the recalculated layout", flush=True)

		# The export operator lets SF6 through, and "No" still writes none.
		for mode, wanted in (("MODE1", True), ("KEEPNORMALS_SURFACE", True), ("NO", False)):
			path = temporary / (mode + EXTENSION)
			result = bpy.ops.re_mesh.exportfile(
				filepath=str(path), targetCollection=collection.name,
				shapeKeyExportMode=mode, rotate90=False, useBlenderMaterialName=True)
			assert "FINISHED" in result, result
			operator_mesh, operator_parsed = load(path)
			assert bool(operator_mesh.blendShapeHeader) == wanted, mode
			if wanted:
				assert moved(operator_parsed) == expected, mode
		addon = sys.modules[repo.name]
		assert addon.REME_FEATURES.get("sf6_blendshape_export") == 1
		print("PASS SF6 export operator writes shape keys unless told not to", flush=True)

		# Higher LODs list their channels in an order of their own, named
		# "<LOD0 name>_LOD<n>"; import gives them the LOD0 names.
		lods = bpy.data.collections.new("Sf6Lods")
		bpy.context.scene.collection.children.link(lods)
		_obj.name = "Source"
		for lod in range(2):
			level = bpy.data.collections.new(f"Main Mesh LOD{lod}")
			level["~TYPE"] = "RE_MESH_LOD_COLLECTION"
			level["LOD Distance"] = float(lod * 10)
			lods.children.link(level)
			copy = _obj.copy()
			copy.data = _obj.data.copy()
			copy.name = f"LOD_{lod}_Group_0_Sub_0__Sf6Material"
			level.objects.link(copy)
		lod_path = temporary / ("lods" + EXTENSION)
		assert mesh_io.exportREMeshFile(str(lod_path), dict(
			options, targetCollection=lods.name, exportAllLODs=True, blendShapeExportMode=1))
		lod_mesh, lod_parsed = load(lod_path)
		assert lod_mesh.blendShapeHeader.count == 2
		higher = lod_mesh.blendShapeHeader.blendShapeList[1]
		assert list(higher.blendSSList) == list(range(QUADS)), higher.blendSSList
		remap = lod_mesh.blendShapeNameRemapList
		assert [lod_mesh.rawNameList[index] for index in remap[QUADS:]] == [
			f"K{quad}_LOD1" for quad in range(QUADS)]
		assert moved(lod_parsed) == expected and moved(lod_parsed, 1) == expected, moved(lod_parsed, 1)
		# esf025_003_01 has a few NaN rows; they must not reach Blender.
		buffer = lod_mesh.meshBufferHeader
		start = (buffer.vertexElementSize & 0xFFFF) | ((buffer.unkn1 & 0xFFFF) << 16)
		broken = bytearray(buffer.vertexBuffer)
		still = np.flatnonzero(~np.any(
			np.frombuffer(bytes(broken[start:]), "<u2").reshape(-1, 4), axis=1))[0]
		broken[start + still * 8:start + still * 8 + 6] = b"\xff" * 6
		buffer.vertexBuffer = broken
		remap[QUADS], remap[QUADS + 1] = remap[QUADS + 1], remap[QUADS]
		lod_parsed = parse.ParsedREMesh()
		lod_parsed.ParseREMesh(lod_mesh, {"importBlendShapes": True, "importAllLOD": True})
		swapped = dict(expected, K0=expected["K1"], K1=expected["K0"])
		assert moved(lod_parsed) == expected and moved(lod_parsed, 1) == swapped, moved(lod_parsed, 1)
		print("PASS SF6 higher LOD channels take their own names", flush=True)

		# esf029_001_01: unknFlag 2 bodies hold 16-byte float32 rows.
		buffer = mesh.meshBufferHeader
		start = (buffer.vertexElementSize & 0xFFFF) | ((buffer.unkn1 & 0xFFFF) << 16)
		half = np.frombuffer(bytes(buffer.vertexBuffer[start:]), "<f2")
		buffer.vertexBuffer = (
			bytes(buffer.vertexBuffer[:start]) + half.astype("<f4").tobytes())
		mesh.blendShapeHeader.blendShapeList[0].unknFlag = 2
		parsed = parse.ParsedREMesh()
		parsed.ParseREMesh(mesh, {"importBlendShapes": True})
		assert moved(parsed) == expected, moved(parsed)
		print("PASS SF6 float32 bodies import", flush=True)
	print("ALL PASS", flush=True)


main()
