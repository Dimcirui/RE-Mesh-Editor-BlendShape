# MDF parameter profiles

One folder per game (`RE4/`, ...), one JSON file per master material. The MDF property list shows the meaning of each parameter from the profile that matches the material, in Chinese when Blender's interface language is Chinese and in English otherwise.

The files use the material profile format (format 1) of Armor Variant Manager and are copied from it unchanged; its `docs/material_profiles/README.md` describes the fields. Edit them there and copy them back, so both tools read the same text.

`RE4/re4_liltoon2.json` (RE4_lilToon2, the v2 layout) is generated from `re4_liltoon.json` by `tools/gen_re4_liltoon2.py`, which renames each v1 item with the v1 -> v2 map of REE-lilToon (`lilToon/build/re4/v2/spec_re4.py`, `V1_SOURCE`). v2 regroups the mask textures, so notes that name a v1 texture or mask are left out. Regenerate it after changing `re4_liltoon.json`.

The language follows Blender's interface language; the menu next to the profile name in the property list can fix it to Chinese or English.

A profile only adds meanings: every parameter stays listed and editable.
