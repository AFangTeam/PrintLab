"""Session-independent prepared-print control. No scheduling or automatic retries."""
from __future__ import annotations
import datetime as dt
import hashlib
import re
import secrets
import threading
from . import core, prepared, confirmation, bambuddy

TTL = 120
TERMINAL = {'blocked', 'observed', 'submitted', 'unknown'}

def _base():
    return core.ROOT / 'Runtime/workbench'

def _stamp_age(stamp):
    try:
        return (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(stamp)).total_seconds()
    except (TypeError, ValueError):
        return float('inf')

def recover_operations():
    """On service boot, never resume a worker or replay an external action."""
    with core.lock('workbench-start'):
        for path in (_base() / 'operations').glob('*.json'):
            op = core.read_json(path)
            if op.get('state') in {'checking', 'dispatching'}:
                op.update(state='unknown' if op['state'] == 'dispatching' else 'blocked',
                    message='Service restarted. Verify the submission result before retrying.' if op['state'] == 'dispatching' else 'The service restarted during checks. The job is unsent. You can run the checks again.',
                    updated_at=core.now())
                core.write_json(path, op)

def latest_operation(pid, jid):
    rows = [core.read_json(f) for f in (_base() / 'operations').glob('*.json')]
    rows = [x for x in rows if (x.get('project_id'), x.get('job_id')) == (pid, jid)]
    return _public(max(rows, key=lambda x: x['created_at'])) if rows else None

def capability(report):
    kind = report.get('transport', {}).get('kind')
    if kind == 'bambuddy_queue':
        from . import queue_sender
        return queue_sender.capability(report)
    if kind == 'bambu_native':
        from . import native_sender
        return native_sender.capability(report)
    if kind == 'bambu_studio':
        try:
            from . import studio_bridge
            result = studio_bridge.capability(report.get('project_id'), report.get('job_id'))
            result.pop('observation', None)
            return result
        except (ImportError, AttributeError):
            return {'available': False, 'kind': kind, 'message': 'Bambu Studio sending is unverified. Prepared jobs can be saved and checked.'}
    # Unknown transports fail closed.
    return {'available': False, 'kind': kind, 'message': 'This print package has no configured send route.'}

def check(pid, jid, *, owner=None):
    if owner:
        with core.lock('workbench-start'):
            return _check(pid, jid, owner)
    return _check(pid, jid, None)

def _check(pid, jid, owner):
    result = prepared.check(pid, jid)
    transport = capability(result)
    result['transport'].update(transport)
    result['checks'].append({'id': 'sender', 'label': 'Send route',
        'status': 'pass' if transport.get('available') is True else 'blocked', 'message': transport['message']})
    result['blockers'] = [x for x in result['checks'] if x['status'] == 'blocked']
    result['ready'] = not result['blockers']
    if result['ready'] and owner:
        token = secrets.token_urlsafe(32)
        expires = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=TTL)
        ticket = {'project_id': result['project_id'], 'job_id': jid, 'fingerprint': result['fingerprint'],
                  'created_at': core.now(), 'owner': owner, 'consumed': False}
        core.write_json(_base() / 'checks' / (hashlib.sha256(token.encode()).hexdigest() + '.json'), ticket)
        result.update(check_token=token, expires_at=expires.isoformat())
    return result

def _operation_path(opid):
    if not re.fullmatch(r'[a-f0-9]{32}', opid):
        raise core.WorkflowError('Invalid operation ID.')
    return _base() / 'operations' / (opid + '.json')

def _public(value):
    return {k: v for k, v in value.items() if k not in {'owner', 'request_id'}}

def operation(opid, owner):
    value = core.read_json(_operation_path(opid))
    if not value:
        raise core.WorkflowError('Workbench print operation not found.')
    return _public(value)

def reconcile_operation(opid, owner):
    """Read device evidence only; never retry a send or clear an unknown by guess."""
    path = _operation_path(opid)
    with core.lock('workbench-start'):
        op = core.read_json(path)
        if not op:
            raise core.WorkflowError('Workbench print operation not found.')
        if op.get('state') not in {'unknown', 'submitted', 'observed'}:
            return _public(op)
        jd = core.job_path(op['project_id'], op['job_id'])
        if (jd / 'dispatch.json').exists():
            try:
                observed = bambuddy.reconcile(op['project_id'], op['job_id'])
                op['observation'] = {k: observed.get(k) for k in ('matching_task', 'fresh', 'device_state')}
                if observed.get('matching_task') and observed.get('fresh'):
                    op.update(state='observed', message='Matching job found on the printer. Check the first layer and inspect the finished part.')
                else:
                    op['message'] = 'The printer has yet to report a matching job. The original submission record is retained.'
            except Exception:
                op['message'] = 'Printer verification is unavailable. The original submission record is retained.'
        op['updated_at'] = core.now()
        core.write_json(path, op)
        return _public(op)

