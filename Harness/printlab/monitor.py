"""Device telemetry, display profile and locally verified plate association."""
from __future__ import annotations

import math
from pathlib import Path
import re
import time

import httpx

from . import bambuddy, core, materials, monitor_bridge, monitor_paths, monitor_plate, monitor_profile
from .machine_profiles import model_id

STATES = {'RUNNING', 'PREPARE', 'SLICING', 'PAUSE', 'PAUSED', 'FINISH', 'COMPLETED',
          'FAILED', 'ERROR', 'IDLE', 'CANCELLED'}
JOB_STATES = {'RUNNING', 'PREPARE', 'SLICING', 'PAUSE', 'PAUSED', 'FINISH', 'COMPLETED'}
NOTICES = {'0701230000030002': '设备报告自动换料',
           '0C00030000030008': '检测到疑似炒面，请检查打印质量'}
READ_ERRORS = monitor_plate.ERRORS + (httpx.HTTPError,)


def number(value, maximum=100, minimum=0):
    if type(value) in (int, float) and minimum <= value <= maximum and math.isfinite(value):
        return value
    return None


def text(value, limit=128):
    return value.strip()[:limit] if isinstance(value, str) else ''


def read_printer():
    """No inventory or archive refresh in the 5 s path. Use only the read key."""
    pid = core.config().get('printer_id')
    if type(pid) is not int or pid < 1:
        return {}, ''
    client = bambuddy.Client()
    try:
        client.http.timeout = httpx.Timeout(2.5)
        raw = client.get(f'printers/{pid}/status')
        if type(raw.get('id')) is not int or raw['id'] != pid:
            raise ValueError('printer mismatch')
        try:
            meta = client.get(f'printers/{pid}')
            model = model_id(meta.get('model')) if meta.get('id') == pid else ''
        except READ_ERRORS:
            model = ''
        return raw, model
    finally:
        client.close()


def age_of(raw):
    # A provider without a feeder may expose a device-generated status time.
    # Never use request time or a filesystem modification date as telemetry.
    stamp = raw.get('last_ams_update')
    if stamp is None:
        stamp = raw.get('last_status_update')
    if type(stamp) in (int,float) and stamp > 0:
        return time.time()-stamp
    return None


def fresh(raw):
    age = age_of(raw)
    return (raw.get('connected') is True and raw.get('stale') is not True
            and age is not None and -5 <= age <= 60)


def state_of(raw):
    state = text(raw.get('state')).upper()
    if raw.get('connected') is not True:
        return 'OFFLINE'
    if state not in STATES:
        return 'UNKNOWN'
    if state in {'IDLE', 'FINISH', 'COMPLETED'} and raw.get('awaiting_plate_clear') is True:
        return 'AWAITING_PLATE_CLEAR'
    return state


def alerts(raw):
    result = []
    for e in (raw.get('hms_errors') or [])[:16]:
        e = e if isinstance(e, dict) else {}
        code = text(e.get('full_code'), 32).upper()
        if not re.fullmatch('[0-9A-F-]+', code):
            code = ''
        notice = (NOTICES.get(code) if raw.get('state') == 'RUNNING' and fresh(raw)
                  and e.get('severity') == 3 and not e.get('actions') else None)
        result.append(dict(code=code, notice=bool(notice), message=notice or '设备告警，请检查打印机'))
    return result


