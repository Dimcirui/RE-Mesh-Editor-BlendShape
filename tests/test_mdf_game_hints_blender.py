"""Exercise the MDF list rows and detail panels in a factory Blender session."""
import importlib
import json
from pathlib import Path
import re
import sys

import addon_utils
import bpy

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root.parent))
addon_utils.enable(root.name, default_set=True)
profiles = importlib.import_module(root.name + ".modules.mdf.re_mdf_param_profiles")
i18n = importlib.import_module(root.name + ".modules.i18n")
assert Path(profiles.__file__).resolve().is_relative_to(root)


class Layout:
    def __init__(self):
        self.lines = []

    def box(self):
        return self

    def column(self, **kwargs):
        return self

    def label(self, text, **kwargs):
        self.lines.append(text)


def details(matched, field, texture=False):
    layout = Layout()
    draw = profiles.drawTextureDetails if texture else profiles.drawParamDetails
    draw(layout, bpy.context, matched, field)
    return "".join("".join(layout.lines).split())


def main():
    profiles.reloadProfiles()
    i18n.set_language("ZH")
    cover = "MaterialShader/Master/Env_Default_CoverMaterial.mmtr"
    mask = "HeightMap_CoverMat"
    name = "CoverMat_HeightMask_Min"
    entry = profiles.matchProfile("RE9", [name], cover)
    assert entry and "高度" in entry.summary(name), "Missing cover height control"
    assert "高度" in entry.textureSummary(mask)
    missing = profiles.matchProfile("RE4", [name], cover)
    assert not missing or not missing.hint("parameter", name)
    env = profiles.matchProfile("RE4", ["Roughness"], "_Chainsaw/MasterMaterial/Master/Env_Default.mmtr")
    assert "粗糙度" in env.summary("Roughness")
    assert "常用范围" in details(env, "Roughness")
    i18n.set_language("EN")
    assert "height" in entry.summary(name).lower()
    assert "height" in details(entry, mask, True).lower()
    assert "Usualrange" in details(env, "Roughness")
    glass = profiles.matchProfile("RE9", ["Alpha"], "@MaterialShader/Master/Glass_RoughTransparent.mmtr.251112994")
    assert "ATOS" in details(glass, "Alpha")
    other = profiles.matchProfile("RE9", ["Alpha"], "Elsewhere/Glass_RoughTransparent.mmtr")
    assert "ATOS" not in details(other, "Alpha")
    assert not other.hint("parameter", "UnusedParameter")
    print("PASS environment, range display and glass path guards")

    detail = profiles.matchProfile("RE4", ["Detail_Fade_StartEnd", "DetailMap_Tiling_Offset"],
                                   "_Chainsaw/MasterMaterial/Master/Character_Detail.mmtr")
    fade = details(detail, "Detail_Fade_StartEnd")
    assert "[x]" in fade and "[y]" in fade and "Usualrange" in fade, fade
    tiling = details(detail, "DetailMap_Tiling_Offset")
    assert "tilingU" in tiling and "offsetV" in tiling, tiling
    assert "Preservetheoriginalbluechannel" in details(detail, "NormalRoughnessMap", True)
    i18n.set_language("ZH")
    assert "起点" in details(detail, "Detail_Fade_StartEnd")
    assert "蓝通道" in details(detail, "NormalRoughnessMap", True)
    print("PASS component names, ranges and packed normal channels")

    floor_slot = "_Texture2DToSample_1"
    floor = profiles.matchProfile("RE4", ["alpha"], "_Chainsaw/UI/ui3100/shader/map_floor.mmtr")
    sight = profiles.matchProfile("RE4", ["alpha"], "_Chainsaw/UI/ui2000/shader/throw_sight.mmtr")
    assert "楼层" in floor.textureSummary(floor_slot)
    assert "地图" in floor.summary("alpha") and "地图" not in sight.summary("alpha")
    assert not sight.hint("texture", floor_slot)
    assert not profiles.matchProfile("RE9", [name], "no_master")
    assert not profiles.matchProfile("RE9", [name], "")
    assert not profiles.matchProfile("RE9", [name.lower()], cover)
    print("PASS shared opacity and template-specific map fields")

    for game, field, slot, token in (
        ("MHWILDS", "TriPlanar_Roughness_Top", "WaveNormalMap", "粗糙度"),
        ("RE4", "Mosquito_FillRate", "FoamMap_1", "蚊群"),
        ("RE9", "PupilOffsetX", "IrisBaseMap", "瞳孔"),
    ):
        profile = profiles.matchProfile(game, [field], "Example.mmtr", [slot])
        assert token in profile.summary(field)
        for lang in ("ZH", "EN"):
            i18n.set_language(lang)
            for is_texture, key in ((True, slot), (False, field)):
                hint = profile.hint("texture" if is_texture else "parameter", key)
                rendered = details(profile, key, is_texture)
                assert "".join(hint["note"][lang.lower()].split()) in rendered, key
        i18n.set_language("ZH")
    print("PASS bilingual surface, effect and eye controls")

    book = json.loads((root / "modules/mdf/game_hints.json").read_text(encoding="utf-8"))
    seen = set()
    for kind, groups in book.items():
        for item in groups:
            assert item["names"] and item["games"]
            assert set(item["games"]) <= {"MHWILDS", "RE4", "RE9"}
            for part in ("label", "note"):
                assert not re.search(r"[\u3400-\u9fff]", item[part]["en"]), item
            for game in item["games"]:
                for field in item["names"]:
                    key = (kind, game, field)
                    assert key not in seen, key
                    seen.add(key)
                    for lang in ("zh", "en"):
                        for part in ("label", "note"):
                            assert item[part][lang].strip(), (key, lang)
                    assert profiles._gameHints[game][kind][field] == item
    print("PASS bilingual game entries and aliases")

    obj = bpy.data.objects.new("Texture only", None)
    try:
        source = obj.re_mdf_material
        source.gameName = "RE9"
        source.mmtrPath = cover
        slot = source.textureBindingList_items.add()
        slot.textureType = mask
        found = profiles.profileForMaterial(source, bpy.context)
        assert found and found.textureSummary(mask)
        slot.textureType = "UnknownMap"
        stale = profiles.profileForMaterial(source, bpy.context)
        assert not stale or not stale.textureSummary("UnknownMap")
        assert source.mmtrPath == cover and not source.propertyList_items
    finally:
        bpy.data.objects.remove(obj)
    print("PASS texture-only material and texture change")

    i18n.set_language("EN")
    for master, slots in (
        ("Env_Default_Proxy", ["BaseDielectricMap", "NormalRoughnessCavityMap", "OcclusionMap"]),
        ("Env_SpeedTree_Shadow", ["BaseAlphaMap", "NormalRoughnessTranslucencyMap"]),
    ):
        path = "_Chainsaw/MasterMaterial/Master/" + master + ".mmtr"
        assert not profiles.matchProfile("RE4", [], path, ["UnknownMap"])
        entry = profiles.matchProfile("RE4", [], path, iter(slots))
        assert entry, master
        for slot in slots:
            assert entry.textureSummary(slot), slot
            assert "Purposeunknown" not in details(entry, slot, True)
        assert not profiles.matchProfile("RE4", [], path, ["UnknownMap"])
    print("PASS texture dictionaries without material parameters")

    saved = profiles._loadGameHints
    try:
        profiles._loadGameHints = lambda: {}
        profiles.reloadProfiles()
        assert profiles.matchProfile("MHWILDS", ["ColorParam"]).summary("ColorParam")
        assert profiles.matchProfile("RE9", ["Ignore_AlphaMap"], "MaterialShader/Master/Ch_Default.mmtr").hints
    finally:
        profiles._loadGameHints = saved
        profiles.reloadProfiles()
    assert profiles.matchProfile("RE9", [name], cover).summary(name)
    print("PASS reload and dictionary fallback")


main()
