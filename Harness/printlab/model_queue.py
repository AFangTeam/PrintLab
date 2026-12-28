"""Model-targeted Bambuddy queue route; Bambuddy owns physical readiness."""
from __future__ import annotations

import json
import math
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote

from . import core, machine_profiles

TRANSPORT = 'bambuddy_queue'
STAGED_MANUAL_START = 'staged_awaiting_manual_start'
RECONCILE_STATE = 'staged_requires_reconciliation'
DEFAULTS = {'force_color_match': True, 'manual_start': True, 'require_previous_success': False}
MIN_VERSION = (1, 4, 1)
_USED_FLAGS = ('directly_used', 'used_for_object', 'used_for_support')
_MODEL_ALIASES = {
    'A1': 'A1', 'A1 MINI': 'A1 Mini', 'A1M': 'A1 Mini',
    'P1S': 'P1S', 'P2S': 'P2S', 'X1C': 'X1C', 'X1 CARBON': 'X1C',
}


def is_queue_mapping(mapping):
    return isinstance(mapping, dict) and mapping.get('transport') == TRANSPORT


def is_queue_job(job):
    return isinstance(job, dict) and is_queue_mapping(job.get('mapping', {}))


def normalize_target_model(value):
    raw = str(value or '').strip()
    if not raw:
        return None
    return _MODEL_ALIASES.get(machine_profiles.model_id(raw))


def saved_defaults(config=None):
    raw = (config if config is not None else core.config()).get('queue', {})
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise core.WorkflowError('Runtime/config.json queue settings must be an object')
    result = {}
    for key, default in DEFAULTS.items():
        value = raw.get(key, default)
        if type(value) is not bool:
            raise core.WorkflowError(f'Queue setting {key} must be true or false')
        result[key] = value
    return result


def approve_force_color_match(value=None, config=None):
    if value is not None and type(value) is not bool:
        raise core.WorkflowError('force_color_match must be true or false')
    if value is not None:
        return value
    return saved_defaults(config)['force_color_match']


def submission_policy(job, *, manual_start=None, asap=False, require_previous_success=None,
                      stage_only=False, config=None):
    if type(asap) is not bool:
        raise core.WorkflowError('asap must be true or false')
    if type(stage_only) is not bool:
        raise core.WorkflowError('stage_only must be true or false')
    if manual_start is not None and type(manual_start) is not bool:
        raise core.WorkflowError('manual_start must be true or false')
    if require_previous_success is not None and type(require_previous_success) is not bool:
        raise core.WorkflowError('require_previous_success must be true or false')
    if stage_only and asap:
        raise core.WorkflowError('--stage-only cannot be combined with --asap')
    if stage_only and manual_start is False:
        raise core.WorkflowError('--stage-only requires manual start')
    defaults = saved_defaults(config)
    manual = defaults['manual_start'] if manual_start is None else manual_start
    if asap:
        manual = False
    if stage_only:
        manual = True
    force = job.get('force_color_match')
    if type(force) is not bool:
        raise core.WorkflowError('Queue approval must bind force_color_match')
    previous = defaults['require_previous_success'] if require_previous_success is None else require_previous_success
    return {'force_color_match': force, 'manual_start': manual,
            'require_previous_success': previous, 'asap': not manual}


def _fallback(values, slot_id):
    if isinstance(values, list) and 1 <= slot_id <= len(values) and isinstance(values[slot_id - 1], str):
        return values[slot_id - 1]
    return ''


