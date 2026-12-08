"""Checks for changes taken from other RE Mesh Editor forks.

- canonical face table windows: triangles are reordered so no 1536-index
  window holds more than 1024 canonical vertices
- RE9 third UV map (vertex element typing 6) imports and exports
- split-vertex export keys UVs by the float16 values it writes

Run with Blender --background --factory-startup --python-exit-code 1 --python
tests/test_fork_ports_blender.py. Uses synthetic meshes; the RE9 sample check
runs only when the sample folder exists.
"""
import importlib
import os
from pathlib import Path
import random
import struct
import sys
import tempfile

import addon_utils
import bpy
import numpy as np

RE9_SAMPLE = Path("E:/Data/MODTools/RE9/shapeKey/ch0100_10_00.mesh.250925211")


def grid(size):
	vertices = [(x / size, y / size, 0) for y in range(size + 1) for x in range(size + 1)]
	triangles = []
	for y in range(size):
		for x in range(size):
			a = y * (size + 1) + x
			b, c, d = a + 1, a + size + 1, a + size + 2
			triangles += [(a, b, d), (a, d, c)]
	return vertices, triangles


def window_lanes(triangles, canonical):
	return [
		len({canonical[i] for triangle in triangles[start:start + 512] for i in triangle})
		for start in range(0, len(triangles), 512)
	]


def check_reorder(wilds):
	_, triangles = grid(60)
	random.Random(7).shuffle(triangles)
	canonical = list(range(61 * 61))
	assert max(window_lanes(triangles, canonical)) > 1024
	buffer = bytearray(struct.pack("<%dI" % (3 * len(triangles)), *(i for t in triangles for i in t)))
	assert wilds._reorder_overflowing_canonical_faces(buffer, [(0, 3 * len(triangles), 0)], canonical, 4) == 0
	reordered = [tuple(t) for t in np.frombuffer(bytes(buffer), "<u4").reshape(-1, 3).tolist()]
	assert sorted(reordered) == sorted(triangles)
	assert max(window_lanes(reordered, canonical)) <= 1024, window_lanes(reordered, canonical)

	# 16-bit faces with an offset submesh and split vertices sharing one canonical vertex
	_, small = grid(40)
	random.Random(3).shuffle(small)
	offset = 5
	canonical16 = list(range(offset)) + [offset + i for i in range(41 * 41)]
	prefix = struct.pack("<6H", 0, 1, 2, 2, 3, 4)
	buffer16 = bytearray(prefix + struct.pack("<%dH" % (3 * len(small)), *(i for t in small for i in t)))
	assert wilds._reorder_overflowing_canonical_faces(buffer16, [(6, 6 + 3 * len(small), offset)], canonical16, 2) == 0
	assert bytes(buffer16[:12]) == prefix
	reordered16 = [tuple(t) for t in np.frombuffer(bytes(buffer16[12:]), "<u2").reshape(-1, 3).tolist()]
	assert sorted(reordered16) == sorted(small)
	assert max(window_lanes(reordered16, canonical16[offset:])) <= 1024

	# a soup with three new vertices per triangle cannot fit and keeps its order
	soup = [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(600)]
	soup_buffer = bytearray(struct.pack("<%dI" % 1800, *range(1800)))
	original = bytes(soup_buffer)
	assert wilds._reorder_overflowing_canonical_faces(soup_buffer, [(0, 1800, 0)], list(range(1800)), 4) == 1
	assert bytes(soup_buffer) == original
	print("PASS overflowing canonical windows are reordered; unfixable submeshes keep their order", flush=True)


def build_object(collection, name, vertices, triangles, uv_layers):
	data = bpy.data.meshes.new(name)
	data.from_pydata(vertices, [], triangles)
	for layer_index in range(uv_layers):
		layer = data.uv_layers.new(name="UVMap" + str(layer_index))
		for loop in data.loops:
			x, y, _ = vertices[loop.vertex_index]
			layer.data[loop.index].uv = (x * .5 + .1 * layer_index, y * .5 + .2 * layer_index)
	data.materials.append(bpy.data.materials.new(name + "Material"))
	obj = bpy.data.objects.new("LOD_0_Group_0_Sub_0__" + name + "Material", data)
	collection.objects.link(obj)
	return obj


def export_options(collection, **extra):
	options = dict(
		targetCollection=collection.name, selectedOnly=False, exportAllLODs=False,
		exportBlendShapes=False, rotate90=False, useBlenderMaterialName=True,
		preserveBoneMatrices=False, exportBoundingBoxes=False,
		autoSolveRepeatedUVs=False, preserveSharpEdges=False,
		splitLoopVertices=True, normalizeWeights=True)
	options.update(extra)
	return options


