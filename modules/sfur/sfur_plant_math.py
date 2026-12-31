"""Planted shell fur: stamps on the surface, drawn into a strand-length map. No Blender API.

A stamp is one brush mark at a fixed place of the rest mesh and expands to one or
more strands. The map covers the whole UV layout instead of repeating, and every
texel is measured on the surface, so strands stay round under UV stretch and
continue across UV seams.
"""
import numpy as np

from .sfur_groom_math import normalize

STAMP = np.dtype([('position', 'f4', 3), ('normal', 'f4', 3), ('size', 'f4'), ('length', 'f4'), ('random', 'f4'),
    ('gap', 'f4'), ('shape', 'i4'), ('seed', 'u4')])
SINGLE, TUFT, DOWN = range(3)
#Strands per stamp, radius of the stamp in strand radii.
COUNT = {SINGLE: 1, TUFT: 7, DOWN: 16}
EXTENT = {SINGLE: 1., TUFT: 2.3, DOWN: 4.3}


class Form:
    """Shape drawn by the user: heights 0..1 in a square seen from above, bottom row first.
    hairs: how many hair widths the square spans."""

    def __init__(self, heights, hairs):
        self.heights, self.hairs = heights.astype(np.float64), hairs
        #Per half width of the square, as the slope of a cone is 1.
        scale = len(heights) / 2
        self.slope = -np.gradient(self.heights, axis=1) * scale, -np.gradient(self.heights, axis=0) * scale

    def sample(self, x, y):
        """(height, slope along x, along y) at points of the circle -1..1."""
        n = len(self.heights)
        u, v = np.clip((x + 1) / 2 * n - .5, 0, n - 1.001), np.clip((y + 1) / 2 * n - .5, 0, n - 1.001)
        i, j = u.astype(int), v.astype(int)
        u, v = u - i, v - j
        read = lambda a: (a[j, i] * (1 - u) + a[j, i + 1] * u) * (1 - v) + (a[j + 1, i] * (1 - u) + a[j + 1, i + 1] * u) * v
        height, sx, sy = read(self.heights), read(self.slope[0]), read(self.slope[1])
        steep = np.maximum(np.hypot(sx, sy), 1)
        return height, sx / steep, sy / steep


FORMS = {} #by shape number, above DOWN


def extent_of(shape):
    return EXTENT[shape] if shape in EXTENT else FORMS[shape].hairs if shape in FORMS else 1.


def relief(x, y, taper, turn, form):
    """(height, slope along x, along y) of strands at points relative to their radius."""
    distance = np.hypot(x, y)
    height, sx, sy = np.where(distance < 1, 1 - np.minimum(distance, 1) ** taper, 0), x.copy(), y.copy()
    for number in np.unique(form):
        if number not in FORMS:
            continue
        rows = np.flatnonzero(form == number)
        c, s = np.cos(turn[rows]), np.sin(turn[rows])
        h, a, b = FORMS[number].sample(x[rows] * c + y[rows] * s, y[rows] * c - x[rows] * s)
        height[rows] = np.where(distance[rows] < 1, h, 0)
        sx[rows], sy[rows] = a * c - b * s, a * s + b * c
    return height, sx, sy


_NOISE = np.random.default_rng(7).random(65536)
#Relief of the strand normals and blue value, as in the strand maps of the game.
RELIEF, BLUE = .31, .74
MARGIN = 6 #texels drawn past the UV borders


def noise(seed, k):
    return _NOISE[(seed.astype(np.int64) * 31 + k * 7919) % len(_NOISE)]


def frames(normal):
    axis = np.zeros_like(normal)
    axis[np.arange(len(normal)), np.argmin(np.abs(normal), axis=1)] = 1
    tangent = normalize(np.cross(axis, normal))
    return tangent, np.cross(normal, tangent)


