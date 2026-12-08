"""Write the MH Wilds shared parameter dictionary (param_profiles/MHWILDS/wilds_common.json).

The dictionary describes parameters by name, so every Wilds material whose master
shares a name with Base_Equip gets the meaning. Formulas come from the Base_Equip /
VFXwe GBuffer pixel shaders traced for the MDF preview (see the comments in
modules/mdf/blender_nodes_re_mdf.py) and from the MMTR skill notes.
Parameters whose effect is not known are left out.

Usage: python -I tools/gen_wilds_common.py
"""
import json
import os

OUT = os.path.join(os.path.dirname(__file__), "..", "modules", "mdf", "param_profiles", "MHWILDS", "wilds_common.json")

SECTIONS = [
	("base", "基础", "Base"),
	("alpha", "透明", "Opacity"),
	("light", "透光与遮蔽", "Translucency and occlusion"),
	("emit", "自发光", "Emission"),
	("detail", "细节层", "Detail layers"),
	("colorlayer", "颜色层", "Colour layers"),
	("fx", "薄膜、绒光与假折射", "Film, fuzz and fake refraction"),
	("multiblend", "MultiBlend", "MultiBlend"),
	("skin", "皮肤", "Skin"),
	("hair", "头发", "Hair"),
	("fur", "壳层毛皮", "Shell fur"),
	("engine", "引擎与运行时", "Engine and runtime"),
]


def p(param, zh, en, kind="float", note_zh=None, note_en=None, **extra):
	item = {"param": param, "kind": kind, "label": {"zh": zh, "en": en}}
	if note_zh:
		item["note"] = {"zh": note_zh, "en": note_en or ""}
	item.update(extra)
	return item


def group(id, section, zh, en, params, note_zh=None, note_en=None, **extra):
	entry = {"id": id, "section": section, "label": {"zh": zh, "en": en}, "params": params}
	if note_zh:
		entry["note"] = {"zh": note_zh, "en": note_en or ""}
	entry.update(extra)
	return entry


