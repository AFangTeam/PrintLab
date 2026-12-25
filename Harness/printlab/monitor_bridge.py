"""Optional loopback bridge for standard printer switches, independent of rendering.

Fresh installations are read-only. The trusted operator must bind a specific
backend, printer, model, local port and controls outside the shared repository.
No arbitrary URL, HTTP method, command, or device ID is accepted from a client.
"""
from __future__ import annotations

import json
import re
import time

import httpx

from . import core
from .machine_profiles import model_id

DEFAULT_BACKEND = 'http://127.0.0.1:8017'
SWITCHES = {'light': 'chamber_light', 'exhaust': 'exhaust'}


def limited(response, limit):
    response.raise_for_status()
    buf = bytearray()
    for chunk in response.iter_bytes(chunk_size=65536):
        if len(buf) + len(chunk) > limit:
            raise ValueError('Oversized monitor response')
        buf.extend(chunk)
    return bytes(buf)


def binding(raw, model):
    cfg = core.config()
    file = core.safe_path(core.ROOT, 'Runtime/private/monitor-bridge.json', require_file=False)
    spec = core.read_json(file, {})
    if not isinstance(spec, dict):
        return None
    port = spec.get('port')
    allowed = spec.get('controls')
    peer = spec.get('exhaust_peer')
    if (type(port) is not int or not 1024 <= port <= 65535
            or not isinstance(allowed, list) or not allowed or any(k not in SWITCHES for k in allowed)
            or not model or model_id(spec.get('model')) != model
            or type(spec.get('printer_id')) is not int or spec['printer_id'] != raw.get('id')
            or raw.get('id') != cfg.get('printer_id')
            or cfg.get('bambuddy_url', DEFAULT_BACKEND).rstrip('/') != spec.get('backend')
            or (peer is not None and not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,40}', peer))):
        return None
    return (port, tuple(allowed), peer, spec['backend'], spec['printer_id'], model)


def request(adapter, body=None):
    port = adapter[0]
    with httpx.Client(base_url=f'http://127.0.0.1:{port}', timeout=10 if body else 2.5,
                      trust_env=False, follow_redirects=False) as client:
        path = '/api/studio/devices' + ('/control' if body else '')
        with client.stream('POST' if body else 'GET', path, json=body) as response:
            return json.loads(limited(response, 1024**2))


def observe(raw, model):
    """Whitelist only reported printer hardware. Never expose other appliances."""
    states = {}
    if type(raw.get('chamber_light')) is bool:
        states['light'] = dict(state='on' if raw['chamber_light'] else 'off', enabled=False)
    speed = raw.get('big_fan2_speed')
    if (raw.get('exhaust_fan_present') is True and type(speed) in (int,float) and 0 <= speed <= 100):
        states['exhaust'] = dict(state='on' if speed else 'off', speed=speed, enabled=False)
    raw.pop('_adapter', None)
    raw.pop('_interlock', None)
    if not states:
        return None
    try:
        adapter = binding(raw, model)
        if not adapter:
            return states
        data = request(adapter)
        p = data.get('printer') or {}
        if (data.get('ok') is not True or not -3 <= time.time()-data['checked_at'] <= 8
                or p.get('online') is not True or p.get('air_fresh',p.get('fresh')) is not True
                or p.get('state') != raw.get('state') or p.get('job') != raw.get('current_print')
                or p.get('archive_id') != raw.get('current_archive_id')):
            return states
        raw['_adapter'] = adapter
        _, allowed, peer, *_ = adapter
        running = p['state'] == 'RUNNING' and bool(p.get('job') or p.get('archive_id'))
        for key in allowed:
            switch = p.get(SWITCHES[key]) or {}
            if key not in states or switch.get('state') != states[key]['state'] or switch.get('controllable') is not True:
                continue
            if key == 'exhaust':
                if not running and states[key]['state'] != 'on':
                    continue
                if peer:
                    other = data.get(peer) or {}
                    if (not all(other.get(k) is True for k in ('bound','online','controllable'))
                            or other.get('state') not in ('on','off')):
                        continue
                    raw['_interlock'] = other['state']
            states[key]['enabled'] = True
    except (OSError, ValueError, KeyError, TypeError, AttributeError, httpx.HTTPError, core.WorkflowError):
        raw.pop('_adapter', None)
        for state in states.values():
            state['enabled'] = False
    return states


def send(raw, target, action):
    adapter = raw['_adapter']
    if (adapter != binding(raw, adapter[-1]) or target not in adapter[1]
            or action not in ('on','off')):
        raise ValueError('Changed printer binding')
    return request(adapter, body=dict(id='printer', control=SWITCHES[target], action=action, dry_run=False))