def expand(stamps, taper=1.):
    """Strands of the stamps: position, normal, radius, length (0..1), taper (1 is a cone, below 1
    a soft tip, above 1 a blunt one), row of the stamp, turn and shape number."""
    parts = []
    normals = stamps['normal'].astype(np.float64)
    tangent, bitangent = frames(normals)
    for shape, count in COUNT.items():
        rows = np.flatnonzero(stamps['shape'] == shape)
        if not len(rows):
            continue
        s = stamps[rows]
        radius, turn = s['size'].astype(np.float64) / 2, noise(s['seed'], 0) * 2 * np.pi
        for k in range(count):
            r1, r2, r3 = (noise(s['seed'], 1 + k * 3 + j) for j in range(3))
            length, profile = s['length'] * (1 - s['random'] * r1), taper
            distance, angle = np.zeros(len(s)), turn
            if shape == TUFT and k:
                distance = radius * (1.2 + .25 * r2)
                angle = turn + (k + .5 * (r3 - .5)) * np.pi / 3
                length = length * .8
            elif shape == DOWN:
                distance = radius * 3.6 * np.sqrt((k + .5) / count) + radius * .5 * (r2 - .5)
                angle = turn + k * 2.39996 + (r3 - .5) * .5
                profile = .6
            offset = tangent[rows] * (np.cos(angle) * distance)[:, None] + bitangent[rows] * (np.sin(angle) * distance)[:, None]
            parts.append((s['position'] + offset, normals[rows], radius * (1 - .4 * s['random'] * r2), length, np.full(len(s), profile), rows, turn, np.full(len(s), shape)))
    for shape in np.unique(stamps['shape']):
        if shape in COUNT:
            continue
        rows = np.flatnonzero(stamps['shape'] == shape)
        s = stamps[rows]
        r1, r2 = noise(s['seed'], 1), noise(s['seed'], 2)
        parts.append((s['position'].astype(np.float64), normals[rows], s['size'] / 2 * extent_of(shape) * (1 - .2 * s['random'] * r2),
            s['length'] * (1 - s['random'] * r1), np.full(len(s), taper), rows, noise(s['seed'], 0) * 2 * np.pi, np.full(len(s), shape)))
    if not parts:
        return (np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0), np.zeros(0), np.zeros(0), np.zeros(0, dtype=int), np.zeros(0), np.zeros(0, dtype=int))
    return tuple(np.concatenate(p) for p in zip(*parts))


def extents(stamps):
    shapes, index = np.unique(stamps['shape'], return_inverse=True)
    return np.array([extent_of(k) for k in shapes])[index.ravel()] * stamps['size'] / 2


def scatter(candidates, gap, placed, placed_gap, density=None):
    """Rows of the candidates that keep their distance from the placed stamps and from each other.
    density: 0..1 per candidate. Wider distances instead of a chance to grow, so that brushing
    again and again does not fill thin fur up."""
    spread = np.ones(len(candidates)) if density is None else 1 / np.sqrt(density)
    limit = ((placed_gap + gap) / 2 * spread[:, None]) ** 2
    free = np.ones(len(candidates), dtype=bool)
    if len(placed):
        square = np.sum((candidates[:, None] - placed[None]) ** 2, axis=2)
        free = (square >= limit).all(axis=1)
    taken = []
    for k in np.flatnonzero(free):
        if all(np.sum((candidates[k] - candidates[j]) ** 2) >= (gap * spread[k]) ** 2 for j in taken):
            taken.append(k)
    return np.array(taken, dtype=int)


