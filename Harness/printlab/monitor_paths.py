"""Bounded display-only toolpaths. No commands or raw G-code leave the process.

A segment is [x0,y0,z0,x1,y1,z1,kind,mm_per_second]. Kinds are travel, wall,
infill and support. The renderer never draws a connector over a discontinuity.
"""
from functools import lru_cache
import math
import re

from .monitor_plate import MB, member
from .monitor_profile import inside, scalar

MAX_SEGMENTS = 3000
MARKS = re.compile(rb'\n(;[ \t]?(?:CHANGE_LAYER|LAYER_CHANGE|LAYER:[ \t]*\d+)|M8[23]|G9[01]|G2[01]|G1[789])\b')
ARG = re.compile(r'([XYZEFIJRP])([-+]?(?:\d+(?:\.\d*)?|\.\d+))')
HEIGHT = re.compile(r';\s*(?:Z_HEIGHT|Z)\s*:\s*([-+.\d]+)')
FEATURE = re.compile(r';\s*(?:FEATURE|TYPE)\s*:\s*(.+)', re.I)


@lru_cache(maxsize=1)
def _index(source):
    with source.open() as z:
        data = b'\n'+member(z, f'Metadata/plate_{source.plate}.gcode', 128*MB)
    # Only index modal changes and layer boundaries. Parse coordinates on demand.
    modes = [True, False, True, True]  # absolute XYZ, relative E, mm, XY plane
    rows = []
    style = None
    for match in MARKS.finditer(data):
        op = match[1]
        if op.startswith(b';'):
            tag = op.lstrip(b'; \t').split(b':',1)[0]
            style = style or tag
            if tag != style:
                continue
            rows.append((match.start()+1, tuple(modes)))
            if len(rows) > 20000:
                raise ValueError('Too many layers')
        else:
            _modal(op.decode(), modes)
    return data, rows


def _modal(op, modes):
    if op in ('G90','G91'):
        modes[0] = op == 'G90'
    elif op in ('M82','M83'):
        modes[1] = op == 'M83'
    elif op in ('G20','G21'):
        modes[2] = op == 'G21'
    elif op in ('G17','G18','G19'):
        modes[3] = op == 'G17'


def _arc(start, end, args, ccw):
    # Only XY arcs with a well-defined relative I/J centre are supported.
    if 'R' in args or ('I' not in args and 'J' not in args) or args.get('P',1) != 1:
        return []
    cx, cy = start[0]+args.get('I',0.), start[1]+args.get('J',0.)
    radius = math.hypot(start[0]-cx, start[1]-cy)
    if not .0001 < radius < 10000 or abs(math.hypot(end[0]-cx,end[1]-cy)-radius) > .1:
        return []
    a = math.atan2(start[1]-cy, start[0]-cx)
    b = math.atan2(end[1]-cy, end[0]-cx)
    sweep = (b-a) % math.tau if ccw else -((a-b) % math.tau)
    if abs(sweep) < 1e-8:
        sweep = math.tau if ccw else -math.tau
    n = min(128, max(3, math.ceil(abs(sweep)*radius/1.2)))
    return [[cx+radius*math.cos(a+sweep*i/n), cy+radius*math.sin(a+sweep*i/n),
             start[2]+(end[2]-start[2])*i/n] for i in range(1,n)] + [end]


def parse(lines, modes, bed, height):
    xyz, e, feed = [None]*3, None, None
    rows, cut, kind = [], None, 1
    truncated = False
    for line in lines:
        line = line.strip()
        if line.startswith(';'):
            if match := HEIGHT.match(line):
                cut = scalar(match[1], .001, height or 5000)
            elif match := FEATURE.match(line):
                label = match[1].lower()
                kind = 3 if 'support' in label else 2 if 'infill' in label or label == 'fill' else 1
            elif line.startswith(('; filament end gcode', '; MACHINE_END_GCODE', '; EXECUTABLE_BLOCK_END')):
                break
            continue
        if len(line) > 4096:
            raise ValueError('Unsupported move')
        parts = line.split(';',1)[0].split(None, 1)
        if not parts:
            continue
        op = parts[0]
        _modal(op, modes)
        if op in ('G28','G20','G21'):
            xyz, e = [None]*3, None
        if op not in ('G0','G1','G2','G3','G92') or not modes[2] or len(parts) != 2:
            continue
        args = {key:float(val) for key,val in ARG.findall(parts[1])}
        if any(not math.isfinite(v) or abs(v)>1e9 for v in args.values()):
            raise ValueError('Invalid coordinate')
        if op == 'G92':
            xyz = [args.get(axis,prev) for axis,prev in zip('XYZ',xyz)]
            e = args.get('E',e)
            continue
        if 'F' in args and args['F'] > 0:
            feed = min(round(args['F']/60, 2), 2000)
        start = xyz
        xyz = [(args.get(axis,prev) if modes[0] else
                prev + args.get(axis,0.) if prev is not None else None)
               for axis,prev in zip('XYZ',start)]
        extrusion = args.get('E',0) if modes[1] else args.get('E',e)-e if e is not None else 0
        if modes[1]:
            e = e + extrusion if e is not None else None
        else:
            e = args.get('E',e)
        # Do not invent positions for relative moves without a known origin.
        if None in start or None in xyz:
            continue
        arc = op in ('G2','G3')
        points = _arc(start, xyz, args, op=='G3') if arc and modes[3] else [] if arc else [xyz]
        for point in points:
            if (math.dist(start,point) > .001 and inside(start,bed,height) and inside(point,bed,height)):
                if len(rows) >= MAX_SEGMENTS:
                    truncated = True
                    break
                printing = extrusion > 0 and math.dist(start[:2],point[:2]) > .001
                rows.append([*[round(v,4) for v in start+point], kind if printing else 0, feed])
            start = point
        if truncated:
            break
    # Omit purge/parking and layer change moves outside the printing interval.
    emitted = [i for i,seg in enumerate(rows) if seg[6]]
    if not emitted or cut is None:
        return cut, [], truncated
    return cut, rows[emitted[0]:emitted[-1]+1], truncated


@lru_cache(maxsize=24)
def _layer(source, index, bounds):
    data, rows = _index(source)
    start, modes = rows[index-1]
    stop = rows[index][0] if index < len(rows) else len(data)
    if stop-start > 4*MB:
        raise ValueError('Large layer')
    x,y,w,d,h = bounds
    return parse(data[start:stop].decode('ascii','replace').splitlines(), list(modes),
                 dict(origin=[x,y], width=w, depth=d), h)


def layer(source, index, total, machine):
    bed = machine.get('bed')
    if not bed or type(index) is not int or index < 1:
        return {}
    _, layers = _index(source)
    if index > len(layers) or (total and len(layers) != total):
        return {}
    bounds = (*bed['origin'], bed['width'], bed['depth'], machine.get('height_mm'))
    cut, segments, truncated = _layer(source, index, bounds)
    # A small selection of *previously sliced* infill/support paths in transparent
    # mode. No extrapolation, guessed lattice or duplicate paths across layers.
    interior, samples = [], []
    stride = max(1, math.ceil(len(layers)/12))
    for n in range(1,index,stride):
        _, paths, _ = _layer(source, n, bounds)
        inside_rows = [s for s in paths if s[6] in (2,3) and cut and max(s[2],s[5]) <= cut+.01]
        if inside_rows:
            samples.append(n)
            interior.extend(s[:7] for s in inside_rows[::math.ceil(len(inside_rows)/160)])
    return dict(height_mm=cut, segments=segments, truncated=truncated, interior=interior,
                sampled_layers=samples, layer=index)
