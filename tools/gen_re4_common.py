"""Write the RE4 texture slot dictionary (param_profiles/RE4/re4_common.json).

The dictionary describes texture slots by name for every RE4 material. Channel
meanings come from the pixel shaders of the RE4 masters: which outputs a channel
reaches, which parameters it switches off, and the neutral values in the formulas.
Slots and channels whose use is not known are left out. Parameters are described
by the profiles copied from Armor Variant Manager, not here.

Usage: python -I tools/gen_re4_common.py
"""
import json
import os

OUT = os.path.join(os.path.dirname(__file__), "..", "modules", "mdf", "param_profiles", "RE4", "re4_common.json")


def t(texture, zh, en, channels=None, note_zh=None, note_en=None):
	"""A texture slot: channels maps "R"/"G"/"B"/"A"/"RGB" to (zh, en)."""
	item = {"texture": texture, "label": {"zh": zh, "en": en}}
	if channels:
		item["channels"] = [{"channel": key, "label": {"zh": value[0], "en": value[1]}} for key, value in channels.items()]
	if note_zh:
		item["note"] = {"zh": note_zh, "en": note_en}
	return item


ALPHA = ("透明裁切", "Alpha test")
TRANSLUCENT = ("透光，乘 Translucency", "Translucency, times Translucency")
AO = ("AO", "AO")
CAVITY = ("腔隙", "Cavity")
ROUGHNESS = ("粗糙度", "Roughness")
NORMAL_X = ("法线 X", "Normal X")
NORMAL_Y = ("法线 Y", "Normal Y")
NORMAL_Z = ("保留原图的蓝通道。使用 RGB 法线时，B 保存法线 Z。", "Preserve the original blue channel. In RGB normal maps, B stores normal Z.")
ENCODED_G = ("法线（半八面体编码，与 A 一起）", "Normal (hemi-octahedral, with A)")
ENCODED_A = ("法线（与 G 一起）", "Normal (with G)")
ENCODED_NOTE = ("普通法线贴图的 RG 不能直接放进 G / A，需要转换成半八面体编码。",
	"A regular normal map's RG cannot go into G / A as is; convert it to the hemi-octahedral encoding.")
RUNTIME = ("由游戏在运行时写入或控制，保持原版路径。", "Written or controlled by the game at runtime; keep the vanilla path.")
DIELECTRIC = ("介电权重：1 为非金属，0 为金属，金属度 = Metallic × (1 − A)", "Dielectric weight: 1 is non-metal, 0 is metal, metalness = Metallic × (1 − A)")


def base(texture, zh, en, color="BaseColor"):
	return t(texture, zh, en, {"RGB": (f"底色，乘 {color}" if color else "底色", f"Base colour, times {color}" if color else "Base colour"), "A": DIELECTRIC})


def nrmr(texture, zh, en, note_zh=None, note_en=None):
	return t(texture, zh, en, {"R": NORMAL_X, "G": NORMAL_Y, "B": NORMAL_Z, "A": ROUGHNESS}, note_zh, note_en)


def nrrc(texture, zh, en):
	return t(texture, zh, en, {"R": ROUGHNESS, "G": ENCODED_G, "B": CAVITY, "A": ENCODED_A}, *ENCODED_NOTE)


def color(texture, zh, en, alpha=None):
	return t(texture, zh, en, {"RGB": ("颜色", "Colour"), **({"A": alpha} if alpha else {})})


