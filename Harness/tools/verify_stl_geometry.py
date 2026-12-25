#!/usr/bin/env python3
"""Read-only STL/GLB mesh checks; coordinates are interpreted as millimetres."""
import argparse
import json
import math
from pathlib import Path
import sys

import numpy as np
import trimesh


def positive_size(value):
    try:
        values = [float(x) for x in value.split(',')]
        if len(values) != 3 or not all(math.isfinite(x) and x > 0 for x in values):
            raise ValueError
        return values
    except ValueError:
        raise argparse.ArgumentTypeError('expected three positive finite dimensions: L,W,H')


def verify(path, expected=None, tol=0.5, z_ground=False, max_bodies=1):
    result = dict(mesh_path=str(path), exists=path.is_file(), valid_mesh=False,
                  watertight=False, is_winding_consistent=False, body_count=0,
                  faces=0, vertices=0, bounds_mm=None, z_grounded=False,
                  volume_mm3=None, size_check=None, issues=[], passed=False)
    if not result['exists']:
        result['issues'].append('Mesh file does not exist or is not a regular file')
        return result
    try:
        mesh = trimesh.load(str(path), force='scene')
        # Apply scene graph transforms, including repeated geometry instances.
        mesh = mesh.to_geometry()
        if not isinstance(mesh, trimesh.Trimesh) or not len(mesh.faces) or not len(mesh.vertices):
            raise ValueError('No triangular mesh geometry')
        if not np.isfinite(mesh.vertices).all() or not np.isfinite(mesh.bounds).all():
            raise ValueError('Mesh contains non-finite coordinates')
        bounds = mesh.bounds
        size = bounds[1] - bounds[0]
        if np.any(size <= 0):
            raise ValueError('Mesh has a degenerate bounding box')
        result.update(valid_mesh=True, watertight=bool(mesh.is_watertight),
                      is_winding_consistent=bool(mesh.is_winding_consistent),
                      body_count=int(mesh.body_count), faces=int(len(mesh.faces)),
                      vertices=int(len(mesh.vertices)),
                      bounds_mm=dict(min=bounds[0].tolist(), max=bounds[1].tolist(), size=size.tolist()),
                      z_grounded=bool(abs(bounds[0, 2]) <= 0.05))
        if mesh.is_volume and math.isfinite(float(mesh.volume)):
            result['volume_mm3'] = float(mesh.volume)
        if not result['watertight']:
            result['issues'].append('Mesh is not watertight; open or non-manifold edges detected')
        if result['body_count'] > max_bodies:
            result['issues'].append(f"Mesh has {result['body_count']} disconnected bodies; maximum is {max_bodies}")
        if z_ground and not result['z_grounded']:
            result['issues'].append('Mesh is not grounded at Z=0 within 0.05 mm')
        if expected is not None:
            # Orientation-independent comparison, so rotated parts are accepted.
            delta = float(np.max(np.abs(np.sort(size) - np.sort(expected))))
            result['size_check'] = dict(expected=list(expected), actual=size.tolist(),
                                        max_delta_mm=delta, passed=bool(delta <= tol))
            if delta > tol:
                result['issues'].append(f'Bounding box differs from expected size by {delta:.3f} mm (tolerance {tol} mm)')
        result['passed'] = not result['issues']
    except Exception as exc:
        result['issues'].append(f'Cannot load or inspect mesh: {exc}')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mesh_path', type=Path)
    parser.add_argument('--expect-size', type=positive_size)
    parser.add_argument('--tol', type=float, default=0.5)
    parser.add_argument('--z-ground', action='store_true')
    parser.add_argument('--max-bodies', type=int, default=1)
    parser.add_argument('--json-out', type=Path)
    args = parser.parse_args()
    if not math.isfinite(args.tol) or args.tol < 0 or args.max_bodies < 1:
        parser.error('--tol must be finite and nonnegative; --max-bodies must be at least 1')
    result = verify(args.mesh_path, args.expect_size, args.tol, args.z_ground, args.max_bodies)
    output = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
    if args.json_out:
        # Never overwrite the input mesh, including through a symlink.
        if args.json_out.resolve() == args.mesh_path.resolve():
            parser.error('--json-out must not overwrite the input mesh')
        args.json_out.write_text(output, encoding='utf-8')
    print(output, end='')
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