GROUPS = [
	group("base_surface", "base", "表面", "Surface", [
		p("ColorParam", "底色乘数", "Base colour multiplier", "color",
		  "RGB 乘底色贴图；A 乘进透明度。", "RGB multiplies the base colour map; A multiplies opacity.", channels="rgba"),
		p("RoughnessParam", "粗糙度", "Roughness",
		  "粗糙度 = RoughnessParam × NRRO.R。用 Null NRRO 时约为 RoughnessParam × 0.5。",
		  "Roughness = RoughnessParam × NRRO.R; about RoughnessParam × 0.5 with a null NRRO."),
		p("MetalParam", "金属度", "Metalness",
		  "金属度 = MetalParam × (1 − BaseDielectricMap.A)。A 越高越不像金属；为 0 时整个材质都不是金属。SkinEdit 不使用 MetalParam，它的 BaseDielectricMap.A 是 SkinMap 权重。",
		  "Metalness = MetalParam × (1 − BaseDielectricMap.A). Higher A is less metallic; 0 makes the whole material dielectric. SkinEdit ignores MetalParam; there BaseDielectricMap.A weights the SkinMap."),
		p("ChangeUV", "底色等改用第二套 UV", "Base maps on UV2", "bool",
		  "大于 0 时底色、NRRO、ATOS 改用第二套 UV 采样。", "Above 0 the base colour, NRRO and ATOS maps sample the second UV set."),
		p("BackFaceFlipNormal", "背面翻转法线", "Flip back-face normal", "bool",
		  "背面的着色法线取反，双面材质的背面受光方向正确。只在有光照时可见。",
		  "Negates the shading normal on back faces so two-sided materials light correctly from behind. Visible only under lighting."),
	]),
	group("alpha", "alpha", "透明度", "Opacity", [
		p("AlphaAdjust", "透明度对比", "Opacity contrast",
		  "透明度 = lerp(saturate(2R − 1), saturate(2R), AlphaAdjust) × ColorParam.a，R 为 ATOS.R。0.5 时等于原值；0 时 R 低于 0.5 处全透明；1 时 R 高于 0.5 处全不透明。",
		  "Opacity = lerp(saturate(2R − 1), saturate(2R), AlphaAdjust) × ColorParam.a with R = ATOS.R. 0.5 keeps R; 0 clears everything below 0.5; 1 makes everything above 0.5 opaque."),
		p("AlphaTest_Ref", "裁剪阈值", "Alpha test threshold",
		  "透明度低于该值的像素被裁掉。", "Pixels with opacity below this value are cut."),
		p("UseTempDither", "时域抖动透明", "Temporal dither opacity", "bool",
		  "大于 0 时不按阈值裁剪，改为抖动：像素保留的概率约等于透明度，AlphaTest_Ref 不起作用。",
		  "Above 0 opacity becomes dithering instead of a threshold: a pixel stays with a probability close to its opacity, and AlphaTest_Ref is ignored."),
		p("DitherShift", "抖动偏移", "Dither shift", note_zh="抖动图案的偏移，由引擎使用。", note_en="Offset of the dither pattern, used by the engine.", tier="more"),
	]),
	group("ao", "light", "AO", "Ambient occlusion", [
		p("OcclusionParam", "AO 强度", "AO strength",
		  "AO = 1 − OcclusionParam × (1 − min(NRRO.B, ATOS.B))。0 时不起作用，常见值 1；大于 1 时暗处可能全黑。AO 只压暗环境光。",
		  "AO = 1 − OcclusionParam × (1 − min(NRRO.B, ATOS.B)). 0 turns it off, 1 is usual; above 1 dark areas can go fully black. AO darkens ambient light only."),
		p("UseAOSecondaryUV", "AO 用第二套 UV", "AO on UV2", "bool",
		  "1 时 NRRO.B 与 ATOS.B 的 AO 改用第二套 UV 采样。AO 画在第一套 UV 上时设为 0。",
		  "1 samples the AO in NRRO.B and ATOS.B on the second UV set. Keep 0 when the AO is on the first UV set."),
		p("AO_to_Cavity", "AO 转缝隙遮蔽", "AO to cavity",
		  "大于 0 时由 AO 另算一项遮蔽 smoothstep(0, AO_to_Cavity / 8, AO) 写入 GBuffer，用于压暗缝隙中的反射。",
		  "Above 0 a second occlusion smoothstep(0, AO_to_Cavity / 8, AO) goes to the GBuffer and darkens reflections in crevices.", tier="more"),
		p("HorizonFade", "反射地平线衰减", "Horizon fade",
		  "按反射方向与几何表面的夹角压暗反射，减少法线贴图造成的穿出表面的反射。",
		  "Darkens reflections that point below the geometric surface, which normal maps can cause.", tier="more"),
	]),
	group("translucent", "light", "透光与 SSS", "Translucency and SSS", [
		p("TranslucentParam", "透光强度", "Translucency", note_zh="乘 ATOS.G。ATOS.G 为 0 处不透光。", note_en="Multiplies ATOS.G; no translucency where ATOS.G is 0."),
		p("Use_RimTranslucent", "边缘透光", "Rim translucency", "bool",
		  "开启后透光量乘 (1 − |N·V|)^RimTrasnlucent_Power，只在边缘透光。", "Multiplies translucency by (1 − |N·V|)^RimTrasnlucent_Power so only the rim lets light through."),
		p("RimTrasnlucent_Power", "边缘透光指数", "Rim translucency power", note_zh="越大透光越集中在边缘。", note_en="Higher values keep translucency closer to the rim."),
		p("RimTranslucent_NormalBlend", "边缘透光法线混合", "Rim translucency normal blend",
		  "计算边缘时几何法线与着色法线的混合：0 用几何法线，1 用法线贴图后的法线。", "Normal used for the rim: 0 geometry normal, 1 the normal-mapped normal."),
		p("Use_AntiTranslucent_Diffuse", "透光补偿底色", "Translucency diffuse compensation", "bool",
		  "按透光量提亮底色（底色 / (0.78 − 0.23 × 粗糙度)），抵消透光造成的变暗。", "Brightens the base colour by the translucency amount (base / (0.78 − 0.23 × roughness)) to offset the darkening translucency causes."),
		p("SSSParam", "SSS 强度", "SSS strength", note_zh="乘 ATOS.A，抬亮暗面；为 0 时暗面更暗。", note_en="Multiplies ATOS.A and lifts the shadowed side; 0 makes it darker."),
		p("SSSProfile", "SSS 配置", "SSS profile", note_zh="使用的次表面散射配置编号。", note_en="Index of the subsurface scattering profile used.", tier="more"),
	]),
	group("emit_main", "emit", "自发光", "Emission", [
		p("Emissive_Color", "自发光颜色", "Emission colour", "color",
		  "乘 EmissiveMap，用来给自发光调色。A 小于 1 时作为底色转自发光的亮度阈值。",
		  "Multiplies EmissiveMap to tint the emission. Below 1, A is the brightness threshold for base colour to emission.", channels="rgba"),
		p("Emissive_Intensity", "自发光强度", "Emission intensity",
		  "自发光 = EmissiveMap × Emissive_Color × Emissive_Intensity × 2^Emissive_Power。", "Emission = EmissiveMap × Emissive_Color × Emissive_Intensity × 2^Emissive_Power."),
		p("Emissive_Power", "自发光指数", "Emission power",
		  "以 2 为底的指数：1 为 ×2，7.5 约为 ×181。", "Power of two: 1 is ×2, 7.5 is about ×181."),
		p("UseCounterExposureEmit", "抵消曝光", "Counter exposure", "bool",
		  "0 时自发光随自动曝光变化，暗处显亮、亮处不显；1 时除以曝光，明暗场景中亮度基本不变。",
		  "0 lets the emission follow auto exposure, bright in the dark and faint in daylight; 1 divides by exposure so it looks the same everywhere."),
		p("CounterExposureEmit_Blend", "抵消曝光比例", "Counter exposure blend",
		  "按 6 次方生效：1 完全抵消，0.75 只抵消约 18%。", "Applied to the 6th power: 1 cancels exposure fully, 0.75 only about 18%."),
	]),
	group("emit_anim", "emit", "呼吸与流动发光", "Pulsing and moving emission", [
		p("AnimEmit_Min", "呼吸最暗倍率", "Pulse minimum",
		  "亮度在 ×AnimEmit_Min 与 ×1 之间往复。1 关闭呼吸；0 时最暗处完全不发光。",
		  "Brightness cycles between ×AnimEmit_Min and ×1. 1 turns pulsing off; 0 goes fully dark at the low point."),
		p("AnimEmit_Speed", "呼吸速度", "Pulse speed"),
		p("UseWaveEmit", "呼吸带相位", "Pulse phase from FxMap", "bool",
		  "1 时按 FxMap.B 给各处的呼吸加相位差（乘 AnimEmitWave），亮度像波一样移动。", "1 offsets the pulse phase by FxMap.B (times AnimEmitWave) so the brightness travels like a wave."),
		p("AnimEmitWave", "呼吸相位倍率", "Pulse phase scale"),
		p("Use_MoveEmit", "移动发光", "Moving emission", "bool",
		  "大于 0 时改用移动发光代替呼吸：按 FxMap.B 的分布显示一条亮带。", "Above 0 replaces pulsing with a moving band of light along the FxMap.B gradient."),
		p("MoveEmit", "亮带位置", "Band position", note_zh="0～1，亮带沿 FxMap.B 推进的位置。", note_en="0–1, where the band sits along FxMap.B."),
		p("MoveEmit_Width", "亮带宽度", "Band width"),
		p("Use_WaveMove", "亮带改为波形", "Wave band", "bool",
		  "1 时亮带改为余弦波形 (0.5 + 0.5 cos((MoveEmit + FxMap.B) / 宽度))³，重复出现。", "1 makes the band a repeating cosine wave (0.5 + 0.5 cos((MoveEmit + FxMap.B) / width))³."),
	]),
	group("emit_basecolor", "emit", "底色转自发光", "Base colour to emission", [
		p("Use_Basecolor_to_Emissive", "底色转自发光", "Base colour to emission", "bool",
		  "开启后按 EmissiveMap × Emissive_Color 的最大分量 r，把底色 × r 作为自发光，底色相应变暗。",
		  "Uses r, the largest component of EmissiveMap × Emissive_Color: the emission becomes base colour × r and the base colour darkens by the same amount."),
		p("Fix_BaseColor_to_Emissive", "保留底色", "Keep base colour", "bool",
		  "旧版模板（.240906211）中为 1 时底色不变暗；新版模板总是变暗，此项不起作用。",
		  "In the older .240906211 masters 1 keeps the base colour; newer masters always darken it and ignore this.", tier="more"),
		p("Use_Basecolor_Mask", "按底色亮度遮罩", "Base colour mask", "bool",
		  "开启后转自发光的量再乘 smoothstep((底色最大分量 − Min) / (Max − Min))，只让亮的底色发光。",
		  "Scales the converted amount by smoothstep((max base component − Min) / (Max − Min)) so only bright base colour glows."),
		p("Basecolor_Mask_Min", "亮度遮罩下限", "Mask minimum"),
		p("Basecolor_Mask_Max", "亮度遮罩上限", "Mask maximum"),
	]),
	group("detail_global", "detail", "细节层总控", "Detail controls", [
		p("UseDetail", "细节层总开关", "Detail layers on", "bool",
		  "细节层用 Detail_ALBD / Detail_NRRH 贴图在 DetailMaskMap 的 R、G、B、A 四个通道遮罩的区域上叠加细节底色、粗糙度、金属度与法线。",
		  "Detail layers lay Detail_ALBD / Detail_NRRH maps over the areas masked by the R, G, B and A channels of DetailMaskMap: colour, roughness, metalness and normal."),
		p("ModulateColor", "细节色调制底色", "Modulate base colour", "bool",
		  "1 时 R、G、B 层的结果以 2 × 底色 × 细节 叠加（0.5 灰不改变底色）；0 时直接替换。A 层总是替换。",
		  "1 applies the R, G and B layers as 2 × base × detail (mid grey keeps the base); 0 replaces. The A layer always replaces."),
		p("useOPM", "遮罩参与阈值", "Mask in threshold", "bool",
		  "1 时遮罩先乘进覆盖度再与 DetailAlphaRef 比较，边缘随遮罩变化；0 时比较后再乘遮罩。",
		  "1 multiplies the mask into the coverage before the DetailAlphaRef test, so edges follow the mask; 0 applies the mask after the test."),
		p("Use_SecodaryUV_DetailMask", "细节遮罩用第二套 UV", "Detail mask on UV2", "bool",
		  "大于 0 时 DetailMaskMap 用第二套 UV 采样。", "Above 0 DetailMaskMap samples the second UV set."),
	]),
]

