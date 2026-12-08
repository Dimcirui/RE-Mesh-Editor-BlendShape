# MDF parameter profiles

One folder per game (`RE4/`, ...), one JSON file per master material. The MDF property list shows the meaning of each parameter from the profile that matches the material, in the language chosen at the top of the RE Mesh sidebar tab.

The files use the material profile format (format 1) of Armor Variant Manager and are copied from it unchanged; its `docs/material_profiles/README.md` describes the fields. Edit them there and copy them back, so both tools read the same text.

`RE4/re4_liltoon2.json` (RE4_lilToon2, the v2 layout) is generated from `re4_liltoon.json` by `tools/gen_re4_liltoon2.py`, which renames each v1 item with the v1 -> v2 map of REE-lilToon (`lilToon/build/re4/v2/spec_re4.py`, `V1_SOURCE`). v2 regroups the mask textures, so notes that name a v1 texture or mask are left out. Regenerate it after changing `re4_liltoon.json`.

`MHWILDS/wilds_common.json` is a dictionary profile (`"dictionary": true`): it describes parameters by name for every Wilds material, whatever its master, and only fills in the names that the main and add-on profiles leave out. It is written by `tools/gen_wilds_common.py` from the Base_Equip parameters; edit the script and run it again. Parameters whose effect is not known are left out. Its "textures" list describes texture slots the same way (label, note and the meaning of each channel); the texture binding list shows them. Slots whose use is not known, such as GpuWind_MaskMap, are left out.

The language is the addon's English / 中文 switch at the top of the RE Mesh sidebar tab; until it is first set it follows Blender's interface language.

A profile only adds meanings: every parameter stays listed and editable.
