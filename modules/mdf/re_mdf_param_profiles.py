"""Parameter meanings for MDF materials, read from material profile files.

A format 1 profile describes one or more parameters, components or texture
slots. Profiles live under param_profiles/<GAME> and follow the Armor Variant
Manager layout.

The material's parameter names and master path determine the profile.
- "all" names must all exist, "any" needs one of them, "none" must not exist.
- "master" lists master material paths; the material's mmtr path must be one
  of them (case, slashes, a leading "@" and the file version are ignored).
  Armor Variant Manager's generated profiles for vanilla masters use this.
- Of the main profiles that match, the highest "priority" wins.
- Add-on profiles ("addon": true) add their groups after the main profile
  whenever they match.
- Dictionary profiles ("dictionary": true) describe parameters by name for
  every material of the game, whatever its master. They fill in only the
  parameters that the main and add-on profiles leave out, so a parameter
  shared by many masters is written once.
- An exact game and master path in template_hints.json takes precedence.
- game_hints.json supplies descriptions for named fields in the selected
  game. These supplement generated profiles and fill gaps in local profiles.
- Other profiles can supply general guidance for a field with the same name.
  Neither hint file contributes to this cross-game fallback.

Profiles only annotate. Every parameter stays listed and editable, including
the ones a profile leaves out or lists under "ignore".
"""

import json
import os

import bpy

from ..i18n import is_chinese

PROFILE_DIR = os.path.join(os.path.dirname(__file__), "param_profiles")
PROFILE_FORMAT = 1

_profilesByGame = None
_matchCache = {}
_templateHints = {}
_gameHints = {}

_UI_TEXT = {
	"zh": {
		"profile": "参数含义",
		"template": "材质说明",
		"generic": "通用说明",
		"uses_texture": "依赖贴图",
		"range": "常用范围",
		"hard_range": "数值上下限",
		"advanced": "进阶",
		"options": "选项",
		"components": "分量",
		"no_meaning": "作用未知。",
		"color_rgb": "颜色 (RGB)",
		"color_rgba": "颜色 (RGBA)",
		"whole": "整个参数",
		"texture_no_meaning": "用途未知。",
		"borrowed": "其他映射的同名参数",
	},
	"en": {
		"profile": "Parameter meanings",
		"template": "Material guide",
		"generic": "General guidance",
		"uses_texture": "Uses texture",
		"range": "Usual range",
		"hard_range": "Limits",
		"advanced": "Advanced",
		"options": "Options",
		"components": "Components",
		"no_meaning": "Effect unknown.",
		"color_rgb": "Colour (RGB)",
		"color_rgba": "Colour (RGBA)",
		"whole": "Whole parameter",
		"texture_no_meaning": "Purpose unknown.",
		"borrowed": "same-named parameters from other profiles",
	},
}


def language():
	"""The addon language set by the switch at the top of the RE Mesh sidebar tab."""
	return "zh" if is_chinese() else "en"


def text(key):
	return _UI_TEXT[language()].get(key, _UI_TEXT["en"][key])


def localized(value):
	"""Pick the current language from a {"zh": ..., "en": ...} value."""
	if isinstance(value, dict):
		lang = language()
		return value.get(lang) or value.get("en") or value.get("zh") or ""
	return value if value is not None else ""


def _loadProfiles():
	profilesByGame = {}
	if not os.path.isdir(PROFILE_DIR):
		return profilesByGame
	for gameName in sorted(os.listdir(PROFILE_DIR)):
		gameDir = os.path.join(PROFILE_DIR, gameName)
		if not os.path.isdir(gameDir):
			continue
		profiles = []
		for fileName in sorted(os.listdir(gameDir)):
			if not fileName.lower().endswith(".json"):
				continue
			path = os.path.join(gameDir, fileName)
			try:
				with open(path, "r", encoding="utf-8") as file:
					profile = json.load(file)
			except (OSError, ValueError) as error:
				print(f"RE MDF: could not read parameter profile {path}: {error}")
				continue
			if profile.get("format") != PROFILE_FORMAT:
				print(f"RE MDF: skipped parameter profile {path}: unsupported format {profile.get('format')}")
				continue
			profiles.append(profile)
		if profiles:
			profilesByGame[gameName.upper()] = profiles
	return profilesByGame


