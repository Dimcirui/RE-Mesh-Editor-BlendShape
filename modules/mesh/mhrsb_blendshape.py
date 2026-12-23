"""Monster Hunter Rise: Sunbreak blend-shape export for the unified RE Mesh exporter.

Layout of the 66 vanilla meshes with blendshapes (hairs, pl_face000, three
props; survey 2026-10-12):
- the pre-SF6 target record: LOD-local vertex start, vertex count, name
  index, channel count and a fourth u32 of unknown meaning (LOD0 mostly 255,
  higher LODs 0x7FFF);
- one body per LOD and one target per body, holding every channel (empty
  ones too, vanilla m_hair020) over one
  contiguous range of whole submeshes. Body 0: blendS (-1, 0, 0), blendSS all
  -1; higher bodies repeat the LOD0 channels in order with blendS (0, 0, 0),
  blendSS 0..n-1 and their own "_LOD<n>" names. Some meshes stop after LOD0;
- body typing selects the row: 0 = 4-byte packed 11/10/11 scaled by the
  symmetric target AABB (Wilds' code, zero 0x7FEFFBFF), 1 = 8-byte float16
  (x, y, z, 0). This exporter writes 0 unless its step would exceed
  PACKED_STEP_LIMIT;
- with normal recalculation the canonical tables sit at normalRecalcOffset in
  RE4's layout (LOD0 only); with normalRecalcOffset 0 each row is followed by
  the shape's int8 normal, as in Wilds' keep-normals layout;
- the payload follows the vertex elements, its start in the vertexElementSize
  / unkn1 shorts, bodies back to back, each shape-major.

The compact layout (riseCompact, LOD0 only) splits body 0 into up to three
targets over disjoint ranges of whole submeshes. A key used by separate ranges
repeats its name in an extra channel after the original ones.
"""

import numpy as np

from . import file_re_mesh as mesh_format
from . import mhwilds_blendshape as wilds


# The header qword differs per vanilla file (a stale pointer); this is
# pl_face000's.
BLEND_HEADER_HASH = 1385854529520
# Fourth target u32 as vanilla writes it most often.
LOD0_TARGET_TAG = 255
LOD_TARGET_TAG = 32767
# Largest packed-row step (metres) before the bodies switch to float16 rows.
PACKED_STEP_LIMIT = 0.0005


def _lod_submeshes(lod, parsed_to_mesh_info):
	"""(parsed, mesh_info, vertex_count) of every exported submesh, by start."""
	submeshes = [
		submesh
		for group in wilds._viscon_submeshes(lod, parsed_to_mesh_info)
		for submesh in group
	]
	return sorted(submeshes, key=lambda submesh: int(submesh[1].vertexStartIndex))


def _lod_channels(submeshes, names, keep_normals):
	"""Deltas (and normal words) of each channel over the LOD's vertex range."""
	lo = int(submeshes[0][1].vertexStartIndex)
	hi = max(int(info.vertexStartIndex) + count for _parsed, info, count in submeshes)
	base = None
	if keep_normals:
		base = np.zeros((hi - lo, 3), dtype=np.float32)
		for parsed_submesh, info, count in submeshes:
			start = int(info.vertexStartIndex) - lo
			base[start:start + count] = wilds._base_normals(parsed_submesh, count)
	channels = []
	for name in names:
		deltas = np.zeros((hi - lo, 3), dtype=np.float32)
		normals = None if base is None else base.copy()
		for parsed_submesh, info, count in submeshes:
			start = int(info.vertexStartIndex) - lo
			deltas[start:start + count] = wilds._normalized_deltas(
				parsed_submesh, name, count
			)
			if normals is not None:
				normals[start:start + count] = wilds._shape_normals(
					parsed_submesh, name, base[start:start + count]
				)
		mask = np.any(np.abs(deltas) > wilds.EDIT_DELTA_THRESHOLD, axis=1)
		channels.append((name, deltas, normals, mask))
	return lo, channels


