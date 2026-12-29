#Author: NSA Cloud
#TODO
#Add Blendshapes
#Fix exporting SF6 Akuma with LODs, LODs use bones not used by LOD0

#Import

#-Redo vertex color based material importing

#Export

#-Submeshes aren't sorted



import bpy
import bmesh
import os
import json
from .export_resources import owned_export_resources, track_object, track_mesh, track_armature, temporary_collection, unpin_shape_keys
from .operation_progress import tracked_operation, stage as progress_stage
from .material_table import KEY as MATERIAL_TABLE_KEY, decode_table, preserve_table
from .mmtr_weight_limits import forgetLookups, getEightWeightHint, getMaterialMMTRPaths, getMaterialTemplates, getMaterialWeightLimits, getMaterialWeightWarnings
# Mesh collection property: "MHWA" when the imported Wilds mesh is from
# Monster Hunter Wilds: Ascendance (Demo)
WILDS_GAME_KEY = "~WILDS_GAME"
# Mesh collection property: "6WT" / "12WT" when the RE4 mesh does not use the
# vanilla 8-weight layout
RE4_SKIN_WEIGHTS_KEY = "~RE4_SKIN_WEIGHTS"
from . import re9_bone_axes
from math import radians,floor,sqrt
from mathutils import Vector,Matrix
from itertools import chain, repeat, islice
from .file_re_mesh import readREMesh,writeREMesh,ParsedREMeshToREMesh,Sphere,AABB,Matrix4x4,meshFileVersionToGameNameDict
from .re_mesh_parse import ParsedREMesh,VisconGroup,LODLevel,SubMesh,ParsedBone,Skeleton,BlendShape
from ..mdf.file_re_mdf import readMDF
from ..mdf.blender_re_mesh_mdf import findMDFPathFromMeshPath,importMDF
from ..mdf.blender_re_mdf import importMDFFile
from ..sfur.blender_re_sfur import importSFurFile,findSFurPathFromMeshPath
from .re_mesh_export_errors import addErrorToDict,printErrorDict,showREMeshErrorWindow,errorInfoDict
from ..gen_functions import splitNativesPath,raiseWarning
from ..blender_utils import showErrorMessageBox,showMessageBox
from ..i18n import T
from ..hashing.mmh3.pymmh3 import hashUTF8
import time
import zlib
import numpy as np																																																																												
timeFormat = "%d"
rotateNeg90Matrix = Matrix.Rotation(radians(-90.0), 4, 'X')
rotate90Matrix = Matrix.Rotation(radians(90.0), 4, 'X')
TRIANGULATE_NORMALS_ATTRIBUTE = "_reme_corner_normal"


def triangulateMesh(mesh):
    # Custom normals are stored relative to each corner's edges, so splitting
    # quads swings stylised ones (up to ~90 degrees). Carry the corner normals
    # through bmesh in a corner attribute and set them back afterwards.
    keepNormals = bpy.app.version >= (4, 1, 0) and mesh.has_custom_normals
    if keepNormals:
        normals = np.empty(len(mesh.loops) * 3, dtype=np.float32)
        mesh.corner_normals.foreach_get("vector", normals)
        attribute = mesh.attributes.new(TRIANGULATE_NORMALS_ATTRIBUTE, "FLOAT_VECTOR", "CORNER")
        attribute.data.foreach_set("vector", normals)

    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.triangulate(bm, faces = bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    if keepNormals:
        attribute = mesh.attributes[TRIANGULATE_NORMALS_ATTRIBUTE]
        normals = np.empty(len(mesh.loops) * 3, dtype=np.float32)
        attribute.data.foreach_get("vector", normals)
        mesh.attributes.remove(attribute)
        mesh.normals_split_custom_set(normals.reshape(-1, 3).tolist())

SIX_WEIGHT_GAME_NAMES = frozenset(("SF6", "MHWILDS", "PRAG", "MHS3", "ONIWOTS"))
EXTENDED_WEIGHT_GAME_NAMES = frozenset(("MHWILDS", "PRAG", "MHS3", "ONIWOTS"))

def getMeshWeightLimits(gameName, re4SkinWeights="8WT"):
	if gameName == "RE4" and re4SkinWeights == "MIXED":
		return (8, 8, 1024)
	if gameName == "RE4" and re4SkinWeights != "8WT":
		return (6, 12 if re4SkinWeights == "12WT" else 6, 1024)
	if gameName in SIX_WEIGHT_GAME_NAMES:
		baseWeights = 6
		maxWeightedBones = 1024
	else:
		baseWeights = 8
		maxWeightedBones = 256
	# DD2's 16 total slots are two separate 8-weight arrays.
	maxTotalWeights = baseWeights * 2 if gameName in EXTENDED_WEIGHT_GAME_NAMES or gameName == "DD2" else baseWeights
	return (baseWeights, maxTotalWeights, maxWeightedBones)

weightReductionLog = None#A list while a batch export runs: it collects the reports and shows one popup at the end

def getWeightReductionLines(reductions):
	"""Popup text for (material name, limit, reduced vertices, all vertices) entries."""
	SHOWN = 12
	lines = [T("Weights were limited to match the materials:")]
	for materialName, limit, reduced, total in reductions[:SHOWN]:
		lines.append(T("{material}: at most {limit} weights, {reduced} of {total} vertices reduced").format(
			material = materialName, limit = limit, reduced = reduced, total = total))
	if len(reductions) > SHOWN:
		lines.append(T("{count} more materials, see the system console").format(count = len(reductions) - SHOWN))
	return lines

def fitMixedBoneIndices(weights, indices, templateWeights=None):
	"""Fit a vertex (largest weight first) to a template that reads the RE4 mixed bone indices.

	With an index above 255 the vertex is written with 10-bit indices: 6 bones, or 3 on a
	template that reads 4 weights. Otherwise the 4th and 8th index must not both look like
	the 10-bit marker (192 and up; 4 weight templates only test the 4th)."""
	fourWeights = templateWeights == 4
	keep = len(weights)
	indices = list(indices)
	weights = list(weights)
	if any(index > 255 for index in indices[:4] if fourWeights) or not fourWeights and any(index > 255 for index in indices):
		keep = 3 if fourWeights else 6
	elif fourWeights and any(index > 255 for index in indices):
		keep = 4#The bones the template does not read are the only ones that need 10 bits
	if keep >= len(weights) or not any(index > 255 for index in indices[:keep]):
		last = 3 if fourWeights else 7
		if min(keep, len(weights)) > last and indices[last] >= 192 and (fourWeights or indices[3] >= 192):
			swap = next((i for i in range(last) if indices[i] < 192), None)
			if swap is None:
				keep = last
			else:
				for row in (indices, weights):
					row[swap], row[last] = row[last], row[swap]
	if keep < len(weights):
		scale = sum(weights) / sum(weights[:keep])
		weights = [weight * scale for weight in weights[:keep]]
		indices = indices[:keep]
	return weights, indices

def moveBonesToFront(skeleton, boneNames):
	"""Reorder the parsed skeleton: the named bones and their parents first, otherwise the same order.
	Parents stay before their children, and the bone table stays in skeleton order as in vanilla meshes."""
	bones = skeleton.boneList
	front = set()
	for index, bone in enumerate(bones):
		if bone.boneName in boneNames:
			while index != -1 and index not in front:
				front.add(index)
				index = bones[index].parentIndex
	order = sorted(range(len(bones)), key=lambda index: index not in front)
	newIndices = {old: new for new, old in enumerate(order)}
	newIndices[-1] = -1
	for bone in bones:
		for attribute in ("boneIndex", "parentIndex", "nextSiblingIndex", "nextChildIndex", "symmetryBoneIndex"):
			setattr(bone, attribute, newIndices[getattr(bone, attribute)])
	skeleton.boneList = [bones[index] for index in order]

def getRE4CollectionSkinWeights(collectionName):
	collection = bpy.data.collections.get(collectionName)
	return collection.get(RE4_SKIN_WEIGHTS_KEY, "8WT") if collection is not None else "8WT"

def limitTotalWeights(obj, limit, separateShapeKeyWeights=False, allowedGroupNames=None):
	if obj is None or obj.type != "MESH" or len(obj.vertex_groups) == 0:
		return
	limit = max(1, min(32, int(limit)))
	if allowedGroupNames is not None:
		# Export calls this on an evaluated clone. Paint/modifier mask groups
		# are not bone influences and must neither occupy weight slots nor be
		# serialized as fallback weights on the first bone.
		allowedGroupNames = frozenset(allowedGroupNames)
		groupsByIndex = {group.index: group for group in obj.vertex_groups}
		for vertex in obj.data.vertices:
			# Snapshot the group indices before removals change vertex.groups.
			for groupIndex in [assignment.group for assignment in vertex.groups]:
				group = groupsByIndex.get(groupIndex)
				if group is not None and group.name not in allowedGroupNames:
					group.remove([vertex.index])
	if separateShapeKeyWeights:
		limit = min(limit, 8)
		groupsByIndex = {group.index: group for group in obj.vertex_groups}
		for vertex in obj.data.vertices:
			primaryWeights = []
			shapeKeyWeights = []
			for assignment in vertex.groups:
				group = groupsByIndex.get(assignment.group)
				if group is not None and assignment.weight > 0:
					weights = shapeKeyWeights if group.name.startswith("SHAPEKEY_") else primaryWeights
					weights.append((group, assignment.weight))
			for bank in (primaryWeights, shapeKeyWeights):
				bank.sort(key=lambda item: item[1], reverse=True)
				for group, _ in bank[limit:]:
					group.remove([vertex.index])
		return
	viewLayer = bpy.context.view_layer
	previousActive = viewLayer.objects.active
	previousSelection = list(bpy.context.selected_objects)
	try:
		bpy.ops.object.select_all(action='DESELECT')
		obj.select_set(True)
		viewLayer.objects.active = obj
		obj.data.use_paint_mask = False
		obj.data.use_paint_mask_vertex = False
		bpy.ops.object.vertex_group_limit_total(limit=limit)
	finally:
		bpy.ops.object.select_all(action='DESELECT')
		for selectedObj in previousSelection:
			if selectedObj.name in bpy.context.view_layer.objects:
				selectedObj.select_set(True)
		if previousActive is not None and previousActive.name in bpy.context.view_layer.objects:
			viewLayer.objects.active = previousActive

def pad_infinite(iterable, padding=None):
	return chain(iterable, repeat(padding))

def pad(iterable, size, padding=None):
	return islice(pad_infinite(iterable, padding), size)
def normalize(lst):
	s = sum(lst)
	if s != 0.0:
		return list(map(lambda x: float(x)/s, lst))
	else: 
		return lst
def normalizeVec(vec):
    return Vector(vec).normalized()

BLEND_SHAPE_EXPORT_GAMES = frozenset(("MHWILDS", "RE4", "SF6", "ONIWOTS", "MHRSB", "RE9"))
# Games written by the unified Wilds blendshape exporter.
UNIFIED_BLEND_SHAPE_GAMES = frozenset(("MHWILDS", "ONIWOTS", "RE9"))
# Games whose export takes the Recalculate Normals / Keep Custom Normals modes.
BLEND_SHAPE_MODE_GAMES = UNIFIED_BLEND_SHAPE_GAMES | {"MHRSB", "RE4", "SF6"}
BLEND_SHAPE_IMPORT_GAMES = BLEND_SHAPE_EXPORT_GAMES
DUMMY_SHAPEKEY_PREFIX = "DUMMY_"


def _game_supports_blend_shapes(gameName):
	return str(gameName) in BLEND_SHAPE_EXPORT_GAMES


def _is_baked_shape_key(key):
	"""Locked keys are baked into the exported basis at their current value."""
	return (
		bool(getattr(key, "lock_shape", False))
		and key != key.id_data.reference_key
	)


# Blender caps shape key names at 63 bytes (Onimusha faces and some Wilds
# meshes ship longer channel names, and jcns bind channels by the full name's
# hash). Import keeps the full names here, keyed by the Blender key name.
SHAPE_KEY_FULL_NAMES_PROPERTY = "RE_FullShapeKeyNames"


def _export_shape_key_name(meshData, shapeKey):
	keys = meshData.shape_keys
	fullNames = keys.get(SHAPE_KEY_FULL_NAMES_PROPERTY) if keys is not None else None
	if fullNames is not None and shapeKey.name in fullNames:
		return str(fullNames[shapeKey.name])
	return shapeKey.name


# Static Normals, set per key in the Shape Keys panel (stylised faces whose
# shading is authored, not lit from the geometry). An exported key then stores
# the authored normals instead of normals turned by its deformation; a locked
# key bakes its positions into the basis but leaves the basis normals as they
# were. Keyed by the Blender key name on the Key datablock (shape keys cannot
# hold properties); renames are carried over by re_mesh_operators.
STATIC_NORMALS_PROPERTY = "RE_StaticNormals"


def hasStaticNormals(meshData, shapeKey):
	keys = meshData.shape_keys
	flagged = keys.get(STATIC_NORMALS_PROPERTY) if keys is not None else None
	return flagged is not None and shapeKey.name in flagged


def setStaticNormals(meshData, keyName, static):
	keys = meshData.shape_keys
	if keys is None:
		return False
	if keys.get(STATIC_NORMALS_PROPERTY) is None:
		if not static:
			return True
		keys[STATIC_NORMALS_PROPERTY] = {}
	flagged = keys[STATIC_NORMALS_PROPERTY]
	if static:
		flagged[keyName] = 1
	elif keyName in flagged:
		del flagged[keyName]
	return True


# Keep-normals second rows read on import, per key: the packed target normal
# of every vertex (0 where the file stores none) and a fingerprint of the
# basis and key coordinates at import. Keep Normals export writes these rows
# back for a key whose fingerprint still matches; an edited key, or a Static
# Normals key, gets computed rows. Keyed by Blender key name like
# RE_StaticNormals, and carried over renames the same way.
IMPORTED_KEY_NORMALS_PROPERTY = "RE_ImportedKeyNormals"
# The base normals at import, packed like the rows, per vertex. The imported
# rows were turned from these, so Keep Normals export drops an object's rows
# once its exported base normals have moved away from them (2026-11-03: new
# custom normals on a body's clothing, while 49 keys that do not move it still
# wrote their imported rows; any of them pulled the clothing's normals in
# game). A plain round trip moves vanilla twins by 1-4 int8 units.
IMPORTED_BASE_NORMALS_PROPERTY = "RE_ImportedBaseNormals"
IMPORTED_BASE_NORMAL_TOLERANCE = 4
IMPORTED_BASE_CHANGED_FRACTION = 0.01


def _shape_key_fingerprint(meshData, shapeKey):
	keys = meshData.shape_keys
	count = len(meshData.vertices)
	crc = 0
	for block in (keys.reference_key, shapeKey):
		coordinates = np.empty(count * 3, dtype=np.float32)
		block.data.foreach_get("co", coordinates)
		crc = zlib.crc32(coordinates.tobytes(), crc)
	# IDProperty ints are signed 32-bit.
	return crc - (1 << 32) if crc >= (1 << 31) else crc


def _packed_normal_words(normals):
	"""int8 xyz words like the Normal element (floor(n * 127)), top byte 0."""
	normals = np.asarray(normals, dtype=np.float32).reshape((-1, 3))
	words = np.zeros((len(normals), 4), dtype=np.int8)
	words[:, :3] = np.clip(np.floor(normals * 127.0), -127, 127).astype(np.int8)
	return words.reshape(-1).view("<u4")


def storeImportedKeyNormals(meshData, wordsByKeyName, baseNormals=None):
	keys = meshData.shape_keys
	count = len(meshData.vertices)
	if baseNormals is not None and len(baseNormals) == count:
		keys[IMPORTED_BASE_NORMALS_PROPERTY] = (
			_packed_normal_words(baseNormals).view(np.int32).tolist()
		)
	stored = {}
	for keyName, words in wordsByKeyName.items():
		shapeKey = keys.key_blocks.get(keyName)
		words = np.asarray(words, dtype=np.uint32)
		if shapeKey is None or len(words) != count or not words.any():
			continue
		stored[keyName] = {
			"words": words.view(np.int32).tolist(),
			"fingerprint": _shape_key_fingerprint(meshData, shapeKey),
		}
	if stored:
		keys[IMPORTED_KEY_NORMALS_PROPERTY] = stored


def importedKeyNormalWords(meshData, shapeKey):
	"""The key's imported second rows (uint32, 0 = none), or None when the key
	has none or its basis or coordinates changed since import."""
	keys = meshData.shape_keys
	stored = keys.get(IMPORTED_KEY_NORMALS_PROPERTY) if keys is not None else None
	entry = stored.get(shapeKey.name) if stored is not None else None
	if entry is None:
		return None
	words = np.asarray(entry["words"], dtype=np.int64).astype(np.uint32)
	if (
		len(words) != len(meshData.vertices)
		or int(entry["fingerprint"]) != _shape_key_fingerprint(meshData, shapeKey)
	):
		return None
	return words


def importedBaseNormalsMatch(meshData, baseNormals, sourceVertexIndexList):
	"""False when the exported base normals moved away from the imported ones
	on more than IMPORTED_BASE_CHANGED_FRACTION of the rows. Imports from
	before the base normals were recorded always match."""
	keys = meshData.shape_keys
	stored = keys.get(IMPORTED_BASE_NORMALS_PROPERTY) if keys is not None else None
	if stored is None:
		return True
	words = np.asarray(stored, dtype=np.int64).astype(np.uint32)
	if len(words) != len(meshData.vertices):
		return False
	sources = np.asarray(sourceVertexIndexList, dtype=np.int64)
	valid = (sources >= 0) & (sources < len(words))
	if not valid.any():
		return True
	current = _packed_normal_words(np.asarray(baseNormals)[valid])
	imported = words[sources[valid]]
	difference = np.abs(
		current.view(np.int8).reshape((-1, 4))[:, :3].astype(np.int16)
		- imported.view(np.int8).reshape((-1, 4))[:, :3].astype(np.int16)
	).max(axis=1)
	return (difference > IMPORTED_BASE_NORMAL_TOLERANCE).mean() <= IMPORTED_BASE_CHANGED_FRACTION


def _mute_shape_key_drivers(obj):
	"""Mute the drivers on obj's shape key values; returns the fcurves to unmute.

	Depsgraph evaluation replaces a driven key's value with the driver result, so a
	key set to 1.0 for extraction would be evaluated at the driver output instead.
	"""
	shapeKeys = obj.data.shape_keys if obj.data is not None else None
	animData = shapeKeys.animation_data if shapeKeys is not None else None
	if animData is None:
		return []
	muted = [
		fcurve for fcurve in animData.drivers
		if fcurve.data_path.startswith("key_blocks[") and not fcurve.mute
	]
	for fcurve in muted:
		fcurve.mute = True
	return muted


def _unmute_drivers(muted):
	for fcurve in muted:
		fcurve.mute = False


def _evaluated_mesh_with_key_values(obj, values):
	"""Evaluated copy of obj with every non-basis key set by values (default 0)."""
	keyBlocks = obj.data.shape_keys.key_blocks
	stored = [(key, key.value) for key in keyBlocks]
	muted = _mute_shape_key_drivers(obj)
	try:
		for key in keyBlocks[1:]:
			key.value = values.get(key.name, 0.0)
		obj.data.update()
		bpy.context.view_layer.update()
		depsgraph = bpy.context.evaluated_depsgraph_get()
		return bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph))
	finally:
		_restore_shape_key_values(stored)
		_unmute_drivers(muted)
		obj.data.update()
		bpy.context.view_layer.update()