for c in "RGBA":
	GROUPS.append(group(f"detail_{c}", "detail", f"细节层 {c}", f"Detail layer {c}", [
		p(f"Use_{c}", "开关", "On", "bool", f"遮罩为 DetailMaskMap.{c}；不用细节层时设为 0。", f"Masked by DetailMaskMap.{c}; set 0 when the layer is unused."),
		p(f"DetailTile_{c}", "平铺", "Tiling", note_zh="细节贴图的平铺次数（乘第一套 UV）。", note_en="Tiling of the detail maps on the first UV set."),
		p(f"UseFlip_{c}", "交换 UV", "Swap UV", "bool", "1 时交换 UV 的 X、Y，细节方向转 90°。", "1 swaps U and V, turning the detail 90°."),
		p(f"UseUV_ScaleOffset_{c}", "使用 UV 缩放偏移", "Use UV scale offset", "bool", f"开启后再乘 UV_ScaleOffset_{c}。", f"Applies UV_ScaleOffset_{c} on top of the tiling."),
		p(f"UV_ScaleOffset_{c}", "UV 缩放偏移", "UV scale offset", "vec",
		  labels={"zh": ["缩放 U", "缩放 V", "偏移 U", "偏移 V"], "en": ["Scale U", "Scale V", "Offset U", "Offset V"]}),
		p(f"Detail_Color_{c}", "细节颜色", "Detail colour", "color",
		  "细节底色 = (2 × RGB × √Detail_ALBD)²，A 为对底色的混合量。", "Detail colour = (2 × RGB × √Detail_ALBD)²; A is how much it covers the base colour.", channels="rgba"),
		p(f"Detail_Roughness_{c}", "细节粗糙度", "Detail roughness", note_zh="细节粗糙度 = 2 × Detail_NRRH.R × 此值。", note_en="Detail roughness = 2 × Detail_NRRH.R × this value."),
		p(f"Detail_Roughness_Blend_{c}", "粗糙度混合", "Roughness blend", note_zh="细节粗糙度对原粗糙度的混合量。", note_en="How much the detail roughness replaces the base roughness."),
		p(f"Detail_Metal_{c}", "细节金属度", "Detail metalness", note_zh="细节金属度 = 2 × (1 − Detail_ALBD.A) × 此值。", note_en="Detail metalness = 2 × (1 − Detail_ALBD.A) × this value."),
		p(f"DetailNormal_{c}", "细节法线强度", "Detail normal strength"),
		p(f"UseThrough_Normal_{c}", "叠加法线", "Add to normal", "bool", "1 时细节法线叠在下层法线上；0 时替换下层法线。", "1 adds the detail normal to the normal below; 0 replaces it."),
		p(f"UseOpacity_{c}", "按高度覆盖", "Height coverage", "bool", "1 时以 Detail_NRRH.B（高度 / 覆盖）作为该层的覆盖度。", "1 uses Detail_NRRH.B (height or coverage) as this layer's coverage."),
		p(f"PrevHeight_{c}", "与下层比高度", "Height against lower layers", note_zh="大于 0 时按下层累积的高度裁掉被盖住的部分，做出高度混合。", note_en="Above 0 cuts this layer where the accumulated height of the layers below is higher, for height blending."),
		p(f"DetailAlphaRef_{c}", "覆盖阈值", "Coverage threshold", note_zh="覆盖度与此值比较决定该层出现的范围，越大覆盖越多。", note_en="Coverage is compared with this value; higher shows more of the layer."),
		p(f"DetailAlphaWidth_{c}", "边缘柔和", "Edge softness", note_zh="阈值过渡的宽度，0 为硬边。", note_en="Width of the threshold transition; 0 is a hard edge."),
	]))

