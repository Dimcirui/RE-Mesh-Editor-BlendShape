"""How many skin weights a master material (MMTR) reads.

mmtr_weight_limits.json lists the vanilla templates of RE4, RE9, MH Wilds and
Onimusha WotS by weight count. Other templates, and mod files that replace a
vanilla one, are read from disk (mmtr_reader.py): from the natives folder of the
imported MDF, the mod directory, the chunk paths of the game and the packages
next to the first two. A template that is neither listed nor found gives no answer.

A template reads the first N weights of a vertex and normalizes them again, or
gives the last one the remainder, so the exporter writes weights largest first
(as vanilla meshes do) and only the smallest ones are lost.
"""
import glob
import json
import os

import bpy

from ..gen_functions import resolveLinuxPath, splitNativesPath
from .mmtr_reader import readWeightCount

NATIVES_ROOT_KEY = "~NATIVESROOT"  # on MDF collections: natives folder of the imported file

# File versions per game, so a folder of another game is not mistaken for this one
MMTR_VERSIONS = {
	"RE4": ("221007879",),
	"RE9": ("251112994",),
	"MHWILDS": ("240906211", "250206176"),
	"ONIWOTS": ("260605155", "260213795"),
}

_table = None
_lookups = {}  # (game, template path, own natives folder) -> (weights, is vanilla)
_files = {}  # file path -> (modification time, size, weights)


def _load():
	"""{game: {vanilla template path: weights}}"""
	global _table
	if _table is None:
		with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "mmtr_weight_limits.json"), "r", encoding="utf-8") as file:
			data = json.load(file)
		_table = {
			game: {path: int(count) for count, paths in groups.items() for path in paths}
			for game, groups in data.items()
		}
	return _table


def forgetLookups():
	"""Search the disk again on the next lookup. Unchanged files are not read twice."""
	_lookups.clear()


def _readFile(path):
	info = os.stat(path)
	known = _files.get(path)
	if known is None or known[:2] != (info.st_mtime_ns, info.st_size):
		known = _files[path] = (info.st_mtime_ns, info.st_size, readWeightCount(path))
	return known[2]


def _findFile(gameName, relativePath, root):
	base = os.path.join(root, *relativePath.split("/"))
	versions = MMTR_VERSIONS.get(gameName)
	if versions is None:
		return next(iter(sorted(glob.glob(glob.escape(base) + ".*"), reverse=True)), None)
	for version in versions:
		path = f"{base}.{version}"
		if os.name != "nt":
			path = resolveLinuxPath(path)
		if path and os.path.isfile(path):
			return path
	return None


def _modRoots(ownRoot):
	"""Natives folders that may hold mod templates, the one of the MDF first."""
	roots = [ownRoot] if ownRoot else []
	modDirectory = bpy.path.abspath(bpy.context.scene.re_mdf_toolpanel.modDirectory)
	if modDirectory:
		split = splitNativesPath(modDirectory)
		roots.append(split[0] if split else os.path.join(modDirectory, "natives", "STM"))
	return roots


def _siblingRoots(roots):
	"""Natives folders of the packages next to the given ones: a mod often ships its templates
	in one package and the meshes that use them in another."""
	siblings = []
	for root in roots:
		packages = os.path.dirname(os.path.dirname(os.path.dirname(os.path.normpath(root))))
		siblings += sorted(glob.glob(os.path.join(glob.escape(packages), "*", "[nN][aA][tT][iI][vV][eE][sS]", os.path.basename(os.path.normpath(root)))))
	return siblings


def _chunkRoots(gameName):
	from ..mdf.blender_re_mesh_mdf import ADDON_NAME, getChunkPathList  # imported here, the MDF modules import this one
	return getChunkPathList(gameName) if ADDON_NAME in bpy.context.preferences.addons else []


def _lookUp(gameName, relativePath, ownRoot):
	listed = _load().get(gameName, {}).get(relativePath)
	if not relativePath or ".." in relativePath.split("/") or os.path.isabs(relativePath) or ":" in relativePath:
		return None, False
	try:
		chunkRoots = _chunkRoots(gameName)
		known = {os.path.normcase(os.path.normpath(root)) for root in chunkRoots}
		roots = _modRoots(ownRoot)
		if listed is not None:
			# Only a mod replaces a listed template; extracted game files need no reading
			roots = [root for root in roots if os.path.normcase(os.path.normpath(root)) not in known]
		else:
			roots = roots + chunkRoots + _siblingRoots(roots)
		for root in roots:
			path = _findFile(gameName, relativePath, root)
			if path is None:
				continue
			weights = _readFile(path)
			return weights, listed is not None and weights == listed
	except OSError as error:
		print(f"Could not read the master material {relativePath}: {error}")
	return listed, listed is not None


def _find(gameName, mmtrPath, ownRoot=""):
	# A leading @ marks a streamed file (RE9 uses it on template paths); it is not part of the name
	path = str(mmtrPath).replace("\\", "/").lower().lstrip("@")
	key = (gameName, path, ownRoot)
	if key not in _lookups:
		_lookups[key] = _lookUp(*key)
	return _lookups[key]