def _build_body(lod, parsed_to_mesh_info, keep_normals, channel_order=None):
	"""One body: (body, rows, names) or None when the LOD has no usable keys.

	rows holds each channel's (deltas, normals or None) over the target range.
	LOD0 passes no order; higher LODs repeat LOD0's channels.
	"""
	submeshes = _lod_submeshes(lod, parsed_to_mesh_info)
	if not submeshes:
		return None
	names = wilds._shape_names(submeshes) if channel_order is None else list(channel_order)
	lo, channels = _lod_channels(submeshes, names, keep_normals)
	if not any(channel[3].any() for channel in channels):
		return None
	moving = np.zeros(len(channels[0][1]), dtype=bool)
	for channel in channels:
		moving |= channel[3]
	# The target covers whole submeshes, from the first to the last one that
	# moves (vanilla: the face submesh, or a hair's whole LOD).
	touched = [
		(int(info.vertexStartIndex) - lo, int(info.vertexStartIndex) - lo + count)
		for _parsed, info, count in submeshes
		if moving[int(info.vertexStartIndex) - lo:int(info.vertexStartIndex) - lo + count].any()
	]
	start = min(first for first, _end in touched)
	end = max(last for _first, last in touched)

	target = mesh_format.BlendTarget()
	# lo is the LOD's first vertex, so the start is already LOD-local.
	target.subMeshVertexStartIndex = start
	target.vertCount = end - start
	target.blendSSIndex = 0
	target.blendShapeNum = len(channels)

	body = mesh_format.BlendShapeData()
	body.targetCount = 1
	body.typing = 0
	body.unknFlag = 0
	body.padding1 = 0
	body.padding2 = 0
	body.blendTargetList = [target]
	aabb = wilds._symmetric_aabb([deltas[start:end] for _name, deltas, _normals, _mask in channels])
	body.aabbList = [aabb]

	rows = [
		(deltas[start:end], None if normals is None else normals[start:end])
		for _name, deltas, normals, _mask in channels
	]
	return body, rows, [channel[0] for channel in channels]


def _disjoint_groups(active, count, stride, allow_alias, name_limit=32767, alias_cost=None):
	"""Split whole submeshes, keeping physical slots 0..count-1 in order.

	Consider at most three targets. Only the last can repeat an earlier key.
	Append those same-name channels after the original slots so their
	indices stay stable for existing presets.
	"""
	if not active:
		return []
	begin, end = active[0][0], active[-1][1]
	best = [(begin, end, list(range(count)))]
	best_cost = (end - begin) * count * stride + 48
	# Each target costs 16 bytes for the record and 32 for its AABB.
	# For each possible tail, the channels in the prefix must all precede
	# tail-only keys. Split the prefix once more only at a clean boundary.
	# Count the submeshes still using each key in the tail. Prefix
	# maxima and a backwards range minimum avoid rescanning submeshes.
	remaining = [0] * count
	for _, _, hits in active:
		for key in hits:
			remaining[key] += 1
	prefix = set()
	prefix_end = [0]
	minimum = [min(hits) for _, _, hits in active]
	for k in range(1, len(active)):
		for key in active[k - 1][2]:
			prefix.add(key)
			remaining[key] -= 1
		cut = max(prefix) + 1
		prefix_end.append(cut)
		if cut >= count or any(remaining[i] and i not in prefix for i in range(cut)):
			continue
		repeat = sorted(i for i in prefix if remaining[i])
		if (repeat and not allow_alias) or count + len(repeat) > name_limit:
			continue
		extra = sum(alias_cost[i] for i in repeat) if alias_cost else 0
		tail_first = next((i for i in range(cut, count) if remaining[i]), count - 1)
		last = active[k][0]
		stop = active[k - 1][1]
		right = count
		for j in range(k - 1, -1, -1):
			right = min(right, minimum[j])
			left = prefix_end[j]
			if left > right:
				continue
			start = active[j][0]
			left_width = active[j - 1][1] - begin if j else 0
			middle_width = stop - start
			# Assign intervening empty keys to the narrower adjacent target.
			mid = right if j and left_width < middle_width else left
			border = tail_first if middle_width < end - last else cut
			row_count = (
				left_width * mid + middle_width * (border - mid)
				+ (end - last) * (count - border + len(repeat))
			)
			cost = extra + (3 if j else 2) * 48 + row_count * stride
			if cost < best_cost:
				best_cost = cost
				best = []
				if j:
					best.append((begin, active[j - 1][1], list(range(mid))))
				best.append((start, stop, list(range(mid, border))))
				best.append((last, end, list(range(border, count)) + repeat))
	return best