def filament_requirements(artifact, plate=1):
    path = Path(artifact)
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            root = ET.fromstring(archive.read('Metadata/slice_info.config'))
            settings = json.loads(archive.read('Metadata/project_settings.config')) if 'Metadata/project_settings.config' in names else {}
    except (OSError, zipfile.BadZipFile, KeyError, ValueError, ET.ParseError) as exc:
        raise core.WorkflowError('Cannot read slice filament requirements') from exc
    plates = [p for p in root.findall('.//plate') if any(
        m.get('key') == 'index' and m.get('value') == str(plate) for m in p.findall('metadata'))]
    if len(plates) != 1:
        raise core.WorkflowError('Selected plate metadata is missing or ambiguous')
    types = settings.get('filament_type') if isinstance(settings, dict) else []
    colors = settings.get('filament_colour') if isinstance(settings, dict) else []
    ids = settings.get('filament_ids') if isinstance(settings, dict) else []
    rows, seen = [], set()
    for elem in plates[0].findall('./filament'):
        try:
            slot_id = int(elem.get('id'))
        except (TypeError, ValueError):
            continue
        if slot_id < 1 or slot_id in seen:
            raise core.WorkflowError('Slice filament slot IDs are missing or duplicated')
        raw = elem.get('used_g', '0')
        try:
            grams = float(raw)
        except (TypeError, ValueError):
            grams = None
        if grams is not None and (not math.isfinite(grams) or grams < 0):
            grams = None
        marked = any((elem.get(flag) or '').strip().lower() == 'true' for flag in _USED_FLAGS)
        if grams is None or grams <= 0:
            if not marked:
                continue
            grams = 0.0
        seen.add(slot_id)
        color = elem.get('color') or _fallback(colors, slot_id)
        ftype = elem.get('type') or _fallback(types, slot_id)
        idx = elem.get('tray_info_idx') or _fallback(ids, slot_id)
        rows.append({'slot_id': slot_id, 'type': ftype, 'color': color,
                     'tray_info_idx': idx, 'used_grams': round(float(grams), 1),
                     'support': (elem.get('used_for_support') or '').strip().lower() == 'true'})
    return sorted(rows, key=lambda row: row['slot_id'])


def validate_requirements(value):
    if not isinstance(value, list) or not value:
        raise core.WorkflowError('Queue job requires selected-plate filament requirements')
    result, seen = [], set()
    for row in value:
        if not isinstance(row, dict):
            raise core.WorkflowError('Queue filament requirement must be an object')
        slot = row.get('slot_id')
        if type(slot) is not int or slot < 1 or slot in seen:
            raise core.WorkflowError('Queue filament slot IDs must be unique positive integers')
        seen.add(slot)
        ftype = row.get('type')
        color = row.get('color')
        idx = row.get('tray_info_idx', '')
        grams = row.get('used_grams')
        support = row.get('support', False)
        if not isinstance(ftype, str) or not ftype.strip():
            raise core.WorkflowError('Queue filament requirement lacks a material type')
        if not isinstance(color, str) or not isinstance(idx, str):
            raise core.WorkflowError('Queue filament requirement color or variant is invalid')
        if isinstance(grams, bool) or not isinstance(grams, (int, float)) or not math.isfinite(grams) or grams < 0:
            raise core.WorkflowError('Queue filament requirement used_grams is invalid')
        if type(support) is not bool:
            raise core.WorkflowError('Queue filament support flag is invalid')
        result.append({'slot_id': slot, 'type': ftype, 'color': color,
                       'tray_info_idx': idx, 'used_grams': round(float(grams), 1), 'support': support})
    return sorted(result, key=lambda row: row['slot_id'])


def filament_overrides(requirements):
    rows = []
    for row in validate_requirements(requirements):
        item = {'slot_id': row['slot_id'], 'type': row['type'], 'color': row['color']}
        if row.get('tray_info_idx'):
            item['tray_info_idx'] = row['tray_info_idx']
        item['force_color_match'] = True
        rows.append(item)
    return rows


