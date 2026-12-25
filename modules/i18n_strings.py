"""Chinese text for modules/i18n.py.

TEXT: English text -> Chinese (panel titles, labels, button text given in code).
OPERATORS: bl_idname -> (button label, tooltip); an empty tooltip keeps the English one.
PROPERTIES: property name -> label.
"""

TEXT = {
	# language switch
	"Language": "语言",
	"Switch the RE Mesh Editor panels between English and Chinese. Blender's own interface is not changed":
		"切换 RE Mesh Editor 面板的语言（英文 / 中文），不影响 Blender 自身界面",

	# panel titles
	"RE Mod Dev Tools": "RE Mod 开发工具",
	"RE Mesh Tools": "RE 网格工具",
	"Armature Tools": "骨架工具",
	"RE Asset Extensions": "RE Asset 扩展",
	"RE MDF Tools": "RE MDF 工具",
	"MDF Material Presets": "MDF 材质预设",
	"MDF Preview": "MDF 预览",
	"MDF Load Settings": "MDF 加载设置",
	"RE MDF Material Settings": "RE MDF 材质设置",
	"Flags": "标志位",
	"Property List": "参数列表",
	"Texture Bindings": "贴图绑定",
	"MMTRS Data": "MMTRS 数据",
	"GPBF Data": "GPBF 数据",
	"RE SFur Tools": "RE 壳层毛皮工具",
	"RE Shell Fur Settings": "RE 壳层毛皮设置",
	"RE Tex Conversion": "RE 贴图转换",

	# mod workspace
	"Create Mod Workspace": "创建 Mod 工作区",
	"Edit Mod Workspace": "编辑 Mod 工作区",
	"Porting Tools": "移植工具",
	"File Tracking - ON": "文件同步 - 开",
	"File Tracking - OFF": "文件同步 - 关",

	# MDF tools
	"Import MDF": "导入 MDF",
	"Export MDF": "导出 MDF",
	"Import Mesh": "导入网格",
	"Export Mesh": "导出网格",
	"Active MDF Material Collection": "当前 MDF 材质集合",
	"Active Game": "当前游戏",
	"Premade MDF materials.": "预制的 MDF 材质。",
	"View MDF materials in Blender.": "在 Blender 中预览 MDF 材质。",
	"Mesh Collection": "网格集合",
	"Mod Directory": "Mod 目录",
	"Pause Material Effects": "暂停材质效果",
	"Play Material Effects": "播放材质效果",
	"Reset": "重置",
	"No timed material effects loaded.": "没有加载随时间变化的材质效果。",
	"Enable AnimEmit/SecEmit, then apply MDF.": "开启 AnimEmit / SecEmit 后再应用 MDF。",
	"Update RE Asset Library for more options.": "更新 RE Asset Library 以获得更多选项。",

	# MDF material panels
	"Material": "材质",
	"{count} weights": "权重总限值{count}",
	"1024 bones": "1024 骨",
	"{count} weights + {mixed} weights (1024 bones)": "权重总限值{count} + {mixed}（1024 骨）",
	"Automatic": "自动",
	"Keep as many weights as the MMTR reads. No limit when the MMTR is unknown": "保留 MMTR 会读取的权重数。MMTR 未知时不限制",
	"No Limit": "不限制",
	"Export all weights the mesh format can hold": "导出 mesh 格式能容纳的全部权重",
	"Manual": "手动",
	"Set the number of weights yourself": "自己指定权重数",
	"Weights were limited to match the materials:": "已按材质限制权重：",
	"{material}: at most {limit} weights, {reduced} of {total} vertices reduced": "{material}：最多 {limit} 个权重，处理了 {total} 个顶点中的 {reduced} 个",
	"{count} more materials, see the system console": "另有 {count} 个材质，详见系统控制台",
	"Property Count": "参数数量",
	"Texture Binding Count": "贴图绑定数量",
	"Index Count": "索引数量",
	"Do not change these unless you know what you're doing.": "除非清楚用途，否则不要修改这些数据。",

	# shell fur
	"Active SFur Collection": "当前 SFur 集合",
	"Static Shell Fur Preview": "静态壳层毛皮预览",
	"SFur Collection": "SFur 集合",
	"Build / Refresh": "生成 / 刷新",
	"Remove": "移除",
	"FurNoiseMap not found; fur strands cannot be previewed.": "未找到 FurNoiseMap，无法预览毛发。",
	"Add its chunk path, then Apply Active MDF.": "添加它所在的 chunk 路径，然后点“应用当前 MDF”。",
	"Preview update failed; use Build / Refresh.": "预览更新失败，请点“生成 / 刷新”。",
	"Static preview; wind and physics are not simulated.": "静态预览，不模拟风和物理。",

	# textures
	"Drag files onto the 3D view to convert.": "把文件拖进 3D 视图即可转换。",
	"Convert Image Directory": "转换图片目录",
}