GROUPS += [
	group("colorlayer", "colorlayer", "颜色层", "Colour layers", [
		p("ColorLayer_R", "R 区颜色", "R area colour", "color", "RGB 为该区的颜色，A 为混合量。", "RGB is the colour of the area, A how much it covers.", channels="rgba"),
		p("ColorLayer_G", "G 区颜色", "G area colour", "color", channels="rgba"),
		p("ColorLayer_B", "B 区颜色", "B area colour", "color", channels="rgba"),
		p("ColorLayer_A", "A 区颜色", "A area colour", "color", channels="rgba"),
		p("ColorLayer_Mask_Width", "遮罩边缘宽度", "Mask edge width", "vec",
		  "四个分量分别对应 R、G、B、A 区，控制遮罩过渡的宽度。", "One component per R, G, B, A area: width of the mask transition.",
		  labels={"zh": ["R 区", "G 区", "B 区", "A 区"], "en": ["R area", "G area", "B area", "A area"]}),
		p("ColorLayer_Mask_Fade", "遮罩范围", "Mask range", "vec",
		  "四个分量对应 R、G、B、A 区，越大该区覆盖越多。", "One component per area; higher covers more.",
		  labels={"zh": ["R 区", "G 区", "B 区", "A 区"], "en": ["R area", "G area", "B area", "A area"]}),
		p("ColorLayer_Roughness", "各区粗糙度倍率", "Area roughness multiplier", "vec",
		  "该区内粗糙度乘的倍率，按各区颜色的 A 混合。", "Roughness multiplier inside each area, blended by the area colour's A.",
		  labels={"zh": ["R 区", "G 区", "B 区", "A 区"], "en": ["R area", "G area", "B area", "A area"]}),
		p("UseOverRay_ColorLayer", "叠加方式", "Overlay mode", "bool",
		  "1 时颜色以 2 × 底色 × 颜色 叠加（0.5 灰不改变）；0 时直接替换底色。", "1 applies the colour as 2 × base × colour (mid grey keeps the base); 0 replaces the base colour."),
		p("UseSecondaryUV_ColorLayer_MaskMap", "遮罩用第二套 UV", "Mask on UV2", "bool"),
	], note_zh="ColorLayer_MaskMap 的 R、G、B、A 四个通道是四个区域，各自染上 ColorLayer_R / G / B / A 的颜色。",
	   note_en="The R, G, B and A channels of ColorLayer_MaskMap are four areas, each tinted with ColorLayer_R / G / B / A."),
	group("film", "fx", "薄膜（彩虹膜）", "Thin film", [
		p("Film_Thickness", "薄膜厚度", "Film thickness", note_zh="乘 FxMap.R；为 0 时没有薄膜。", note_en="Multiplies FxMap.R; 0 means no film."),
		p("Thickness_Scale", "厚度倍率", "Thickness scale", tier="more"),
		p("Film_IOR", "薄膜折射率", "Film IOR", note_zh="决定干涉出的颜色。", note_en="Sets the interference colours."),
		p("Film_Blend", "薄膜混合", "Film blend", note_zh="薄膜颜色对底色的混合量，乘 FxMap.R。", note_en="How much the film colour covers the base colour, times FxMap.R."),
		p("UseBaseColorFilm", "按底色生成薄膜", "Film from base colour", "bool",
		  "1 时折射率按底色的色相与饱和度偏移，薄膜颜色跟随底色。", "1 shifts the IOR by the hue and saturation of the base colour so the film follows it."),
		p("FullFIlm", "完全薄膜", "Full film", "bool", "1 时底色完全换成薄膜颜色。", "1 replaces the base colour with the film colour."),
	]),
	group("fuzz", "fx", "绒光", "Fuzz", [
		p("Fuzz_Blend", "绒光强度", "Fuzz strength", note_zh="视角边缘的绒面高光（类似布料 sheen），FxMap.A 为遮罩。", note_en="Velvet-like rim sheen, masked by FxMap.A."),
		p("Fuzz_Roughness", "绒光粗糙度", "Fuzz roughness"),
	]),
	group("fakerefraction", "fx", "假折射", "Fake refraction", [
		p("FakeRefraction_Blend", "假折射强度", "Fake refraction strength",
		  "底色 = lerp(底色, 2 × 底色 × PanoramaMap, FakeRefraction_Blend × FxMap.G)。PanoramaMap 按视线与法线采样，不沿网格 UV。",
		  "Base = lerp(base, 2 × base × PanoramaMap, FakeRefraction_Blend × FxMap.G). PanoramaMap is sampled by view and normal, not by mesh UV."),
		p("Refraction_Index", "折射偏移", "Refraction offset", note_zh="采样 PanoramaMap 的方向 = 视线 − Refraction_Index × 法线。", note_en="PanoramaMap direction = view − Refraction_Index × normal."),
	]),
	group("multiblend", "multiblend", "MultiBlend", "MultiBlend", [
		p("Blend_num", "层数", "Layer count", note_zh="使用的 MultiBlend 层数，最多 32。", note_en="Number of MultiBlend layers used, up to 32."),
		*[p(f"Blend_{letter}", f"第 {i * 4 + 1}～{i * 4 + 4} 层权重", f"Layer {i * 4 + 1}–{i * 4 + 4} weights", "vec",
		    "每个分量是一层的权重，层的范围来自材质绑定的 GPBF。原版几乎全为 0。",
		    "One weight per layer; the layer rectangles come from the material's GPBF. Almost always 0 in vanilla.")
		  for i, letter in enumerate("ABCDEFGH")],
		p("use_overlay", "叠加方式", "Overlay mode", "bool", "1 时以 2 × 底色 × 层颜色 叠加，法线叠加；0 时替换。", "1 multiplies (2 × base × layer) and adds normals; 0 replaces."),
		p("sRGB_Overlay", "按 sRGB 叠加", "Overlay in sRGB", "bool", "1 时叠加前把颜色转到 gamma 空间（^0.45），叠加后再转回。", "1 blends the colours in gamma space (^0.45) and converts back."),
		p("Blend_Contrast", "层边缘对比", "Layer edge contrast", note_zh="层贴图的 A 除以此值后做平滑过渡。", note_en="The layer map's alpha is divided by this before a smooth transition."),
		p("Blend_Alpha_Threshold", "层透明阈值", "Layer alpha threshold", note_zh="层贴图 A 高于此值处按层权重降低材质透明度。", note_en="Where the layer alpha exceeds this, the material's opacity drops by the layer weight."),
		p("Use_MultiBlend_NRRO", "层法线按 NRRO 解读", "Layer normal as NRRO", "bool",
		  "非 0 时 MultiBlend_NRMMap 按 NRRO 格式读取（含粗糙度）；0 时按普通法线读取。", "Non-zero reads MultiBlend_NRMMap as NRRO (with roughness); 0 reads a plain normal map."),
		p("Use_EmitMask", "层遮住自发光", "Layers mask emission", "bool", "开启后 MultiBlend 层覆盖处的自发光去掉。", "Removes emission where MultiBlend layers cover."),
	], note_zh="MultiBlend 是按矩形区域叠加的图集贴图层。游戏在修复 AMD 显卡崩溃的更新中把原版材质大多换成了不带 MultiBlend 的模板。",
	   note_en="MultiBlend lays atlas layers over rectangles. A game update that fixed an AMD crash moved most vanilla materials to masters without MultiBlend."),
	group("skin", "skin", "皮肤", "Skin", [
		p("AddColorUV", "肤色取色坐标", "Skin colour UV", "vec",
		  "SkinMap 不按网格 UV 采样，只在 AddColorUV.xy 这一个坐标上取色，作为整个材质的肤色乘数。取到 0.5 灰时底色不变；BaseDielectricMap.A 为 0 的地方不受影响。",
		  "SkinMap is not sampled with the mesh UVs: one colour is read at AddColorUV.xy and multiplies the whole material. A 0.5 grey changes nothing; areas where BaseDielectricMap.A is 0 are unaffected."),
		p("NormalBlendParam", "混合法线强度", "Blend normal strength",
		  note_zh="大于 0 读 BlendNormalMap 的 RG，小于 0 读 BA，为 0 不读取。偏移量 = 2 × |NormalBlendParam| × (通道 − 128/255)，加在基础法线 XY 上。",
		  note_en="Above 0 reads BlendNormalMap RG, below 0 reads BA, 0 reads nothing. Offset = 2 × |NormalBlendParam| × (channel − 128/255), added to the base normal XY."),
	]),
	group("hair_specular", "hair", "头发高光", "Hair highlights", [
		p("LightDirection", "高光光向", "Highlight light direction", "vec",
		  "固定的世界方向（Y 向上），不跟随场景光源。高光仍受引擎光照与阴影影响。",
		  "A fixed world direction (Y up); it does not follow the scene lights. The highlights are still lit and shadowed by the engine."),
		p("UseFlowMap", "使用发丝走向贴图", "Use flow map", "bool",
		  "为 1 时发丝方向取 HairFlowMap 的 RGB（中心 127/255）；为 0 时取网格的副切线。",
		  "At 1 the strand direction comes from HairFlowMap RGB (centre 127/255); at 0 from the mesh bitangent."),
		p("Primaly_Anisotropy", "高光沿发丝的偏移", "Highlight shift",
		  "两层高光共用的起点：沿法线移动高光在发丝上的位置。",
		  "Shared starting point of both lobes: moves the highlight along the strand through the normal."),
		p("Specular_ShiftOffset", "主高光抖动", "Primary shift jitter",
		  "主高光位置 = Primaly_Anisotropy − Specular_ShiftOffset × (2 × HSS.B − 254/255)，按 HSS 贴图的 B 通道逐根错开。",
		  "Primary position = Primaly_Anisotropy − Specular_ShiftOffset × (2 × HSS.B − 254/255), staggered per strand by the HSS map B channel."),
		p("Secondary_ShiftOffset", "副高光抖动", "Secondary shift jitter",
		  "副高光的同一公式，用 Secondary_ShiftOffset。", "The same formula for the secondary lobe, with Secondary_ShiftOffset."),
		p("PrimalySpec_Sharpness", "主高光锐度", "Primary sharpness", note_zh="越大高光越窄。", note_en="Higher is narrower."),
		p("SecondarySpec_Sharpness", "副高光锐度", "Secondary sharpness", note_zh="越大高光越窄。", note_en="Higher is narrower."),
		p("PrimalySpecularColor", "主高光颜色", "Primary highlight colour", "color",
		  "RGB 是主高光颜色。A 控制 AO 对高光的压暗：高光遮罩 = HSS.G × (2AO + (1 − 2AO) × A)，A 为 1 时不受 AO 影响。",
		  "RGB is the primary highlight colour. A sets how much AO dims the highlights: mask = HSS.G × (2AO + (1 − 2AO) × A); at 1 AO has no effect.", channels="rgba"),
		p("Secondary_Specular_Intensity", "副高光强度", "Secondary intensity",
		  "副高光的颜色取自底色，乘以此强度。", "The secondary lobe takes the base colour, multiplied by this intensity."),
		p("Basecolor_Fade", "底色保留", "Base colour keep",
		  "输出 = 底色 × Basecolor_Fade + 高光 × 遮罩。小于 1 时底色变暗，高光更突出。",
		  "Output = base × Basecolor_Fade + highlights × mask. Below 1 the base darkens and the highlights stand out."),
		p("UseVertexColor_mask", "顶点色 A 作高光遮罩", "Vertex alpha mask", "bool",
		  "大于 0 时高光再乘以顶点色的 A。", "Above 0 the highlights are also multiplied by the vertex colour alpha."),
		p("Use_DefaultSpecular", "叠加普通高光", "Add default specular", "bool",
		  "大于 0 时在发丝高光之外再加一层普通 PBR 高光。", "Above 0 a regular PBR specular layer is added on top of the hair highlights."),
	]),
	group("hair_shade", "hair", "头发阴影与边缘", "Hair shadow and edges", [
		p("DeepShadowColor", "深层阴影颜色", "Deep shadow colour", "color",
		  "AO 暗处的底色 = 底色 × lerp(RGB, 1, AO)，按 A 混入。A 同时把写给光照的 AO 抬向 1，避免重复压暗。",
		  "Occluded base colour = base × lerp(RGB, 1, AO), mixed in by A. A also lifts the AO given to lighting towards 1 so it is not darkened twice.", channels="rgba"),
		p("Use_DefaultAlpha", "使用普通透明度", "Default alpha", "bool",
		  "为 0 时透明度经过下面的边缘淡出与 AO 淡出；大于 0 时只用普通透明度。",
		  "At 0 opacity goes through the edge and AO fades below; above 0 only the plain opacity is used."),
		p("EdgeFade", "边缘淡出", "Edge fade",
		  "按 |N·V| 淡出侧面的发片，只影响透明裁剪，不影响高光。", "Fades strands seen edge-on by |N·V|; affects clipping only, not highlights."),
		p("EdgeWidth", "边缘淡出宽度", "Edge fade width", note_zh="EdgeFade 的过渡宽度，0 按极小值处理。", note_en="Transition width of EdgeFade; 0 is treated as a tiny value."),
		p("AO_Fade_Alpha", "AO 淡出透明度", "AO alpha fade",
		  "AO 暗的地方改变透明度的过渡曲线：a + (1 − AO) × AO_Fade_Alpha × (3·sat(2a) − a − 2·sat(2a − 1))。",
		  "Reshapes opacity where AO is dark: a + (1 − AO) × AO_Fade_Alpha × (3·sat(2a) − a − 2·sat(2a − 1))."),
		p("Hair_Height_Depth", "高度深度（PDO）", "Height depth (PDO)", note_zh="Hair_NoPDO 不读取此参数。", note_en="Not read by Hair_NoPDO."),
		p("UseAO_Height", "AO 用高度（PDO）", "AO from height (PDO)", "bool", "Hair_NoPDO 不读取此参数。", "Not read by Hair_NoPDO."),
	]),
	group("fur", "fur", "壳层毛皮", "Shell fur", [
		p("Fur_Density", "毛丝密度", "Fur density",
		  "噪声 UV = UV0 × Fur_Density，决定毛丝粗细。按每 UV 单位的世界长度换算：原版 022 fur02 每 UV 单位约 1.45 m 时为 35。",
		  "Noise UV = UV0 × Fur_Density; sets how fine the strands are. Scale it by the world length per UV unit: vanilla 022 fur02 uses 35 at about 1.45 m per UV unit.",
		  min=-8, max=35),
		p("Fur_Push", "壳层外推", "Shell push",
		  "壳层沿 (1 + Fur_Stand) × 法线 − 梳毛方向 外推 FurFlowMap.B × 高度 × Fur_Push。与 sfur 的 ShellHeight 叠加，过大时毛变长变厚。",
		  "Shells are pushed along (1 + Fur_Stand) × normal − comb direction by FurFlowMap.B × height × Fur_Push. Adds to the sfur ShellHeight; too much makes the fur long and thick.",
		  min=0, max=0.03),
		p("Fur_Stand", "毛竖立", "Fur stand",
		  "外推方向里法线的权重。为 0 时毛贴在表面，像磨砂；短绒约 0.04。",
		  "Weight of the normal in the push direction. At 0 the fur lies flat and looks frosted; short fluff uses about 0.04.",
		  min=0, max=1),
		p("FurKink", "毛丝扭转", "Fur kink",
		  "噪声 UV 随壳层高度偏转，毛丝沿高度扭转，有梳理感。短绒约 0.07。",
		  "The noise UV turns with the shell height, so strands twist upwards and look combed. Short fluff uses about 0.07.",
		  min=0, max=0.55),
		p("FurNoise_Blend", "噪声调色", "Noise colour blend",
		  "FurNoiseMap.B 对颜色的调制，让明暗不匀。原版 0.5～0.56。",
		  "How much FurNoiseMap.B modulates the colour, for uneven shading. Vanilla uses 0.5–0.56.",
		  min=0.5, max=0.56),
		p("FurNormal_Blend", "噪声法线扰动", "Noise normal jitter",
		  "FurNoiseMap.RG 对法线的扰动，强度 = FurFlowMap.B × FurNormal_Blend × 10。",
		  "FurNoiseMap.RG jitters the normal with strength FurFlowMap.B × FurNormal_Blend × 10.",
		  min=0.01, max=1),
		p("FurAlpha_Fade", "毛丝随高度变化", "Strand fade with height",
		  "改变毛丝遮罩随壳层高度 h 的变化：用 h + 4 × FurAlpha_Fade × (h³ − h) 代替 h 与 FurNoiseMap.B 比较。",
		  "Changes how the strand mask follows the shell height h: h + 4 × FurAlpha_Fade × (h³ − h) replaces h in the comparison with FurNoiseMap.B.",
		  min=0, max=1),
		p("FurAlpha_Contrast", "毛丝边缘硬度", "Strand edge hardness",
		  "毛丝遮罩除以 (1 − FurAlpha_Contrast)，越接近 1 边缘越硬。原版常用 1。",
		  "The strand mask is divided by (1 − FurAlpha_Contrast); closer to 1 gives harder edges. Vanilla usually uses 1.",
		  min=0, max=1),
	]),
	group("hairover", "hair", "头发叠色", "Hair over colour", [
		p("UseHairOverMap", "使用叠色贴图", "Use over map", "bool",
		  "大于 0 时才采样 HairOverMap：RGB 乘底色，A 混合 HairOverColorA 与 B。为 0 时底色等于贴图原色。",
		  "HairOverMap is sampled only above 0: RGB multiplies the base colour, A blends HairOverColorA and B. At 0 the base colour is the map as is."),
		p("HairOverColorA", "叠色 A", "Over colour A", "color"),
		p("HairOverColorB", "叠色 B", "Over colour B", "color"),
		p("HairOverColorA_B_Contrast", "A / B 过渡对比", "A / B contrast"),
		p("HairOverColorA_B_Shift", "A / B 过渡偏移", "A / B shift"),
		p("PrimaryUV_OverMap", "叠色贴图用第一套 UV", "Over map on UV1", "bool",
		  "大于 0 时 HairOverMap 用第一套 UV，否则用第二套。", "Above 0 HairOverMap uses the first UV set, otherwise the second."),
	]),
	group("engine", "engine", "引擎与运行时", "Engine and runtime", [
		p("BB_Min", "包围盒最小值", "Bounding box min", "vec", "由引擎使用，不要改。", "Used by the engine; leave unchanged."),
		p("BB_Max", "包围盒最大值", "Bounding box max", "vec", "由引擎使用，不要改。", "Used by the engine; leave unchanged."),
		p("ObjectOffset", "物体偏移", "Object offset", "vec", "由引擎使用，不要改。", "Used by the engine; leave unchanged."),
		p("Use_InstanceID", "按实例编号", "Use instance ID", "bool", "由引擎使用。", "Used by the engine."),
		p("Wind_Effect_Scale", "风效果尺度", "Wind effect scale", note_zh="场景风场的顶点摆动，运行时生效。", note_en="Vertex sway from the scene wind, applied at runtime."),
		p("Wind_Effect_Speed", "风效果速度", "Wind effect speed"),
		p("Wind_Effect_Power", "风效果强度", "Wind effect power"),
		p("GpuWind_Intensity", "GPU 风强度", "GPU wind intensity"),
		p("WetBlend", "淋湿混合", "Wet blend", note_zh="下雨、涉水时由游戏写入。", note_en="Written by the game in rain or water."),
		p("Wet_Roughness", "淋湿粗糙度", "Wet roughness"),
		p("Wet_Basecolor_Blend", "淋湿底色变暗", "Wet base colour"),
		p("WetHeightMask_Width", "淋湿高度过渡", "Wet height width"),
		p("SandBlend", "沙尘混合", "Sand blend", note_zh="沾上沙尘时由游戏写入。", note_en="Written by the game when covered in sand."),
		p("Sand_Weight", "沙尘权重", "Sand weight"),
		p("Stain_ID", "污渍编号", "Stain ID", note_zh="运行时的污渍效果。", note_en="Runtime stain effect."),
		p("DynamicMat_Weight", "动态材质权重", "Dynamic material weight", note_zh="运行时的动态材质效果。", note_en="Runtime dynamic material effect."),
		p("DynamicMat_Tex_Tile", "动态材质平铺", "Dynamic material tiling"),
		p("Use_VertexColor_Offset", "顶点色偏移", "Vertex colour offset", "bool", "顶点色 RGB 存放位置数据，由运行时使用。", "Vertex colour RGB holds packed positions used at runtime."),
		p("CAPCOM_MATERIAL_RESERVE", "保留", "Reserved"),
		p("CAPCOM_MATERIAL_RESERVE0", "保留", "Reserved"),
		p("CAPCOM_MATERIAL_RESERVE1", "保留", "Reserved"),
		p("CAPCOM_MATERIAL_RESERVE2", "保留", "Reserved"),
	], tier="more"),
]

