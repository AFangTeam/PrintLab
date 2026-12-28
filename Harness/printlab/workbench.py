"""Session-independent prepared-print control. No scheduling or automatic retries."""
from __future__ import annotations
import datetime as dt
import hashlib
import re
import secrets
import threading
from . import core, prepared, confirmation, bambuddy, model_queue

TTL = 120
TERMINAL = {'blocked', 'observed', 'submitted', 'unknown', 'failed', 'cancelled'}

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
                    message='服务曾重启；发送结果需核对，不会重发' if op['state'] == 'dispatching' else '核验被服务重启中断，未发送；可重新核验',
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
            return {'available': False, 'kind': kind, 'message': '官方 Studio 独立发送脚本尚未验证，当前只能保存和核验待打印件'}
    # Unknown transports fail closed.
    return {'available': False, 'kind': kind, 'message': '这个打印包尚未准备独立发送通道'}

def check(pid, jid, *, owner=None):
    if owner:
        with core.lock('workbench-start'):
            return _check(pid, jid, owner)
    return _check(pid, jid, None)

def _check(pid, jid, owner):
    result = prepared.check(pid, jid)
    transport = capability(result)
    result['transport'].update(transport)
    result['checks'].append({'id': 'sender', 'label': '独立发送通道',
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
        raise core.WorkflowError('操作编号无效')
    return _base() / 'operations' / (opid + '.json')

def _public(value):
    return {k: v for k, v in value.items() if k not in {'owner', 'request_id'}}

def operation(opid, owner):
    value = core.read_json(_operation_path(opid))
    if not value:
        raise core.WorkflowError('没有找到工作台打印操作')
    return _public(value)

def reconcile_operation(opid, owner):
    """Read device and Bambuddy evidence only; never retry a send or clear an unknown by guess."""
    path = _operation_path(opid)
    with core.lock('workbench-start'):
        op = core.read_json(path)
        if not op:
            raise core.WorkflowError('没有找到工作台打印操作')
        if op.get('state') not in {'unknown', 'submitted', 'observed'}:
            return _public(op)
        jd = core.job_path(op['project_id'], op['job_id'])
        job = core.read_json(jd / 'job.json', {})
        queue_route = model_queue.is_queue_mapping(job.get('mapping', {}))
        if (jd / 'dispatch.json').exists():
            try:
                observed = bambuddy.reconcile(op['project_id'], op['job_id'])
                op['observation'] = {'matching_task': observed.get('matching_task'),
                    'fresh': observed.get('fresh'), 'device_state': observed.get('device_state'),
                    'queue_state': observed.get('queue_state'),
                    'job_state': observed.get('job', {}).get('state'),
                    'assigned_printer': observed.get('printer_id'),
                    'waiting_reason': observed.get('waiting_reason'),
                    'filament_short': observed.get('filament_short')}
                if queue_route:
                    state = observed.get('job', {}).get('state')
                    op['queue_state'] = state
                    if state == 'awaiting_physical_review':
                        op.update(state='observed', message='Bambuddy 队列报告打印完成；请检查实物')
                    elif state == 'failed':
                        op.update(state='failed', message='Bambuddy 队列报告打印失败；请查看原队列记录')
                    elif state == 'cancelled':
                        op.update(state='cancelled', message='Bambuddy 队列项目已取消；不会自动重新入队')
                    elif state == bambuddy.STAGED_MANUAL_START:
                        op['message'] = '已在 Bambuddy 队列暂存，等待在 Bambuddy 手动启动'
                    elif state == 'printing':
                        op['message'] = 'Bambuddy 报告队列任务打印中；请核对实际设备'
                    elif state == 'submitted':
                        waiting = observed.get('waiting_reason')
                        op['message'] = ('已排入 Bambuddy 队列，等待调度' +
                                         (f'（{waiting}）' if waiting else ''))
                    else:
                        op['message'] = '已加入 Bambuddy 队列；状态待核对，不会重复入队'
                elif observed.get('matching_task') and observed.get('fresh'):
                    op.update(state='observed', message='设备已读回匹配任务；首层与实物仍需检查')
                else:
                    op['message'] = '尚未匹配到这次任务，保留原记录；不会重复发送'
            except Exception:
                op['message'] = '暂时无法核对队列或设备，保留原记录；不会重复发送'
        op['updated_at'] = core.now()
        core.write_json(path, op)
        return _public(op)

def start(pid, jid, *, owner, check_token, plate_clear=None, request_id, launch=None,
          manual_start=None, asap=False, require_previous_success=None):
    if not re.fullmatch(r'[a-zA-Z0-9_-]{20,100}', check_token or '') or not re.fullmatch(r'[a-fA-F0-9-]{32,36}', request_id or ''):
        raise core.WorkflowError('确认信息无效，请重新核验')
    try:
        jd = core.job_path(pid, jid)
        job = core.read_json(jd / 'job.json', {})
    except core.WorkflowError:
        job = {}
    queue_route = model_queue.is_queue_mapping(job.get('mapping', {}))
    if not queue_route and plate_clear is not True:
        raise core.WorkflowError('请先确认本次打印板已清洁并空置')
    scheduling = model_queue.submission_policy(
        job, manual_start=manual_start, asap=asap,
        require_previous_success=require_previous_success) if queue_route else None
    token_path = _base() / 'checks' / (hashlib.sha256(check_token.encode()).hexdigest() + '.json')
    with core.lock('workbench-start'):
        for file in (_base() / 'operations').glob('*.json'):
            op = core.read_json(file)
            if op.get('owner') == owner and op.get('request_id') == request_id:
                if (op['project_id'], op['job_id']) != (pid, jid):
                    raise core.WorkflowError('此确认已绑定另一任务')
                return _public(op)
            same_job = (op.get('project_id'), op.get('job_id')) == (pid, jid)
            if queue_route and not same_job:
                continue
            if op.get('state') not in TERMINAL or op.get('state') == 'unknown':
                raise core.WorkflowError('已有发送正在处理或结果不明，请先核对结果，不能重复发送')
        ticket = core.read_json(token_path)
        if (not ticket or ticket.get('owner') != owner or ticket.get('consumed')
                or (ticket.get('project_id'), ticket.get('job_id')) != (pid, jid)
                or not 0 <= _stamp_age(ticket.get('created_at')) <= TTL):
            raise core.WorkflowError('核验已过期或已使用，请重新核验')
        ticket['consumed'] = True
        core.write_json(token_path, ticket)
        op = {'id': secrets.token_hex(16), 'project_id': pid, 'job_id': jid, 'owner': owner,
              'request_id': request_id, 'created_at': core.now(), 'confirmed_at': core.now(),
              'fingerprint': ticket['fingerprint'], 'state': 'checking', 'executed': False,
              'message': '正在再次核验队列与文件，尚未发送'}
        if queue_route:
            op.update(queue_route=True, scheduling=scheduling,
                      manual_start=scheduling['manual_start'], asap=scheduling['asap'],
                      require_previous_success=scheduling['require_previous_success'])
        core.write_json(_operation_path(op['id']), op)
    try:
        (launch or _launch)(op)
    except Exception:
        op.update(state='blocked', message='后台执行器未启动，未发送；请重新核验', updated_at=core.now())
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
            op.update(state='blocked', message='设备、材料、文件或发送能力已变化，请重新核验；未发送', checks=result['checks'])
            return
        queue_route = result.get('transport', {}).get('kind') == 'bambuddy_queue'
        if not queue_route and not 0 <= _stamp_age(op['confirmed_at']) <= TTL:
            op.update(state='blocked', message='清板确认已过期，请重新核验；未发送')
            return
        if queue_route:
            event = confirmation.record(pid, jid, {'print_authorized': True},
                '确认打印此配件并提交 Bambuddy 模型队列',
                'PrintLab 工作台 / 操作 ' + op['id'], confirmed_at=op['confirmed_at'])
        else:
            event = confirmation.record(pid, jid, {'print_authorized': True, 'plate_clear': True},
                '打印板已清洁并空置，确认打印此配件', 'PrintLab 工作台 / 操作 ' + op['id'],
                confirmed_at=op['confirmed_at'])
        core.approve(pid, jid, confirmation_event_id=event['id'])
        op.update(state='dispatching', message='正在提交 Bambuddy 模型队列；尚未确认队列状态')
        core.write_json(path, op)
        from . import studio_bridge
        try:
            if queue_route:
                from . import queue_sender
                result = queue_sender.dispatch(pid, jid, manual_start=op.get('manual_start'),
                    asap=op.get('asap', False), require_previous_success=op.get('require_previous_success'))
            elif result['transport'].get('kind') == 'bambu_native':
                from . import native_sender
                result = native_sender.dispatch(pid, jid)
            else:
                result = studio_bridge.dispatch(pid, jid)
        except studio_bridge.BeforeSendError:
            op.update(state='blocked', executed=False, message='发送准备未通过，已确认未发起发送；可重新核验')
            return
        if result.get('command_sent') is not True:
            raise core.WorkflowError('发送执行器未证实已发起发送')
        if queue_route:
            op.update(state='submitted', executed=False, result=result,
                      message='已加入 Bambuddy 队列；正在读回队列项')
            core.write_json(path, op)
            try:
                observed = bambuddy.reconcile(pid, jid)
                op['observation'] = {'matching_task': observed.get('matching_task'),
                    'fresh': observed.get('fresh'), 'device_state': observed.get('device_state'),
                    'queue_state': observed.get('queue_state'),
                    'job_state': observed.get('job', {}).get('state'),
                    'assigned_printer': observed.get('printer_id'),
                    'waiting_reason': observed.get('waiting_reason'),
                    'filament_short': observed.get('filament_short')}
                op['queue_state'] = observed.get('job', {}).get('state')
                state = op['queue_state']
                if state == bambuddy.STAGED_MANUAL_START:
                    op['message'] = '已在 Bambuddy 队列暂存，等待在 Bambuddy 手动启动'
                elif state == 'submitted':
                    waiting = observed.get('waiting_reason')
                    op['message'] = ('已排入 Bambuddy 队列，等待调度' +
                                     (f'（{waiting}）' if waiting else ''))
                elif state == 'printing':
                    op['message'] = 'Bambuddy 报告队列任务打印中；请核对实际设备'
                elif state == 'awaiting_physical_review':
                    op.update(state='observed', message='Bambuddy 队列报告打印完成；请检查实物')
                elif state == 'failed':
                    op.update(state='failed', message='Bambuddy 队列报告打印失败；请查看原队列记录')
                elif state == 'cancelled':
                    op.update(state='cancelled', message='Bambuddy 队列项目已取消；不会自动重新入队')
                else:
                    op['message'] = '已加入 Bambuddy 队列；状态待核对，不会重复入队'
            except Exception:
                op['message'] = '已加入 Bambuddy 队列，但暂时无法读回状态；不会重复发送'
        else:
            op.update(state='submitted', executed=result.get('executed', False), message='发送操作已结束，等待设备读回', result=result)
            observed = bambuddy.reconcile(pid, jid)
            op['observation'] = {k: observed.get(k) for k in ('matching_task', 'fresh', 'device_state')}
            if observed.get('matching_task') and observed.get('fresh'):
                op.update(state='observed', message='设备已读回匹配任务；首层与实物仍需检查')
            if op['state'] != 'observed':
                op['message'] = '已发起发送，尚未匹配到设备任务；不会重复发送'
    except Exception:
        try:
            dispatched_file = (core.job_path(pid, jid) / 'dispatch.json').exists()
        except core.WorkflowError:
            dispatched_file = False
        dispatched = op.get('state') in {'dispatching', 'submitted', 'observed'} or dispatched_file
        op.update(state='unknown' if dispatched else 'blocked', executed=False,
            message='发送结果需要核对，不会自动重发' if dispatched else '核验或准备未通过，未发送；请查看任务记录')
    finally:
        op['updated_at'] = core.now()
        core.write_json(path, op)
