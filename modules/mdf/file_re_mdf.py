#Author: NSA Cloud
import os

from ..gen_functions import textColors,raiseWarning,raiseError,getPaddingAmount,read_uint,read_int,read_uint64,read_float,read_short,read_ushort,read_ubyte,read_unicode_string,read_byte,write_uint,write_int,write_uint64,write_float,write_short,write_ushort,write_ubyte,write_unicode_string,write_byte
from ..hashing.mmh3.pymmh3 import hashUTF8,hashUTF16
import ctypes
import struct

DEBUG_MODE = False

gameNameMDFVersionDict = {
	10:"RE2",#DMC5
	13:"RE3",
	19:"RE8",
	20:"RE8",#RE Verse, imported as RE8
	21:"RE2RT",#RE3RT
	23:"MHRSB",
	31:"SF6",
	32:"RE4",
	40:"DD2",
	#40:"DR",
	45:"MHWILDS",
	46:"ONI2",
	50:"ONIWOTS",
	#51:"PRAG",
	51:"RE9",#Onimusha WotS also uses 51, it is told apart by the material layout, see detectMDFLayout
	
	"DMC5":10,
	"RE2":10,
	"RE3":13,
	"RE8":19,
	"RE2RT":21,
	"RE3RT":21,
	"RE7RT":21,
	"MHRSB":23,
	"SF6":31,
	"RE4":32,
	"DD2":40,#KG
	"KG":40,
	"DR":40,
	"MHWILDS":45,
	"ONI2":46,
	"PRAG":51,
	"RE9":51,
	"ONIWOTS":51,
	}
def getMDFVersionToGameName(gameName):
	return gameNameMDFVersionDict.get(gameName,-1)

#Version 51 is shared by games with different material entry layouts
MDF_LAYOUT_RE9 = "RE9"#108 byte material entry, extra uint64 flags after flagsB
MDF_LAYOUT_ONIWOTS = "ONIWOTS"#104 byte material entry, extra int (float count of property data) after property count
#(material entry size, position of the int counts after property count, position of the uint64 offsets) per layout
MDF_LAYOUT_ENTRY_INFO = {
	MDF_LAYOUT_RE9:(108,20,60),
	MDF_LAYOUT_ONIWOTS:(104,24,56),
	}
def _isValidMDFString(data,offset):
	if offset < 16 or offset % 2 != 0 or offset >= len(data):
		return False
	end = offset
	while end + 1 < len(data) and end - offset < 2048:
		if data[end] == 0 and data[end+1] == 0:
			try:
				data[offset:end].decode("utf-16le")
			except UnicodeDecodeError:
				return False
			return True
		end += 2
	return False
def _mdfLayoutParses(data,layout):
	#Checks that every offset, string and property block of the material entries is in range when read with this layout
	entrySize,countsPos,offsetsPos = MDF_LAYOUT_ENTRY_INFO[layout]
	size = len(data)
	materialCount = struct.unpack_from("<H",data,6)[0]
	if 16 + entrySize * materialCount > size:
		return False
	for i in range(materialCount):
		base = 16 + entrySize * i
		matNameOffset = struct.unpack_from("<Q",data,base)[0]
		propBlockSize,propertyCount = struct.unpack_from("<2i",data,base+12)
		textureCount,gpbfNameCount,gpbfPathCount = struct.unpack_from("<3i",data,base+countsPos)
		propHeadersOffset,texHeadersOffset,GPUBufferOffset,propDataOffset,mmtrPathOffset,mmtrsDataOffset = struct.unpack_from("<6Q",data,base+offsetsPos)
		if min(propBlockSize,propertyCount,textureCount,gpbfNameCount,gpbfPathCount) < 0 or max(propertyCount,textureCount,gpbfNameCount) > 4096:
			return False
		if not _isValidMDFString(data,matNameOffset) or not _isValidMDFString(data,mmtrPathOffset):
			return False
		if texHeadersOffset + 32 * textureCount > size:
			return False
		for t in range(textureCount):
			typeOffset,_,pathOffset = struct.unpack_from("<QQQ",data,texHeadersOffset + 32 * t)
			if not _isValidMDFString(data,typeOffset) or not _isValidMDFString(data,pathOffset):
				return False
		if propHeadersOffset + 24 * propertyCount > size:
			return False
		for p in range(propertyCount):
			nameOffset,_,valueOffset,paramCount,_ = struct.unpack_from("<QQiHH",data,propHeadersOffset + 24 * p)
			#The last block's size can count trailing padding the file does not have, only the values must be in the file
			if not _isValidMDFString(data,nameOffset) or valueOffset < 0 or valueOffset + 4 * paramCount > propBlockSize or propDataOffset + valueOffset + 4 * paramCount > size:
				return False
		if gpbfNameCount > 0:
			if GPUBufferOffset + 32 * gpbfNameCount > size:
				return False
			for g in range(gpbfNameCount * 2):
				if not _isValidMDFString(data,struct.unpack_from("<Q",data,GPUBufferOffset + 16 * g)[0]):
					return False
		if mmtrsDataOffset != 0:
			if mmtrsDataOffset + 64 > size:
				return False
			for indexOffset in struct.unpack_from("<8Q",data,mmtrsDataOffset):
				if indexOffset + 4 > size or indexOffset + 4 + 4 * struct.unpack_from("<I",data,indexOffset)[0] > size:
					return False
	return True
