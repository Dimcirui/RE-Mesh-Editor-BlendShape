"""Reads how many skin weights a master material (MMTR) file uses.

Every compiled vertex shader in the file has an input signature (DXBC container,
ISG1 chunk) that lists which components of INDEX and WEIGHT it reads. The rules
that turn them into a weight count follow REasy (MIT), file_handlers/mmtr/analysis.py.
"""
import mmap
import struct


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


def _signatures(data):
	"""Yield (INDEX components read, WEIGHT components read) of each shader input signature."""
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
					yield used[b"INDEX"], used[b"WEIGHT"]
				following = start + length
		start = data.find(b"DXBC", following)


def readWeightCount(path):
	"""Weights per vertex the MMTR file reads, or None when it has no skinning or cannot be read."""
	try:
		with open(path, "rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
			pairs = set(_signatures(data))
	except (OSError, ValueError, struct.error, IndexError):
		return None
	# Passes that read indices only sit next to skinned ones in some templates; the highest count wins
	return max((countWeights(*pair) for pair in pairs), default=0) or None
