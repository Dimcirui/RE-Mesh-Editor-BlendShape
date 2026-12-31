"""Fur mask: a base picture with a painted layer over it, turned into the hard cutout that the game draws."""
import zlib

import numpy as np

LOW, HIGH = .05, .95 #below nothing is left, above nothing is cut
STEEP = .25 #difference between near texels that makes an outline
NEAR = [(y, x) for y in (-1, 0, 1) for x in (-1, 0, 1)] + [(y, x) for y in (-2, 0, 2) for x in (-2, 0, 2) if y or x]


def _noise(size=256):
    """Values from 0 to 1, equally often, without large light or dark patches. It repeats."""
    white = np.random.default_rng(3).random((size, size))
    rate = np.hypot(np.fft.fftfreq(size)[:, None], np.fft.fftfreq(size)[None])
    fine = np.real(np.fft.ifft2(np.fft.fft2(white) * (1 - np.exp(-(rate / .22) ** 2))))
    rank = np.empty(size * size)
    rank[np.argsort(fine, axis=None)] = (np.arange(size * size) + .5) / (size * size)
    return rank.reshape(size, size).astype(np.float32)


#Fur looks full until most of it is gone, because the hairs lean over the gaps. The square root
#leaves the square of the gray, so that half gray looks thin.
NOISE = np.sqrt(_noise())


def cut(mask, texels=None):
    """Red channel for a flat square mask, or for some of its texels.

    The game samples it smoothly and keeps what is above one half. Outlines therefore
    keep their gray, which places them more finely than the texels. Even gray becomes
    small gaps, as many as the gray is dark.
    """
    size = int(round(len(mask) ** .5))
    grain = max(size // 1024, 1) #the gaps stay as large as hairs in finer masks
    if texels is None:
        value = mask.reshape(size, size)
        wide = np.pad(value, 2, mode='wrap')
        near = (wide[2 + dy:2 + dy + size, 2 + dx:2 + dx + size] for dy, dx in NEAR)
        row = np.arange(size) // grain % len(NOISE)
        noise = NOISE[np.ix_(row, row)]
    else:
        y, x, value = texels // size, texels % size, mask[texels]
        near = (mask[(y + dy) % size * size + (x + dx) % size] for dy, dx in NEAR)
        noise = NOISE[y // grain % len(NOISE), x // grain % len(NOISE)]
    low, high = value.copy(), value.copy()
    for other in near:
        np.minimum(low, other, out=low)
        np.maximum(high, other, out=high)
    return np.where(high - low > STEEP, value, value > LOW + noise * (HIGH - LOW)).astype(np.float32).ravel()


def resize(picture, size):
    """Square picture (rows, columns, channels) in another size: averaged when smaller, else interpolated."""
    from .sfur_preview_math import bilinear_repeat
    height, width = picture.shape[:2]
    step = size
    while step < max(height, width):
        step *= 2
    if (height, width) != (step, step):
        axis = (np.arange(step) + .5) / step
        rows = [bilinear_repeat(picture, np.stack(np.meshgrid(axis, part), axis=-1).reshape(-1, 2)) for part in np.array_split(axis, max(step // 256, 1))]
        picture = np.concatenate(rows).reshape(step, step, -1).astype(np.float32)
    while step > size:
        picture = (picture[::2, ::2] + picture[1::2, ::2] + picture[::2, 1::2] + picture[1::2, 1::2]) / 4
        step //= 2
    return picture


class Layer:
    """Painted values (0 bare, 1 fur) and how much they cover the base, both flat, bottom row first."""

    def __init__(self, size):
        self.size = size
        self.value, self.cover = np.zeros((2, size * size), dtype=np.float32)
        self.begin()

    def begin(self):
        """Start a stroke. Within one, passing over a place again does not add up."""
        self.before = None
        self.stroke = np.zeros(0, dtype=np.float32)

    def paint(self, texels, weight, target):
        """Returns the texels that changed."""
        if self.before is None:
            self.before = self.value.copy(), self.cover.copy()
            self.stroke = np.zeros(self.size * self.size, dtype=np.float32)
        more = weight > self.stroke[texels] + 1e-4
        texels, weight = texels[more], weight[more]
        self.stroke[texels] = weight
        value, cover = self.before[0][texels], self.before[1][texels]
        total = 1 - (1 - cover) * (1 - weight)
        self.cover[texels] = total
        self.value[texels] = (value * cover * (1 - weight) + target * weight) / np.maximum(total, 1e-6)
        return texels

    def undo_stroke(self):
        if self.before is not None:
            self.value, self.cover = self.before
        self.begin()

    def over(self, base, texels=slice(None)):
        cover = self.cover[texels]
        return base[texels] * (1 - cover) + self.value[texels] * cover

    def pack(self):
        data = zlib.compress(np.round(np.concatenate((self.value, self.cover)) * 255).astype(np.uint8).tobytes(), 1)
        return np.concatenate((np.array([self.size, len(data)], dtype=np.int32), np.frombuffer(data + bytes(-len(data) % 4), dtype=np.int32)))

    @classmethod
    def unpack(cls, packed, size):
        """From pack(), in the given size."""
        old, length = int(packed[0]), int(packed[1])
        planes = np.frombuffer(zlib.decompress(packed[2:].tobytes()[:length]), dtype=np.uint8).reshape(2, old, old).astype(np.float32) / 255
        layer = cls(size)
        if old != size:
            #The value counts only where it covers.
            mixed = resize(np.stack((planes[0] * planes[1], planes[1]), axis=-1), size)
            planes = mixed[..., 0] / np.maximum(mixed[..., 1], 1e-6), mixed[..., 1]
        layer.value, layer.cover = (np.array(p, dtype=np.float32).ravel() for p in planes)
        return layer
