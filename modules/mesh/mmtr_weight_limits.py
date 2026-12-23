"""How many skin weights a master material (MMTR) reads.

mmtr_weight_limits.json lists the vanilla templates of RE4, RE9, MH Wilds and
Onimusha WotS by the number of INDEX components their vertex shaders use;
mmtr_weight_limits_mods.json does the same for mod templates. A template reads the first N weights of a vertex and
normalizes them again, so the exporter writes weights largest first (as vanilla
meshes do) and only the smallest ones are lost. Templates that are not listed
(other mods, UI) give no answer.
"""
import json
import os

import bpy

_table = None


def _load():
	"""{game: {template path: (weights, is vanilla)}}"""
	global _table
	if _table is None:
		_table = {}
		folder = os.path.dirname(os.path.abspath(__file__))
		for fileName, vanilla in (("mmtr_weight_limits_mods.json", False), ("mmtr_weight_limits.json", True)):
			with open(os.path.join(folder, fileName), "r", encoding="utf-8") as file:
				data = json.load(file)
			for game, groups in data.items():
				templates = _table.setdefault(game, {})
				for count, paths in groups.items():
					templates.update((path, (int(count), vanilla)) for path in paths)
	return _table


def _find(gameName, mmtrPath):
	# A leading @ marks a streamed file (RE9 uses it on template paths); it is not part of the name
	path = str(mmtrPath).replace("\\", "/").lower().lstrip("@")
	return _load().get(gameName, {}).get(path, (None, False))


def getMMTRWeightLimit(gameName, mmtrPath):
	"""Weights per vertex the template reads, or None when it is unknown."""
	return _find(gameName, mmtrPath)[0]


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
	"""{material name: MMTR path} from the MDF collection of the mesh."""
	mdf = findMeshMDFCollection(meshCollection)
	if mdf is None:
		return {}
	return {
		obj.re_mdf_material.materialName: obj.re_mdf_material.mmtrPath
		for obj in mdf.all_objects
		if obj.get("~TYPE") == "RE_MDF_MATERIAL"
	}


def getMaterialWeightWarnings(gameName, mmtrPaths, usage, tenBitRE4=False):
	"""Warnings for {material name: {weights per vertex: vertex count}}.

	Returns (message, serious) pairs; serious ones deform the mesh wrongly."""
	warnings = []
	for materialName, counts in usage.items():
		mmtrPath = mmtrPaths.get(materialName)
		limit, vanilla = _find(gameName, mmtrPath) if mmtrPath else (None, False)
		if limit is None:
			continue
		templateName = mmtrPath.replace("\\", "/").rsplit("/", 1)[-1]
		if tenBitRE4 and not vanilla:
			continue  # a mod template may have been rebuilt for that layout
		if tenBitRE4:
			warnings.append((f"{materialName}: {templateName} is a vanilla RE4 template and reads 8-bit bone indices. A mesh exported with 6 or 12 weights deforms wrongly on it. Use a template made for that layout, or export with 8 weights.", True))
			continue
		over = sum(count for weights, count in counts.items() if weights > limit)
		if not over:
			continue
		message = f"{materialName}: {templateName} reads {limit} weights per vertex. {over} of {sum(counts.values())} vertices have more; the game drops their smallest weights."
		alternative = mmtrPath[:-len(".mmtr")] + "_8weight.mmtr"
		if limit < 8 and getMMTRWeightLimit(gameName, alternative):
			message += f" {alternative.replace(chr(92), '/').rsplit('/', 1)[-1]} reads 8."
		warnings.append((message, False))
	return warnings