def queue_payload(job, library_file_id, policy):
    requirements = validate_requirements(job.get('filament_requirements'))
    target = normalize_target_model(job.get('target_model'))
    if not target:
        raise core.WorkflowError('Queue job lacks a supported target model')
    force = job.get('force_color_match')
    if type(force) is not bool:
        raise core.WorkflowError('Queue approval must bind force_color_match')
    payload = {
        'printer_id': None, 'target_model': target, 'library_file_id': library_file_id,
        'manual_start': policy['manual_start'], 'scheduled_time': None,
        'quantity': 1, 'plate_id': job.get('plate', 1), 'use_ams': True,
        'require_previous_success': policy['require_previous_success'],
        'skip_filament_check': False, 'gcode_injection': False, 'confirm_outcome': True,
    }
    if force:
        payload['filament_overrides'] = filament_overrides(requirements)
    return payload


def _normal_color(value):
    raw = str(value or '').strip().lstrip('#').upper()
    if len(raw) == 8 and raw.endswith('FF'):
        raw = raw[:6]
    return raw


def _matches(requirement, item):
    if str(requirement.get('type') or '').upper() != str(item.get('type') or '').upper():
        return False
    if _normal_color(requirement.get('color')) != _normal_color(item.get('color')):
        return False
    variant = str(requirement.get('tray_info_idx') or '').strip().upper()
    if not variant:
        return True
    return variant == str(item.get('tray_info_idx') or '').strip().upper()


def advisory(requirements, client, target_model):
    notes, loaded, inventory = [], [], []
    inventory_available = None
    try:
        loaded_raw = client.get('printers/available-filaments?model=' + quote(str(target_model), safe=''))
        if isinstance(loaded_raw, dict):
            loaded_raw = loaded_raw.get('filaments', [])
        if isinstance(loaded_raw, list):
            loaded = [row for row in loaded_raw if isinstance(row, dict)]
        else:
            notes.append('Loaded-filament response was not a list.')
    except Exception as exc:
        notes.append(f'Loaded filaments unavailable ({type(exc).__name__}).')
    try:
        stock_raw = client.get('printers/inventory-filaments')
        if not isinstance(stock_raw, dict):
            raise ValueError('inventory response is not an object')
        if stock_raw.get('inventory_available') is False:
            inventory_available = False
            notes.append('Bambuddy inventory stock is unavailable (Spoolman mode or missing permission).')
        else:
            inventory_available = True
            rows = stock_raw.get('filaments')
            inventory = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    except Exception as exc:
        notes.append(f'Inventory stock unavailable ({type(exc).__name__}).')
    slots = []
    for requirement in requirements:
        loaded_matches = [row for row in loaded if _matches(requirement, row)]
        inventory_matches = [row for row in inventory if _matches(requirement, row)]
        variant_unknown = not str(requirement.get('tray_info_idx') or '').strip()
        if loaded_matches:
            status, message = 'matched_loaded', 'Loaded on a matching printer model.'
        elif inventory_matches:
            status, message = 'matched_inventory', 'Not currently loaded; matching inventory stock exists.'
        elif variant_unknown:
            status, message = 'unmatched', 'No loaded or stocked match for type and color; variant unknown.'
        else:
            status, message = 'unmatched', 'No loaded or stocked match for type, color, and variant.'
        slots.append({'slot_id': requirement['slot_id'], 'type': requirement['type'],
                      'color': requirement['color'], 'tray_info_idx': requirement.get('tray_info_idx', ''),
                      'status': status, 'variant_unknown': variant_unknown,
                      'loaded_matches': loaded_matches, 'inventory_matches': inventory_matches,
                      'message': message})
    matched = sum(1 for slot in slots if slot['status'] in {'matched_loaded', 'matched_inventory'})
    return {'loaded': loaded, 'inventory': inventory, 'inventory_available': inventory_available,
            'slots': slots, 'notes': notes,
            'summary': f"{matched}/{len(slots)} requirements matched; loaded {len(loaded)}; inventory " +
                       ('unavailable' if inventory_available is False else 'available' if inventory_available else 'unknown') + '.'}


