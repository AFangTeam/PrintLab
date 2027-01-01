import json
import zipfile
import pytest
from profile_samples import TEMPLATES, profile, startup_sample, studio_profiles
from printlab import slicer_guard, core, bambuddy
from test_workflow import workspace
from bambuddy_fixtures import InMemoryDevice


def synthetic():
    templates = {key: 'test ' + key for key in slicer_guard.FIELDS}
    settings = {**templates, 'printer_model': 'Bambu Lab X2D', 'filament_type':['PETG'], 'nozzle_temperature_initial_layer':[245], 'nozzle_temperature':[245]}
    return templates, settings


def test_comments_and_change_template_never_count_as_startup_load(monkeypatch):
    templates, settings = synthetic()
    monkeypatch.setattr(slicer_guard, 'official_templates', lambda: templates)
    gcode = '; machine_start_gcode = M620 S0A\\nT0\\nM621 S0A\n; M620 S0A\nM109 S245\n; CHANGE_LAYER\nG1 E1'
    result = slicer_guard.audit(gcode, settings)
    assert not result['ok'] and any('AMS' in issue for issue in result['issues'])


def test_selected_plate_ignores_unused_profiles_but_checks_every_active_temperature(monkeypatch, tmp_path):
    templates, settings = synthetic()
    monkeypatch.setattr(slicer_guard, 'official_templates', lambda: templates)
    settings.update(filament_type=['PLA', 'PETG', 'PLA'], filament_map=[1, 1, 2],
                    physical_extruder_map=[1, 0], nozzle_temperature=[220, 245, 210],
                    nozzle_temperature_initial_layer=[220, 245, 210])
    gcode = 'M620 S1A\nT1\nM621 S1A\nM109 S245\n; CHANGE_LAYER\nG1 E1\nM620.17 T0 S210 L2'
    assert slicer_guard.audit(gcode, settings, [2, 3])['ok']
    assert not slicer_guard.audit(gcode, settings)['ok']
    assert not slicer_guard.audit(gcode.replace('S210', 'S205'), settings, [2, 3])['ok']
    assert not slicer_guard.audit(gcode, settings, [3])['ok']
    archive = tmp_path / 'sparse.3mf'
    with zipfile.ZipFile(archive, 'w') as z:
        z.writestr('Metadata/project_settings.config', json.dumps(settings))
        z.writestr('Metadata/plate_1.gcode', gcode)
        z.writestr('Metadata/slice_info.config', '<config><plate><metadata key="index" value="1"/>'
                   '<filament id="2"/><filament id="3"/></plate></config>')
    assert slicer_guard.assert_safe_archive(archive)['ok']
    with pytest.raises(core.WorkflowError):
        slicer_guard.assert_safe_archive(archive, 2)


@pytest.mark.parametrize('commands',[
    'M621 S0A\nT0\nM620 S0A',
    'M620 S0A\nT1\nM621 S0A',
    'M620 S0A\nT0\nM621 S1A',
    'M620 S255A\nT255\nM621 S255A',
])
def test_wrong_or_reordered_initial_load_is_rejected(monkeypatch, commands):
    templates, settings = synthetic();monkeypatch.setattr(slicer_guard, 'official_templates', lambda: templates)
    assert not slicer_guard.audit(commands+'\nM109 S245\n; CHANGE_LAYER\nG1 E1', settings)['ok']


def test_earlier_correct_temperature_does_not_hide_later_wrong_start_target(monkeypatch):
    templates, settings = synthetic();monkeypatch.setattr(slicer_guard, 'official_templates', lambda: templates)
    prefix='M620 S0A\nT0\nM621 S0A\nM109 S245\n'
    assert slicer_guard.audit(prefix+'; CHANGE_LAYER\nG1 E1',settings)['ok']
    assert not slicer_guard.audit(prefix+'M104 S205\n; CHANGE_LAYER\nG1 E1',settings)['ok']
    for key in slicer_guard.FIELDS:
        assert not slicer_guard.audit(prefix+'; CHANGE_LAYER\nG1 E1',{**settings,key:'simplified'})['ok']


def test_single_physical_nozzle_vendor_tool_space_does_not_erase_last_temperature(monkeypatch):
    templates, settings = synthetic()
    monkeypatch.setattr(slicer_guard, 'official_templates', lambda: templates)
    prefix = 'M620 S0A\nT0\nM621 S0A\nM109 S170\nT1000\nM109 S245\n'
    assert slicer_guard.audit(prefix + '; CHANGE_LAYER\nG1 E1', settings)['ok']
    assert not slicer_guard.audit(prefix + 'M104 S170\n; CHANGE_LAYER\nG1 E1', settings)['ok']