def _geometric_corner_normals(mesh, inPlace=False):
	"""Corner normals of mesh with its custom normals reset to automatic.

	inPlace resets mesh itself instead of a copy, for a temporary mesh whose
	custom normals are no longer needed (no bpy.data add/remove).
	"""
	if inPlace:
		mesh.normals_split_custom_set([(0.0, 0.0, 0.0)] * len(mesh.loops))
		return _corner_normal_arrays(mesh)[1]
	plain = mesh.copy()
	try:
		plain.normals_split_custom_set([(0.0, 0.0, 0.0)] * len(plain.loops))
		return _corner_normal_arrays(plain)[1]
	finally:
		bpy.data.meshes.remove(plain)


def _bake_locked_key_normals(obj, bakedMesh):
	"""Normals of bakedMesh (obj evaluated with its locked keys applied).

	Blender decodes custom normals against the surrounding geometry, so a locked
	key that shears a stylised surface swings them (the blotches around eyes and
	mouth). Instead the authored normals are turned by the surface's real turn
	under the locked keys, which equals Blender's own result on meshes whose
	normals are not stylised. Static Normals keys only move the positions.
	"""
	if bpy.app.version < (4, 1, 0) or obj.data.shape_keys is None:
		return
	locked = [
		key for key in obj.data.shape_keys.key_blocks
		if _is_baked_shape_key(key) and not key.mute and key.value != 0.0
	]
	if not locked:
		return
	static = [key for key in locked if hasStaticNormals(obj.data, key)]
	if not obj.data.has_custom_normals and not static:
		return
	authoredMesh = _evaluated_mesh_with_key_values(obj, {})
	turnedMesh = _evaluated_mesh_with_key_values(
		obj, {key.name: key.value for key in locked if key not in static}
	)
	try:
		authoredCorners, authored = _corner_normal_arrays(authoredMesh)
		turnedCorners = _corner_normal_arrays(turnedMesh)[0]
		bakedCorners = np.empty(len(bakedMesh.loops), dtype=np.int32)
		bakedMesh.loops.foreach_get("vertex_index", bakedCorners)
		if not (
			np.array_equal(authoredCorners, bakedCorners)
			and np.array_equal(turnedCorners, bakedCorners)
		):
			print(f"Locked shape keys on {obj.name} change topology; keeping Blender's normals")
			return
		normals = _rotate_normals(
			authored,
			_geometric_corner_normals(authoredMesh),
			_geometric_corner_normals(turnedMesh),
		)
		bakedMesh.normals_split_custom_set(normals.tolist())
		print(
			f"Baked locked shape keys on {obj.name} with the authored normals turned by the surface"
			+ (f"; static normals: {', '.join(key.name for key in static)}" if static else "")
		)
	finally:
		bpy.data.meshes.remove(authoredMesh)
		bpy.data.meshes.remove(turnedMesh)


def _get_export_shape_keys(meshData):
	if meshData.shape_keys is None:
		return (None, [])
	keyBlocks = meshData.shape_keys.key_blocks
	if len(keyBlocks) <= 1:
		return (None, [])
	basis = keyBlocks.get("Basis") or keyBlocks[0]
	shapeKeys = [
		key for key in keyBlocks
		if key != basis
		and not str(key.name).startswith(DUMMY_SHAPEKEY_PREFIX)
		and not key.mute
		and not _is_baked_shape_key(key)
	]
	bakedKeys = [
		f"{key.name}={key.value:.3f}" + (" (muted, no effect)" if key.mute else "")
		for key in keyBlocks
		if key != basis and _is_baked_shape_key(key)
	]
	if bakedKeys:
		print(
			"Baked locked shape keys into the basis (not exported): "
			+ ", ".join(bakedKeys)
		)
	skippedDummyKeys = [
		str(key.name) for key in keyBlocks
		if key != basis
		and str(key.name).startswith(DUMMY_SHAPEKEY_PREFIX)
	]
	# Unticked (muted) keys are excluded like DUMMY_ keys.
	skippedMutedKeys = [
		str(key.name) for key in keyBlocks
		if key != basis
		and key.mute
		and not str(key.name).startswith(DUMMY_SHAPEKEY_PREFIX)
		and not _is_baked_shape_key(key)
	]
	if skippedDummyKeys:
		print(
			"Skipped DUMMY_ shape keys during blendshape export: "
			+ ", ".join(skippedDummyKeys)
		)
	if skippedMutedKeys:
		print(
			"Skipped unticked (muted) shape keys during blendshape export: "
			+ ", ".join(skippedMutedKeys)
		)
	return (basis, shapeKeys)

def _temporarily_zero_shape_key_values(obj):
	if obj.data is None or obj.data.shape_keys is None:
		return []
	stored = []
	for key in obj.data.shape_keys.key_blocks:
		stored.append((key, key.value))
		if key.name != "Basis" and not _is_baked_shape_key(key):
			key.value = 0.0
	return stored

def _restore_shape_key_values(storedValues):
	for key, value in storedValues:
		key.value = value

def _vertex_positions(mesh):
	positions = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
	mesh.vertices.foreach_get("co", positions)
	return positions.reshape((-1, 3))

def _has_non_triangles(mesh):
	sizes = np.empty(len(mesh.polygons), dtype=np.int32)
	mesh.polygons.foreach_get("loop_total", sizes)
	return bool(np.any(sizes != 3))

def _corner_normal_arrays(mesh):
	"""(vertex index, unit normal) of every corner of an evaluated mesh copy."""
	count = len(mesh.loops)
	vertices = np.empty(count, dtype=np.int32)
	mesh.loops.foreach_get("vertex_index", vertices)
	normals = np.empty(count * 3, dtype=np.float32)
	if hasattr(mesh, "corner_normals"):
		mesh.corner_normals.foreach_get("vector", normals)
	else:
		mesh.calc_normals_split()
		mesh.loops.foreach_get("normal", normals)
	normals = normals.reshape((-1, 3))
	lengths = np.linalg.norm(normals, axis=1)
	normals[lengths > 0] /= lengths[lengths > 0, None]
	return vertices, normals


def _closest_corners(cornerVertices, cornerNormals, mappedIndices, exportNormals):
	"""Per export row, the raw corner at its vertex whose normal matches best."""
	order = np.argsort(cornerVertices, kind="stable")
	sortedVertices = cornerVertices[order]
	starts = np.searchsorted(sortedVertices, mappedIndices, side="left")
	ends = np.searchsorted(sortedVertices, mappedIndices, side="right")
	result = np.full(len(mappedIndices), -1, dtype=np.int64)
	for row, (start, end) in enumerate(zip(starts, ends)):
		if mappedIndices[row] < 0 or start == end:
			continue
		candidates = order[start:end]
		result[row] = candidates[
			int(np.argmax(cornerNormals[candidates] @ exportNormals[row]))
		]
	return result


def _rotate_normals(normals, source, target):
	"""Rotate each normal by the shortest rotation taking source onto target."""
	axis = np.cross(source, target)
	cos = np.sum(source * target, axis=1)
	safe = np.where(cos > -0.9999, 1.0 + cos, 1.0)
	result = (
		normals * cos[:, None]
		+ np.cross(axis, normals)
		+ axis * (np.sum(axis * normals, axis=1) / safe)[:, None]
	)
	result = np.where((cos > -0.9999)[:, None], result, target)
	lengths = np.linalg.norm(result, axis=1)
	result[lengths > 0] /= lengths[lengths > 0, None]
	# Untouched corners keep the exact base normal (bit-identical int8 rows).
	return np.where((cos > 0.9999999)[:, None], normals, result).astype(np.float32)


SOURCE_VERTEX_ATTRIBUTE = "REME_SourceVertex"


def _tag_source_vertices(meshData):
	"""Store each vertex's own index, carried onto split copies by bmesh."""
	attribute = meshData.attributes.get(SOURCE_VERTEX_ATTRIBUTE)
	if attribute is not None:
		meshData.attributes.remove(attribute)
	attribute = meshData.attributes.new(
		name=SOURCE_VERTEX_ATTRIBUTE, type="INT", domain="POINT"
	)
	attribute.data.foreach_set(
		"value", np.arange(len(meshData.vertices), dtype=np.int32)
	)


def _read_source_vertex_attribute(meshData, sourceVertexCount):
	"""Tagged source indices of meshData, or None when missing or out of range."""
	attribute = meshData.attributes.get(SOURCE_VERTEX_ATTRIBUTE)
	if (
		attribute is None
		or attribute.domain != "POINT"
		or attribute.data_type != "INT"
		or len(attribute.data) != len(meshData.vertices)
	):
		return None
	values = np.empty(len(attribute.data), dtype=np.int32)
	attribute.data.foreach_get("value", values)
	if len(values) and (values.min() < 0 or values.max() >= sourceVertexCount):
		return None
	return values


def _build_blend_shape_entries_for_export(
	rawsubmesh,
	sourceVertexIndexList,
	transformMatrix,
	gameName,
	evaluatedBasisMesh,
	exportShapeKeys=True,
	exportNormals=None,
	surfaceTurn=False,
):
	"""Evaluate each Blender key through the same geometry path as the basis.

	With exportNormals (the rows' exported normals) each entry also gets
	`normals`: the row normal after the key is applied. The basis-to-key turn
	of the matching evaluated corner is applied to the exported normal, so
	authored normals stay authored and only the deformation is added.
	surfaceTurn takes the turn from the geometric normals instead of Blender's
	decoded custom normals, which swing where a key shears stylised normals.
	"""
	if (
		not _game_supports_blend_shapes(gameName)
		or evaluatedBasisMesh is None
		or not exportShapeKeys
	):
		return []
	basis, shapeKeys = _get_export_shape_keys(rawsubmesh.data)
	if basis is None or not shapeKeys:
		return []
	muted = _mute_shape_key_drivers(rawsubmesh)
	drivenKeys = {
		fcurve.data_path for fcurve in muted
	}
	drivenNames = [
		str(key.name) for key in shapeKeys
		if f'key_blocks["{bpy.utils.escape_identifier(key.name)}"].value' in drivenKeys
	]
	if drivenNames:
		print(
			f"Shape keys with drivers on {rawsubmesh.name} exported at full value "
			"(drivers ignored during export): " + ", ".join(drivenNames)
		)
	stored = _temporarily_zero_shape_key_values(rawsubmesh)
	result = []
	try:
		rawsubmesh.data.update()
		bpy.context.view_layer.update()
		basisCoordinates = [
			vertex.co.copy() for vertex in evaluatedBasisMesh.vertices
		]
		depsgraph = bpy.context.evaluated_depsgraph_get()
		rawBasisMesh = bpy.data.meshes.new_from_object(
			rawsubmesh.evaluated_get(depsgraph)
		)
		# Neither copy is triangulated: only vertex positions and corner
		# normals are read, and triangulating keeps every vertex (it cost
		# most of the export time on faces with hundreds of keys).
		rawBasisMesh.transform(transformMatrix)
		wantNormals = exportNormals is not None and len(exportNormals) == len(
			sourceVertexIndexList
		)
		if wantNormals:
			basisCornerVertices, basisCornerNormals = _corner_normal_arrays(
				rawBasisMesh
			)
			basisTurnNormals = (
				_geometric_corner_normals(rawBasisMesh) if surfaceTurn else basisCornerNormals
			)

		def positionKey(coordinate):
			return (
				round(float(coordinate.x), 6),
				round(float(coordinate.y), 6),
				round(float(coordinate.z), 6),
			)

		# The clone tags each vertex with its evaluated index before any
		# split; split copies inherit it. Pairing by position instead picks
		# an arbitrary one of coincident vertices (closed lips, nail seams)
		# and swaps their deltas.
		cloneSourceVertices = _read_source_vertex_attribute(
			evaluatedBasisMesh, len(rawBasisMesh.vertices)
		)
		positionToRawIndices = {}
		if cloneSourceVertices is None:
			for rawIndex, vertex in enumerate(rawBasisMesh.vertices):
				positionToRawIndices.setdefault(
					positionKey(vertex.co), []
				).append(rawIndex)
		mappedSourceIndices = []
		for sourceIndex in sourceVertexIndexList:
			if cloneSourceVertices is not None:
				sourceIndex = int(sourceIndex)
				mappedSourceIndices.append(
					int(cloneSourceVertices[sourceIndex])
					if 0 <= sourceIndex < len(cloneSourceVertices)
					else -1
				)
				continue
			sourceIndex = int(sourceIndex)
			if 0 <= sourceIndex < len(basisCoordinates):
				candidates = positionToRawIndices.get(
					positionKey(basisCoordinates[sourceIndex]), []
				)
				if sourceIndex in candidates:
					mappedSourceIndices.append(sourceIndex)
				elif candidates:
					mappedSourceIndices.append(candidates[0])
				else:
					mappedSourceIndices.append(-1)
			else:
				mappedSourceIndices.append(-1)
		if wantNormals:
			baseNormals = np.asarray(exportNormals, dtype=np.float32).reshape((-1, 3))
			rowCorners = _closest_corners(
				basisCornerVertices,
				basisCornerNormals,
				np.asarray(mappedSourceIndices, dtype=np.int64),
				baseNormals,
			)
			hasCorner = rowCorners >= 0
		# Imported second rows index the object's own vertices and assume its
		# vanilla basis: not with modifiers changing the vertex set, and not
		# with locked keys baked into the exported basis.
		useImportedNormals = (
			wantNormals
			and len(evaluatedBasisMesh.vertices) == len(rawsubmesh.data.vertices)
			and not any(
				_is_baked_shape_key(key)
				for key in rawsubmesh.data.shape_keys.key_blocks
			)
		)
		if useImportedNormals and not importedBaseNormalsMatch(
			rawsubmesh.data, baseNormals, sourceVertexIndexList
		):
			useImportedNormals = False
			print(
				f"{rawsubmesh.name}: base normals changed since import; "
				"exporting computed shape key normals instead of the imported ones"
			)
		basisPositions = _vertex_positions(rawBasisMesh)
		mappedRows = np.asarray(mappedSourceIndices, dtype=np.int64)
		mappedInBasis = (mappedRows >= 0) & (mappedRows < len(basisPositions))
		# _temporarily_zero_shape_key_values zeroed every exported key, so
		# only the previous key needs resetting.
		previousKey = None
		topologyChangedKeys = []
		for shapeKey in shapeKeys:
			if previousKey is not None:
				previousKey.value = 0.0
			shapeKey.value = 1.0
			previousKey = shapeKey
			rawsubmesh.data.update()
			bpy.context.view_layer.update()
			depsgraph = bpy.context.evaluated_depsgraph_get()
			# to_mesh, not new_from_object: adding and removing a mesh in
			# bpy.data per key made the next update rebuild the whole scene's
			# depsgraph (~0.1 s per key in a scene with thousands of objects).
			evaluatedSubmesh = rawsubmesh.evaluated_get(depsgraph)
			shapeMesh = evaluatedSubmesh.to_mesh()
			shapeNormals = None
			try:
				shapeMesh.transform(transformMatrix)
				if wantNormals and hasStaticNormals(rawsubmesh.data, shapeKey):
					# Static Normals (Shape Keys panel): the authored normals, unturned
					shapeNormals = baseNormals.copy()
				elif wantNormals:
					shapeCornerVertices, shapeCornerNormals = _corner_normal_arrays(
						shapeMesh
					)
					if np.array_equal(shapeCornerVertices, basisCornerVertices):
						if surfaceTurn:
							# In place: shapeMesh's normals are not read again
							shapeCornerNormals = _geometric_corner_normals(
								shapeMesh, inPlace=True
							)
						shapeNormals = baseNormals.copy()
						corners = rowCorners[hasCorner]
						shapeNormals[hasCorner] = _rotate_normals(
							baseNormals[hasCorner],
							basisTurnNormals[corners],
							shapeCornerNormals[corners],
						)
					else:
						topologyChangedKeys.append(
							f"{shapeKey.name} ({len(shapeCornerVertices)} corners)"
						)
				shapePositions = _vertex_positions(shapeMesh)
				valid = mappedInBasis & (mappedRows < len(shapePositions))
				deltas = np.zeros((len(mappedRows), 3), dtype=np.float32)
				validRows = mappedRows[valid]
				deltas[valid] = shapePositions[validRows] - basisPositions[validRows]
			finally:
				evaluatedSubmesh.to_mesh_clear()
			entry = BlendShape()
			entry.blendShapeName = _export_shape_key_name(rawsubmesh.data, shapeKey)
			entry.deltas = deltas
			entry.normals = shapeNormals
			if useImportedNormals and not hasStaticNormals(rawsubmesh.data, shapeKey):
				words = importedKeyNormalWords(rawsubmesh.data, shapeKey)
				if words is not None:
					entry.normalWords = np.array([
						words[int(sourceIndex)]
						if 0 <= int(sourceIndex) < len(words) else 0
						for sourceIndex in sourceVertexIndexList
					], dtype=np.uint32)
			result.append(entry)
		if topologyChangedKeys:
			# One line per object: a line per key flooded the console.
			modifiers = ", ".join(
				f"{modifier.name} ({modifier.type})"
				for modifier in rawsubmesh.modifiers if modifier.show_viewport
			) or "none"
			print(
				f"{len(topologyChangedKeys)} shape keys on {rawsubmesh.name} change "
				f"the evaluated topology (basis {len(basisCornerVertices)} corners; "
				f"modifiers: {modifiers}); exporting their base normals: "
				+ ", ".join(topologyChangedKeys)
			)
	finally:
		if "rawBasisMesh" in locals():
			bpy.data.meshes.remove(rawBasisMesh)
		_restore_shape_key_values(stored)
		_unmute_drivers(muted)
		rawsubmesh.data.update()
		bpy.context.view_layer.update()
	return result
def dist(a, b) -> float:
    return  ((a[0] - b[0])**2 + (a[1] - b[1])**2 + (a[2] - b[2])**2)**0.5
def bounding_sphere_ritter(points):
    # Initial guess, same as before
    x = points[0]    #any arbitrary point in the point cloud works
    y = max(points,key= lambda p: dist(p,x) )    #choose point y furthest away from x
    z = max(points,key= lambda p: dist(p,y) )    #choose point z furthest away from y
    center, radius = (((y[0]+z[0])/2,(y[1]+z[1])/2,(y[2]+z[2])/2), dist(y,z)/2)    #initial bounding sphere
    
    # Note this doesn't use the radius^2 optimization that Ritter uses
    for p in points:
        d = dist(p, center)
        if d < radius:
            continue
        radius = .5 * (radius + d)
        old_to_new = d - radius
        new_center_x = (center[0] * radius + old_to_new * p[0]) / d
        new_center_y = (center[1] * radius + old_to_new * p[1]) / d
        new_center_z = (center[2] * radius + old_to_new * p[2]) / d
        center = (new_center_x, new_center_y, new_center_z)
    return center, radius
    
def vertexPosToGlobal(local_coords, world_matrix):

    # Reshape coords to Nx3 matrix
    local_coords.shape = (-1, 3)

    # Add an extra 1.0s column (for matrix dot product)
    local_coords = np.c_[local_coords, np.ones(local_coords.shape[0])]

    # Then:
    # Dot product matrix with the coords transpose
    # Keep the first 3 rows (x,y,z)
    # Transpose result to Nx3
    # Flatten
    global_coords = np.dot(world_matrix, local_coords.T)[0:3].T.reshape((-1))
    return np.reshape(global_coords,(-1,3))

def joinObjects(objList):
	if bpy.app.version < (3,2,0):
		ctx = bpy.context.copy()
	
		# one of the objects to join
		ctx['active_object'] = objList[0]
		ctx['selected_editable_objects'] = objList
		bpy.ops.object.join(ctx)
	else:
		with bpy.context.temp_override(active_object=objList[0], selected_editable_objects=objList):
			   bpy.ops.object.join()
	return bpy.context.active_object
	