def t(texture, zh, en, channels=None, note_zh=None, note_en=None):
	"""A texture slot: channels maps "R"/"G"/"B"/"A"/"RGB" to (zh, en)."""
	item = {"texture": texture, "label": {"zh": zh, "en": en}}
	if channels:
		item["channels"] = [{"channel": key, "label": {"zh": value[0], "en": value[1]}} for key, value in channels.items()]
	if note_zh:
		item["note"] = {"zh": note_zh, "en": note_en or ""}
	return item


ENGINE_ZH, ENGINE_EN = "引擎与特效使用的贴图，保持原版路径。", "Used by the engine and effects; keep the vanilla path."
NRRO_NORMAL = ("法线（半八面体编码，与 A 一起）", "Normal (hemi-octahedral, with A)")
DETAIL_SLOTS = []
for c in "RGBA":
	DETAIL_SLOTS += [
		t("Detail_ALBD_" + c, f"细节层 {c} 底色", f"Detail {c} albedo",
		  {"RGB": ("细节底色，乘 Detail_Color_" + c, "Detail colour, times Detail_Color_" + c),
		   "A": ("介电权重：细节金属度 = 2 × (1 − A) × Detail_Metal_" + c, "Dielectric weight: detail metalness = 2 × (1 − A) × Detail_Metal_" + c)}),
		t("Detail_NRRH_" + c, f"细节层 {c} 法线粗糙度高度", f"Detail {c} normal, roughness, height",
		  {"R": ("粗糙度", "Roughness"), "G": NRRO_NORMAL, "B": ("高度或覆盖，不是 AO", "Height or coverage, not AO"), "A": ("法线（与 G 一起）", "Normal (with G)")}),
	]

