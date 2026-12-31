"""Fur combing math on per-vertex vectors; no Blender API.

A groom vector is the tangential part of the unit fur direction: zero is
upright, length 1 lies flat. It has the same meaning as the RG channels of a
grooming texture, only stored in object space instead of tangent space.
"""
import numpy as np

MIN_LENGTH = .02 #shorter fur counts as none


def normalize(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def vertex_frames(position, normal, neighbour):
    """Tangent and bitangent per vertex, built from one fixed edge so that the
    same vertex gives matching frames on the rest mesh and on a posed one."""
    edge = position[neighbour] - position
    tangent = edge - normal * np.sum(edge * normal, axis=1, keepdims=True)
    #Loose vertices and edges along the normal have no usable direction.
    flat = np.linalg.norm(tangent, axis=1) <= 1e-6 * np.maximum(np.linalg.norm(edge, axis=1), 1e-12)
    if flat.any():
        axis = np.zeros((int(flat.sum()), 3))
        n = normal[flat]
        axis[np.arange(len(n)), np.argmin(np.abs(n), axis=1)] = 1
        tangent[flat] = axis - n * np.sum(axis * n, axis=1, keepdims=True)
    tangent = normalize(tangent)
    return tangent, np.cross(normal, tangent)


def to_frame(vectors, tangent, bitangent):
    return np.stack((np.sum(vectors * tangent, axis=1), np.sum(vectors * bitangent, axis=1)), axis=1)


def from_frame(coords, tangent, bitangent):
    return coords[:, :1] * tangent + coords[:, 1:2] * bitangent


def fur_direction(coords, normal, tangent, bitangent):
    """Unit direction from root to tip, as the shader rebuilds it from RG."""
    up = np.sqrt(np.maximum(1 - np.sum(coords * coords, axis=1, keepdims=True), 0))
    return from_frame(coords, tangent, bitangent) + normal * up


def brush_falloff(distance, radius):
    t = np.clip(1 - distance / max(radius, 1e-12), 0, 1)
    return t * t * (3 - 2 * t)


def rasterize(width, height, uv, values, padding=8, tolerance=.15):
    """Per-corner values drawn into a repeating texture, bottom row first.

    uv: (triangles, 3, 2), values: (triangles, 3, channels). Returns (texels, mask of the filled texels,
    mask of the texels where triangles overlap with values further apart than tolerance).
    """
    channels = values.shape[2]
    total = np.zeros((height * width, channels))
    count = np.zeros(height * width)
    overlap = np.zeros(height * width, dtype=bool)
    points = uv * (width, height) - .5
    low = np.ceil(points.min(axis=1) - 1e-6).astype(np.int64)
    high = np.floor(points.max(axis=1) + 1e-6).astype(np.int64)
    a, ab, ac = points[:, 0], points[:, 1] - points[:, 0], points[:, 2] - points[:, 0]
    area = ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]
    for k in np.flatnonzero((np.abs(area) > 1e-12) & (high >= low).all(axis=1)):
        x, y = np.meshgrid(np.arange(low[k, 0], high[k, 0] + 1), np.arange(low[k, 1], high[k, 1] + 1))
        x, y = x.ravel(), y.ravel()
        dx, dy = x - a[k, 0], y - a[k, 1]
        s = (dx * ac[k, 1] - dy * ac[k, 0]) / area[k]
        t = (dy * ab[k, 0] - dx * ab[k, 1]) / area[k]
        inside = (s >= -1e-6) & (t >= -1e-6) & (s + t <= 1 + 1e-6)
        s, t = s[inside, None], t[inside, None]
        texel = (y[inside] % height) * width + x[inside] % width
        new = values[k, 0] * (1 - s - t) + values[k, 1] * s + values[k, 2] * t
        overlap[texel] |= (count[texel] > 0) & (np.abs(total[texel] / np.maximum(count[texel], 1)[:, None] - new).max(axis=1) > tolerance)
        np.add.at(total, texel, new)
        np.add.at(count, texel, 1)
    #The game samples at vertices, and a vertex on an island border also reads the
    #texels outside: give those the vertex's own value.
    corner = np.floor(points.reshape(-1, 2)).astype(np.int64)
    flat = values.reshape(-1, channels)
    near_total, near_count = np.zeros_like(total), np.zeros_like(count)
    for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
        texel = ((corner[:, 1] + dy) % height) * width + (corner[:, 0] + dx) % width
        np.add.at(near_total, texel, flat)
        np.add.at(near_count, texel, 1)
    fill = (count == 0) & (near_count > 0)
    total[fill], count[fill] = near_total[fill], near_count[fill]
    result = (total / np.maximum(count, 1)[:, None]).reshape(height, width, channels)
    filled = (count > 0).reshape(height, width)
    for _ in range(padding):
        spread, amount = np.zeros_like(result), np.zeros((height, width))
        for axis, step in ((0, 1), (0, -1), (1, 1), (1, -1)):
            mask = np.roll(filled, step, axis)
            spread += np.roll(result, step, axis) * mask[..., None]
            amount += mask
        grow = ~filled & (amount > 0)
        if not grow.any():
            break
        result[grow] = spread[grow] / amount[grow][:, None]
        filled |= grow
    return result, filled, overlap.reshape(height, width)