def slot_rows(raw, model):
    """Keep unknowns empty. A spool's reported percentage is not a weight."""
    active = (raw.get('extruder_slots') or {}).get(str(raw.get('active_extruder'))) or {}
    def slot(aid, tid, material, rgba, remain, state):
        color = text(rgba).lstrip('#')
        known = re.fullmatch(r'[a-fA-F0-9]{6}([a-fA-F0-9]{2})?', color) and color != '00000000'
        in_use = (raw.get('state') == 'RUNNING' and fresh(raw) and active.get('has_filament') is True
                  and aid == active.get('ams_id') and tid == active.get('slot_id'))
        return dict(material=text(material, 24), color='#'+color[:6] if known else None,
                    remain=number(remain), active=in_use, state=state)

    result = []
    for module in materials.slot_overview(raw, printer_model=model)['modules'][:8]:
        items = []
        for s in module['slots']:
            d = s['diagnostics']
            items.append(slot(d['ams_id'], d['tray_id'], s['material'], s['rgba'],
                              s['reported_remaining_percent'], s['state']))
        result.append(dict(name=module['name'], slots=items))
    external = [t for t in (raw.get('vt_tray') or [])[:16] if isinstance(t,dict) and t.get('tray_type')]
    for n, ext in enumerate(external):
        material = ext.get('tray_info_idx') or ext.get('tray_type')
        result.append(dict(name='外挂' if len(external) == 1 else f'外挂 {n+1}',
                           slots=[slot(ext.get('id'), 0, material, ext.get('tray_color'), None, 'loaded')]))
    return result


def binding(raw, model):
    """Match the live task, device, historical revision and frozen plate, never latest."""
    from .native import TASK_UUID
    if (not fresh(raw) or raw.get('state') not in JOB_STATES or not model
            or raw.get('id') != core.config().get('printer_id')):
        return None
    task = text(raw.get('current_print'), 512)
    match = re.fullmatch(r'((?:checked-' + TASK_UUID + r'-)?(J\d{8}-\d{6}-[A-Za-z0-9]+))(?:\.gcode(?:\.3mf)?)?',
                         task.rsplit('/', 1)[-1])
    if not match:
        return None
    remote, jid = match.groups()
    candidates = list((core.ROOT/'Project').glob(f'P*-*/Print/{jid}/job.json'))
    if len(candidates) != 1:
        return None
    file = core.safe_path(core.ROOT, str(candidates[0].relative_to(core.ROOT)))
    project = file.parents[2]
    pid = project.name.split('-', 1)[0]
    job = core.read_json(file)
    revision, plate, digest = job.get('revision'), job.get('plate'), job.get('artifact_sha256')
    if (not re.fullmatch(r'P\d{3,}', pid) or job.get('id') != jid or job.get('project_id') != pid
            or job.get('printer_id') != raw.get('id') or job.get('trial_only')
            or type(plate) is not int or plate < 1 or raw.get('current_plate_id') not in (None, plate)
            or not re.fullmatch(r'v\d{3,}', revision or '') or not re.fullmatch('[0-9a-f]{64}', digest or '')
            or (job.get('sliced_printer_model') and model_id(job['sliced_printer_model']) != model)
            or job.get('bambuddy_url', monitor_bridge.DEFAULT_BACKEND).rstrip('/')
               != core.config().get('bambuddy_url', monitor_bridge.DEFAULT_BACKEND).rstrip('/')):
        return None
    receipt = core.read_json(core.safe_path(file.parent, 'dispatch.json', require_file=False), {})
    if receipt and (receipt.get('job_id', jid) != jid or receipt.get('remote_task') not in (None, remote)):
        return None
    if remote != jid and (receipt.get('transport') != 'bambu_native' or receipt.get('remote_task') != remote):
        return None
    if remote == jid and receipt.get('transport') == 'bambu_native':
        return None
    name = job['artifact']
    if name != Path(name).name or not name.endswith('.3mf'):
        return None
    artifact = core.safe_path(file.parent, name)
    source = monitor_plate.Source.checked(artifact, plate, digest)
    meta = core.read_json(core.safe_path(project, 'project.json'))
    if meta.get('id') != pid:
        return None
    settings = monitor_plate.settings(source)
    if settings.get('printer_model') and model_id(settings['printer_model']) != model:
        return None
    job = dict(id=jid, project=pid, name=text(meta.get('name'), 120) or pid, revision=revision,
               plate=plate, digest=digest)
    return job, source


def current_job(raw, machine, bound):
    job, source = bound
    url = f"/api/monitor/plate/{job['project']}/{job['id']}/{job['digest']}"
    job.update(url=url+'.glb', cover=url+'.png', height_mm=None, segments=[], interior=[])
    if raw.get('state') in ('RUNNING','PAUSE','PAUSED','FINISH','COMPLETED'):
        try:
            job.update(monitor_paths.layer(source, raw.get('layer_num'), raw.get('total_layers'), machine))
        except READ_ERRORS:
            pass
    return job


