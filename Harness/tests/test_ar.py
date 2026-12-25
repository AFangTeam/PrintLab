import json
import os
from pathlib import Path
import struct
import sys
import zipfile

import numpy as np
from PIL import Image
import pytest

from printlab import ar, core, ingest

trimesh = pytest.importorskip('trimesh')


def write_binary_stl(path, triangles):
    triangles = np.asarray(triangles, dtype='<f4')
    dtype = np.dtype([('n', '<f4', 3), ('v', '<f4', (3, 3)), ('a', '<u2')])
    records = np.zeros(len(triangles), dtype=dtype)
    records['v'] = triangles
    path.write_bytes(b'\0' * 80 + struct.pack('<I', len(triangles)) + records.tobytes())


def test_binary_stl_loader_reads_unique_vertices(tmp_path):
    path = tmp_path / 'two-triangles.stl'
    write_binary_stl(path, [[[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 0, 0], [1, 0, 0], [0, 0, 1]]])
    vertices, faces = ar._load_stl(path)
    assert vertices.shape == (4, 3)
    assert faces.shape == (2, 3)
    assert len({tuple(row) for row in vertices.tolist()}) == 4


def test_binary_stl_loader_rejects_ascii_and_truncated_files(tmp_path):
    ascii_stl = tmp_path / 'ascii.stl'
    ascii_stl.write_text('solid x\nendsolid x\n', encoding='utf-8')
    with pytest.raises(core.WorkflowError, match='binary STL'):
        ar._load_stl(ascii_stl)
    truncated = tmp_path / 'truncated.stl'
    truncated.write_bytes(b'\0' * 80 + struct.pack('<I', 2) + b'\0' * 10)
    with pytest.raises(core.WorkflowError, match='binary STL'):
        ar._load_stl(truncated)
    empty = tmp_path / 'empty.stl'
    empty.write_bytes(b'\0' * 80 + struct.pack('<I', 0))
    with pytest.raises(core.WorkflowError, match='binary STL'):
        ar._load_stl(empty)
    non_finite = tmp_path / 'non-finite.stl'
    write_binary_stl(non_finite, [[[0, 0, 0], [np.nan, 1, 0], [0, 0, 1]]])
    with pytest.raises(core.WorkflowError, match='non-finite'):
        ar._load_stl(non_finite)
    padded = tmp_path / 'padded.stl'
    write_binary_stl(padded, [[[0, 0, 0], [1, 0, 0], [0, 1, 0]]])
    padded.write_bytes(padded.read_bytes() + b'padding')
    vertices, faces = ar._load_stl(padded)
    assert vertices.shape == (3, 3)
    assert faces.shape == (1, 3)


def test_prepare_mesh_centres_xy_sets_base_and_orientates_normals():
    box = trimesh.creation.box(extents=[20, 10, 6])
    vertices, faces, normals, dimensions = ar._prepare_mesh(box.vertices, box.faces[:, ::-1])
    assert dimensions.tolist() == pytest.approx([20.0, 10.0, 6.0])
    assert vertices.min(axis=0).tolist() == pytest.approx([-10.0, -5.0, 0.0])
    assert vertices.max(axis=0).tolist() == pytest.approx([10.0, 5.0, 6.0])
    assert np.allclose(np.linalg.norm(normals, axis=1), 1.0)
    assert normals.shape == (3 * len(faces), 3)
    per_face = normals.reshape(-1, 3, 3)
    assert np.allclose(per_face[:, 0], per_face[:, 1])
    assert np.allclose(per_face[:, 0], per_face[:, 2])
    triangles = vertices[faces]
    signed_volume = np.einsum('ij,ij->i', triangles[:, 0], np.cross(triangles[:, 1], triangles[:, 2])).sum() / 6
    assert signed_volume == pytest.approx(20 * 10 * 6)
    outward = np.einsum('ij,ij->i', per_face[:, 0], triangles.mean(axis=1) - vertices.mean(axis=0))
    assert outward.min() > 0


def test_write_usda_declares_millimetre_z_up_mesh(tmp_path):
    vertices = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0], [0, 0, 10]], dtype=float)
    faces = np.array([[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]], dtype=np.int64)
    normals = np.repeat(np.array([[0, 0, 1], [0, 1, 0], [1, 0, 0], [0, 0, -1]], dtype=float), 3, axis=0)
    target = tmp_path / 'model.usda'
    ar._write_usda(target, 'model', vertices, faces, normals, 'P001/v001/model.stl')
    text = target.read_text(encoding='utf-8')
    assert 'defaultPrim = "model"' in text
    assert 'metersPerUnit = 0.001' in text
    assert 'upAxis = "Z"' in text
    assert 'P001/v001/model.stl' in text
    assert 'int[] faceVertexCounts = [' in text
    assert '3, 3, 3, 3' in text
    assert 'rel material:binding = </model/Materials/Mat>' in text
    assert 'interpolation = "faceVarying"' in text
    assert 'subdivisionScheme = "none"' in text
    assert 'float3[] extent = [(0, 0, 0), (10, 10, 10)]' in text