def _compact_body(lod, mapping, keep, name_limit=32767):
	"""LOD0 body split into disjoint targets, as (body, row iterator, names).

	None when no key moves the mesh; the regular body when submeshes share
	vertices.
	"""
	parts = _lod_submeshes(lod, mapping)
	if not parts:
		return None
	names = wilds._shape_names(parts)
	origin = int(parts[0][1].vertexStartIndex)
	end = 0
	indices = {name: i for i, name in enumerate(names)}
	active = []
	peak = np.zeros(3, dtype=np.float32)
	# Only inspect keys that exist on each submesh. Generate the payload
	# one channel at a time to bound peak memory on large meshes.
	for part, info, count in parts:
		start = int(info.vertexStartIndex) - origin
		if start < end:
			# Shared vertex ranges cannot be assigned to disjoint targets.
			return _build_body(lod, mapping, keep)
		end = start + count
		if keep:
			base = wilds._base_normals(part, count)
			ref = wilds._pack_normal_rows(base)
		hits = set()
		for name in wilds._shape_names([(part, info, count)]):
			if name not in indices:
				continue
			delta = wilds._normalized_deltas(part, name, count)
			maximum = np.max(np.abs(delta), axis=0)
			peak = np.maximum(peak, maximum)
			if not maximum.any():
				if not keep:
					continue
				normal = wilds._shape_normals(part, name, base)
				if np.array_equal(wilds._pack_normal_rows(normal), ref):
					continue
			hits.add(indices[name])
		if hits:
			active.append((start, end, hits))
	if not np.any(peak > wilds.EDIT_DELTA_THRESHOLD):
		return None
	box = wilds._symmetric_aabb([peak])
	stride = (8 if _packed_step(box) > PACKED_STEP_LIMIT else 4) + (4 if keep else 0)
	# Budget the name pointer, remap, blendSS, UTF-8 string and padding.
	costs = [32 + len(name.encode("utf8")) for name in names]
	groups = _disjoint_groups(active, len(names), stride, True, name_limit, costs)
	body = mesh_format.BlendShapeData()
	body.targetCount = len(groups)
	# Shared scale keeps packed zeros and quantization identical across targets.
	body.aabbList = [box] * len(groups)
	for start, end, slots in groups:
		target = mesh_format.BlendTarget()
		target.subMeshVertexStartIndex = start
		target.vertCount = end - start
		# Rise needs 0 on every target: with a cumulative index the
		# later targets do not deform.
		target.blendSSIndex = 0
		target.blendShapeNum = len(slots)
		body.blendTargetList.append(target)

	def rows():
		for start, end, slots in groups:
			covered = [
				item for item in parts
				if start <= int(item[1].vertexStartIndex) - origin < end
			]
			for index in slots:
				name = names[index]
				_, channels = _lod_channels(covered, [name], keep)
				_, delta, normal, _ = channels[0]
				yield delta, normal
	return body, rows(), [names[i] for _, _, slots in groups for i in slots]


def _packed_step(aabb):
	"""Largest quantization step of the 11/10/11 rows under this AABB."""
	return max(
		abs(float(aabb.max.x)) / 1023.0,
		abs(float(aabb.max.y)) / 511.0,
		abs(float(aabb.max.z)) / 1023.0,
	)


def _pack_body(body, rows):
	"""Payload of one body: shape-major rows, each optionally + normal word."""
	payload = bytearray()
	for deltas, normals in rows:
		if body.typing == 1:
			words = np.zeros((len(deltas), 4), dtype="<f2")
			words[:, :3] = deltas
			words = words.reshape(-1).view("<u4").reshape((len(deltas), 2))
		else:
			words = np.frombuffer(
				wilds._pack_delta_rows(deltas, body.aabbList[0]), dtype="<u4"
			).reshape((-1, 1))
		if normals is not None:
			words = np.column_stack((words, wilds._pack_normal_rows(normals)))
		payload.extend(np.ascontiguousarray(words, dtype="<u4").tobytes())
	return bytes(payload)


def _lod_name(name, lod_index):
	"""Vanilla LOD names: blendShape1.front -> blendShape1_LOD1.front_LOD1."""
	prefix, dot, rest = name.partition(".")
	if dot:
		return f"{prefix}_LOD{lod_index}.{rest}_LOD{lod_index}"
	return f"{name}_LOD{lod_index}"