TEXTURES = [
	# Base maps
	base("BaseDielectricMap", "底色与金属遮罩", "Base colour and metal mask"),
	nrmr("NormalRoughnessMap", "NRMR：法线、粗糙度", "NRMR: normal, roughness"),
	t("AlphaTranslucentOcclusionCavityMap", "ATOC：透明、透光、AO、腔隙", "ATOC: alpha, translucency, AO, cavity",
	  {"R": ALPHA, "G": TRANSLUCENT, "B": AO, "A": CAVITY},
	  "通道由槽决定，不看文件后缀：把 ATOS 贴图绑到这里，A 仍按腔隙读取。",
	  "The slot decides the channels, not the file suffix: an ATOS texture bound here still has its A read as cavity."),
	t("AlphaTranslucentOcclusionSSSMap", "ATOS：透明、透光、AO", "ATOS: alpha, translucency, AO",
	  {"R": ALPHA, "G": TRANSLUCENT, "B": AO, "A": ("不读取", "Not read")}),
	t("AlphaTranslucentOcclusionDirtMaskMap", "ATOD：透明、透光、AO、污垢", "ATOD: alpha, translucency, AO, dirt",
	  {"R": ALPHA, "G": TRANSLUCENT, "B": AO, "A": ("污垢遮罩，0 为没有污垢", "Dirt mask, 0 is no dirt")}),
	nrrc("NormalRoughnessCavityMap", "NRRC：粗糙度、法线、腔隙", "NRRC: roughness, normal, cavity"),
	t("NormalRoughnessTranslucencyMap", "NRRT：粗糙度、法线、透光", "NRRT: roughness, normal, translucency",
	  {"R": ROUGHNESS, "G": ENCODED_G, "B": ("透光，乘 TLS_Intensity", "Translucency, times TLS_Intensity"), "A": ENCODED_A}, *ENCODED_NOTE),
	t("BaseAlphaMap", "底色与透明度", "Base colour and alpha", {"RGB": ("底色", "Base colour"), "A": ALPHA}),
	t("OcclusionMap", "AO 与雨水遮罩", "AO and rain mask",
	  {"R": AO, "G": ("雨水遮罩，Use_OCCGreenChannel_For_RainMask 开启时使用", "Rain mask, used when Use_OCCGreenChannel_For_RainMask is on")}),
	t("EmissiveMap", "自发光", "Emission", {"RGB": ("发光颜色，乘 EmissiveColor", "Emission colour, times EmissiveColor")},
	  "绑黑色贴图时 EmissiveColor 不起作用。", "EmissiveColor has no effect with a black texture."),
	# Detail
	t("MaskMap", "细节遮罩", "Detail mask",
	  {"R": ("细节强度，0 时没有细节", "Detail strength, 0 is no detail"),
	   "G": ("选择 DetailMap 的层：0 为第一层，1 为 DetailMap_Level 设定的最后一层", "Picks the DetailMap layer: 0 is the first, 1 the last one set by DetailMap_Level")},
	  "B 和 A 依母材质而不同：Character_Detail 系的 B 是天鹅绒遮罩，敌人默认材质的 B 是视差颜色遮罩、A 是 AO。皮革材质的 G 和 B 另有用途。",
	  "B and A depend on the master: B is the velvet mask on Character_Detail masters; on the default enemy masters B is the parallax colour mask and A is AO. Leather masters use G and B differently."),
	t("DetailMap", "细节贴图数组", "Detail texture array",
	  {"R": ("细节法线 X，0.5 为中性", "Detail normal X, 0.5 is neutral"), "G": ("细节法线 Y，0.5 为中性", "Detail normal Y, 0.5 is neutral"),
	   "B": ("细节腔隙，1 为中性", "Detail cavity, 1 is neutral"), "A": ("细节粗糙度，0.5 为中性", "Detail roughness, 0.5 is neutral")},
	  "需要贴图数组，由 MaskMap.G 选层，平铺由 DetailMap_Tiling_Offset 控制。",
	  "Needs a texture array; MaskMap.G picks the layer and DetailMap_Tiling_Offset sets the tiling."),
	t("DetailMap_Single", "细节贴图（单张）", "Detail texture (single)", {"B": ("细节腔隙，1 为中性", "Detail cavity, 1 is neutral")}),
	t("HeightMap", "视差高度", "Parallax height", {"R": ("高度", "Height")}),
	t("MicroDetailDetailMap", "皮革微细节", "Leather micro detail",
	  {"R": ("微细节法线 X，0.5 为中性", "Micro normal X, 0.5 is neutral"), "G": ("微细节法线 Y，0.5 为中性", "Micro normal Y, 0.5 is neutral"),
	   "B": ("光泽变化，用于 MicroDetailGlossiness", "Gloss variation, used by MicroDetailGlossiness"), "A": ("微细节粗糙度，0.5 为中性", "Micro roughness, 0.5 is neutral")},
	  "强度由 MaskMap.R 控制。", "MaskMap.R sets the strength."),
	t("WrinkleNormalMap", "细小皱纹", "Small wrinkles", {"RGB": ("皱纹法线", "Wrinkle normal"), "A": ("皱纹遮罩，按 WrinkleMaskMap_Tiling_Offset 采样", "Wrinkle mask, sampled with WrinkleMaskMap_Tiling_Offset")}),
	t("ImperfectDetail_Map", "表面瑕疵", "Surface imperfections",
	  {"R": ("瑕疵 1 的图案，与 G 混合", "Pattern of imperfection 1, blended with G"), "G": ("瑕疵 1 的另一种图案", "Second pattern of imperfection 1"),
	   "B": ("瑕疵 2 的图案，按阈值取用", "Pattern of imperfection 2, cut by thresholds"), "A": ("瑕疵 2 的图案，按阈值取用", "Pattern of imperfection 2, cut by thresholds")}),
	t("Stitch_NAM", "缝线：法线、AO、遮罩", "Stitches: normal, AO, mask",
	  {"R": NORMAL_X, "G": NORMAL_Y, "B": ("缝线明暗与 AO，影响 Stitch_Color", "Stitch shading and AO, affects Stitch_Color"), "A": ("缝线形状，用于透明裁切", "Stitch shape, used for the alpha test")}),
	t("PatternMap", "图案", "Pattern", None, "叠加到底色上的图案，由 PatternOn、patternIndex 与 patternColor 控制。", "Pattern laid over the base colour, controlled by PatternOn, patternIndex and patternColor."),
	# Hair and eyes
	t("BaseShiftMap", "头发底色与高光偏移", "Hair colour and highlight shift",
	  {"RGB": ("底色，乘 BaseColor", "Base colour, times BaseColor"), "A": ("高光偏移，0.5 为不偏移", "Highlight shift, 0.5 is no shift")}),
	t("SecondaryAlbedoMap", "头发第二底色", "Second hair colour",
	  {"RGB": ("颜色，乘底色", "Colour, multiplies the base colour"), "A": ("次高光粗糙度遮罩，UseAlphaAsRoughnessMask 开启时使用", "Roughness mask of the second highlight, used when UseAlphaAsRoughnessMask is on")},
	  "Enable_SecondaryAlbedoMap 开启时才使用。", "Used only when Enable_SecondaryAlbedoMap is on."),
	t("RimLight_FakeNormalMap", "头发边缘光法线", "Hair rim light normal", {"RGB": ("只用于边缘光的法线", "Normal used only by the rim light")}),
	t("HightMap", "眼球视差高度", "Eye parallax height", {"R": ("高度，配合 Depth 与 LayerNum", "Height, used with Depth and LayerNum")}),
	t("FakeSphereMap", "假反射", "Fake reflection",
	  {"RGB": ("反射颜色", "Reflection colour"), "A": ("FakeSphere_UseAlpha 开启时使用", "Used when FakeSphere_UseAlpha is on")},
	  "球面贴图，按法线方向取色，不沿网格 UV。绑黑色贴图时没有假反射。", "Sphere map read by the normal direction, not the mesh UVs. A black texture gives no fake reflection."),
	# Face
	color("WrinkleDiffuseMap1", "表情皱纹底色 1", "Expression wrinkle colour 1"),
	color("WrinkleDiffuseMap2", "表情皱纹底色 2", "Expression wrinkle colour 2"),
	nrmr("WrinkleNormalMap1", "表情皱纹法线 1", "Expression wrinkle normal 1"),
	nrmr("WrinkleNormalMap2", "表情皱纹法线 2", "Expression wrinkle normal 2"),
	t("ArrayWrinkleMaskMap", "表情皱纹区域数组", "Expression wrinkle areas (array)", None,
	  "每个通道是一块区域，依次对应参数 Weight1、Weight2……，由表情驱动。", "Each channel is one area, matching Weight1, Weight2 and so on, driven by the facial animation."),
	color("BlendAlbedoMap", "混合底色", "Blended base colour"),
	t("BlendAlbedoMaskMap", "混合底色的遮罩", "Mask of the blended base colour", {"R": ("混合区域，用于 BlendAlbedo_BlendRate", "Blend area, used by BlendAlbedo_BlendRate")}),
	# Glass
	t("FakeGlassMap", "假玻璃反射", "Fake glass reflection", {"RGB": ("反射颜色，与底色混合", "Reflection colour, mixed with the base colour"), "A": ("增加不透明度", "Adds opacity")}),
	t("OilFilmMaskMap", "油膜遮罩", "Oil film mask", {"R": ("油膜强度", "Oil film strength"), "G": ("油膜强度", "Oil film strength")},
	  "R 与 G 相乘，任一为 0 时没有油膜。", "R and G are multiplied; no oil film where either is 0."),
	# Rain
	t("Rec_Rain_WetMask", "淋湿遮罩", "Wetness mask", {"R": ("可淋湿的区域，0 时 Rec_Rain_WetRate 无效", "Areas that can get wet, Rec_Rain_WetRate has no effect at 0")}),
	t("Rec_Rain_WaterRiple", "雨水涟漪", "Rain ripples", {"R": NORMAL_X, "G": NORMAL_Y}, "贴图数组，各材质共用，保持原版路径。", "Texture array shared by all materials; keep the vanilla path."),
	t("RainRipples_Map", "雨水涟漪", "Rain ripples", None, "贴图数组，各材质共用，保持原版路径。", "Texture array shared by all materials; keep the vanilla path."),
	t("AreaMap", "雨水涟漪区域", "Rain ripple area", {"R": ("出现涟漪的区域", "Where the ripples appear")}),
	t("RainStreakMaskMap", "雨水流痕", "Rain streaks", {"B": ("流痕区域，0 时 RainStreak_Intensity 无效", "Streak area, RainStreak_Intensity has no effect at 0")}),
	t("RainDropsMaskMap", "雨滴", "Rain drops", {"R": ("雨滴区域，0 时 RainDrops_Intensity 无效", "Drop area, RainDrops_Intensity has no effect at 0")}),
	# Blood, injuries and damage
	t("RecordSys_rtt", "血迹与伤痕记录", "Blood and injury record", None, *RUNTIME),
	t("RecordSys_Fix", "固定的血迹与伤痕", "Fixed blood and injuries", None, "通道含义与 RecordSys_rtt 相同，用贴图预先画出血迹和伤痕。黑色为没有。", "Same channels as RecordSys_rtt, for blood and injuries painted in advance. Black is none."),
	t("RecordSys_Protect", "血迹与伤痕保护", "Blood and injury protection", None, "对应通道为 1 的区域不出现血迹和伤痕，全黑为不保护。", "No blood or injuries where the matching channel is 1; all black protects nothing."),
	t("RecordSys_FACEMASK", "脸部血迹与伤痕区域", "Face blood and injury area", None, "对应通道为 0 的区域不出现血迹和伤痕。", "No blood or injuries where the matching channel is 0."),
	t("BloodFlow_rtt", "流血", "Blood flow", None, *RUNTIME),
	t("BloodFlow_uv", "流血的 UV", "Blood flow UVs", {"R": ("U", "U"), "G": ("V", "V")}, *RUNTIME),
	t("BloodMask", "血迹遮罩", "Blood mask",
	  {"R": ("强度由 BloodMask_Rate_0 控制", "Amount set by BloodMask_Rate_0"), "G": ("强度由 BloodMask_Rate_1 控制", "Amount set by BloodMask_Rate_1"),
	   "B": ("强度由 BloodMask_Rate_2 控制", "Amount set by BloodMask_Rate_2"), "A": ("强度由 BloodMask_Rate_3 控制", "Amount set by BloodMask_Rate_3")}),
	t("DirtMask_Atex", "血迹与污渍遮罩数组", "Blood and stain masks (array)", None, "由 BloodMask_Index、StainMask_Index 选层，BloodMask_Channel、StainMask_Channel 选通道。", "BloodMask_Index and StainMask_Index pick the layer, BloodMask_Channel and StainMask_Channel the channel."),
	t("Injury_Map_ALBA", "伤口颜色", "Wound colour", {"RGB": ("颜色", "Colour"), "A": ("伤口遮罩", "Wound mask")}),
	t("Injury_Map_NRM", "伤口法线", "Wound normal", {"RGB": ("法线", "Normal")}),
	t("ScarDetail_Color", "布料破损颜色", "Cloth tear colour", {"RGB": ("颜色", "Colour")}, "ScarDetail_ON 开启时使用。", "Used when ScarDetail_ON is on."),
	t("ScarDetail_Normal", "布料破损法线", "Cloth tear normal", {"RGB": ("法线", "Normal")}, "ScarDetail_ON 开启时使用。", "Used when ScarDetail_ON is on."),
	t("Stain_Cloth_Map_MSK4", "布料污渍", "Cloth stains", {"R": ("污渍图案，平铺由 Stain_uvScale 控制", "Stain pattern, tiled by Stain_uvScale")}),
	t("clothDamagemaskMap", "布料损伤遮罩", "Cloth damage mask", {"R": ("用于透明裁切，做出破洞", "Used for the alpha test, cuts holes")}, "use_DamagemaskON 开启时使用。", "Used when use_DamagemaskON is on."),
	t("clothDamageMap", "布料破损形状", "Cloth damage shape", None, "用于透明裁切，做出破洞。", "Used for the alpha test, cuts holes."),
	t("AlphaMask_ClothBreak_L", "左侧布料破损", "Left cloth break", {"R": ("用于透明裁切", "Used for the alpha test")}),
	t("AlphaMask_ClothBreak_R", "右侧布料破损", "Right cloth break", {"R": ("用于透明裁切", "Used for the alpha test")}),
	nrmr("Death_NRMR", "尸体表面法线", "Corpse surface normal", "死亡后显示，由 Death_Rate 控制。", "Shown after death, controlled by Death_Rate."),
	t("BloodTexture", "附着的血", "Blood layer", {"A": ("血的区域，0 时 Blood_* 参数无效", "Blood area, the Blood_* parameters have no effect at 0")}),
	t("Heat_Mask", "发热遮罩", "Heat mask", {"R": ("发热区域，0 时 Heat_* 参数无效", "Heat area, the Heat_* parameters have no effect at 0")}),
	t("SootNoise_Map", "烟熏噪声", "Soot noise", {"R": ("烟熏损伤的图案", "Pattern of the soot damage")}),
	# Wind and vertex animation
	t("Wind_MaskMap", "风的遮罩", "Wind mask", None, "在顶点着色器中使用，决定哪些部位随风摆动。", "Used by the vertex shader; sets which parts move in the wind."),
	t("Noise3D", "风的噪声", "Wind noise", None, "各材质共用的体积贴图，保持原版路径。", "Volume texture shared by all materials; keep the vanilla path."),
	t("DisplacementMap", "顶点位移", "Vertex displacement", None, "在顶点着色器中使用。", "Used by the vertex shader."),
	t("BeatMaskMap", "脉动遮罩", "Pulse mask", None, "在顶点着色器中使用，配合 BeatAnim_* 参数。", "Used by the vertex shader with the BeatAnim_* parameters."),
	t("DentMap", "凹陷", "Dents", None, "在顶点着色器中使用，配合 DentRate。", "Used by the vertex shader with DentRate."),
	# Enemies
	t("Worm_BaseAlphaMap", "蠕虫颜色", "Worm colour", {"RGB": ("颜色", "Colour")}, "UseWorm 开启时使用。", "Used when UseWorm is on."),
	t("Worm_NormalMap", "蠕虫法线", "Worm normal", None, "UseWorm 开启时使用。", "Used when UseWorm is on."),
	t("MosquitoColorMap", "蚊虫颜色", "Mosquito colour", {"RGB": ("颜色，乘 Mosquito_Color", "Colour, times Mosquito_Color")}, "Mosquito_Enable 开启时使用。", "Used when Mosquito_Enable is on."),
	t("Foam_Map", "泡沫", "Foam", {"A": ("泡沫的分布，0 时 Foam_* 参数大多无效", "Foam layout, most Foam_* parameters have no effect at 0")}, "Foam_ON 开启时使用。", "Used when Foam_ON is on."),
	t("Foam_Mask_Map", "泡沫遮罩", "Foam mask", {"R": ("出现泡沫的区域", "Where foam appears")}),
	t("Parallax_AlbedoMap", "视差颜色", "Parallax colour", {"RGB": ("颜色，乘 Parallax_Color", "Colour, times Parallax_Color")}),
	color("Camouflage_ALBD_Array", "拟态颜色数组", "Camouflage colour (array)", ("介电权重", "Dielectric weight")),
	nrmr("Camouflage_NormalRoughnessMap", "拟态法线", "Camouflage normal"),
	t("Frost_Mask", "结霜遮罩", "Frost mask", {"R": ("结霜的区域", "Frost area")}),
	base("TexBlend_BaseDielectricMap", "混合层底色", "Blend layer base colour", None),
	nrmr("TexBlend_NormalRoughnessMap", "混合层法线", "Blend layer normal"),
	t("TexBlend_MaskMap", "混合层遮罩", "Blend layer mask", None, "混合程度由 TexBlend_Weight 控制。", "TexBlend_Weight sets the amount."),
	base("TexBlend2_BaseDielectricMap", "混合层 2 底色", "Blend layer 2 base colour", None),
	nrmr("TexBlend_NormalRoughnessMap_1", "混合层 2 法线", "Blend layer 2 normal"),
	t("TexBlend2_MaskMap", "混合层 2 遮罩", "Blend layer 2 mask", None, "混合程度由 TexBlend2_Weight 控制。", "TexBlend2_Weight sets the amount."),
	# Fur, gems and layered environment materials
	t("Fur_NormalAlhaMap", "短毛法线与透明", "Short fur normal and alpha", {"RGB": ("法线", "Normal"), "A": ("毛丝的透明裁切", "Alpha test of the strands")}),
	color("FakeCubeMap", "假环境反射", "Fake environment reflection"),
	t("RefractMap", "折射法线", "Refraction normal", {"RGB": ("折射用的法线", "Normal used for refraction")}),
	t("LayerMaskOcclusionMap", "LYMO：层遮罩、AO", "LYMO: layer masks, AO", {"R": ("层遮罩", "Layer mask"), "G": ("层遮罩", "Layer mask"), "B": ("层遮罩", "Layer mask"), "A": AO}),
	base("BaseDielectricMapBase", "底层底色", "Bottom layer base colour"),
	base("BaseDielectricMap1", "第 1 层底色", "Layer 1 base colour", "BaseColor1"),
	base("BaseDielectricMap2", "第 2 层底色", "Layer 2 base colour", "BaseColor2"),
	nrrc("NormalRoughnessCavityMapBase", "底层粗糙度与法线", "Bottom layer roughness and normal"),
	nrrc("NormalRoughnessCavityMap1", "第 1 层粗糙度与法线", "Layer 1 roughness and normal"),
	nrrc("NormalRoughnessCavityMap2", "第 2 层粗糙度与法线", "Layer 2 roughness and normal"),
	t("DirtWearMap", "污垢与磨损", "Dirt and wear", {"R": ("污垢与磨损的图案", "Pattern of dirt and wear")}),
	t("WearMap", "磨损", "Wear", {"R": ("磨损的图案", "Pattern of the wear")}),
	# Dissolve masters
	t("Dissolve_Map", "溶解顺序", "Dissolve order", {"R": ("溶解的先后，与 Dissolve_Rate 比较", "Order of dissolving, compared with Dissolve_Rate")}),
	t("Dissolve_NoiseMap", "溶解噪声", "Dissolve noise", {"R": ("各小块溶解时间的随机偏移", "Random time offset of each cell"), "G": ("小块的轮廓", "Cell outlines")}),
]