def element_typings(re_mesh):
	return [element.typing for element in re_mesh.meshBufferHeader.vertexElementList]


def check_wilds_export_reorder(mesh_io, parse, codec, temporary):
	collection = bpy.data.collections.new("ReorderExport")
	bpy.context.scene.collection.children.link(collection)
	vertices, triangles = grid(60)
	random.Random(11).shuffle(triangles)
	obj = build_object(collection, "Reorder", vertices, triangles, 1)
	obj.shape_key_add(name="Basis")
	key = obj.shape_key_add(name="Lift")
	for index in range(0, len(vertices), 7):
		key.data[index].co.z = .1
	output = Path(temporary) / "reorder.mesh.241111606"
	assert mesh_io.exportREMeshFile(str(output), export_options(
		collection, exportBlendShapes=True, blendShapeExportMode=1))
	re_mesh = codec.readREMesh(str(output))
	parsed = parse.ParsedREMesh()
	parsed.ParseREMesh(re_mesh, {"importBlendShapes": True})
	submesh = parsed.mainMeshLODList[0].visconGroupList[0].subMeshList[0]
	faces = [tuple(face) for face in np.asarray(submesh.faceList).tolist()]
	positions = np.asarray(submesh.vertexPosList)
	lanes = window_lanes(faces, list(range(len(positions))))
	assert max(lanes) <= 1024, lanes
	exported = sorted(tuple(sorted(tuple(np.round(positions[i], 4)) for i in face)) for face in faces)
	source = sorted(tuple(sorted(tuple(np.round(vertices[i], 4)) for i in face)) for face in triangles)
	assert exported == source
	assert [shape.blendShapeName for shape in submesh.blendShapeList] == ["Lift"]
	bpy.data.objects.remove(obj)
	print("PASS Wilds shape key export reorders a shuffled grid into 1024-lane windows", flush=True)


def check_re9_uv3(mesh_io, parse, codec, temporary):
	collection = bpy.data.collections.new("RE9UV3")
	bpy.context.scene.collection.children.link(collection)
	vertices = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
	triangles = [(0, 1, 2), (0, 2, 3)]
	obj = build_object(collection, "UVThree", vertices, triangles, 3)
	expected = sorted((x * .5 + .2, y * .5 + .4) for x, y, _ in vertices)

	output = Path(temporary) / "uv3.mesh.250925211"
	assert mesh_io.exportREMeshFile(str(output), export_options(collection))
	re_mesh = codec.readREMesh(str(output))
	typings = element_typings(re_mesh)
	assert typings.count(6) == 1 and typings.index(6) > typings.index(2), typings
	assert re_mesh.lodHeader.uvCount == 3
	parsed = parse.ParsedREMesh()
	parsed.ParseREMesh(re_mesh)
	submesh = parsed.mainMeshLODList[0].visconGroupList[0].subMeshList[0]
	assert np.allclose(sorted(map(tuple, np.asarray(submesh.uv3List).tolist())), expected, atol=1e-3), submesh.uv3List

	result = bpy.ops.re_mesh.importfile(
		filepath=str(output), directory=temporary, files=[{"name": output.name}],
		clearScene=False, loadMaterials=False, loadMDFData=False, loadShellFur=False)
	assert result == {"FINISHED"}, result
	imported = [
		candidate for candidate in bpy.data.objects
		if candidate.type == "MESH" and candidate is not obj and "UVThree" in candidate.name]
	assert imported, [candidate.name for candidate in bpy.data.objects]
	layers = imported[0].data.uv_layers
	assert len(layers) == 3, len(layers)
	third = sorted({(round(loop.uv[0], 3), round(loop.uv[1], 3)) for loop in layers[2].data})
	assert np.allclose(third, expected, atol=1e-3), third

	# Wilds keeps two maps: the third stays in Blender only
	wilds_output = Path(temporary) / "uv3.mesh.241111606"
	assert mesh_io.exportREMeshFile(str(wilds_output), export_options(collection))
	wilds_typings = element_typings(codec.readREMesh(str(wilds_output)))
	assert 6 not in wilds_typings, wilds_typings
	print("PASS RE9 third UV map exports as element 6 and imports as the third UV layer; Wilds writes two", flush=True)