def detectMDFLayout(file,version,preferredLayout = None):
	#Parses the material entries with each layout and keeps the one whose offsets, strings and property blocks are all in range.
	#When both parse, preferredLayout (the active game) decides, then where the first material's texture headers sit:
	#vanilla files put them directly after the material entries, MMTR Workbench edits can append the tables at the end of the file.
	if version < 51:
		return None
	pos = file.tell()
	try:
		file.seek(0)
		data = file.read()
	finally:
		file.seek(pos)
	if len(data) < 16:
		return MDF_LAYOUT_RE9
	validLayouts = [layout for layout in (MDF_LAYOUT_RE9,MDF_LAYOUT_ONIWOTS) if _mdfLayoutParses(data,layout)]
	if len(validLayouts) == 1:
		return validLayouts[0]
	if preferredLayout in validLayouts:
		return preferredLayout
	materialCount = struct.unpack_from("<H",data,6)[0]
	for layout in (validLayouts or (MDF_LAYOUT_RE9,MDF_LAYOUT_ONIWOTS)):
		entrySize,_,offsetsPos = MDF_LAYOUT_ENTRY_INFO[layout]
		if materialCount > 0 and len(data) >= 16 + offsetsPos + 16 and struct.unpack_from("<Q",data,16 + offsetsPos + 8)[0] == 16 + entrySize * materialCount:
			return layout
	return validLayouts[0] if validLayouts else MDF_LAYOUT_RE9
class SIZEDATA():
	def __init__(self,version,layout = None):
		self.HEADER_SIZE = 16
		self.MATERIAL_ENTRY_SIZE = 80
		self.TEXTURE_ENTRY_SIZE = 32
		self.PROPERTY_ENTRY_SIZE = 24
		self.PROPERTY_VALUE_SIZE = 4
		self.GPBF_ENTRY_SIZE = 16
		
		if version < 13:
			self.TEXTURE_ENTRY_SIZE = 24
		if version < 19:
			self.MATERIAL_ENTRY_SIZE = 64
		if version >= 31:
			self.MATERIAL_ENTRY_SIZE = 100
		if version >= 51:
			self.MATERIAL_ENTRY_SIZE = 104 if layout == MDF_LAYOUT_ONIWOTS else 108
c_int32 = ctypes.c_int32


class MDFFlags_bits(ctypes.LittleEndianStructure):
	_fields_ = 	[
					("BaseTwoSideEnable",c_int32,1),
					("BaseAlphaTestEnable",c_int32,1),
					("ShadowCastDisable",c_int32,1),
					("VertexShaderUsed",c_int32,1),
					("EmissiveUsed",c_int32,1),
					("TessellationEnable",c_int32,1),
					("EnableIgnoreDepth",c_int32,1),
					("AlphaMaskUsed",c_int32,1),
					("ForcedTwoSideEnable",c_int32,1),
					("TwoSideEnable",c_int32,1),
					("TransparentZPostPassEnable",c_int32,1),#New
					("TessFactor",c_int32,5),
					("PhongFactor",c_int32,8),
					("RoughTransparentEnable",c_int32,1),
					("ForcedAlphaTestEnable",c_int32,1),
					("AlphaTestEnable",c_int32,1),
					("SSSProfileUsed",c_int32,1),
					("EnableStencilPriority",c_int32,1),
					("RequireDualQuaternion",c_int32,1),
					("PixelDepthOffsetUsed",c_int32,1),
					("NoRayTracing",c_int32,1),
		
				]
	
class MDFFlags(ctypes.Union):
	
	_anonymous_ = ("flagValues",)
	_fields_ =	[
					("flagValues",    MDFFlags_bits ),
					("asInt32", c_int32)
				]

class MDFFlagsB_bits(ctypes.LittleEndianStructure):
	_fields_ = 	[
					#New
					("TransparentDistortionEnable",c_int32,1),
					("AlphaUsed",c_int32,1),
					("BakeTextureUseSecondaryUV",c_int32,1),
					("ForwardPrepassEnabled",c_int32,1),
					("ForcedAlphaTestEnableShadow",c_int32,1),
					("TessellationZPrepassDisable",c_int32,1),
					("DitheredLodTransitionEnable",c_int32,1),
					("reserved0",c_int32,1),
					("TransparentPriorityBias",c_int32,8),
					("RoughTransparentDepth",c_int32,1),
					("reserved1",c_int32,7),
					("reserved2",c_int32,8),
		
				]
	
class MDFFlagsB(ctypes.Union):
	
	_anonymous_ = ("flagValues",)
	_fields_ =	[
					("flagValues",    MDFFlagsB_bits ),
					("asInt32", c_int32)
				]		
#The material flags change layout across versions. Bits are counted over flags (0-31) and flagsB (32-63) as one 64 bit value.
#(name, first bit, width, signed). Layouts follow REasy's per version table (github.com/seifhassine/REasy).
def _flagRun(names,first = 0):
	return tuple((name,first+i,1,False) for i,name in enumerate(names))
_BASE_FLAGS = _flagRun(("BaseTwoSideEnable","BaseAlphaTestEnable","ShadowCastDisable","VertexShaderUsed",
						"EmissiveUsed","TessellationEnable","EnableIgnoreDepth","AlphaMaskUsed"))
_TWO_SIDE_FLAGS = _flagRun(("ForcedTwoSideEnable","TwoSideEnable"),8)
_PHONG_FACTOR = ("PhongFactor",16,8,False)
_V19_UPPER_FLAGS = _flagRun(("RoughTransparentEnable","ForcedAlphaTestEnable","AlphaTestEnable","SSSProfileUsed",
							"EnableStencilPriority","RequireDualQuaternion","PixelDepthOffsetUsed","NoRayTracing"),24)