class StrandMap:
    """RGBA texels (bottom row first) with the strand length in alpha and strand normals in RG."""

    def __init__(self, size, position, uv, curve):
        """position, uv: rest corners of the fur triangles, (triangles, 3, 3) and (triangles, 3, 2)."""
        self.size, self.curve = size, max(curve, .01)
        self.position, self.uv = position.astype(np.float64), uv.astype(np.float64)
        edge, step = self.position[:, 1:] - self.position[:, :1], self.uv[:, 1:] - self.uv[:, :1]
        area = step[:, 0, 0] * step[:, 1, 1] - step[:, 0, 1] * step[:, 1, 0]
        self.usable = np.abs(area) > 1e-14
        safe = np.where(self.usable, area, 1)
        inverse = np.stack((step[:, 1, 1], -step[:, 0, 1], -step[:, 1, 0], step[:, 0, 0]), axis=1).reshape(-1, 2, 2) / safe[:, None, None]
        #Change of the surface position with u and with v, and the other way round.
        self.along = np.einsum('tij,tjk->tik', inverse, edge)
        self.back = np.linalg.pinv(self.along)
        self.normal = normalize(np.cross(edge[:, 0], edge[:, 1]))
        self.axes = normalize(self.along)
        self.middle = self.position.mean(axis=1)
        self.reach = np.linalg.norm(self.position - self.middle[:, None], axis=2).max(axis=1)
        self.owner = self._owners()
        self.height = np.zeros(size * size, dtype=np.float32)
        self.texels = np.empty((size * size, 4), dtype=np.float32)
        self.clear()

    def clear(self):
        self.height[:] = 0
        self.texels[:] = (.5, .5, BLUE, 0)

    def _owners(self):
        """Triangle of every texel. Texels around the UV islands belong to the nearest triangle."""
        size = self.size
        owner = np.full((size, size), -1, dtype=np.int32)
        points = self.uv * size - .5
        low, high = np.ceil(points.min(axis=1) - 1e-6).astype(int), np.floor(points.max(axis=1) + 1e-6).astype(int)
        for t in np.flatnonzero(self.usable & (high >= low).all(axis=1)):
            x, y = np.meshgrid(np.arange(low[t, 0], high[t, 0] + 1), np.arange(low[t, 1], high[t, 1] + 1))
            a, b, c = points[t]
            ab, ac = b - a, c - a
            area = ab[0] * ac[1] - ab[1] * ac[0]
            s = ((x - a[0]) * ac[1] - (y - a[1]) * ac[0]) / area
            r = ((y - a[1]) * ab[0] - (x - a[0]) * ab[1]) / area
            inside = (s >= -1e-6) & (r >= -1e-6) & (s + r <= 1 + 1e-6)
            owner[y[inside] % size, x[inside] % size] = t
        for _ in range(MARGIN):
            empty = owner < 0
            source = owner.copy()
            for axis, step in ((0, 1), (0, -1), (1, 1), (1, -1)):
                near = np.roll(source, step, axis)
                fill = empty & (near >= 0)
                owner[fill] = near[fill]
                empty &= ~fill
        return owner.ravel()

    def near(self, stamps, only=None):
        """(stamp, triangle) rows whose bounding spheres meet. only: mask of the triangles to look at."""
        limit, parts = extents(stamps), []
        index = np.arange(len(self.middle)) if only is None else np.flatnonzero(only)
        middle, reach = self.middle[index], self.reach[index]
        step = max(int(4e6 // max(len(index), 1)), 1)
        for start in range(0, len(stamps), step):
            part = slice(start, start + step)
            square = np.sum((stamps['position'][part, None] - middle[None]) ** 2, axis=2)
            rows, triangles = np.nonzero(square < (limit[part, None] + reach[None]) ** 2)
            parts.append(np.stack((rows + start, index[triangles]), axis=1))
        return np.concatenate(parts) if parts else np.zeros((0, 2), dtype=int)

    def _touching(self, point, radius, triangle):
        """Mask of the points that reach their triangle."""
        corners = self.position[triangle]
        n = self.normal[triangle]
        height = np.sum((point - corners[:, 0]) * n, axis=1)
        inside, square = np.ones(len(point), dtype=bool), np.full(len(point), np.inf)
        for k in range(3):
            a, edge = corners[:, k], corners[:, (k + 1) % 3] - corners[:, k]
            step = point - a
            inside &= np.sum(np.cross(edge, step) * n, axis=1) >= 0
            along = np.clip(np.sum(step * edge, axis=1) / np.maximum(np.sum(edge * edge, axis=1), 1e-20), 0, 1)
            square = np.minimum(square, np.sum((step - edge * along[:, None]) ** 2, axis=1))
        return (inside & (np.abs(height) < radius * 2)) | (square < radius * radius)

    def draw(self, stamps, only=None):
        """only: mask of the triangles to draw on."""
        pairs = self.near(stamps, self.usable if only is None else self.usable & only)
        if not len(pairs):
            return
        position, normal, radius, length, taper, stamp, turn, form = expand(stamps)
        axes = frames(normal)
        #Every strand of a stamp with every triangle near that stamp.
        order = np.argsort(pairs[:, 0], kind='stable')
        count = np.bincount(pairs[:, 0], minlength=len(stamps))
        first = np.cumsum(count) - count
        times = count[stamp]
        strand = np.repeat(np.arange(len(stamp)), times)
        inner = np.arange(len(strand)) - np.repeat(np.cumsum(times) - times, times)
        triangle = pairs[order, 1][first[stamp[strand]] + inner]
        keep = np.sum(normal[strand] * self.normal[triangle], axis=1) > 0
        strand, triangle = strand[keep], triangle[keep]
        keep = self._touching(position[strand], radius[strand], triangle)
        strand, triangle = strand[keep], triangle[keep]
        if not len(strand):
            return
        size = self.size
        #Foot point of the strand in the UV plane of the triangle, in texels.
        uv = self.uv[triangle, 0] + np.einsum('nj,njk->nk', position[strand] - self.position[triangle, 0], self.back[triangle])
        centre = uv * size - .5
        reach = np.ceil(radius[strand, None] * np.linalg.norm(self.back[triangle], axis=1) * size).astype(int) + 1
        reach = np.minimum(reach, size // 2 - 1)
        bucket = np.maximum(reach, 1)
        bucket = 2 ** np.ceil(np.log2(bucket)).astype(int)
        for key in np.unique(bucket[:, 0] * 65536 + bucket[:, 1]):
            rows = np.flatnonzero(bucket[:, 0] * 65536 + bucket[:, 1] == key)
            half = divmod(int(key), 65536)
            gx, gy = (g.ravel() for g in np.meshgrid(np.arange(-half[0], half[0] + 1), np.arange(-half[1], half[1] + 1)))
            chunk = max(int(2e6 // len(gx)), 1)
            for start in range(0, len(rows), chunk):
                self._draw(rows[start:start + chunk], strand, triangle, centre, gx, gy, normal, axes, radius, length, taper, turn, form)

    def _draw(self, rows, strand, triangle, centre, gx, gy, normal, axes, radius, length, taper, turn, form):
        size = self.size
        middle = np.round(centre[rows]).astype(int)
        x, y = middle[:, :1] + gx, middle[:, 1:] + gy
        texel = (y % size) * size + x % size
        n, k = np.nonzero(self.owner[texel] == triangle[rows, None])
        texel, row = texel[n, k], rows[n]
        t, s = triangle[row], strand[row]
        du, dv = (x[n, k] - centre[row, 0]) / size, (y[n, k] - centre[row, 1]) / size
        #The foot point lies on the plane of the triangle, straight below the strand.
        offset = self.along[t, 0] * du[:, None] + self.along[t, 1] * dv[:, None]
        offset -= normal[s] * np.sum(offset * normal[s], axis=1, keepdims=True)
        distance = np.linalg.norm(offset, axis=1) / radius[s]
        hit = distance < 1
        texel, s, t, slope = texel[hit], s[hit], t[hit], offset[hit] / radius[s[hit], None]
        tangent, bitangent = axes[0][s], axes[1][s]
        height, sx, sy = relief(np.sum(slope * tangent, axis=1), np.sum(slope * bitangent, axis=1), taper[s], turn[s], form[s])
        slope = tangent * sx[:, None] + bitangent * sy[:, None]
        height = (height * length[s]).astype(np.float32)
        np.maximum.at(self.height, texel, height)
        top = (height >= self.height[texel]) & (height > 0)
        texel, t, slope, height = texel[top], t[top], slope[top], height[top]
        self.texels[texel, 0] = .5 + RELIEF * np.sum(slope * self.axes[t, 0], axis=1)
        self.texels[texel, 1] = .5 + RELIEF * np.sum(slope * self.axes[t, 1], axis=1)
        #The shader keeps a pixel at relative height t where 1-(1-a)^curve >= t.
        self.texels[texel, 3] = 1 - (1 - np.minimum(height, 1)) ** (1 / self.curve)

    def erase(self, triangles):
        """Clear everything drawn on the triangles in the mask."""
        points = self.uv * self.size
        for t in np.flatnonzero(triangles):
            low, high = np.floor(points[t].min(axis=0)).astype(int) - MARGIN - 1, np.ceil(points[t].max(axis=0)).astype(int) + MARGIN + 1
            x, y = np.arange(low[0], high[0]) % self.size, np.arange(low[1], high[1]) % self.size
            texel = (y[:, None] * self.size + x[None]).ravel()
            texel = texel[self.owner[texel] == t]
            self.height[texel] = 0
            self.texels[texel] = (.5, .5, BLUE, 0)


#Width of a hair at the foot against its nominal width, and its taper, in a tile. Neighbours grow
#into each other, so that the surface is covered. Fitted to the height distribution of the jacket
#fur in RE4.
FOOT, TAPER = 1.65, 1.4


def foot_of(shape):
    return FOOT if shape in COUNT else 1.


def tile_stamps(size, width, gap, shape, length, random, seed):
    """Stamps on a jittered hexagonal grid that repeats every size texels. width, gap: in texels.
    Every place keeps its hair when only the other values change."""
    spacing = max(gap * extent_of(shape), 1)
    columns, rows = max(round(size / spacing), 1), max(2 * round(size / (spacing * .866) / 2), 2)
    x, y = (g.ravel() for g in np.meshgrid(np.arange(columns), np.arange(rows)))
    shift = np.random.default_rng(seed).uniform(-.3, .3, (len(x), 2)) * spacing
    result = np.zeros(len(x), dtype=STAMP)
    result['position'][:, 0] = ((x + .5 * (y % 2) + .25) * size / columns + shift[:, 0]) % size
    result['position'][:, 1] = ((y + .5) * size / rows + shift[:, 1]) % size
    result['normal'] = (0, 0, 1)
    result['size'], result['gap'], result['length'], result['random'], result['shape'] = width * foot_of(shape), spacing, length, random, shape
    result['seed'] = np.arange(1, len(x) + 1) + seed * 65537
    return result


class TileMap:
    """RGBA texels (size * size, 4), bottom row first, that repeat without a seam. Stamps lie in a square of the given extent."""

    def __init__(self, size, extent, curve):
        self.size, self.extent, self.curve = size, extent, max(curve, .01)
        self.height = np.zeros(size * size, dtype=np.float32)
        self.texels = np.empty((size * size, 4), dtype=np.float32)
        self.clear()

    def clear(self):
        self.height[:] = 0
        self.texels[:] = (.5, .5, BLUE, 0)

    def draw(self, stamps):
        size = self.size
        position, _, radius, length, taper, _, turn, form = expand(stamps, TAPER)
        if not len(position):
            return
        centre, radius = position[:, :2] * size / self.extent - .5, radius * size / self.extent
        #Wide shapes would make the windows of thin hairs large as well.
        reach = np.minimum(np.ceil(radius).astype(int) + 1, size // 2 - 1)
        for wide in np.unique(reach):
            rows = np.flatnonzero(reach == wide)
            gx, gy = (g.ravel() for g in np.meshgrid(np.arange(-wide, wide + 1), np.arange(-wide, wide + 1)))
            step = max(int(2e6 // len(gx)), 1)
            for start in range(0, len(rows), step):
                part = rows[start:start + step]
                middle = np.round(centre[part]).astype(int)
                x, y = middle[:, :1] + gx, middle[:, 1:] + gy
                dx, dy = ((a - centre[part, k:k + 1]) / radius[part, None] for k, a in enumerate((x, y)))
                n, k = np.nonzero(np.hypot(dx, dy) < 1)
                s, texel = part[n], (y[n, k] % size) * size + x[n, k] % size
                tall, sx, sy = relief(dx[n, k], dy[n, k], taper[s], turn[s], form[s])
                tall = (tall * length[s]).astype(np.float32)
                np.maximum.at(self.height, texel, tall)
                top = (tall >= self.height[texel]) & (tall > 0)
                texel = texel[top]
                self.texels[texel, 0], self.texels[texel, 1] = .5 + RELIEF * sx[top], .5 + RELIEF * sy[top]
        self.texels[:, 3] = 1 - (1 - np.minimum(self.height, 1)) ** (1 / self.curve)


def draw_tile(stamps, size, extent, curve):
    tile = TileMap(size, extent, curve)
    tile.draw(stamps)
    return tile.texels.reshape(size, size, 4)


def uv_metres(position, uv):
    """(metres per UV unit along u, along v) in the middle of the surface. Corners as for StrandMap."""
    edge, step = position[:, 1:] - position[:, :1], uv[:, 1:] - uv[:, :1]
    area = step[:, 0, 0] * step[:, 1, 1] - step[:, 0, 1] * step[:, 1, 0]
    weight = np.linalg.norm(np.cross(edge[:, 0], edge[:, 1]), axis=1)
    good = (np.abs(area) > 1e-14) & (weight > 0)
    if not good.any():
        return 1., 1.
    edge, step, area, weight = edge[good], step[good], area[good, None], weight[good]
    along = ((step[:, 1, 1:] * edge[:, 0] - step[:, 0, 1:] * edge[:, 1]) / area,
        (step[:, 0, :1] * edge[:, 1] - step[:, 1, :1] * edge[:, 0]) / area)
    result = []
    for vectors in along:
        length = np.linalg.norm(vectors, axis=1)
        order = np.argsort(length)
        total = np.cumsum(weight[order])
        result.append(float(length[order][np.searchsorted(total, total[-1] / 2)]))
    return tuple(result)