def applyMDFMaterialNames(parsedMesh,mdfFile):
	#Used when the mesh has no material remap list, material indices then follow the MDF material order
	maxMaterialIndex = -1
	for lod in parsedMesh.mainMeshLODList:
		for group in lod.visconGroupList:
			for subMesh in group.subMeshList:
				maxMaterialIndex = max(maxMaterialIndex,subMesh.materialIndex)
	if maxMaterialIndex < 0:
		return False
	mdfMaterialNames = [material.materialName for material in mdfFile.materialList]
	if not mdfMaterialNames:
		return False
	materialNameList = []
	for materialIndex in range(maxMaterialIndex + 1):
		if materialIndex < len(mdfMaterialNames):
			materialNameList.append(mdfMaterialNames[materialIndex])
		else:
			materialNameList.append(f"Material_{materialIndex:03d}")
	parsedMesh.materialNameList = materialNameList
	return True

def createMaterialDict(materialNameList):
	materialDict = {}
	for materialName in materialNameList:
		material = bpy.data.materials.new(materialName)
		material.use_nodes = True;
		materialDict[materialName] = material
	return materialDict

def getCollection(collectionName,parentCollection = None,makeNew = False):
	if makeNew or not bpy.data.collections.get(collectionName):
		collection = bpy.data.collections.new(collectionName)
		collectionName = collection.name
		if parentCollection != None:
			parentCollection.children.link(collection)
		else:
			bpy.context.scene.collection.children.link(collection)
	return bpy.data.collections[collectionName]

def findArmatureObjFromData(armatureData):
	armatureObj = None
	for obj in bpy.context.scene.objects:
		if obj.type == "ARMATURE" and obj.data == armatureData:
			armatureObj = obj
			break
	return armatureObj
def createEmpty(name,propertyList,parent = None,collection = None):
	obj = bpy.data.objects.new( name, None )
	obj.empty_display_size = .10
	obj.empty_display_type = 'PLAIN_AXES'
	obj.parent = parent
	for property in propertyList:
 
		obj[property[0]] = property[1]
	if collection == None:
		collection = bpy.context.scene.collection
		
	collection.objects.link(obj)
		
		
	return obj
def importSkeleton(parsedSkeleton,armatureName,collection,rotate90,targetArmatureName = None,remapRE9Axes = False):
	mergedArmature = False
	#Merging with existing armature if specified in import menu
	
	if targetArmatureName != "" and targetArmatureName in bpy.data.armatures:
		armatureObj = findArmatureObjFromData(bpy.data.armatures[targetArmatureName])
		if armatureObj != None:
			armatureData = armatureObj.data
			mergedArmature = True
		else:
			armatureData = bpy.data.armatures.new(armatureName)	
			armatureObj = bpy.data.objects.new(armatureName, armatureData)
			collection.objects.link(armatureObj)
		
	else:
		armatureData = bpy.data.armatures.new(armatureName)	
		armatureObj = bpy.data.objects.new(armatureName, armatureData)
		collection.objects.link(armatureObj)
	armatureObj.hide_viewport = False
	bpy.context.view_layer.objects.active = armatureObj
	bpy.ops.object.mode_set(mode='EDIT')
	
	boneNameIndexDict = {index: bone.boneName for index, bone in enumerate(parsedSkeleton.boneList)}
	#print(boneNameIndexDict)
	#Debug - print symmetry and sibling bone assignments
	"""
	for bone in parsedSkeleton.boneList:
		if bone.symmetryBoneIndex != -1:
			print(f"symmetry: {bone.boneName} -> {boneNameIndexDict[bone.symmetryBoneIndex]}")
		else:
			print(f"symmetry: {bone.boneName} -> None")
			
		
	for bone in parsedSkeleton.boneList:
		if bone.nextSiblingIndex != -1:
			print(f"next sibling: {bone.boneName} -> {boneNameIndexDict[bone.nextSiblingIndex]}")
		else:
			print(f"next sibling: {bone.boneName} -> None")
	
	"""
	
	if mergedArmature:
		print(f"Merging imported armature with {armatureObj.name}")
		if rotate90:
			armatureObj.data.transform(rotateNeg90Matrix)#TODO do a less ugly workaround for merging rotated armatures
	elif targetArmatureName != "":
		print("The specified armature to merge with could not be found. Importing the armature as a new object.")
	boneParentList = []#List of tuples containing armature bone and parent bone name string
	hashedNameDict = dict()
	#RE9: show bones with the other games' axes, see re9_bone_axes. Only into a fresh or already remapped armature.
	axisCorrections = None
	if remapRE9Axes:
		mergedIntoRemapped = mergedArmature and armatureData.get(re9_bone_axes.ARMATURE_AXIS_FLAG) == re9_bone_axes.ARMATURE_AXIS_FLAG_RE9
		boneNames,parentIndices,boneRotations = re9_bone_axes.parsedSkeletonRotations(parsedSkeleton)
		if mergedIntoRemapped or (not mergedArmature and re9_bone_axes.usesRE9Axes(boneNames,boneRotations)):
			axisCorrections = re9_bone_axes.computeCorrections(boneNames,parentIndices,boneRotations)
			armatureData[re9_bone_axes.ARMATURE_AXIS_FLAG] = re9_bone_axes.ARMATURE_AXIS_FLAG_RE9
	for boneIndex,bone in enumerate(parsedSkeleton.boneList):
		if bone.boneName not in armatureData.bones:
			hashedName = False
			boneName = bone.boneName
			if len(boneName.encode("utf-8")) > 63:#Thank DMC5 for abominations like this: bake12_sim_sm1103_vegetablebox_04__PMesh_sm1103_vegetablebox_sm1103_vegetablebox_s6_polySurface6180__p001
				boneName = f"#HASHED_{str(hashUTF8(boneName))}"
				raiseWarning(f"Bone name length exceeds Blender's limit of 63 bytes, hashing bone name: {bone.boneName}")
				hashedName = True
				hashedNameDict[bone.boneName] = boneName
			editBone = armatureData.edit_bones.new(boneName)
			if hashedName:
				editBone["unhashedBoneName"] = bone.boneName
			editBone.tail = editBone.head + Vector((.0, .0, .1))
			if bone.parentIndex != -1:
				boneParentName = boneNameIndexDict[bone.parentIndex]
				if boneParentName in hashedNameDict:
					boneParentName = hashedNameDict[boneParentName]
				boneParentList.append((editBone,boneParentName))#Set bone parents after all bones have been imported
				#editBone.parent = armatureData.edit_bones[boneNameIndexDict[bone.parentIndex]]
			else:
				bone.head = Vector([.0, .0, .01])
				
			if bone.boundingBox != None:
				editBone.length = sqrt((bone.boundingBox.max.x - bone.boundingBox.min.x)**2 + (bone.boundingBox.max.y - bone.boundingBox.min.y)**2 + (bone.boundingBox.max.z - bone.boundingBox.min.z)**2)*.15
			else:
				editBone.length = .05
			if editBone.length < .01:
				editBone.length = .01
			if axisCorrections is not None:
				editBone.matrix = re9_bone_axes.blenderRestMatrix(bone.worldMatrix.matrix,axisCorrections[boneIndex])
				editBone[re9_bone_axes.AXIS_CORRECTION_PROP] = re9_bone_axes.correctionToProp(axisCorrections[boneIndex])
			else:
				editBone.matrix = bone.worldMatrix.matrix
			editBone["reMeshWorldMatrix"] = bone.worldMatrix.matrix
			editBone["reMeshLocalMatrix"] = bone.localMatrix.matrix
			editBone["reMeshInverseMatrix"] = bone.inverseMatrix.matrix
			if mergedArmature:
				print(f"[MERGE] Added {bone.boneName} to {armatureObj.name}")
	#Assign bone parents
	for editBone,parentBoneName in boneParentList:
		editBone.parent = armatureData.edit_bones[parentBoneName]
		
	if mergedArmature:
		if rotate90:
			armatureObj.data.transform(rotate90Matrix)#TODO do a less ugly workaround for merging rotated armatures
	bpy.ops.object.mode_set(mode='OBJECT')
	
	if rotate90 and targetArmatureName not in bpy.data.objects:
		prevSelection = bpy.context.selected_objects
		for obj in prevSelection:
			obj.select_set(False)
		
		armatureObj.matrix_world = armatureObj.matrix_world @ rotate90Matrix
		armatureObj.select_set(True)
		#I would prefer not to use bpy.ops but the data.transform on armatures does not function correctly.
		bpy.ops.object.transform_apply(location = False,rotation = True,scale = False)
		armatureObj.select_set(False)
		
		for obj in prevSelection:
			obj.select_set(True)
	return armatureObj

IMPORT_EXTRA_WEIGHTS = True

MHWILDS_NORMAL_GROUP_ATTRIBUTE = "MHWILDS_NormalGroup"
MHWILDS_NORMAL_PIVOT_ATTRIBUTE = "MHWILDS_NormalPivot"
MHWILDS_NORMAL_PIVOT0_ATTRIBUTE = "MHWILDS_NormalPivot0"
MHWILDS_NORMAL_PIVOT255_ATTRIBUTE = "MHWILDS_NormalPivot255"

def _mhwilds_create_point_int_attribute(meshData, attributeName, values):
	values = [] if values is None else list(values)
	if len(values) != len(meshData.vertices):
		return False
	attribute = meshData.attributes.get(attributeName)
	if attribute is None:
		attribute = meshData.attributes.new(
			name=attributeName, type="INT", domain="POINT"
		)
	if attribute.domain != "POINT" or attribute.data_type != "INT":
		raise RuntimeError(
			f"{attributeName} must be a point-domain integer attribute"
		)
	attribute.data.foreach_set("value", [int(value) for value in values])
	return True

def _mhwilds_read_point_int_attribute(
	meshData, attributeName, sourceVertexIndices
):
	attribute = meshData.attributes.get(attributeName)
	if attribute is None:
		return []
	if attribute.domain != "POINT" or attribute.data_type != "INT":
		raise RuntimeError(
			f"{attributeName} must be a point-domain integer attribute"
		)
	result = []
	for sourceIndex in sourceVertexIndices:
		sourceIndex = int(sourceIndex)
		if sourceIndex < 0 or sourceIndex >= len(attribute.data):
			raise RuntimeError(
				f"{attributeName} vertex {sourceIndex} is out of range"
			)
		result.append(int(attribute.data[sourceIndex].value))
	return result

def importMesh(meshName = "newMesh",vertexList = [],faceList = [],vertexNormalList = [],vertexColor0List = [],vertexColor1List = [],UV0List = [],UV1List = [],UV2List = [],boneNameList = [],vertexGroupWeightList = [],vertexGroupBoneIndicesList = [],extraVertexGroupWeightList = [],extraVertexGroupBoneIndicesList = [],vertexGroupWeightListSecondary = [],vertexGroupBoneIndicesListSecondary = [],boneNameRemapList = [],material="Material",armature = None,collection = None,rotate90 = True,blendShapeList = [],importBlendShapes = False,normalGroupList = [],normalPivotGroupList = [],normalPivot0List = [],normalPivot255List = []):
	#print(f"\n{meshName}, Vertex Count: {len(vertexList)}, Face Count: {len(faceList)}\n")
	#print(vertexList)
	#print()
	#print()
	#print(faceList)
	"""
	for face in faceList:
		for index in face:
			if index >= len(vertexList):
				raise Exception("Invalid mesh, face index exceeded vertex count")
				
	for indices in vertexGroupBoneIndicesList:
		for index in indices:
			if index >= len(boneNameList):
				raise Exception("Invalid mesh, bone weight index is invalid")
	"""
	progress_stage("Creating mesh: " + meshName)
	meshData = bpy.data.meshes.new(meshName)
	#Import vertices and faces
	if vertexList == []:
		raise Exception("Invalid mesh, submesh has no vertices")
	if faceList == []:
		raise Exception("Invalid mesh, submesh has no faces")
	meshData.from_pydata(vertexList, [], faceList)
	_mhwilds_create_point_int_attribute(
		meshData, MHWILDS_NORMAL_GROUP_ATTRIBUTE, normalGroupList
	)
	_mhwilds_create_point_int_attribute(
		meshData, MHWILDS_NORMAL_PIVOT_ATTRIBUTE, normalPivotGroupList
	)
	_mhwilds_create_point_int_attribute(
		meshData, MHWILDS_NORMAL_PIVOT0_ATTRIBUTE, normalPivot0List
	)
	_mhwilds_create_point_int_attribute(
		meshData, MHWILDS_NORMAL_PIVOT255_ATTRIBUTE, normalPivot255List
	)
	#print(f"DEBUG:\t Loaded {len(vertexList)} verts and {len(faceList)} faces")
	#Import UV Layers
	UVLayerList = (UV0List,UV1List,UV2List)
	for layerIndex,layer in enumerate(UVLayerList):
		if layer != []:
			newUVLayer = meshData.uv_layers.new(name = "UVMap"+str(layerIndex))
			for face in meshData.polygons:
				for vertexIndex, loopIndex in zip(face.vertices, face.loop_indices):
					newUVLayer.data[loopIndex].uv = layer[vertexIndex]
			#print(f"DEBUG:\t Loaded UV {layerIndex}")
	
	
	#Import vertex color layer 0
	if vertexColor0List != []:
		vcol_layer = meshData.vertex_colors.new()
		for l,color in zip(meshData.loops, vcol_layer.data):
			color.color = vertexColor0List[l.vertex_index]
		#print(f"DEBUG:\t Loaded Vertex Color")
	
	meshObj = bpy.data.objects.new(meshName, meshData)
	
	#Import Weights
	if vertexGroupWeightList != [] and boneNameList != []:
		#Only create vertex groups for bones that get used
		if len(boneNameList) > 1:
			#print(boneNameList)
			usedBoneIndices = sorted(list({x for vertex in vertexGroupBoneIndicesList for x in vertex} | {x for vertex in extraVertexGroupBoneIndicesList for x in vertex}))#Get all used bone indices in hierarchy order
			#print(usedBoneIndices)
			for boneIndex in usedBoneIndices:
				#print(boneIndex)
				boneName = boneNameList[boneIndex]
				if len(boneName.encode("utf-8")) > 63:
					boneName = f"#HASHED_{str(hashUTF8(boneName))}"
					
				meshObj.vertex_groups.new(name = boneName)
				
			for vertexIndex, boneIndexList in enumerate(vertexGroupBoneIndicesList):
				#print(vertexIndex)
				#print(boneIndexList)
				for weightIndex, boneIndex in enumerate(boneIndexList):
					if vertexGroupWeightList[vertexIndex][weightIndex] > 0:
						boneName = boneNameList[boneIndex]
						if len(boneName.encode("utf-8")) > 63:
							boneName = f"#HASHED_{str(hashUTF8(boneName))}"
						meshObj.vertex_groups[boneName].add([vertexIndex],vertexGroupWeightList[vertexIndex][weightIndex],'ADD')
		
			if extraVertexGroupWeightList != [] and IMPORT_EXTRA_WEIGHTS:		
				#print(f"Importing extra weights on {meshName}")
				for vertexIndex, boneIndexList in enumerate(extraVertexGroupBoneIndicesList):
					#print(vertexIndex)
					#print(boneIndexList)
					for weightIndex, boneIndex in enumerate(boneIndexList):
						if extraVertexGroupWeightList[vertexIndex][weightIndex] > 0:
							boneName = boneNameList[boneIndex]
							if len(boneName.encode("utf-8")) > 63:
								boneName = f"#HASHED_{str(hashUTF8(boneName))}"
							meshObj.vertex_groups[boneName].add([vertexIndex],extraVertexGroupWeightList[vertexIndex][weightIndex],'ADD')
		else:#No bone remap table edge case
			vg = meshObj.vertex_groups.new(name=boneNameList[0])
			for i in range(len(meshObj.data.vertices)):
				vg.add([i], 1.0, 'REPLACE')
	
	#DD2 Shapekey Weights
	#Import Secondary Weights
	
	if vertexGroupWeightListSecondary != [] and boneNameList != []:
		#print("Importing secondary weights")
		#Only create vertex groups for bones that get used
		usedBoneIndices = sorted({
			boneIndex
			for boneIndexList, weightList in zip(vertexGroupBoneIndicesListSecondary, vertexGroupWeightListSecondary)
			for boneIndex, weight in zip(boneIndexList, weightList)
			if weight > 0
			})#Get bone indices that receive an actual secondary weight, in hierarchy order
		#print(boneNameList)
		if len(boneNameList) > 1:
			#print(boneNameList)
			#print(usedBoneIndices)
			for boneIndex in usedBoneIndices:
				boneName = "SHAPEKEY_" + boneNameList[boneIndex]
				if len(boneName.encode("utf-8")) > 63:
					boneName = f"#HASHED_{str(hashUTF8(boneName))}"
					
				meshObj.vertex_groups.new(name = boneName)
				#vg.lock_weight = True
				
			for vertexIndex, boneIndexList in enumerate(vertexGroupBoneIndicesListSecondary):
				#print(vertexIndex)
				#print(boneIndexList)
				for weightIndex, boneIndex in enumerate(boneIndexList):
					if vertexGroupWeightListSecondary[vertexIndex][weightIndex] > 0:
						boneName = "SHAPEKEY_"+boneNameList[boneIndex]
						if len(boneName.encode("utf-8")) > 63:
							boneName = f"#HASHED_{str(hashUTF8(boneName))}"
						meshObj.vertex_groups[boneName].add([vertexIndex],vertexGroupWeightListSecondary[vertexIndex][weightIndex],'ADD')
		else:#No bone remap table edge case
			vg = meshObj.vertex_groups.new(name="SHAPEKEY_"+boneNameList[0])
			for i in range(len(meshObj.data.vertices)):
				vg.add([i], 1.0, 'REPLACE')
	
	if armature != None:
		meshObj.parent = armature
		mod = meshObj.modifiers.new(name = 'Armature', type = 'ARMATURE')
		mod.object = armature
		#meshObj.matrix_parent_inverse = armature.matrix_world.inverted()
	if rotate90:
		meshObj.data.transform(rotate90Matrix)

	# This import has been moved after the rotation
	if vertexNormalList != []:
		meshObj.data.update(calc_edges=True)
		meshObj.data.polygons.foreach_set("use_smooth", [True] * len(meshObj.data.polygons))
		meshObj.data.validate()

		transformedNormals = []

		for n in vertexNormalList:
			normal = Vector(n)

			if rotate90:
				normal = rotate90Matrix.to_3x3() @ normal

			if normal.length != 0:
				normal.normalize()

			transformedNormals.append(normal)

		meshObj.data.normals_split_custom_set_from_vertices(transformedNormals)

		if bpy.app.version < (4,0,0):
			meshObj.data.use_auto_smooth = True
			meshObj.data.calc_normals_split()

		meshObj.data.update()
	if material != None:
		meshObj.data.materials.append(material)
	if collection != None:
		collection.objects.link(meshObj)
	else:
		bpy.context.scene.collection.objects.link(meshObj)
	
	#Import Blend Shapes
	if importBlendShapes and blendShapeList != []:
		skB = meshObj.shape_key_add(name = "Basis")
		skB.interpolation = 'KEY_LINEAR'
		skB.value = 0.0
		
		fullNames = {}
		importedNormals = {}
		for blendShapeEntry in blendShapeList:
			name = blendShapeEntry.blendShapeName
			deltas = [Vector(val) for val in blendShapeEntry.deltas]
			sk = meshObj.shape_key_add(name = name)
			if sk.name != name:
				fullNames[sk.name] = name
			sk.interpolation = 'KEY_LINEAR'
			sk.value = 0.0
			sk.slider_min = 0.0
			sk.slider_max = 1.0
			for i in range(len(meshObj.data.vertices)):
				delta = (
					deltas[i]
					if i < len(deltas)
					else Vector((0.0, 0.0, 0.0))
				)
				if rotate90:
					delta = rotate90Matrix.to_3x3() @ delta
				sk.data[i].co = meshObj.data.vertices[i].co + delta
			words = getattr(blendShapeEntry, "normalWords", None)
			if words is not None:
				importedNormals[sk.name] = words
		if fullNames:
			meshObj.data.shape_keys[SHAPE_KEY_FULL_NAMES_PROPERTY] = fullNames
		if importedNormals:
			# File-space normals, as Keep Normals export compares them.
			storeImportedKeyNormals(
				meshObj.data, importedNormals,
				vertexNormalList if len(vertexNormalList) else None,
			)
	
	return meshObj