OPERATORS = {
	# mod workspace
	"re_mod_workspace.create_mod_workspace": ("创建 Mod 工作区",
		"为 RE 引擎游戏建立 Mod 工作区目录，尽量省去开发 Mod 时的重复操作"),
	"re_mod_workspace.edit_modinfo": ("编辑 modinfo.ini",
		"在文本编辑器中打开 modinfo.ini。\n这里设置 Fluffy Manager 中显示的 Mod 名称和说明。\n别忘了把 modOutput 文件夹里的 showcase.jpg 换成你的 Mod 图片"),
	"re_mod_workspace.open_mod_workspace": ("打开 Mod 工作区", "打开设为 Mod 工作区的文件夹"),
	"re_mod_workspace.convert_to_re_engine": ("把模型转为 RE 引擎格式",
		"把模型转为 RE 引擎格式：烘焙贴图、重命名网格并分配材质。\n注意：不会把模型绑定到 RE 引擎骨架，需要自己绑定。\n材质使用原理化 BSDF 时效果最好"),
	"re_mod_workspace.toggle_mod_file_tracking": ("开关 Mod 文件同步",
		"监视 modOutput 目录中的文件改动，并自动复制到游戏目录，适合在游戏运行时修改文件。\n需要安装 RE Asset Library，并在该游戏的资源库中设置解包路径。\n注意：怪物猎人荒野及更新的游戏不复制 .tex 文件，2025 年及以后的 RE 引擎游戏不能散装加载 tex。\n请用“创建补丁 Pak”按钮制作 pak Mod"),
	"re_mod_workspace.copy_mod_files_to_game_dir": ("复制 Mod 文件到游戏",
		"把 modOutput 目录中的文件复制到游戏目录。\n需要安装 RE Asset Library，并在该游戏的资源库中设置解包路径。\n注意：怪物猎人荒野及更新的游戏不复制 .tex 文件，2025 年及以后的 RE 引擎游戏不能散装加载 tex。\n请用“创建补丁 Pak”按钮制作 pak Mod"),
	"re_mod_workspace.uninstall_mod_files_from_game_dir": ("从游戏中卸载 Mod 文件",
		"删除已安装到游戏目录的 Mod 文件。\n注意：只删除 modOutput 文件夹中也存在的文件。\n如果 Mod 文件同步开着，会被关闭"),
	"re_mod_workspace.launch_game": ("启动游戏",
		"启动游戏。\n需要在资源库中设置解包路径。\n仅支持 Windows"),

	# mesh tools
	"re_mesh.importfile": ("导入 RE 网格", "导入 RE 引擎网格文件"),
	"re_mesh.exportfile": ("导出 RE 网格", "导出 RE 引擎网格文件"),
	"re_mesh.create_mesh_collection": ("创建网格集合", "创建存放 RE 引擎网格的集合"),
	"re_mesh.rename_meshes": ("重命名网格",
		"把选中的网格按 RE 网格的命名规则重命名（例如 Group_0_Sub_0__Shirts_Mat）"),
	"re_mesh.delete_loose": ("删除松散几何", "删除选中网格上不属于任何面的顶点和边"),
	"re_mesh.solve_repeated_uvs": ("拆分重复 UV", "拆开相连的 UV 岛"),
	"re_mesh.remove_zero_weight_vertex_groups": ("移除空顶点组", "移除没有任何权重的顶点组"),
	"re_mesh.limit_total_normalize": ("限制总数并全部规格化",
		"限制每个顶点受影响的骨骼数，并规格化所有选中网格的全部顶点组权重"),
	"re_mesh.batch_exporter": ("RE 批量导出", "快速导出所有选中的 RE 引擎文件"),
	"re_mesh.quick_batch_export": ("快速批量导出",
		"一键批量导出。与“RE 批量导出”相同，但不弹出设置窗口，沿用上次的设置"),

	# armature tools
	"re_fbxskel.link_armature_bones": ("链接骨架骨骼",
		"把其他骨架的骨骼链接到主骨架，主骨架的所有变换会复制到这些骨架上。\n用于把骨骼约束到带动画的 FBXSkel 骨架。\n需要选中一个骨架"),
	"re_fbxskel.clear_bone_linkages": ("清除骨骼链接", "移除选中骨架上的所有骨骼链接"),

	# RE Asset Library (other addon: button text only)
	"re_asset.create_pak_patch": ("创建补丁 Pak", ""),
	"re_asset.unpack_mod_pak": ("解包 Mod Pak", ""),
	"re_asset.blender_mdf_updater": ("更新 Blender 中的 MDF", ""),
	"re_asset.batch_mdf_updater": ("批量更新 MDF", ""),
	"re_asset.batch_rsz_updater": ("批量更新 RSZ", ""),

	# MDF
	"re_mdf.importfile": ("导入 RE MDF", "导入 RE 引擎 MDF 文件"),
	"re_mdf.exportfile": ("导出 RE MDF", "导出 RE 引擎 MDF 文件"),
	"re_mdf.create_mdf_collection": ("创建 MDF 集合",
		"创建存放材质的 MDF 集合。\n注意：集合名不重要，可以随意重命名"),
	"re_mdf.reindex_materials": ("重排材质",
		"重新排列材质，并把名字设为自定义属性中的名字。导出时会自动执行"),
	"re_mdf.refresh_weight_limits": ("刷新权重标注",
		"重新读取所有 MDF 材质的 MMTR 文件，并更新名称里标注的权重数。依次在导入的 MDF 所在文件夹、Mod 目录、Chunk 路径和同级的其他子包里查找"),
	"re_mdf.nullify_texture_bindings": ("清空贴图绑定",
		"把所有选中材质的贴图绑定替换为空路径。\n想给材质换上自己的贴图、又不清楚每张贴图的作用时可以用。\n实验功能，不一定适用于所有材质"),
	"re_mdf.add_preset_material": ("添加预设材质", "向文件中添加一个新材质，并按选中的预设设置"),
	"re_mdf.save_selected_as_preset": ("把选中项存为预设",
		"把选中的材质物体存为预设，方便复用和分享。用“打开预设文件夹”按钮查看预设"),
	"re_mdf.open_preset_folder": ("打开预设文件夹", "在文件资源管理器中打开预设文件夹"),
	"re_mdf.apply_mdf": ("应用当前 MDF",
		"把当前 MDF 集合应用到指定的网格集合。\n会移除网格上的全部材质，并按当前 MDF 重建。\n贴图从插件设置中的 chunk 路径读取"),
	"re_mdf.toggle_material_animation": ("播放材质效果", ""),
	"re_mdf.replace_texture_bindings": ("查找并替换", "在贴图路径中查找并替换指定文字"),

	# shell fur
	"re_sfur.create_sfur_collection": ("创建 SFur 集合",
		"创建存放壳层毛皮数据的 SFur 集合。\n注意：集合名不重要，可以随意重命名"),
	"re_sfur.add_sfur_entry": ("添加壳层毛皮",
		"添加一个新的壳层毛皮条目。\n提示：先选中一个 MDF 材质，新条目会自动使用它的名字"),
	"re_sfur.reindex_entries": ("重排毛皮条目",
		"重新排列壳层毛皮条目，并把名字设为自定义属性中的名字。导出时会自动执行"),
	"re_sfur.apply_sfur": ("应用壳层毛皮预览",
		"把当前 SFur 集合应用到指定的网格集合。\n仅用于在 Blender 中预览，不影响导出的文件"),
	"re_sfur.remove_preview": ("移除 SFur 预览", "移除 Blender 中的壳层毛皮预览"),

	# textures
	"re_tex.convert_tex_dds_files": ("转换图片 / RE Tex 文件",
		"打开窗口选择要转换的贴图。图片转为 .tex，tex 转为 dds / png（可在插件设置中选择）。\nBlender 4.1 及以上可以直接把 .tex 或 .dds 拖进 3D 视图转换。\n支持的文件类型：.dds、.png、.tga、.tiff"),
	"re_tex.convert_tex_directory": ("把目录转为 Tex",
		"把所选目录中的所有图片转为 .tex。\n转换结果保存在名为 converted 的文件夹中。\n支持的文件类型：.dds、.png、.tga、.tiff"),
	"re_tex.copy_converted_tex": ("复制转换好的 Tex 文件",
		"把 converted 文件夹中的贴图复制到指定的 Mod natives 目录，\n放在当前 MDF 集合中设置的路径上"),
}

