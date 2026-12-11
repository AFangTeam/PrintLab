"""Explicit shelf of prepared prints and GET-only readiness checks.

Registration is not print authorization. This module never approves, uploads,
reserves a queue slot, changes hardware, or starts a print. A caller must bind a
fresh user action and repeat readiness immediately before actual dispatch.
"""
from __future__ import annotations

import math
import re
import zipfile
import xml.etree.ElementTree as ET
from urllib.parse import quote

from . import core, bambuddy, design, native, slicer_guard, materials

REGISTRY = 'Library/Prepared/list.json'
PREPARED_STATES = {'awaiting_approval', 'approved'}


def _registry():
    value = core.read_json(core.ROOT / REGISTRY, {'schema_version': 1, 'items': []})
    if not isinstance(value, dict) or value.get('schema_version') != 1 or not isinstance(value.get('items'), list):
        raise core.WorkflowError('The prepared print list is invalid. Repair it before continuing.')
    return value


def _number(value):
    try:
        if isinstance(value, bool):
            return None
        v = float(value)
        return v if math.isfinite(v) else None
    except (ValueError, TypeError):
        return None


def slot_label(slot):
    if slot == 254:
        return 'Left main external spool'
    if slot == 255:
        return 'Right auxiliary external spool'
    if type(slot) is int and 0 <= slot < 104:
        return f'{chr(65 + slot // 4)}{slot % 4 + 1}'
    return 'Slot unverified'


def _url(pid, relative):
    return f'/api/files/{quote(pid, safe="")}/{quote(relative, safe="/")}'


def _slice_info(jd, job):
    """Use selected plate's used rows; global unused project IDs are not parts."""
    import json
    with zipfile.ZipFile(core.safe_path(jd, job['artifact'])) as z:
        root = ET.fromstring(z.read('Metadata/slice_info.config'))
        settings = json.loads(z.read('Metadata/project_settings.config'))
    plates = [p for p in root.findall('.//plate') if any(
        m.get('key') == 'index' and m.get('value') == str(job.get('plate', 1)) for m in p.findall('metadata'))]
    if len(plates) != 1:
        raise core.WorkflowError('The slice is missing a unique plate number.')
    plate = plates[0]
    meta = {m.get('key'): m.get('value') for m in plate.findall('metadata')}
    rows = [dict(f.attrib) for f in plate.findall('.//filament')]
    ids = [int(row['id']) for row in rows]
    if not rows or len(set(ids)) != len(ids) or any(i < 1 for i in ids):
        raise core.WorkflowError('The slice has missing or duplicate filament IDs.')
    for row in rows:
        row['id'] = int(row['id'])
        row['used_g'] = _number(row.get('used_g'))
        if row['used_g'] is None or row['used_g'] < 0:
            raise core.WorkflowError('Filament usage by material is missing from the slice. Remaining filament cannot be checked.')
    total = _number(meta.get('weight'))
    if total is None or total <= 0 or abs(sum(r['used_g'] for r in rows) - total) > max(.1, total * .001):
        raise core.WorkflowError('Filament usage by material differs from the plate total. Check the slice again.')
    return settings, rows, meta


def _bindings(job, rows):
    mapping = job.get('mapping', {})
    slots = mapping.get('ams_mapping', [])
    extruders = mapping.get('extruder_mapping', [])
    ids = mapping.get('project_filament_ids', list(range(1, len(slots) + 1)))
    if (not slots or len(slots) != len(extruders) or len(ids) != len(slots)
            or any(type(i) is not int or i < 1 for i in ids) or len(set(ids)) != len(ids)
            or any(type(s) is not int or s < 0 for s in slots)):
        raise core.WorkflowError('Filament and nozzle mapping is incomplete.')
    if set(ids) != {r['id'] for r in rows}:
        raise core.WorkflowError('The job filament IDs differ from the plate filament IDs.')
    by_id = {r['id']: r for r in rows}
    result = []
    for index, fid in enumerate(ids):
        row = by_id[fid]
        def mapped(key, fallback=None):
            values = mapping.get(key, [])
            return values[index] if isinstance(values, list) and index < len(values) else fallback
        result.append({'filament_id': fid, 'slot': slots[index], 'slot_label': slot_label(slots[index]),
            'extruder': extruders[index], 'required_grams': row['used_g'],
            'material': mapped('filament_types', row.get('type')),
            'series': mapped('filament_series', mapping.get('material') or row.get('type')),
            'color': mapped('filament_colours', mapping.get('color') or row.get('color')),
            'name': mapped('material_display_names', mapped('filament_series', row.get('type'))),
            'profile_id': row.get('tray_info_idx'), 'inventory_id': mapped('inventory_ids'),
            'support_only': row.get('used_for_object') == 'false' and row.get('used_for_support') == 'true'})
    return result