_V21_FLAGS = _BASE_FLAGS + _TWO_SIDE_FLAGS + (("TransparentZPostPassEnable",10,1,False),("TessFactor",11,5,False),_PHONG_FACTOR) + _V19_UPPER_FLAGS
#First version of each layout, newest first
MDF_FLAG_LAYOUTS = (
	(31,_V21_FLAGS + _flagRun(("TransparentDistortionEnable","AlphaUsed","BakeTextureUseSecondaryUV","ForwardPrepassEnabled",
								"ForcedAlphaTestEnableShadow","TessellationZPrepassDisable","DitheredLodTransitionEnable","reserved0"),32)
		+ (("TransparentPriorityBias",40,8,True),("RoughTransparentDepth",48,1,False),("reserved1",49,7,False),("reserved2",56,8,False))),
	(21,_V21_FLAGS),
	(19,_BASE_FLAGS + _TWO_SIDE_FLAGS + (("TessFactor",10,6,False),_PHONG_FACTOR) + _V19_UPPER_FLAGS),
	(13,_BASE_FLAGS + (("TessFactor",8,8,False),_PHONG_FACTOR) + _flagRun(("RoughTransparentEnable","ForcedAlphaTestEnable","AlphaTestEnable"),24)),
	(10,_BASE_FLAGS + (("TessFactor",8,8,False),_PHONG_FACTOR) + _flagRun(("ForcedAlphaTestEnable","AlphaTestEnable"),24)),
	)

def getMDFFlagLayout(version):
	#Unknown versions use the newest layout
	if version is None or version < 0:
		return MDF_FLAG_LAYOUTS[0][1]
	for firstVersion,layout in MDF_FLAG_LAYOUTS:
		if version >= firstVersion:
			return layout
	return MDF_FLAG_LAYOUTS[-1][1]

def combineMDFFlags(flagsInt,flagsBInt):
	return (flagsInt & 0xFFFFFFFF) | ((flagsBInt & 0xFFFFFFFF) << 32)

def splitMDFFlags(value):
	#Returns both halves as signed int32, the way they are stored in MDFFlags.asInt32 and the Blender properties
	def toInt32(v):
		v &= 0xFFFFFFFF
		return v - (1 << 32) if v & 0x80000000 else v
	return toInt32(value),toInt32(value >> 32)

def getMDFFlagField(value,field):
	name,bit,width,signed = field
	fieldValue = (value >> bit) & ((1 << width) - 1)
	if signed and fieldValue & (1 << (width - 1)):
		fieldValue -= 1 << width
	return fieldValue

def setMDFFlagField(value,field,fieldValue):
	name,bit,width,signed = field
	mask = ((1 << width) - 1) << bit
	return (value & ~mask) | ((int(fieldValue) << bit) & mask)

#The game sets these when it loads a material, whatever the file stores: TwoSideEnable from BaseTwoSideEnable or
#ForcedTwoSideEnable, AlphaTestEnable from BaseAlphaTestEnable or ForcedAlphaTestEnable. From REasy's draw rules.
MDF_RECOMPUTED_FLAGS = ("TwoSideEnable","AlphaTestEnable")
#The game clears these on materials without AlphaMaskUsed.
MDF_ALPHA_MASK_FLAGS = ("ForcedAlphaTestEnable","ForcedAlphaTestEnableShadow")

def isMDFFlagIgnored(name,alphaMaskUsed):
	#Whether the game ignores the stored value of a flag
	return name in MDF_RECOMPUTED_FLAGS or (name in MDF_ALPHA_MASK_FLAGS and not alphaMaskUsed)

class MDFFlagView():
	#Named read access to a material's flags in the layout of its version. Names the version lacks read as 0.
	def __init__(self,flagsInt,flagsBInt,version):
		value = combineMDFFlags(flagsInt,flagsBInt)
		self.values = {field[0]:getMDFFlagField(value,field) for field in getMDFFlagLayout(version)}
	def __getattr__(self,name):
		if name == "values":
			raise AttributeError(name)
		return self.values.get(name,0)

def debugprint(string):
	if DEBUG_MODE:
		print(string)
class MDFHeader():
	def __init__(self):
		self.magic = 4605005
		self.version  = 1
		self.materialCount = 0
		self.materialFlags = 0
	def read(self,file):
		self.magic = read_uint(file)
		if self.magic != 4605005:
			raise Exception("File is not an MDF file.")
		self.version = read_ushort(file)
		self.materialCount = read_ushort(file)
		self.materialFlags = read_uint64(file)
	def read_fast(self,file):
		file.seek(6,1)
		"""
		self.magic = read_uint(file)
		if self.magic != 4605005:
			raiseError("File is not an MDF file.")
		self.version = read_ushort(file)
		"""
		self.materialCount = read_ushort(file)
		file.seek(8,1)
		#self.reserved = read_uint64(file)
	def write(self,file):
		write_uint(file,self.magic)
		write_ushort(file,self.version)
		write_ushort(file,self.materialCount)
		write_uint64(file,self.materialFlags)
	def __str__(self):
		return str(self.__class__) + ": " + str(self.__dict__)

