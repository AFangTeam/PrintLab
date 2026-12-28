"""Workbench access to the model-targeted Bambuddy queue adapter."""
from . import core, model_queue


def capability(report):
    blockers = []
    pid, jid = report.get('project_id'), report.get('job_id')
    if not pid or not jid:
        return {'available': False, 'kind': 'bambuddy_queue', 'message': '请选择已绑定的待打印任务'}
    job = core.read_json(core.job_path(pid, jid) / 'job.json')
    blockers.extend(core.print_configuration_issues(job))
    if job.get('mapping', {}).get('transport') != 'bambuddy_queue':
        blockers.append('任务尚未明确绑定 Bambuddy 模型队列通道')
    secret = core.read_json(core.ROOT / 'Runtime/private/bambuddy.json', {})
    if not secret.get('write_api_key'):
        blockers.append('Bambuddy 写入凭据尚未配置，需具备文件上传与队列管理权限')
    return {'available': not blockers, 'kind': 'bambuddy_queue', 'blockers': blockers,
            'message': '；'.join(blockers) if blockers else '可通过 Bambuddy 模型队列提交；打印机分配与物理准备由 Bambuddy 管理',
            'independent_dispatch_verified': False,
            'limitations': [
                'Bambuddy 会选择任意匹配机型的打印机，并负责设备状态、清板与耗材装载',
                '手动启动为默认；ASAP 由 Bambuddy 调度器决定何时启动',
                '耗材匹配仅为建议，不阻断切片、批准或入队',
                '发送结果未知时先对账，不会自动重复入队']}


def dispatch(pid, jid, *, manual_start=None, asap=False, require_previous_success=None):
    receipt_path = core.job_path(pid, jid) / 'dispatch.json'
    try:
        model_queue.submit(pid, jid, execute=True, manual_start=manual_start, asap=asap,
                           require_previous_success=require_previous_success)
    except Exception as exc:
        if not receipt_path.exists():
            from .studio_bridge import BeforeSendError
            raise BeforeSendError(str(exc)) from exc
        raise
    receipt = core.read_json(receipt_path, {})
    return {'command_sent': bool(receipt.get('queue_id')), 'executed': False,
            'transport': 'bambuddy_queue', 'queue_id': receipt.get('queue_id'),
            'library_file_id': receipt.get('library_file_id'),
            'manual_start_required': receipt.get('policy', {}).get('manual_start'),
            'printer_accepted': False,
            'message': '已加入 Bambuddy 队列；不会调用启动接口，开始与物理准备由 Bambuddy 管理'}