# lilToon masters: version 1 slots end in "Map" or have no suffix, version 2 slots end in "Tex" or start with "LIL_Mask"
def lil(names, *args, **kwargs):
	return [t(name, *args, **kwargs) for name in names]


LAYER_ALPHA = ("图层透明度", "Layer opacity")
SHADOW_ALPHA = ("使用这张贴图的比例，0 时用底色", "How much of this texture is used, 0 uses the base colour")
for number, zh, en in (("2nd", "第 2 层主色", "Main colour 2nd"), ("3rd", "第 3 层主色", "Main colour 3rd")):
	TEXTURES += lil(("LIL_Main" + number, f"LIL_Main{number}Tex"), zh, en, {"RGB": ("颜色", "Colour"), "A": LAYER_ALPHA})
for number, zh in (("1st", "1"), ("2nd", "2"), ("3rd", "3")):
	TEXTURES += lil(("LIL_Shadow" + number, f"LIL_Shadow{number}Tex"), f"第 {zh} 影颜色", f"Shadow colour {number}", {"RGB": ("影子颜色", "Shadow colour"), "A": SHADOW_ALPHA})
TEXTURES += lil(("LIL_MatCapMap", "LIL_MatCapTex"), "MatCap", "MatCap", {"RGB": ("颜色", "Colour"), "A": ("透明度", "Opacity")}, "按 MatCap UV 采样，不沿网格 UV。", "Sampled with MatCap UVs, not the mesh UVs.")
TEXTURES += lil(("LIL_MatCap2nd", "LIL_MatCap2ndTex"), "第 2 层 MatCap", "MatCap 2nd", {"RGB": ("颜色", "Colour"), "A": ("透明度", "Opacity")}, "按 MatCap UV 采样，不沿网格 UV。", "Sampled with MatCap UVs, not the mesh UVs.")
TEXTURES += lil(("LIL_GlitterColorMap", "LIL_GlitterColorTex"), "闪粉颜色", "Glitter colour", {"RGB": ("颜色", "Colour"), "A": ("透明度", "Opacity")})
TEXTURES += lil(("LIL_ReflectionColorMap", "LIL_ReflectionColorTex"), "高光颜色", "Reflection colour", {"RGB": ("高光颜色", "Highlight colour"), "A": ("透明度", "Opacity")})
TEXTURES += lil(("LIL_Bump2ndMap", "LIL_Bump2ndTex"), "第 2 层法线", "Normal map 2nd", {"RGB": ("法线（DirectX 格式）", "Normal (DirectX format)")})
TEXTURES += lil(("LIL_EmissiveMap", "LIL_EmissionTex"), "自发光", "Emission", {"RGB": ("发光颜色", "Emission colour")})
TEXTURES += [
	t("LIL_EmissionMaskMap", "自发光遮罩", "Emission mask", {"R": ("遮罩", "Mask")}),
	t("LIL_Emission2ndMap", "第 2 层自发光", "Emission 2nd", {"RGB": ("发光颜色", "Emission colour")}),
	t("LIL_Emission2ndMaskMap", "第 2 层自发光遮罩", "Emission 2nd mask", {"R": ("遮罩", "Mask")}),
]
MASKS = {
	"rim": ("边缘光", "Rim light"), "matcap": ("MatCap", "MatCap"), "matcap2": ("第 2 层 MatCap", "MatCap 2nd"), "backlight": ("逆光", "Backlight"),
	"blur": ("影子模糊", "Shadow blur"), "main2": ("第 2 层主色", "Main colour 2nd"), "main3": ("第 3 层主色", "Main colour 3rd"),
	"border1": ("第 1 影边界", "Shadow 1st border"), "border2": ("第 2 影边界", "Shadow 2nd border"), "border3": ("第 3 影边界", "Shadow 3rd border"),
	"strength": ("影子强度", "Shadow strength"), "rimshade": ("边缘阴影", "Rim shade"), "smooth": ("光滑度", "Smoothness"), "metal": ("金属度", "Metallic"),
	"bump2": ("第 2 层法线强度", "Normal map 2nd strength"),
}
for name, zh, en, channels in (
	("LIL_MaskMap", "lilToon 遮罩 1", "lilToon masks 1", ("rim", "matcap", "backlight", "blur")),
	("LIL_Mask2Map", "lilToon 遮罩 2", "lilToon masks 2", ("main2", "border1", "border2", "strength")),
	("LIL_Mask3Map", "lilToon 遮罩 3", "lilToon masks 3", ("matcap2", "main3", "rimshade", "border3")),
	("LIL_Mask4Map", "lilToon 遮罩 4", "lilToon masks 4", ("smooth", "metal", "bump2")),
	("LIL_MaskShadow", "影子遮罩", "Shadow masks", ("border1", "border2", "border3", "strength")),
	("LIL_MaskLayer", "图层遮罩", "Layer masks", ("main2", "main3", "matcap", "matcap2")),
	("LIL_MaskRim", "边缘光遮罩", "Rim masks", ("rim", "rimshade", "backlight", "blur")),
	("LIL_MaskSurface", "表面遮罩", "Surface masks", ("smooth", "metal", "bump2")),
):
	TEXTURES.append(t(name, zh, en, {key: MASKS[mask] for key, mask in zip("RGBA", channels)}))

PROFILE = {
	"format": 1,
	"id": "re4_common",
	"dictionary": True,
	"source": "tools/gen_re4_common.py (RE4 master pixel shaders)",
	"label": {"zh": "生化危机 4 通用贴图槽", "en": "RE4 shared texture slots"},
	"textures": TEXTURES,
}

if __name__ == "__main__":
	names = [item["texture"] for item in TEXTURES]
	assert len(names) == len(set(names)), [n for n in names if names.count(n) > 1]
	with open(OUT, "w", encoding="utf-8", newline="\n") as file:
		json.dump(PROFILE, file, ensure_ascii=False, indent=1)
		file.write("\n")
	print("wrote", os.path.normpath(OUT), len(names), "texture slots")
