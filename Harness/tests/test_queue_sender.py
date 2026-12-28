import copy
import uuid

import httpx
import pytest

from printlab import bambuddy, core, model_queue, native, prepared, queue_sender, studio_bridge, workbench
from test_prepared import setup


@pytest.fixture
def queue_setup(setup, monkeypatch):
    project, directory, job, base, _, write_archive, settings = setup
    settings.update(filament_colour=['#FF0000FF'], printer_model='Bambu Lab A1')
    write_archive(rows=('<filament id="1" group_id="0" type="PLA" color="#FF0000FF" '
                        'tray_info_idx="GFA00" used_g="50" used_for_object="true"/>'))
    job['artifact_sha256'] = core.digest(directory / job['artifact'])
    job.update(printer_id=None, sliced_printer_model='Bambu Lab A1', target_model='A1',
               mapping={'transport': 'bambuddy_queue', 'use_ams': True},
               filament_requirements=model_queue.filament_requirements(directory / job['artifact'], 1),
               force_color_match=True, bambuddy_url='http://bambuddy.test')
    core.write_json(directory / 'job.json', job)
    core.write_json(core.ROOT / 'Runtime/config.json',
                    {'printer_id': 7, 'bambuddy_url': 'http://bambuddy.test'})
    core.write_json(core.ROOT / 'Runtime/private/bambuddy.json', {'write_api_key': 'synthetic-test-only'})

    class Client:
        def __init__(self, *args, **kwargs):
            self.posts = []
            self.queue = None
            self.queue_timeout = False
            self.altered = None

        def get(self, path):
            if path == 'system/info':
                return {'app': {'version': '1.4.1'}}
            if path == 'printers/':
                return [{'id': 7, 'name': 'A1 synthetic', 'model': 'A1', 'is_active': True}]
            if path == 'printers/available-filaments?model=A1':
                return []
            if path == 'printers/inventory-filaments':
                return {'inventory_available': True, 'filaments': []}
            if path == 'queue/':
                return [copy.deepcopy(self.queue)] if self.queue else []
            if path == 'queue/9':
                return self.altered.copy() if self.altered else copy.deepcopy(self.queue)
            if path == 'printers/7/status':
                return {**base.live, 'current_print': 'Jone.gcode.3mf',
                        'last_ams_update': __import__('time').time()}
            raise AssertionError(path)

        def post(self, path, **kwargs):
            self.posts.append(path)
            if path == 'library/files':
                return {'id': 8}
            if path == 'queue/':
                if self.queue_timeout:
                    self.queue = {'id': 9, 'status': 'pending', 'printer_id': None, **kwargs['json']}
                    raise httpx.ReadTimeout('Simulated uncertain queue response')
                self.queue = {'id': 9, 'status': 'pending', 'printer_id': None, **kwargs['json']}
                return self.queue
            raise AssertionError(path)

        def close(self):
            pass

    client = Client()
    monkeypatch.setattr(bambuddy, 'Client', lambda *args, **kwargs: client)
    monkeypatch.setattr(native, 'run_client', lambda *args: {'ok': True, 'executed': False,
        'inspection': {'nozzleDiameters': [.4], 'nozzleTypes': ['hardened_steel']}})
    monkeypatch.setattr(studio_bridge, 'dispatch', lambda *args: pytest.fail('Queue route must use the queue adapter'))
    prepared.register('P001', 'Jone')
    return client, base, directory


def start_once(client, *, asap=False, previous=False):
    report = workbench.check('P001', 'Jone', owner='owner')
    assert report['ready'], report['blockers']
    assert report['plate_confirmation_required'] is False
    operation = workbench.start('P001', 'Jone', owner='owner', check_token=report['check_token'],
        request_id=str(uuid.uuid4()), asap=asap, require_previous_success=previous, launch=workbench._run)
    return workbench.operation(operation['id'], 'owner')


def test_queue_check_ignores_idle_plate_clear_hms_and_sdcard(queue_setup):
    client, base, directory = queue_setup
    base.live.update(state='FAILED', awaiting_plate_clear=True, sdcard=False,
                     hms_errors=[{'code': '0x3000a'}])
    report = workbench.check('P001', 'Jone', owner='owner')
    assert report['ready'], report['blockers']
    assert report['transport']['kind'] == 'bambuddy_queue'
    assert not report['plate_confirmation_required']
    assert client.posts == []


