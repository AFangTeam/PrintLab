import copy
import io
import json
import time
import zipfile

import pytest

from printlab import core, model_queue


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
