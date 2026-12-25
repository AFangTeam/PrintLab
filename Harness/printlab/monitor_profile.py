"""Display-only machine description. Never used for slicing, mapping or dispatch."""
from __future__ import annotations

import math
import re

from . import core, workspace
from .machine_profiles import model_id

MAX_TOOLS = 16
MAX_MM = 5000


def scalar(value, low=0., high=MAX_MM):
    if isinstance(value, (float, int, str)) and not isinstance(value, bool):
        try:
            n = float(value)
            if math.isfinite(n) and low <= n <= high:
                return n
        except (ValueError, OverflowError):
            pass
    return None


def vector(seq, count, low, high):
    if isinstance(seq, (tuple, list)) and len(seq) == count:
        values = [scalar(v, low, high) for v in seq]
        if None not in values:
            return values
    return None


def _local(path):
    try:
        f = core.safe_path(core.ROOT, path)
        row = core.read_json(f) if f.stat().st_size <= 512 * 1024 else {}
        return row if isinstance(row, dict) else {}
    except (core.WorkflowError, OSError, ValueError):
        return {}


def area(points):
    if not isinstance(points, list) or not 3 <= len(points) <= 512:
        return None
    vertices = []
    for p in points:
        if isinstance(p, str):
            p = re.split('[xX,]', p.strip())
        pair = vector(p, 2, -MAX_MM, MAX_MM)
        if not pair:
            return None
        if not vertices or pair != vertices[-1]:
            vertices.append(pair)
    if vertices[-1] == vertices[0]:
        vertices.pop()
    if len(vertices) < 3:
        return None
    x, y = zip(*vertices)
    w, d = max(x) - min(x), max(y) - min(y)
    signed = sum(a[0]*b[1] - a[1]*b[0] for a, b in zip(vertices, vertices[1:]+vertices[:1]))
    if not (10 <= w <= MAX_MM and 10 <= d <= MAX_MM and abs(signed) > 1):
        return None
    return dict(origin=[min(x), min(y)], width=w, depth=d, outline=vertices)


def _list(value):
    return value if isinstance(value, list) else ([] if value is None else [value])


def _facts(raw, model, sliced):
    card = _local(workspace.DOCUMENTS['device'])
    user = card.get('user_confirmed') or {}
    if not isinstance(user, dict):
        user = {}
    if not model or model_id(user.get('model') or card.get('model')) != model:
        user = {}
    profile = card.get('official_profile')
    caps = profile.get('capabilities') if isinstance(profile, dict) else {}
    if not isinstance(caps, dict) or not model or model_id(caps.get('printer_model')) != model:
        caps = {}
    # An Agent may refine the presentation for one device. No URLs, commands,
    # executable templates, credentials or printer control settings live here.
    spec = _local('Runtime/monitor.json')
    visual = spec.get('machines', {}).get(str(raw['id'])) if isinstance(spec.get('machines'), dict) else None
    if (spec.get('version') != 1 or not isinstance(visual, dict) or not model
            or model_id(visual.get('model')) != model):
        visual = {}
    if sliced and model_id(sliced.get('printer_model')) not in ('', model):
        sliced = {}
    return visual, user, caps, sliced or {}


def _tools(raw, visual, user, caps, sliced):
    sensors = raw.get('temperatures') or {}
    reported = raw.get('nozzles')
    if not isinstance(reported, list) or not all(isinstance(n, dict) for n in reported):
        reported = []
    custom = visual.get('tools')
    if not isinstance(custom, list) or not all(isinstance(n, dict) for n in custom):
        custom = []
    installed = _list(user.get('nozzle_diameter_mm'))
    official = _list(caps.get('nozzle_diameter'))
    planned = _list(sliced.get('nozzle_diameter'))
    keys = [int(m[1] or 1) for key, v in sensors.items()
            if (m := re.fullmatch(r'nozzle(?:_([1-9]\d?))?', str(key)))
            and scalar(v, -40, 1000) is not None and int(m[1] or 1) <= MAX_TOOLS]
    # An explicit list of installed nozzles wins over placeholder telemetry.
    count = (len(reported) or len(custom) or len(official) or len(planned)
             or max(len(installed), max(keys, default=0)))
    if count > MAX_TOOLS:
        return [], None
    mapping = _list(sliced.get('physical_extruder_map') or caps.get('physical_extruder_map'))
    drives = _list(caps.get('extruder_type') or sliced.get('extruder_type'))
    tools = []
    for i in range(count):
        physical = reported[i] if i < len(reported) else {}
        override = custom[i] if i < len(custom) else {}
        firmware = override.get('extruder_id', physical.get('extruder_id'))
        if firmware is None:
            firmware = mapping[i] if len(mapping) == count else i
        if not re.fullmatch(r'\d{1,3}', str(firmware)):
            firmware = None
        key = override.get('sensor', 'nozzle' if i == 0 else f'nozzle_{i+1}')
        if not isinstance(key, str) or not re.fullmatch(r'nozzle(?:_[1-9]\d?)?', key):
            key = 'nozzle' if i == 0 else f'nozzle_{i+1}'
        diameter, source = None, None
        for value, origin in [(physical.get('nozzle_diameter'), 'reported'),
                              (override.get('diameter_mm'), 'display'),
                              (installed[i] if i < len(installed) else None, 'device'),
                              (official[i] if i < len(official) else None, 'profile'),
                              (planned[i] if i < len(planned) else None, 'slice')]:
            diameter = scalar(value, .05, 5)
            if diameter is not None:
                source = origin
                break
        kind = physical.get('nozzle_type') or override.get('type') or ''
        name = override.get('label')
        tools.append(dict(index=i, sensor=key, extruder_id=int(firmware) if firmware is not None else None,
                          label=name.strip()[:12] if isinstance(name, str) and name.strip() else f'喷嘴 {i+1}',
                          diameter_mm=diameter, diameter_source=source,
                          type=kind[:32] if isinstance(kind, str) else '',
                          drive=drives[i][:32] if i < len(drives) and isinstance(drives[i], str) else '',
                          offset_mm=vector(override.get('offset_mm'), 2, -500, 500)))
    active = [n['index'] for n in tools if n['extruder_id'] is not None
              and n['extruder_id'] == raw.get('active_extruder')]
    return tools, active[0] if len(active) == 1 else (0 if count == 1 else None)


def describe(raw, model, sliced=None):
    visual, user, caps, sliced = _facts(raw, model, sliced)
    sources = [('slice', sliced), ('display', visual), ('reported', raw),
               ('device', user), ('profile', caps)]
    bed = None
    height = None
    for source, settings in sources:
        if not bed and (shape := area(settings.get('printable_area'))):
            bed = dict(**shape, source=source)
        if height is None:
            height = scalar(settings.get('printable_height'), 10, MAX_MM)
    tools, active = _tools(raw, visual, user, caps, sliced)
    # Only a measured, explicitly millimetre-valued XYZ tuple qualifies as live.
    position = vector(raw.get('toolhead_position_mm'), 3, -MAX_MM, MAX_MM)
    if position and (not bed or not inside(position, bed, height)):
        position = None
    rig = visual.get('kinematics') or raw.get('kinematics') or sliced.get('kinematics')
    return dict(bed=bed, height_mm=height, tools=tools, active=active, position_mm=position,
                kinematics=rig if rig in ('bed_y', 'gantry') else 'gantry')


def inside(point, bed, height):
    x, y, z = point
    ox, oy = bed['origin']
    return (ox-.05 <= x <= ox+bed['width']+.05 and oy-.05 <= y <= oy+bed['depth']+.05
            and 0 <= z <= (height or MAX_MM)+.05)
