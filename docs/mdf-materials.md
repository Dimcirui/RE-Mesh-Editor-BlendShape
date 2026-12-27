# MDF 材质预览

[English](#mdf-material-preview)

在物体模式下，打开 3D 视图侧栏的 **RE Mesh → RE MDF 工具**，选择当前 MDF 材质集合和游戏。展开 **MDF 预览**，选择网格集合，把 Mod 目录指向对应的平台文件夹，例如 `natives/STM`。

**应用当前 MDF 会替换网格上的材质。** 如果你手工调整过着色器节点，请先另存一份工程。旧工程要用新的预览效果，也需要重新应用一次 MDF。

切换到材质预览或渲染视图。在大纲视图中选中 MDF 材质对象，打开 **物体属性 → RE MDF 材质设置**。选中参数列表或贴图绑定中的一项即可查看用途。调节已连接的数值时，预览会直接更新。更换模板或贴图后，重新应用 MDF。

参数和贴图槽的说明会随游戏和材质模板切换。若看到“通用说明”，请先核对当前模板的贴图通道。

## 调整外观

| 想调整的效果 | 操作 |
| --- | --- |
| 荒野的发丝和皮肤轮廓 | Hair NoPDO 用 `BaseAlphaMap.A`，SkinEdit VFX 用 `ATOS.R`。将 `AlphaAdjust` 设为 0.5 保留原遮罩，调低会收窄轮廓。 |
| RE4 的遮蔽位置 | `Character_Default_Emissive` 的 `OcclusionMap_UseSecondaryUV` 大于 0 就切换到第二套 UV。`Env_Default_Emissive` 会先混合两套坐标，再读取独立的 `OcclusionMap`。 |
| RE9 的遮蔽和凹腔 | 在 `Ch_Default` 上分别调节 `OcclusionMap_UseSecondaryUV` 和 `CavityMap_UseSecondaryUV`。0.5 取两次采样的平均值。启用第三套 UV 时，检查网格上是否有 `UVMap2`。 |
| RE9 的发丝和投影 | 在 `Ch_Hair_Record_Wet_Burnt` 上用 `Alpha` 调节发丝覆盖，用 `AlphaTestRef` 调节投影。调节距离淡出时，先开启 `Enable_AlphaFade`，再拉远视图观察。 |
| RE9 的皮肤 | 在 `Ch_Skin_Detail_Record_Wet_Burnt` 上调节 `SSS_BlendRate`。用 `Ignore_AlphaMap` 把散射遮罩逐渐填白。 |
| RE9 的玻璃 | `Glass_RoughTransparent` 用 `Alpha`，`RE9_lilToon_TransparentDepth` 用 `BaseColor` 的 A。两者都需要 Forward 和 `RoughTransparentEnable`。 |

移植角色贴图时，RE4 的 ATOC 用 G 控制透光、A 控制凹腔。RE9 的 ACOT 正好相反。要看透光，把灯放到材质背面，再调节 `Translucency`。预览用 Blender 的半透明着色器近似背光，用连续透明度近似发丝抖动。游戏里的动态血迹和屏幕折射需要在游戏中查看。

## MDF material preview

In Object Mode, open **RE Mesh → RE MDF Tools** in the 3D Viewport sidebar. Select the active MDF collection and game. Under **MDF Preview**, choose the mesh collection and set **Mod Directory** to the platform folder, such as `natives/STM`.

**Apply Active MDF replaces the mesh materials.** Save a copy of your project first if you edited shader nodes by hand. Apply the MDF once to update an older scene.

Switch to Material Preview or Rendered shading. Select the MDF material object in the Outliner and open **Object Properties → RE MDF Material Settings**. Select a row in **Property List** or **Texture Bindings** to read its description. Linked values update as you edit them. Reapply the MDF after changing a template or a texture.

The notes for parameters and texture slots follow the selected game and material template. If a field shows **General guidance**, check the channel layout on your current template.

### Adjusting the material

| Effect | What to adjust |
| --- | --- |
| Wilds hair and skin edges | Hair NoPDO uses `BaseAlphaMap.A`. SkinEdit VFX uses `ATOS.R`. Set `AlphaAdjust` to 0.5 to keep the mask, or lower it to narrow the outline. |
| RE4 occlusion | On `Character_Default_Emissive`, any positive `OcclusionMap_UseSecondaryUV` selects the second UV set. On `Env_Default_Emissive`, the two sets of coordinates blend before sampling `OcclusionMap`. |
| RE9 occlusion and cavity | On `Ch_Default`, adjust `OcclusionMap_UseSecondaryUV` and `CavityMap_UseSecondaryUV` separately. A value of 0.5 averages the two samples. The third UV set needs a mesh layer named `UVMap2`. |
| RE9 hair | On `Ch_Hair_Record_Wet_Burnt`, use `Alpha` for strand coverage and `AlphaTestRef` for shadows. Turn on `Enable_AlphaFade` and move the view away to see the distance fade. |
| RE9 skin | On `Ch_Skin_Detail_Record_Wet_Burnt`, adjust `SSS_BlendRate` for scattering strength. Increase `Ignore_AlphaMap` to fill the scattering mask with white. |
| RE9 glass | Adjust `Alpha` on `Glass_RoughTransparent` or `BaseColor` alpha on `RE9_lilToon_TransparentDepth`. Both need Forward shading and `RoughTransparentEnable`. |

When converting character masks from RE4 ATOC to RE9 ACOT, swap green and alpha. ATOC stores transmission in green and cavity in alpha. Place a light behind the surface and adjust `Translucency` to see the effect. Blender approximates backlighting with a Translucent BSDF and dithered hair with continuous opacity. Check dynamic blood marks and screen-space refraction in the game.