def build_mhrsb_blend_shape_plan(parsed_mesh, parsed_to_mesh_info):
	"""Build the blend bodies, their name list and the payload."""
	lods = wilds._list_or_empty(getattr(parsed_mesh, "mainMeshLODList", None))
	if not lods:
		return None
	keep_normals = wilds._keeps_normals(parsed_mesh=parsed_mesh)
	# Empty channels are kept (vanilla m_hair020 ships two): dropping one
	# would shift the index of every later channel.
	if getattr(parsed_mesh, "riseCompact", False) and len(lods) == 1:
		# The signed 16-bit name count includes materials and bones.
		skeleton = getattr(parsed_mesh, "skeleton", None)
		reserved = len(getattr(parsed_mesh, "materialNameList", ()))
		reserved += len(getattr(skeleton, "boneList", ()))
		built = _compact_body(lods[0], parsed_to_mesh_info, keep_normals, 32767 - reserved)
	else:
		built = _build_body(lods[0], parsed_to_mesh_info, keep_normals)
	if built is None:
		return None
	bodies = [built]
	base_names = built[2]
	for lod_index, lod in enumerate(lods[1:], start=1):
		lod_names = set(wilds._shape_names(_lod_submeshes(lod, parsed_to_mesh_info)))
		if not lod_names:
			break
		if not lod_names <= set(base_names):
			print(
				f"MH Rise shape keys exported for LOD0-LOD{lod_index - 1} only; "
				f"LOD{lod_index} has shape keys LOD0 does not have: "
				+ ", ".join(sorted(lod_names - set(base_names)))
			)
			break
		built = _build_body(
			lod, parsed_to_mesh_info, keep_normals, channel_order=base_names
		)
		if built is None:
			break
		bodies.append(built)

	header = mesh_format.BlendShapeHeader()
	header.zero = 0
	header.hash = BLEND_HEADER_HASH
	header.blendShapeList = []
	remap_names = list(base_names)
	# float16 rows when the packed rows would lose more than PACKED_STEP_LIMIT
	# (vanilla uses them for long hair and the ice prop, deltas up to 1.9 m).
	typing = int(any(
		_packed_step(body.aabbList[0]) > PACKED_STEP_LIMIT
		for body, _rows, _names in bodies
	))
	payload = bytearray()
	for body_index, (body, rows, names) in enumerate(bodies):
		body.typing = typing
		target = body.blendTargetList[0]
		if body_index == 0:
			body.blendS = [-1] * body.targetCount + [0] * (3 - body.targetCount)
			body.blendSSList = [-1] * len(names)
			target.deltaOffset = LOD0_TARGET_TAG
		else:
			# Higher LODs follow the LOD0 channel with the same index.
			body.blendS = [0, 0, 0]
			body.blendSSList = list(range(len(names)))
			target.deltaOffset = LOD_TARGET_TAG
			remap_names.extend(_lod_name(name, body_index) for name in names)
		for extra in body.blendTargetList[1:]:
			extra.deltaOffset = target.deltaOffset
		payload.extend(_pack_body(body, rows))
		header.blendShapeList.append(body)
	header.count = len(header.blendShapeList)
	payload.extend(b"\x00" * mesh_format.getPaddingAmount(len(payload), 16))
	return {
		"header": header,
		"shapeRemapNames": remap_names,
		"payload": bytes(payload),
		"keepNormals": keep_normals,
		"lodBodies": len(bodies),
	}



def reserve_mhrsb_normal_recalc(re_mesh, current_offset, plan):
	"""Reserve RE4-layout tables unless the payload keeps normals."""
	if plan["keepNormals"]:
		re_mesh.fileHeader.normalRecalcOffset = 0
		return wilds._align16(current_offset)
	from .re4_blendshape import reserve_re4_normal_recalc
	return reserve_re4_normal_recalc(re_mesh, current_offset)


def finalize_mhrsb_export(re_mesh, plan):
	"""Write the payload start and, with recalculation, the canonical tables."""
	if plan["keepNormals"]:
		mesh_header = re_mesh.meshBufferHeader
		payload_start = int(re_mesh._re4BlendPayloadStart)
		mesh_header.vertexElementSize = wilds._signed_short(payload_start & 0xFFFF)
		mesh_header.unkn1 = wilds._signed_short((payload_start >> 16) & 0xFFFF)
		return
	from .re4_blendshape import finalize_re4_export
	finalize_re4_export(re_mesh)
