# MDF parameter profiles

Keep the format 1 profiles in their game folders. Main profiles match a master
path or a set of parameter names. Add-on profiles describe extra fields.
Dictionaries supply shared meanings for the game. The panel marks descriptions
borrowed from another profile as general guidance.

Use [template_hints.json](../template_hints.json) for a meaning that depends on
the game and the full master path. Put each field under `parameter` or `texture`
and supply both `zh` and `en` for its `label` and `note`. A field can have only
one hint per game, master and kind. These hints take priority over shared text.

Use [game_hints.json](../game_hints.json) for a field that serves the same
purpose across masters. Under `parameter` or `texture`, list the applicable
`games` and exact field `names` with a bilingual `label` and `note`. Add a
name to an existing entry only if it has the same meaning in every game
listed there. A name can appear once per game and field type.

The panel uses these entries when the material has an MMTR path. They fill
gaps and replace generated `auto_` descriptions while keeping component
labels and ranges. Handwritten profiles and full-path hints take priority.
For example, RE4 uses `alpha` in several interfaces. The map hint belongs
on the map masters, so the aiming reticle still shows the shared opacity
control.

Edit the Wilds dictionary in `tools/gen_wilds_common.py` and the RE4 texture
dictionary in `tools/gen_re4_common.py`. Run the corresponding script from
the add-on root to regenerate the JSON. When refreshing RE4 profiles from
Armor Variant Manager, keep local descriptions and check both languages.

See the [material guide](../../../docs/mdf-materials.md) for the panel controls.