def _entry(pid, jid):
    pid = core.read_json(core.project_path(pid) / 'project.json')['id']
    matches = [r for r in _registry()['items'] if r.get('project_id') == pid and r.get('job_id') == jid and r.get('active', True)]
    if len(matches) != 1:
        raise core.WorkflowError('This job is missing from the prepared print list.')
    return matches[0]


def register(pid, jid, *, title=None, parts=None, note=None):
    """Explicitly publish one checked local job to the shelf, never authorize it."""
    p, jd = core.project_path(pid), core.job_path(pid, jid)
    job = core.read_json(jd / 'job.json')
    pid = core.read_json(p / 'project.json')['id']
    from . import ingest
    ingest.require_preview(p, job.get('revision'))
    if job.get('project_id') != pid or job.get('id') != jid:
        raise core.WorkflowError('Job identity does not match.')
    if job.get('state') not in PREPARED_STATES or (jd / 'dispatch.json').exists():
        raise core.WorkflowError('Only unsent, sliced jobs can be added to the prepared list.')
    if job.get('trial_only') or core.print_configuration_issues(job):
        raise core.WorkflowError('Complete the setup and create a final slice before adding this job.')
    registration_issue = None
    if core.read_json(p / 'project.json').get('current_revision') != job.get('revision'):
        # A shelf is an inventory of intended work, not a release gate. Preserve
        # a previous component's immutable package visibly, without changing the
        # project revision or inventing a valid current dispatch fingerprint.
        core.validate_3mf(jd / job['artifact'], job.get('plate', 1))
        if core.revision_files(p, job['revision']) != job['source_hashes']:
            raise core.WorkflowError('The revision source files changed. Prepare a new print package.')
        for group in ('profile_hashes', 'input_hashes'):
            for rel, expected in job.get(group, {}).items():
                if group == 'input_hashes' and not rel.startswith('Input/'):
                    raise core.WorkflowError('The slice input path is invalid.')
                if core.digest(core.safe_path(jd, rel)) != expected:
                    raise core.WorkflowError('The older print package configuration or inputs have changed.')
        if core.digest(core.safe_path(jd, job['artifact'])) != job.get('artifact_sha256'):
            raise core.WorkflowError('The older slice has changed. Prepare a new print package.')
        fingerprint = None
        registration_issue = 'This project has a newer revision. The old package was retained. Prepare and verify the print again before starting.'
    else:
        fingerprint = core.job_fingerprint(p, jd, job)
    _settings, rows, _meta = _slice_info(jd, job)
    _bindings(job, rows)
    if title is not None and (not isinstance(title, str) or not 1 <= len(title.strip()) <= 160):
        raise core.WorkflowError('Enter a short part name.')
    if parts is not None and (not isinstance(parts, list) or len(parts) > 50 or any(not isinstance(x, str) or not x.strip() or len(x) > 160 for x in parts)):
        raise core.WorkflowError('Parts list format is invalid.')
    if note is not None and (not isinstance(note, str) or len(note) > 1000):
        raise core.WorkflowError('The note is too long.')
    with core.lock('prepared-catalogue'):
        core.project_path(pid)
        data = _registry()
        prior = next((r for r in data['items'] if r.get('project_id') == pid and r.get('job_id') == jid), {})
        entry = {'project_id': pid, 'job_id': jid, 'revision': job['revision'],
                 'title': (title or prior.get('title') or core.read_json(p / 'project.json')['name']).strip(),
                 'parts': parts if parts is not None else prior.get('parts', []),
                 'note': note if note is not None else prior.get('note', ''),
                 'fingerprint': fingerprint, 'artifact_sha256': job['artifact_sha256'],
                 'registration_issue': registration_issue,
                 'created_at': prior.get('created_at') or core.now(), 'updated_at': core.now(),
                 'active': True, 'automatic_start': False, 'print_authorized': False}
        data['items'] = [r for r in data['items'] if (r.get('project_id'), r.get('job_id')) != (pid, jid)] + [entry]
        data['updated_at'] = core.now()
        core.write_json(core.ROOT / REGISTRY, data)
    return card(entry)


