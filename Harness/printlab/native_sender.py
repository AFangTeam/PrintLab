"""Workbench access to the approved X2D native eMMC dispatch adapter."""
from pathlib import Path
from . import core, native


def capability(report):
    blockers = []
    pid, jid = report.get('project_id'), report.get('job_id')
    if not pid or not jid:
        return {'available': False, 'kind': 'bambu_native', 'message': 'Select a prepared job bound to a specific printer.'}
    job = core.read_json(core.job_path(pid, jid) / 'job.json', {})
    if job.get('mapping', {}).get('transport') != 'bambu_native':
        blockers.append('Bind this job to the native eMMC route (bambu_native).')
    from .machine_profiles import model_id
    if model_id(job.get('sliced_printer_model')) != 'X2D':
        blockers.append('Native workbench dispatch is limited to an explicitly identified X2D')
    dev_mode = report.get('transport', {}).get('developer_mode')
    if dev_mode is not True:
        blockers.append('The native route requires the printer to report Developer Mode as enabled.')
    device_state = report.get('device', {}).get('state')
    if device_state not in {'IDLE', 'FINISH'}:
        blockers.append(f'The native route requires IDLE or FINISH with a clear plate (current state: {device_state or "unknown"}).')
    if any(c.get('id') == 'diagnostics' and c.get('status') == 'blocked' for c in report.get('checks', [])):
        blockers.append('Resolve active HMS alerts before sending a print.')
    client_path = core.ROOT / 'Harness/native-client.mjs'
    toolchain = core.read_json(core.ROOT / 'Harness/native-toolchain.json', {})
    node_path = toolchain.get('node', {}).get('path')
    helper_path = toolchain.get('helper_path')
    if not client_path.is_file() or not toolchain:
        blockers.append('The native adapter or toolchain lock is missing.')
    elif not node_path or not Path(node_path).is_file():
        blockers.append('The locked Node runtime is unavailable.')
    elif not helper_path or not Path(helper_path).is_file():
        blockers.append('The native helper binary (bambu-native-print) is missing.')
    return {
        'available': not blockers,
        'kind': 'bambu_native',
        'blockers': blockers,
        'message': ' '.join(blockers) if blockers else 'The X2D native eMMC route is available. Verify printer acceptance and the first layer separately.',
        'independent_dispatch_verified': False,
        'limitations': [
            'Requires X2D in LAN Only and Developer Mode, with no active HMS alerts.',
            'Requires macOS Local Network access for the workbench service.',
            'Verify uncertain submission results before retrying.',
        ],
    }


def dispatch(pid, jid):
    # Reuses approval, file binding, offline audit, printer lock and durable receipts.
    receipt_path = core.job_path(pid, jid) / 'dispatch.json'
    try:
        result = native.submit(pid, jid, execute=True)
    except Exception as exc:
        if not receipt_path.exists():
            from .studio_bridge import BeforeSendError
            raise BeforeSendError(str(exc)) from exc
        raise
    receipt = core.read_json(receipt_path, {})
    return {
        'command_sent': receipt.get('state') in {'submitted', 'unknown'},
        'executed': False,
        'transport': 'bambu_native',
        'storage': receipt.get('storage', 'internal'),
        'printer_accepted': result.get('matching_task') is True and result.get('fresh') is True,
    }