class Property():
	def __init__(self):
		self.propNameOffset = 0
		self.unicodeMMH3Hash = 0
		self.asciiMMH3Hash = 0
		self.paramCount = 0
		self.unknFlag = 0
		self.propDataOffset = 0
		self.propName = "MDFProp"
		self.propValue = []
		
		self.padding = 0#To account for SF6's weird spacing between mmtrs properties
		self.frontPadding = 0
	def read(self,file,matPropertyDataOffset,version):
		self.propNameOffset = read_uint64(file)
		self.unicodeMMH3Hash = read_uint(file)
		self.asciiMMH3Hash = read_uint(file)
		if version >= 13:
			self.propDataOffset = read_int(file)
			self.paramCount = read_ushort(file)
			self.unknFlag = read_ushort(file)
		else:
			self.paramCount = read_int(file)
			self.propDataOffset = read_int(file)
		currentPos = file.tell()
		file.seek(self.propNameOffset)
		self.propName = read_unicode_string(file)
		file.seek(matPropertyDataOffset+self.propDataOffset)
		for i in range(0,self.paramCount):
			self.propValue.append(read_float(file))
		file.seek(currentPos)
		debugprint(self)
	def write(self,file,version):
		write_uint64(file,self.propNameOffset)
		write_uint(file,self.unicodeMMH3Hash)
		write_uint(file,self.asciiMMH3Hash)
		if version >= 13:
			write_int(file,self.propDataOffset)
			write_ushort(file,self.paramCount)
			write_ushort(file,self.unknFlag)
		else:
			write_int(file,self.paramCount)
			write_int(file,self.propDataOffset)
	def __str__(self):
		return str(self.__class__) + ": " + str(self.__dict__)

class TextureBinding():
	def __init__(self):
		self.textureTypeOffset = 0
		self.unicodeMMH3Hash = 0
		self.asciiMMH3Hash = 0
		self.texturePathOffset = 0
		self.textureType = ""
		self.texturePath = ""

	def read(self,file,version):
		self.textureTypeOffset = read_uint64(file)
		self.unicodeMMH3Hash = read_uint(file)
		self.asciiMMH3Hash = read_uint(file)
		self.texturePathOffset = read_uint64(file)
		currentPos = file.tell()
		file.seek(self.textureTypeOffset)
		self.textureType = read_unicode_string(file)
		file.seek(self.texturePathOffset)
		self.texturePath = read_unicode_string(file)
		file.seek(currentPos)
		if version >= 13:
			file.seek(8,1)
		debugprint(self)
	def write(self,file,version):
		write_uint64(file,self.textureTypeOffset)
		write_uint(file,self.unicodeMMH3Hash)
		write_uint(file,self.asciiMMH3Hash)
		write_uint64(file,self.texturePathOffset)
		if version >= 13:
			file.seek(8,1)
	def __str__(self):
		return str(self.__class__) + ": " + str(self.__dict__)

class MMTRSData():
	def __init__(self):
		self.offsetList = []
		self.indexDataList = []

	def read(self,file,shaderLODNum = 4):
		#Two index lists per shader LOD. Files that give no LOD count are read as 4 LODs.
		listCount = shaderLODNum * 2 if shaderLODNum > 0 else 8
		for i in range(0,listCount):
			self.offsetList.append(read_uint64(file))
		for offset in self.offsetList:
			file.seek(offset)
			indexCount = read_uint(file)
			indexList = []
			for i in range(0,indexCount):
				indexList.append(read_uint(file))
			self.indexDataList.append(indexList)
		debugprint(self)
	def write(self,file):
		for offset in self.offsetList:
			write_uint64(file, offset)
		for indexList in self.indexDataList:
			write_uint(file,len(indexList))
			for index in indexList:
				write_uint(file,index)
	def __str__(self):
		return str(self.__class__) + ": " + str(self.__dict__)

class GPBFEntry():
	def __init__(self):
		self.nameOffset = 0
		self.nameUTF16Hash = 0
		self.nameUTF8Hash = 0
		self.name = ""

	def read(self,file):
		self.nameOffset = read_uint64(file)
		self.nameUTF16Hash = read_uint(file)
		self.nameUTF8Hash = read_uint(file)
		currentPos = file.tell()
		file.seek(self.nameOffset)
		self.name = read_unicode_string(file)
		file.seek(currentPos)
		debugprint(self)
	def write(self,file):
		write_uint64(file,self.nameOffset)
		write_uint(file,self.nameUTF16Hash)
		write_uint(file,self.nameUTF8Hash)
		
	def __str__(self):
		return str(self.__class__) + ": " + str(self.__dict__)