def read_controls(raw, model):
    if fresh(raw) and raw.get('state') in STATES and bambuddy.telemetry_age(raw) is not None:
        return monitor_bridge.observe(raw, model)
    return None


def camera_frame(raw):
    if raw.get('ipcam') is not True or not fresh(raw) or raw.get('id') != core.config().get('printer_id'):
        raise ValueError('No current printer camera')
    client = bambuddy.Client()
    try:
        with client.http.stream('GET', f"printers/{raw['id']}/camera/snapshot", timeout=5) as response:
            return monitor_bridge.limited(response, 8*1024**2)
    finally:
        client.close()


def snapshot():
    """Missing geometry and unavailable actuators cannot take down telemetry."""
    pid = core.config().get('printer_id')
    if pid is None:
        return dict(state='UNCONFIGURED', fresh=False, controls=None, job=None), {}
    try:
        raw, model = read_printer()
        if not raw or raw.get('id') != pid:
            raise ValueError('printer mismatch')
        state = state_of(raw)
        age = age_of(raw)
        temperatures = raw.get('temperatures') or {}
        active = raw.get('state') in JOB_STATES or state in ('ERROR', 'FAILED', 'CANCELLED')
        bound = None
        if fresh(raw):
            try:
                bound = binding(raw, model)
            except READ_ERRORS:
                pass
        machine = monitor_profile.describe(raw, model, monitor_plate.settings(bound[1]) if bound else {})
        fields = [n['sensor'] for n in machine['tools']] + [x for x in ('bed','chamber')
                                                           if x in temperatures or x+'_target' in temperatures]
        temps = {key: number(temperatures.get(key), 1000, -40)
                 for kind in fields for key in (kind, kind+'_target')}
        data = dict(state=state, model=model, machine=machine, completed=raw.get('state') in ('COMPLETED','FINISH'),
                    run_id=number(raw.get('current_archive_id'), 10**12),
                    name=text(raw.get('name'), 64), fresh=fresh(raw),
                    age=number(age, 1e9, -5), temperatures=temps,
                    task=text(raw.get('current_print'), 256) if active else '',
                    progress=number(raw.get('progress')) if active else None,
                    layer=number(raw.get('layer_num'), 10**6) if active else None,
                    total_layers=number(raw.get('total_layers'), 10**6) if active else None,
                    remaining=number(raw.get('remaining_time'), 10**6) if state in ('RUNNING', 'PREPARE') else None,
                    stage=text(raw.get('stg_cur_name'), 64) if active else '',
                    camera=raw.get('ipcam') is True and fresh(raw),
                    printing=(state == 'RUNNING' and raw.get('stg_cur') in (None,0)
                              and not raw.get('awaiting_resume') and fresh(raw)),
                    controls=None, job=None, alerts=alerts(raw), slots=[])
    except READ_ERRORS as error:
        return dict(state='UNAVAILABLE', fresh=False, controls=None, job=None,
                    message=bambuddy.read_failure(error)), {}
    if state == 'OFFLINE':
        return dict(state=state, model=model, fresh=False, controls=None, job=None), {}
    try:
        data['slots'] = slot_rows(raw, model)
    except READ_ERRORS:
        pass
    try:
        if bound:
            data['job'] = current_job(raw, machine, bound)
    except READ_ERRORS:
        pass
    try:
        data['controls'] = read_controls(raw, model)
    except READ_ERRORS:
        pass
    if not fresh(raw):
        data.update(fresh=False, printing=False, controls=None, camera=False, job=None,
                    message=bambuddy.stale_message(raw, monitor=True))
    data['age'] = number(age_of(raw), 1e9, -5)
    return data, raw


def fingerprint(raw, controls):
    return (str(core.ROOT), raw.get('id'), raw.get('state'), raw.get('current_print'),
            raw.get('current_archive_id'), raw.get('current_plate_id'),
            raw.get('_adapter'), raw.get('_interlock'),
            tuple((k,controls[k]['state'],controls[k]['enabled']) for k in sorted(controls)))