def brush_vertices(position, normal, center, radius, view, allowed=None):
    """Vertices under the brush that face the viewer. Returns (indices, falloff weight, facing 0..1)."""
    offset = position - center
    square = np.sum(offset * offset, axis=1)
    inside = square < radius * radius
    index = np.flatnonzero(inside if allowed is None else inside & allowed)
    facing = -(normal[index] @ view)
    index, facing = index[facing > 0], facing[facing > 0]
    return index, brush_falloff(np.sqrt(square[index]), radius), facing


def comb(coords, position, normal, tangent, bitangent, center, radius, drag, view, strength, lean, travel, allowed=None):
    """Turn the vectors under the brush toward the drag. Returns (indices, new coords).

    drag: movement of the brush in the view plane. view: unit vector into the screen.
    allowed: mask of the vertices that may change, all when None.
    travel: length of this step in brush radii, so the result does not depend on
    how many steps a stroke is split into.
    """
    index, weight, facing = brush_vertices(position, normal, center, radius, view, allowed)
    if not len(index):
        return index, coords[index]
    drag = drag / max(np.linalg.norm(drag), 1e-12)
    #The tangent that looks parallel to the drag on screen, not its projection
    #along the normal.
    target = facing[:, None] * drag + (normal[index] @ drag)[:, None] * view
    size = np.linalg.norm(target, axis=1)
    target = to_frame(target / np.maximum(size, 1e-12)[:, None], tangent[index], bitangent[index]) * lean
    weight = weight * np.clip(size * 4, 0, 1)
    amount = 1 - (1 - np.clip(strength * weight, 0, 1)) ** (travel * 4)
    old = coords[index]
    return index, old + (target - old) * amount[:, None]


def change_length(lengths, index, weight, strength, travel, shorten):
    """New lengths (0..1) of the vertices under the brush. Shortening ends at exactly 0, no fur."""
    step = strength * weight * travel * .4
    if not shorten:
        return np.minimum(lengths[index] + step, 1)
    result = lengths[index] - step
    return np.where((result < MIN_LENGTH) & (step > 0), 0, result)


def smooth_pairs(position, normal, edges, allowed):
    """Which vertices are averaged for which point of the surface.

    UV seams split a vertex in two that no edge connects; vertices at the same
    place with a similar normal count as one point. Returns (point of every
    vertex, one vertex of every point, pairs of point and vertex).
    """
    _, first, place = np.unique(np.round(position, 6), axis=0, return_index=True, return_inverse=True)
    place = place.reshape(-1)
    #The two sides of a flat sheet share positions but not fur.
    other_side = np.sum(normal * normal[first[place]], axis=1) < .5
    _, first, point = np.unique(place * 2 + other_side, return_index=True, return_inverse=True)
    own = np.arange(len(position))
    pairs = np.concatenate((np.stack((point, own), axis=1),
        np.stack((point[edges[:, 0]], edges[:, 1]), axis=1), np.stack((point[edges[:, 1]], edges[:, 0]), axis=1)))
    return point, first, pairs[allowed[pairs[:, 1]]]


def smooth(coords, lengths, normal, tangent, bitangent, index, amount, point, first, pairs):
    """Move direction and length of the vertices in index toward the average around them."""
    slot = np.full(len(first), -1)
    points = np.unique(point[index])
    slot[points] = np.arange(len(points))
    row = slot[pairs[:, 0]]
    source, row = pairs[row >= 0, 1], row[row >= 0]
    here = normal[first[points]]
    there = normal[source]
    vectors = from_frame(coords[source], tangent[source], bitangent[source])
    #Turned along with the surface: on a curved one a plain average would raise the fur.
    n = here[row]
    vectors = vectors - (n + there) * (np.sum(vectors * n, axis=1) / np.maximum(1 + np.sum(n * there, axis=1), .1))[:, None]
    count = np.bincount(row, minlength=len(points))
    mean = np.stack([np.bincount(row, vectors[:, k], len(points)) for k in range(3)], axis=1) / count[:, None]
    mean_length = np.bincount(row, lengths[source], len(points)) / count
    own = slot[point[index]]
    target = to_frame(mean[own], tangent[index], bitangent[index])
    return (coords[index] + (target - coords[index]) * amount[:, None],
            lengths[index] + (mean_length[own] - lengths[index]) * amount)
