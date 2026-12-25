"""Bind whole GLB parts to the original STL triangles. Never paint a surface mask."""
from __future__ import annotations

import io
import json
import math
import struct
import zipfile
import xml.etree.ElementTree as ET

from . import colors, core, ingest, three_mf


def _glb(raw, edit):
    """Change the JSON chunk only. Buffer views remain relative to the BIN chunk."""
    size, = struct.unpack_from('<I', raw, 12)
    doc = json.loads(raw[20:20+size])
    edit(doc)
    body = json.dumps(doc, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()
    body += b' ' * (-len(body) % 4)
    tail = raw[20+size:]
    return struct.pack('<4sIII4s', b'glTF', 2, 20+len(body)+len(tail), len(body), b'JSON') + body + tail


def _scene(file):
    # Use the exact node IDs exposed by colors_get, including duplicate names/instances.
    parts = colors._model(file)
    if len(parts) > 128:
        raise core.WorkflowError('Too many parts for controlled color export. Prepare a smaller assembly.')

    def identify(doc):
        if doc.get('animations') or doc.get('skins') or doc.get('extensionsRequired'):
            raise core.WorkflowError('Only static, uncompressed mesh parts support a controlled color revision.')
        for i, node in enumerate(doc['nodes']):
            node['name'] = f'n{i}'
        for mesh in doc['meshes']:
            for prim in mesh['primitives']:
                if prim.get('mode', 4) != 4 or prim.get('targets') or prim.get('extensions'):
                    raise core.WorkflowError('Triangulate the static CAD parts before assigning colors.')
                prim.pop('material', None)
        for key in ('materials', 'textures', 'images', 'samplers'):
            doc.pop(key, None)

    _, trimesh = ingest._geometry_dependencies()
    raw = _glb(file.read_bytes(), identify)
    scene = trimesh.load_scene(io.BytesIO(raw), file_type='glb', allow_remote=False,
                               process=False, merge_primitives=True)
    if set(scene.graph.nodes_geometry) != {part['id'] for part in parts}:
        raise core.WorkflowError('The GLB scene does not map unambiguously to named solid parts.')
    return scene, parts


def _match(stl, meshes):
    """Require a one-to-one face match, including winding, in mm. Never infer from RGB/bounds."""
    np, _ = ingest._geometry_dependencies()
    try:
        from scipy.spatial import cKDTree
    except ImportError as exc:
        raise core.WorkflowError('Install the modeling dependencies (including SciPy) to match CAD faces.') from exc
    if not stl.is_volume or not np.isfinite(stl.vertices).all():
        raise core.WorkflowError('Source STL must be a closed, consistently wound solid.')
    triangles = np.concatenate([mesh.triangles for mesh in meshes])
    if len(triangles) != len(stl.faces) or not np.isfinite(triangles).all():
        raise core.WorkflowError('GLB and STL geometry differ. Export both from the same manufacturable parts.')
    _, indices = cKDTree(stl.triangles_center).query(triangles.mean(axis=1))
    other = stl.triangles[indices]
    aligned = np.zeros(len(indices), dtype=bool)
    for shift in range(3):
        aligned |= (np.abs(triangles - np.roll(other, shift, axis=1)) <= 0.0001).all(axis=(1, 2))
    if not aligned.all() or len(np.unique(indices)) != len(indices):
        raise core.WorkflowError('GLB parts do not match the registered STL faces, units or orientation.')
    return indices


def parts(glb, stl_file, manifest, up='y', split=False):
    """Resolve agent-facing IDs to the actual, unmodified source triangles."""
    np, trimesh = ingest._geometry_dependencies()
    try:
        scene, nodes = _scene(glb)
        units = manifest.get('units', {}).get('glb', 'm')
        if units not in ('m', 'mm') or up not in ('y', 'z'):
            raise core.WorkflowError('Unsupported GLB units or up axis')
        meshes = []
        for node in nodes:
            matrix, key = scene.graph.get(node['id'])
            mesh = scene.geometry[key].copy().apply_transform(matrix)
            if units == 'm':
                mesh.apply_scale(1000)
            if up == 'y':
                mesh.apply_transform(trimesh.transformations.rotation_matrix(math.pi/2, [1, 0, 0]))
            meshes.append(mesh)
        source = trimesh.load_mesh(stl_file, allow_remote=False)
        indices = _match(source, meshes)
        result = []
        offset = 0
        for node, mesh in zip(nodes, meshes):
            count = len(mesh.faces)
            actual = source.submesh([indices[offset:offset+count]], append=True, repair=False)
            offset += count
            solids = list(actual.split(only_watertight=False, repair=False)) if split else [actual]
            # A split is allowed only between disconnected, closed solids.
            if (not solids or not all(s.is_volume and np.isfinite(s.volume) for s in solids)
                    or sum(len(s.faces) for s in solids) != count):
                raise core.WorkflowError('Part is not a separate closed solid. Prepare independent CAD geometry first.')
            solids.sort(key=lambda s: (-float(s.volume), *s.center_mass.tolist()))
            for i, solid in enumerate(solids, 1):
                part = dict(node)
                if len(solids) > 1:
                    part.update(id=f"{node['id']}.{i}", name=f"{node['name']} {i}")
                part.update(dimensions_mm=solid.extents.round(3).tolist(),
                            center_mm=solid.center_mass.round(3).tolist(),
                            volume_mm3=round(float(solid.volume), 3))
                result.append((part, solid))
        if len(result) > 128:
            raise core.WorkflowError('Too many disconnected solids. Regroup them in CAD.')
        return result
    except core.WorkflowError:
        raise
    except (KeyError, ValueError, TypeError, AttributeError, IndexError, RuntimeError, struct.error) as exc:
        raise core.WorkflowError('Cannot associate GLB parts with the original CAD mesh. Re-export named solids.') from exc


def _linear(rgb):
    values = [int(rgb[i:i+2], 16)/255 for i in (1, 3, 5)]
    return [c/12.92 if c <= 0.04045 else ((c+0.055)/1.055)**2.4 for c in values] + [1.0]


def export_glb(path, solids, rows):
    """Flatten transforms from verified source solids, convert to glTF metres, bind exact sRGB."""
    _, trimesh = ingest._geometry_dependencies()
    scene = trimesh.Scene()
    by_name = {row['name']: row for row in rows}
    for (_, solid), row in zip(solids, rows):
        view = solid.copy().apply_scale(.001)
        view.apply_transform(trimesh.transformations.rotation_matrix(-math.pi/2, [1, 0, 0]))
        view.units = 'm'
        scene.add_geometry(view, node_name=row['name'], geom_name=row['name'])

    def paint(doc):
        doc['materials'] = []
        for index, node in enumerate(doc['nodes']):
            if 'mesh' not in node:
                continue
            row = by_name[node['name']]
            row['id'] = f'n{index}'
            swatch = row['swatch']
            material = {'name': swatch['name'], 'pbrMetallicRoughness': {
                'baseColorFactor': _linear(swatch['hex']), 'metallicFactor': 0, 'roughnessFactor': .68}}
            for primitive in doc['meshes'][node['mesh']]['primitives']:
                primitive['attributes'].pop('COLOR_0', None)
                primitive['material'] = len(doc['materials'])
            doc['materials'].append(material)
    path.write_bytes(_glb(scene.export(file_type='glb'), paint))
    if {p['id']: p['name'] for p in colors._model(path)} != {p['id']: p['name'] for p in rows}:
        raise core.WorkflowError('Exported GLB part identity changed')


def export_input(path, solids, rows):
    """Write a geometry-only, object-assigned input accepted by three_mf.inspect. No G-code."""
    model = ET.Element('model', unit='millimeter', xmlns=three_mf.NS[1:-1])
    resources = ET.SubElement(model, 'resources')
    build = ET.SubElement(model, 'build')
    settings = ET.Element('config')
    for (_, solid), row in zip(solids, rows):
        oid = str(row['object_id'])
        name = row['name']
        obj = ET.SubElement(resources, 'object', id=oid, type='model', name=name)
        mesh = ET.SubElement(obj, 'mesh')
        vertices = ET.SubElement(mesh, 'vertices')
        for point in solid.vertices:
            ET.SubElement(vertices, 'vertex', dict(zip('xyz', (format(x, '.12g') for x in point))))
        triangles = ET.SubElement(mesh, 'triangles')
        for face in solid.faces:
            ET.SubElement(triangles, 'triangle', dict(zip(('v1', 'v2', 'v3'), map(str, face))))
        ET.SubElement(build, 'item', objectid=oid)
        config = ET.SubElement(settings, 'object', id=oid)
        ET.SubElement(config, 'metadata', key='name', value=name)
        ET.SubElement(config, 'metadata', key='extruder', value=str(row['filament_id']))
    with zipfile.ZipFile(path, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('[Content_Types].xml',
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="config" ContentType="application/xml"/>'
            '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        archive.writestr('_rels/.rels',
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rel0" Target="/3D/3dmodel.model" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        archive.writestr('3D/3dmodel.model', ET.tostring(model, encoding='utf-8', xml_declaration=True))
        archive.writestr('Metadata/model_settings.config', ET.tostring(settings, encoding='utf-8', xml_declaration=True))
    count = max(row['filament_id'] for row in rows)
    inspection = three_mf.inspect(path, count)
    if inspection['object_filament_assignments'] != {str(r['object_id']): r['filament_id'] for r in rows}:
        raise core.WorkflowError('Unexpected 3MF object assignments')
