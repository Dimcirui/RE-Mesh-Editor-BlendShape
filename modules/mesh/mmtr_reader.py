"""Reads how many skin weights a master material (MMTR) file uses.

Every compiled vertex shader in the file has an input signature (DXBC container,
ISG1 chunk) that lists which components of INDEX and WEIGHT it reads. The rules
that turn them into a weight count follow REasy (MIT), file_handlers/mmtr/analysis.py.
The signature does not tell how the bone indices are packed; the constants of the
shader code do.
"""
import mmap
import struct
from typing import NamedTuple


def countWeights(indexCount, weightCount):
	"""Weights per vertex for the INDEX and WEIGHT components a shader reads, 0 when it has no skinning."""
	if weightCount == 0:
		return 1 if indexCount in (3, 4) else 0  # rigid: only the first bone
	if weightCount in (indexCount, indexCount - 1):  # the last weight may be 1 minus the others
		return indexCount
	# INDEX bytes unpacked to 10-bit indices by the shader itself: only the weights tell the count
	if weightCount in (5, 6):
		return 6
	if weightCount in (11, 12):
		return 12
	return 0


class _BitReader:
	"""LLVM bitstream reader, only as much as is needed to collect integer constants."""

	def __init__(self, data):
		self.data = data
		self.position = 0

	def read(self, width):
		start = self.position >> 3
		value = int.from_bytes(self.data[start:start + 9], "little") >> (self.position & 7)
		self.position += width
		return value & ((1 << width) - 1)

	def readVBR(self, width):
		high = 1 << (width - 1)
		value = shift = 0
		while True:
			part = self.read(width)
			value |= (part & (high - 1)) << shift
			if not part & high:
				return value
			shift += width - 1

	def align(self):
		self.position = (self.position + 31) & ~31

	def readAbbreviation(self):
		operands = []
		remaining = self.readVBR(5)
		while remaining:
			remaining -= 1
			if self.read(1):
				operands.append(("literal", self.readVBR(8)))
				continue
			encoding = self.read(3)  # 1 fixed, 2 VBR, 3 array, 4 char6, 5 blob
			operands.append((encoding, self.readVBR(5) if encoding in (1, 2) else 0))
		return operands

	def _readOperand(self, operand):
		kind, value = operand
		if kind == "literal":
			return value
		if kind == 1:
			return self.read(value) if value else 0
		if kind == 2:
			return self.readVBR(value) if value else 0
		if kind == 4:
			return self.read(6)
		raise ValueError("unexpected abbreviation operand")

	def readRecord(self, abbreviation):
		"""[code, values...]"""
		if abbreviation is None:
			code = self.readVBR(6)
			return [code] + [self.readVBR(6) for _ in range(self.readVBR(6))]
		record = []
		i = 0
		while i < len(abbreviation):
			if abbreviation[i][0] == 3:
				record += [self._readOperand(abbreviation[i + 1]) for _ in range(self.readVBR(6))]
				break
			if abbreviation[i][0] == 5:
				length = self.readVBR(6)
				self.align()
				self.position += length * 8
				self.align()
				break
			record.append(self._readOperand(abbreviation[i]))
			i += 1
		return record


_BLOCKINFO, _MODULE, _CONSTANTS, _FUNCTION = 0, 8, 11, 12


def _integerConstants(bitcode):
	"""Values of all integer constants of an LLVM module."""
	reader = _BitReader(bitcode)
	reader.position = 32  # magic
	shared = {}  # block id -> abbreviations from BLOCKINFO
	found = set()

	def readBlock(block, width, end):
		abbreviations = list(shared.get(block, ()))
		target = None
		while reader.position < end:
			kind = reader.read(width)
			if kind == 0:
				reader.align()
				return
			if kind == 1:
				child = reader.readVBR(8)
				childWidth = reader.readVBR(4)
				reader.align()
				childEnd = reader.read(32) * 32
				childEnd += reader.position
				if child in (_BLOCKINFO, _MODULE, _CONSTANTS, _FUNCTION):
					readBlock(child, childWidth, childEnd)
				reader.position = childEnd
				if block == _FUNCTION and child == _CONSTANTS:
					return  # the constants come before the instructions
			elif kind == 2:
				abbreviation = reader.readAbbreviation()
				if block == _BLOCKINFO:
					shared.setdefault(target, []).append(abbreviation)
				else:
					abbreviations.append(abbreviation)
			else:
				record = reader.readRecord(None if kind == 3 else abbreviations[kind - 4])
				if block == _BLOCKINFO and record[0] == 1:
					target = record[1]
				elif block == _CONSTANTS and record[0] == 4:
					found.add(-(record[1] >> 1) if record[1] & 1 else record[1] >> 1)

	readBlock(None, 2, len(bitcode) * 8)
	return found


def _shaderConstants(container):
	"""Integer constants of the DXIL program in a DXBC container."""
	for offset in struct.unpack_from(f"<{struct.unpack_from('<I', container, 28)[0]}I", container, 32):
		if container[offset:offset + 4] == b"DXIL":
			magic = offset + 16  # chunk header, program version and size
			start, size = struct.unpack_from("<II", container, magic + 8)
			return _integerConstants(container[magic + start:magic + start + size])
	return set()


def _signatures(data):
	"""Yield (INDEX components read, WEIGHT components read, start, length) of each shader input signature."""
	size = len(data)
	start = data.find(b"DXBC")
	while start >= 0:
		following = start + 4
		if start + 32 <= size:
			length, chunkCount = struct.unpack_from("<II", data, start + 24)
			if 0 < chunkCount < 40 and 32 + chunkCount * 4 <= length <= size - start:
				for offset in struct.unpack_from(f"<{chunkCount}I", data, start + 32):
					chunk = start + offset
					if data[chunk:chunk + 4] != b"ISG1":
						continue
					used = {b"INDEX": 0, b"WEIGHT": 0}
					for i in range(struct.unpack_from("<I", data, chunk + 8)[0]):
						element = chunk + 16 + i * 32
						name = chunk + 8 + struct.unpack_from("<I", data, element + 4)[0]
						semantic = data[name:data.find(b"\0", name)]
						if semantic in used:
							used[semantic] += (data[element + 25] & 15).bit_count()
					yield used[b"INDEX"], used[b"WEIGHT"], start, length
				following = start + length
		start = data.find(b"DXBC", following)


class TemplateInfo(NamedTuple):
	weights: int | None  # weights per vertex, None without skinning
	unpacksIndices: bool  # has the 10-bit mask 1023
	testsMarker: bool  # also has the marker threshold (192) of the mixed 8/10-bit layout


NO_INFO = TemplateInfo(None, False, False)


def readTemplate(path):
	"""How the MMTR file skins, or NO_INFO when it cannot be read."""
	try:
		with open(path, "rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
			shaders = [(countWeights(index, weight), start, length) for index, weight, start, length in _signatures(data)]
			# Passes that read indices only sit next to skinned ones in some templates; the highest count wins
			weights = max((shader[0] for shader in shaders), default=0)
			if not weights:
				return NO_INFO
			skinned = [shader for shader in shaders if shader[0] == weights]
			unpacks = marker = True
			for _, start, length in (skinned[0], skinned[-1]):
				try:
					constants = _shaderConstants(data[start:start + length])
				except (ValueError, IndexError, struct.error, RecursionError):
					constants = set()
				unpacks = unpacks and 1023 in constants
				marker = marker and bool(constants & {191, 192})  # x >= 192 may be compiled to x > 191
			return TemplateInfo(weights, unpacks, unpacks and marker)
	except (OSError, ValueError, struct.error, IndexError):
		return NO_INFO