def check_compatible(client):
    try:
        info = client.get('system/info')
    except Exception as exc:
        raise core.WorkflowError('Cannot read Bambuddy version for model-targeted queueing') from exc
    app = info.get('app') if isinstance(info, dict) else None
    version = app.get('version') if isinstance(app, dict) else None
    match = re.match(r'^(\d+)\.(\d+)\.(\d+)', str(version or ''))
    if not match or tuple(map(int, match.groups())) < MIN_VERSION:
        required = '.'.join(map(str, MIN_VERSION))
        raise core.WorkflowError(
            f'Bambuddy {required} or newer is required for model-targeted queueing; found {version or "unknown"}')
    return version


def active_printers(client, target_model):
    try:
        rows = client.get('printers/')
    except Exception as exc:
        raise core.WorkflowError('Cannot read Bambuddy printers for model-targeted queueing') from exc
    if not isinstance(rows, list):
        raise core.WorkflowError('Bambuddy printer list is not a list')
    active = [row for row in rows if isinstance(row, dict) and row.get('is_active') is True
              and normalize_target_model(row.get('model')) == target_model]
    if not active:
        raise core.WorkflowError(f'No active Bambuddy printer matches {target_model}')
    return active


def _override_rows(rows):
    if not isinstance(rows, list):
        return None
    result = []
    for row in rows:
        if not isinstance(row, dict) or type(row.get('slot_id')) is not int:
            return None
        result.append((row['slot_id'], str(row.get('type') or ''), str(row.get('color') or ''),
                       str(row.get('tray_info_idx') or ''), row.get('force_color_match')))
    return sorted(result)


def _readback_mismatches(job, payload, remote):
    if not isinstance(remote, dict):
        return ['readback']
    mismatches = []
    def expect(key, expected, actual=None):
        actual = remote.get(key) if actual is None else actual
        if type(actual) is not type(expected) or actual != expected:
            mismatches.append(key)
    expect('library_file_id', payload['library_file_id'])
    expect('target_model', job['target_model'], normalize_target_model(remote.get('target_model')))
    expect('plate_id', payload['plate_id'])
    expect('manual_start', payload['manual_start'])
    expect('require_previous_success', payload['require_previous_success'])
    expect('use_ams', True)
    expect('skip_filament_check', False)
    expect('gcode_injection', False)
    expect('confirm_outcome', True)
    if remote.get('scheduled_time') is not None:
        mismatches.append('scheduled_time')
    printer_id = remote.get('printer_id')
    if printer_id is not None and (type(printer_id) is not int or printer_id < 1):
        mismatches.append('printer_id')
    if job.get('force_color_match'):
        if _override_rows(remote.get('filament_overrides')) != _override_rows(payload.get('filament_overrides')):
            mismatches.append('filament_overrides')
    elif remote.get('filament_overrides') not in (None, []):
        mismatches.append('filament_overrides')
    return mismatches


def preflight(pid, jid, job, approval, client, policy):
    if not is_queue_job(job):
        raise core.WorkflowError('Job is not bound to the model-targeted Bambuddy queue route')
    if job.get('printer_id') is not None:
        raise core.WorkflowError('Legacy pinned queue jobs require a fresh slice and approval under the model-targeted route')
    if job.get('trial_only') or core.print_configuration_issues(job):
        raise core.WorkflowError('Queue slice configuration is incomplete; configure then re-slice before approval')
    if job.get('state') != 'approved':
        raise core.WorkflowError('Job is not approved, or dispatch has already been attempted')
    jd = core.job_path(pid, jid)
    if (jd / 'dispatch.json').exists():
        raise core.WorkflowError('Dispatch receipt already exists; reconcile status before another attempt')
    expected = core.job_fingerprint(core.project_path(pid), jd, job)
    if (not approval or approval.get('revoked') or approval.get('plate_clear') != 'delegated_to_bambuddy'
            or approval.get('fingerprint') != expected
            or type(approval.get('force_color_match')) is not bool
            or approval.get('force_color_match') != job.get('force_color_match')
            or not str(approval.get('confirmation') or '').strip()):
        raise core.WorkflowError('Valid model-queue approval for these exact files and choices is required')
    if policy.get('force_color_match') != job.get('force_color_match'):
        raise core.WorkflowError('Queue policy does not match the approved force-color choice')
    from . import slicer_guard
    slicer_guard.assert_safe_archive(core.safe_path(jd, job['artifact']), job.get('plate', 1))
    version = check_compatible(client)
    printers = active_printers(client, job['target_model'])
    advisory_result = advisory(validate_requirements(job.get('filament_requirements')), client, job['target_model'])
    return {'bambuddy_version': version,
            'active_printers': [{'id': p.get('id'), 'name': p.get('name'), 'model': p.get('model')} for p in printers],
            'advisory': advisory_result}


