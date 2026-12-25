"""Read only the bound plate of a frozen slice. No printer or CAD service needed.

Never extract archive paths. Build an embedded, geometry-only glTF in Y-up metres.
Unsupported transformations or ambiguous plates fall back to the slicer's PNG.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
import math
from pathlib import Path, PurePosixPath
import re
import struct
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile
import zlib

from . import core, three_mf

ERRORS = (ValueError, OSError, KeyError, TypeError, OverflowError, IndexError, AttributeError,
          BadZipFile, RuntimeError, EOFError, ElementTree.ParseError, zlib.error, core.WorkflowError)
MB = 1024**2
ROOT_MODEL = '3D/3dmodel.model'
IDENTITY = (1., 0., 0., 0., 1., 0., 0., 0., 1., 0., 0., 0.)


@lru_cache(maxsize=12)
def _verified(path, identity):
    return core.digest(path)


@dataclass(frozen=True)
class Source:
    path: Path
    plate: int
    digest: str
    identity: tuple

    @classmethod
    def checked(cls, path, plate, digest):
        stat = path.stat()
        identity = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        if stat.st_size > 512*MB or _verified(path, identity) != digest:
            raise ValueError('Changed slice')
        return cls(path, plate, digest, identity)

    def open(self):
        if Source.checked(self.path, self.plate, self.digest) != self:
            raise ValueError('Replaced slice')
        return ZipFile(self.path)


def member(archive, name, limit):
    entries = archive.infolist()
    if len(entries) > 5000 or sum(i.filename == name for i in entries) != 1:
        raise ValueError('Missing or duplicate member')
    if archive.getinfo(name).file_size > limit:
        raise ValueError('Oversized member')
    with archive.open(name) as f:
        content = f.read(limit+1)
    if len(content) > limit:
        raise ValueError('Oversized payload')
    return content


@lru_cache(maxsize=8)
def settings(source):
    with source.open() as z:
        row = json.loads(member(z, 'Metadata/project_settings.config', 4*MB))
    return {k: row[k] for k in ('printer_model', 'nozzle_diameter', 'physical_extruder_map',
            'printable_area', 'printable_height', 'extruder_type', 'filament_colour', 'kinematics')
            if k in row}


def cover(source):
    with source.open() as z:
        data = member(z, f'Metadata/plate_{source.plate}.png', 12*MB)
    if len(data) < 33 or not data.startswith(b'\x89PNG\r\n\x1a\n') or max(struct.unpack('>II', data[16:24])) > 8192:
        raise ValueError('No safe plate preview')
    return data


def _meta(node):
    return {m.get('key'): m.get('value') for m in node.findall('metadata')} if node is not None else {}


def _matrix(node):
    value = node.get('transform')
    if value is None:
        return IDENTITY
    matrix = tuple(map(float, value.split()))
    if len(matrix) != 12 or not all(map(math.isfinite, matrix)):
        raise ValueError('Invalid transform')
    return matrix


def _compose(a, b):
    # 3MF serialises the 4x3 transform with translation last.
    return tuple(sum(a[j+3*k]*b[i*3+k] for k in range(3)) + (a[j+9] if i == 3 else 0)
                 for i in range(4) for j in range(3))


def _linear(channel):
    s = channel/255
    return s/12.92 if s <= .04045 else ((s+.055)/1.055)**2.4


class Geometry:
    """Small binary GLB writer. Positions and indexed triangles only."""

    def __init__(self):
        self.data = bytearray()
        self.document = dict(asset=dict(version='2.0'), scene=0, scenes=[dict(nodes=[])],
                             nodes=[], meshes=[], materials=[], bufferViews=[], accessors=[])

    def accessor(self, start, count, **options):
        doc = self.document
        index = len(doc['bufferViews'])
        doc['bufferViews'].append(dict(buffer=0, byteOffset=start, byteLength=len(self.data)-start))
        doc['accessors'].append(dict(bufferView=index, count=count, **options))
        return index

    def add(self, mesh, pose, scale, color):
        doc = self.document
        a,b,c,d,e,f,g,h,i,j,k,l = pose
        det = a*(e*i-f*h)-b*(d*i-f*g)+c*(d*h-e*g)
        if not math.isfinite(det) or abs(det) < 1e-12:
            raise ValueError('Degenerate transform')
        lo, hi = [math.inf]*3, [-math.inf]*3
        start = len(self.data)
        verts = mesh.find('{*}vertices')
        faces = mesh.find('{*}triangles')
        if verts is None or faces is None or not len(verts) or not len(faces):
            raise ValueError('Missing plate geometry')
        if len(doc['nodes']) >= 512 or start + 12*(len(verts)+len(faces)) > 48*MB:
            raise ValueError('Large assembly')
        for v in verts:
            x,y,z = (float(v.attrib[key]) for key in 'xyz')
            p = ((a*x+d*y+g*z+j)*scale, (c*x+f*y+i*z+l)*scale, -(b*x+e*y+h*z+k)*scale)
            for axis, value in enumerate(p):
                if not -12 <= value <= 12:
                    raise ValueError('Invalid coordinates')
                lo[axis] = min(lo[axis], value)
                hi[axis] = max(hi[axis], value)
            self.data.extend(struct.pack('<fff', *p))
        pos = self.accessor(start, len(verts), type='VEC3', componentType=5126, min=lo, max=hi)
        start = len(self.data)
        for t in faces:
            if any(key in t.attrib for key in ('paint_color', 'pid', 'p1', 'p2', 'p3')):
                raise ValueError('Per-face materials need the slice image')
            u,v,w = (int(t.attrib[key]) for key in ('v1','v2','v3'))
            if min(u,v,w) < 0 or max(u,v,w) >= len(verts):
                raise ValueError('Invalid face')
            if det < 0:
                v,w = w,v
            self.data.extend(struct.pack('<III', u,v,w))
        faces_id = self.accessor(start, len(faces)*3, type='SCALAR', componentType=5125)
        index = len(doc['nodes'])
        doc['scenes'][0]['nodes'].append(index)
        doc['nodes'].append(dict(mesh=index))
        doc['meshes'].append(dict(primitives=[dict(attributes=dict(POSITION=pos), indices=faces_id, material=index)]))
        rgb = color.lstrip('#')[:6] if isinstance(color, str) else ''
        rgb = bytes.fromhex(rgb) if re.fullmatch('[a-fA-F0-9]{6}', rgb) else bytes([176,186,190])
        doc['materials'].append(dict(pbrMetallicRoughness=dict(
            baseColorFactor=[*map(_linear,rgb), 1.0], metallicFactor=0., roughnessFactor=.72)))

    def glb(self):
        if not self.data:
            raise ValueError('No printable parts')
        self.document['buffers'] = [dict(byteLength=len(self.data))]
        header = json.dumps(self.document, allow_nan=False, separators=(',',':')).encode()
        header += b' ' * (-len(header) % 4)
        return (struct.pack('<4sIIII', b'glTF', 2, 28+len(header)+len(self.data), len(header), 0x4E4F534A)
                + header + struct.pack('<II', len(self.data), 0x004E4942) + self.data)


@lru_cache(maxsize=2)
def glb(source):
    colors = settings(source).get('filament_colour') or []
    output = Geometry()
    with source.open() as z:
        remaining = 64*MB

        def xml(name):
            nonlocal remaining
            data = member(z, name, remaining)
            remaining -= len(data)
            if b'\x00' in data:
                raise ValueError('Unsupported XML encoding')
            return three_mf._xml(data)

        layout = xml('Metadata/model_settings.config')
        root = xml(ROOT_MODEL)
        plates = layout.findall('plate')
        plate, = [p for p in plates if _meta(p).get('plater_id') == str(source.plate)]
        selected = {(_meta(n)['object_id'], int(_meta(n)['instance_id'])) for n in plate.findall('model_instance')}
        if not selected and len(plates) != 1:
            raise ValueError('Ambiguous plate')
        groups = {obj.get('id'):obj for obj in layout.findall('object')}
        units = dict(millimeter=.001, centimeter=.01, meter=1., inch=.0254, micron=1e-6)
        unit = root.get('unit','millimeter')
        scale = units[unit]
        documents = {}
        visits = 0

        def visit(path, oid, pose, parts, slot, ancestors):
            nonlocal visits
            visits += 1
            key = path, oid
            if visits > 4096 or len(ancestors) >= 32 or key in ancestors:
                raise ValueError('Invalid model tree')
            if path not in documents:
                doc = root if path == ROOT_MODEL else xml(path)
                if doc.get('unit','millimeter') != unit:
                    raise ValueError('Mixed model units')
                objects = doc.findall('{*}resources/{*}object')
                documents[path] = {o.attrib['id']:o for o in objects}
                if len(documents[path]) != len(objects):
                    raise ValueError('Duplicate mesh')
            obj = documents[path][oid]
            part = parts.get(oid)
            if part is not None:
                kind = part.get('subtype','normal_part')
                if kind == 'negative_part':
                    raise ValueError('Boolean cuts require the sliced plate image')
                if kind != 'normal_part':
                    return
                slot = int(_meta(part).get('extruder') or 0) or slot
            mesh = obj.find('{*}mesh')
            if mesh is not None:
                color = colors[slot-1] if 0 < slot <= len(colors) else None
                output.add(mesh, pose, scale, color)
                return
            children = obj.findall('{*}components/{*}component')
            if not children:
                raise ValueError('Incomplete assembly')
            for node in children:
                ref = node.get('{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}path')
                sub = ref.lstrip('/') if ref else path
                if not sub.startswith('3D/') or '..' in PurePosixPath(sub).parts or '\\' in sub:
                    raise ValueError('External part')
                visit(sub, node.attrib['objectid'], _compose(pose, _matrix(node)), parts, slot, ancestors | {key})

        found, instances = set(), {}
        for item in root.findall('{*}build/{*}item'):
            oid = item.attrib['objectid']
            key = oid, instances.get(oid,0)
            instances[oid] = key[1]+1
            if item.get('printable') in ('0','false') or (selected and key not in selected):
                continue
            obj = groups.get(oid)
            parts = {n.get('id'):n for n in obj.findall('part')} if obj is not None else {}
            visit(ROOT_MODEL, oid, _matrix(item), parts, int(_meta(obj).get('extruder') or 1), set())
            found.add(key)
        if selected and found != selected:
            raise ValueError('Incomplete plate')
    return output.glb()