def importLODGroup(parsedMesh,meshType,meshCollection,materialDict,armatureObj,hiddenCollectionSet,meshOffsetDict,importAllLODs = False,createCollections = True,importShadowMeshes = False,rotate90 = True,mergeGroups = False,importBoundingBoxes = False,gameName = "",importBlendShapes = False):
	
	if meshType == "Main Mesh":
		shortName = "Main"
		targetLODList = parsedMesh.mainMeshLODList
	elif meshType == "Shadow Mesh":
		shortName = "Shadow"
		targetLODList = parsedMesh.shadowMeshLODList
	elif meshType == "Occlusion Mesh":
		shortName = "Occlusion"
	firstLOD = True
	
	if parsedMesh.skeleton != None:
		if parsedMesh.skeleton.weightedBones != []:
			#print(parsedMesh.skeleton.weightedBones)
			boneNameList = parsedMesh.skeleton.weightedBones
		elif len(parsedMesh.skeleton.boneList) != 0:#No bone remap table
			boneNameList = [parsedMesh.skeleton.boneList[0].boneName]
	else:
		boneNameList = []
	
	
	if not importAllLODs and targetLODList != []:
		targetLODList = [targetLODList[0]]
	
	if parsedMesh.isMPLY:
		MPLYRoot = createEmpty(f"Meshlet Root" +  f" - {meshCollection.name}" if meshCollection != None else "", [("~TYPE","RE_MESH_MPLY_ROOT")],collection = meshCollection)
	for lodIndex,lod in enumerate(targetLODList):
		shadowLODString = ""
		if importShadowMeshes:
			if lod in parsedMesh.shadowMeshLinkedLODList:
				shadowLODString = f" + Shadow LOD{parsedMesh.shadowMeshLinkedLODList.index(lod)}"
		if createCollections and importAllLODs:
			lodCollection = getCollection(f"{meshType} LOD{str(lodIndex)}{shadowLODString} - {meshCollection.name}",meshCollection,makeNew = True)
			lodCollection["LOD Distance"] = lod.lodDistance
			if gameName == "MHWILDS":
				profileValues = getattr(
					parsedMesh,
					"mhwildsCanonicalTableProfile",
					None,
				)
				profile = (
					[] if profileValues is None else list(profileValues)
				)
				lodCollection["MHWILDS Use Canonical Tables"] = (
					bool(profile[lodIndex])
					if lodIndex < len(profile)
					else True
				)
		else:
			lodCollection = meshCollection
		if not firstLOD and createCollections:
			#lodCollection.hide_viewport = True
			hiddenCollectionSet.add(lodCollection.name)
		for visconGroup in lod.visconGroupList:
			#print(f"DEBUG: Group {visconGroup.visconGroupNum}")
			objMergeList = []
			for subMesh in visconGroup.subMeshList:
				if subMesh.isReusedMesh:	
					lodCollection.objects.link(meshOffsetDict[subMesh.meshVertexOffset])
				else:
					materialName = parsedMesh.materialNameList[subMesh.materialIndex]
					#print(subMesh.vertexPosList)
					#print(f"DEBUG:\t Sub {subMesh.subMeshIndex}")
					if importAllLODs:
						LODNum = f"LOD_{str(lodIndex)}_"
					else:
						LODNum = ""
					meshObj = importMesh(
						#meshName=f"LOD_{str(lodIndex)}_{shortName}_Group_{str(visconGroup.visconGroupNum)}_Sub_{str(subMesh.subMeshIndex)}__{materialName}",
						
						
						
						meshName=f"{LODNum}Group_{str(visconGroup.visconGroupNum)}_Sub_{str(subMesh.subMeshIndex)}__{materialName}",
						vertexList=subMesh.vertexPosList,
						faceList=subMesh.faceList,
						vertexNormalList=subMesh.normalList,
						
						vertexColor0List=subMesh.colorList,
						UV0List=subMesh.uvList,
						UV1List=subMesh.uv2List,
						UV2List=getattr(subMesh, "uv3List", []),
						boneNameList=boneNameList,
						vertexGroupWeightList=subMesh.weightList,
						vertexGroupBoneIndicesList=subMesh.weightIndicesList,
						#MH Wilds extra weights
						extraVertexGroupWeightList=subMesh.extraWeightList,
						extraVertexGroupBoneIndicesList=subMesh.extraWeightIndicesList,
						#DD2 shape key weights
						vertexGroupWeightListSecondary=subMesh.secondaryWeightList,
						vertexGroupBoneIndicesListSecondary=subMesh.secondaryWeightIndicesList,
						material = materialDict[materialName],
						armature=armatureObj,
						collection=lodCollection,
						rotate90 = rotate90,
						blendShapeList = subMesh.blendShapeList,
						importBlendShapes = importBlendShapes,
						normalGroupList = subMesh.normalGroupList,
						normalPivotGroupList = subMesh.normalPivotGroupList,
						normalPivot0List = subMesh.normalPivot0List,
						normalPivot255List = subMesh.normalPivot255List,
						)
					if parsedMesh.isMPLY:
						meshObj.parent = MPLYRoot
						
						if rotate90:
							meshObj.location = (subMesh.relPos[0],subMesh.relPos[2],subMesh.relPos[1])
						else:
							meshObj.location = subMesh.relPos
							
						if importBoundingBoxes:
							importBoundingBox(subMesh.boundingBox, f"BBOX: {LODNum}Group_{str(visconGroup.visconGroupNum)}_Sub_{str(subMesh.subMeshIndex)}__{materialName}", meshCollection,rotate90 = rotate90)
					#print(f"DEBUG:\t Finished Importing Sub {subMesh.subMeshIndex}")
					if mergeGroups:
						objMergeList.append(meshObj)
					meshOffsetDict[subMesh.meshVertexOffset] = meshObj
					
			if mergeGroups and len(objMergeList) > 1:
				joinObjects(objMergeList)
			#print(f"DEBUG: End Group {visconGroup.visconGroupNum}")
		firstLOD = False
		

def importBoundingBox(bbox,bboxName,meshCollection,armatureObj = None,boneParent = None,rotate90 = True):
	bboxVertList = [
	(bbox.min.x,bbox.min.y,bbox.min.z),
	(bbox.max.x,bbox.max.y,bbox.max.z),
	
	]
	bboxData = bpy.data.meshes.new(bboxName)
	bboxData.from_pydata(bboxVertList, [], [])
	bboxData.update()
	
	bboxObj = bpy.data.objects.new(bboxName, bboxData)
	meshCollection.objects.link(bboxObj)
	
	if armatureObj != None and boneParent != None:
		if len(boneParent.encode("utf-8")) > 63:
			boneName = f"#HASHED_{str(hashUTF8(boneParent))}"
		else:
			boneName = boneParent
		constraint = bboxObj.constraints.new(type = "CHILD_OF")
		constraint.target = armatureObj
		constraint.subtarget = boneName
		constraint.name = "BoneName"
		constraint.inverse_matrix =  Matrix()
		bboxObj["~TYPE"] = "RE_MESH_BONE_BOUNDING_BOX"
	else:
		bboxObj["~TYPE"] = "RE_MESH_BOUNDING_BOX"
		if rotate90:
			bboxObj.matrix_world = bboxObj.matrix_world @ rotate90Matrix
	
	
	bboxObj["MeshExportExclude"] = 1
	
	bboxObj.show_bounds = True
	return bboxObj
def importBoundingSphere(sphere,sphereName,meshCollection,rotate90 = True):
	# Create an empty mesh and the object.
	sphereData = bpy.data.meshes.new(sphereName)
	sphereObj = bpy.data.objects.new(sphereName, sphereData)
	sphereObj.location = (sphere.x,sphere.y,sphere.z)
	sphereObj.display_type = "BOUNDS"
	sphereObj.display_bounds_type ="SPHERE"
	sphereObj["~TYPE"] = "RE_MESH_BOUNDING_SPHERE"
	sphereObj["MeshExportExclude"] = 1
	#sphereData.update()
	
	# Add the object into the scene.
	meshCollection.objects.link(sphereObj)
	

	
	
	# Construct the bmesh sphere and assign it to the blender mesh.
	bm = bmesh.new()
	bmesh.ops.create_uvsphere(bm, u_segments=8, v_segments=8, radius=sphere.r)
	bm.to_mesh(sphereData)
	bm.free()
	bpy.context.view_layer.update()
	if rotate90:
		sphereObj.matrix_world = rotate90Matrix @ sphereObj.matrix_world
	return sphereObj
def importBoundingBoxes(meshBoundingBox,meshBoundingSphere,meshCollection,armatureObj,parsedSkeleton = None,rotate90 = True):
		meshBBox = importBoundingBox(meshBoundingBox,"Mesh Bounding Box",meshCollection,rotate90 = rotate90)
		meshSphere = importBoundingSphere(meshBoundingSphere,"Mesh Bounding Sphere",meshCollection,rotate90 = rotate90)
		if parsedSkeleton != None:
			for bone in parsedSkeleton.boneList:
				if bone.boundingBox != None:
					importBoundingBox(bone.boundingBox,f"Bone Bounding Box ({bone.boneName})",meshCollection,armatureObj,bone.boneName,rotate90)

meshGameNameConflictDict = set(["RERT"])#Games that use the same mesh version
def resolveMeshGameNameConflict(gameName,filePath):
	rootPath = os.path.split(filePath)[0]
	realGameName = None
	if gameName == "RERT":
		if "RE2" in rootPath:
			realGameName = "RE2RT"
		elif "RE3" in rootPath or "escape" in rootPath.lower():
			realGameName = "RE3RT"
		else:
			realGameName = "RE2RT"
	if realGameName == None:
		realGameName = gameName
	return gameName

#---RE MESH IO FUNCTIONS---#

@tracked_operation("Import")
def importREMeshFile(filePath,options):
	progress_stage("Reading and validating mesh data", 5)
	meshImportStartTime = time.time()
	fileName = os.path.split(filePath)[1].split(".mesh")[0]
	try:
		meshVersion = int(os.path.splitext(filePath)[1].replace(".",""))
	except:
		print("Unable to parse mesh version number in file path.")
		meshVersion = None
	if meshVersion in meshFileVersionToGameNameDict:
		gameName = meshFileVersionToGameNameDict[meshVersion]
		if gameName in meshGameNameConflictDict:
			gameName = resolveMeshGameNameConflict(gameName, filePath)
	else:
		gameName = None
	#print(f"Game Name:{gameName}")	
	warningList = []
	errorList = []
	
	print("\033[96m__________________________________\nRE Mesh import started.\033[0m")
	if options["importAllLODs"]:
		lodTarget = None
	else:
		lodTarget = 0
	reMesh = readREMesh(filePath,lodTarget)
	meshFileName = os.path.splitext(os.path.split(filePath)[1])[0]
	gameName = meshFileVersionToGameNameDict.get(reMesh.meshVersion, "")
	importBlendShapes = (
		str(gameName) in BLEND_SHAPE_IMPORT_GAMES
		and bool(options.get("importBlendShapes", True))
	)
	meshParseStartTime = time.time()
	parsedMesh = ParsedREMesh()
	parsedMesh.ParseREMesh(
		reMesh,
		{"importBlendShapes": importBlendShapes},
	)
	print("Parsed mesh.")
	meshParseEndTime = time.time()
	meshParseTime =  meshParseEndTime - meshParseStartTime
	print(f"Mesh parsing took {timeFormat%(meshParseTime * 1000)} ms.")
	mdfPath = None
	mdfFile = None
	if options["loadMaterials"] or options["loadMDFData"]:
		if options["mdfPath"] != "":
			mdfPath = options["mdfPath"]
		else:
			mdfPath = findMDFPathFromMeshPath(filePath,gameName)
			#print(mdfPath)
		if mdfPath != None and not reMesh.materialNameRemapList and not parsedMesh.isMPLY:
			try:
				mdfFile = readMDF(mdfPath,preferredLayout = gameName)#Layout names match game names, used when mdf2.51 parses as both RE9 and ONIWOTS
			except Exception as err:
				warningList.append("Could not read MDF material names from " + mdfPath + ": " + str(err))
			if mdfFile != None and applyMDFMaterialNames(parsedMesh,mdfFile):
				print("Mesh has no material remap list, using MDF material order.")
	progress_stage("Creating armature and mesh objects", 25)
	#Clear the scene only after the mesh file has been read and parsed so a failed read doesn't leave an emptied scene
	if options["clearScene"]:
		for collection in bpy.data.collections:
			for obj in collection.objects:
				collection.objects.unlink(obj)
			bpy.data.collections.remove(collection)
		for bpy_data_iter in (bpy.data.objects,bpy.data.meshes,bpy.data.lights,bpy.data.cameras):
			for id_data in bpy_data_iter:
				bpy_data_iter.remove(id_data)
		for material in bpy.data.materials:
			bpy.data.materials.remove(material)
		for amt in bpy.data.armatures:
			bpy.data.armatures.remove(amt)
		for obj in bpy.data.objects:
			bpy.data.objects.remove(obj)
			obj.user_clear()
		for nodeGroup in bpy.data.node_groups:
			bpy.data.node_groups.remove(nodeGroup)
		for img in bpy.data.images:
		    if not img.users:
		        bpy.data.images.remove(img)
	armatureObj = None
	parentCollection = None#Collection for grouping mesh and mdf
	if options["createCollections"]:
		#print("DEBUG: Making collections")
		if options["loadMDFData"]:
			parentCollection = getCollection(meshFileName.split(".mesh")[0],makeNew = True)
		meshCollection = getCollection(meshFileName,parentCollection,makeNew = True)
		meshCollection.color_tag = "COLOR_01"
		meshCollection["~TYPE"] = "RE_MESH_COLLECTION"
		meshCollection["LODGroupNameHash"] = str(reMesh.fileHeader.lodGroupNameHash)
		# Wilds and Ascendance (Demo) share the file version; export picks the
		# header layout of the game the mesh came from.
		if getattr(reMesh.fileHeader, "wilds_extendedHeader", None) is not None:
			meshCollection[WILDS_GAME_KEY] = "MHWA"
		elif WILDS_GAME_KEY in meshCollection:
			del meshCollection[WILDS_GAME_KEY]
		if parsedMesh.re4SkinWeights != "8WT":
			meshCollection[RE4_SKIN_WEIGHTS_KEY] = parsedMesh.re4SkinWeights
		elif RE4_SKIN_WEIGHTS_KEY in meshCollection:
			del meshCollection[RE4_SKIN_WEIGHTS_KEY]
		# Original slot order for the opt-in Preserve Original Material Table export option
		meshCollection[MATERIAL_TABLE_KEY] = json.dumps(parsedMesh.materialNameList, ensure_ascii=False)
		try:
				split = splitNativesPath(filePath)
				if split != None:
					assetPath = os.path.splitext(split[1])[0].replace(os.sep,"/")
					meshCollection["~ASSETPATH"] = assetPath#Used to determine where to export automatically
		except:
			print("Failed to set asset path from file path, file is likely not in a natives folder.")
		bpy.context.scene.re_mdf_toolpanel.meshCollection = meshCollection
	else:
		meshCollection = bpy.context.scene.collection
	hiddenCollectionSet = set()
	#print("DEBUG: Finished colllections")
	if parsedMesh.skeleton != None:
		
		remapRE9Axes = gameName == "RE9" and options.get("re9BoneAxes",True)
		armatureObj = importSkeleton(parsedMesh.skeleton,meshFileName.split(".mesh")[0]+" Armature",meshCollection,options["rotate90"],options["mergeArmature"],remapRE9Axes)
	#Create dictionary of material names mapping to material data to avoid assigning the wrong material in case of name duplication
	materialDict = createMaterialDict(parsedMesh.materialNameList)
	meshOffsetDict = dict()
	
	if not options["importArmatureOnly"]:
		#print("DEBUG: Importing main mesh")
		importLODGroup(
			parsedMesh,
			"Main Mesh",
			meshCollection,
			materialDict,
			armatureObj,
			hiddenCollectionSet,
			meshOffsetDict,
			options["importAllLODs"],
			options["createCollections"],
			options["importShadowMeshes"],
			options["rotate90"],
			options["mergeGroups"],
			options["importBoundingBoxes"],
			gameName,
			importBlendShapes,
		)
		#print("DEBUG: Finished importing main mesh")
	"""
	if options["importShadowMeshes"] and parsedMesh.shadowMeshLODList != []:
		importLODGroup(parsedMesh,"Shadow Mesh",meshCollection,materialDict,armatureObj,hiddenCollectionSet,meshOffsetDict)
	"""
	#Hide other lods in viewport
	#print(hiddenCollectionSet)
	
	collections = bpy.context.view_layer.layer_collection.children
	for collection in collections:
		if collection.name == meshCollection.name:	
			for childCollection in collection.children:
				if childCollection.name in hiddenCollectionSet:
					childCollection.hide_viewport = True
			break
	
	
	
	meshOffsetDict.clear()
	progress_stage("Loading materials and optional resources", 90)
	if options["loadMaterials"] or options["loadMDFData"]:
		#print(filePath.split(".mesh")[1])
		try:
			if mdfPath != None:
				split = splitNativesPath(mdfPath)
				if split != None:
					chunkPath = split[0]
				else:
					chunkPath = ""
				mdfImportStartTime = time.time()
				if options["loadMDFData"]:#MDF gets read twice when importing mdf data, could fix it but reading is fast enough that it's not really noticable.
					print("Loading MDF Data...")
					try:
						importMDFFile(mdfPath,parentCollection = parentCollection)
					except Exception as err:
						raiseWarning("Could not import MDF data from " + mdfPath +":" + str(err))
						warningList.append("Could not import MDF data from " + mdfPath +":" + str(err))
				if options["loadMaterials"] and not options["importArmatureOnly"]:
					if options["loadMDFData"]:
						print("Loading Mesh Materials From MDF...")
					if mdfFile == None:
						mdfFile = readMDF(mdfPath,preferredLayout = gameName)#Layout names match game names, used when mdf2.51 parses as both RE9 and ONIWOTS
					importMDF(mdfFile,materialDict,options["loadUnusedTextures"],options["loadUnusedProps"],options["useBackfaceCulling"],options["reloadCachedTextures"],chunkPath = chunkPath,gameName = gameName,arrangeNodes = True)
					
					mdfImportEndTime = time.time()
					mdfImportTime =  mdfImportEndTime - mdfImportStartTime
					print(f"Material importing took {timeFormat%(mdfImportTime * 1000)} ms.")
			else:
				warningList.append("MDF file not found.")
		except Exception as err:
			#print(str(err))
			warningList.append("Could not import mesh materials from " + mdfPath +":" + str(err))
	
	if options["loadShellFur"]:
		sFurPath = findSFurPathFromMeshPath(filePath,gameName)
		if sFurPath != None:
			print("Loading SFur Data...")
			try:
				importSFurFile(sFurPath,parentCollection = parentCollection)
			except Exception as err:
				raiseWarning("Could not import SFur data from " + sFurPath +":" + str(err))
				warningList.append("Could not import SFur data from " + sFurPath +":" + str(err))
		
	if options["createCollections"]:
		bpy.context.scene["REMeshLastImportedCollection"] = meshCollection.name
	bpy.context.scene["REMeshLastImportedMeshVersion"] = meshVersion	
	if options["importBoundingBoxes"]:
		if options["createCollections"]:
			boundingBoxCollection = getCollection(f"{meshFileName} Bounding Boxes",meshCollection,makeNew = True)
			boundingBoxCollection["~TYPE"] = "RE_MESH_BOUNDING_BOX_COLLECTION"
		else:
			boundingBoxCollection = meshCollection
		if not parsedMesh.isMPLY:
			importBoundingBoxes(parsedMesh.boundingBox,parsedMesh.boundingSphere,boundingBoxCollection,armatureObj,parsedMesh.skeleton,options["rotate90"])
		else:
			importBoundingBox(parsedMesh.boundingBox,f"Mesh Bounding Box",boundingBoxCollection,rotate90 = options["rotate90"])
	meshImportEndTime = time.time()
	meshImportTime =  meshImportEndTime - meshImportStartTime
	print(f"Mesh imported in {timeFormat%(meshImportTime * 1000)} ms.")
	print("\033[92m__________________________________\nRE Mesh import finished.\033[0m")
	return (warningList,errorList)