def submit(pid, jid, execute=False, client_factory=None, stage_only=False, *,
           manual_start=None, asap=False, require_previous_success=None):
    p, jd = core.project_path(pid), core.job_path(pid, jid)
    job = core.read_json(jd / 'job.json')
    if not is_queue_job(job):
        raise core.WorkflowError('Job is not bound to the model-targeted Bambuddy queue route')
    with core.lock('printer'):
        job = core.read_json(jd / 'job.json')
        approval = core.read_json(jd / 'approval.json', {})
        policy = submission_policy(job, manual_start=manual_start, asap=asap,
                                   require_previous_success=require_previous_success, stage_only=stage_only)
        secret = core.read_json(core.ROOT / 'Runtime/private/bambuddy.json', {})
        if not secret.get('write_api_key'):
            raise core.WorkflowError('Bambuddy write credential is not configured; queue and file upload permission is required')
        factory = client_factory or __import__('printlab.bambuddy', fromlist=['Client']).Client
        client = factory(write=True)
        try:
            summary = preflight(pid, jid, job, approval, client, policy)
            planned = queue_payload(job, None, policy)
            if not execute:
                return {'ready': True, 'executed': False, 'job_id': jid, 'transport': TRANSPORT,
                        'target_model': job['target_model'], 'policy': policy, 'payload': planned,
                        'advisory': summary['advisory'], 'bambuddy_version': summary['bambuddy_version'],
                        'active_printers': summary['active_printers'],
                        'stage_only': bool(stage_only), 'manual_start_required': policy['manual_start']}
            receipt = {'id': __import__('uuid').uuid4().hex, 'transport': TRANSPORT, 'job_id': jid,
                       'created_at': core.now(), 'state': 'uploading', 'target_model': job['target_model'],
                       'fingerprint': approval['fingerprint'], 'policy': policy, 'payload': planned,
                       'force_color_match': job['force_color_match']}
            core.write_json(jd / 'dispatch.json', receipt)
            job.update(state='dispatching', updated_at=core.now())
            core.write_json(jd / 'job.json', job)
            try:
                with core.safe_path(jd, job['artifact']).open('rb') as handle:
                    uploaded = client.post('library/files', files={
                        'file': (jid + '.gcode.3mf', handle, 'application/octet-stream')})
                file_id = uploaded.get('id') if isinstance(uploaded, dict) else None
                if type(file_id) is not int or file_id < 1:
                    raise core.WorkflowError('Upload response has no library file ID')
                receipt.update(state='uploaded', library_file_id=file_id)
                core.write_json(jd / 'dispatch.json', receipt)
                payload = queue_payload(job, file_id, policy)
                receipt['payload'] = payload
                core.write_json(jd / 'dispatch.json', receipt)
                item = client.post('queue/', json=payload)
                queue_id = item.get('id') if isinstance(item, dict) else None
                if type(queue_id) is not int or queue_id < 1:
                    raise core.WorkflowError('Queue response has no queue item ID')
                receipt.update(state='queued', queue_id=queue_id)
                core.write_json(jd / 'dispatch.json', receipt)
                remote = client.get(f'queue/{queue_id}')
                if not isinstance(remote, dict) or remote.get('id') != queue_id:
                    raise core.WorkflowError('Queue readback identified a different item')
                mismatches = _readback_mismatches(job, payload, remote)
                if mismatches:
                    raise core.WorkflowError(
                        'Queue readback differs from the approved task (' + ', '.join(mismatches) +
                        '); reconcile in Bambuddy before any further action')
                stamp = core.now()
                manual = policy['manual_start']
                if manual:
                    receipt.update(state=STAGED_MANUAL_START, manual_start_required=True,
                                   staged_at=stamp, updated_at=stamp)
                else:
                    receipt.update(state='submitted', manual_start_required=False, updated_at=stamp)
                    receipt.pop('staged_at', None)
                core.write_json(jd / 'dispatch.json', receipt)
                job.update(state=receipt['state'], queue_id=queue_id, updated_at=stamp)
                core.write_json(jd / 'job.json', job)
                return reconcile(pid, jid, client=client)
            except Exception as exc:
                stamp = core.now()
                receipt.update(state='unknown', error_type=type(exc).__name__, error=str(exc), updated_at=stamp)
                core.write_json(jd / 'dispatch.json', receipt)
                job.update(state='dispatch_unknown', updated_at=stamp)
                core.write_json(jd / 'job.json', job)
                raise core.WorkflowError(
                    'Queue dispatch outcome requires reconciliation; no retry was sent. Inspect dispatch.json and the Bambuddy queue.') from exc
        finally:
            client.close()