def test_bambu_grouped_standard_temperatures_use_one_variant_per_filament(monkeypatch):
    templates, settings = synthetic()
    monkeypatch.setattr(slicer_guard, 'official_templates', lambda: templates)
    settings.update(filament_type=['PETG', 'PETG'],
                    filament_extruder_variant=['Direct Drive Standard', 'Direct Drive High Flow',
                                                'Direct Drive E3D High Flow', 'Bowden Standard',
                                                'Bowden High Flow', 'Bowden E3D High Flow']*2,
                    filament_map=['1', '1'], physical_extruder_map=['0', '1'],
                    extruder_type=['Direct Drive', 'Direct Drive'],
                    nozzle_volume_type=['Standard', 'Standard'],
                    nozzle_temperature_initial_layer=[245]*12,
                    nozzle_temperature=[245, 250, 250, 250, 250, 250,
                                        245, 250, 250, 250, 250, 250])
    gcode='M620 S0A\nT0\nM621 S0A\nM109 S245\n; CHANGE_LAYER\nG1 E1\nM620.17 T0 S245 L1'
    assert slicer_guard.audit(gcode, settings)['ok']
    settings['filament_extruder_variant']=['unknown']*12
    assert not slicer_guard.audit(gcode, settings)['ok']


def test_bambu_high_flow_uses_high_flow_variant_and_still_rejects_unknown(monkeypatch):
    templates, settings = synthetic()
    monkeypatch.setattr(slicer_guard, 'official_templates', lambda: templates)
    variants = ['Direct Drive Standard', 'Direct Drive High Flow',
                'Direct Drive E3D High Flow', 'Bowden Standard',
                'Bowden High Flow', 'Bowden E3D High Flow']
    settings.update(filament_type=['PETG', 'PETG'],
                    filament_map=['1', '1'], physical_extruder_map=['0'],
                    extruder_type=['Direct Drive'],
                    nozzle_volume_type=['High Flow'],
                    filament_extruder_variant=variants * 2,
                    nozzle_temperature_initial_layer=[245, 250, 250, 250, 250, 250] * 2,
                    nozzle_temperature=[245, 250, 250, 250, 250, 250] * 2)
    assert slicer_guard.selected_temperature(settings, 'nozzle_temperature', 0, 2) == 250
    gcode = 'M620 S0A\nT0\nM621 S0A\nM109 S250\n; CHANGE_LAYER\nG1 E1\nM620.17 T0 S250 L1'
    assert slicer_guard.audit(gcode, settings)['ok']
    assert not slicer_guard.audit(gcode.replace('S250', 'S245', 1), settings)['ok']
    assert slicer_guard.selected_temperature(
        {**settings, 'nozzle_volume_type': ['Unknown']}, 'nozzle_temperature', 0, 2) is None
    assert slicer_guard.selected_temperature(
        {**settings, 'filament_extruder_variant': ['unknown'] * 12}, 'nozzle_temperature', 0, 2) is None


def test_original_incident_and_real_official_candidate_are_distinguished(tmp_path, studio_profiles):
    old = startup_sample(tmp_path / 'incident.zip', load=False)
    candidate = startup_sample(tmp_path / 'resolved.zip')
    bad = slicer_guard.inspect_archive(old)
    assert not bad['ok'] and any('AMS' in issue for issue in bad['issues'])
    good = slicer_guard.assert_safe_archive(candidate)
    assert good['ok'] and good['initial_ams_loads'][-1]['line'] == 944


@pytest.mark.parametrize('field', list(TEMPLATES))
def test_studio_upgrade_rejects_previously_valid_slice(tmp_path, studio_profiles, field):
    archive = startup_sample(tmp_path / 'candidate.zip')
    before = core.digest(archive)
    assert slicer_guard.assert_safe_archive(archive)['ok']
    profile(studio_profiles.parent, field, **{field: '; changed template'})
    with pytest.raises(core.WorkflowError, match=field):
        slicer_guard.assert_safe_archive(archive)
    assert core.digest(archive) == before


def test_bad_startup_cannot_be_approved_or_dispatched_even_with_fresh_metadata(workspace):
    p,jd=workspace
    job=core.read_json(jd/'job.json');job['mapping'].update(transport='bambu_native',material='PLA Basic',color='FFFFFFFF');core.write_json(jd/'job.json',job)
    approval=core.approve('P001','Jtest','确认打印',True)
    artifact=jd/'job.gcode.3mf'
    with zipfile.ZipFile(artifact) as archive:members={name:archive.read(name) for name in archive.namelist()}
    members['Metadata/plate_1.gcode']=b'M109 S220\n; CHANGE_LAYER\nG1 E1'
    with zipfile.ZipFile(artifact,'w') as archive:
        for name,value in members.items():archive.writestr(name,value)
    job=core.read_json(jd/'job.json');job['artifact_sha256']=core.digest(artifact);core.write_json(jd/'job.json',job)
    approval['fingerprint']=core.job_fingerprint(p,jd,job);core.write_json(jd/'approval.json',approval)
    device=InMemoryDevice()
    with pytest.raises(core.WorkflowError,match='initial AMS'):
        bambuddy.submit('P001','Jtest',True,client_factory=lambda **kwargs:device)
    assert not device.writes and not (jd/'dispatch.json').exists()
    with pytest.raises(core.WorkflowError,match='initial AMS'):
        core.approve('P001','Jtest','确认打印',True)