TEXTURES = [
	t("BaseDielectricMap", "底色", "Base colour",
	  {"RGB": ("底色", "Base colour"),
	   "A": ("介电权重：A 越高越不像金属。SkinEdit 中是 SkinMap 权重", "Dielectric weight: higher A is less metallic. In SkinEdit it weights the SkinMap")}),
	t("BaseAlphaMap", "底色与透明度", "Base colour and alpha",
	  {"RGB": ("底色", "Base colour"), "A": ("透明度输入（头发等模板）", "Opacity input (hair and similar masters)")}),
	t("NormalRoughnessOcclusionMap", "NRRO：法线、粗糙度、AO", "NRRO: normal, roughness, AO",
	  {"R": ("粗糙度，乘 RoughnessParam", "Roughness, times RoughnessParam"), "G": NRRO_NORMAL, "B": ("AO", "AO"), "A": ("法线（与 G 一起）", "Normal (with G)")},
	  "普通法线贴图的 RG 不能直接放进 G / A，需要转换成半八面体编码。",
	  "A regular normal map's RG cannot go into G / A as is; convert it to the hemi-octahedral encoding."),
	t("AlphaTranslucentOcclusionSSSMap", "ATOS：透明度、透光、AO、SSS", "ATOS: alpha, translucency, AO, SSS",
	  {"R": ("透明度输入（依模板与渲染阶段，头发不读）", "Opacity input (depends on master and pass; hair does not read it)"),
	   "G": ("透光，乘 TranslucentParam", "Translucency, times TranslucentParam"), "B": ("AO", "AO"), "A": ("SSS，乘 SSSParam", "SSS, times SSSParam")},
	  "AO 取 NRRO.B 与 ATOS.B 中较小的一个。", "AO uses the smaller of NRRO.B and ATOS.B."),
	t("EmissiveMap", "自发光", "Emission",
	  {"RGB": ("发光颜色，乘 Emissive_Color 与强度", "Emission colour, times Emissive_Color and intensity"), "A": ("不读取", "Not read")}),
	t("FxMap", "特效遮罩", "Effect masks",
	  {"R": ("薄膜厚度", "Thin film thickness"), "G": ("假折射混合（PanoramaMap）", "Fake refraction blend (PanoramaMap)"),
	   "B": ("移动发光的分布", "Moving emission layout"), "A": ("Fuzz 绒光遮罩", "Fuzz mask")},
	  "不是 AO 贴图。", "Not an AO map."),
	t("PanoramaMap", "假折射全景图", "Fake refraction panorama", None,
	  "按视角与法线取球面坐标采样，不沿网格 UV；由 FxMap.G 与 FakeRefraction_Blend 控制。",
	  "Sampled with spherical coordinates from the view and normal, not the mesh UVs; weighted by FxMap.G and FakeRefraction_Blend."),
	t("DetailMaskMap", "细节层遮罩", "Detail masks",
	  {"R": ("细节层 R 的区域（Use_R）", "Detail layer R area (Use_R)"), "G": ("细节层 G 的区域（Use_G）", "Detail layer G area (Use_G)"),
	   "B": ("细节层 B 的区域（Use_B）", "Detail layer B area (Use_B)"), "A": ("细节层 A 的区域（Use_A）", "Detail layer A area (Use_A)")}),
	*DETAIL_SLOTS,
	t("ColorLayer_MaskMap", "颜色层遮罩", "Colour layer masks",
	  {"R": ("ColorLayer_R 的区域", "ColorLayer_R area"), "G": ("ColorLayer_G 的区域", "ColorLayer_G area"),
	   "B": ("ColorLayer_B 的区域", "ColorLayer_B area"), "A": ("ColorLayer_A 的区域", "ColorLayer_A area")},
	  "各通道经 ColorLayer_Mask_Width、ColorLayer_Mask_Fade 处理后给底色染色。",
	  "Each channel goes through ColorLayer_Mask_Width and ColorLayer_Mask_Fade, then tints the base colour."),
	t("MultiBlend_ALBDMap", "MultiBlend 底色", "MultiBlend albedo", None,
	  "MultiBlend 层的底色图集，区域由 MultiBlend_BAB 的 GPBF 决定。新做的材质建议用不带 MultiBlend 的模板。",
	  "Albedo atlas of the MultiBlend layer; its rectangles come from the MultiBlend_BAB GPBF. New materials are better on masters without MultiBlend."),
	t("MultiBlend_NRMMap", "MultiBlend 法线", "MultiBlend normal", None,
	  "Use_MultiBlend_NRRO 非 0 时按 NRRO 读取（R 粗糙度、G / A 法线），为 0 时按普通 RGB 法线读取。",
	  "Read as NRRO (R roughness, G / A normal) when Use_MultiBlend_NRRO is not 0, as a regular RGB normal map at 0."),
	t("SkinMap", "肤色", "Skin colour",
	  {"RGB": ("肤色乘数，只在 AddColorUV.xy 一点取色；0.5 灰不改变底色", "Skin multiplier, read at the single point AddColorUV.xy; 0.5 grey changes nothing"), "A": ("不读取", "Not read")}),
	t("BlendNormalMap", "混合法线", "Blend normal",
	  {"R": ("正向偏移 X", "Positive offset X"), "G": ("正向偏移 Y", "Positive offset Y"), "B": ("负向偏移 X", "Negative offset X"), "A": ("负向偏移 Y", "Negative offset Y")},
	  "NormalBlendParam 为正读 RG，为负读 BA，为 0 不读；中心 128/255。",
	  "NormalBlendParam above 0 reads RG, below 0 reads BA, 0 reads nothing; centre 128/255."),
	t("Hair_Height_SpecMask_Shift_Map", "HSS：头发高光遮罩与偏移", "HSS: hair highlight mask and shift",
	  {"R": ("不读取", "Not read"), "G": ("高光遮罩", "Highlight mask"), "B": ("主高光偏移，零点 127/255", "Primary highlight shift, zero at 127/255"), "A": ("不读取", "Not read")}),
	t("HairFlowMap", "发丝走向", "Hair flow",
	  {"RGB": ("切线空间的发丝方向，中心 127/255；UseFlowMap 为 1 时使用", "Tangent-space strand direction, centre 127/255; used when UseFlowMap is 1"), "A": ("不读取", "Not read")},
	  "和法线贴图是不同的数据，不能互换。", "Not the same data as a normal map; they cannot be swapped."),
	t("HairOverMap", "头发叠色", "Hair over colour",
	  {"RGB": ("叠色，乘底色", "Over colour, multiplies the base"), "A": ("混合 HairOverColorA 与 B", "Blends HairOverColorA and B")},
	  "UseHairOverMap 大于 0 时才采样。", "Sampled only when UseHairOverMap is above 0."),
	t("FurFlowMap", "梳毛方向", "Fur flow",
	  {"R": ("梳毛方向 X，0.5 为中性", "Comb direction X, 0.5 is neutral"), "G": ("梳毛方向 Y", "Comb direction Y"),
	   "B": ("毛长、外推、噪声强度的权重", "Weight of fur length, push and noise"), "A": ("不读取", "Not read")}),
	t("FurNoiseMap", "毛丝噪声", "Fur noise",
	  {"R": ("法线扰动 X", "Normal jitter X"), "G": ("法线扰动 Y", "Normal jitter Y"), "B": ("毛丝分布，与壳层高度比较得出毛丝", "Strand layout, compared with the shell height"), "A": ("不读取", "Not read")},
	  "原版用 MasterMaterial/Textures/FurNoise/FurPattern_*。", "Vanilla uses MasterMaterial/Textures/FurNoise/FurPattern_*."),
	t("MP_noise", "引擎噪声", "Engine noise", None, ENGINE_ZH, ENGINE_EN),
	t("noisemap", "引擎噪声", "Engine noise", None, ENGINE_ZH, ENGINE_EN),
	t("VFX_Texture2D", "特效贴图", "Effect texture", None, ENGINE_ZH, ENGINE_EN),
	t("VFX_Texture3D", "特效体积贴图", "Effect volume texture", None, ENGINE_ZH, ENGINE_EN),
	t("Wind_Effect_VolumeMap", "风场体积贴图", "Wind volume", None, ENGINE_ZH, ENGINE_EN),
]

PROFILE = {
	"format": 1,
	"id": "wilds_common",
	"dictionary": True,
	"source": "tools/gen_wilds_common.py (Base_Equip / VFXwe shader traces and MMTR notes)",
	"label": {"zh": "荒野通用参数", "en": "Wilds shared parameters"},
	"sections": [{"id": id, "label": {"zh": zh, "en": en}} for id, zh, en in SECTIONS],
	"groups": GROUPS,
	"textures": TEXTURES,
}

if __name__ == "__main__":
	os.makedirs(os.path.dirname(OUT), exist_ok=True)
	with open(OUT, "w", encoding="utf-8", newline="\n") as file:
		json.dump(PROFILE, file, ensure_ascii=False, indent=1)
		file.write("\n")
	names = [item["param"] for g in GROUPS for item in g["params"]]
	assert len(names) == len(set(names)), [n for n in names if names.count(n) > 1]
	textures = [item["texture"] for item in TEXTURES]
	assert len(textures) == len(set(textures))
	print("wrote", os.path.normpath(OUT), len(names), "parameters,", len(textures), "texture slots")