def card(entry):
    """Cheap shelf card. Does not claim that live conditions are ready."""
    pid, jid = entry['project_id'], entry['job_id']
    base = {k: entry.get(k) for k in ('project_id', 'job_id', 'revision', 'title', 'parts', 'note', 'created_at', 'updated_at', 'registration_issue')}
    base.update(automatic_start=False, live_checked=False, state='prepared', state_label='Checks pending', print_authorized=False)
    try:
        p, jd = core.project_path(pid), core.job_path(pid, jid)
        job = core.read_json(jd / 'job.json')
        if job.get('state') not in PREPARED_STATES or (jd / 'dispatch.json').exists():
            base.update(state=job.get('state', 'unavailable'), state_label='Submitted or archived')
        if core.read_json(p / 'project.json').get('current_revision') != job.get('revision'):
            base.update(state='stale', state_label='Revision changed. Run the checks again.')
        settings, rows, meta = _slice_info(jd, job)
        base['materials'] = _bindings(job, rows)
        base['estimates'] = {'prediction_seconds': _number(meta.get('prediction')), 'weight_grams': _number(meta.get('weight')), 'kind': 'slicer_estimate'}
        base['bed_type'] = job.get('requested_bed_type')
        base['printer_id'] = job.get('printer_id')
        base['transport'] = job.get('mapping', {}).get('transport')
        revision = job['revision']
        for key, rel in [('preview_url', f'Preview/{revision}/cover.png'), ('model_url', f'Exports/{revision}/model.glb'),
                         ('artifact_url', f'Print/{jid}/{job["artifact"]}')]:
            try:
                core.safe_path(p, rel)
                base[key] = _url(pid, rel)
            except core.WorkflowError:
                base[key] = None
    except (core.WorkflowError, ValueError, KeyError, TypeError, OSError, ET.ParseError, zipfile.BadZipFile):
        base.update(state='unavailable', state_label='File or filament records unavailable', materials=[])
    return base


def catalogue():
    data = _registry()
    return {'items': [card(r) for r in data['items'] if r.get('active', True)],
            'updated_at': data.get('updated_at'), 'automatic_start': False}


def _spool_matches(spool, tray, bound):
    if not spool or spool.get('archived_at'):
        return False
    if (str(spool.get('rgba') or '').lstrip('#').upper() != str(tray.get('tray_color') or '').lstrip('#').upper()):
        return False
    family = str(spool.get('material') or '').upper()
    live = str(tray.get('tray_type') or '').upper()
    support = bound.get('profile_id') == 'GFS05' and tray.get('tray_info_idx') == 'GFS05'
    if family != live and not (support and family in {'SUPPORT FOR PLA', 'SUPPORT FOR PLA/PETG'} and live in {'PLA', 'PLA-S'}):
        return False
    subtype = str(spool.get('subtype') or '')
    if subtype and not support and subtype.lower() not in str(tray.get('tray_sub_brands') or '').lower():
        return False
    return True


