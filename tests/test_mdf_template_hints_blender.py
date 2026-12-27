"""Run in factory Blender. Use the local checkout, including the real panel drawing helpers."""
import importlib
import json
from pathlib import Path
import sys

import addon_utils
import bpy

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root.parent))
addon_utils.enable(root.name, default_set=True)
profiles = importlib.import_module(root.name + ".modules.mdf.re_mdf_param_profiles")
i18n = importlib.import_module(root.name + ".modules.i18n")
assert Path(profiles.__file__).resolve().is_relative_to(root)
groups = json.loads((root / "modules/mdf/template_hints.json").read_text(encoding="utf-8"))


class Layout:
    def __init__(self):
        self.lines = []

    def box(self):
        return self

    def column(self, **kwargs):
        return self

    def label(self, text, **kwargs):
        assert isinstance(text, str)
        self.lines.append(text)


def details(matched, name, texture=False):
    layout = Layout()
    draw = profiles.drawTextureDetails if texture else profiles.drawParamDetails
    draw(layout, bpy.context, matched, name)
    return " ".join(layout.lines)


def compact(text):
    return "".join(text.split())


def main():
    profiles.reloadProfiles()
    uv = "OcclusionMap_UseSecondaryUV"
    acot = "AlphaCavityOcclusionTranslucentMap"
    raw = r"@natives\STM\MaterialShader\Master\Ch_Default.mmtr.251112994"
    owner = bpy.data.objects.new("MDF profile fixture", None)
    try:
        material = owner.re_mdf_material
        material.gameName = "RE9"
        material.mmtrPath = raw
        item = material.propertyList_items.add()
        item.prop_name = uv
        item.data_type = "FLOAT"
        item.float_value = 0.5
        slot = material.textureBindingList_items.add()
        slot.textureType = acot
        before = (material.mmtrPath, item.float_value, slot.textureType)
        base = profiles.profileForMaterial(material, bpy.context)
        assert base is profiles.matchProfile("RE9", [uv], "materialshader/master/CH_DEFAULT.mmtr")
        for lang in ("zh", "en"):
            i18n.set_language(lang.upper())
            assert "ACOT" in details(base, acot, True)
            for group in groups:
                for master in group["masters"]:
                    matched = profiles.matchProfile(group["game"], group.get("parameter", {}), master)
                    for kind in ("parameter", "texture"):
                        texture = kind == "texture"
                        for name, hint in group.get(kind, {}).items():
                            label = (matched.textureSummary if texture else matched.summary)(name)
                            assert label == hint["label"][lang], (master, name, label)
                            body = details(matched, name, texture)
                            assert compact(body) == compact(label + hint["note"][lang]), (master, name, lang, body)
        assert (material.mmtrPath, item.float_value, slot.textureType) == before
    finally:
        bpy.data.objects.remove(owner)
    print("PASS bilingual list rows, detail panels and material properties")
    for game, path in (("RE4", raw), ("RE9", "X/Ch_Default.mmtr"), ("RE9", raw + ".backup"), ("RE9", None), ("", raw)):
        other = profiles.matchProfile(game, [uv], path)
        assert not other or not other.hints, (game, path)
    assert "SCOT.R" not in details(base, "Ignore_AlphaMap")
    skin = profiles.matchProfile("RE9", [], "@MaterialShader/Master/Ch_Skin_Detail_Record_Wet_Burnt.mmtr")
    assert "SCOT.R" in details(skin, "Ignore_AlphaMap")
    generic = profiles.matchProfile("RE9", ["ColorParam"])
    assert "General guidance" in details(generic, "ColorParam")
    assert "General guidance" in details(generic, "BaseDielectricMap", True)
    assert not profiles.matchProfile("RE9", ["NotAProperty"], "other.mmtr")
    assert profiles._formatRange(0, None) == "≥ 0"
    assert profiles._formatRange(None, 2) == "≤ 2"
    assert profiles._formatRange(-1, 1) == "-1 – 1"
    assert not profiles._formatRange(None, None)
    profiles.reloadProfiles()
    fresh = profiles.matchProfile("RE9", [uv], raw)
    assert fresh is not base and fresh.summary(uv) == base.summary(uv)
    print("PASS path and game guards, fallbacks, ranges and reload")
    wilds = profiles.matchProfile("MHWILDS", ["RoughnessParam", "AlphaAdjust"])
    for lang, sample in (("ZH", "粗糙度"), ("EN", "roughness")):
        i18n.set_language(lang)
        note = details(wilds, "RoughnessParam")
        assert sample in note.lower() and "NRRO" in note, (lang, note)
        for group in wilds.profiles[0]["groups"]:
            for prop in group["params"]:
                assert prop["kind"] in ("float", "color", "vec", "bool"), prop["param"]
                if "note" in prop:
                    assert all(prop["note"][key] for key in ("zh", "en")), prop["param"]
    print("PASS shared Wilds field types and languages")


main()