def _loadHints():
	path = os.path.join(os.path.dirname(__file__), "template_hints.json")
	hints = {}
	try:
		with open(path, encoding="utf-8") as stream:
			for group in json.load(stream):
				for master in group["masters"]:
					key = (group["game"].upper(), normalizeMaster(master))
					fields = hints.setdefault(key, {"parameter": {}, "texture": {}})
					for kind, items in fields.items():
						for name, item in group.get(kind, {}).items():
							if name in items or not all(item[k][lang].strip() for k in ("label", "note") for lang in ("zh", "en")):
								raise ValueError(f"Invalid material hint for {master} / {name}")
							items[name] = item
	except (OSError, ValueError, AttributeError, TypeError, KeyError) as error:
		print(f"RE MDF: could not load {path}: {error}")
		return {}
	return hints


def _loadGameHints():
	"""Index shared field descriptions once. Each game keeps its own meanings."""
	path = os.path.join(os.path.dirname(__file__), "game_hints.json")
	guides = {}
	try:
		with open(path, encoding="utf-8") as stream:
			data = json.load(stream)
		for kind in ("parameter", "texture"):
			for item in data[kind]:
				for key in ("games", "names"):
					values = item[key]
					if not isinstance(values, list) or not values or not all(isinstance(v, str) and v.strip() for v in values):
						raise ValueError(f"Invalid {kind} {key}")
				if not all(item[part][lang].strip() for part in ("label", "note") for lang in ("zh", "en")):
					raise ValueError("Missing material description")
				for game in item["games"]:
					fields = guides.setdefault(game, {"parameter": {}, "texture": {}})[kind]
					for name in item["names"]:
						if name in fields:
							raise ValueError(f"Duplicate description for {game} / {name}")
						fields[name] = item
	except (OSError, ValueError, AttributeError, TypeError, KeyError) as error:
		print(f"RE MDF: could not load {path}: {error}")
		return {}
	return guides


def reloadProfiles():
	global _profilesByGame, _templateHints, _gameHints
	_profilesByGame = _loadProfiles()
	_templateHints = _loadHints()
	_gameHints = _loadGameHints()
	_matchCache.clear()


def profilesForGame(gameName):
	if _profilesByGame is None:
		reloadProfiles()
	return _profilesByGame.get((gameName or "").upper(), [])


def normalizeMaster(path):
	"""Compare master paths without case, slash style, a leading @ or natives prefix, or the file version."""
	value = (path or "").replace("\\", "/").strip().lower().lstrip("@").lstrip("/")
	if value.startswith("natives/"):
		value = value.split("/", 2)[2] if value.count("/") >= 2 else ""
	stem, _, suffix = value.rpartition(".")
	if stem.endswith(".mmtr") and suffix.isdecimal():
		value = stem
	return value


def _matches(profile, names, master=None):
	rule = profile.get("match", {})
	masters = rule.get("master")
	if masters:
		if not master or master not in {normalizeMaster(path) for path in masters}:
			return False
	if any(name not in names for name in rule.get("all", [])):
		return False
	anyNames = rule.get("any", [])
	if anyNames and not any(name in names for name in anyNames):
		return False
	if any(name in names for name in rule.get("none", [])):
		return False
	return True


