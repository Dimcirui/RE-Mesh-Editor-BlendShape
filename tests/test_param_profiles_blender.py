"""Parameter meaning profiles: the Wilds shared dictionary and its precedence.

Run with Blender --background --factory-startup --python-exit-code 1 --python
tests/test_param_profiles_blender.py.
"""
import importlib
from pathlib import Path
import sys

import addon_utils


def main():
	repo = Path(__file__).resolve().parents[1]
	sys.path.insert(0, str(repo.parent))
	addon_utils.enable(repo.name, default_set=True)
	profiles = importlib.import_module(repo.name + ".modules.mdf.re_mdf_param_profiles")
	i18n = importlib.import_module(repo.name + ".modules.i18n")
	profiles.reloadProfiles()

	equip = ["ColorParam", "RoughnessParam", "MetalParam", "Use_R", "Detail_Color_R", "Blend_A", "VFX_Param1", "OPT_MODE_Detail_Metal_R"]
	matched = profiles.matchProfile("MHWILDS", equip)
	assert matched is not None and [p["id"] for p in matched.profiles] == ["wilds_common"]
	assert matched.entries("ColorParam") and matched.entries("Detail_Color_R")
	assert not matched.entries("VFX_Param1") and not matched.entries("OPT_MODE_Detail_Metal_R")
	saved = i18n.get_language()
	try:
		i18n.set_language("ZH")
		assert matched.summary("ColorParam") == "表面 · 底色乘数", matched.summary("ColorParam")
		assert matched.title() == "荒野通用参数"
		i18n.set_language("EN")
		assert matched.summary("RoughnessParam") == "Surface · Roughness"
	finally:
		i18n.set_language(saved)
	print("PASS Wilds materials get meanings from the shared dictionary by parameter name", flush=True)

	# a master that shares only some names still gets those
	other = profiles.matchProfile("MHWILDS", ["ColorParam", "UnknownParam"])
	assert other is not None and other.entries("ColorParam") and not other.entries("UnknownParam")
	assert profiles.matchProfile("MHWILDS", ["NothingKnown"]) is None
	print("PASS other masters get the shared names, unknown materials get nothing", flush=True)

	# skin and hair masters
	hair = profiles.matchProfile("MHWILDS", ["ColorParam", "LightDirection", "Primaly_Anisotropy", "DeepShadowColor", "AddColorUV", "NormalBlendParam"])
	saved = i18n.get_language()
	try:
		i18n.set_language("ZH")
		assert hair.summary("LightDirection") == "头发高光 · 高光光向", hair.summary("LightDirection")
		assert hair.summary("AddColorUV") == "皮肤 · 肤色取色坐标", hair.summary("AddColorUV")
		assert hair.entries("DeepShadowColor") and hair.entries("NormalBlendParam")
	finally:
		i18n.set_language(saved)
	print("PASS SkinEdit and hair parameters are described", flush=True)

	# texture slots
	saved = i18n.get_language()
	try:
		i18n.set_language("ZH")
		assert hair.textureSummary("HairFlowMap") == "发丝走向", hair.textureSummary("HairFlowMap")
		nrro = hair.texture("NormalRoughnessOcclusionMap")
		assert [c["channel"] for c in nrro["channels"]] == ["R", "G", "B", "A"]
		assert hair.textureSummary("Detail_NRRH_B") and not hair.textureSummary("GpuWind_MaskMap")
	finally:
		i18n.set_language(saved)
	print("PASS texture slots are described", flush=True)

	fur = profiles.matchProfile("MHWILDS", ["ColorParam", "Fur_Density", "FurKink", "FurAlpha_Contrast"])
	saved = i18n.get_language()
	try:
		i18n.set_language("ZH")
		assert fur.summary("Fur_Density") == "壳层毛皮 · 毛丝密度", fur.summary("Fur_Density")
		assert fur.entries("FurKink") and fur.entries("FurAlpha_Contrast")
	finally:
		i18n.set_language(saved)
	print("PASS shell fur parameters are described", flush=True)

	# a main profile wins over the dictionary for the names it describes
	fake_main = {"format": 1, "id": "main", "label": {"en": "Main"}, "match": {"all": ["ColorParam"]},
				 "groups": [{"id": "g", "label": {"en": "Mine"}, "params": [{"param": "ColorParam", "label": {"en": "Mine"}}]}]}
	game = profiles.profilesForGame("MHWILDS")
	game.append(fake_main)
	profiles._matchCache.clear()
	try:
		both = profiles.matchProfile("MHWILDS", ["ColorParam", "RoughnessParam"])
		assert [p["id"] for p in both.profiles] == ["main", "wilds_common"]
		assert [entry[0]["id"] for entry in both.entries("ColorParam")] == ["main"]
		assert [entry[0]["id"] for entry in both.entries("RoughnessParam")] == ["wilds_common"]
		only_main = profiles.matchProfile("MHWILDS", ["ColorParam"])
		assert [p["id"] for p in only_main.profiles] == ["main"], "dictionary listed without contributing"
	finally:
		game.remove(fake_main)
		profiles._matchCache.clear()
	print("PASS main profiles take precedence; the dictionary fills the rest", flush=True)

	re4 = profiles.matchProfile("RE4", ["LIL_Auto_LightDir", "LIL_Shadow1Border", "BaseColor"])
	assert re4 is not None and "wilds_common" not in [p["id"] for p in re4.profiles]
	print("PASS RE4 profiles are unaffected", flush=True)
	print("ALL PASSED", flush=True)


main()