def check_uv_split_key(mesh_io, parse, codec, temporary):
	collection = bpy.data.collections.new("UVKey")
	bpy.context.scene.collection.children.link(collection)
	vertices = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
	obj = build_object(collection, "UVKey", vertices, [(0, 1, 2), (0, 2, 3)], 1)
	layer = obj.data.uv_layers[0]
	# vertex 0 and 2 have two corners each; offsets below the float16 step
	# (about 5e-4 between .5 and 1) write the same UV
	corners = {}
	for loop in obj.data.loops:
		x, y, _ = vertices[loop.vertex_index]
		layer.data[loop.index].uv = (.5 + .25 * x, .5 + .25 * y)
		corners.setdefault(loop.vertex_index, []).append(loop.index)
	for vertex_index in (0, 2):
		second = corners[vertex_index][1]
		u, v = layer.data[second].uv
		layer.data[second].uv = (u + 3e-5, v)
	output = Path(temporary) / "uvkey.mesh.221108797"
	assert mesh_io.exportREMeshFile(str(output), export_options(collection))
	parsed = parse.ParsedREMesh()
	parsed.ParseREMesh(codec.readREMesh(str(output)))
	count = len(parsed.mainMeshLODList[0].visconGroupList[0].subMeshList[0].vertexPosList)
	assert count == 4, count

	# a step the file can store splits the corner off
	second = corners[0][1]
	u, v = layer.data[second].uv
	layer.data[second].uv = (u + .01, v)
	assert mesh_io.exportREMeshFile(str(output), export_options(collection))
	parsed = parse.ParsedREMesh()
	parsed.ParseREMesh(codec.readREMesh(str(output)))
	assert len(parsed.mainMeshLODList[0].visconGroupList[0].subMeshList[0].vertexPosList) == 5
	print("PASS corners writing the same float16 UV share a vertex, different ones split", flush=True)


def check_re9_sample(parse, codec, mesh_io, temporary):
	if not RE9_SAMPLE.exists():
		print("SKIP RE9 sample not found", flush=True)
		return
	re_mesh = codec.readREMesh(str(RE9_SAMPLE))
	if 6 not in element_typings(re_mesh):
		print("SKIP RE9 sample has no third UV map", flush=True)
		return
	parsed = parse.ParsedREMesh()
	parsed.ParseREMesh(re_mesh)
	submeshes = [s for lod in parsed.mainMeshLODList[:1] for g in lod.visconGroupList for s in g.subMeshList]
	assert all(len(s.uv3List) == len(s.vertexPosList) for s in submeshes)
	source = np.concatenate([np.asarray(s.uv3List) for s in submeshes])

	result = bpy.ops.re_mesh.importfile(
		filepath=str(RE9_SAMPLE), directory=str(RE9_SAMPLE.parent), files=[{"name": RE9_SAMPLE.name}],
		clearScene=True, loadMaterials=False, loadMDFData=False, loadShellFur=False)
	assert result == {"FINISHED"}, result
	stem = RE9_SAMPLE.name.split(".")[0]
	candidates = [c.name for c in bpy.data.collections if c.name.startswith(stem)]
	collection = bpy.data.collections[min(candidates, key=len)]
	output = Path(temporary) / RE9_SAMPLE.name
	assert mesh_io.exportREMeshFile(str(output), export_options(collection, exportAllLODs=False))
	exported = codec.readREMesh(str(output))
	assert element_typings(exported).count(6) == 1
	round_trip = parse.ParsedREMesh()
	round_trip.ParseREMesh(exported)
	out = np.concatenate([
		np.asarray(s.uv3List) for g in round_trip.mainMeshLODList[0].visconGroupList for s in g.subMeshList])
	assert np.allclose(np.unique(np.round(source, 3), axis=0), np.unique(np.round(out, 3), axis=0), atol=2e-3)
	print("PASS vanilla RE9 third UV map survives import and LOD0 export", flush=True)


def main():
	repo = Path(__file__).resolve().parents[1]
	sys.path.insert(0, str(repo.parent))
	addon_utils.enable(repo.name, default_set=True)
	mesh_io = importlib.import_module(repo.name + ".modules.mesh.blender_re_mesh")
	parse = importlib.import_module(repo.name + ".modules.mesh.re_mesh_parse")
	codec = importlib.import_module(repo.name + ".modules.mesh.file_re_mesh")
	wilds = importlib.import_module(repo.name + ".modules.mesh.mhwilds_blendshape")
	check_reorder(wilds)
	with tempfile.TemporaryDirectory(prefix="fork-ports-") as temporary:
		check_wilds_export_reorder(mesh_io, parse, codec, temporary)
		check_re9_uv3(mesh_io, parse, codec, temporary)
		check_uv_split_key(mesh_io, parse, codec, temporary)
		check_re9_sample(parse, codec, mesh_io, temporary)
	print("ALL PASSED", flush=True)


main()