def quantity_checks(bindings, status, assignments, spools):
    """Aggregate by physical slot, then use fresh RFID % × matched label weight.

    Historical/ledger remaining grams are deliberately never used. A matched
    assignment plus exact expected material/color is needed to lend label weight
    to the currently loaded spool. This is a conservative estimate, not a scale.
    """
    trays = bambuddy.reported_trays(status)
    assigned = {}
    for a in assignments:
        if a.get('printer_id') != status.get('id'):
            continue
        key = (a.get('ams_id'), a.get('tray_id'))
        if key in assigned:
            assigned[key] = None  # Ambiguous current assignment must fail closed.
        else:
            assigned[key] = a.get('spool_id')
    spool_rows = {}
    for spool in spools:
        sid = spool.get('id')
        spool_rows[sid] = None if sid in spool_rows else spool
    grouped = {}
    for bound in bindings:
        slot = bound['slot']
        item = grouped.setdefault(slot, {**bound, 'filament_ids': [], 'required_grams': 0.0})
        item['required_grams'] += bound['required_grams']
        item['filament_ids'].append(bound['filament_id'])
        if any(item.get(k) != bound.get(k) for k in ('extruder', 'material', 'series', 'color', 'inventory_id', 'profile_id')):
            item['binding_conflict'] = True
    seen_spools = {}
    result = []
    for slot, item in grouped.items():
        tray = trays.get(slot, {})
        percent = _number(tray.get('remain'))
        if percent is None or not 0 <= percent <= 100 or materials.slot_state(tray) != 'loaded':
            percent = None
        sid = assigned.get((slot // 4, slot % 4)) if slot < 254 else None
        spool = spool_rows.get(sid)
        match = (sid is not None and (item.get('inventory_id') is None or sid == item['inventory_id'])
                 and _spool_matches(spool, tray, item) and not item.get('binding_conflict'))
        label_weight = _number(spool.get('label_weight')) if spool and match else None
        if label_weight is None or label_weight <= 0:
            label_weight = None
        estimate = percent * label_weight / 100 if percent is not None and label_weight else None
        reserve = max(10.0, item['required_grams'] * .1)
        sufficient = estimate is not None and estimate >= item['required_grams'] + reserve
        row = {k: item.get(k) for k in ('slot', 'slot_label', 'filament_ids', 'material', 'series', 'color', 'name', 'extruder')}
        row.update(required_grams=round(item['required_grams'], 2), reserve_grams=round(reserve, 2),
                   reported_remaining_percent=percent, label_weight_grams=label_weight,
                   estimated_available_grams=round(estimate, 2) if estimate is not None else None,
                   sufficient=sufficient, quantity_basis='device_percent_times_matched_spool_label' if estimate is not None else 'unknown',
                   message='Printer estimate covers the required amount and reserve.' if sufficient else 'Insufficient filament.' if estimate is not None else 'Verify the spool identity and quantity before printing.',
                   measured=False, inventory_id=sid if match else None)
        if sid is not None and match:
            if sid in seen_spools:
                row.update(sufficient=False, message='One spool is assigned to several slots. Verify the inventory assignments.')
                seen_spools[sid].update(sufficient=False, message=row['message'])
            seen_spools[sid] = row
        result.append(row)
    return result


def check(pid, jid, *, client=None, inspector=None):
    """Read-only, approval-free preflight; no optimistic or cached readiness."""
    entry = _entry(pid, jid)
    p, jd = core.project_path(pid), core.job_path(pid, jid)
    job = core.read_json(jd / 'job.json')
    checks, quantities = [], []
    fingerprint, status, inspection, bindings, settings = None, None, None, [], None
    def record(key, label, passed, good, bad):
        checks.append({'id': key, 'label': label, 'status': 'pass' if passed else 'blocked', 'message': good if passed else bad})
    def probe(key, label, fn, good, bad):
        try:
            value = fn()
            record(key, label, True, good, bad)
            return value
        except (Exception,):
            record(key, label, False, good, bad)
            return None
    def integrity():
        if job.get('project_id') != entry['project_id'] or job.get('id') != jid or job.get('state') not in PREPARED_STATES or (jd / 'dispatch.json').exists():
            raise core.WorkflowError('This job has already been sent or attempted.')
        if job.get('trial_only') or core.print_configuration_issues(job):
            raise core.WorkflowError('Setup is incomplete.')
        fp = core.job_fingerprint(p, jd, job)
        if fp != entry['fingerprint'] or job.get('artifact_sha256') != entry['artifact_sha256']:
            raise core.WorkflowError('The registered print package has changed.')
        return fp
    fingerprint = probe('files', 'Revision and print file', integrity, 'Revision, slice, configuration, and registered fingerprint match.', 'File, revision, or configuration changed, or a send was already attempted. Prepare the job again.')
    def design_check():
        result = design.check(entry['project_id'], 'release', job['revision'])
        if result.get('status') not in {'passed', 'not_configured'}:
            raise core.WorkflowError('Design release checks failed.')
        return True
    probe('design', 'Design and model checks', design_check, 'The model passed the project release checks.', 'The current model has no matching release record.')
    def file_checks():
        nonlocal settings, bindings
        # An outdated project revision still has useful immutable slice and
        # material facts. Inspect those independently of the release gate above;
        # never let that independence turn a failed fingerprint into readiness.
        artifact = core.safe_path(jd, job['artifact'])
        if core.digest(artifact) != job.get('artifact_sha256') or job.get('artifact_sha256') != entry.get('artifact_sha256'):
            raise core.WorkflowError('The registered slice has changed.')
        settings, rows, _meta = _slice_info(jd, job)
        bindings = _bindings(job, rows)
        slicer_guard.assert_safe_archive(artifact, job.get('plate', 1))
        value = (inspector or native.run_client)(jd, job, 'inspect')
        if not value or value.get('ok') is not True or value.get('executed') is not False:
            raise core.WorkflowError('Independent toolpath inspection failed.')
        return value
    inspection = probe('gcode', 'Toolpath and startup commands', file_checks, 'Toolpath, loading, and temperature commands passed inspection.', 'Toolpath, startup commands, or filament usage data failed inspection.')
    own_client = client is None
    try:
        client = client or bambuddy.Client()
        def read_status():
            value = client.get(f"printers/{job['printer_id']}/status")
            if not isinstance(value, dict):
                raise core.WorkflowError('Printer response format is invalid.')
            return value
        status = probe('connection', 'Live printer connection', read_status, 'Live printer status loaded.', 'Live printer status could not be loaded.')
        if isinstance(status, dict):
            age = bambuddy.telemetry_age(status)
            fresh = status.get('connected') is True and age is not None and -5 <= age <= 30
            record('freshness', 'Telemetry freshness', fresh, 'Printer connected. AMS data is less than 30 seconds old.', 'Printer offline, data over 30 seconds old, or timestamp unavailable.')
            record('identity', 'Target printer', status.get('id') == job.get('printer_id'), 'Printer ID matches the print package.', 'Printer ID differs from the print package.')
            record('idle', 'Printer readiness', status.get('state') in {'IDLE', 'FINISH'}, 'The printer is idle or finished the previous plate.', 'The printer is busy, paused, or reporting a fault.')
            record('diagnostics', 'Printer faults', not status.get('hms_errors'), 'No active faults reported.', 'Resolve the active printer fault before printing.')
            temps = status.get('temperatures')
            quiet = (isinstance(temps, dict) and all(k in temps for k in ('bed_target', 'nozzle_target'))
                     and all(_number(v) == 0 for k, v in temps.items() if k.endswith('_target')))
            record('heaters', 'Heating and other jobs', quiet, 'No active heating targets.', 'The printer is heating or heater status is unknown.')
            if bindings and fresh:
                def route():
                    # FINISH is conditionally usable only after later explicit plate confirmation.
                    bambuddy.verify_machine_identity(client, job)
                    bambuddy.validate_ready(status, job['mapping'], cleared_finished=True,
                                           printer_model=job.get('sliced_printer_model'))
                    bambuddy.validate_slice_route(jd, job, status)
                    bambuddy.validate_native_filaments(status, job['mapping'])
                    return True
                probe('route', 'Color, filament, and feed path', route, 'Loaded filament, color, slot, and nozzle match the slice.', 'Filament, color, or feed path differs from the slice. Check the mapping again after changing slots.')
                expected = (inspection or {}).get('inspection', {}).get('nozzleDiameters')
                actual = [_number(n.get('nozzle_diameter')) for n in status.get('nozzles', [])]
                nozzle_ok = (isinstance(expected, list) and len(expected) == len(actual) and bool(actual)
                             and all(_number(a) == _number(b) and _number(a) is not None for a, b in zip(expected, actual)))
                expected_types = (inspection or {}).get('inspection', {}).get('nozzleTypes')
                # Public inspector v1.1.33 returns diameters/flow but no metal
                # type. Require an explicit fingerprint-bound job declaration
                # in that case; never derive the expectation from live telemetry.
                bound_types = job.get('mapping', {}).get('nozzle_types')
                if expected_types is None:
                    expected_types = bound_types
                type_binding_ok = (bound_types is None or bound_types == expected_types)
                actual_types = [{'HS01': 'hardened_steel', 'SS01': 'stainless_steel'}.get(n.get('nozzle_type')) for n in status.get('nozzles', [])]
                nozzle_ok = (nozzle_ok and type_binding_ok and isinstance(expected_types, list)
                             and expected_types == actual_types and all(actual_types))
                record('nozzles', 'Nozzle specifications', nozzle_ok, 'Nozzle diameter and type match the slice.', 'Nozzle specifications are unknown or differ from the slice.')
                def quantity():
                    assignments, spools = client.get('inventory/assignments'), client.get('inventory/spools')
                    if not isinstance(assignments, list) or not isinstance(spools, list):
                        raise core.WorkflowError('Inventory response format is invalid.')
                    return quantity_checks(bindings, status, assignments, spools)
                quantities = probe('inventory', 'Loaded spool assignments', quantity, 'Loaded spool assignments found.', 'Loaded spool assignments and spool weights are unavailable.') or []
                record('quantity', 'Remaining filament', bool(quantities) and all(q['sufficient'] for q in quantities), 'Each slot has enough estimated filament, including a 10% reserve of at least 10 g.', 'Some spools have insufficient or unknown quantities. See filament details.')
            else:
                record('route', 'Color, filament, and feed path', False, '', 'Verify the print file and live data before checking the feed path.')
                record('quantity', 'Remaining filament', False, '', 'Live data is insufficient to verify remaining filament.')
            physical_plate = core.read_json(core.ROOT / 'Library/Devices/X2D/device.json', {}).get('user_confirmed', {}).get('build_plate_description')
            record('plate_type', 'Build plate type', physical_plate == job.get('requested_bed_type') == job.get('curr_bed_type'), 'The slice matches the confirmed plate type. Confirm the plate is clean.', 'The configured plate type is unconfirmed or differs from the slice.')
        def queue_check():
            rows = client.get('queue/')
            if not isinstance(rows, list) or any(r.get('status') in {'pending', 'printing'} for r in rows):
                raise core.WorkflowError('The print queue is occupied or its status is unknown.')
            return True
        probe('queue', 'Other queued jobs', queue_check, 'No other queued or active print jobs.', 'Another job is queued or active, or queue status is unavailable.')
    except Exception:
        record('device', 'Printer data', False, '', 'Printer connection unavailable. No job was sent.')
    finally:
        if own_client and client:
            client.close()
    probe('active_receipts', 'Prior submissions', lambda: (bambuddy.ensure_no_active_dispatches(jd), True)[1], 'No other active or unconfirmed submissions.', 'Resolve the other active or unconfirmed submission before sending.')
    blockers = [c for c in checks if c['status'] == 'blocked']
    transport = job.get('mapping', {}).get('transport')
    return {'project_id': entry['project_id'], 'job_id': jid, 'fingerprint': fingerprint, 'checked_at': core.now(),
            'ready': not blockers, 'checks': checks, 'blockers': blockers, 'materials': quantities,
            'transport': {'kind': transport, 'developer_mode': (status or {}).get('developer_mode'),
                          'sdcard': (status or {}).get('sdcard'),
                          'independent_dispatch_verified': False,
                          'message': 'The send adapter still needs to verify availability.'},
            'device': {k: (status or {}).get(k) for k in ('id', 'name', 'state', 'current_print')},
            'plate_confirmation_required': True, 'executed': False, 'automatic_start': False,
            'quantity_note': 'Remaining filament is estimated from the printer percentage and nominal spool weight. The estimate may lag actual use.'}