def getMMTRWeightLimit(gameName, mmtrPath, ownRoot=""):
	"""Weights per vertex the template reads, or None when it is unknown."""
	return _find(gameName, mmtrPath, ownRoot)[0]


def getMaterialNativesRoot(materialObj):
	"""Natives folder the MDF of the material was imported from, or an empty string."""
	return next((c[NATIVES_ROOT_KEY] for c in materialObj.users_collection if c.get(NATIVES_ROOT_KEY)), "")


def _is_mdf(collection):
	return collection.get("~TYPE") == "RE_MDF_COLLECTION"


def findMeshMDFCollection(meshCollection):
	"""The MDF collection that belongs to a mesh collection: same file name, or
	the only MDF collection next to it."""
	if meshCollection is None:
		return None
	stem = meshCollection.name.split(".mesh")[0].lower()
	mdfs = [c for c in bpy.data.collections if _is_mdf(c)]
	sameName = [c for c in mdfs if c.name.split(".mdf2")[0].lower() == stem]
	if len(sameName) == 1:
		return sameName[0]
	for parent in bpy.data.collections:
		if meshCollection.name in parent.children:
			siblings = [c for c in parent.children if _is_mdf(c)]
			if len(siblings) == 1:
				return siblings[0]
	return None


def getMaterialMMTRPaths(meshCollection):
	"""{material name: (MMTR path, natives folder)} from the MDF collection of the mesh."""
	mdf = findMeshMDFCollection(meshCollection)
	if mdf is None:
		return {}
	return {
		obj.re_mdf_material.materialName: (obj.re_mdf_material.mmtrPath, getMaterialNativesRoot(obj))
		for obj in mdf.all_objects
		if obj.get("~TYPE") == "RE_MDF_MATERIAL"
	}


def getMaterialWeightLimits(gameName, meshCollection, mode="MATERIAL"):
	"""{material name: most weights per vertex to export}. Materials without a limit are left out.

	mode: MATERIAL follows the Weight Limit setting of each MDF material, AUTO uses what
	the templates read for all of them, NONE limits nothing."""
	mdf = findMeshMDFCollection(meshCollection) if mode != "NONE" else None
	limits = {}
	for obj in mdf.all_objects if mdf is not None else ():
		if obj.get("~TYPE") != "RE_MDF_MATERIAL":
			continue
		material = obj.re_mdf_material
		setting = material.weightLimitMode if mode == "MATERIAL" else "AUTO"
		if setting == "MANUAL":
			limits[material.materialName] = material.weightLimitCount
		elif setting == "AUTO" and material.mmtrPath:
			limit = getMMTRWeightLimit(gameName, material.mmtrPath, getMaterialNativesRoot(obj))
			if limit is not None:
				limits[material.materialName] = limit
	return limits


def getEightWeightHint(gameName, mmtrPath, ownRoot=""):
	"""Sentence that names the 8 weight variant of a template, empty when there is none."""
	alternative = mmtrPath[:-len(".mmtr")] + "_8weight.mmtr"
	limit = getMMTRWeightLimit(gameName, mmtrPath, ownRoot) if mmtrPath else None
	if limit is None or limit >= 8 or not getMMTRWeightLimit(gameName, alternative, ownRoot):
		return ""
	return f" {alternative.replace(chr(92), '/').rsplit('/', 1)[-1]} reads 8."


def getMaterialWeightWarnings(gameName, mmtrPaths, usage, tenBitRE4=False):
	"""Warnings for {material name: {weights per vertex: vertex count}}.

	Returns (message, serious) pairs; serious ones deform the mesh wrongly."""
	warnings = []
	for materialName, counts in usage.items():
		mmtrPath, ownRoot = mmtrPaths.get(materialName, ("", ""))
		limit, vanilla = _find(gameName, mmtrPath, ownRoot) if mmtrPath else (None, False)
		if limit is None:
			continue
		templateName = mmtrPath.replace("\\", "/").rsplit("/", 1)[-1]
		if gameName == "RE4":
			# Templates for 6 or 12 weights unpack 10-bit bone indices, the others read bytes. For a mod
			# template with fewer than 5 weights the file does not tell which of the two it does.
			tenBitTemplate = limit in (6, 12)
			if tenBitRE4 and not tenBitTemplate:
				certain = vanilla or limit == 8
				warnings.append((f"{materialName}: {templateName} {'reads' if certain else 'probably reads'} 8-bit bone indices. A mesh exported with 6 or 12 weights deforms wrongly on it. Use a template made for that layout, or export with 8 weights.", certain))
				continue
			if tenBitTemplate and not tenBitRE4:
				warnings.append((f"{materialName}: {templateName} is made for {limit} weights and 10-bit bone indices. A mesh exported with 8 weights deforms wrongly on it. Set Skin Weights to {limit} weights.", True))
				continue
		over = sum(count for weights, count in counts.items() if weights > limit)
		if not over:
			continue
		message = f"{materialName}: {templateName} reads {limit} weight{'' if limit == 1 else 's'} per vertex. {over} of {sum(counts.values())} vertices have more; the game drops their smallest weights."
		warnings.append((message + getEightWeightHint(gameName, mmtrPath, ownRoot), False))
	return warnings
