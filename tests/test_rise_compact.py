"""Synthetic MH Rise compact shape key exports. Run with Python and NumPy."""
import random
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules.mesh import mhrsb_blendshape as rise


class Part:
	pass


def fixture(scale):
	mapping, lods = {}, []
	for offset in (0, 96):
		parts = []
		for i in range(3):
			p = Part()
			mapping[p] = NS(vertexStartIndex=offset+i*32)
			p.vertexPosList = [(0,0,0)]*32
			p.normalList = [(0,0,1)]*32
			p.blendShapeList = []
			for name in ("empty", "left", "both", "normal", "right", "last"):
				d = np.zeros((32,3), dtype=np.float32)
				if (name == "left" and i == 0) or (name == "right" and i == 2) or name == "both":
					d[i,0] = scale
				n = [(1,0,0)]*32 if name == "normal" and i == 1 else None
				p.blendShapeList.append(NS(blendShapeName=name, deltas=d, normals=n))
			parts.append(p)
		lods.append(NS(visconGroupList=[NS(subMeshList=parts)]))
	return NS(mainMeshLODList=lods), mapping


class TestCompact(unittest.TestCase):
	def test_layout(self):
		from modules.mesh.re_mesh_parse import _parseMHRSBBlendShapes
		for scale in (0.001, 2.0):
			for mode in (1, -1):
				mesh, mapping = fixture(scale)
				mesh.mainMeshLODList = mesh.mainMeshLODList[:1]
				rise.wilds.set_export_mode(mesh, mode)
				default = rise.build_mhrsb_blend_shape_plan(mesh, mapping)
				mesh.riseCompact = True
				small = rise.build_mhrsb_blend_shape_plan(mesh, mapping)
				body = small["header"].blendShapeList[0]
				old = default["header"].blendShapeList[0]
				names = default["shapeRemapNames"]
				physical = small["shapeRemapNames"]
				self.assertLess(len(small["payload"]), len(default["payload"]))
				self.assertEqual(names, physical[:len(names)])
				self.assertEqual(physical[len(names):], ["both"])
				self.assertEqual(old.typing, body.typing)
				self.assertEqual(len(body.blendSSList), len(physical))
				step = 4 + body.typing*4 + (mode == -1)*4
				pos = index = previous_end = 0
				for t in body.blendTargetList:
					self.assertEqual(t.blendSSIndex, 0)
					self.assertEqual(t.deltaOffset, old.blendTargetList[0].deltaOffset)
					a = t.subMeshVertexStartIndex
					self.assertGreaterEqual(a, previous_end)
					self.assertEqual(a % 32, 0)
					previous_end = a + t.vertCount
					for _ in range(t.blendShapeNum):
						key = physical[index]
						if key == "normal" and mode == -1:
							self.assertTrue(a <= 32 and previous_end >= 64)
						start = (names.index(key)*96+a)*step
						size = step*t.vertCount
						self.assertEqual(small["payload"][pos:pos+size], default["payload"][start:start+size])
						pos += size
						index += 1
				self.assertEqual(len(small["payload"]), pos)
				file = NS(blendShapeHeader=small["header"], rawNameList=physical,
				          blendShapeNameRemapList=list(range(index)),
				          fileHeader=NS(normalRecalcOffset=int(mode != -1)))
				read = []
				_parseMHRSBBlendShapes(file, 0, NS(meshGroupList=[]), small["payload"],
				                       lambda _, key, a, rows: read.append(key))
				self.assertEqual(read, physical)

	def test_multi_lod_fallback(self):
		mesh, mapping = fixture(1.0)
		default = rise.build_mhrsb_blend_shape_plan(mesh, mapping)
		mesh.riseCompact = True
		small = rise.build_mhrsb_blend_shape_plan(mesh, mapping)
		self.assertEqual(default["payload"], small["payload"])
		self.assertEqual(default["shapeRemapNames"], small["shapeRemapNames"])

	def test_overlap_falls_back_to_regular_layout(self):
		mesh, mapping = fixture(0.02)
		mesh.mainMeshLODList = mesh.mainMeshLODList[:1]
		parts = mesh.mainMeshLODList[0].visconGroupList[0].subMeshList
		mapping[parts[1]].vertexStartIndex = 16
		rise.wilds.set_export_mode(mesh, -1)
		default = rise.build_mhrsb_blend_shape_plan(mesh, mapping)
		mesh.riseCompact = True
		plan = rise.build_mhrsb_blend_shape_plan(mesh, mapping)
		self.assertEqual(plan["header"].blendShapeList[0].targetCount, 1)
		self.assertEqual(plan["shapeRemapNames"], default["shapeRemapNames"])
		self.assertEqual(plan["payload"], default["payload"])

	def test_import_explicit_channel_indices(self):
		from modules.mesh.re_mesh_parse import _parseMHRSBBlendShapes
		targets = [
			NS(vertCount=1, blendShapeNum=1, subMeshVertexStartIndex=i, blendSSIndex=1-i)
			for i in range(2)
		]
		body = NS(typing=1, targetCount=2, blendTargetList=targets)
		file = NS(
			blendShapeHeader=NS(blendShapeList=[body]), rawNameList=["a", "b"],
			blendShapeNameRemapList=[0, 1], fileHeader=NS(normalRecalcOffset=1),
		)
		def read_names():
			names = []
			_parseMHRSBBlendShapes(
				file, 0, NS(meshGroupList=[]), bytes(16),
				lambda _, key, a, rows: names.append(key),
			)
			return names
		self.assertEqual(read_names(), ["b", "a"])
		targets[0].blendSSIndex = 0
		targets[1].subMeshVertexStartIndex = 0
		self.assertEqual(read_names(), ["a", "a"])
		targets[1].subMeshVertexStartIndex = 1
		file.blendShapeHeader.blendShapeList.append(body)
		self.assertEqual(read_names(), ["a", "a"])

	def test_disjoint(self):
		parts = [(0, 50, {0,1}), (50, 70, {2,3,4}), (70, 120, {0,5,6})]
		groups = rise._disjoint_groups(parts, 7, 12, True)
		self.assertEqual(groups, [(0,50,[0,1]), (50,70,[2,3,4]), (70,120,[5,6,0])])
		self.assertEqual(len(rise._disjoint_groups(parts, 7, 12, False)), 1)
		self.assertEqual(len(rise._disjoint_groups([(0,1,{0}),(1,2,{1})], 2, 4, True)), 1)

	def test_alias_limits(self):
		parts = [(0, 50, {0,1}), (50, 100, {0,2,3})]
		self.assertEqual(len(rise._disjoint_groups(parts, 4, 12, True)), 2)
		self.assertEqual(len(rise._disjoint_groups(parts, 4, 12, True, 4)), 1)
		self.assertEqual(len(rise._disjoint_groups(parts, 4, 12, True, 5, [5000]*4)), 1)

	def test_random_coverage(self):
		rng = random.Random(2002)
		for _ in range(400):
			count = rng.randrange(1, 50)
			active = []
			for a in range(0, rng.randrange(2, 25)*32, 32):
				hits = {rng.randrange(count) for _ in range(rng.randrange(1, 6))}
				active.append((a, a + 32, hits))
			groups = rise._disjoint_groups(active, count, 12, True)
			self.assertLessEqual(len(groups), 3)
			flat = [i for _, _, slots in groups for i in slots]
			self.assertEqual(flat[:count], list(range(count)))
			self.assertLessEqual(sum(48 + 12*(b-a)*len(s) for a,b,s in groups),
			                     48 + 12*active[-1][1]*count)
			for x, y, hits in active:
				owners = [slots for a,b,slots in groups if a <= x and y <= b]
				self.assertEqual(len(owners), 1)
				self.assertTrue(hits <= set(owners[0]))


if __name__ == "__main__":
	unittest.main()