def test_dual_nozzle_variants_and_inactive_precooling_do_not_mask_wrong_active_heat(monkeypatch):
    templates, settings = synthetic()
    monkeypatch.setattr(slicer_guard, 'official_templates', lambda: templates)
    variants=['Direct Drive Standard','Direct Drive High Flow','Direct Drive E3D High Flow','Bowden Standard','Bowden High Flow','Bowden E3D High Flow']
    settings.update(filament_type=['PLA','PETG'],filament_map=['1','2'],physical_extruder_map=['1','0'],
                    extruder_type=['Direct Drive','Bowden'],nozzle_volume_type=['Standard','Standard'],
                    filament_extruder_variant=variants*2,nozzle_temperature_initial_layer=[220]*6+[245]*6,
                    nozzle_temperature=[220]*6+[245,250,250,250,250,250])
    assert slicer_guard.selected_temperature(settings,'nozzle_temperature',1,2)==250
    g='M620 S0A\nT0\nM621 S0A\nM109 S220\nM104 T0 S25 N0\n; CHANGE_LAYER\nG1 E1\nM620.17 T0 S245 L1\nM620 S1A\nM620.10 A1 T270 P250\n'
    assert slicer_guard.audit(g,settings)['ok']
    assert not slicer_guard.audit(g.replace('M109 S220','M109 S205'),settings)['ok']
    assert not slicer_guard.audit(g.replace('; CHANGE_LAYER','M104 T1 S205 N0\n; CHANGE_LAYER'),settings)['ok']
    assert not slicer_guard.audit(g.replace('P250','P205'),settings)['ok']
    assert not slicer_guard.audit(g.replace('M620 S0A','; M620 S0A'),settings)['ok']
    assert not slicer_guard.audit(g,{**settings,'filament_map':['1','3']})['ok']


def test_vendor_new_material_temperature_follows_pending_material_not_a_index():
    g='M620 S4A\nM620.10 A1 T270 P245\nT4\nM621 S4A\nM620 S8A\nM620.10 A0 T270 P245\nM620.10 A1 T230 P210'
    events=slicer_guard.temperature_events(list(slicer_guard.commands(g)),[1,1,0,1,1,1,1,1,0])
    assert [(e['filament_position'],e['nozzle']) for e in events if e['target']==210]==[(8,0)]
    assert all(e['filament_position']==4 for e in events if e['target']==245)
    assert not slicer_guard.temperature_events(list(slicer_guard.commands('M620.10 A1 P210')), [1,0])


def test_real_studio_custom_plate_mapping_and_temperatures(tmp_path, studio_profiles):
    path = startup_sample(tmp_path / 'custom.zip', custom=True)
    assert slicer_guard.assert_safe_archive(path)['ok']


@pytest.mark.parametrize(('overrides', 'reason'), [
    ({'header': '1,1,2'}, 'mappings differ'),
    ({'group': '1'}, 'nozzle table differs'),
    ({'target': 205}, 'filament 3 lacks an executable nozzle target'),
])
def test_plate_mapping_disagreement_is_rejected(tmp_path, studio_profiles, overrides, reason):
    path = startup_sample(tmp_path / 'mismatch.zip', custom=True, **overrides)
    with pytest.raises(core.WorkflowError, match=reason):
        slicer_guard.assert_safe_archive(path)


@pytest.mark.parametrize('types', [['High Flow'], ['Standard', 'Standard'], ['Standard', 'High Flow']])
def test_grouped_temperatures_require_mapping_except_single_standard(monkeypatch, types):
    templates, settings = synthetic()
    monkeypatch.setattr(slicer_guard, 'official_templates', lambda: templates)
    settings.update(filament_extruder_variant=['Direct Drive Standard', 'Direct Drive High Flow'],
                    nozzle_temperature_initial_layer=[245, 250], nozzle_temperature=[245, 250],
                    nozzle_volume_type=['Standard'])
    gcode = 'M620 S0A\nT0\nM621 S0A\nM109 S245\n; CHANGE_LAYER\nG1 E1'
    assert slicer_guard.audit(gcode, settings)['ok']
    settings['nozzle_volume_type'] = types
    assert not slicer_guard.audit(gcode, settings)['ok']


@pytest.mark.parametrize('types', [['Unknown'], [], None, 'Standard', ['Standard', 'Unknown']])
def test_compact_temperatures_validate_declared_nozzle_types(monkeypatch, types):
    templates, settings = synthetic()
    monkeypatch.setattr(slicer_guard, 'official_templates', lambda: templates)
    gcode = 'M620 S0A\nT0\nM621 S0A\nM109 S245\n; CHANGE_LAYER\nG1 E1'
    assert slicer_guard.audit(gcode, settings)['ok']
    settings['nozzle_volume_type'] = types
    assert not slicer_guard.audit(gcode, settings)['ok']
