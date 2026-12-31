"""Texture conversion keeps the stored pixel values and averages color mips in linear light.

Run with Blender --background --factory-startup --python-exit-code 1 --python
tests/test_image_to_dds_blender.py. Windows only.
"""
import ctypes
import importlib
import os
from pathlib import Path
import sys
import tempfile

import addon_utils
import bpy
import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO.parent))
addon_utils.enable(REPO.name, default_set=True)
#texconv needs COM, which Blender does not start in background mode.
ctypes.windll.ole32.CoInitializeEx(None, 0)
utils = importlib.import_module(REPO.name + '.modules.tex.re_tex_utils')

values = np.array((.1, .25, .5, 1), dtype=np.float32)
for extension, file_format in (('png', 'PNG'), ('tga', 'TARGA_RAW'), ('tif', 'TIFF')):
    for target in ('BC7_UNORM', 'BC7_UNORM_SRGB'):
        with tempfile.TemporaryDirectory() as folder:
            image = bpy.data.images.new('source', 32, 32, alpha=True)
            image.pixels.foreach_set(np.tile(values, 32 * 32))
            image.filepath_raw, image.file_format = os.path.join(folder, 'a.' + extension), file_format
            image.save()
            utils.ImageListToDDS([(image.filepath_raw, target)], folder, True)
            result = bpy.data.images.load(os.path.join(folder, 'a.dds'))
            result.colorspace_settings.name = 'Non-Color'
            got = np.array(result.pixels[:4])
            bpy.data.images.remove(result)
        assert np.allclose(got, values, atol=.01), (extension, target, got)
        print(f'PASS {extension} to {target} keeps the values')

#A black and white checkerboard averages to 188 in linear light and to 128 as stored.
board = np.ones((32, 32, 4), dtype=np.float32)
board[::2, ::2, :3] = board[1::2, 1::2, :3] = 0
for extension, file_format in (('png', 'PNG'), ('tga', 'TARGA_RAW'), ('tif', 'TIFF')):
    for target, wanted in (('R8G8B8A8_UNORM', 128), ('R8G8B8A8_UNORM_SRGB', 188)):
        with tempfile.TemporaryDirectory() as folder:
            image = bpy.data.images.new('board', 32, 32, alpha=True)
            image.pixels.foreach_set(board.ravel())
            image.filepath_raw, image.file_format = os.path.join(folder, 'a.' + extension), file_format
            image.save()
            utils.ImageListToDDS([(image.filepath_raw, target)], folder, True)
            data = Path(folder, 'a.dds').read_bytes()
        start = (148 if data[84:88] == b'DX10' else 128) + 32 * 32 * 4
        got = data[start:start + 4]
        assert abs(got[0] - wanted) <= 1 and got[3] == 255, (extension, target, list(got))
        print(f'PASS {extension} to {target} averages mips to {wanted}')

for name in ('a_ALBD.png', 'a_alba.tga', 'x_albm_1.png', 'a_EMI.png', 'a_BAM.png', 'a_IM.tga', 'a_IAM.png', 'a_ALPG.png', 'a_wind.png'):
    assert utils.getDefaultDDSFormat(name) == 'BC7_UNORM_SRGB', name
for name in ('a_NRRO.png', 'a_IMLM4.png', 'a_image.png', 'a_MSK4.png', 'a_ALP.png', 'im.png', 'a_emi_mask.png', 'a_im_nrm.png'):
    assert utils.getDefaultDDSFormat(name) == 'BC7_UNORM', name
print('PASS default formats by name')
print('ALL PASSED')