class Material():
	def __init__(self):
		self.hideInGame = False#For skipping hash calculation
		self.matNameOffset = 0
		self.matNameHash = 0
		self.propBlockSize = 0
		self.propertyCount = 0
		self.propFloatCount = 0#Onimusha WotS .51, end of last property value in floats, trailing padding excluded
		self.textureCount = 0
		self.GPBFBufferNameCount = 0
		self.GPBFBufferPathCount = 0
		self.bakeTextureArraySize = 0#SF6 and newer
		self.shaderType = 0
		self.ver32Unkn0 = -1#Unused, kept for legacy support
		self.flags = MDFFlags()
		self.flagsB = MDFFlagsB()#SF6 and newer
		self.shaderLODNum = 0#SF6 and newer
		self.ver32Unkn1 = -1#Unused, kept for legacy support
		self.ver32Unkn2 = -1#Unused, kept for legacy support
		self.materialFlags2 = 0#Version 51 except Onimusha WotS, uint64 after flagsB, zero in every RE9 material seen
		self.propHeadersOffset = 0
		self.texHeadersOffset = 0
		self.GPUBufferOffset = 0
		self.propDataOffset = 0
		self.mmtrPathOffset = 0
		self.mmtrsDataOffset = 0#SF6 and newer
		self.ver32Unkn4 = -1#Unused, kept for legacy support
		self.materialName = ""
		self.mmtrPath = ""
		self.textureList = []
		self.propertyList = []
		self.mmtrsData = None
		self.gpbfBufferNameList = []
		self.gpbfBufferPathList = []
		
	def getPropertyDict(self):
		return {prop.propName : prop for prop in self.propertyList}
	def read(self,file,version,layout = None):
		self.matNameOffset = read_uint64(file)
		debugprint("matNameOffset:"+str(self.matNameOffset))
		self.matNameHash = read_uint(file)
		debugprint("matNameHash:"+str(self.matNameHash))
		self.propBlockSize = read_int(file)
		self.propertyCount = read_int(file)
		if version >= 51 and layout == MDF_LAYOUT_ONIWOTS:
			self.propFloatCount = read_int(file)
		self.textureCount = read_int(file)
		if version >= 19:
			self.GPBFBufferNameCount = read_int(file)
			self.GPBFBufferPathCount = read_int(file)
		if version >= 31:
			self.bakeTextureArraySize = read_int(file)
		self.shaderType = read_int(file)
		debugprint("shaderType:"+str(self.shaderType))
		if version >= 31:
			self.flags.asInt32 = read_int(file)
			self.flagsB.asInt32 = read_int(file)
			if version >= 51 and layout != MDF_LAYOUT_ONIWOTS:
				self.materialFlags2 = read_uint64(file)
			self.shaderLODNum = read_int(file)
		else:
			self.flags.asInt32 = read_int(file)
		#debugprint("flags:"+str(self.flags.asInt32))
		
		self.propHeadersOffset = read_uint64(file)
		self.texHeadersOffset = read_uint64(file)
		if version >= 19:
			self.GPUBufferOffset = read_uint64(file)
		self.propDataOffset = read_uint64(file)
		self.mmtrPathOffset = read_uint64(file)
		if version >= 31:
			self.mmtrsDataOffset = read_uint64(file)
		currentPos = file.tell()
		if self.mmtrsDataOffset != 0:
			file.seek(self.mmtrsDataOffset)
			self.mmtrsData = MMTRSData()
			self.mmtrsData.read(file,self.shaderLODNum)
		file.seek(self.matNameOffset)
		self.materialName = read_unicode_string(file)
		file.seek(self.mmtrPathOffset)
		self.mmtrPath = read_unicode_string(file)
		debugprint(self)
		
		if self.GPBFBufferNameCount > 0:
			file.seek(self.GPUBufferOffset)
			self.gpbfBufferNameList.clear()
			self.gpbfBufferPathList.clear()
			for i in range(0,self.GPBFBufferNameCount):
				
				gpbfBufferNameEntry = GPBFEntry()
				gpbfBufferNameEntry.read(file)
				self.gpbfBufferNameList.append(gpbfBufferNameEntry)
				gpbfBufferPathEntry = GPBFEntry()
				gpbfBufferPathEntry.read(file)
				self.gpbfBufferPathList.append(gpbfBufferPathEntry)
		
		file.seek(self.texHeadersOffset)
		self.textureList = []
		for i in range(0,self.textureCount):
			textureEntry = TextureBinding()
			textureEntry.read(file,version)
			debugprint(textureEntry)
			self.textureList.append(textureEntry)
		file.seek(self.propHeadersOffset)
		self.propertyList = []
		#Get padding size of properties for SF6
		for i in range(0,self.propertyCount):
			propertyEntry = Property()
			propertyEntry.read(file,self.propDataOffset,version)
			#debugprint(propertyEntry)
			self.propertyList.append(propertyEntry)
		#print(self.materialName)
		for i in range(0,self.propertyCount):#Loop through properties again to determine padding amount for each property
			
			propertyEntry = self.propertyList[i]
			if i == 0:
				if propertyEntry.propDataOffset != 0:
					propertyEntry.frontPadding = propertyEntry.propDataOffset
			if i + 1 < self.propertyCount:
				propertyEntry.padding = self.propertyList[i+1].propDataOffset - (propertyEntry.propDataOffset+(propertyEntry.paramCount*4))
			else:#Last property, get padding amount from block size
				propertyEntry.padding = self.propBlockSize - (propertyEntry.propDataOffset+(propertyEntry.paramCount*4))
			#print(f"\tProperty {i} padding amount: {propertyEntry.padding}")
		file.seek(currentPos)
		debugprint(self)
	def read_fast(self,file,version,layout = None):
		self.matNameOffset = read_uint64(file)
		file.seek(12,1)
		if version >= 51 and layout == MDF_LAYOUT_ONIWOTS:
			file.seek(4,1)
		#self.matNameHash = read_uint(file)
		#self.propBlockSize = read_int(file)
		#self.propertyCount = read_int(file)
		self.textureCount = read_int(file)
		file.seek(24,1)
		if version >= 31:
			file.seek(12,1)
		if version >= 51 and layout != MDF_LAYOUT_ONIWOTS:
			file.seek(8,1)
		#self.flags.read(file)
		#self.shaderType = read_int(file)
		#self.propHeadersOffset = read_uint64(file)
		self.texHeadersOffset = read_uint64(file)
		#self.GPUBufferOffset = read_uint64(file)
		#self.propDataOffset = read_uint64(file)
		#self.mmtrPathOffset = read_uint64(file)
		currentPos = file.tell()+24
		if version >= 31:
			currentPos += 8
		file.seek(self.matNameOffset)
		self.materialName = read_unicode_string(file)
		#file.seek(self.mmtrPathOffset)
		#self.mmtrPath = read_unicode_string(file)
		#debugprint(self)
		file.seek(self.texHeadersOffset)
		self.textureList = []
		for i in range(0,self.textureCount):
			textureEntry = TextureBinding()
			textureEntry.read(file,version)
			debugprint(textureEntry)
			self.textureList.append(textureEntry)
		"""
		file.seek(self.propHeadersOffset)
		self.propertyList = []
		for i in range(0,self.propertyCount):
			propertyEntry = Property()
			propertyEntry.read(file)
			debugprint(propertyEntry)
			self.propertyList.append(propertyEntry)
		"""
		file.seek(currentPos)
	def write(self,file,version,layout = None):
		write_uint64(file, self.matNameOffset)
		write_uint(file, self.matNameHash)
		write_int(file, self.propBlockSize)
		write_int(file, self.propertyCount)
		if version >= 51 and layout == MDF_LAYOUT_ONIWOTS:
			write_int(file, self.propFloatCount)
		write_int(file, self.textureCount)
		if version >= 19:
			write_int(file,self.GPBFBufferNameCount)
			write_int(file,self.GPBFBufferPathCount)
		if version >= 31:
			write_int(file, self.bakeTextureArraySize)
		write_int(file, self.shaderType)
		
		
		
		if version >= 31:
			write_int(file,self.flags.asInt32)
			write_int(file,self.flagsB.asInt32)
			if version >= 51 and layout != MDF_LAYOUT_ONIWOTS:
				write_uint64(file, self.materialFlags2)
			write_int(file, self.shaderLODNum)
		else:
			write_int(file,self.flags.asInt32)
		write_uint64(file, self.propHeadersOffset)
		write_uint64(file, self.texHeadersOffset)
		if version >= 19:
			write_uint64(file, self.GPUBufferOffset)
		write_uint64(file, self.propDataOffset)
		write_uint64(file, self.mmtrPathOffset)
		if version >= 31:
			write_uint64(file, self.mmtrsDataOffset)#Write mmtrs data later
	def __str__(self):
		return str(self.__class__) + ": " + str(self.__dict__)
		