PROPERTIES = {
	# tool panel
	"reloadCachedTextures": "重新转换已缓存的贴图",
	"loadUnusedTextures": "加载未使用的贴图",
	"loadUnusedProps": "加载未使用的材质参数",
	"useBackfaceCulling": "背面剔除",
	"openConvertedFolder": "转换后打开文件夹",
	"createStreamingTextures": "生成流式贴图",
	# MDF material
	"materialName": "材质名",
	"mmtrPath": "母材质路径",
	"shaderType": "着色器类型",
	"linkedMaterial": "关联材质",
	"weightLimitMode": "权重限制",
	"weightLimitCount": "最多权重数",
	# MDF flags (documented ones only)
	"BaseTwoSideEnable": "BaseTwoSideEnable（双面）",
	"TwoSideEnable": "TwoSideEnable（双面）",
	"BaseAlphaTestEnable": "BaseAlphaTestEnable（透明度裁剪）",
	"AlphaTestEnable": "AlphaTestEnable（透明度裁剪）",
	"ShadowCastDisable": "ShadowCastDisable（不投射阴影）",
	"ForwardPrepassEnabled": "ForwardPrepassEnabled（前向预渲染）",
	"VertexShaderUsed": "VertexShaderUsed（使用顶点着色器）",
	"EmissiveUsed": "EmissiveUsed（使用自发光）",
	"AlphaMaskUsed": "AlphaMaskUsed（使用透明遮罩）",
	"SSSProfileUsed": "SSSProfileUsed（使用 SSS 配置）",
	"hideMaterialInGame": "在游戏中隐藏材质",
	# shell fur
	"groomingTexturePath": "梳理贴图路径",
	"shellCount": "壳层数",
	"shellThinType": "壳层变细方式",
	"groomingTexCoordType": "梳理贴图 UV",
	"shellHeight": "壳层高度",
	"bendRate": "弯曲率",
	"bendRootRate": "根部弯曲率",
	"normalTransformRate": "法线变换率",
	"stiffness": "硬度",
	"stiffnessDistribution": "硬度分布",
	"springCoefficient": "弹簧系数",
	"damping": "阻尼",
	"gravityForceScale": "重力倍率",
	"directWindForceScale": "直接风力倍率",
	"isForceTwoSide": "强制双面",
	"isForceAlphaTest": "强制 Alpha 测试",
	"unknownFlag": "未知标志位",
}