def test_manual_queue_submit_stages_without_start_endpoint(queue_setup):
    client, base, directory = queue_setup
    operation = start_once(client)
    assert operation['state'] == 'submitted', operation
    assert operation['queue_state'] == bambuddy.STAGED_MANUAL_START
    assert client.posts == ['library/files', 'queue/']
    assert client.queue['manual_start'] is True and client.queue['target_model'] == 'A1'
    assert client.queue['printer_id'] is None and 'ams_mapping' not in client.queue
    assert client.queue['filament_overrides'][0]['force_color_match'] is True
    receipt = core.read_json(directory / 'dispatch.json')
    assert receipt['queue_id'] == 9 and 'start_requested_at' not in receipt
    assert core.read_json(directory / 'job.json')['state'] == bambuddy.STAGED_MANUAL_START
    with pytest.raises(core.WorkflowError):
        queue_sender.dispatch('P001', 'Jone')
    assert client.posts == ['library/files', 'queue/']


def test_asap_and_previous_success_override_one_submission_only(queue_setup):
    client, base, directory = queue_setup
    core.write_json(core.ROOT / 'Runtime/config.json',
                    {'printer_id': 7, 'bambuddy_url': 'http://bambuddy.test',
                     'queue': {'manual_start': True, 'require_previous_success': False}})
    operation = start_once(client, asap=True, previous=True)
    assert operation['state'] == 'submitted'
    assert client.queue['manual_start'] is False
    assert client.queue['require_previous_success'] is True
    assert core.read_json(core.ROOT / 'Runtime/config.json')['queue'] == {
        'manual_start': True, 'require_previous_success': False}


def test_queue_submit_unknown_after_write_never_retries(queue_setup):
    client, base, directory = queue_setup
    client.queue_timeout = True
    operation = start_once(client)
    assert operation['state'] == 'unknown'
    receipt = core.read_json(directory / 'dispatch.json')
    assert receipt['state'] == 'unknown' and receipt['library_file_id'] == 8
    assert core.read_json(directory / 'job.json')['state'] == 'dispatch_unknown'
    assert client.posts == ['library/files', 'queue/']
    workbench.reconcile_operation(operation['id'], 'owner')
    assert client.posts == ['library/files', 'queue/']


def test_queue_readback_mismatch_preserves_receipt_and_reconciles(queue_setup):
    client, base, directory = queue_setup
    client.altered = {'id': 9, 'status': 'pending', 'printer_id': None,
                      'target_model': 'P1S', 'library_file_id': 8, 'plate_id': 1,
                      'manual_start': True, 'require_previous_success': False,
                      'use_ams': True, 'skip_filament_check': False, 'gcode_injection': False,
                      'confirm_outcome': True, 'filament_overrides': []}
    operation = start_once(client)
    assert operation['state'] == 'unknown'
    assert core.read_json(directory / 'dispatch.json')['queue_id'] == 9
    assert client.posts == ['library/files', 'queue/']
    with pytest.raises(core.WorkflowError):
        queue_sender.dispatch('P001', 'Jone')


def test_queue_start_preserves_approved_force_color_match(queue_setup):
    client, base, directory = queue_setup
    core.approve('P001', 'Jone', '确认打印', force_color_match=False)
    prepared.register('P001', 'Jone')
    operation = start_once(client)
    assert operation['state'] == 'submitted'
    assert 'filament_overrides' not in client.queue
    job = core.read_json(directory / 'job.json')
    receipt = core.read_json(directory / 'dispatch.json')
    assert job['force_color_match'] is False and receipt['force_color_match'] is False
    assert receipt['policy']['force_color_match'] is False


def test_queue_assigned_printer_is_observed_not_validated(queue_setup):
    client, base, directory = queue_setup
    operation = start_once(client)
    client.queue.update(printer_id=7, status='printing')
    client.altered = copy.deepcopy(client.queue)
    observed = workbench.reconcile_operation(operation['id'], 'owner')
    assert observed['state'] == 'submitted'
    assert observed['queue_state'] == 'printing'
    assert observed['observation']['assigned_printer'] == 7
    base.live.update(state='FAILED', awaiting_plate_clear=True, hms_errors=[{'code': '0x3000a'}],
                     sdcard=False)
    observed = workbench.reconcile_operation(operation['id'], 'owner')
    assert observed['queue_state'] == 'printing'


def test_queue_requires_credential_and_matching_active_printer(queue_setup):
    client, base, directory = queue_setup
    core.write_json(core.ROOT / 'Runtime/private/bambuddy.json', {})
    assert not workbench.check('P001', 'Jone')['ready']
    core.write_json(core.ROOT / 'Runtime/private/bambuddy.json', {'write_api_key': 'synthetic-test-only'})
    monkeypatch_client = client.get
    client.get = lambda path: [] if path == 'printers/' else monkeypatch_client(path)
    report = workbench.check('P001', 'Jone')
    assert not report['ready'] and any(c['id'] == 'target_model' for c in report['blockers'])
    assert client.posts == []