def checkObjForUVDoubling(obj, uvLimit=None):
	#Checks every exported UV map (the first uvLimit maps), not only UV0
	for layer in list(obj.data.uv_layers)[:uvLimit]:
		UVPoints = dict()
		for loop in obj.data.loops:
			uv = tuple(layer.data[loop.index].uv)
			if loop.vertex_index in UVPoints and UVPoints[loop.vertex_index] != uv:
				return True
			UVPoints[loop.vertex_index] = uv
	return False

#RE Toolbox Solve Repeated UVs

def cloneMesh(mesh):
    new_obj = track_object(mesh.copy())
    new_obj.data = track_mesh(mesh.data.copy())
    bpy.context.scene.collection.objects.link(new_obj)
    return new_obj

def bad_iter(blenderCrap):
	#This might look stupid but it's actually necessary, blender will throw errors if you loop directly over the uv layers
    i = 0
    while (True):
        try:
            yield(blenderCrap[i])
            i+=1
        except:
            return
def selectRepeated(bm, uvLimit=None):
    bm.verts.index_update()
    bm.verts.ensure_lookup_table()
    targetVert = set()
    for layer_index, uv_layer in enumerate(bad_iter(bm.loops.layers.uv)):
        if uvLimit is not None and layer_index >= uvLimit:
            break#Omitted reference UV maps must not split exported vertices
        uvMap = {}
        for face in bm.faces:
            for loop in face.loops:
                uvPoint = tuple(loop[uv_layer].uv)
                if loop.vert.index in uvMap and uvMap[loop.vert.index] != uvPoint:
                    targetVert.add(bm.verts[loop.vert.index])
                else:
                    uvMap[loop.vert.index] = uvPoint
    return targetVert

def solveRepeatedVertex(op,mesh,uvLimit=None):
    bpy.ops.mesh.select_all(action='DESELECT')
    bm = bmesh.from_edit_mesh(mesh.data)
    oldmode = bm.select_mode
    bm.select_mode = {'VERT'}    
    targets = selectRepeated(bm, uvLimit)
    for target in targets:
        bmesh.utils.vert_separate(target,target.link_edges)
        bm.verts.ensure_lookup_table()    
    bpy.ops.mesh.select_all(action='DESELECT')
    bm.select_mode = oldmode
    bm.verts.ensure_lookup_table()
    bm.verts.index_update()
    bmesh.update_edit_mesh(mesh.data) 
    mesh.data.update()       
    return
def transferNormals(clone,mesh):
	m = mesh.modifiers.new("Normals Transfer","DATA_TRANSFER")
	m.use_loop_data = True
	m.loop_mapping = "TOPOLOGY"#"POLYINTERP_NEAREST"#
	m.data_types_loops = {'CUSTOM_NORMAL'}
	m.object = clone
	bpy.ops.object.modifier_move_to_index(modifier=m.name, index=0)
	bpy.ops.object.modifier_apply(modifier = m.name)
    

def deleteClone(clone):
    objs = bpy.data.objects
    objs.remove(clone, do_unlink=True)	

def solveRepeatedUVs(selection, uvLimit=None):
	context = bpy.context
	for selectedObj in selection:
		if selectedObj.type == "MESH":
			context.view_layer.objects.active  = selectedObj
			if bpy.app.version < (4,0,0):
				if selectedObj.data.use_auto_smooth == False:
					selectedObj.data.use_auto_smooth = True
					selectedObj.data.auto_smooth_angle = .785 #45 degrees, try to preserve normals if auto smooth was disabled
			selectedObj.data.polygons.foreach_set("use_smooth", [True] * len(selectedObj.data.polygons))
			clone = cloneMesh(selectedObj)
			bpy.ops.object.mode_set(mode='EDIT')
			obj = context.edit_object
			me = obj.data
			bm = bmesh.from_edit_mesh(me)
			# old seams
			old_seams = [e for e in bm.edges if e.seam]
			# unmark
			for e in old_seams:
			    e.seam = False
			# mark seams from uv islands
			bpy.ops.mesh.select_all(action='SELECT')
			bpy.ops.uv.select_all(action='SELECT')
			# A reference map may be active even though the target omits it.
			# Mark islands only from a supported map, restoring the clone's
			# active map afterwards; source objects are never changed here.
			activeUVIndex = selectedObj.data.uv_layers.active_index
			try:
				if uvLimit is not None and activeUVIndex >= uvLimit:
					selectedObj.data.uv_layers.active_index = 0
				bpy.ops.uv.seams_from_islands()
			finally:
				selectedObj.data.uv_layers.active_index = activeUVIndex
			seams = [e for e in bm.edges if e.seam]
			bmesh.ops.split_edges(bm, edges=seams)
			for e in old_seams:
			    e.seam = True
			bmesh.update_edit_mesh(me)
			solveRepeatedVertex(None, obj, uvLimit)
			bpy.ops.object.mode_set(mode='OBJECT')
			transferNormals(clone,selectedObj)
			if bpy.app.version < (4,0,0):
				selectedObj.data.calc_normals_split()
			deleteClone(clone)
			
			
			
			print(f"Solved Repeated UVs on {selectedObj.name}")


#End solve repeated UVs


#RE Toolbox Split Sharp Edges
def splitSharpEdges():
	context = bpy.context
	if context.selected_objects != []:
		selection = context.selected_objects	
	else:
		selection = bpy.context.scene.objects
	for selectedObj in selection:
		if selectedObj.type == "MESH":
			isHidden = selectedObj.hide_viewport
			if isHidden:
				selectedObj.hide_viewport = False
			context.view_layer.objects.active  = selectedObj
			
			
			bpy.ops.object.mode_set(mode='EDIT')
			obj = bpy.context.edit_object
			me = obj.data
			bm = bmesh.from_edit_mesh(me)
			# old seams
			sharp = [e for e in bm.edges if not e.smooth]
			if sharp != []:
				print(f"Split Sharp Edges on {selectedObj.name}")
			bmesh.ops.split_edges(bm, edges=sharp)
			bmesh.update_edit_mesh(me)
			bpy.ops.object.mode_set(mode='OBJECT')
			selectedObj.hide_viewport = isHidden


#End split sharp edges



