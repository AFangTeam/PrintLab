import json
import os
from pathlib import Path
import struct
import sys
import zipfile

import numpy as np
from PIL import Image
import pytest

from printlab import ar, cli, core, ingest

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


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    core.new_project('AR export fixture')

    def render(out, preview):
        preview.mkdir(parents=True, exist_ok=True)
        for name in ('cover.png', 'front.png', 'right.png', 'top.png'):
            Image.new('RGB', (8, 8), 'gray').save(preview / name)

    monkeypatch.setattr(ingest, '_render', render)
    source = tmp_path / 'box.stl'
    trimesh.creation.box(extents=[20, 10, 6]).export(source)
    ingest.ingest('P001', 'v001', source)
    return core.project_path('P001')


@pytest.fixture
def fake_pack(monkeypatch):
    calls = []

    def pack(usda, output):
        calls.append((Path(usda), Path(output)))
        with zipfile.ZipFile(output, 'w', zipfile.ZIP_STORED) as archive:
            archive.write(usda, usda.name)

    monkeypatch.setattr(ar, '_pack', pack)
    return calls


def test_export_writes_derived_preview_usdz_without_changing_records(project, fake_pack):
    manifest_before = (project / 'Exports/v001/build.json').read_bytes()
    metadata_before = (project / 'project.json').read_bytes()
    hashes_before = core.revision_files(project, 'v001')
    result = ar.export('P001')
    assert result['project_id'] == 'P001'
    assert result['revision'] == 'v001'
    assert result['path'] == 'Preview/v001/model.usdz'
    assert result['url'] == '/api/files/P001/Preview/v001/model.usdz'
    assert result['vertices'] == 8 and result['triangles'] == 12
    assert result['dimensions_mm'] == [20.0, 10.0, 6.0]
    assert result['usdchecker'] == 'ok' and result['size_bytes'] > 0
    output = project / result['path']
    assert output.stat().st_size == result['size_bytes']
    assert fake_pack[0][0].name == 'model.usda'
    assert fake_pack[0][0].parent != output.parent
    with zipfile.ZipFile(output) as archive:
        assert archive.namelist() == ['model.usda']
        usda = archive.read('model.usda').decode('utf-8')
    assert 'metersPerUnit = 0.001' in usda and 'upAxis = "Z"' in usda
    assert 'point3f[] points' in usda and 'int[] faceVertexIndices' in usda
    assert core.revision_files(project, 'v001') == hashes_before
    assert (project / 'Exports/v001/build.json').read_bytes() == manifest_before
    assert (project / 'project.json').read_bytes() == metadata_before


def test_existing_usdz_requires_force_and_replaces_only_that_file(project, fake_pack):
    first = ar.export('P001')
    output = project / first['path']
    cover_before = (project / 'Preview/v001/cover.png').read_bytes()
    output.write_bytes(b'stale')
    with pytest.raises(core.WorkflowError, match='already exists'):
        ar.export('P001')
    assert output.read_bytes() == b'stale'
    second = ar.export('P001', force=True)
    assert second['path'] == first['path']
    assert zipfile.is_zipfile(output)
    assert (project / 'Preview/v001/cover.png').read_bytes() == cover_before
    assert len(fake_pack) == 2


def test_export_requires_verified_revision(project, fake_pack):
    with pytest.raises(core.WorkflowError, match='verified build'):
        ar.export('P001', 'v999')
    manifest_path = project / 'Exports/v001/build.json'
    manifest = core.read_json(manifest_path)
    manifest['verified'] = False
    core.write_json(manifest_path, manifest)
    with pytest.raises(core.WorkflowError, match='verified build'):
        ar.export('P001')
    assert not (project / 'Preview/v001/model.usdz').exists()


def test_conversion_failure_leaves_no_partial_output(project, monkeypatch):
    def fail(usda, output):
        Path(output).write_bytes(b'partial')
        raise core.WorkflowError('synthetic usdzip failure')

    monkeypatch.setattr(ar, '_pack', fail)
    with pytest.raises(core.WorkflowError, match='synthetic usdzip failure'):
        ar.export('P001')
    assert not (project / 'Preview/v001/model.usdz').exists()
    assert not list(project.glob('.ar-*'))