def reconcile(pid, jid, client=None):
    p, jd = core.project_path(pid), core.job_path(pid, jid)
    job = core.read_json(jd / 'job.json', {})
    receipt = core.read_json(jd / 'dispatch.json', {})
    if not is_queue_job(job):
        raise core.WorkflowError('Job is not bound to the model-targeted Bambuddy queue route')
    if job.get('printer_id') is not None or not normalize_target_model(job.get('target_model')):
        raise core.WorkflowError('Legacy pinned queue jobs require a fresh slice and approval under the model-targeted route')
    if job.get('bambuddy_url') != core.config().get('bambuddy_url'):
        raise core.WorkflowError('Service endpoint changed; cannot reconcile this receipt against another service')
    queue_id = receipt.get('queue_id')
    if type(queue_id) is not int or queue_id < 1:
        return {'state': 'unknown', 'message': 'No queue ID available; manually inspect Bambuddy before retrying',
                'receipt': receipt, 'job': job}
    own = client is None
    if own:
        from .bambuddy import Client
        client = Client()
    try:
        remote = client.get(f'queue/{queue_id}')
        if not isinstance(remote, dict) or remote.get('id') != queue_id:
            raise core.WorkflowError('Remote queue item identity differs from the durable dispatch receipt')
        payload = receipt.get('payload')
        if (not isinstance(payload, dict)
                or payload.get('library_file_id') != receipt.get('library_file_id')):
            raise core.WorkflowError('Durable queue receipt lacks its approved payload')
        mismatches = _readback_mismatches(job, payload, remote)
        printer_id = remote.get('printer_id')
        if printer_id is not None and (type(printer_id) is not int or printer_id < 1):
            mismatches.append('printer_id')
            printer_id = None
        live, device_error, age, stale = None, None, None, True
        if printer_id is not None:
            try:
                from .bambuddy import telemetry_age
                live = client.get(f'printers/{printer_id}/status')
                if not isinstance(live, dict):
                    raise ValueError('printer status is not an object')
                age = telemetry_age(live)
                stale = live.get('connected') is not True or age is None or age > 60
            except Exception as exc:
                device_error = type(exc).__name__
                live, stale = None, True
        expected_names = {jid, jid + '.gcode', jid + '.gcode.3mf'}
        matching = bool(live and live.get('current_print') in expected_names)
        fresh = bool(live and not stale)
        status = remote.get('status')
        expected_manual = payload.get('manual_start') is True
        actual_manual = remote.get('manual_start') is True
        if status == 'pending':
            if actual_manual and expected_manual:
                mapped = (STAGED_MANUAL_START if not mismatches and receipt.get('state') == STAGED_MANUAL_START
                          else RECONCILE_STATE)
            elif not actual_manual and not expected_manual:
                mapped = 'submitted' if not mismatches else 'dispatch_unknown'
            else:
                mapped = RECONCILE_STATE
        else:
            mapped = {'printing': 'printing', 'completed': 'awaiting_physical_review',
                      'failed': 'failed', 'cancelled': 'cancelled', 'skipped': 'cancelled'}.get(status, 'dispatch_unknown')
        if mismatches:
            message = '队列项与已批准记录不一致；请在 Bambuddy 核对，不会重复发送'
        elif mapped == STAGED_MANUAL_START:
            message = '已加入队列，等待你在 Bambuddy 手动启动'
        elif status == 'pending' and remote.get('waiting_reason'):
            message = f"已在队列等待 Bambuddy 调度：{remote.get('waiting_reason')}"
        elif mapped == 'submitted':
            message = '已加入队列，等待 Bambuddy 调度'
        elif mapped == 'printing':
            message = '队列与设备读回打印中；首层与实物仍需检查'
        elif mapped == 'awaiting_physical_review':
            message = '队列读回已完成，等待实物检查'
        elif mapped == 'failed':
            message = '队列报告失败；核对 Bambuddy 与任务记录，不会重复发送'
        elif mapped == 'cancelled':
            message = '队列项已取消或跳过'
        else:
            message = '队列状态待核对；不会重复发送'
        stamp = core.now()
        observation = {'observed_at': stamp, 'method': 'queue_item_id', 'queue': remote,
                       'printer_id': printer_id, 'waiting_reason': remote.get('waiting_reason'),
                       'filament_short': remote.get('filament_short'),
                       'readback_mismatches': mismatches, 'device_error': device_error,
                       'telemetry_age_seconds': age, 'stale': stale, 'physical_acceptance_verified': False,
                       'device': ({'id': live.get('id'), 'connected': live.get('connected'), 'state': live.get('state'),
                                   'current_print': live.get('current_print'), 'progress': live.get('progress')}
                                  if live else None)}
        core.write_json(jd / 'observation.json', observation)
        job.update(state=mapped, queue_id=queue_id, assigned_printer_id=printer_id,
                   last_reconciled_at=stamp, updated_at=stamp, receipt_conflict=bool(mismatches),
                   reconciliation={'state': 'conflict' if mismatches else ('stale' if live and stale else 'current'),
                                   'observed_at': stamp, 'last_success_at': stamp,
                                   'queue_state': status, 'printer_id': printer_id,
                                   'waiting_reason': remote.get('waiting_reason'),
                                   'filament_short': remote.get('filament_short'),
                                   'matches': not mismatches, 'mismatches': mismatches, 'message': message})
        core.write_json(jd / 'job.json', job)
        project = core.read_json(p / 'project.json')
        project_state = 'needs_changes' if mapped == 'failed' else mapped
        from .native import _is_current_attempt
        if project_state in {'printing', 'awaiting_physical_review', 'needs_changes'} and _is_current_attempt(p, job):
            project.update(status=project_state, updated_at=stamp)
            core.write_json(p / 'project.json', project)
        result = {'job': job, 'queue_state': status,
                  'device_state': live.get('state') if live else None,
                  'connected': live.get('connected') if live else None,
                  'matching_task': matching, 'fresh': fresh,
                  'queue_id': queue_id, 'printer_id': printer_id,
                  'waiting_reason': remote.get('waiting_reason'),
                  'filament_short': remote.get('filament_short'),
                  'matches': not mismatches, 'mismatches': mismatches,
                  'manual_start_required': expected_manual,
                  'staged': mapped == STAGED_MANUAL_START, 'message': message}
        if mapped == STAGED_MANUAL_START:
            result.update(stage_only=True)
        return result
    finally:
        if own:
            client.close()