class MatchedProfile:
	"""The profiles that apply to one material, indexed by parameter name."""

	def __init__(self, main, addons, dictionaries=(), names=None, borrowed=(), hints=None, guide=None):
		self.hints = hints or {}
		self.guide = guide or {}
		self.main = main
		self.addons = addons
		self.profiles = ([main] if main else []) + addons
		self.entriesByParam = {}
		self.textureByName = {}
		for profile in self.profiles:
			self._add(profile)
		#Dictionaries only fill parameters the material has and no profile above describes
		for profile in dictionaries:
			if self._add(profile, lambda name: name not in self.entriesByParam and (names is None or name in names)):
				self.profiles.append(profile)
		#Then the same names from any other profile, of any game
		self.borrowed = []
		for profile in borrowed:
			if self._add(profile, lambda name: name not in self.entriesByParam and (names is None or name in names)):
				self.borrowed.append(profile)
		self.genericTextures = set()
		for profile in self.profiles + list(dictionaries):
			for item in profile.get("textures", []):
				self.textureByName.setdefault(item.get("texture"), item)
		for profile in borrowed:
			for item in profile.get("textures", []):
				name = item.get("texture")
				if name and name not in self.textureByName:
					self.textureByName[name] = item
					self.genericTextures.add(name)

		self._needsSlot = not (self.profiles or self.borrowed or self.hints or
			any(name in self.guide.get("parameter", {}) for name in names or ()))

	def forSlots(self, textureTypes):
		"""Only require a known slot when no template or parameter matched."""
		if not self._needsSlot:
			return self
		for name in textureTypes:
			if name in self.guide.get("texture", {}):
				return self
			if name in self.textureByName and name not in self.genericTextures:
				return self
		return None

	def hint(self, kind, name):
		exact = self.hints.get(kind, {}).get(name)
		if exact:
			return exact
		shared = self.guide.get(kind, {}).get(name)
		if not shared:
			return None
		# Keep authored controls, component names and channel tables on specialist profiles.
		if kind == "parameter":
			entries = self.entries(name)
			if entries:
				profile = entries[0][0]
				if profile not in self.borrowed and not profile.get("id", "").startswith("auto_"):
					return None
		elif name in self.textureByName and name not in self.genericTextures:
			return None
		return shared

	def _add(self, profile, accept=None):
		sections = {section.get("id"): section for section in profile.get("sections", [])}
		added = {}
		for group in profile.get("groups", []):
			section = sections.get(group.get("section"))
			for item in group.get("params", []):
				name = item.get("param")
				if accept is not None and name not in added and not accept(name):
					continue
				added.setdefault(name, []).append((profile, section, group, item))
		for name, entries in added.items():
			self.entriesByParam.setdefault(name, []).extend(entries)
		return bool(added)

	def title(self):
		if self.hints or self._needsSlot or (self.guide and not self.profiles):
			return text("template")
		parts = [localized(profile.get("label")) or profile.get("id", "") for profile in self.profiles]
		if self.borrowed and not self.guide:
			parts.append(text("borrowed"))
		return " + ".join(parts)

	def texture(self, textureType):
		return self.textureByName.get(textureType)

	def textureSummary(self, textureType):
		"""Short meaning of a texture slot for a list row."""
		item = self.hint("texture", textureType) or self.texture(textureType)
		return localized(item.get("label")) if item else ""

	def entries(self, paramName):
		return self.entriesByParam.get(paramName, [])

	def summary(self, paramName):
		"""Short meaning for a list row."""
		hint = self.hint("parameter", paramName)
		if hint:
			return localized(hint["label"])
		entries = self.entries(paramName)
		if not entries:
			return ""
		groups = []
		for _profile, _section, group, _item in entries:
			if group not in groups:
				groups.append(group)
		parts = []
		for group in groups:
			groupLabel = localized(group.get("label"))
			itemLabels = []
			for _profile, _section, entryGroup, item in entries:
				if entryGroup is group:
					label = localized(item.get("label"))
					if label and label not in itemLabels:
						itemLabels.append(label)
			if len(itemLabels) == 1 and itemLabels[0] == groupLabel:
				parts.append(groupLabel)
			elif itemLabels:
				parts.append(f"{groupLabel} · {' / '.join(itemLabels)}")
			else:
				parts.append(groupLabel)
		return "; ".join(parts)


