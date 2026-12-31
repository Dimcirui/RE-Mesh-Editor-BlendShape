# Tests

All tests use synthetic data only; no retail game files are needed. Run them
from the addon folder.

## Pure Python (needs NumPy, no Blender)

```
python tests/test_meshfix_weight_codec.py
python tests/test_rise_compact.py
```

Weight buffer packing (six-weight, Wilds/Onimusha 8+4 extended), weight
normalization, the Wilds normal-group byte mapping and game version tables.

The Rise test covers compact target selection, channel order, normal and delta
rows, import and fallback to the regular layout.

## Blender (background mode)

```
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_meshfix_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_export_reliability_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_static_normals_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_imported_key_normals_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_re9_bone_axes_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_mdf_flag_layouts_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_param_profiles_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_mdf_template_hints_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_mdf_game_hints_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_mdf_packed_masks_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_re4_skin_weights_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_sf6_blendshape_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_sfur_preview_games_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_sfur_groom_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_sfur_bake_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_sfur_plant_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_sfur_create_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_sfur_tile_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_sfur_mask_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_sfur_canvas_blender.py
"<path to>/blender.exe" --background --factory-startup --python-exit-code 1 --python tests/test_image_to_dds_blender.py
```

- `test_meshfix_blender.py`: rotated custom normals on import, DD2 secondary
  weight bank import/export, Limit Total with DD2 banks and paint masks, UV
  and custom-normal seams kept by corner splitting, Wilds shape key export
  (Recalculate Normals and KEEPNORMALS modes, `DUMMY_` keys skipped), RE4
  shape key export (float16 rows, LOD0 normal-recalc tables, reimport,
  region targets with turned-normal rows, an error past the payload row limit),
  Onimusha WotS shape key export (Recalculate Normals and KEEPNORMALS), RE9
  shape key export (marker 1; a name shared by several submeshes takes one
  channel, targets take contiguous channel ranges), target indices for
  submeshes of equal size (RE9, Wilds, Onimusha), MH Rise
  shape key export (both modes, empty channels kept), shape
  key names longer than Blender's 63 bytes kept through import and export.
- `test_sf6_blendshape_blender.py`: SF6 shape key export (vanilla layout, Keep
  Normals written as Recalculate Normals, export operator), LOD names, float32
  and NaN rows on import.
- `test_re4_skin_weights_blender.py`: RE4 export with 6 and 12 weights over 320
  bones, layout kept on reimport, weight limits, batch options, weights written
  largest first, weight counts read from MMTR files, template weight tables
  (vanilla and mod templates), weight labels and warnings, refresh button, weights limited per material, mixed 8 and 10-bit
  bone indices for up to 1024 bones.
- `test_export_reliability_blender.py`: export cleanup on success and failure,
  atomic writes, operator failure reports, multi-file import, batch export
  per-item options, UV validation (exported maps only, reference maps,
  non-finite/out-of-range UVs, UV-removing modifiers, Auto Solve on UV1),
  progress tracking in background mode and Preserve Original Material Table.
- `test_static_normals_blender.py`: Static Normals operators (active key, All
  skips muted / `DUMMY_` keys, None), flags following a rename, Wilds Keep
  Normals export of a stylised quad sphere: Static key rows equal the base
  normal, the same deltas without it turn the normals, locked keys bake the
  authored normals turned by the surface while a Static locked key adds no
  turn; a non-stylised sphere bakes to the baked shape's own normals.
- `test_imported_key_normals_blender.py`: a Wilds Keep Normals export whose
  second rows are overwritten with marker normals is imported and re-exported:
  unedited keys write the imported rows back, the rows follow a rename, a
  Static Normals key and an edited key get computed rows while the other key
  keeps its rows, new custom normals switch the imported rows off, and a basis
  edit invalidates every key.
- `test_re9_bone_axes_blender.py`: RE9 bone axis remap on a synthetic
  skeleton: body bones show the standard basis, twist helpers and chain links
  stay coaxial with their parent, physics roots show upright, file matrices
  come back on export also after a rest edit, and new bones either keep their
  Blender rotation or copy the parent's (RE9 export option).
- `test_mdf_game_hints_blender.py` checks bilingual slot and parameter
  descriptions, master overrides, component ranges and texture-only materials.
- `test_mdf_flag_layouts_blender.py`: MDF material flag layouts per version
  (v10, v13, v19, v21, v31), signed TransparentPriorityBias, flag edits that
  keep unnamed bits, shading type names per game, and the v51 RE9 entry
  (flags2 before shaderLODNum, two index lists per shader LOD).
- `test_sfur_preview_games_blender.py`: `.sfur` fields and round trip (v4 and
  v5, no grooming texture), RE4 / RE9 / Onimusha fur material nodes against the
  shader formulas, shell geometry in those games, no shells on bare
  faces, painted direction and length equal to a rebuild, automatic updates, missing fur pattern texture
  and unsupported games reported.
- `test_sfur_groom_blender.py`: shell fur comb tool: stroke direction, lean and
  falloff, results independent of the number of steps, storage on the mesh,
  rotated, posed and mirrored objects, direction lines equal to the preview's
  shell direction, vertex-count modifiers reported, only fur faces combed,
  start from the grooming texture, meshes chosen by the selection, length brush down to none and back, smoothing
  across UV seams and on curved surfaces, unregister and register.
- `test_sfur_plant_blender.py`: planted shell fur: hairs round on stretched UVs and
  continued across seams, pulling out equal to planting the rest, fill /
  replace / add modes, planting mask, undo, the
  working copy with its own material, saving and loading.
- `test_sfur_tile_blender.py`: tiled strands: seamless pattern, tiling from the UV scale,
  XY ratio, switching to planting by hand and back, BC3 TEX, undo and loading.
- `test_sfur_mask_blender.py`: fur mask: gray as gaps, white, black and image bases, painting on
  the surface, undo, loading, and the alpha map baked with its other channels kept.
- `test_sfur_canvas_blender.py`: flat canvas of the tile and drawn hair shapes: planting and
  pulling across the border, automatic fill, undo, the shape library, loading, closing
- `test_sfur_create_blender.py`: shell fur created on an ordinary mesh, on one
  that is fur already and on one without material: fur material added to the
  MDF collection, SFur collection reused or created, copy of the mesh. Planted
  fur baked to TEX: every mip level read back, MDF binding, meshes that share a
  material.
- `test_sfur_bake_blender.py`: combed fur baked to TEX and read back (MH Wilds,
  RE4, RE9, Onimusha), red along +U and green along +V, fur length kept from
  the current texture or baked when painted, materials that shared a texture, overlapping UVs, texture
  paths, FurFlowMap binding, shared Null textures refused. Windows only.
- `test_image_to_dds_blender.py`: PNG, TGA and TIFF converted to linear and sRGB
  BC7 keep their stored values, sRGB mips are averaged in linear light, and file
  names pick the right default format. Windows only.

`--factory-startup` keeps your own preferences and add-ons out of the run, and
nothing is saved. The tests enable the add-on from this folder, so run them
with the folder still named as installed. A non-zero exit code means a check
failed; the console output lists each `PASS`/`FAIL`.

The `tests` folder is not a Python package and is never imported by the
add-on, so it does not affect loading or the updater.
