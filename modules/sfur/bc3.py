"""BC3 compression for strand maps.

BC7 blurs the length of thin hairs in alpha. BC3 stores alpha on its own, as the
game's strand maps do. Not done with texconv: its BC3 encoder leaves threads
behind that crash Blender when the library is unloaded.
"""
import struct

import numpy as np

DXGI = 77
CHUNK = 65536 #blocks


def _pack565(color):
    r, g, b = (np.round(np.clip(color[..., k], 0, 1) * m).astype(np.uint32) for k, m in enumerate((31, 63, 31)))
    return r << 11 | g << 5 | b


def _unpack565(value):
    return np.stack(((value >> 11) / 31, (value >> 5 & 63) / 63, (value & 31) / 31), axis=-1)


def _encode(blocks):
    """(n, 16, 4) floats to (n, 16) bytes."""
    count, result = len(blocks), np.zeros((len(blocks), 16), dtype=np.uint8)
    alpha = np.round(np.clip(blocks[..., 3], 0, 1) * 255)
    high, low = alpha.max(axis=1), alpha.min(axis=1)
    step = np.where(high > low, (high - low) / 7, 1)
    level = np.round((high[:, None] - alpha) / step[:, None]).astype(np.uint64)
    #Order of the palette: high, low, then the six values between them from high to low.
    index = np.where(level == 0, 0, np.where(level == 7, 1, level + 1)).astype(np.uint64)
    index[high == low] = 0
    bits = np.bitwise_or.reduce(index << (3 * np.arange(16, dtype=np.uint64)), axis=1)
    result[:, 0], result[:, 1] = high, low
    result[:, 2:8] = bits.astype('<u8').view(np.uint8).reshape(count, 8)[:, :6]

    #Colors on the line through their mean in the direction in which they differ most.
    color = blocks[..., :3].astype(np.float64)
    mean = color.mean(axis=1, keepdims=True)
    offset = color - mean
    axis = np.linalg.eigh(np.einsum('nki,nkj->nij', offset, offset))[1][..., -1]
    along = np.einsum('nki,ni->nk', offset, axis)
    ends = [_pack565(mean[:, 0] + axis * edge[:, None]) for edge in (along.max(axis=1), along.min(axis=1))]
    first, second = np.maximum(*ends), np.minimum(*ends)
    a, b = _unpack565(first), _unpack565(second)
    palette = np.stack((a, b, (2 * a + b) / 3, (a + 2 * b) / 3), axis=1)
    index = np.argmin(np.sum((color[:, :, None] - palette[:, None]) ** 2, axis=-1), axis=2).astype(np.uint32)
    bits = np.bitwise_or.reduce(index << (2 * np.arange(16, dtype=np.uint32)), axis=1)
    result[:, 8:12] = np.stack((first, second), axis=1).astype('<u2').view(np.uint8).reshape(count, 4)
    result[:, 12:16] = bits.astype('<u4').view(np.uint8).reshape(count, 4)
    return result


def dds(levels):
    """DDS file from square RGBA pictures (bottom row first), each half as large as the one before."""
    size = len(levels[0])
    header = struct.pack('<4s7I44x', b'DDS ', 124, 0xA1007, size, size, size * size, 1, len(levels))
    header += struct.pack('<2I4s5I', 32, 4, b'DX10', 0, 0, 0, 0, 0) + struct.pack('<5I', 0x401008, 0, 0, 0, 0)
    parts = [header, struct.pack('<5I', DXGI, 3, 0, 1, 0)]
    for level in levels:
        n = len(level) // 4
        blocks = level[::-1].reshape(n, 4, n, 4, 4).transpose(0, 2, 1, 3, 4).reshape(n * n, 16, 4)
        parts += [_encode(blocks[start:start + CHUNK]).tobytes() for start in range(0, n * n, CHUNK)]
    return b''.join(parts)