def start(pid, jid, *, owner, check_token, plate_clear, request_id, launch=None):
    if plate_clear is not True:
        raise core.WorkflowError('Confirm the build plate is clean and clear for this print.')
    if not re.fullmatch(r'[a-zA-Z0-9_-]{20,100}', check_token or '') or not re.fullmatch(r'[a-fA-F0-9-]{32,36}', request_id or ''):
        raise core.WorkflowError('Confirmation is invalid. Run the checks again.')
    token_path = _base() / 'checks' / (hashlib.sha256(check_token.encode()).hexdigest() + '.json')
    with core.lock('workbench-start'):
        for file in (_base() / 'operations').glob('*.json'):
            op = core.read_json(file)
            if op.get('owner') == owner and op.get('request_id') == request_id:
                if (op['project_id'], op['job_id']) != (pid, jid):
                    raise core.WorkflowError('This confirmation belongs to another job.')
                return _public(op)
            if op.get('state') not in TERMINAL or op.get('state') == 'unknown':
                raise core.WorkflowError('A submission is active or its outcome is unknown. Verify the result before retrying.')
        ticket = core.read_json(token_path)
        if (not ticket or ticket.get('owner') != owner or ticket.get('consumed')
                or (ticket.get('project_id'), ticket.get('job_id')) != (pid, jid)
                or not 0 <= _stamp_age(ticket.get('created_at')) <= TTL):
            raise core.WorkflowError('Checks have expired or were already used. Run the checks again.')
        ticket['consumed'] = True
        core.write_json(token_path, ticket)
        op = {'id': secrets.token_hex(16), 'project_id': pid, 'job_id': jid, 'owner': owner,
              'request_id': request_id, 'created_at': core.now(), 'confirmed_at': core.now(),
              'fingerprint': ticket['fingerprint'], 'state': 'checking', 'executed': False,
              'message': 'Rechecking printer and filament before sending.'}
        core.write_json(_operation_path(op['id']), op)
    try:
        (launch or _launch)(op)
    except Exception:
        op.update(state='blocked', message='The worker could not start. The job is unsent. Run the checks again.', updated_at=core.now())
        core.write_json(_operation_path(op['id']), op)
    return _public(op)

def _launch(op):
    threading.Thread(target=_run, args=(op,), daemon=True, name='printlab-workbench-send').start()

def _run(op):
    path = _operation_path(op['id'])
    pid, jid = op['project_id'], op['job_id']
    try:
        result = check(pid, jid)
        if not result['ready'] or result['fingerprint'] != op['fingerprint']:
            op.update(state='blocked', message='Printer, filament, file, or send capability changed. The job is unsent. Run the checks again.', checks=result['checks'])
            return
        if not 0 <= _stamp_age(op['confirmed_at']) <= TTL:
            op.update(state='blocked', message='The clear-plate confirmation expired. The job is unsent. Run the checks again.')
            return
        event = confirmation.record(pid, jid, {'print_authorized': True, 'plate_clear': True},
            'I confirm the build plate is clean and clear for this print.', 'PrintLab Workbench / Operation ' + op['id'], confirmed_at=op['confirmed_at'])
        core.approve(pid, jid, confirmation_event_id=event['id'])
        op.update(state='dispatching', message='Sending through the configured route. Awaiting printer confirmation.')
        core.write_json(path, op)
        from . import studio_bridge
        try:
            if result['transport'].get('kind') == 'bambuddy_queue':
                from . import queue_sender
                result = queue_sender.dispatch(pid, jid)
            elif result['transport'].get('kind') == 'bambu_native':
                from . import native_sender
                result = native_sender.dispatch(pid, jid)
            else:
                result = studio_bridge.dispatch(pid, jid)
        except studio_bridge.BeforeSendError:
            op.update(state='blocked', executed=False, message='Print preparation failed. The job is unsent. You can run the checks again.')
            return
        if result.get('command_sent') is not True:
            raise core.WorkflowError('The sender could not confirm submission.')
        op.update(state='submitted', executed=result.get('executed', False), message='Submission finished. Awaiting printer confirmation.', result=result)
        observed = bambuddy.reconcile(pid, jid)
        op['observation'] = {k: observed.get(k) for k in ('matching_task', 'fresh', 'device_state')}
        if observed.get('matching_task') and observed.get('fresh'):
            op.update(state='observed', message='Matching job found on the printer. Check the first layer and inspect the finished part.')
        # Dispatch receipts alone never prove physical extrusion.
        if op['state'] != 'observed':
            op['message'] = 'The job was submitted. Verify the matching printer job before retrying.'
    except Exception:
        dispatched = op.get('state') in {'dispatching', 'submitted', 'observed'} or (core.job_path(pid, jid) / 'dispatch.json').exists()
        op.update(state='unknown' if dispatched else 'blocked', executed=False,
            message='Verify the submission result before retrying.' if dispatched else 'Checks or preparation failed. The job is unsent. Review the job record.')
    finally:
        op['updated_at'] = core.now()
        core.write_json(path, op)
