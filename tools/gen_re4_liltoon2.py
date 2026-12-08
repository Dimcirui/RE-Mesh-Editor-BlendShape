"""Build the RE4_lilToon2 (v2) parameter profile from the v1 profile re4_liltoon.json.

    python -I gen_re4_liltoon2.py <re4_liltoon.json> <spec_re4.py> <out.json>

spec_re4.py (REE-lilToon lilToon/build/re4/v2) maps each v2 parameter to its v1 source row and lane (V1_SOURCE)
and lists the v1 rows of every v1 lilToon template; v1 items are renamed by that map. A v1 item that names a lane
of a row becomes the v2 scalar; an item on a whole row keeps its component. Items without a v2 parameter are
dropped. v2 regroups the mask textures, so notes that name a v1 texture or mask are dropped; needs_texture is
renamed to the v2 slot.
"""
import ast, copy, json, re, sys

v1Path, specPath, outPath = sys.argv[1:4]
spec = ast.parse(open(specPath, encoding="utf-8").read())
literals = {}
for node in spec.body:
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "V1_SOURCE":
        literals["V1_SOURCE"] = ast.literal_eval(node.value)
v1Source = literals["V1_SOURCE"]
byRowLane = {}
for v2Name, (row, lane) in v1Source.items():
    byRowLane.setdefault((row, lane), []).append(v2Name)

TEXTURE_V2 = {"LIL_Main2nd": "LIL_Main2ndTex", "LIL_Main3rd": "LIL_Main3rdTex", "LIL_MatCapMap": "LIL_MatCapTex",
              "LIL_MatCap2nd": "LIL_MatCap2ndTex", "LIL_EmissiveMap": "LIL_EmissionTex", "LIL_Bump2ndMap": "LIL_Bump2ndTex"}
V1_TEXTURE_NAME = re.compile(r"LIL_(Main2nd|Main3rd|MatCap2nd|MatCapMap|MaskMap|Mask[234]Map|EmissiveMap|Bump2ndMap|Shadow\w*Map|GlitterColorMap|ReflectionColorMap)\b")

def noteNamesV1Texture(note):
    return any(V1_TEXTURE_NAME.search(text) for text in note.values())

v1 = json.load(open(v1Path, encoding="utf-8"))
out = {
    "format": 1,
    "id": "re4_liltoon2",
    "label": {"zh": "lilToon v2（RE4）", "en": "lilToon v2 (RE4)"},
    "source": "Generated from re4_liltoon.json with the v1 -> v2 parameter map of REE-lilToon lilToon/build/re4/v2/spec_re4.py (V1_SOURCE)",
    "priority": 100,
    "match": {"all": ["LIL_Auto_LightDir", "LIL_Shadow1Border"]},
    "enums": v1.get("enums", {}),
    "sections": v1["sections"],
    "groups": [],
    "ignore": ["LIL_Auto_LightDir"],
}
dropped, droppedNotes = [], 0
for group in v1["groups"]:
    newGroup = {k: copy.deepcopy(v) for k, v in group.items() if k != "params"}
    if "note" in newGroup and noteNamesV1Texture(newGroup["note"]):
        del newGroup["note"]; droppedNotes += 1
    if "needs_texture" in newGroup:
        texture = TEXTURE_V2.get(newGroup["needs_texture"])
        if texture: newGroup["needs_texture"] = texture
        else: del newGroup["needs_texture"]
    newGroup["params"] = []
    for item in group["params"]:
        param, component, kind = item["param"], item.get("component"), item["kind"]
        new = copy.deepcopy(item)
        if not param.startswith("LIL_"):
            pass  # native parameter, same name in v2
        elif component and (param, component) in byRowLane:
            new["param"] = byRowLane[(param, component)][0]; del new["component"]
        elif kind == "color" and (param, "rgb") in byRowLane:
            new["param"] = byRowLane[(param, "rgb")][0]
        elif (param, None) in byRowLane:
            new["param"] = byRowLane[(param, None)][0]
        else:
            dropped.append(f"{param}.{component or ''}"); continue
        if "note" in new and noteNamesV1Texture(new["note"]):
            del new["note"]; droppedNotes += 1
        newGroup["params"].append(new)
    if newGroup["params"]:
        out["groups"].append(newGroup)
json.dump(out, open(outPath, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
print("groups", len(out["groups"]), "items", sum(len(g["params"]) for g in out["groups"]), "dropped items", dropped, "dropped notes", droppedNotes)