def matchProfile(gameName, paramNames, master=None, textureTypes=()):
	"""Return the MatchedProfile for a material, or None when nothing describes it."""
	names = frozenset(paramNames)
	master = normalizeMaster(master) or None
	game = (gameName or "").upper()
	if _profilesByGame is None:
		reloadProfiles()
	key = (game, names, master)
	if key in _matchCache:
		return _matchCache[key].forSlots(textureTypes)
	guide = _gameHints.get(game) if master and master.endswith(".mmtr") else None
	main = None
	addons = []
	dictionaries = []
	ownProfiles = profilesForGame(gameName)
	for profile in ownProfiles:
		if not _matches(profile, names, master):
			continue
		if profile.get("dictionary"):
			dictionaries.append(profile)
		elif profile.get("addon"):
			addons.append(profile)
		elif main is None or profile.get("priority", 0) > main.get("priority", 0):
			main = profile
	used = [main] + addons + dictionaries
	others = [profile for otherGame, profiles in sorted(_profilesByGame.items()) if otherGame != game for profile in profiles]
	rest = [profile for profile in ownProfiles if profile not in used]
	borrowed = ([p for p in rest if p.get("dictionary")] + [p for p in others if p.get("dictionary")]
		+ [p for p in rest if not p.get("dictionary")] + [p for p in others if not p.get("dictionary")])
	result = MatchedProfile(main, addons, dictionaries, names, borrowed,
		_templateHints.get((game, master)), guide)
	if len(_matchCache) > 256:
		_matchCache.clear()
	_matchCache[key] = result
	return result.forSlots(textureTypes)


def materialGameName(reMDFMaterial, context=None):
	gameName = getattr(reMDFMaterial, "gameName", "")
	if not gameName and context is not None:
		toolPanel = getattr(context.scene, "re_mdf_toolpanel", None)
		gameName = getattr(toolPanel, "activeGame", "") if toolPanel else ""
	return gameName


def profileForMaterial(reMDFMaterial, context=None):
	gameName = materialGameName(reMDFMaterial, context)
	if _profilesByGame is None:
		reloadProfiles()
	if not _profilesByGame and not _templateHints and not _gameHints:
		return None
	return matchProfile(gameName, (item.prop_name for item in reMDFMaterial.propertyList_items),
		getattr(reMDFMaterial, "mmtrPath", ""),
		(item.textureType for item in getattr(reMDFMaterial, "textureBindingList_items", ())))


def _textWidth(value):
	return sum(1.0 if ord(char) > 0x2E7F else 0.55 for char in value)


def wrapText(value, maxWidth):
	"""Split text into lines of at most maxWidth (in em) for layout.label."""
	lines = []
	for paragraph in str(value).split("\n"):
		line = ""
		width = 0.0
		for word in _splitWords(paragraph):
			wordWidth = _textWidth(word)
			if line and width + wordWidth > maxWidth:
				lines.append(line.rstrip())
				line = word.lstrip()
				width = _textWidth(line)
			else:
				line += word
				width += wordWidth
		lines.append(line.rstrip())
	return lines


def _splitWords(value):
	"""Words for wrapping: CJK characters break anywhere, other text at spaces."""
	words = []
	current = ""
	for char in value:
		if ord(char) > 0x2E7F:
			if current:
				words.append(current)
				current = ""
			words.append(char)
		elif char == " ":
			words.append(current + " ")
			current = ""
		else:
			current += char
	if current:
		words.append(current)
	return words


def _formatNumber(value):
	return f"{value:g}" if isinstance(value, (int, float)) else str(value)


def _drawWrapped(layout, value, maxWidth):
	for line in wrapText(value, maxWidth):
		layout.label(text=line)


def _enumOptions(profile, item):
	options = item.get("options")
	if options is None and item.get("enum"):
		options = profile.get("enums", {}).get(item["enum"], [])
	return options or []


def _drawHint(box, hint, maxWidth):
	box.label(text=localized(hint["label"]), icon="INFO")
	_drawWrapped(box, localized(hint["note"]), maxWidth)


def _formatRange(low, high):
	if high is None:
		return "" if low is None else f"≥ {_formatNumber(low)}"
	if low is None:
		return f"≤ {_formatNumber(high)}"
	return f"{_formatNumber(low)} – {_formatNumber(high)}"


