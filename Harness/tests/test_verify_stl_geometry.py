import json
import subprocess
import sys
from pathlib import Path

import trimesh

SCRIPT = Path(__file__).resolve().parents[1] / 'tools' / 'verify_stl_geometry.py'


def run(mesh, *options):
    proc = subprocess.run([sys.executable, str(SCRIPT), str(mesh), *options], capture_output=True, text=True)
    return proc.returncode, json.loads(proc.stdout)


def test_closed_cube_and_size(tmp_path):
    mesh = trimesh.creation.box(extents=[2, 3, 4])
    mesh.apply_translation([0, 0, 2])
    path = tmp_path / 'cube.stl'
    mesh.export(path)
    code, data = run(path, '--z-ground', '--expect-size', '4,2,3')
    assert code == 0 and data['passed'] and data['watertight']
    assert data['body_count'] == 1 and data['size_check']['passed']
    assert run(path, '--expect-size', '9,2,3')[0] == 1
    assert run(path, '--z-ground')[1]['z_grounded']


def test_open_mesh_fails(tmp_path):
    mesh = trimesh.creation.box()
    mesh.update_faces(list(range(len(mesh.faces) - 1)))
    path = tmp_path / 'open.stl'
    mesh.export(path)
    code, data = run(path)
    assert code == 1 and not data['watertight'] and data['issues']


def test_disconnected_bodies_and_ground(tmp_path):
    first = trimesh.creation.box()
    second = first.copy()
    second.apply_translation([3, 0, 2])
    path = tmp_path / 'bodies.stl'
    trimesh.util.concatenate([first, second]).export(path)
    code, data = run(path, '--z-ground')
    assert code == 1 and data['body_count'] == 2 and not data['z_grounded']
    assert run(path, '--max-bodies', '2')[0] == 0


def test_glb_scene_transforms_and_json_output(tmp_path):
    scene = trimesh.Scene()
    scene.add_geometry(trimesh.creation.box(extents=[1, 2, 3]), transform=trimesh.transformations.translation_matrix([0, 0, 1.5]))
    path = tmp_path / 'scene.glb'
    path.write_bytes(scene.export(file_type='glb'))
    out = tmp_path / 'result.json'
    code, data = run(path, '--z-ground', '--json-out', str(out))
    assert code == 0 and data == json.loads(out.read_text())
    assert data['bounds_mm']['size'] == [1, 2, 3]


def test_missing_file_is_json_failure(tmp_path):
    code, data = run(tmp_path / 'missing.stl')
    assert code == 1 and not data['exists'] and not data['passed']
