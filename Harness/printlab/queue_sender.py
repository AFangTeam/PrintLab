"""Workbench access to the existing single-dispatch Bambuddy queue adapter."""
from . import bambuddy, core, dispatch_plan


def capability(report):
    blockers = []
    pid, jid = report.get('project_id'), report.get('job_id')
    if not pid or not jid:
        return {'available': False, 'kind': 'bambuddy_queue', 'message': 'Select a prepared job bound to a specific printer.'}
    job = core.read_json(core.job_path(pid, jid) / 'job.json')
    blockers.extend(dispatch_plan.queue_adapter_issues(
        job.get('sliced_printer_model'), job.get('mapping', {}).get('use_ams')))
    if job.get('mapping', {}).get('transport') != 'bambuddy_queue':
        blockers.append('Bind this job to the Bambuddy queue.')
    if report.get('device', {}).get('state') != 'IDLE':
        blockers.append('The queue requires an IDLE printer. Check the previous plate and printer status.')
    if report.get('transport', {}).get('sdcard') is not True:
        blockers.append('The printer did not report usable storage. Check that it can receive the file.')
    secret = core.read_json(core.ROOT / 'Runtime/private/bambuddy.json', {})
    if not secret.get('write_api_key'):
        blockers.append('Configure Bambuddy credentials with file, queue, and start permissions.')
    return {'available': not blockers, 'kind': 'bambuddy_queue', 'blockers': blockers,
            'message': ' '.join(blockers) if blockers else 'The Bambuddy queue can attempt to send this job. Verify acceptance on the printer.',
            'independent_dispatch_verified': False,
            'limitations': ['Printer acceptance depends on firmware and current connection permissions.', 'Verify uncertain submission results before retrying.', 'Start a job only after its checks pass.']}


def dispatch(pid, jid):
    # This reuses approval, file binding, durable upload/start receipts and the printer lock.
    # An exception after any attempted write is handled as uncertain by the workbench.
    receipt_path = core.job_path(pid, jid) / 'dispatch.json'
    try:
        result = bambuddy.submit(pid, jid, execute=True)
    except Exception as exc:
        if not receipt_path.exists():
            from .studio_bridge import BeforeSendError
            raise BeforeSendError(str(exc)) from exc
        raise
    receipt = core.read_json(receipt_path, {})
    return {'command_sent': bool(receipt.get('start_requested_at')), 'executed': False,
            'transport': 'bambuddy_queue', 'queue_id': receipt.get('queue_id'),
            'printer_accepted': result.get('matching_task') is True and result.get('fresh') is True}