@tracked_operation("Export")
@owned_export_resources
def exportREMeshFile(filePath,options):
	progress_stage("Checking export collection", 2)
	#TODO Warning Conditions
	#Invalid mesh naming scheme - notify when using blender material name and setting viscon id to 0
	#Vertex groups weighted to bones that aren't on the armature
	#If an mdf for the mesh imported, check if the mesh materials are mismatched with mdf
	
	#Error Conditions
	#No meshes in collection or selection x
	#More than one armature in collection x
	#No material on submesh x
	#Loose vertices on submesh x
	#No uv on submesh x
	#Max weighted bones exceeded x
	#Max weights per vertex exceeded x
	#Multiple uvs assigned to single vertex x
	#No vertices on submesh x
	#No faces on submesh x
	#Non triangulated face x
	#Max vertices exceeded x
	#Max faces exceeded x
	#No bones on armature x
	
	#TODO Error Conditions
	#More than one material on submesh
	
	
	
	
	

	
	errorDict = dict()
	#TODO Fix having all bones as weighted bones breaks export
	meshExportStartTime = time.time()
	vertexCount = 0
	faceCount = 0
	fileName = os.path.split(filePath)[1].split(".mesh")[0]
	try:
		meshVersion = int(os.path.splitext(filePath)[1].replace(".",""))
	except:
		print("Unable to parse mesh version number in file path.")
		meshVersion = 0
	if meshVersion in meshFileVersionToGameNameDict:
		gameName = meshFileVersionToGameNameDict[meshVersion]
	else:
		gameName = None
	
	print("\033[96m__________________________________\nRE Mesh export started.\033[0m")
	
	
	if bpy.context and bpy.context.active_object != None:
		bpy.ops.object.mode_set(mode='OBJECT')
	
	maxWeightsPerVertex = 8
	maxWeightsPerVertexExtended = 16
	maxWeightedBones = 256
	SIX_WEIGHT_GAMES = set(["SF6","MHWILDS","PRAG","MHS3","ONIWOTS"])
	EXTENDED_WEIGHT_GAMES = set(["MHWILDS","PRAG","MHS3","ONIWOTS",])#Games with support for extended weight buffers
	if gameName in SIX_WEIGHT_GAMES:
		maxWeightsPerVertex = 6
		maxWeightsPerVertexExtended = 12
		maxWeightedBones = 1024
	re4SkinWeights = "8WT"
	autoMixedBones = False
	if gameName == "RE4":
		re4SkinWeights = options.get("re4SkinWeights") or "AUTO"
		if re4SkinWeights == "AUTO":
			re4SkinWeights = getRE4CollectionSkinWeights(options["targetCollection"])
			autoMixedBones = re4SkinWeights == "8WT"
		if re4SkinWeights not in ("8WT", "MIXED", "6WT", "12WT"):
			raise ValueError(f"Unknown RE4 skin weight layout: {re4SkinWeights}")
	materialWeightUsage = {}#material name -> {weights per vertex: vertex count}
	mixedBoneReductions = {}#material name -> vertices that lost weights to the 10-bit indices
	materialWeightReductions = {}#material name -> vertices that had more weights than its limit
	padWithLastWeightIndex = True if gameName == "PRAG" or gameName == "MHS3" or gameName == "ONIWOTS" or gameName == "RE9" else False
	errorInfoDict["ExtendedMaxWeightsPerVertexExceeded"] = f"""Extended Max Weights Per Vertex Exceeded On Sub Mesh
A vertex has more the maximum of {maxWeightsPerVertexExtended} weights assigned to it.

HOW TO FIX:
_______________
Limit total weights to {maxWeightsPerVertexExtended} in weight paint mode and normalize all weights from the Weights menu.

OR
Use the "Limit Total and Normalize All Weights" button the RE Mesh tab.
"""
	MAX_VERTICES = 65536
	MAX_VERTICES_EXTENDED = 4294967295
	MAX_FACES = 4294967295
	
	showWarningMessage = False
	
	subMeshCount = 0
	
	targetCollection = bpy.data.collections.get(options["targetCollection"])
	bpy.context.scene["REMeshLastExportedMeshVersion"] = meshVersion	
	if targetCollection == None:
		print("No target collection set. Using scene collection.")
		targetCollection = bpy.context.scene.collection		
	else:
		print(f"Target collection: {targetCollection.name}")
		bpy.context.scene["REMeshLastExportedCollection"] = targetCollection.name
		
	forgetLookups()#Templates may have been rebuilt since the last export
	materialWeightLimits = getMaterialWeightLimits(gameName, targetCollection, options.get("materialWeightLimits", "MATERIAL"))
	materialTemplates = getMaterialTemplates(gameName, targetCollection) if gameName == "RE4" else {}
	def getSubMeshMaterialName(obj):
		materials = [material for material in obj.data.materials if material is not None]
		if "__" in obj.name and not (options["useBlenderMaterialName"] and materials):
			return obj.name.split("__",1)[1].split(".")[0]
		return materials[0].name.split(".")[0] if materials else ""

	if autoMixedBones:
		exportedObjects = [obj for obj in targetCollection.all_objects if obj.type == "MESH" and not obj.get("MeshExportExclude")
			and not (options["selectedOnly"] and obj not in bpy.context.selected_objects)]
		usedMaterials = {getSubMeshMaterialName(obj) for obj in exportedObjects}
		usedLayouts = {name: materialTemplates[name].layout if name in materialTemplates else None for name in usedMaterials}
		layouts = set(usedLayouts.values())
		if layouts - {None}:
			#The 6 and 12 weight layouts apply to the whole mesh, every material has to read the same one
			if len(layouts) == 1:
				re4SkinWeights = layouts.pop()
			else:
				for name, layout in sorted(usedLayouts.items()):
					addErrorToDict(errorDict, "MixedRE4SkinWeightTemplates", f"{name} ({layout[:-2] + ' weights' if layout else 'other layout'})")
		elif any(materialTemplates[name].mixedBones for name in usedMaterials if name in materialTemplates):
			re4SkinWeights = "MIXED"
	if re4SkinWeights != "8WT":
		maxWeightsPerVertex, maxWeightsPerVertexExtended, maxWeightedBones = getMeshWeightLimits(gameName, re4SkinWeights)
		if re4SkinWeights == "12WT":
			EXTENDED_WEIGHT_GAMES.add("RE4")
	extendedBones = False#More than 256 weighted bones: some vertices are written with 10-bit indices
	unverifiedMixedMaterials = set()

	def readsMixedBones(materialName):
		template = materialTemplates.get(materialName)
		if template is not None and template.mixedBones:
			return True
		return not autoMixedBones and re4SkinWeights == "MIXED" and (template is None or not template.vanilla)

	#print(targetCollection)
	
	# Validated up front so a missing/invalid table fails before any work is done
	originalMaterialTable = decode_table(targetCollection.get(MATERIAL_TABLE_KEY)) if options.get("preserveMaterialTable", False) else None
	# Number of UV maps written to the mesh (UV0/UV1, and UV2 for RE9). Further maps are reference-only.
	uvLimit = 3 if gameName == "RE9" else 2
	meshLODCollectionList = []
	addedMaterialsSet = set()
	dg = bpy.context.evaluated_depsgraph_get()
	parsedMesh = ParsedREMesh()
	parsedMesh.boundingBox = None
	parsedMesh.boundingSphere = None
	blendShapeExportEnabled = (
		_game_supports_blend_shapes(gameName)
		and bool(options.get("exportBlendShapes", False))
	)
	if gameName == "SF6" and options.get("blendShapeExportMode") != 1:
		# Every vanilla SF6 mesh recalculates normals; no keep-normals layout is known.
		if blendShapeExportEnabled:
			raiseWarning("Street Fighter 6 has no known Keep Normals layout. Shape keys are exported with Recalculate Normals.")
		options = dict(options, blendShapeExportMode=1)
	if gameName in BLEND_SHAPE_MODE_GAMES:
		from .mhwilds_blendshape import set_export_mode
		selectedBlendShapeMode = int(options.get("blendShapeExportMode", -1))
		set_export_mode(parsedMesh, selectedBlendShapeMode)
		if gameName == "MHRSB":
			parsedMesh.riseCompact = meshVersion == 2109148288 and options.get("riseCompact", False)
		print(
			f"Blendshape export mode: {selectedBlendShapeMode}; "
			f"exportShapeKeys={blendShapeExportEnabled}"
		)
	newMeshDataList = []
	vertexGroupsSet = set()
	weightedBonesSet = set()
	cloneMeshNameDict = {}
	deleteCopiedMeshList = []
	boundingBoxCollection = None
	importedBoneBoundingBoxes = {}
	for childCollection in targetCollection.children:
		if "Main Mesh LOD" in childCollection.name:
			meshLODCollectionList.append(childCollection)
		elif childCollection.get("~TYPE") == "RE_MESH_BOUNDING_BOX_COLLECTION":
			boundingBoxCollection = childCollection
	
	#Find armature and parse it
	armatureObj = None
	for obj in targetCollection.objects:
		if obj.type == "ARMATURE":
			if armatureObj == None:
				armatureObj = obj
			else:
				addErrorToDict(errorDict, "MoreThanOneArmature", None)
	
	exportArmatureData = None
	hashedBoneNameDict = dict()
	if armatureObj != None:
		print(f"Armature: {armatureObj.name}")
		parsedMesh.skeleton = Skeleton()
		exportArmatureData = track_armature(armatureObj.data.copy())
		if options["rotate90"]:
			transform = rotateNeg90Matrix @ armatureObj.matrix_world
		else:
			transform = armatureObj.matrix_world
		exportArmatureData.transform(transform)
		#RE9 bone axis remap: undo the per-bone axis correction from import
		fileWorldMatrixDict = re9_bone_axes.fileWorldMatrices(exportArmatureData,options.get("re9NewBonesCopyParent",False))
		boneIndexDict = {bone.name: index for index, bone in enumerate(armatureObj.data.bones)}
		#print(boneIndexDict)
		for bone in exportArmatureData.bones:
			parsedBone = ParsedBone()
			#Get hierarchy
			parsedBone.boneName = bone.name
			unHashedName = bone.get("unhashedBoneName",None)
			if unHashedName != None:
				#parsedBone.boneName = unHashedName
				hashedBoneNameDict[bone.name] = unHashedName
			parsedBone.boneIndex = boneIndexDict[bone.name]
			parsedBone.nextSiblingIndex = -1
			parsedBone.nextChildIndex = -1
			parsedBone.symmetryBoneIndex = boneIndexDict[bone.name]
			
			#symmetryIndex is -1 if bone is symmetry bone, but missing it's symmetric bone
			
			if bone.name.startswith("L_") :
				if "R"+bone.name[1::] in armatureObj.data.bones:
					parsedBone.symmetryBoneIndex = boneIndexDict["R"+bone.name[1::]]
				else:
					parsedBone.symmetryBoneIndex = -1
			elif bone.name.startswith("R_"):
				if "L"+bone.name[1::] in armatureObj.data.bones:
					parsedBone.symmetryBoneIndex = boneIndexDict["L"+bone.name[1::]]
				else:
					parsedBone.symmetryBoneIndex = -1
			
			elif bone.name.endswith("_L"):
				if bone.name[:-1]+"R" in armatureObj.data.bones:
					parsedBone.symmetryBoneIndex = boneIndexDict[bone.name[:-1]+"R"]
				else:
					parsedBone.symmetryBoneIndex = -1
			elif bone.name.endswith("_R"):
				if bone.name[:-1]+"L" in armatureObj.data.bones:
					parsedBone.symmetryBoneIndex = boneIndexDict[bone.name[:-1]+"L"]
				else:
					parsedBone.symmetryBoneIndex = -1
			
			
			
			if bone.parent != None:
				parsedBone.parentIndex = boneIndexDict[bone.parent.name]
				for childBone in bone.parent.children:
					if childBone.name != bone.name and boneIndexDict[bone.name] < boneIndexDict[childBone.name]:
						parsedBone.nextSiblingIndex = boneIndexDict[childBone.name]
						break
			else:
				parsedBone.parentIndex = -1
			
			if len(bone.children) != 0:
				parsedBone.nextChildIndex = boneIndexDict[bone.children[0].name]
			#Get matrices
			if options["preserveBoneMatrices"] and bone.get("reMeshWorldMatrix"):
				if bone.get("reMeshWorldMatrix"):
					parsedBone.worldMatrix.matrix = [list(row) for row in bone["reMeshWorldMatrix"]]
				if bone.get("reMeshLocalMatrix"):
					parsedBone.localMatrix.matrix = [list(row) for row in bone["reMeshLocalMatrix"]]
				if bone.get("reMeshInverseMatrix"):
					parsedBone.inverseMatrix.matrix = [list(row) for row in bone["reMeshInverseMatrix"]]
			else:
				
				worldMatrix = fileWorldMatrixDict[bone.name].transposed()
				#print(worldMatrix)
				
				if bone.parent != None:
				    localMatrix = worldMatrix @ (fileWorldMatrixDict[bone.parent.name].transposed().inverted())
				else:

					localMatrix = worldMatrix.copy()
				inverseMatrix = worldMatrix.inverted()
				
				parsedBone.worldMatrix.matrix = [list(row) for row in worldMatrix]
				parsedBone.localMatrix.matrix = [list(row) for row in localMatrix]
				parsedBone.inverseMatrix.matrix = [list(row) for row in inverseMatrix]
				
				"""
				#Get world matrix
				if bone.parent != None:
					if rotate90:
						parsedBone.worldMatrix.matrix = [list(row) for row in (rotate90Matrix @ (bone.parent.matrix_local.inverted() @ (bone.matrix_local)))]
					else:
						parsedBone.worldMatrix.matrix = [list(row) for row in (bone.parent.matrix_local.inverted() @ (bone.matrix_local))]
				else:
					
				#Get local matrix
				if bone.parent != None:
					parsedBone.localMatrix.matrix = [list(row) for row in armatureScaleMatrix @ (bone.parent.matrix_local.inverted() @ bone.matrix_local)]
				else:
					if rotate90:
						parsedBone.localMatrix.matrix = [list(row) for row in rotate90Matrix @ (armatureWorldMatrix @ bone.matrix_local)]
					else:
						parsedBone.localMatrix.matrix = [list(row) for row in (armatureWorldMatrix @ bone.matrix_local)]
				
				#Get inverse matrix
				if rotate90:
					parsedBone.inverseMatrix.matrix = [list(row) for row in (rotate90Matrix @ (armatureWorldMatrix @ (bone.matrix_local)))]
				else:
					parsedBone.inverseMatrix.matrix = [list(row) for row in (armatureWorldMatrix @ (bone.matrix_local))]
				"""
			parsedMesh.skeleton.boneList.append(parsedBone)
	
			#print(bone.name)
			if len(armatureObj.data.bones) == 0:
				raiseWarning("Armature contains no bones, skipping armature.")
	else:
		print(f"Armature: None")
	
		armatureObj =  None
	#Get previously imported bounding boxes if option enabled
	if boundingBoxCollection != None and options["exportBoundingBoxes"]:
		for obj in boundingBoxCollection.objects:
			objType = obj.get("~TYPE")
			if objType == "RE_MESH_BONE_BOUNDING_BOX":
				if obj.constraints.get("BoneName") != None:
					if obj.data.vertices[0].co[0] < obj.data.vertices[1].co[0] \
					or obj.data.vertices[0].co[1] < obj.data.vertices[1].co[1] \
					or obj.data.vertices[0].co[2] < obj.data.vertices[1].co[2]: 
						minVert = obj.data.vertices[0].co
						maxVert = obj.data.vertices[1].co
					else:
						minVert = obj.data.vertices[1].co
						maxVert = obj.data.vertices[0].co
					
					if armatureObj != None:
						minVert = minVert @ armatureObj.matrix_world.inverted()#Cancel out the armature rotation
						maxVert = maxVert @ armatureObj.matrix_world.inverted()
					boneBBox = AABB()
					boneBBox.min.x = minVert[0]
					boneBBox.min.y = minVert[1]
					boneBBox.min.z = minVert[2]
					boneBBox.max.x = maxVert[0]
					boneBBox.max.y = maxVert[1]
					boneBBox.max.z = maxVert[2]
					importedBoneBoundingBoxes[obj.constraints["BoneName"].subtarget] = boneBBox
			elif objType == "RE_MESH_BOUNDING_BOX":
				importedMeshBoundingBox = AABB()
				if obj.data.vertices[0].co[0] < obj.data.vertices[1].co[0] \
				or obj.data.vertices[0].co[1] < obj.data.vertices[1].co[1] \
				or obj.data.vertices[0].co[2] < obj.data.vertices[1].co[2]: 
					minVert = obj.data.vertices[0]
					maxVert = obj.data.vertices[1]
				else:
					minVert = obj.data.vertices[1]
					maxVert = obj.data.vertices[0]
				parsedMesh.boundingBox.min.x = minVert.co[0]
				parsedMesh.boundingBox.min.y = minVert.co[1]
				parsedMesh.boundingBox.min.z = minVert.co[2]
				parsedMesh.boundingBox.max.x = maxVert.co[0]
				parsedMesh.boundingBox.max.y = maxVert.co[1]
				parsedMesh.boundingBox.max.z = maxVert.co[2]
			elif objType == "RE_MESH_BOUNDING_SPHERE":
				importedMeshBoundingSphere = Sphere()
				
				parsedMesh.boundingSphere.x = obj.location[0]
				parsedMesh.boundingSphere.y = obj.location[1]
				parsedMesh.boundingSphere.z = obj.location[2]
				parsedMesh.boundingSphere.r = obj.dimensions.x/2
	if meshLODCollectionList == []:
		meshLODCollectionList = [targetCollection]
	meshLODCollectionList.sort(key=lambda col: col.name)
	if not options["exportAllLODs"]:
		meshLODCollectionList = [meshLODCollectionList[0]]
	if gameName == "MHWILDS":
		parsedMesh.mhwildsCanonicalTableProfile = [
			bool(collection.get("MHWILDS Use Canonical Tables", True))
			for collection in meshLODCollectionList
		]
		sharedLODMap = {}
		collectionObjectSets = []
		for collection in meshLODCollectionList:
			objects = frozenset(
				obj
				for obj in collection.objects
				if (
					obj.type == "MESH"
					and not obj.get("MeshExportExclude")
					and (
						not options["selectedOnly"]
						or obj in bpy.context.selected_objects
					)
				)
			)
			collectionObjectSets.append(objects)
		for targetIndex, targetObjects in enumerate(collectionObjectSets):
			if targetIndex == len(collectionObjectSets) - 1:
				continue
			targetDistance = meshLODCollectionList[targetIndex].get(
				"LOD Distance"
			)
			for sourceIndex in range(targetIndex):
				sourceDistance = meshLODCollectionList[sourceIndex].get(
					"LOD Distance"
				)
				if (
					targetObjects
					and targetObjects == collectionObjectSets[sourceIndex]
					and targetDistance is not None
					and sourceDistance is not None
					and float(targetDistance) == float(sourceDistance)
				):
					sharedLODMap[targetIndex] = sourceIndex
					break
		parsedMesh._blendShapeSharedLODMap = sharedLODMap
	#Loop through all lod collections, or the scene collection if there is no collections
	meshDataStartTime = time.time()
	isFirstLOD = True
	remapDict = dict()
	boneVertDict = dict()
	shapeKeyBoneSet = set()#DD2 secondary weights
	for lodIndex, lod in enumerate(meshLODCollectionList):
		progress_stage(f"Evaluating LOD {lodIndex}: {lod.name}", 10 + 60 * lodIndex / max(1, len(meshLODCollectionList)))
		print(f"LOD {lodIndex} collection:{lod.name}")
		parsedLODLevel = LODLevel()
		# Default only the exported value; do not write it back to the user's collection.
		parsedLODLevel.lodDistance = lod.get("LOD Distance", 0.167932*(lodIndex+1))#Player model LOD distance, maybe calculate from a bounding box instead
		
		#Store all groups as a key in dictionary with submesh list as value
		visconDict = dict()
		boneRemapStartTime = time.time()
		#Get all meshes inside the collection
		doubledUVList = []
		sharpEdgeSplitList = []
		for obj in lod.objects:
			if options["selectedOnly"]:
				selected = obj in bpy.context.selected_objects
			else:
				selected = True
			
				
			if obj.type == "MESH" and not obj.get("MeshExportExclude") and selected:
				subMeshCount += 1
				unpin_shape_keys(obj)
				cloneObj = track_object(obj.copy())
				#Get copy of sub mesh with modifiers applied
				#Creates copy of object so that solve repeated uvs and sharp edge splitting can be done and not affect the original mesh
				cloneObj.name ="CLN_" + obj.name
				# Blendshape export needs an undeformed Basis clone (Wilds always, RE4
				# when shape keys are exported). Otherwise the current key mix is baked
				# in, as in the original RE Mesh Editor. Drivers are muted as in
				# extraction: a driven key would otherwise evaluate at its driver
				# output, the basis would carry it, and no row would match the
				# extraction basis (every key skipped as not moving).
				if gameName == "MHWILDS" or blendShapeExportEnabled:
					mutedDrivers = _mute_shape_key_drivers(obj)
					storedShapeValues = _temporarily_zero_shape_key_values(obj)
					try:
						obj.data.update()
						bpy.context.view_layer.update()
						cloneObj.data = bpy.data.meshes.new_from_object(
							obj.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg
						)
					finally:
						_restore_shape_key_values(storedShapeValues)
						_unmute_drivers(mutedDrivers)
						obj.data.update()
						bpy.context.view_layer.update()
					_bake_locked_key_normals(obj, cloneObj.data)
					_tag_source_vertices(cloneObj.data)
				else:
					cloneObj.data = bpy.data.meshes.new_from_object(
						obj.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg
					)
				track_mesh(cloneObj.data)
				if min(len(cloneObj.data.uv_layers), uvLimit) < min(len(obj.data.uv_layers), uvLimit):
					raise ValueError(f"{obj.name}: the evaluated modifier stack removed UV maps ({len(obj.data.uv_layers)} before, {len(cloneObj.data.uv_layers)} after). Disable the destructive modifier or transfer/reproject UVs onto its result before exporting. The source mesh and existing output were retained.")
				clonedMeshCollection = temporary_collection()
				clonedMeshCollection.objects.link(cloneObj)
				
				print(f"Created temporary clone of {obj.name}: {cloneObj.name}")
				if options.get("limitTotal", False):
					limitTotalCount = max(1, min(32, int(options.get("limitTotalCount", maxWeightsPerVertexExtended))))
					if re4SkinWeights != "8WT":
						limitTotalCount = min(limitTotalCount, maxWeightsPerVertexExtended)
					try:
						allowedGroupNames = None
						if armatureObj is not None:
							# Only bone groups (and DD2 SHAPEKEY_ secondary bone groups) are weights.
							allowedGroupNames = set(armatureObj.data.bones.keys())
							if gameName == "DD2":
								allowedGroupNames.update("SHAPEKEY_" + name for name in armatureObj.data.bones.keys())
						limitTotalWeights(cloneObj, limitTotalCount,
							separateShapeKeyWeights=gameName == "DD2",
							allowedGroupNames=allowedGroupNames)
						print(f"Limited total weights to {limitTotalCount} on {cloneObj.name}")
					except Exception as err:
						raiseWarning(f"Failed to limit total weights on {obj.name}. {str(err)}")
				cloneMeshNameDict[obj.name] = cloneObj.name
				deleteCopiedMeshList.append(cloneObj)
				if options["autoSolveRepeatedUVs"]:
					hasUVDoubling = checkObjForUVDoubling(cloneObj, uvLimit)
					if hasUVDoubling:
						#print(f"Found doubled uvs on {obj.name}")
						doubledUVList.append(cloneObj)
				
					
				if options["preserveSharpEdges"]:
					sharpEdgeSplitList.append(cloneObj)
					
					
				if "Group_" in obj.name:
					try:
						groupID = int(obj.name.split("Group_")[1].split("_")[0])
					except:
						pass
				else:
					print(f"Could not parse group ID in {obj.name}, setting to 0")
					groupID = 0
				
				#Build bone remap table from first LOD by first finding all bones that have vertex groups weighted to them
				
				if armatureObj != None:
					armatureBoneDict = armatureObj.data.bones
				else:
					armatureBoneDict = dict()
				
				if isFirstLOD:
					hasWeights = False
					for vg in obj.vertex_groups:#If weight is applied to any vertex groups, add them to weighted bone set
						
						if vg.name.startswith("SHAPEKEY_"):
							
							vgName = vg.name.split("SHAPEKEY_")[1]
							shapeKeyBoneSet.add(vgName)
						else:
							vgName = vg.name
						if any(vg.index in [g.group for g in v.groups] for v in cloneObj.data.vertices) and vgName in armatureBoneDict:
							weightedBonesSet.add(vgName)
							hasWeights = True
						else:
							remapDict[vgName] = 0
					if armatureObj != None and not hasWeights:
						raiseWarning(f"No valid vertex weights found on {obj.name}!")
						showWarningMessage = True
						#addErrorToDict(errorDict, "NoWeightsOnMesh", obj.name)  
					if armatureObj == None and len(remapDict) != 0:
						addErrorToDict(errorDict, "NoArmatureInCollection", obj.name)
				if not visconDict.get(groupID):
					visconDict[groupID] = [obj]
				else:
					visconDict[groupID].append(obj)
		
		
		if doubledUVList != []:
			previousSelection = bpy.context.selected_objects
			bpy.ops.object.select_all(action='DESELECT')
			for obj in doubledUVList:
				obj.select_set(True)
				
			try:
				solveRepeatedUVs(selection = bpy.context.selected_objects, uvLimit=uvLimit)
			except Exception as err:
				raiseWarning(f"Failed to solve repeated UVs. {str(err)}")
			
			"""
			if hasattr(bpy.types, "OBJECT_PT_re_tools_quick_export_panel"):#RE Toolbox installed
				bpy.ops.re_toolbox.solve_repeated_uvs()
			else:
				raiseWarning("RE Toolbox is not installed. Cannot solve repeated UVs automatically.")
			bpy.ops.object.select_all(action='DESELECT')
			"""
			for obj in previousSelection:
				obj.select_set(True)
		
		if sharpEdgeSplitList != []:
			previousSelection = bpy.context.selected_objects
			bpy.ops.object.select_all(action='DESELECT')
			for obj in sharpEdgeSplitList:
				obj.select_set(True)
			try:
				splitSharpEdges()
			except Exception as err:
				raiseWarning(f"Failed to split sharp edges. {str(err)}")
			
			"""
			if hasattr(bpy.types, "OBJECT_PT_re_tools_quick_export_panel"):#RE Toolbox installed
				try:	
					bpy.ops.re_toolbox.split_sharp_edges()
				except Exception as err:
					raiseWarning(f"Failed to split sharp edges. RE Toolbox may be outdated. Update to the latest version in Edit > Preferences > Addons > RE Toolbox\n{str(err)}")
			else:
				raiseWarning("RE Toolbox is not installed. Cannot split sharp edges.")
			"""
			bpy.ops.object.select_all(action='DESELECT')
			for obj in previousSelection:
				obj.select_set(True)
		
		
		#Build remap dict once all objects of the first lod are looped through

		if isFirstLOD:
			#The remap table is shared by every LOD, but later LODs can weight bones LOD0 never uses
			#(vanilla MH Rise hair and monster LOD1+ do), so add their groups before building it
			armatureBoneDict = armatureObj.data.bones if armatureObj != None else dict()
			for laterLOD in meshLODCollectionList[1:]:
				for obj in laterLOD.objects:
					if obj.type != "MESH" or obj.get("MeshExportExclude"):
						continue
					if options["selectedOnly"] and obj not in bpy.context.selected_objects:
						continue
					usedGroupIndices = {g.group for v in obj.data.vertices for g in v.groups}
					for vg in obj.vertex_groups:
						vgName = vg.name.removeprefix("SHAPEKEY_")
						if vg.index in usedGroupIndices and vgName in armatureBoneDict:
							weightedBonesSet.add(vgName)
						else:
							remapDict.setdefault(vgName, 0)
		if isFirstLOD and armatureObj != None:
			weightedBoneOrder = [bone.name for bone in armatureObj.data.bones if bone.name in weightedBonesSet]
			extendedBones = re4SkinWeights == "MIXED" and len(weightedBoneOrder) > 256
			if extendedBones:
				#Materials that read byte indices need their bones in the first 256 entries of the bone table
				byteBones = set()
				for lodCollection in meshLODCollectionList:
					for obj in lodCollection.objects:
						if obj.type != "MESH" or obj.get("MeshExportExclude"):
							continue
						subMeshMaterial = getSubMeshMaterialName(obj)
						if readsMixedBones(subMeshMaterial):
							continue
						limit = materialWeightLimits.get(subMeshMaterial)
						groupNames = {vg.index: vg.name for vg in obj.vertex_groups if vg.name in weightedBonesSet}
						for vertex in obj.data.vertices:
							groups = sorted((g for g in vertex.groups if g.group in groupNames and g.weight >= 0.002), key=lambda g: g.weight, reverse=True)
							byteBones.update(groupNames[g.group] for g in groups[:limit])
				if any(name in byteBones for name in weightedBoneOrder[256:]):
					moveBonesToFront(parsedMesh.skeleton, byteBones)
					weightedBoneOrder = [bone.boneName for bone in parsedMesh.skeleton.boneList if bone.boneName in weightedBonesSet]
			for remapIndex, boneName in enumerate(weightedBoneOrder):
				parsedMesh.skeleton.weightedBones.append(boneName)
				remapDict[boneName] = remapIndex
			if len(parsedMesh.skeleton.weightedBones) == 0:
				raiseWarning(f"No bones have any weights assigned to them. Defaulting all weights to {armatureObj.data.bones[0].name}")
				parsedMesh.skeleton.weightedBones = [armatureObj.data.bones[0].name]
			boneRemapEndTime = time.time()
			boneRemapTime =  boneRemapEndTime - boneRemapStartTime
			boneVertDict = {boneName: [] for boneName in parsedMesh.skeleton.weightedBones}
			#print(boneVertDict)
			#print(remapDict)
		#Once all viscons have been added, sort them, then parse the submeshes
		for visconGroupID in sorted(visconDict.keys()):
			print(f"  Group:{visconGroupID}")
			visconGroup = VisconGroup()
			visconGroup.visconGroupNum = visconGroupID
			#Sort by submesh number
			for submeshIndex,rawsubmesh in enumerate(sorted(visconDict[visconGroupID],key=lambda obj: obj.name)):
				print(f"    Sub Mesh {str(submeshIndex)}:{rawsubmesh.name}")
				evaluatedSubMeshData = bpy.data.objects[cloneMeshNameDict[rawsubmesh.name]].data
				vertexGroupCount = len(rawsubmesh.vertex_groups)#For checking out of bound weight indices
				if any(len(face.vertices) != 3 for face in evaluatedSubMeshData.polygons):
					#Triagulate only if there's non triangle faces
					print(f"Triangulated {rawsubmesh.name}")
					triangulateMesh(evaluatedSubMeshData)
				if len((evaluatedSubMeshData.vertices)) == 0:
					addErrorToDict(errorDict, "NoVerticesOnSubMesh", rawsubmesh.name)
					
				if len((evaluatedSubMeshData.polygons)) == 0:
					addErrorToDict(errorDict, "NoFacesOnSubMesh", rawsubmesh.name)
				parsedSubMesh = SubMesh()
				parsedSubMesh.subMeshIndex = submeshIndex
				materialName = "NO_ASSIGNED_MATERIAL"
				if options["useBlenderMaterialName"]:#Material name from object material
					if len(evaluatedSubMeshData.materials) > 0:
						materialName = evaluatedSubMeshData.materials[0].name.split(".")[0]
					else:
						try:#Get material from mesh name if it isn't found
							materialName = rawsubmesh.name.split("__",1)[1].split(".")[0]
						except:
								addErrorToDict(errorDict, "NoMaterialOnSubMesh", rawsubmesh.name)
				
				else:#Material name from object name
					try:#Get material from mesh name if it isn't found
						materialName = rawsubmesh.name.split("__",1)[1].split(".")[0]
					except:#Fall back to blender material name if object material name is missing
						print(f"Couldn't split material name on {rawsubmesh.name}, using blender material name instead")
						if len(evaluatedSubMeshData.materials) > 0:
							materialName = evaluatedSubMeshData.materials[0].name.split(".")[0]
						else:
							addErrorToDict(errorDict, "NoMaterialOnSubMesh", rawsubmesh.name)
				if materialName not in addedMaterialsSet:
					addedMaterialsSet.add(materialName)
					parsedMesh.materialNameList.append(materialName)
					parsedMesh.nameList.append(materialName)
					parsedSubMesh.materialIndex = len(parsedMesh.materialNameList)-1
				else:
					parsedSubMesh.materialIndex = parsedMesh.materialNameList.index(materialName)
				# Convert to global
				if options["rotate90"]:
					subMeshWorldMatrix = rotateNeg90Matrix @ rawsubmesh.matrix_world
				else:
					subMeshWorldMatrix = rawsubmesh.matrix_world	
					
				evaluatedSubMeshData.transform(subMeshWorldMatrix)
				#evaluatedSubMeshData.normals_split_custom_set_from_vertices([vert.normal for vert in evaluatedSubMeshData.vertices])
				if bpy.app.version < (4,0,0):
					evaluatedSubMeshData.use_auto_smooth = True
					evaluatedSubMeshData.calc_normals_split()
				try:
					if evaluatedSubMeshData.uv_layers.active_index >= uvLimit:
						#Active map is an omitted reference map, keep the tangent basis on UV0
						evaluatedSubMeshData.calc_tangents(uvmap=evaluatedSubMeshData.uv_layers[0].name)
					else:
						evaluatedSubMeshData.calc_tangents()
				except:
					pass
				#The bone table comes from the first LOD; groups that only lower LODs use have no bone index and are skipped
				vertexGroupIndexToRemapDict = {vgroup.index: remapDict[vgroup.name.removeprefix("SHAPEKEY_")] for vgroup in rawsubmesh.vertex_groups if vgroup.name.removeprefix("SHAPEKEY_") in remapDict}
				if len(vertexGroupIndexToRemapDict) != len(rawsubmesh.vertex_groups):
					weightedGroupIndices = {g.group for vertex in evaluatedSubMeshData.vertices for g in vertex.groups if g.weight > 0}
					droppedGroups = [vgroup.name for vgroup in rawsubmesh.vertex_groups if vgroup.index not in vertexGroupIndexToRemapDict and vgroup.index in weightedGroupIndices]
					if droppedGroups:
						raiseWarning(f"{rawsubmesh.name}: weights on {', '.join(droppedGroups)} are not exported. The first LOD has no weights on these bones, and the bone list comes from it.")
						showWarningMessage = True
				
				#DD2 shape key vertex group indices
				shapeKeyGroupIndices = set([vgroup.index for vgroup in rawsubmesh.vertex_groups if vgroup.name.startswith("SHAPEKEY_")])
				if len(shapeKeyGroupIndices) != 0:
					parsedMesh.bufferHasSecondaryWeight = True
				
				subMeshReadsMixedBones = gameName == "RE4" and re4SkinWeights == "MIXED" and readsMixedBones(materialName)
				subMeshTemplateWeights = materialTemplates[materialName].weights if materialName in materialTemplates else None

				splitLoopVertices = options.get("splitLoopVertices", True)

				parsedMesh.bufferHasPosition = True
				parsedMesh.bufferHasNorTan = True

				meshHasUV = len(evaluatedSubMeshData.uv_layers) > 0
				if meshHasUV:
					parsedMesh.bufferHasUV = True
				else:
					addErrorToDict(errorDict, "NoUVMapOnSubMesh", rawsubmesh.name)

				meshHasUV2 = len(evaluatedSubMeshData.uv_layers) > 1
				if meshHasUV2:
					parsedMesh.bufferHasUV2 = True
				meshHasUV3 = uvLimit > 2 and len(evaluatedSubMeshData.uv_layers) > 2
				if meshHasUV3:
					parsedMesh.bufferHasUV3 = True

				if len(evaluatedSubMeshData.uv_layers) > uvLimit:
					raiseWarning(f"{rawsubmesh.name}: exporting the first {uvLimit} UV maps. {len(evaluatedSubMeshData.uv_layers) - uvLimit} additional reference UV map(s) remain in Blender and are not written to the mesh.")
					showWarningMessage = True
				for uvLayer in list(evaluatedSubMeshData.uv_layers)[:uvLimit]:
					uvValues = np.empty((len(uvLayer.data), 2), dtype=np.float64)
					uvLayer.data.foreach_get('uv', uvValues.ravel())
					uvValues[:, 1] = 1.0 - uvValues[:, 1]
					#UVs are written as float16
					if not np.isfinite(uvValues).all() or np.any(np.abs(uvValues) > 65504):
						raise ValueError(f"{rawsubmesh.name}: UV map '{uvLayer.name}' contains non-finite or out-of-range values for the mesh UV format. Correct the UVs before exporting.")

				meshHasColor = len(evaluatedSubMeshData.vertex_colors) > 0
				if meshHasColor:
					parsedMesh.bufferHasColor = True

				# Read layers once: every vertex_colors[0] lookup goes through the
				# legacy wrapper again (~0.7 ms per corner, most of the export time).
				uv0Data = evaluatedSubMeshData.uv_layers[0].data if meshHasUV else None
				uv1Data = evaluatedSubMeshData.uv_layers[1].data if meshHasUV2 else None
				uv2Data = evaluatedSubMeshData.uv_layers[2].data if meshHasUV3 else None
				cornerColors = None
				if meshHasColor:
					cornerColors = np.empty(len(evaluatedSubMeshData.loops) * 4, dtype=np.float32)
					evaluatedSubMeshData.vertex_colors[0].data.foreach_get("color", cornerColors)
					cornerColors = cornerColors.reshape((-1, 4))

				if armatureObj != None:
					parsedMesh.bufferHasWeight = True

				def _round_tuple(values, places=6):
					return tuple(round(float(v), places) for v in values)

				def _pack_loop_tangent(loop):
					loopTangent = loop.tangent * 1.001 * 127.0

					tx = int(floor(loopTangent[0])) & 0xFF
					ty = int(floor(loopTangent[1])) & 0xFF
					tz = int(floor(loopTangent[2])) & 0xFF
					sign = int(floor(loop.bitangent_sign * 127.0)) & 0xFF

					return (tx, ty, tz, sign)

				#Vertices without a usable bone weight are bound fully to the first weighted bone by the weight writer
				unweightedVertexIndices = set()

				def _get_vertex_weights(vertex):
					MIN_WEIGHT = 0.002

					weightList = []
					weightIndicesList = []

					extraWeightList = [0.0] * 8
					extraWeightIndicesList = [0] * 8

					secondaryWeightList = []
					secondaryWeightIndicesList = []

					paddingValue = 0

					if not parsedMesh.bufferHasWeight:
						return ([0.0] * 8, [0] * 8,	extraWeightList, extraWeightIndicesList, [0.0] * 8,	[0] * 8,)

					for g in vertex.groups:
						if g.group >= vertexGroupCount:
							continue

						if g.group not in vertexGroupIndexToRemapDict:
							continue
						if gameName == "DD2" and g.group in shapeKeyGroupIndices and g.weight <= 0:
							continue

						if g.weight < MIN_WEIGHT and g.group not in shapeKeyGroupIndices:
							continue

						remappedBoneIndex = vertexGroupIndexToRemapDict[g.group]

						if g.group in shapeKeyGroupIndices:
							secondaryWeightList.append(g.weight)
							secondaryWeightIndicesList.append(remappedBoneIndex)

							if parsedMesh.skeleton != None and remappedBoneIndex < len(parsedMesh.skeleton.weightedBones):
								boneVertDict[parsedMesh.skeleton.weightedBones[remappedBoneIndex]].append(vertex.co)

						else:
							weightList.append(g.weight)
							weightIndicesList.append(remappedBoneIndex)

							if padWithLastWeightIndex:
								paddingValue = remappedBoneIndex

							if parsedMesh.skeleton != None and remappedBoneIndex < len(parsedMesh.skeleton.weightedBones):
								boneVertDict[parsedMesh.skeleton.weightedBones[remappedBoneIndex]].append(vertex.co)

					if not weightList:
						unweightedVertexIndices.add(vertex.index)

					#Largest first, as in vanilla meshes: a material that reads fewer weights drops the last ones
					if len(weightList) > 1:
						order = sorted(range(len(weightList)), key=weightList.__getitem__, reverse=True)
						weightList = [weightList[i] for i in order]
						weightIndicesList = [weightIndicesList[i] for i in order]
						materialWeightLimit = materialWeightLimits.get(materialName)
						if materialWeightLimit is not None and len(weightList) > materialWeightLimit:
							#The kept weights take over the share of the dropped ones
							scale = sum(weightList) / sum(weightList[:materialWeightLimit])
							weightList = [weight * scale for weight in weightList[:materialWeightLimit]]
							weightIndicesList = weightIndicesList[:materialWeightLimit]
							materialWeightReductions[materialName] = materialWeightReductions.get(materialName, 0) + 1
						if subMeshReadsMixedBones:
							previousCount = len(weightList)
							weightList, weightIndicesList = fitMixedBoneIndices(weightList, weightIndicesList, subMeshTemplateWeights)
							if len(weightList) < previousCount:
								mixedBoneReductions[materialName] = mixedBoneReductions.get(materialName, 0) + 1
						if padWithLastWeightIndex:
							paddingValue = weightIndicesList[-1]
					if extendedBones and any(index > 255 for index in weightIndicesList):
						if not subMeshReadsMixedBones:
							addErrorToDict(errorDict, "MaterialNeedsByteBoneIndices", materialName)
						elif not autoMixedBones and not (materialName in materialTemplates and materialTemplates[materialName].mixedBones):
							unverifiedMixedMaterials.add(materialName)
					materialWeights = materialWeightUsage.setdefault(materialName, {})
					materialWeights[len(weightList)] = materialWeights.get(len(weightList), 0) + 1

					if len(weightList) > maxWeightsPerVertex:
						if gameName != "DD2":
							parsedMesh.bufferHasExtraWeight = True

						if gameName not in EXTENDED_WEIGHT_GAMES:
							weightError = "MaxPrimaryWeightsPerVertexExceeded" if gameName == "DD2" else "MaxWeightsPerVertexExceeded"
							addErrorToDict(errorDict, weightError, rawsubmesh.name)

						extraWeightList = list(
							pad(weightList[maxWeightsPerVertex:], size=8, padding=0.0)
						)

						extraWeightIndicesList = list(
							pad(weightIndicesList[maxWeightsPerVertex:], size=8, padding=paddingValue)
						)

						if gameName != "DD2" and len(weightList) > maxWeightsPerVertexExtended:
							addErrorToDict(errorDict, "ExtendedMaxWeightsPerVertexExceeded", rawsubmesh.name)

					if len(secondaryWeightList) > maxWeightsPerVertex:
						weightError = "MaxSecondaryWeightsPerVertexExceeded" if gameName == "DD2" else "MaxWeightsPerVertexExceeded"
						addErrorToDict(errorDict, weightError, rawsubmesh.name)

					weightList8 = list(
						pad(weightList[:maxWeightsPerVertex], size=8, padding=0.0)
					)

					weightIndicesList8 = list(
						pad(weightIndicesList[:maxWeightsPerVertex], size=8, padding=paddingValue)
					)

					secondaryWeightList8 = list(
						pad(secondaryWeightList[:maxWeightsPerVertex], size=8, padding=0.0)
					)

					secondaryWeightIndicesList8 = list(
						pad(secondaryWeightIndicesList[:maxWeightsPerVertex], size=8, padding=0)
					)

					return (weightList8, weightIndicesList8, extraWeightList, extraWeightIndicesList, secondaryWeightList8,	secondaryWeightIndicesList8,)

				if splitLoopVertices:
					exportVertexMap = {}
					#Corners split on the UV bits WriteToUVBuffer writes (float16 of u and 1 - v):
					#corners that write the same UV share a vertex, corners that write different UVs never merge
					def _written_uv_keys(uvData):
						if uvData is None:
							return None
						values = np.empty(len(uvData) * 2, dtype=np.float64)
						uvData.foreach_get("uv", values)
						values = values.reshape((-1, 2))
						values[:, 1] = 1.0 - values[:, 1]
						return values.astype("<e").view("<u4").reshape(-1).tolist()
					uvKeys = [_written_uv_keys(uvData) for uvData in (uv0Data, uv1Data, uv2Data)]

					outPositions = []
					outNormals = []
					outTangents = []
					outUV0 = []
					outUV1 = []
					outUV2 = []
					outColors = []

					outWeights = []
					outWeightIndices = []
					outExtraWeights = []
					outExtraWeightIndices = []
					outSecondaryWeights = []
					outSecondaryWeightIndices = []

					outFaces = []
					outSourceVertexIndices = []
					usedOriginalVertexIndices = set()

					for poly in evaluatedSubMeshData.polygons:
						if len(poly.vertices) != 3:
							addErrorToDict(errorDict, "NonTriangulatedFace", rawsubmesh.name)
							continue

						newFace = []

						for loopIndex in poly.loop_indices:
							loop = evaluatedSubMeshData.loops[loopIndex]
							srcVertIndex = loop.vertex_index
							vertex = evaluatedSubMeshData.vertices[srcVertIndex]

							usedOriginalVertexIndices.add(srcVertIndex)

							normal = loop.normal.copy()
							if normal.length != 0:
								normal.normalize()

							tangentPacked = _pack_loop_tangent(loop)

							uv0 = uv0Data[loopIndex].uv.copy() if meshHasUV else None
							uv1 = uv1Data[loopIndex].uv.copy() if meshHasUV2 else None
							uv2 = uv2Data[loopIndex].uv.copy() if meshHasUV3 else None
							color = tuple(cornerColors[loopIndex].tolist()) if meshHasColor else None

							# Splitting if the loop normal, UV, tangent, or color attrib. is different.
							exportKey = (srcVertIndex,	_round_tuple(normal), tangentPacked, uvKeys[0][loopIndex] if meshHasUV else None, uvKeys[1][loopIndex] if meshHasUV2 else None, uvKeys[2][loopIndex] if meshHasUV3 else None, _round_tuple(color) if color is not None else None,)

							if exportKey not in exportVertexMap:
								newExportIndex = len(outPositions)
								exportVertexMap[exportKey] = newExportIndex

								outPositions.append(tuple(vertex.co))
								outNormals.append(tuple(normal))
								outTangents.append(tangentPacked)
								outSourceVertexIndices.append(srcVertIndex)

								if meshHasUV:
									outUV0.append(tuple(uv0))

								if meshHasUV2:
									outUV1.append(tuple(uv1))

								if meshHasUV3:
									outUV2.append(tuple(uv2))

								if meshHasColor:
									outColors.append(tuple(color))

								if parsedMesh.bufferHasWeight:
									(
										weightList8,
										weightIndicesList8,
										extraWeightList8,
										extraWeightIndicesList8,
										secondaryWeightList8,
										secondaryWeightIndicesList8,
									) = _get_vertex_weights(vertex)

									outWeights.append(weightList8)
									outWeightIndices.append(weightIndicesList8)
									outExtraWeights.append(extraWeightList8)
									outExtraWeightIndices.append(extraWeightIndicesList8)

									if parsedMesh.bufferHasSecondaryWeight:
										outSecondaryWeights.append(secondaryWeightList8)
										outSecondaryWeightIndices.append(secondaryWeightIndicesList8)

							newFace.append(exportVertexMap[exportKey])

						outFaces.append(tuple(newFace))

					parsedSubMesh.vertexPosList = np.asarray(outPositions, dtype=np.float32)
					parsedSubMesh.normalList = np.asarray(outNormals, dtype=np.float32)
					parsedSubMesh.tangentList = np.asarray(outTangents, dtype="<B")
					parsedSubMesh.faceList = outFaces

					if meshHasUV:
						parsedSubMesh.uvList = np.asarray(outUV0, dtype=np.float32)
					else:
						parsedSubMesh.uvList = []

					if meshHasUV2:
						parsedSubMesh.uv2List = np.asarray(outUV1, dtype=np.float32)
					else:
						parsedSubMesh.uv2List = None
					parsedSubMesh.uv3List = np.asarray(outUV2, dtype=np.float32) if meshHasUV3 else None

					if meshHasColor:
						parsedSubMesh.colorList = np.asarray(outColors, dtype=np.float32)
					else:
						parsedSubMesh.colorList = None

					if parsedMesh.bufferHasWeight:
						parsedSubMesh.weightList = np.asarray(outWeights, dtype=np.float32)
						parsedSubMesh.weightIndicesList = np.asarray(outWeightIndices, dtype="<H")

						parsedSubMesh.extraWeightList = np.asarray(outExtraWeights, dtype=np.float32)
						parsedSubMesh.extraWeightIndicesList = np.asarray(outExtraWeightIndices, dtype="<H")

						if parsedMesh.bufferHasSecondaryWeight:
							parsedSubMesh.secondaryWeightList = np.asarray(outSecondaryWeights, dtype=np.float32)
							parsedSubMesh.secondaryWeightIndicesList = np.asarray(outSecondaryWeightIndices, dtype="<H")

					exportVertexCount = len(parsedSubMesh.vertexPosList)

					if exportVertexCount > MAX_VERTICES_EXTENDED:
						addErrorToDict(errorDict, "MaxVerticesExceeded", rawsubmesh.name)

					if exportVertexCount > MAX_VERTICES:
						parsedMesh.bufferHasIntFaces = True
						raiseWarning(
							f"{rawsubmesh.name} exceeded the standard limit of {str(MAX_VERTICES)} vertices. "
							f"Enabling extended vertex limit of {str(MAX_VERTICES_EXTENDED)}."
						)

					if len(parsedSubMesh.faceList) > MAX_FACES:
						addErrorToDict(errorDict, "MaxFacesExceeded", rawsubmesh.name)

					if len(usedOriginalVertexIndices) != len(evaluatedSubMeshData.vertices):
						addErrorToDict(errorDict, "LooseVerticesOnSubMesh", rawsubmesh.name)

					vertexCount += exportVertexCount
					faceCount += len(parsedSubMesh.faceList)

					print(
						f"Export vertex remap on {rawsubmesh.name}: "
						f"{len(evaluatedSubMeshData.vertices)} Original vertices -> "
						f"{exportVertexCount} exported vertices"
					)

				else:
					# Condition branch for 'legacy' handling. 1:1 vertex export from Blender.
					legacyVertexCount = len(evaluatedSubMeshData.vertices)
					outSourceVertexIndices = list(range(legacyVertexCount))

					parsedSubMesh.vertexPosList = np.zeros((legacyVertexCount, 3), dtype=np.float32)
					parsedSubMesh.normalList = np.zeros((legacyVertexCount, 3), dtype=np.float32)
					parsedSubMesh.tangentList = np.zeros((legacyVertexCount, 4), dtype="<B")

					if parsedMesh.bufferHasWeight:
						parsedSubMesh.weightList = np.zeros((legacyVertexCount, 8), dtype=np.float32)
						parsedSubMesh.weightIndicesList = np.zeros((legacyVertexCount, 8), dtype="<H")
						parsedSubMesh.extraWeightList = np.zeros((legacyVertexCount, 8), dtype=np.float32)
						parsedSubMesh.extraWeightIndicesList = np.zeros((legacyVertexCount, 8), dtype="<H")

						if parsedMesh.bufferHasSecondaryWeight:
							parsedSubMesh.secondaryWeightList = np.zeros((legacyVertexCount, 8), dtype=np.float32)
							parsedSubMesh.secondaryWeightIndicesList = np.zeros((legacyVertexCount, 8), dtype="<H")

					parsedSubMesh.faceList = [tuple(f.vertices) for f in evaluatedSubMeshData.polygons]

					if len(parsedSubMesh.faceList) > MAX_FACES:
						addErrorToDict(errorDict, "MaxFacesExceeded", rawsubmesh.name)

					if any([len(face) != 3 for face in parsedSubMesh.faceList]):
						addErrorToDict(errorDict, "NonTriangulatedFace", rawsubmesh.name)

					if meshHasUV:
						parsedSubMesh.uvList = np.zeros((legacyVertexCount, 2), dtype=np.float32)
					else:
						parsedSubMesh.uvList = []

					if meshHasUV2:
						parsedSubMesh.uv2List = np.zeros((legacyVertexCount, 2), dtype=np.float32)
					else:
						parsedSubMesh.uv2List = None
					parsedSubMesh.uv3List = np.zeros((legacyVertexCount, 2), dtype=np.float32) if meshHasUV3 else None

					if meshHasColor:
						parsedSubMesh.colorList = np.zeros((legacyVertexCount, 4), dtype=np.float32)
					else:
						parsedSubMesh.colorList = None

					sortedLoops = sorted(evaluatedSubMeshData.loops, key=lambda loop: loop.vertex_index)
					previousIndex = -1
					UVPoints = dict()
					UV2Points = dict()
					UV3Points = dict()
					usedOriginalVertexIndices = set()

					for loop in sortedLoops:
						currentVertIndex = loop.vertex_index
						usedOriginalVertexIndices.add(currentVertIndex)

						if meshHasUV:
							uv = uv0Data[loop.index].uv
							parsedSubMesh.uvList[currentVertIndex] = uv

							if currentVertIndex in UVPoints and UVPoints[currentVertIndex] != uv:
								addErrorToDict(errorDict, "MultipleUVsAssignedToVertex", rawsubmesh.name)
							else:
								UVPoints[currentVertIndex] = uv

						if meshHasUV2:
							uv2 = uv1Data[loop.index].uv
							parsedSubMesh.uv2List[currentVertIndex] = uv2

							if currentVertIndex in UV2Points and UV2Points[currentVertIndex] != uv2:
								addErrorToDict(errorDict, "MultipleUVsAssignedToVertex", rawsubmesh.name)
							else:
								UV2Points[currentVertIndex] = uv2

						if meshHasUV3:
							uv3 = uv2Data[loop.index].uv
							parsedSubMesh.uv3List[currentVertIndex] = uv3

							if currentVertIndex in UV3Points and UV3Points[currentVertIndex] != uv3:
								addErrorToDict(errorDict, "MultipleUVsAssignedToVertex", rawsubmesh.name)
							else:
								UV3Points[currentVertIndex] = uv3

						if currentVertIndex == previousIndex:
							continue

						previousIndex = currentVertIndex
						vertex = evaluatedSubMeshData.vertices[currentVertIndex]

						parsedSubMesh.vertexPosList[currentVertIndex] = vertex.co
						parsedSubMesh.normalList[currentVertIndex] = loop.normal
						parsedSubMesh.tangentList[currentVertIndex] = _pack_loop_tangent(loop)

						if meshHasColor:
							parsedSubMesh.colorList[currentVertIndex] = cornerColors[loop.index]

						if parsedMesh.bufferHasWeight:
							(
								weightList8,
								weightIndicesList8,
								extraWeightList8,
								extraWeightIndicesList8,
								secondaryWeightList8,
								secondaryWeightIndicesList8,
							) = _get_vertex_weights(vertex)

							parsedSubMesh.weightList[currentVertIndex] = weightList8
							parsedSubMesh.weightIndicesList[currentVertIndex] = weightIndicesList8
							parsedSubMesh.extraWeightList[currentVertIndex] = extraWeightList8
							parsedSubMesh.extraWeightIndicesList[currentVertIndex] = extraWeightIndicesList8

							if parsedMesh.bufferHasSecondaryWeight:
								parsedSubMesh.secondaryWeightList[currentVertIndex] = secondaryWeightList8
								parsedSubMesh.secondaryWeightIndicesList[currentVertIndex] = secondaryWeightIndicesList8

					if legacyVertexCount > MAX_VERTICES_EXTENDED:
						addErrorToDict(errorDict, "MaxVerticesExceeded", rawsubmesh.name)

					if legacyVertexCount > MAX_VERTICES:
						parsedMesh.bufferHasIntFaces = True
						raiseWarning(
							f"{rawsubmesh.name} exceeded the standard limit of {str(MAX_VERTICES)} vertices. "
							f"Enabling extended vertex limit of {str(MAX_VERTICES_EXTENDED)}."
						)

					if len(usedOriginalVertexIndices) != legacyVertexCount:
						addErrorToDict(errorDict, "LooseVerticesOnSubMesh", rawsubmesh.name)

					vertexCount += legacyVertexCount
					faceCount += len(parsedSubMesh.faceList)

					print(
						f"Legacy vertex export on {rawsubmesh.name}: "
						f"{legacyVertexCount} exported vertices"
					)

				if unweightedVertexIndices:
					raiseWarning(f"{rawsubmesh.name}: {len(unweightedVertexIndices)} vertices have no bone weight of at least 0.002 and were bound fully to the first weighted bone ({parsedMesh.skeleton.weightedBones[0] if parsedMesh.skeleton != None and parsedMesh.skeleton.weightedBones else 'bone index 0'}). Weight paint them if they should follow another bone.")
					showWarningMessage = True

				# Preserve generic source-row provenance from the CURRENT evaluated
				# Blender mesh. Game-specific blendshape handlers may use this to
				# recognize rows created by loop/attribute splitting.
				parsedSubMesh.blendShapeSourceVertexIndexList = [
					int(value) for value in outSourceVertexIndices
				]
				parsedSubMesh.blendShapeSourceVertexCount = int(
					len(evaluatedSubMeshData.vertices)
				)
				parsedSubMesh.blendShapeSplitLoopVertices = bool(splitLoopVertices)

				parsedSubMesh.blendShapeList = (
					_build_blend_shape_entries_for_export(
						rawsubmesh,
						outSourceVertexIndices,
						subMeshWorldMatrix,
						gameName,
						evaluatedSubMeshData,
						exportShapeKeys=blendShapeExportEnabled,
						# Keep-normals payloads store each key's own normals.
						exportNormals=(
							parsedSubMesh.normalList
							if gameName in BLEND_SHAPE_MODE_GAMES
							and options.get("blendShapeExportMode") == -1
							else None
						),
						surfaceTurn=options.get("shapeKeyNormalTurn") == "SURFACE",
					)
				)
				if gameName == "MHWILDS":
					parsedSubMesh.normalGroupList = (
						_mhwilds_read_point_int_attribute(
							evaluatedSubMeshData,
							MHWILDS_NORMAL_GROUP_ATTRIBUTE,
							outSourceVertexIndices,
						)
					)
					parsedSubMesh.normalPivotGroupList = (
						_mhwilds_read_point_int_attribute(
							evaluatedSubMeshData,
							MHWILDS_NORMAL_PIVOT_ATTRIBUTE,
							outSourceVertexIndices,
						)
					)
					parsedSubMesh.normalPivot0List = (
						_mhwilds_read_point_int_attribute(
							evaluatedSubMeshData,
							MHWILDS_NORMAL_PIVOT0_ATTRIBUTE,
							outSourceVertexIndices,
						)
					)
					parsedSubMesh.normalPivot255List = (
						_mhwilds_read_point_int_attribute(
							evaluatedSubMeshData,
							MHWILDS_NORMAL_PIVOT255_ATTRIBUTE,
							outSourceVertexIndices,
						)
					)
				visconGroup.subMeshList.append(parsedSubMesh)
				
				#End submesh
			parsedLODLevel.visconGroupList.append(visconGroup)
			#End viscon
		if "+ Shadow LOD" in lod.name:
			parsedMesh.shadowMeshLinkedLODList.append(parsedLODLevel)
			print(f"Shadow LOD {str(len(parsedMesh.shadowMeshLinkedLODList))} linked to Main Mesh LOD {str(lodIndex)}")
		parsedMesh.mainMeshLODList.append(parsedLODLevel)
		isFirstLOD = False
		#End LOD
		
	
	meshDataEndTime = time.time()
	meshDataExportTime =  meshDataEndTime - meshDataStartTime
	
	print(f"Gathering mesh data took {timeFormat%(meshDataExportTime * 1000)} ms.")
	
	#TODO Calculate bounding boxes
		
	#print(parsedMesh.materialNameList)
	#Get weights for meshes and calculate bone bounding boxes
	progress_stage("Building weights and bounding boxes", 75)
	weightStartTime = time.time()
	if armatureObj != None:
		print(f"Generating bone remap dictionary took {timeFormat%(boneRemapTime * 1000)} ms.")
		boneBBoxDict = dict()
		for boneName in parsedMesh.skeleton.weightedBones:
			vecList = boneVertDict[boneName]
			#print(boneName)
			
			bonePos = exportArmatureData.bones[boneName].head_local
			#print(bonePos)
			
			#Get position relative to bone head
			if len(vecList) > 0:
				minVec = Vector((min([pos[0] for pos in vecList]),min([pos[1] for pos in vecList]),min([pos[2] for pos in vecList]))) - bonePos
				maxVec = Vector((max([pos[0] for pos in vecList]),max([pos[1] for pos in vecList]),max([pos[2] for pos in vecList]))) - bonePos
			else:
				raiseWarning(f"{boneName} has zero weight vertex groups assigned.")
				minVec = Vector((0.0,0.0,0.0))
				maxVec = Vector((0.01,0.01,0.01))
			#print(minVec)
			#print(maxVec)
			#boneVertDict[boneName] =
			boneBBoxDict[boneName] = {"min":minVec,"max":maxVec}
			
		if parsedMesh.bufferHasSecondaryWeight and len(parsedMesh.skeleton.boneList) > 1:
			#DD2, mark all bones as secondary weight if at least one bone is
			for bone in parsedMesh.skeleton.boneList[1::]:
				bone.useSecondaryWeight = 1
		#Assign bounding boxes to bones
		for bone in parsedMesh.skeleton.boneList:
			
			#Check if using DD2 secondary weight
			#if bone.boneName in shapeKeyBoneSet:
				#bone.useSecondaryWeight = 1
			if bone.boneName in boneBBoxDict:
				if options["exportBoundingBoxes"] and bone.boneName in importedBoneBoundingBoxes:
					bone.boundingBox = importedBoneBoundingBoxes[bone.boneName]
				else:
					bone.boundingBox = AABB()
					bone.boundingBox.min.x =  boneBBoxDict[bone.boneName]["min"][0]
					bone.boundingBox.min.y =  boneBBoxDict[bone.boneName]["min"][1]
					bone.boundingBox.min.z =  boneBBoxDict[bone.boneName]["min"][2]
					bone.boundingBox.max.x =  boneBBoxDict[bone.boneName]["max"][0]
					bone.boundingBox.max.y =  boneBBoxDict[bone.boneName]["max"][1]
					bone.boundingBox.max.z =  boneBBoxDict[bone.boneName]["max"][2]
		weightEndTime = time.time()
		weightExportTime =  weightEndTime - weightStartTime
		print(f"Building bone bounding boxes took {timeFormat%(weightExportTime * 1000)} ms.")
		
	#Generate mesh bounding box and bounding sphere from lowest quality LOD level
	meshBBoxStartTime = time.time()
	vertArrayList = []
	for group in parsedMesh.mainMeshLODList[-1].visconGroupList:
		vertArrayList.extend([submesh.vertexPosList for submesh in group.subMeshList])
	#print(vertArrayList)
	if vertArrayList != []:
		fullVertArray = np.vstack(vertArrayList)
		if parsedMesh.boundingSphere == None:
			center,radius = bounding_sphere_ritter(fullVertArray)
			parsedMesh.boundingSphere = Sphere()
			parsedMesh.boundingSphere.x = center[0]
			parsedMesh.boundingSphere.y = center[1]
			parsedMesh.boundingSphere.z = center[2]
			parsedMesh.boundingSphere.r = radius
			#print(center)
			#print(radius)
		if parsedMesh.boundingBox == None:
			minVec = Vector((min([pos[0] for pos in fullVertArray]),min([pos[1] for pos in fullVertArray]),min([pos[2] for pos in fullVertArray])))
			maxVec = Vector((max([pos[0] for pos in fullVertArray]),max([pos[1] for pos in fullVertArray]),max([pos[2] for pos in fullVertArray])))
			parsedMesh.boundingBox = AABB()
			parsedMesh.boundingBox.min.x =  minVec[0]
			parsedMesh.boundingBox.min.y =  minVec[1]
			parsedMesh.boundingBox.min.z =  minVec[2]
			parsedMesh.boundingBox.max.x =  maxVec[0]
			parsedMesh.boundingBox.max.y =  maxVec[1]
			parsedMesh.boundingBox.max.z =  maxVec[2]
	meshBBoxEndTime = time.time()
	meshBBoxTime =  meshBBoxEndTime - meshBBoxStartTime
	print(f"Calculating mesh bounding sphere and bounding box took {timeFormat%(meshBBoxTime * 1000)} ms.")
	
	if parsedMesh.skeleton != None and parsedMesh.skeleton.weightedBones != None and len(parsedMesh.skeleton.weightedBones) > maxWeightedBones:
		print(f"\nMaximum Weighted Bones Exceeded! {str(len(parsedMesh.skeleton.weightedBones))} / {maxWeightedBones}")
		addErrorToDict(errorDict, "MaxWeightedBonesExceeded", None)
	"""
	if armatureObj != None and len(parsedMesh.skeleton.weightedBones) == 0 and len(parsedMesh.skeleton.boneList) > 0:
		raiseWarning(f"Mesh has armature, but the mesh is not weighted to the bones on the armature.\nWeighting meshes to {parsedMesh.skeleton.boneList[0].boneName} bone.")
		parsedMesh.skeleton.weightedBones.append(parsedMesh.skeleton.boneList[0].boneName)
		parsedMesh.skeleton.boneList[0].boundingBox = parsedMesh.boundingBox
	"""
	#Clear references
	newMeshDataList.clear()
	evaluatedSubMeshData = None
	# The export resource scope removes the clones, their mesh data, the copied
	# armature and the clonedMeshes collection on success or on exceptions.
	deleteCopiedMeshList.clear()
	cloneMeshNameDict.clear()
	#print(remapDict)
	
	if subMeshCount == 0:
		addErrorToDict(errorDict, "NoMeshesInCollection", None)
	
	if errorDict != {}:
		#showErrorMessageBox("Mesh contains errors and can not be exported. Check the console (Window > Toggle System Console) for info on how to fix it.")
		printErrorDict(errorDict)
		
		showREMeshErrorWindow(targetCollection.name,armatureObj,errorDict)
		return False
	
	if hashedBoneNameDict:#Translate hashed bone names to their original names
		print("Translating hashed bone names...")
		for bone in parsedMesh.skeleton.boneList:
			if bone.boneName in hashedBoneNameDict:
				print(f"Translated {bone.boneName} to {hashedBoneNameDict[bone.boneName]}")
				bone.boneName = hashedBoneNameDict[bone.boneName]
				
				
		for index,boneName in enumerate(parsedMesh.skeleton.weightedBones):
			if boneName in hashedBoneNameDict:
				parsedMesh.skeleton.weightedBones[index] = hashedBoneNameDict[boneName]
		
	
	if originalMaterialTable is not None:
		newMaterials = preserve_table(parsedMesh, originalMaterialTable)
		if newMaterials:
			raiseWarning("New material slots appended; update the matching MDF: " + ", ".join(newMaterials))
			showWarningMessage = True
	for name, reduced in mixedBoneReductions.items():
		raiseWarning(f"{name}: the smallest weights of {reduced} vertices were removed to fit the mixed 8 and 10-bit bone indices. Vertices with bones above 255 hold 6 weights, or 3 on a template that reads 4.")
	for name in sorted(unverifiedMixedMaterials):
		raiseWarning(f"{name}: could not confirm that its MMTR reads mixed 8 and 10-bit bone indices. If it does not, the mesh deforms wrongly on this material.")
		showWarningMessage = True
	weightReductions = [(name, materialWeightLimits[name], count, sum(materialWeightUsage[name].values())) for name, count in materialWeightReductions.items()]
	materialMMTRPaths = getMaterialMMTRPaths(targetCollection)
	for name, limit, reduced, total in weightReductions:
		raiseWarning(f"{name}: limited to {limit} weights per vertex. The smallest weights of {reduced} of {total} vertices were removed." + getEightWeightHint(gameName, *materialMMTRPaths.get(name, ("", ""))))
	for message, serious in getMaterialWeightWarnings(
		gameName, materialMMTRPaths, materialWeightUsage, tenBitRE4=re4SkinWeights if re4SkinWeights in ("6WT", "12WT") else False
	):
		raiseWarning(message)
		showWarningMessage = showWarningMessage or serious
	meshWriteStartTime = time.time()
	progress_stage("Serializing mesh buffers", 90)
	if re4SkinWeights == "12WT" and parsedMesh.bufferHasWeight:
		#The header declares 12 weights, so the extra buffer is written even when no vertex needs it
		parsedMesh.bufferHasExtraWeight = True
	wildsGame = options.get("wildsGame")
	if wildsGame is None:
		wildsGame = targetCollection.get(WILDS_GAME_KEY, "MHWILDS") if targetCollection is not None else "MHWILDS"
	reMesh = ParsedREMeshToREMesh(
		parsedMesh,
		meshVersion,
		normalizeWeights=options.get("normalizeWeights", True),
		wildsAscendance=wildsGame == "MHWA",
		re4SkinWeights="8WT" if re4SkinWeights == "MIXED" else re4SkinWeights,#The mixed layout has the header of a vanilla mesh
	)
	if targetCollection != None:
		reMesh.fileHeader.lodGroupNameHash = int(targetCollection.get("LODGroupNameHash","0"))
	progress_stage("Writing mesh file", 97)
	writeREMesh(reMesh, filePath)
	meshWriteEndTime = time.time()
	meshWriteExportTime =  meshWriteEndTime - meshWriteStartTime
	print(f"Converting to RE Mesh took {timeFormat%(meshWriteExportTime * 1000)} ms.")
	vertexBufferString = ""
	if parsedMesh.bufferHasPosition:
		vertexBufferString += "[Position] "
	if parsedMesh.bufferHasNorTan:
		vertexBufferString += "[Normals] "
		
	if parsedMesh.bufferHasUV:
		vertexBufferString += "[UV1] "
		
	if parsedMesh.bufferHasUV2:
		vertexBufferString += "[UV2] "
	if getattr(parsedMesh, "bufferHasUV3", False):
		vertexBufferString += "[UV3] "
		
	if parsedMesh.bufferHasWeight:
		vertexBufferString += "[Weight] "
	if parsedMesh.bufferHasColor:
		vertexBufferString += "[Color] " 
	if parsedMesh.bufferHasExtraWeight:
		vertexBufferString += "[Extra Weight] " 
	
	meshExportEndTime = time.time()
	meshExportTime =  meshExportEndTime - meshExportStartTime
	print(f"Mesh export finished in {timeFormat%(meshExportTime * 1000)} ms.")
	
	print("\nMesh Info:")
	print(f"Mesh Count: {str(subMeshCount)}")
	print(f"Vertex Count: {str(vertexCount)}")
	print(f"Face Count: {str(faceCount)}")
	print(f"Vertex Buffer Format: {vertexBufferString}")
	if parsedMesh.skeleton != None:
		print(f"Armature Bone Count: {str(len(parsedMesh.skeleton.boneList))}")
		print(f"Weighted Bone Count: {str(len(parsedMesh.skeleton.weightedBones))} / {maxWeightedBones}")
	print(f"Materials ({str(len(parsedMesh.materialNameList))}):")
	for materialName in parsedMesh.materialNameList:
		print(materialName)
	popupLines = []
	if weightReductions:
		if weightReductionLog is None:
			popupLines += getWeightReductionLines(weightReductions)
		else:
			weightReductionLog.extend(weightReductions)
	if showWarningMessage:
		popupLines.append("Warnings occured during export. Check Window > Toggle System Console for details.")
	if popupLines and not bpy.app.background:
		showMessageBox("\n".join(popupLines),title = "Mesh Export Warning", icon = "ERROR" if showWarningMessage else "INFO")
	print("\033[92m__________________________________\nRE Mesh export finished.\033[0m")
	return True	
	