def test_failed_force_reexport_preserves_previous_usdz(project, fake_pack, monkeypatch):
    first = ar.export('P001')
    output = project / first['path']
    original = output.read_bytes()

    def fail(usda, staged):
        Path(staged).write_bytes(b'partial')
        raise core.WorkflowError('synthetic usdzip failure')

    monkeypatch.setattr(ar, '_pack', fail)
    with pytest.raises(core.WorkflowError, match='synthetic usdzip failure'):
        ar.export('P001', force=True)
    assert output.read_bytes() == original
    assert not list(project.glob('.ar-*'))


@pytest.mark.parametrize('force', [False, True])
def test_existing_non_file_usdz_path_is_refused(project, force):
    output = project / 'Preview/v001/model.usdz'
    output.mkdir(parents=True)
    with pytest.raises(core.WorkflowError, match='not a regular file'):
        ar.export('P001', force=force)
    assert output.is_dir()


@pytest.mark.parametrize('revision', ['v1', '../../x', 'v001/../..'])
def test_invalid_revision_is_rejected(project, revision):
    with pytest.raises(core.WorkflowError, match='Choose a vNNN model revision first'):
        ar.export('P001', revision)


def test_export_requires_current_revision(project):
    metadata_path = project / 'project.json'
    metadata = core.read_json(metadata_path)
    metadata.pop('current_revision', None)
    core.write_json(metadata_path, metadata)
    with pytest.raises(core.WorkflowError, match='no current revision'):
        ar.export('P001')


def test_tool_check_requires_macos_and_xcode_tools(monkeypatch, tmp_path):
    monkeypatch.setattr(ar.sys, 'platform', 'win32')
    with pytest.raises(core.WorkflowError, match='macOS'):
        ar._require_tools()
    monkeypatch.setattr(ar.sys, 'platform', 'darwin')
    monkeypatch.setattr(ar, 'USDZIP', str(tmp_path / 'usdzip'))
    monkeypatch.setattr(ar, 'USDCHECKER', str(tmp_path / 'usdchecker'))
    with pytest.raises(core.WorkflowError, match='usdzip'):
        ar._require_tools()


def test_tool_check_reports_missing_usdchecker(monkeypatch, tmp_path):
    monkeypatch.setattr(ar.sys, 'platform', 'darwin')
    usdzip = tmp_path / 'usdzip'
    usdzip.write_text('#!/bin/sh\n', encoding='utf-8')
    usdzip.chmod(0o755)
    monkeypatch.setattr(ar, 'USDZIP', str(usdzip))
    monkeypatch.setattr(ar, 'USDCHECKER', str(tmp_path / 'usdchecker'))
    with pytest.raises(core.WorkflowError, match='usdchecker'):
        ar._require_tools()


@pytest.mark.skipif(
    not (sys.platform == 'darwin' and os.access('/usr/bin/usdzip', os.X_OK) and os.access('/usr/bin/usdchecker', os.X_OK)),
    reason='macOS Xcode USD tools are unavailable',
)
def test_real_usdz_export_passes_arkit_checker(project):
    result = ar.export('P001')
    output = project / result['path']
    assert zipfile.is_zipfile(output)
    with zipfile.ZipFile(output) as archive:
        name = next(value for value in archive.namelist() if value.endswith(('.usda', '.usdc')))
        payload = archive.read(name)
    if name.endswith('.usda'):
        assert 'metersPerUnit = 0.001' in payload.decode('utf-8')
    else:
        assert b'metersPerUnit' in payload
    assert result['usdchecker'] == 'ok'


def test_cli_export_ar_prints_json_and_refuses_overwrite(project, fake_pack, capsys):
    assert cli.main(['export-ar', 'P001']) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['path'] == 'Preview/v001/model.usdz'
    assert cli.main(['export-ar', 'P001']) == 2
    failure = json.loads(capsys.readouterr().err)
    assert 'already exists' in failure['error']
    assert cli.main(['export-ar', 'P001', '--revision', 'v001', '--force']) == 0
    reloaded = json.loads(capsys.readouterr().out)
    assert reloaded['revision'] == 'v001'