def _drawValues(col, profile, item, maxWidth):
	kind = item.get("kind")
	details = []
	for prefix, key in (("", "range"), ("hard_", "hard_range")):
		if not prefix and kind != "float":
			continue
		bounds = _formatRange(item.get(prefix + "min"), item.get(prefix + "max"))
		if bounds:
			details.append(f"{text(key)} {bounds}")
	if details:
		col.label(text="    " + ", ".join(details))
	options = _enumOptions(profile, item)
	if options:
		optionText = ", ".join(f"{_formatNumber(option.get('value'))} = {localized(option.get('label'))}" for option in options)
		for line in wrapText(f"{text('options')}: {optionText}", maxWidth - 2):
			col.label(text="    " + line)
	labels = item.get("labels")
	if labels:
		componentLabels = localized(labels) or []
		componentText = ", ".join(f"{axis} = {label}" for axis, label in zip("xyzw", componentLabels))
		for line in wrapText(f"{text('components')}: {componentText}", maxWidth - 2):
			col.label(text="    " + line)


def drawParamDetails(layout, context, matched, paramName):
	"""Draw the meaning of one parameter under the property list."""
	entries = matched.entries(paramName)
	box = layout.box()
	region = context.region
	scale = context.preferences.view.ui_scale
	maxWidth = max(12.0, (region.width / (scale * 12.0)) - 4.0) if region else 30.0
	hint = matched.hint("parameter", paramName)
	if hint:
		_drawHint(box, hint, maxWidth)
		if entries and entries[0][0] not in matched.borrowed and paramName not in matched.hints.get("parameter", {}):
			for profile, _, _, item in entries:
				if item.get("component"):
					axis = item["component"]
					label = localized(item.get("label"))
					_drawWrapped(box, f"[{axis}] {label}", maxWidth)
				_drawValues(box, profile, item, maxWidth)
		return
	if not entries:
		box.label(text=text("no_meaning"), icon="INFO")
		return
	if entries[0][0] in matched.borrowed:
		box.label(text=text("generic"), icon="INFO")
	shownGroups = []
	for profile, section, group, item in entries:
		if group not in shownGroups:
			shownGroups.append(group)
			header = localized(group.get("label"))
			if section:
				header = f"{localized(section.get('label'))} › {header}"
			box.label(text=header, icon="INFO")
			if group.get("note"):
				_drawWrapped(box, localized(group["note"]), maxWidth)
			if group.get("needs_texture"):
				box.label(text=f"{text('uses_texture')}: {group['needs_texture']}")
		col = box.column(align=True)
		component = item.get("component")
		kind = item.get("kind")
		if kind == "color":
			where = text("color_rgba") if item.get("channels") == "rgba" else text("color_rgb")
		elif component:
			where = component
		elif kind == "vec":
			where = "xyzw"
		else:
			where = text("whole")
		title = f"[{where}] {localized(item.get('label'))}"
		tier = item.get("tier", group.get("tier"))
		if tier == "more":
			title += f"  ({text('advanced')})"
		col.label(text=title)
		_drawValues(col, profile, item, maxWidth)
		if item.get("note"):
			for line in wrapText(localized(item["note"]), maxWidth - 2):
				col.label(text="    " + line)


def drawTextureDetails(layout, context, matched, textureType):
	"""Draw the meaning of one texture slot under the texture binding list."""
	item = matched.texture(textureType)
	box = layout.box()
	region = context.region
	scale = context.preferences.view.ui_scale
	maxWidth = max(12.0, (region.width / (scale * 12.0)) - 4.0) if region else 30.0
	hint = matched.hint("texture", textureType)
	if hint:
		return _drawHint(box, hint, maxWidth)
	if not item:
		box.label(text=text("texture_no_meaning"), icon="INFO")
		return
	if textureType in matched.genericTextures:
		box.label(text=text("generic"), icon="INFO")
	box.label(text=f"{textureType} · {localized(item.get('label'))}", icon="INFO")
	col = box.column(align=True)
	for channel in item.get("channels", []):
		for index, line in enumerate(wrapText(localized(channel.get("label")), maxWidth - 4)):
			col.label(text=(f"{channel.get('channel')}: " if index == 0 else "      ") + line)
	if item.get("note"):
		_drawWrapped(box, localized(item["note"]), maxWidth)