class MDFFile():
	def __init__(self):
		self.fileVersion = 0#Internal
		self.layout = None#Material entry layout for versions shared by multiple games, see detectMDFLayout
		self.sizeData = None
		self.Header = MDFHeader()
		self.materialList = []
		self.stringList = []#Used during writing
	def read(self,file,version,preferredLayout = None):
		self.layout = detectMDFLayout(file,version,preferredLayout)
		self.Header.read(file)
		debugprint(self.Header)
		for i in range(0,self.Header.materialCount):
			materialEntry = Material()
			materialEntry.read(file,version,self.layout)
			debugprint(materialEntry)
			self.materialList.append(materialEntry)
		
	def read_fast(self,file,version,preferredLayout = None):
		self.layout = detectMDFLayout(file,version,preferredLayout)
		self.Header.read_fast(file)
		debugprint(self.Header)
		for i in range(0,self.Header.materialCount):
			materialEntry = Material()
			materialEntry.read_fast(file,version,self.layout)
			debugprint(materialEntry)
			self.materialList.append(materialEntry)
	
	def getMaterialDict(self):
		return {material.materialName: material for material in self.materialList}
	
	def recalculateHashesAndOffsets(self,version):
		self.Header.materialCount = len(self.materialList)
		self.sizeData = SIZEDATA(version,self.layout)
		materialEntriesSize = self.sizeData.MATERIAL_ENTRY_SIZE * len(self.materialList)
		textureEntriesSize = 0
		propertyEntriesSize = 0
		gpbfEntriesSize = 0
		
		propDataBlockOffsetList = []
		propHeaderOffsetList = []
		texHeaderOffsetList = []
		gpbfOffsetList = []
		currentPropDataBlockOffset = 0
		currentPropHeaderOffset = 0
		currentTexHeaderOffset = 0
		currentMMTRSOffset = 0
		
		for material in self.materialList:
			textureEntriesSize += len(material.textureList) * self.sizeData.TEXTURE_ENTRY_SIZE
			propertyEntriesSize += len(material.propertyList) * self.sizeData.PROPERTY_ENTRY_SIZE
			gpbfEntriesSize += len(material.gpbfBufferNameList) * 2 * self.sizeData.GPBF_ENTRY_SIZE
			if material.hideInGame:
				material.matNameHash = 0
			else:
				material.matNameHash = hashUTF16(material.materialName)
			
			material.propBlockSize = 0
			material.textureCount = len(material.textureList)
			material.propertyCount = len(material.propertyList)
			currentPropOffset = 0
			if len(material.propertyList) >= 1:
				currentPropOffset += material.propertyList[0].frontPadding
				
			propHeaderOffsetList.append(currentPropHeaderOffset)
			currentPropHeaderOffset += material.propertyCount * self.sizeData.PROPERTY_ENTRY_SIZE
			
			texHeaderOffsetList.append(currentTexHeaderOffset)
			currentTexHeaderOffset += material.textureCount * self.sizeData.TEXTURE_ENTRY_SIZE
			for prop in material.propertyList:
				prop.paramCount = len(list(prop.propValue))
				currentPropSize = prop.paramCount*self.sizeData.PROPERTY_VALUE_SIZE
				prop.propDataOffset = currentPropOffset
				currentPropOffset += currentPropSize + prop.padding
				
				prop.asciiMMH3Hash = hashUTF8(prop.propName)
				prop.unicodeMMH3Hash = hashUTF16(prop.propName)
			material.propBlockSize = currentPropOffset
			#Only written by the Onimusha WotS .51 layout, end of the last property value in floats, trailing padding excluded
			material.propFloatCount = max((prop.propDataOffset + prop.paramCount * self.sizeData.PROPERTY_VALUE_SIZE for prop in material.propertyList),default = 0) // self.sizeData.PROPERTY_VALUE_SIZE
			propDataBlockOffsetList.append(currentPropDataBlockOffset)
			currentPropDataBlockOffset += material.propBlockSize
			for texture in material.textureList:
				texture.asciiMMH3Hash = hashUTF8(texture.textureType)
				texture.unicodeMMH3Hash = hashUTF16(texture.textureType)
		
		materialEntryStartOffset = self.sizeData.HEADER_SIZE
		textureEntryStartOffset = materialEntryStartOffset + materialEntriesSize
		propertyEntryStartOffset = textureEntryStartOffset + textureEntriesSize
		
		currentGPBFOffset = propertyEntryStartOffset + propertyEntriesSize
		stringTableStartOffset = propertyEntryStartOffset + propertyEntriesSize + gpbfEntriesSize
		
		#Get string offsets
		currentStringOffset = stringTableStartOffset
		#Get all material names and mmtr paths first
		mmtrPathOffsetDict = {}
		for material in self.materialList:
			material.matNameOffset = currentStringOffset
			self.stringList.append(material.materialName)
			currentStringOffset += len(material.materialName)*2+2
			
			if mmtrPathOffsetDict.get(material.mmtrPath,None) != None:
				material.mmtrPathOffset = mmtrPathOffsetDict[material.mmtrPath]
				self.stringList.append(material.mmtrPath)
				currentStringOffset += len(material.mmtrPath)*2+2
			else:
				material.mmtrPathOffset = currentStringOffset
				mmtrPathOffsetDict[material.mmtrPath] = currentStringOffset
				#Serialize strings even if they'll be unused duplicates, this is the way the vanilla files are
				self.stringList.append(material.mmtrPath)
				currentStringOffset += len(material.mmtrPath)*2+2
		#Get texture types and paths next
		textureOffsetDict = {}#Property names have to share offsets or the game will crash
		
		for material in self.materialList:
			for texture in material.textureList:
				if textureOffsetDict.get(texture.textureType,None) != None:
					texture.textureTypeOffset = textureOffsetDict[texture.textureType]
					#Serialize strings even if they'll be unused duplicates, this is the way the vanilla files are
					self.stringList.append(texture.textureType)
					currentStringOffset += len(texture.textureType)*2+2
				else:
					textureOffsetDict[texture.textureType] = currentStringOffset
					texture.textureTypeOffset = currentStringOffset
					self.stringList.append(texture.textureType)
					currentStringOffset += len(texture.textureType)*2+2
				
				if textureOffsetDict.get(texture.texturePath,None) != None:
					texture.texturePathOffset = textureOffsetDict[texture.texturePath]
					#Serialize strings even if they'll be unused duplicates, this is the way the vanilla files are
					self.stringList.append(texture.texturePath)
					currentStringOffset += len(texture.texturePath)*2+2
				else:
					textureOffsetDict[texture.texturePath] = currentStringOffset
					texture.texturePathOffset = currentStringOffset
					self.stringList.append(texture.texturePath)
					currentStringOffset += len(texture.texturePath)*2+2
		#Lastly get property names
		propNameOffsetDict = {}#Property names have to share offsets or the game will crash
		for material in self.materialList:
			for prop in material.propertyList:
				if propNameOffsetDict.get(prop.propName,None) != None:
					prop.propNameOffset = propNameOffsetDict[prop.propName]
					self.stringList.append(prop.propName)
					currentStringOffset += len(prop.propName)*2+2
				else:
					prop.propNameOffset = currentStringOffset
					propNameOffsetDict[prop.propName] = currentStringOffset
					#Serialize strings even if they'll be unused duplicates, this is the way the vanilla files are
					self.stringList.append(prop.propName)
					currentStringOffset += len(prop.propName)*2+2
		if gpbfEntriesSize != 0:
			gpbfNameOffsetDict = {}
			for material in self.materialList:
				material.GPBFBufferNameCount = len(material.gpbfBufferNameList)
				material.GPBFBufferPathCount = material.GPBFBufferNameCount
				material.GPUBufferOffset = currentGPBFOffset
				currentGPBFOffset += ((material.GPBFBufferNameCount*2) * self.sizeData.GPBF_ENTRY_SIZE)
				for index, entry in enumerate(material.gpbfBufferNameList):
					entry.nameUTF16Hash = hashUTF16(entry.name)
					entry.nameUTF8Hash = hashUTF8(entry.name)
					if gpbfNameOffsetDict.get(entry.name,None) != None:
						entry.nameOffset = gpbfNameOffsetDict[entry.name]
						#Serialize strings even if they'll be unused duplicates, this is the way the vanilla files are
						self.stringList.append(entry.name)
						currentStringOffset += len(entry.name)*2+2
					else:
						entry.nameOffset = currentStringOffset
						gpbfNameOffsetDict[entry.name] = currentStringOffset
						self.stringList.append(entry.name)
						currentStringOffset += len(entry.name)*2+2
					
					pathEntry = material.gpbfBufferPathList[index]
					
					if gpbfNameOffsetDict.get(pathEntry.name,None) != None:
						pathEntry.nameOffset = gpbfNameOffsetDict[pathEntry.name]
						#Serialize strings even if they'll be unused duplicates, this is the way the vanilla files are
						self.stringList.append(pathEntry.name)
						currentStringOffset += len(pathEntry.name)*2+2
					else:
						pathEntry.nameOffset = currentStringOffset
						gpbfNameOffsetDict[pathEntry.name] = currentStringOffset
						self.stringList.append(pathEntry.name)
						currentStringOffset += len(pathEntry.name)*2+2

					
		#stringTableSize = list(stringOffsetDict.items())[-1][1] + len(list(stringOffsetDict.items())[-1][0])*2 +2
		#stringTableSize = stringTableSize + getPaddingAmount(stringTableStartOffset+stringTableSize, 16)
		
		
		propDataStartOffset = currentStringOffset# + getPaddingAmount(currentStringOffset, 16)
		#Not padded

		#Loop through materials again now that the offsets have been gathered
		for index, material in enumerate(self.materialList):
			#print(propDataBlockOffsetList[index])
			material.propHeadersOffset = propertyEntryStartOffset + propHeaderOffsetList[index]
			material.texHeadersOffset = textureEntryStartOffset + texHeaderOffsetList[index]
			if material.GPUBufferOffset == 0:
				material.GPUBufferOffset = currentGPBFOffset
			material.propDataOffset = propDataStartOffset + propDataBlockOffsetList[index]
			
		currentMMTRSOffset = currentPropDataBlockOffset + propDataStartOffset
		for material in self.materialList:
			if material.mmtrsData != None:
				material.mmtrsDataOffset = currentMMTRSOffset
				listCount = len(material.mmtrsData.indexDataList)
				currentMMTRIndexListOffset =  currentMMTRSOffset + 8 * listCount
				material.mmtrsData.offsetList.clear()
				for i in range(0,listCount):
					material.mmtrsData.offsetList.append(currentMMTRIndexListOffset)
					currentMMTRIndexListOffset +=  4 + 4 * len(material.mmtrsData.indexDataList[i])
				currentMMTRSOffset = currentMMTRIndexListOffset
	def write(self,file,version):
		
		
		self.recalculateHashesAndOffsets(version)
		self.Header.write(file)
		#It would be more faster and more efficient to write everything to buffers instead of looping again for each entry type but this is fast enough so ¯\_(ツ)_/¯
		#Loop to write material entries
		print("Writing Material Entries")
		for material in self.materialList:
			#print(material)
			material.write(file,version,self.layout)
		#Loop to write texture entries
		print("Writing Texture Headers")
		for material in self.materialList:
			file.seek(material.texHeadersOffset)
			for texture in material.textureList:
				texture.write(file,version)
		#Loop to write property headers
		print("Writing Property Headers")
		for material in self.materialList:
			file.seek(material.propHeadersOffset)
			for prop in material.propertyList:
				prop.write(file,version)
		#Loop to write GPBF
		for material in self.materialList:
			file.seek(material.GPUBufferOffset)
			for i in range(0,material.GPBFBufferNameCount):
				material.gpbfBufferNameList[i].write(file)
				material.gpbfBufferPathList[i].write(file)
		#Write string table
		print("Writing Strings")
		"""
		for string in sorted(list(stringOffsetDict.items()),key = lambda item: item[1]):
			write_unicode_string(file, string[0])
		"""
		for string in self.stringList:
			write_unicode_string(file, string)
		#Clear string list after writing
		self.stringList = []
		#Loop over materials one last time to write property values
		
		print("Writing Property Values")
		for material in self.materialList:
			for prop in material.propertyList:
				file.seek(material.propDataOffset + prop.propDataOffset)
				for value in list(prop.propValue):
					write_float(file,value)
				file.write(b'\x00'*prop.padding)
					
		
		for material in self.materialList:
			if material.mmtrsData != None:
				file.seek(material.mmtrsDataOffset)
				#print(material.mmtrsData)
				material.mmtrsData.write(file)
