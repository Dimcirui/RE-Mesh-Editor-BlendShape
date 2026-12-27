# MDF parameter profiles

Keep the format 1 profiles in their game folders. Main profiles match a master
path or a set of parameter names. Add-on profiles describe extra fields.
Dictionaries supply shared meanings for the game. The panel marks descriptions
borrowed from another profile as general guidance.

Use [template_hints.json](../template_hints.json) for a meaning that depends on
the game and the full master path. Put each field under `parameter` or `texture`
and supply both `zh` and `en` for its `label` and `note`. A field can have only
one hint per game, master and kind. These hints take priority over shared text.

Edit the Wilds dictionary in `tools/gen_wilds_common.py` and the RE4 texture
dictionary in `tools/gen_re4_common.py`. Run the corresponding script from
the add-on root to regenerate the JSON. When refreshing RE4 profiles from
Armor Variant Manager, keep local descriptions and check both languages.

See the [material guide](../../../docs/mdf-materials.md) for the panel controls.
