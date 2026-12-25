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

	re4 = profiles.matchProfile("RE4", ["LIL_Auto_LightDir", "LIL_ShadowStrength", "BaseColor"])
	assert re4 is not None and re4.main["id"] == "liltoon_v2", re4.main and re4.main["id"]
	assert "wilds_common" not in [p["id"] for p in re4.profiles]
	print("PASS RE4 profiles keep the game's own main profile", flush=True)

	# vanilla RE4 masters are matched by their mmtr path
	assert profiles.normalizeMaster("@_Chainsaw\\MasterMaterial\\Master\\Character_Default.mmtr.1") == "_chainsaw/mastermaterial/master/character_default.mmtr"
	vanilla = profiles.matchProfile("RE4", ["BaseColor", "Roughness"], "_Chainsaw/MasterMaterial/Master/Character_Default.mmtr")
	assert vanilla is not None and vanilla.main["id"] == "auto_character_default", vanilla.main and vanilla.main["id"]
	other_master = profiles.matchProfile("RE4", ["BaseColor", "Roughness"], "_Chainsaw/MasterMaterial/Master/Nothing.mmtr")
	assert other_master is None or other_master.main is None or other_master.main["id"] != "auto_character_default"
	print("PASS vanilla RE4 masters match by mmtr path", flush=True)

	# RE4 texture slots come from the shared dictionary, on vanilla and custom masters
	for matched in (vanilla, re4):
		assert [c["channel"] for c in matched.texture("AlphaTranslucentOcclusionCavityMap")["channels"]] == ["R", "G", "B", "A"]
		assert "NRMR" in matched.textureSummary("NormalRoughnessMap") and matched.textureSummary("MaskMap")
	common = next(p for p in profiles.profilesForGame("RE4") if p["id"] == "re4_common")
	for item in common["textures"]:
		for part in [item["label"], item.get("note")] + [c["label"] for c in item.get("channels", [])]:
			assert part is None or (part["zh"] and part["en"]), item["texture"]
	assert vanilla.main["id"] == "auto_character_default" and "re4_common" not in [p["id"] for p in vanilla.profiles]
	print("PASS RE4 texture slots are described", flush=True)

	# the depth writing translucent lilToon template adds its own parameters and slots
	depthOnly = ["UV_Tiling_Offset", "ShallowColor", "DeepColor", "OcclusionMap_UseSecondaryUV", "DeepColor_Grad", "Alpha",
		"AlphaHiddenThreshold", "RoughTransparent_Blur", "Refraction", "VolumeBlend", "VolumeBlend_Grad", "FakeSphere_Intensity",
		"FakeSphere_UseMeshNormal", "FakeSphereBaseAlphaMap_Intensity"]
	lil = ["LIL_Auto_LightDir", "LIL_ShadowStrength", "BaseColor"]
	depth = profiles.matchProfile("RE4", lil + depthOnly, "_Chainsaw/MasterMaterial/Dimcirui/RE4_lilToon2_TransparentDepth.mmtr")
	assert [p["id"] for p in depth.profiles] == ["liltoon_v2", "liltoon_v2_transparent_depth", "re4_driven"], [p["id"] for p in depth.profiles]
	for name in depthOnly:
		assert [e[0]["id"] for e in depth.entries(name)] == ["liltoon_v2_transparent_depth"], name
	assert depth.texture("AlphaTranslucentOcclusionCavityMap")["channels"][0]["label"]["en"].startswith("Opacity")
	assert depth.texture("FakeSphereMap") and depth.texture("FakeSphereBaseAlphaMap")
	assert "liltoon_v2_transparent_depth" not in [p["id"] for p in re4.profiles]
	assert re4.texture("AlphaTranslucentOcclusionCavityMap")["channels"][0]["label"]["en"] == "Alpha test"
	dissolve = profiles.matchProfile("RE4", lil + ["Dissolve_Rate", "Dissolve_Flag"])
	assert "re4_dissolve" in [p["id"] for p in dissolve.profiles] and dissolve.entries("Dissolve_Rate") and dissolve.entries("LIL_Auto_LightDir")
	print("PASS RE4 lilToon v2 templates are described", flush=True)

	# names unknown to a game borrow meanings from the other games
	re9 = profiles.matchProfile("RE9", ["ColorParam", "UnknownParam"])
	assert re9 is not None and re9.entries("ColorParam") and not re9.entries("UnknownParam")
	assert "wilds_common" in [p["id"] for p in re9.borrowed] and re9.textureSummary("BaseDielectricMap")
	saved = i18n.get_language()
	try:
		i18n.set_language("ZH")
		assert re9.title() == "其他映射的同名参数", re9.title()
	finally:
		i18n.set_language(saved)
	assert profiles.matchProfile("RE9", ["NothingKnown"]) is None
	print("PASS same names are described across games", flush=True)
	print("ALL PASSED", flush=True)


main()