def readMDF(filepath,preferredLayout = None):#preferredLayout: MDF_LAYOUT_* used when a shared version parses with more than one layout
	#print(textColors.OKCYAN + "__________________________________\nMDF read started." + textColors.ENDC)
	print("Opening " + filepath)
	try:  
		file = open(filepath,"rb")
	except:
		raiseError("Failed to open " + filepath)
	#try:
	version = int(os.path.splitext(filepath)[1].replace(".",""))
	#except:
		#raiseWarning("No number extension found on mdf file, defaulting to version 23")
		#version = 23
	mdfFile = MDFFile()
	mdfFile.fileVersion = version
	mdfFile.read(file,version,preferredLayout)
	file.close()
	#print(textColors.OKGREEN + "__________________________________\nMDF read finished." + textColors.ENDC)
	return mdfFile
def readMDFFast(filepath,preferredLayout = None):
	#print(textColors.OKCYAN + "__________________________________\nMDF read started." + textColors.ENDC)
	print("Opening " + filepath)
	try:  
		file = open(filepath,"rb")
	except:
		raiseError("Failed to open " + filepath)
	try:
		version = int(os.path.splitext(filepath)[1].replace(".",""))
	except:
		raiseWarning("No number extension found on mdf file, defaulting to version 23")
		version = 23
	mdfFile = MDFFile()
	debugprint("File Version "+str(version))
	mdfFile.read_fast(file,version,preferredLayout)
	file.close()
	#print(textColors.OKGREEN + "__________________________________\nMDF read finished." + textColors.ENDC)
	return mdfFile
def writeMDF(mdfFile,filepath):
	#print(textColors.OKCYAN + "__________________________________\nMDF write started." + textColors.ENDC)
	print("Opening " + filepath)
	try:
		file = open(filepath,"wb")
	except:
		raiseError("Failed to open " + filepath)
	try:
		version = int(os.path.splitext(filepath)[1].replace(".",""))
	except:
		raiseWarning("No number extension found on mdf file, defaulting to version 23")
		version = 23
	mdfFile.write(file,version)
	file.close()
	#print(textColors.OKGREEN + "__________________________________\nMDF write finished." + textColors.ENDC)
