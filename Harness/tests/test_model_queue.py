import copy
import io
import json
import time
import zipfile

import pytest

from printlab import bambuddy, core, model_queue


def archive(path, rows, *, model='Bambu Lab A1', plate=1, weight=50, colors=None):
    settings = {
        'curr_bed_type': 'Textured PEI Plate',
        'printer_model': model,
        'nozzle_volume_type': ['Standard'],
        'filament_type': ['PLA'],
        'filament_ids': ['GFA00'],
        'filament_colour': colors or ['FFFFFFFF'],
    }
    body = ''.join(rows)
    xml = (
        '<config><plate>'
        f'<metadata key="index" value="{plate}"/>'
        f'<metadata key="weight" value="{weight}"/>'
        '<metadata key="prediction" value="1200"/>'
        f'{body}'
        '</plate></config>'
    )
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('Metadata/plate_1.gcode', '; SYNTHETIC TEST GCODE\n')
        z.writestr('Metadata/project_settings.config', json.dumps(settings))
        z.writestr('Metadata/slice_info.config', xml)
    return path


def test_policy_defaults_and_action_overrides(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    assert model_queue.saved_defaults() == {
        'force_color_match': True, 'manual_start': True, 'require_previous_success': False}
    job = {'force_color_match': True}
    assert model_queue.submission_policy(job) == {
        'force_color_match': True, 'manual_start': True, 'require_previous_success': False, 'asap': False}
    core.write_json(tmp_path / 'Runtime/config.json', {'queue': {
        'manual_start': False, 'require_previous_success': True}})
    policy = model_queue.submission_policy(job)
    assert policy['manual_start'] is False and policy['require_previous_success'] is True
    assert model_queue.submission_policy(job, manual_start=True, require_previous_success=False)['manual_start'] is True
    assert model_queue.submission_policy(job, asap=True)['manual_start'] is False
    with pytest.raises(core.WorkflowError, match='stage-only'):
        model_queue.submission_policy(job, stage_only=True, asap=True)
    assert model_queue.approve_force_color_match(None) is True
    assert model_queue.approve_force_color_match(False) is False
    core.write_json(tmp_path / 'Runtime/config.json', {'queue': {'manual_start': 'yes'}})
    with pytest.raises(core.WorkflowError):
        model_queue.saved_defaults()


@pytest.mark.parametrize('raw,expected', [
    ('A1', 'A1'), ('Bambu Lab A1', 'A1'), ('Bambu Lab A1 mini', 'A1 Mini'),
    ('A1M', 'A1 Mini'), ('P1S', 'P1S'), ('Bambu Lab P1S', 'P1S'),
    ('P2S', 'P2S'), ('Bambu Lab P2S', 'P2S'), ('X1C', 'X1C'),
    ('Bambu Lab X1 Carbon', 'X1C'), ('Bambu Lab X2D', None), ('', None), (None, None),
])
def test_normalize_target_model(raw, expected):
    assert model_queue.normalize_target_model(raw) == expected


def test_filament_requirements_mirror_bambuddy_used_rules(tmp_path):
    path = archive(tmp_path / 'a.gcode.3mf', [
        '<filament id="3" type="PETG" color="FF0000FF" tray_info_idx="GFG00" used_g="0" used_for_object="false" used_for_support="true"/>',
        '<filament id="1" type="PLA" color="FFFFFFFF" tray_info_idx="GFA00" used_g="12.44"/>',
        '<filament id="2" type="ABS" color="000000FF" tray_info_idx="GFB00" used_g="0" used_for_object="false" used_for_support="false"/>',
        '<filament id="4" type="PLA" color="00FF00FF" tray_info_idx="GFA01" used_g="bad"/>',
    ])
    requirements = model_queue.filament_requirements(path, 1)
    assert requirements == [
        {'slot_id': 1, 'type': 'PLA', 'color': 'FFFFFFFF', 'tray_info_idx': 'GFA00',
         'used_grams': 12.4, 'support': False},
        {'slot_id': 3, 'type': 'PETG', 'color': 'FF0000FF', 'tray_info_idx': 'GFG00',
         'used_grams': 0.0, 'support': True},
    ]
    assert model_queue.filament_overrides(requirements) == [
        {'slot_id': 1, 'type': 'PLA', 'color': 'FFFFFFFF', 'tray_info_idx': 'GFA00', 'force_color_match': True},
        {'slot_id': 3, 'type': 'PETG', 'color': 'FF0000FF', 'tray_info_idx': 'GFG00', 'force_color_match': True},
    ]


def test_payload_has_no_ams_mapping_and_omits_disabled_overrides(tmp_path):
    requirements = model_queue.filament_requirements(archive(tmp_path / 'a.gcode.3mf', [
        '<filament id="1" type="PLA" color="#FF0000FF" tray_info_idx="GFA00" used_g="12"/>']), 1)
    job = {'mapping': {'transport': 'bambuddy_queue', 'use_ams': True}, 'plate': 1,
           'target_model': 'A1', 'filament_requirements': requirements, 'force_color_match': True}
    policy = {'manual_start': True, 'require_previous_success': False}
    payload = model_queue.queue_payload(job, 123, policy)
    assert payload == {
        'printer_id': None, 'target_model': 'A1', 'library_file_id': 123,
        'manual_start': True, 'scheduled_time': None, 'quantity': 1, 'plate_id': 1,
        'use_ams': True, 'require_previous_success': False,
        'filament_overrides': [{'slot_id': 1, 'type': 'PLA', 'color': '#FF0000FF',
                                'tray_info_idx': 'GFA00', 'force_color_match': True}],
        'skip_filament_check': False, 'gcode_injection': False, 'confirm_outcome': True,
    }
    assert 'ams_mapping' not in payload
    job['force_color_match'] = False
    assert 'filament_overrides' not in model_queue.queue_payload(job, 123, policy)


def test_advisory_is_best_effort_and_never_blocks(tmp_path, monkeypatch):
    requirements = model_queue.filament_requirements(archive(tmp_path / 'a.gcode.3mf', [
        '<filament id="1" type="PLA" color="FFFFFFFF" tray_info_idx="GFA00" used_g="5"/>',
        '<filament id="2" type="PETG" color="FF0000FF" tray_info_idx="GFG00" used_g="4"/>',
        '<filament id="3" type="ABS" color="00FF00FF" tray_info_idx="" used_g="3"/>',
    ]), 1)
    class Client:
        def get(self, path):
            if path.startswith('printers/available-filaments?model='):
                return [{'type': 'PLA', 'color': '#FFFFFFFF', 'tray_info_idx': 'GFA00'}]
            if path == 'printers/inventory-filaments':
                return {'inventory_available': True, 'filaments': [
                    {'type': 'PETG', 'color': '#FF0000FF', 'tray_info_idx': 'GFG00'}]}
            raise AssertionError(path)
    result = model_queue.advisory(requirements, Client(), 'A1')
    assert result['slots'][0]['status'] == 'matched_loaded'
    assert result['slots'][1]['status'] == 'matched_inventory'
    assert result['slots'][2]['status'] == 'unmatched' and result['slots'][2]['variant_unknown'] is True
    class Offline:
        def get(self, path):
            raise core.WorkflowError('denied')
    result = model_queue.advisory(requirements, Offline(), 'A1')
    assert result['notes'] and all(slot['status'] == 'unmatched' for slot in result['slots'])
    class Spoolman:
        def get(self, path):
            if path.startswith('printers/available-filaments?model='):
                return []
            if path == 'printers/inventory-filaments':
                return {'inventory_available': False, 'filaments': []}
            raise AssertionError(path)
    result = model_queue.advisory(requirements, Spoolman(), 'A1')
    assert result['inventory_available'] is False and any('inventory' in n.lower() for n in result['notes'])


def test_compatibility_and_active_model_lookup():
    class Client:
        def __init__(self, version, printers):
            self.version = version
            self.printers = printers
        def get(self, path):
            if path == 'system/info':
                return {'app': {'version': self.version}}
            if path == 'printers/':
                return self.printers
            raise AssertionError(path)
    assert model_queue.check_compatible(Client('1.4.1', [])) == '1.4.1'
    with pytest.raises(core.WorkflowError, match='1.4.1'):
        model_queue.check_compatible(Client('1.3.9', []))
    printers = [{'id': 7, 'model': 'Bambu Lab A1', 'is_active': True},
                {'id': 8, 'model': 'P1S', 'is_active': True},
                {'id': 9, 'model': 'A1', 'is_active': False}]
    assert [p['id'] for p in model_queue.active_printers(Client('1.4.1', printers), 'A1')] == [7]
    with pytest.raises(core.WorkflowError, match='active'):
        model_queue.active_printers(Client('1.4.1', printers), 'X1C')


@pytest.fixture
def queue_job(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    from printlab import slicer_guard
    monkeypatch.setattr(slicer_guard, 'assert_safe_archive', lambda *args: None)
    core.write_json(tmp_path / 'Runtime/config.json', {'bambuddy_url': 'http://bambuddy.test'})
    core.write_json(tmp_path / 'Runtime/private/bambuddy.json', {'write_api_key': 'synthetic-test-only'})
    pid = core.new_project('Queue fixture')['id']
    p = core.project_path(pid)
    for rel, data in [('Design/v001/model.py', '# synthetic\n'),
                      ('Exports/v001/model.stl', 'synthetic'),
                      ('Preview/v001/cover.png', 'image')]:
        target = p / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(data)
    project = core.read_json(p / 'project.json')
    project.update(current_revision='v001', current_job_id='Jqueue', status='awaiting_approval')
    core.write_json(p / 'project.json', project)
    jd = p / 'Print/Jqueue'
    jd.mkdir(parents=True)
    artifact = jd / 'job.gcode.3mf'
    archive(artifact, [
        '<filament id="1" type="PLA" color="FFFFFFFF" tray_info_idx="GFA00" used_g="50" used_for_object="true"/>'])
    job = {'id': 'Jqueue', 'project_id': pid, 'revision': 'v001', 'state': 'awaiting_approval',
           'created_at': core.now(), 'updated_at': core.now(), 'plate': 1,
           'mapping': {'transport': 'bambuddy_queue', 'use_ams': True},
           'source_hashes': core.revision_files(p, 'v001'), 'profile_hashes': {},
           'printer_id': None, 'bambuddy_url': 'http://bambuddy.test',
           'artifact': 'job.gcode.3mf', 'artifact_sha256': core.digest(artifact),
           'requested_bed_type': 'Textured PEI Plate', 'curr_bed_type': 'Textured PEI Plate',
           'requested_nozzle_volume_type': 'Standard', 'nozzle_volume_types': ['Standard'],
           'sliced_printer_model': 'Bambu Lab A1', 'sliced_filament_types': ['PLA'],
           'target_model': 'A1',
           'filament_requirements': model_queue.filament_requirements(artifact, 1),
           'force_color_match': True}
    core.write_json(jd / 'job.json', job)
    return {'pid': pid, 'jid': 'Jqueue', 'p': p, 'jd': jd, 'job': job}


def test_queue_configuration_accepts_ams_model_without_pinned_printer_or_mapping(queue_job):
    assert core.print_configuration_issues(queue_job['job']) == []


def test_queue_configuration_reports_unsupported_model_and_missing_requirements(queue_job):
    job = copy.deepcopy(queue_job['job'])
    job['sliced_printer_model'] = 'Bambu Lab X2D'
    job['target_model'] = None
    job['filament_requirements'] = []
    issues = core.print_configuration_issues(job)
    assert any('适配范围' in issue for issue in issues)
    assert any('filament requirements' in issue for issue in issues)
    assert not any('未绑定实际打印机' in issue for issue in issues)


def test_queue_fingerprint_binds_force_color_and_ignores_scheduling(queue_job):
    p, jd = queue_job['p'], queue_job['jd']
    job = queue_job['job']
    first = core.job_fingerprint(p, jd, job)
    scheduled = copy.deepcopy(job)
    scheduled.update(manual_start=False, asap=True, require_previous_success=True)
    assert core.job_fingerprint(p, jd, scheduled) == first
    changed = copy.deepcopy(job)
    changed['force_color_match'] = False
    assert core.job_fingerprint(p, jd, changed) != first
    changed = copy.deepcopy(job)
    changed['target_model'] = 'P1S'
    with pytest.raises(core.WorkflowError):
        core.job_fingerprint(p, jd, changed)
    pinned = copy.deepcopy(job)
    pinned['printer_id'] = 7
    with pytest.raises(core.WorkflowError, match='queue'):
        core.job_fingerprint(p, jd, pinned)


def test_retry_preserves_queue_fields_and_ignores_unrelated_active_attempt(queue_job):
    p, jd, pid, jid = queue_job['p'], queue_job['jd'], queue_job['pid'], queue_job['jid']
    old = queue_job['job']
    old['state'] = 'failed'
    core.write_json(jd / 'job.json', old)
    other = p / 'Print/Jother'
    other.mkdir(parents=True)
    core.write_json(other / 'job.json', {'id': 'Jother', 'state': 'submitted'})
    retried = core.retry_job(pid, jid, 'retry queue job')
    assert retried['state'] == 'awaiting_approval'
    assert retried['printer_id'] is None and retried['target_model'] == 'A1'
    assert retried['filament_requirements'] == old['filament_requirements']
    assert retried['force_color_match'] is True
    assert retried['mapping']['transport'] == 'bambuddy_queue'


def test_queue_approval_requires_print_confirmation_but_not_plate_clear(queue_job):
    pid, jid, jd = queue_job['pid'], queue_job['jid'], queue_job['jd']
    with pytest.raises(core.WorkflowError):
        core.approve(pid, jid, '模型看着不错')
    receipt = core.approve(pid, jid, '确认打印这个队列任务')
    assert receipt['plate_clear'] == 'delegated_to_bambuddy'
    assert receipt['force_color_match'] is True
    assert 'plate_clear_confirmed_at' not in receipt
    assert core.read_json(jd / 'job.json')['state'] == 'approved'
    assert core.read_json(jd / 'approval.json')['fingerprint'] == receipt['fingerprint']


def test_queue_approval_force_color_override_rewrites_fingerprint(queue_job):
    pid, jid, jd = queue_job['pid'], queue_job['jid'], queue_job['jd']
    first = core.approve(pid, jid, '开始打印', force_color_match=False)
    assert first['force_color_match'] is False
    assert core.read_json(jd / 'job.json')['force_color_match'] is False
    assert any((jd / 'ApprovalHistory').glob('*.json'))
    second = core.approve(pid, jid, '开始打印', force_color_match=True)
    assert second['force_color_match'] is True
    assert second['fingerprint'] != first['fingerprint']


def test_queue_confirmation_card_omits_plate_clear_and_does_not_expire(queue_job):
    from printlab import confirmation
    pid, jid, jd = queue_job['pid'], queue_job['jid'], queue_job['jd']
    receipt = core.approve(pid, jid, '确认打印')
    receipt['approved_at'] = '2025-01-01T00:00:00+00:00'
    core.write_json(jd / 'approval.json', receipt)
    card = confirmation.card(pid, jid)
    assert not any(item['key'] == 'plate_clear' for item in card['missing'])
    assert not any(item['key'] == 'print_authorized' for item in card['missing'])
    assert card['can_approve'] is True


def test_queue_approval_accepts_recorded_print_authorization_without_plate_clear(queue_job):
    from printlab import confirmation
    pid, jid, jd = queue_job['pid'], queue_job['jid'], queue_job['jd']
    event = confirmation.record(pid, jid, {'print_authorized': True},
        '确认打印此任务', 'test', confirmed_at=core.now())
    receipt = core.approve(pid, jid, confirmation_event_id=event['id'])
    assert receipt['plate_clear'] == 'delegated_to_bambuddy'
    assert receipt['confirmation_event_id'] == event['id']


def test_cli_approve_forwards_force_color_only_when_given(queue_job, monkeypatch):
    from printlab import cli
    captured = {}
    monkeypatch.setattr(core, 'approve', lambda *a, **kw: captured.update(args=a, kwargs=kw) or {'ok': True})
    assert cli.main(['approve', queue_job['pid'], queue_job['jid'], '--confirmation', '确认打印']) == 0
    assert captured['kwargs'] == {'confirmation_event_id': None}
    captured.clear()
    assert cli.main(['approve', queue_job['pid'], queue_job['jid'], '--confirmation', '确认打印', '--no-force-color-match']) == 0
    assert captured['kwargs'] == {'confirmation_event_id': None, 'force_color_match': False}


class FakeModelClient:
    def __init__(self, *, version='1.4.1', printers=None, loaded=None, inventory=None,
                 fail_queue=False, readback_mutator=None, waiting_reason=None, assign_printer=None):
        self.version = version
        self.printers = printers if printers is not None else [
            {'id': 7, 'name': 'A1', 'model': 'Bambu Lab A1', 'is_active': True}]
        self.loaded = loaded or []
        self.inventory = inventory if inventory is not None else []
        self.inventory_available = True
        self.fail_queue = fail_queue
        self.readback_mutator = readback_mutator
        self.waiting_reason = waiting_reason
        self.assign_printer = assign_printer
        self.items = {}
        self.posts = []
        self.queue_payloads = []
        self.started = []
        self.device = {'id': 7, 'connected': True, 'state': 'RUNNING',
                       'current_print': 'Jqueue.gcode.3mf', 'progress': 10,
                       'last_ams_update': time.time()}
        self.factory_calls = []

    def __call__(self, write=False):
        self.factory_calls.append(write)
        return self

    def get(self, path):
        if path == 'system/info':
            return {'app': {'version': self.version}}
        if path == 'printers/':
            return copy.deepcopy(self.printers)
        if path.startswith('printers/available-filaments?model='):
            return copy.deepcopy(self.loaded)
        if path == 'printers/inventory-filaments':
            return {'inventory_available': self.inventory_available,
                    'filaments': copy.deepcopy(self.inventory)}
        if path == 'queue/9':
            item = copy.deepcopy(self.items[9])
            if self.readback_mutator:
                self.readback_mutator(item)
            return item
        if path == 'printers/7/status':
            return copy.deepcopy(self.device)
        raise AssertionError(path)

    def post(self, path, **kwargs):
        self.posts.append(path)
        if path == 'library/files':
            return {'id': 8}
        if path == 'queue/':
            self.queue_payloads.append(copy.deepcopy(kwargs['json']))
            if self.fail_queue:
                raise core.WorkflowError('simulated queue timeout')
            payload = copy.deepcopy(kwargs['json'])
            payload.update(id=9, status='pending', archive_id=None,
                           waiting_reason=self.waiting_reason, filament_short=False)
            if self.assign_printer is not None and not payload['manual_start']:
                payload['printer_id'] = self.assign_printer
            self.items[9] = payload
            return copy.deepcopy(payload)
        if path.endswith('/start'):
            self.started.append(path)
            return {'ok': True}
        raise AssertionError(path)

    def close(self):
        pass


def test_submit_dry_run_reports_policy_payload_advisory_without_writes(queue_job):
    pid, jid = queue_job['pid'], queue_job['jid']
    core.approve(pid, jid, '确认打印')
    fake = FakeModelClient(loaded=[{'type': 'PLA', 'color': '#FFFFFFFF', 'tray_info_idx': 'GFA00'}])
    result = bambuddy.submit(pid, jid, client_factory=lambda **kw: fake, stage_only=True)
    assert result['ready'] is True and result['executed'] is False
    assert result['policy'] == {'force_color_match': True, 'manual_start': True,
                                'require_previous_success': False, 'asap': False}
    assert result['payload']['manual_start'] is True and result['payload']['scheduled_time'] is None
    assert result['payload']['filament_overrides'][0]['force_color_match'] is True
    assert 'ams_mapping' not in result['payload']
    assert result['advisory']['slots'][0]['status'] == 'matched_loaded'
    assert fake.posts == [] and fake.started == []
    assert not (queue_job['jd'] / 'dispatch.json').exists()


def test_manual_submit_uploads_enqueues_stages_and_never_starts(queue_job):
    pid, jid, jd = queue_job['pid'], queue_job['jid'], queue_job['jd']
    core.approve(pid, jid, '确认打印')
    fake = FakeModelClient()
    result = bambuddy.submit(pid, jid, True, client_factory=lambda **kw: fake)
    assert fake.posts == ['library/files', 'queue/'] and fake.started == []
    payload = fake.queue_payloads[0]
    assert payload['printer_id'] is None and payload['target_model'] == 'A1'
    assert payload['manual_start'] is True and payload['scheduled_time'] is None
    assert payload['plate_id'] == 1 and payload['use_ams'] is True
    assert payload['require_previous_success'] is False
    assert payload['filament_overrides'] == [
        {'slot_id': 1, 'type': 'PLA', 'color': 'FFFFFFFF', 'tray_info_idx': 'GFA00', 'force_color_match': True}]
    assert 'ams_mapping' not in payload and 'scheduled_time' in payload
    receipt = core.read_json(jd / 'dispatch.json')
    assert receipt['state'] == 'staged_awaiting_manual_start' and receipt['manual_start_required'] is True
    assert receipt['queue_id'] == 9 and receipt['library_file_id'] == 8
    assert 'start_requested_at' not in receipt and 'staged_at' in receipt
    job = core.read_json(jd / 'job.json')
    assert job['state'] == 'staged_awaiting_manual_start' and job['queue_id'] == 9
    assert result['job']['state'] == 'staged_awaiting_manual_start'
    assert result['queue_state'] == 'pending' and result['manual_start_required'] is True and result['staged'] is True
    with pytest.raises(core.WorkflowError):
        bambuddy.submit(pid, jid, True, client_factory=lambda **kw: fake)
    assert fake.posts == ['library/files', 'queue/'] and fake.started == []


def test_asap_submit_uses_scheduler_and_records_waiting(queue_job):
    pid, jid, jd = queue_job['pid'], queue_job['jid'], queue_job['jd']
    core.approve(pid, jid, '确认打印')
    fake = FakeModelClient(waiting_reason='no_idle_printer')
    result = bambuddy.submit(pid, jid, True, client_factory=lambda **kw: fake, asap=True,
                             require_previous_success=True)
    assert fake.posts == ['library/files', 'queue/'] and fake.started == []
    payload = fake.queue_payloads[0]
    assert payload['manual_start'] is False and payload['scheduled_time'] is None
    assert payload['require_previous_success'] is True
    receipt = core.read_json(jd / 'dispatch.json')
    assert receipt['state'] == 'submitted' and receipt['manual_start_required'] is False
    assert 'start_requested_at' not in receipt
    job = core.read_json(jd / 'job.json')
    assert job['state'] == 'submitted'
    assert result['queue_state'] == 'pending' and result['waiting_reason'] == 'no_idle_printer'
    assert result['manual_start_required'] is False


def test_stage_only_with_asap_rejected_before_any_write(queue_job):
    pid, jid = queue_job['pid'], queue_job['jid']
    core.approve(pid, jid, '确认打印')
    fake = FakeModelClient()
    with pytest.raises(core.WorkflowError, match='stage-only'):
        bambuddy.submit(pid, jid, True, client_factory=lambda **kw: fake, stage_only=True, asap=True)
    assert fake.posts == [] and not (queue_job['jd'] / 'dispatch.json').exists()


def test_unrelated_active_job_does_not_block_model_queue_submission(queue_job):
    pid, jid, p = queue_job['pid'], queue_job['jid'], queue_job['p']
    core.approve(pid, jid, '确认打印')
    other = p / 'Print/Jother'
    other.mkdir(parents=True)
    core.write_json(other / 'job.json', {'id': 'Jother', 'state': 'submitted'})
    fake = FakeModelClient()
    result = bambuddy.submit(pid, jid, True, client_factory=lambda **kw: fake)
    assert result['job']['state'] == 'staged_awaiting_manual_start'
    assert fake.posts == ['library/files', 'queue/']


def test_failure_after_upload_records_unknown_ids_without_retry(queue_job):
    pid, jid, jd = queue_job['pid'], queue_job['jid'], queue_job['jd']
    core.approve(pid, jid, '确认打印')
    fake = FakeModelClient(fail_queue=True)
    with pytest.raises(core.WorkflowError, match='reconciliation'):
        bambuddy.submit(pid, jid, True, client_factory=lambda **kw: fake)
    receipt = core.read_json(jd / 'dispatch.json')
    assert receipt['state'] == 'unknown' and receipt['library_file_id'] == 8 and 'queue_id' not in receipt
    assert core.read_json(jd / 'job.json')['state'] == 'dispatch_unknown'
    assert fake.posts == ['library/files', 'queue/']
    with pytest.raises(core.WorkflowError):
        bambuddy.submit(pid, jid, True, client_factory=lambda **kw: fake)
    assert fake.posts == ['library/files', 'queue/'] and fake.started == []


def test_readback_mismatch_preserves_queue_id_and_requires_reconciliation(queue_job):
    pid, jid, jd = queue_job['pid'], queue_job['jid'], queue_job['jd']
    core.approve(pid, jid, '确认打印')
    fake = FakeModelClient(readback_mutator=lambda item: item.update(target_model='P1S'))
    with pytest.raises(core.WorkflowError, match='reconciliation'):
        bambuddy.submit(pid, jid, True, client_factory=lambda **kw: fake)
    receipt = core.read_json(jd / 'dispatch.json')
    assert receipt['state'] == 'unknown' and receipt['queue_id'] == 9 and receipt['library_file_id'] == 8
    assert core.read_json(jd / 'job.json')['state'] == 'dispatch_unknown'
    assert fake.posts == ['library/files', 'queue/'] and fake.started == []
    with pytest.raises(core.WorkflowError):
        bambuddy.submit(pid, jid, True, client_factory=lambda **kw: fake)
    assert fake.posts == ['library/files', 'queue/']


def test_cli_submit_forwards_only_supplied_queue_flags(queue_job, monkeypatch):
    from printlab import cli
    captured = {}
    monkeypatch.setattr(bambuddy, 'submit', lambda *a, **kw: captured.update(args=a, kwargs=kw) or {'ready': True})
    assert cli.main(['submit', queue_job['pid'], queue_job['jid'], '--execute', '--stage-only']) == 0
    assert captured == {'args': (queue_job['pid'], queue_job['jid'], True), 'kwargs': {'stage_only': True}}
    captured.clear()
    assert cli.main(['submit', queue_job['pid'], queue_job['jid'], '--execute', '--asap',
                     '--require-previous-success']) == 0
    assert captured['kwargs'] == {'asap': True, 'require_previous_success': True}


def test_reconcile_allows_null_then_assigned_printer_without_pinned_validation(queue_job):
    pid, jid, jd, p = queue_job['pid'], queue_job['jid'], queue_job['jd'], queue_job['p']
    core.approve(pid, jid, '确认打印')
    fake = FakeModelClient()
    bambuddy.submit(pid, jid, True, client_factory=lambda **kw: fake)
    result = model_queue.reconcile(pid, jid, client=fake)
    assert result['printer_id'] is None and result['job']['state'] == 'staged_awaiting_manual_start'
    fake.items[9].update(printer_id=7, waiting_reason='awaiting_plate_clear')
    result = model_queue.reconcile(pid, jid, client=fake)
    assert result['printer_id'] == 7 and result['matching_task'] is True and result['fresh'] is True
    job = core.read_json(jd / 'job.json')
    assert job['assigned_printer_id'] == 7 and job['state'] == 'staged_awaiting_manual_start'
    assert job['reconciliation']['printer_id'] == 7
    assert job['reconciliation']['waiting_reason'] == 'awaiting_plate_clear'
    obs = core.read_json(jd / 'observation.json')
    assert obs['queue']['printer_id'] == 7 and obs['device']['current_print'] == 'Jqueue.gcode.3mf'
    assert fake.posts == ['library/files', 'queue/']
    for status, expected in [('printing', 'printing'), ('completed', 'awaiting_physical_review'),
                             ('failed', 'failed'), ('cancelled', 'cancelled'), ('skipped', 'cancelled')]:
        fake.items[9]['status'] = status
        assert model_queue.reconcile(pid, jid, client=fake)['job']['state'] == expected
    assert fake.posts == ['library/files', 'queue/'] and fake.started == []


def test_reconcile_policy_mismatch_requires_reconciliation_and_blocks_resubmit(queue_job):
    pid, jid, jd = queue_job['pid'], queue_job['jid'], queue_job['jd']
    core.approve(pid, jid, '确认打印')
    fake = FakeModelClient()
    bambuddy.submit(pid, jid, True, client_factory=lambda **kw: fake)
    fake.items[9]['manual_start'] = False
    result = model_queue.reconcile(pid, jid, client=fake)
    assert result['job']['state'] == 'staged_requires_reconciliation'
    assert result['matches'] is False and 'manual_start' in result['mismatches']
    assert core.read_json(jd / 'job.json')['receipt_conflict'] is True
    assert fake.posts == ['library/files', 'queue/'] and fake.started == []
    with pytest.raises(core.WorkflowError):
        bambuddy.submit(pid, jid, True, client_factory=lambda **kw: fake)
    with pytest.raises(core.WorkflowError):
        core.retry_job(pid, jid, 'reconcile first')
    assert fake.posts == ['library/files', 'queue/']


def test_background_reconciles_model_queue_receipt_without_writes(queue_job):
    pid, jid, p, jd = queue_job['pid'], queue_job['jid'], queue_job['p'], queue_job['jd']
    core.approve(pid, jid, '确认打印')
    fake = FakeModelClient(assign_printer=7)
    bambuddy.submit(pid, jid, True, client_factory=lambda **kw: fake, asap=True)
    fake.items[9]['status'] = 'printing'
    posts = list(fake.posts)
    outcomes = bambuddy.reconcile_active_jobs(lambda **kwargs: fake)
    assert outcomes == [{'project_id': pid, 'job_id': jid, 'state': 'printing'}]
    assert fake.posts == posts and fake.started == []
    assert core.read_json(p / 'project.json')['status'] == 'printing'
    assert core.read_json(jd / 'job.json')['reconciliation']['state'] == 'current'


def test_legacy_pinned_queue_job_requires_fresh_slice_and_approval(queue_job):
    pid, jid, jd = queue_job['pid'], queue_job['jid'], queue_job['jd']
    job = core.read_json(jd / 'job.json')
    job['printer_id'] = 7
    core.write_json(jd / 'job.json', job)
    with pytest.raises(core.WorkflowError, match='Legacy pinned queue'):
        model_queue.reconcile(pid, jid, client=FakeModelClient())
    with pytest.raises(core.WorkflowError):
        core.job_fingerprint(queue_job['p'], jd, job)
